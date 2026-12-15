"""x402 seller quality score (XRPL Intelligence Feed, 2-week plan days 3-4).

Tells a buyer agent whether an x402 seller looks reliable *before* it pays.

  * GET /x402/v1/xrpl/seller-quality?url=...   paid (Base USDC / T54 XRP)
  * GET /xrpl/v1/seller-quality/preview        free preview (methodology, no probe)

The probe is an unpaid GET (no payment header, no signature, no key). It reads the
HTTP 402 challenge and checks: valid x402 accepts (scheme, network, asset, payTo,
amount), HTTPS/TLS certificate, payTo format for its chain, payTo matches the
listing when one is given, challenge schema and latency, and suspicious patterns
(burn/zero payTo, redirects, resource host mismatch, payTo disagreement, amounts
inconsistent with the stated asset, HTTP 200 without payment, placeholder text).

Honesty rule (same as preflight / contract-triage): a probe or lookup failure is
INCONCLUSIVE, never a low-quality verdict. Signals we cannot observe from one
unpaid probe (7-day uptime, organic buyers, price rank against peers, wash
trading) are reported as not_measured, never invented.

Related spec: documentation/specs/x402-tool-router.md
  ranking = 0.4*price_rank + 0.3*uptime_7d + 0.2*schema_validity + 0.1*organic_buyers_signal
  hard filters: valid 402, HTTPS, payTo matches the listing, no wash-trade pattern.
"""
from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Mapping
from urllib.parse import urljoin, urlparse

try:  # module-level so FastAPI can resolve the string annotations below
    from fastapi import Request
    from fastapi.responses import JSONResponse
    from starlette.concurrency import run_in_threadpool
except Exception:  # noqa: BLE001
    Request = Any  # type: ignore[misc,assignment]
    JSONResponse = None  # type: ignore[assignment]

SCHEMA_ID = "asm.x402.seller-quality.v1"
PREVIEW_SCHEMA_ID = "asm.x402.seller-quality-preview.v1"
SKU_ID = "x402-seller-quality"
PAID_PATH = "/x402/v1/xrpl/seller-quality"
PREVIEW_PATH = "/xrpl/v1/seller-quality/preview"
PRICE_USD = "0.020"
PRICE_ENV = "X402_SELLER_QUALITY_PRICE"

PROBE_TIMEOUT = 8.0
TLS_TIMEOUT = 6.0
MAX_BODY = 256 * 1024
MAX_REDIRECTS = 2
CACHE_TTL = 60.0
MAX_PROBES_PER_HOST_PER_MIN = 6
USER_AGENT = "ASM-SellerQuality/1.0 (+https://agentic-swarm-marketplace.com; unpaid x402 probe)"

ROUTER_WEIGHTS = {"price_rank": 0.4, "uptime_7d": 0.3, "schema_validity": 0.2, "organic_buyers_signal": 0.1}

# Single-probe weights (sum 100). Router terms that need history or peers are not_measured.
WEIGHTS = {
    "challenge": 30,
    "transport": 15,
    "payto": 20,
    "schema_validity": 20,
    "latency": 10,
    "hygiene": 5,
}

KNOWN_ASSETS = {
    "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913": {"symbol": "USDC", "decimals": 6, "network": "eip155:8453"},
    "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": {"symbol": "USDC", "decimals": 6, "network": "eip155:1"},
    "0xceba9300f2b948710d2653dd7b07f33a8b32118c": {"symbol": "USDC", "decimals": 6, "network": "eip155:42220"},
}
NETWORK_ALIASES = {
    "base": "eip155:8453",
    "base-mainnet": "eip155:8453",
    "eip155:8453": "eip155:8453",
    "base-sepolia": "eip155:84532",
    "ethereum": "eip155:1",
    "celo": "eip155:42220",
    "xrpl": "xrpl:0",
    "xrpl:0": "xrpl:0",
    "xrpl-mainnet": "xrpl:0",
    "xrpl:mainnet": "xrpl:0",
    "xrpl:1": "xrpl:1",
    "xrpl-testnet": "xrpl:1",
    "solana": "solana:mainnet",
}
EVM_ZERO = "0x" + "0" * 40
EVM_DEAD = "0x" + "0" * 36 + "dead"
XRPL_BLACKHOLES = {
    "rrrrrrrrrrrrrrrrrrrrrhoLvTp",
    "rrrrrrrrrrrrrrrrrrrrBZbvji",
    "rrrrrrrrrrrrrrrrrNAMEtxvNvQ",
    "rrrrrrrrrrrrrrrrrrrn5RM1rHd",
}
_BENCHMARK_NET = ipaddress.ip_network("198.18.0.0/15")
_EVM = re.compile(r"^0x[0-9a-fA-F]{40}$")
_INT = re.compile(r"^[0-9]+$")
_B58 = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
_PLACEHOLDER = re.compile(r"(lorem ipsum|todo:|coming soon|placeholder|not implemented|under construction)", re.I)
DISCLAIMER = (
    "Heuristic from unpaid, read-only probes of the seller's public endpoint. Not a guarantee, "
    "not an endorsement, and not investment advice. Probe failures are INCONCLUSIVE."
)

_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_HOST_HITS: dict[str, list[float]] = {}
_LOCK = threading.Lock()


class ProbeError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- input
def parse_listing(raw: Any) -> tuple[dict[str, Any] | None, str | None]:
    """Listing may be a dict or a JSON object string. Returns (listing, error)."""
    if raw in (None, ""):
        return None, None
    if isinstance(raw, Mapping):
        return dict(raw), None
    try:
        parsed = json.loads(str(raw))
    except Exception:
        return None, "listing must be a JSON object"
    if not isinstance(parsed, dict):
        return None, "listing must be a JSON object"
    return parsed, None


def _listing_url(listing: Mapping[str, Any]) -> str:
    for k in ("url", "resource", "resource_url", "resourceUrl", "endpoint"):
        v = listing.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, Mapping) and isinstance(v.get("url"), str):
            return v["url"].strip()
    return ""


def _listing_accepts(listing: Mapping[str, Any]) -> list[dict[str, Any]]:
    acc = listing.get("accepts")
    if isinstance(acc, list):
        return [a for a in acc if isinstance(a, dict)]
    flat: dict[str, Any] = {}
    for src, dst in (("payTo", "payTo"), ("pay_to", "payTo"), ("network", "network"), ("asset", "asset"),
                     ("amount", "amount"), ("maxAmountRequired", "amount"), ("price", "amount")):
        if listing.get(src) not in (None, "") and dst not in flat:
            flat[dst] = listing[src]
    return [flat] if flat else []


def parse_request(q: Mapping[str, Any] | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Validate input without any network call. Returns (target, error_body)."""
    q = dict(q or {})
    listing, lerr = parse_listing(q.get("listing"))
    if lerr:
        return None, {"error": "invalid_listing", "message": lerr + ". This request was not charged."}
    url = ""
    for n in ("url", "resource", "endpoint", "resourceUrl"):
        v = q.get(n)
        if v not in (None, ""):
            url = str(v).strip()
            break
    if not url and listing:
        url = _listing_url(listing)
    if not url:
        return None, {
            "error": "missing_url",
            "message": "Provide ?url=<x402 endpoint> or ?listing=<JSON with url>. This request was not charged.",
        }
    if len(url) > 2048:
        return None, {"error": "invalid_url", "message": "URL too long. This request was not charged."}
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None, {"error": "invalid_url", "message": "URL must be http(s)://host/... This request was not charged."}
    if parsed.username or parsed.password:
        return None, {"error": "invalid_url", "message": "URL must not contain credentials. This request was not charged."}
    if listing is None:
        flat = {k: q[k] for k in ("payTo", "pay_to", "network", "asset", "amount") if q.get(k) not in (None, "")}
        if q.get("expected_pay_to") not in (None, ""):
            flat.setdefault("payTo", q["expected_pay_to"])
        listing = flat or None
    return {"url": url, "listing": listing}, None


# ---------------------------------------------------------------- network safety
def _resolve_public(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise ProbeError(f"dns_failed: {exc}") from exc
    addrs = sorted({i[4][0] for i in infos})
    if not addrs:
        raise ProbeError("dns_failed: no addresses")
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        # 198.18.0.0/15 is the RFC 2544 benchmarking range; some sandbox egress
        # resolvers map public hosts into it. It is not a private/internal range.
        if (not ip.is_global and ip not in _BENCHMARK_NET) or ip.is_multicast:
            raise ProbeError(f"blocked_non_public_address: {host} resolves to a non-public address")
    return addrs


def _host_budget_ok(host: str) -> bool:
    now = time.time()
    with _LOCK:
        hits = [t for t in _HOST_HITS.get(host, []) if now - t < 60]
        if len(hits) >= MAX_PROBES_PER_HOST_PER_MIN:
            _HOST_HITS[host] = hits
            return False
        hits.append(now)
        _HOST_HITS[host] = hits
    return True


def tls_check(host: str, port: int = 443) -> dict[str, Any]:
    """One TLS handshake with certificate + hostname verification. No HTTP request."""
    out: dict[str, Any] = {"checked": True, "verified": False}
    try:
        _resolve_public(host, port)
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=TLS_TIMEOUT) as raw:
            with ctx.wrap_socket(raw, server_hostname=host) as tls:
                cert = tls.getpeercert() or {}
                out["tls_version"] = tls.version()
        out["verified"] = True
        na = cert.get("notAfter")
        if na:
            exp = datetime.fromtimestamp(ssl.cert_time_to_seconds(na), tz=timezone.utc)
            out["cert_expires"] = exp.strftime("%Y-%m-%dT%H:%M:%SZ")
            out["cert_days_left"] = round((exp - datetime.now(timezone.utc)).total_seconds() / 86400, 1)
        issuer = dict(x[0] for x in cert.get("issuer", ()) if x)
        if issuer.get("organizationName") or issuer.get("commonName"):
            out["cert_issuer"] = issuer.get("organizationName") or issuer.get("commonName")
    except ssl.SSLCertVerificationError as exc:
        out["error"] = f"certificate_verification_failed: {exc.verify_message or exc}"[:200]
    except ssl.SSLError as exc:
        out["error"] = f"tls_error: {exc}"[:200]
    except ProbeError as exc:
        out["error"] = str(exc)[:200]
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"tls_connect_failed: {type(exc).__name__}: {exc}"[:200]
    return out


def unpaid_get(url: str) -> dict[str, Any]:
    """GET url with no payment/auth headers. Follows at most MAX_REDIRECTS redirects,
    re-checking that every hop is http(s) to a public address."""
    chain: list[dict[str, Any]] = []
    current = url
    t0 = time.perf_counter()
    for _hop in range(MAX_REDIRECTS + 1):
        p = urlparse(current)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise ProbeError(f"redirect_to_unsupported_url: {current[:120]}")
        port = p.port or (443 if p.scheme == "https" else 80)
        _resolve_public(p.hostname, port)
        if p.scheme == "https":
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                p.hostname, port, timeout=PROBE_TIMEOUT, context=ssl.create_default_context()
            )
        else:
            conn = http.client.HTTPConnection(p.hostname, port, timeout=PROBE_TIMEOUT)
        path = (p.path or "/") + (("?" + p.query) if p.query else "")
        try:
            conn.request("GET", path, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
            resp = conn.getresponse()
            body = resp.read(MAX_BODY + 1)
            status = resp.status
            headers = {k.lower(): v for k, v in resp.getheaders()}
        except ssl.SSLError as exc:
            raise ProbeError(f"tls_error: {exc}") from exc
        except (socket.timeout, TimeoutError) as exc:
            raise ProbeError("timeout") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise ProbeError(f"connect_failed: {type(exc).__name__}: {exc}") from exc
        finally:
            conn.close()
        chain.append({"url": current, "status": status})
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            current = urljoin(current, headers["location"])
            continue
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "status": status,
            "headers": headers,
            "body": body[:MAX_BODY],
            "truncated": len(body) > MAX_BODY,
            "latency_ms": latency_ms,
            "final_url": current,
            "redirects": chain[:-1],
        }
    raise ProbeError("too_many_redirects")


# ---------------------------------------------------------------- challenge parsing
def _b64json(value: str) -> Any:
    raw = (value or "").strip()
    if not raw:
        return None
    raw += "=" * (-len(raw) % 4)
    for dec in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            return json.loads(dec(raw).decode("utf-8"))
        except Exception:
            continue
    return None


def extract_challenge(status: int, headers: Mapping[str, str], body: bytes) -> tuple[dict[str, Any] | None, str, Any]:
    parsed: Any = None
    text = body.decode("utf-8", errors="replace") if body else ""
    if text.strip():
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
    if isinstance(parsed, dict) and isinstance(parsed.get("accepts"), list):
        return parsed, "body", parsed
    for h in ("payment-required", "x-payment-required"):
        if headers.get(h):
            hdr = _b64json(headers[h])
            if isinstance(hdr, dict) and isinstance(hdr.get("accepts"), list):
                return hdr, f"header:{h}", parsed
    return None, "", parsed


def norm_network(n: Any) -> str:
    s = str(n or "").strip().lower()
    return NETWORK_ALIASES.get(s, s)


def _xrpl_valid(addr: str) -> bool:
    try:
        from xrpl.core import addresscodec

        return bool(addresscodec.is_valid_classic_address(addr))
    except Exception:
        return bool(re.match(r"^r[1-9A-HJ-NP-Za-km-z]{24,34}$", addr))


def payto_check(pay_to: Any, network: str) -> dict[str, Any]:
    addr = str(pay_to or "").strip()
    net = norm_network(network)
    out: dict[str, Any] = {"payTo": addr, "network": net}
    if not addr:
        out.update(valid=False, reason="missing payTo")
        return out
    if net.startswith("eip155:"):
        ok = bool(_EVM.match(addr))
        out["chain_family"] = "evm"
        if ok and addr != addr.lower():
            try:
                from eth_utils import is_checksum_address

                out["eip55_checksum_ok"] = bool(is_checksum_address(addr))
            except Exception:
                pass
        if addr.lower() in (EVM_ZERO, EVM_DEAD):
            out.update(valid=ok, burn=True, reason="payTo is a burn/zero address")
            return out
    elif net.startswith("xrpl"):
        ok = _xrpl_valid(addr)
        out["chain_family"] = "xrpl"
        if addr in XRPL_BLACKHOLES:
            out.update(valid=ok, burn=True, reason="payTo is an XRPL blackhole address")
            return out
    elif net.startswith("solana"):
        ok = bool(_B58.match(addr))
        out["chain_family"] = "solana"
    else:
        if _EVM.match(addr):
            ok, out["chain_family"] = True, "evm"
        elif addr.startswith("r") and _xrpl_valid(addr):
            ok, out["chain_family"] = True, "xrpl"
        else:
            ok, out["chain_family"] = False, "unknown"
        out["unknown_network"] = True
    out["valid"] = ok
    if not ok:
        if out.get("chain_family") == "evm" and addr.startswith("r"):
            out["reason"] = "payTo is an XRPL address but network is EVM"
        elif out.get("chain_family") == "xrpl" and addr.startswith("0x"):
            out["reason"] = "payTo is an EVM address but network is XRPL"
        else:
            out["reason"] = f"payTo is not a valid address for network {net or '(missing)'}"
    return out


def _amount_of(term: Mapping[str, Any]) -> str:
    for k in ("amount", "maxAmountRequired", "max_amount_required"):
        if term.get(k) not in (None, ""):
            return str(term[k]).strip()
    return ""


def _asset_of(term: Mapping[str, Any]) -> str:
    a = term.get("asset")
    if isinstance(a, Mapping):
        a = a.get("address") or a.get("asset") or ""
    return str(a or "").strip()


# ---------------------------------------------------------------- scoring
def _reason(code: str, severity: str, text: str) -> dict[str, str]:
    return {"code": code, "severity": severity, "reason": text}


def score_probe(url: str, listing: Mapping[str, Any] | None, probe: dict[str, Any] | None,
                tls: dict[str, Any] | None, probe_error: str | None = None) -> dict[str, Any]:
    """Pure scoring over probe results (no network)."""
    reasons: list[dict[str, str]] = []
    flags: list[str] = []
    hard: dict[str, Any] = {"valid_402": None, "https": None, "payto_matches_listing": None, "no_wash_trade_pattern": "not_measured"}
    comp: dict[str, float] = {k: 0.0 for k in WEIGHTS}
    parsed_url = urlparse(url)
    evidence: dict[str, Any] = {}

    https = parsed_url.scheme == "https"
    hard["https"] = https
    if not https:
        reasons.append(_reason("not_https", "fail", "Endpoint URL is not HTTPS"))
    elif tls and tls.get("verified"):
        comp["transport"] = float(WEIGHTS["transport"])
        days = tls.get("cert_days_left")
        if isinstance(days, (int, float)) and days < 14:
            comp["transport"] -= 5
            flags.append("tls_cert_expires_soon")
            reasons.append(_reason("tls_cert_expires_soon", "warn", f"TLS certificate expires in {days} days"))
        else:
            reasons.append(_reason("https_tls_ok", "pass", f"HTTPS with a valid certificate ({tls.get('tls_version', 'TLS')})"))
    elif tls and str(tls.get("error", "")).startswith(("certificate_verification_failed", "tls_error")):
        flags.append("tls_certificate_invalid")
        reasons.append(_reason("tls_certificate_invalid", "fail", str(tls.get("error", ""))[:160]))
    else:
        comp["transport"] = WEIGHTS["transport"] * 0.5
        reasons.append(_reason("tls_check_inconclusive", "info", f"TLS details unavailable: {(tls or {}).get('error', 'not checked')}"[:160]))
    evidence["tls"] = tls

    if probe_error or probe is None:
        msg = probe_error or "no probe"
        if "blocked_non_public_address" in msg:
            return _assemble(url, listing, None, None, comp, hard, reasons + [
                _reason("blocked_target", "fail", "Target resolves to a non-public address; not probed.")
            ], flags, evidence, verdict="FAIL", score=0, extra={"probe_error": msg})
        return _assemble(url, listing, None, None, comp, hard, reasons + [
            _reason("probe_failed", "info", f"Unpaid probe failed ({msg}); not scored.")
        ], flags, evidence, verdict="INCONCLUSIVE", score=None, extra={"probe_error": msg})

    status = probe["status"]
    headers = probe.get("headers") or {}
    evidence["http_status"] = status
    evidence["latency_ms"] = probe.get("latency_ms")
    if probe.get("redirects"):
        evidence["redirects"] = probe["redirects"]
        flags.append("redirected")
        reasons.append(_reason("redirected", "warn", f"Endpoint redirected {len(probe['redirects'])} time(s) to {probe.get('final_url')}"))
        final = urlparse(probe.get("final_url") or url)
        if final.scheme != "https":
            hard["https"] = False
            reasons.append(_reason("redirect_to_http", "fail", "Redirect ends on plaintext HTTP"))

    challenge, source, _body = extract_challenge(status, headers, probe.get("body") or b"")
    hyg_pen = {"v": 0}
    not_evaluable = None

    if status != 402:
        if status == 200:
            hard["valid_402"] = False
            flags.append("no_payment_required")
            reasons.append(_reason("http_200_without_payment", "fail", "Unpaid GET returned HTTP 200, so the endpoint did not issue an x402 challenge"))
        elif status in (400, 404, 405, 422):
            not_evaluable = f"Unpaid GET returned HTTP {status}; the endpoint may need query parameters or a different method. Not scored."
        elif status in (401, 403):
            hard["valid_402"] = False
            reasons.append(_reason("access_blocked", "fail", f"Unpaid GET returned HTTP {status} instead of an x402 402"))
        elif status == 429 or status >= 500:
            not_evaluable = f"Seller returned HTTP {status}; availability problem, not scored."
        else:
            hard["valid_402"] = False
            reasons.append(_reason("unexpected_status", "fail", f"Unpaid GET returned HTTP {status}, not 402"))
    elif challenge is None:
        hard["valid_402"] = False
        reasons.append(_reason("unparseable_402", "fail", "HTTP 402 without a parseable x402 challenge (no accepts in body or PAYMENT-REQUIRED header)"))
    else:
        evidence["challenge_source"] = source
        accepts = [a for a in challenge.get("accepts", []) if isinstance(a, dict)]
        evidence["x402Version"] = challenge.get("x402Version")
        if not accepts:
            hard["valid_402"] = False
            reasons.append(_reason("empty_accepts", "fail", "402 challenge has an empty accepts list"))
        else:
            hard["valid_402"] = True
            comp["challenge"] = _score_accepts(challenge, accepts, listing, hard, comp, reasons, flags, evidence, hyg_pen)

    if not_evaluable:
        return _assemble(url, listing, probe, challenge, comp, hard, reasons + [
            _reason("probe_not_evaluable", "info", not_evaluable)
        ], flags, evidence, verdict="INCONCLUSIVE", score=None)

    lat = probe.get("latency_ms")
    if isinstance(lat, (int, float)):
        if lat <= 1500:
            comp["latency"] = float(WEIGHTS["latency"])
        elif lat <= 3000:
            comp["latency"] = WEIGHTS["latency"] * 0.7
        elif lat <= 6000:
            comp["latency"] = WEIGHTS["latency"] * 0.4
        else:
            comp["latency"] = WEIGHTS["latency"] * 0.1
        if lat > 3000:
            reasons.append(_reason("slow_challenge", "warn", f"402 challenge took {lat} ms"))

    hyg = float(WEIGHTS["hygiene"]) - hyg_pen["v"]
    if probe.get("truncated"):
        hyg -= 2
        flags.append("oversized_402_body")
    if headers.get("server"):
        evidence["server"] = str(headers["server"])[:60]
    text = (probe.get("body") or b"")[:4000].decode("utf-8", errors="replace")
    if _PLACEHOLDER.search(text):
        hyg -= 3
        flags.append("placeholder_text")
        reasons.append(_reason("placeholder_text", "warn", "402 body contains placeholder text"))
    if isinstance(challenge, dict):
        res = challenge.get("resource")
        res_url = res.get("url") if isinstance(res, dict) else (res if isinstance(res, str) else "")
        if res_url:
            rh, uh = urlparse(res_url).hostname, urlparse(probe.get("final_url") or url).hostname
            evidence["resource_url"] = res_url[:200]
            if urlparse(res_url).scheme == "http":
                hyg -= 1
                flags.append("resource_url_not_https")
                reasons.append(_reason("resource_url_not_https", "warn", "Challenge advertises its resource URL as http://, not https://"))
            if rh and uh and rh.lower() != uh.lower():
                hyg -= 2
                flags.append("resource_host_mismatch")
                reasons.append(_reason("resource_host_mismatch", "warn", f"Challenge resource host {rh} differs from endpoint host {uh}"))
        if challenge.get("x402Version") not in (1, 2):
            hyg -= 1
            reasons.append(_reason("x402_version", "info", f"x402Version is {challenge.get('x402Version')!r} (expected 1 or 2)"))
    if probe.get("redirects"):
        hyg -= 2
    comp["hygiene"] = max(0.0, hyg)

    failed = [k for k in ("valid_402", "https") if hard[k] is False]
    if hard["payto_matches_listing"] is False:
        failed.append("payto_matches_listing")
    if "payto_invalid" in flags or "payto_burn" in flags:
        failed.append("payto_valid")
    if "tls_certificate_invalid" in flags:
        failed.append("tls_valid")
    raw = sum(comp.values())
    if failed:
        score = int(min(round(raw), 25))
        verdict = "FAIL"
    else:
        score = int(max(0, min(100, round(raw))))
        verdict = "PASS" if score >= 80 else ("CAUTION" if score >= 55 else "FAIL")
    return _assemble(url, listing, probe, challenge, comp, hard, reasons, flags, evidence, verdict=verdict, score=score,
                     extra={"hard_filter_failures": failed} if failed else None)


def _score_accepts(challenge, accepts, listing, hard, comp, reasons, flags, evidence, comp_hyg_penalty=None) -> float:
    comp_hyg_penalty = comp_hyg_penalty if comp_hyg_penalty is not None else {"v": 0}
    pts = 10.0  # 402 with non-empty accepts
    fields = ("scheme", "network", "asset", "payTo")
    complete = 0
    rows = []
    for a in accepts:
        missing = [f for f in fields if not (a.get(f) if f != "asset" else _asset_of(a))]
        amt = _amount_of(a)
        if not amt:
            missing.append("amount")
        complete += 1 if not missing else 0
        asset = _asset_of(a)
        row: dict[str, Any] = {
            "scheme": a.get("scheme"),
            "network": a.get("network"),
            "asset": asset,
            "payTo": a.get("payTo"),
            "amount": amt,
            "missing_fields": missing,
            "payto_check": payto_check(a.get("payTo"), a.get("network")),
        }
        known = KNOWN_ASSETS.get(asset.lower())
        if known:
            row["asset_known"] = known["symbol"]
        rows.append(row)
    evidence["accepts"] = rows
    frac = complete / len(accepts)
    pts += 20.0 * frac
    if frac == 1:
        reasons.append(_reason("accepts_complete", "pass", f"{len(accepts)} accepts entr{'y' if len(accepts) == 1 else 'ies'} with scheme, network, asset, payTo and amount"))
    else:
        miss = sorted({m for r in rows for m in r["missing_fields"]})
        reasons.append(_reason("accepts_incomplete", "warn", "accepts missing: " + ", ".join(miss)))

    valid_all = all(r["payto_check"].get("valid") for r in rows)
    burn = any(r["payto_check"].get("burn") for r in rows)
    payto_pts = 0.0
    if valid_all and not burn:
        payto_pts += 10
        reasons.append(_reason("payto_format_ok", "pass", "payTo format is valid for its network"))
    else:
        if burn:
            flags.append("payto_burn")
        if not valid_all:
            flags.append("payto_invalid")
        bad = [r["payto_check"].get("reason") for r in rows if not r["payto_check"].get("valid") or r["payto_check"].get("burn")]
        reasons.append(_reason("payto_invalid", "fail", "; ".join(b for b in bad if b) or "payTo invalid"))
    paytos = {str(r["payTo"] or "").lower() for r in rows}
    by_net: dict[str, set[str]] = {}
    for r in rows:
        by_net.setdefault(norm_network(r["network"]), set()).add(str(r["payTo"] or "").lower())
    if any(len(v) > 1 for v in by_net.values()):
        flags.append("accepts_payto_disagree")
        comp_hyg_penalty["v"] += 1
        reasons.append(_reason("accepts_payto_disagree", "warn", "accepts entries on the same network name different payTo addresses"))

    if listing:
        listed = _listing_accepts(listing)
        listed_paytos = {str(l.get("payTo") or "").strip().lower() for l in listed if l.get("payTo")}
        if listed_paytos:
            listed_nets = {norm_network(l.get("network")) for l in listed if l.get("network")}
            if listed_nets:
                cmp_paytos = {str(r["payTo"] or "").lower() for r in rows if norm_network(r["network"]) in listed_nets}
            else:
                cmp_paytos = paytos
            # Match when the listed payTo is one of the challenge payTos (on the listed network, if named).
            match = bool(cmp_paytos) and bool(cmp_paytos & listed_paytos)
            hard["payto_matches_listing"] = match
            if match:
                payto_pts += 10
                reasons.append(_reason("payto_matches_listing", "pass", "payTo matches the listing"))
            else:
                flags.append("payto_listing_mismatch")
                reasons.append(_reason("payto_listing_mismatch", "fail", f"Challenge payTo {sorted(paytos)} does not match listing payTo {sorted(listed_paytos)}"))
        else:
            payto_pts += 10 if (valid_all and not burn) else 0
            reasons.append(_reason("listing_without_payto", "info", "Listing given without a payTo; match not checked"))
        for l in listed:
            la = _amount_of(l)
            if la and _INT.match(la):
                same_net = [r for r in rows if not l.get("network") or norm_network(r["network"]) == norm_network(l.get("network"))]
                if same_net and all(_INT.match(r["amount"] or "") and int(r["amount"]) != int(la) for r in same_net):
                    flags.append("amount_differs_from_listing")
                    reasons.append(_reason("amount_differs_from_listing", "warn", f"Challenge amount {[r['amount'] for r in same_net]} differs from listing amount {la}"))
            if l.get("network") and not any(norm_network(r["network"]) == norm_network(l.get("network")) for r in rows):
                flags.append("network_differs_from_listing")
                reasons.append(_reason("network_differs_from_listing", "warn", f"No accepts entry on listed network {l.get('network')}"))
    else:
        payto_pts += 10 if (valid_all and not burn) else 0
        hard["payto_matches_listing"] = "not_checked_no_listing"
    comp["payto"] = payto_pts

    sv = 6.0 if isinstance(challenge, dict) else 0.0
    sv += 4 if challenge.get("x402Version") in (1, 2) else 0
    def _amount_ok(r) -> bool:
        amt = r["amount"] or ""
        if _INT.match(amt):
            return int(amt) > 0
        if norm_network(r["network"]).startswith("xrpl") and str(r["asset"]).upper() != "XRP":
            try:
                return float(amt) > 0
            except ValueError:
                return False
        return False

    atomic = all(_amount_ok(r) for r in rows)
    sv += 6 if atomic else 0
    if not atomic:
        flags.append("amount_not_positive_atomic")
        reasons.append(_reason("amount_not_positive_atomic", "warn", "amount is missing, zero, or not a positive atomic-unit integer (XRPL issued currencies may be decimal)"))
    known_schemes = ("exact", "upto")
    schemes_ok = all(str(r["scheme"] or "").lower() in known_schemes for r in rows)
    sv += 4 if schemes_ok else 0
    if not schemes_ok:
        reasons.append(_reason("unknown_scheme", "info", f"scheme(s) {[r['scheme'] for r in rows]} not in {list(known_schemes)}"))
    for r in rows:
        known = KNOWN_ASSETS.get(str(r["asset"]).lower())
        if known and r["amount"] and _INT.match(r["amount"]):
            usd = int(r["amount"]) / 10 ** known["decimals"]
            r["amount_usd_est"] = round(usd, 6)
            if usd > 5:
                flags.append("high_price_per_call")
                reasons.append(_reason("high_price_per_call", "warn", "Asks about $%.2f %s per call" % (usd, known["symbol"])))
        if known and known["network"] != norm_network(r["network"]) and norm_network(r["network"]).startswith("eip155"):
            flags.append("asset_network_mismatch")
            reasons.append(_reason("asset_network_mismatch", "warn", f"Asset {known['symbol']} ({known['network']}) does not match network {r['network']}"))
        if norm_network(r["network"]).startswith("xrpl") and str(r["asset"]).upper() == "XRP" and r["amount"] and _INT.match(r["amount"]):
            r["amount_xrp"] = round(int(r["amount"]) / 1e6, 6)
    comp["schema_validity"] = sv
    return pts


def _assemble(url, listing, probe, challenge, comp, hard, reasons, flags, evidence, *, verdict, score, extra=None) -> dict[str, Any]:
    measured_schema = round(comp.get("schema_validity", 0) / WEIGHTS["schema_validity"], 3) if probe and hard.get("valid_402") else None
    out: dict[str, Any] = {
        "schema": SCHEMA_ID,
        "url": url,
        "listing_provided": bool(listing),
        "score": score,
        "verdict": verdict,
        "hard_filters": hard,
        "components": {k: round(v, 2) for k, v in comp.items()},
        "component_weights": WEIGHTS,
        "router_ranking_inputs": {
            "weights": ROUTER_WEIGHTS,
            "price_rank": "not_measured (needs peer sellers in the same category)",
            "uptime_7d": "not_measured (needs probe history)",
            "schema_validity": measured_schema,
            "organic_buyers_signal": "not_measured (needs settlement history)",
        },
        "reasons": reasons,
        "flags": sorted(set(flags)),
        "evidence": evidence,
        "probe": {
            "method": "GET",
            "paid": False,
            "signed": False,
            "payment_header_sent": False,
            "requests_to_seller": (1 + len(probe.get("redirects") or [])) if probe else 0,
        },
        "disclaimer": DISCLAIMER,
        "timestamp": _now(),
    }
    if extra:
        out.update(extra)
    return out


# ---------------------------------------------------------------- entry points
ProbeFn = Callable[[str], dict[str, Any]]
TlsFn = Callable[..., dict[str, Any]]


def run_seller_quality(q: Mapping[str, Any] | None, *, probe_fn: ProbeFn | None = None, tls_fn: TlsFn | None = None) -> dict[str, Any]:
    target, err = parse_request(q)
    if err:
        return err
    assert target is not None
    url, listing = target["url"], target["listing"]
    live = probe_fn is None
    key = url + "|" + json.dumps(listing, sort_keys=True, default=str)
    now = time.time()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < CACHE_TTL and live:
        cached = dict(hit[1])
        cached["cached"] = True
        return cached
    host = urlparse(url).hostname or ""
    probe_fn = probe_fn or unpaid_get
    tls_fn = tls_fn or tls_check
    if live and not _host_budget_ok(host):
        return score_probe(url, listing, None, None, f"probe_rate_limited: more than {MAX_PROBES_PER_HOST_PER_MIN} probes of {host} in the last minute; retry later")
    tls = None
    p = urlparse(url)
    if p.scheme == "https":
        try:
            tls = tls_fn(p.hostname or "", p.port or 443)
        except Exception as exc:  # noqa: BLE001
            tls = {"checked": True, "verified": False, "error": f"tls_check_failed: {exc}"[:200]}
    probe = None
    perr = None
    try:
        probe = probe_fn(url)
    except ProbeError as exc:
        perr = str(exc)[:200]
    except Exception as exc:  # noqa: BLE001
        perr = f"{type(exc).__name__}: {exc}"[:200]
    result = score_probe(url, listing, probe, tls, perr)
    if live and result.get("verdict") != "INCONCLUSIVE" and not result.get("error"):
        _CACHE[key] = (now, result)
    return result


def prepay_validate(q: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Free 400 before settlement for bad input."""
    _t, err = parse_request(q)
    return err


def run_preview(q: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "schema": PREVIEW_SCHEMA_ID,
        "free": True,
        "paid_endpoint": PAID_PATH,
        "price_usd": float(os.getenv(PRICE_ENV) or PRICE_USD),
        "what_it_does": "Scores an x402 seller 0-100 from an unpaid GET of its endpoint, with reasons, hard filters and flags.",
        "checks": [
            "HTTP 402 with a parseable x402 challenge (body or PAYMENT-REQUIRED header)",
            "accepts entries carry scheme, network, asset, payTo, amount",
            "HTTPS with a verified TLS certificate (expiry noted)",
            "payTo format valid for its chain (EVM 0x.., XRPL classic r.., Solana base58); burn/zero/blackhole flagged",
            "payTo matches the listing when a listing or expected payTo is given",
            "challenge schema (x402Version, atomic amount, known scheme) and latency",
            "suspicious patterns: redirects, resource host mismatch, accepts disagreeing on payTo, amount/network differing from the listing, HTTP 200 without payment, placeholder text",
        ],
        "not_measured": ["uptime_7d", "organic_buyers_signal", "price_rank vs peers", "wash-trade pattern (needs settlement history)"],
        "verdicts": {
            "PASS": "score >= 80 and no hard filter failed",
            "CAUTION": "55-79",
            "FAIL": "< 55, or a hard filter failed (score capped at 25)",
            "INCONCLUSIVE": "probe failed or endpoint not evaluable; score null",
        },
        "safety": "Unpaid GET only. Never pays, never signs, never sends a payment or auth header. Public hosts only; at most a few requests per seller.",
        "input": {"url": "https://seller.example/x402/resource", "listing": "optional JSON object with url/payTo/network/amount", "payTo": "optional expected payTo"},
        "example_output_shape": {"schema": SCHEMA_ID, "score": 0, "verdict": "PASS|CAUTION|FAIL|INCONCLUSIVE", "reasons": [], "flags": []},
        "disclaimer": DISCLAIMER,
        "timestamp": _now(),
    }


def catalog_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": SKU_ID,
            "name": "x402 Seller Quality Score",
            "version": "0.1.0",
            "method": "GET",
            "path": PAID_PATH,
            "description": "Score an x402 seller 0-100 before you pay it: an unpaid probe of the endpoint checks the 402 challenge (scheme, network, asset, payTo, amount), HTTPS/TLS, payTo format and listing match, schema and latency, and flags suspicious patterns. ?url= or ?listing=<JSON>. Free preview at /xrpl/v1/seller-quality/preview.",
            "price_default": PRICE_USD,
            "price_env": PRICE_ENV,
            "tags": ("x402", "seller-quality", "trust", "xrpl", "preflight"),
            "use_cases": ("pre-payment seller check", "x402 router ranking", "supplier due diligence"),
            "expected_latency_ms": 3000,
            "status": "active",
            "input_schema": {"type": "object", "properties": {"url": {"type": "string"}, "listing": {"type": "string"}, "payTo": {"type": "string"}}},
            "output_schema": {"type": "object", "required": ["schema", "url", "score", "verdict", "reasons", "timestamp"], "properties": {"schema": {"type": "string", "const": SCHEMA_ID}, "score": {"type": ["integer", "null"]}, "verdict": {"type": "string", "enum": ["PASS", "CAUTION", "FAIL", "INCONCLUSIVE"]}}},
        }
    ]


DEFAULT_PUBLIC_ORIGIN = "https://api.agentic-swarm-marketplace.com"


def public_resource_url(path: str, env: Mapping[str, str] | None = None) -> str:
    """Public https URL a buyer should see as the 402 resource for a Base seller route.

    The Base seller sits behind Caddy and a Cloudflare tunnel, so the x402 middleware
    otherwise copies request.url (http://). Origin comes from MARKETPLACE_PUBLIC_BASE_URL or
    X402_SELLER_PUBLIC_URL (anything after /x402 is dropped); non-https values are ignored.
    """
    e = os.environ if env is None else env
    origin = (e.get("MARKETPLACE_PUBLIC_BASE_URL") or e.get("X402_SELLER_PUBLIC_URL") or "").strip()
    origin = origin.rstrip("/").split("/x402")[0].rstrip("/")
    if not origin.startswith("https://"):
        origin = DEFAULT_PUBLIC_ORIGIN
    return origin + "/" + path.lstrip("/")


def register_routes(app: Any) -> None:
    def _serve(request: Request):
        body = run_seller_quality(dict(request.query_params))
        if isinstance(body, dict) and body.get("error"):
            code = 400
            return JSONResponse(status_code=code, content=body)
        return body

    @app.get(PAID_PATH)
    async def x402_seller_quality(request: Request):
        return await run_in_threadpool(_serve, request)

    @app.get(PREVIEW_PATH)
    async def x402_seller_quality_preview(request: Request):
        return run_preview(dict(request.query_params))


if __name__ == "__main__":  # local CLI: python marketplace/skus/seller_quality.py <url> [listing-json]
    import sys

    args = sys.argv[1:]
    params: dict[str, Any] = {"url": args[0]} if args else {}
    if len(args) > 1:
        params["listing"] = args[1]
    print(json.dumps(run_seller_quality(params), indent=2, default=str))
