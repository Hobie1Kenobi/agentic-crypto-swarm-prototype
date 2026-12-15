"""XRPL intelligence feed SKUs (Base USDC x402).

Read-only XRPL mainnet market data computed for agents:
  * /x402/v1/xrpl/amm-pools    AMM pool rankings (reserves, TVL, fee, LP auction slot)
  * /x402/v1/xrpl/depth        order-book depth + slippage quotes (CLOB and AMM)
  * /x402/v1/xrpl/issuer-risk  issuer / trust-line risk flags
  * /xrpl/v1/preview           free preview (no payment)

Public XRPL JSON-RPC reads only. No keys, no signing, no orders. Lookup failures
return 503 (not charged) and never fabricate data.
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

try:  # module-level so FastAPI can resolve the string annotations below
    from fastapi import Request
    from fastapi.responses import JSONResponse
    from starlette.concurrency import run_in_threadpool
except Exception:  # noqa: BLE001  (engine stays usable without FastAPI)
    Request = Any  # type: ignore[misc,assignment]
    JSONResponse = None  # type: ignore[assignment]

RPC_ENDPOINTS = (
    "https://xrplcluster.com/",
    "https://xrpl.ws/",
    "https://s2.ripple.com:51234/",
)
RLUSD_HEX = "524C555344000000000000000000000000000000"
ISSUERS = {
    "RLUSD": {"currency": RLUSD_HEX, "issuer": "rMxCKbEDwqr76QuheSUMdEGf4B9xJ8m5De", "label": "Ripple USD (RLUSD)"},
    "USD.BS": {"currency": "USD", "issuer": "rvYAfWj5gh67oV6fW32ZzP3Aw4Eubs59B", "label": "Bitstamp USD"},
    "USD.GH": {"currency": "USD", "issuer": "rhub8VRN55s94qWKDv6jmDy1pUykJzF3wq", "label": "GateHub USD"},
}
POOLS = {
    "XRP/RLUSD": "rhWTXC2m2gGGA9WozUaoMm6kLAVPb1tcS3",
    "XRP/USD.BS": "rHUpaqUPbwzKZdzQ8ZQCme18FrgW9pB4am",
    "XRP/USD.GH": "rs9ineLqrCzeAGS1bxsrW8x2n3bRJYAh3Q",
    "RLUSD/USD.BS": "rB3bK9PnHueTTabMVHedKuBzG5RSFYAUEH",
    "RLUSD/USD.GH": "r3BGAvnNuX2Yn8XxCjVLTTKmSYWeL2LFxP",
    "USD.BS/USD.GH": "rPWwcnDhvZg3x2KrW6UXRdeKMkvFQApyw6",
}
DEPTH_PAIRS = ("XRP/RLUSD", "XRP/USD.BS", "XRP/USD.GH")
_CLASSIC = re.compile(r"^r[1-9A-HJ-NP-Za-km-z]{24,34}$")
BLACKHOLES = {"rrrrrrrrrrrrrrrrrrrrrhoLvTp", "rrrrrrrrrrrrrrrrrrrrBZbvji", "rrrrrrrrrrrrrrrrrNAMEtxvNvQ", "rrrrrrrrrrrrrrrrrrrn5RM1rHd"}
DISCLAIMER = "Read-only XRPL mainnet data computed by ASM. Information only, not investment advice."
_CACHE: dict[str, tuple[float, Any]] = {}
_TTL = 20.0


class XrplLookupError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rpc(method: str, params: dict[str, Any]) -> dict[str, Any]:
    key = method + json.dumps(params, sort_keys=True)
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    body = json.dumps({"method": method, "params": [params]}).encode()
    last = ""
    for url in RPC_ENDPOINTS:  # one attempt per endpoint, no blind retries
        try:
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": "asm-xrpl-intel/1.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                res = json.load(resp).get("result", {})
            if res.get("status") == "error" or res.get("error"):
                err = res.get("error") or "error"
                if err in ("actNotFound", "actMalformed", "invalidParams", "entryNotFound"):
                    _CACHE[key] = (time.time(), res)
                    return res
                last = str(err)
                continue
            _CACHE[key] = (time.time(), res)
            return res
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {str(exc)[:80]}"
    raise XrplLookupError(f"{method} failed on all public endpoints ({last})")


def _asset(code: str) -> dict[str, str]:
    if code == "XRP":
        return {"currency": "XRP"}
    i = ISSUERS[code]
    return {"currency": i["currency"], "issuer": i["issuer"]}


def _amt(v: Any) -> float:
    if isinstance(v, str):
        return int(v) / 1e6
    return float(v.get("value", 0))


def xrp_usd_mid() -> float:
    amm = rpc("amm_info", {"amm_account": POOLS["XRP/RLUSD"]}).get("amm") or {}
    if not amm:
        raise XrplLookupError("XRP/RLUSD pool unavailable")
    return _amt(amm["amount2"]) / _amt(amm["amount"])


# ---------------- AMM pool rankings ----------------
def run_amm_pools(params: Any = None) -> dict[str, Any]:
    params = params or {}
    want = (str(params.get("pair") or "")).strip().upper()
    xrp_usd = xrp_usd_mid()
    rows = []
    for pair, acct in POOLS.items():
        if want and want != pair.upper():
            continue
        res = rpc("amm_info", {"amm_account": acct})
        amm = res.get("amm")
        if not amm:
            rows.append({"pair": pair, "amm_account": acct, "available": False})
            continue
        a, b = pair.split("/")
        r1, r2 = _amt(amm["amount"]), _amt(amm["amount2"])
        usd1 = r1 * (xrp_usd if a == "XRP" else 1.0)
        usd2 = r2 * (xrp_usd if b == "XRP" else 1.0)
        slot = amm.get("auction_slot") or {}
        rows.append({
            "pair": pair,
            "amm_account": acct,
            "available": True,
            "reserve_base": round(r1, 6),
            "reserve_quote": round(r2, 6),
            "pool_price": round(r2 / r1, 8) if r1 else None,
            "tvl_usd_est": round(usd1 + usd2, 2),
            "trading_fee_bps": round(int(amm.get("trading_fee", 0)) / 10, 2),
            "lp_tokens": float((amm.get("lp_token") or {}).get("value", 0)),
            "auction_slot": {"held": bool(slot.get("account")), "discounted_fee_bps": round(int(slot.get("discounted_fee", 0)) / 10, 2) if slot else None, "expiration": slot.get("expiration")},
            "frozen": bool(amm.get("asset_frozen") or amm.get("asset2_frozen")),
            "ledger_index": res.get("ledger_current_index") or res.get("ledger_index"),
        })
    if want and not rows:
        return {"error": "unknown_pair", "supported_pairs": list(POOLS)}
    ranked = sorted([r for r in rows if r.get("available")], key=lambda r: -r["tvl_usd_est"])
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    return {
        "schema": "asm.xrpl.amm-pools.v1",
        "sku": "xrpl-amm-pool-rankings",
        "network": "xrpl:0",
        "xrp_usd_ref": round(xrp_usd, 6),
        "xrp_usd_ref_source": "XRP/RLUSD AMM pool price (RLUSD treated as $1)",
        "pools": ranked + [r for r in rows if not r.get("available")],
        "notes": ["TVL uses the XRP/RLUSD pool price and treats USD IOUs as $1 (estimate).", "Pool universe: the major XRP, RLUSD and USD pools ASM tracks."],
        "disclaimer": DISCLAIMER,
        "timestamp": _now(),
    }


# ---------------- depth + slippage ----------------
def _book(base: str, quote: str, side: str) -> list[tuple[float, float]]:
    """Return [(price quote-per-base, base_amount)] sorted best-first."""
    if side == "asks":  # offers selling base for quote
        res = rpc("book_offers", {"taker_gets": _asset(base), "taker_pays": _asset(quote), "limit": 200})
    else:  # offers selling quote for base (bids for base)
        res = rpc("book_offers", {"taker_gets": _asset(quote), "taker_pays": _asset(base), "limit": 200})
    out = []
    for o in res.get("offers", []):
        gets = _amt(o.get("taker_gets_funded", o["TakerGets"]))
        pays = _amt(o.get("taker_pays_funded", o["TakerPays"]))
        if gets <= 0 or pays <= 0:
            continue
        if side == "asks":
            out.append((pays / gets, gets))
        else:
            out.append((gets / pays, pays))
    out.sort(key=lambda x: x[0] if side == "asks" else -x[0])
    return out


def _walk(levels: list[tuple[float, float]], quote_size: float) -> tuple[float | None, float]:
    """Spend/receive quote_size of quote currency walking levels. Returns (avg_price, filled_quote)."""
    remaining, base_total, q_total = quote_size, 0.0, 0.0
    for px, base_amt in levels:
        lvl_q = px * base_amt
        take = min(lvl_q, remaining)
        base_total += take / px
        q_total += take
        remaining -= take
        if remaining <= 1e-12:
            break
    return (q_total / base_total if base_total else None), q_total


def _amm_avg(r_base: float, r_quote: float, fee: float, quote_size: float, buy: bool) -> float | None:
    if buy:  # pay quote, get base
        if quote_size <= 0:
            return None
        dq = quote_size * (1 - fee)
        out_base = r_base * dq / (r_quote + dq)
        return quote_size / out_base if out_base else None
    # sell base for quote_size of quote
    if quote_size >= r_quote:
        return None
    need_base = r_base * quote_size / (r_quote - quote_size) / (1 - fee)
    return quote_size / need_base


def run_depth(params: Any = None) -> dict[str, Any]:
    params = params or {}
    pair = (str(params.get("pair") or "XRP/RLUSD")).strip().upper()
    if pair not in DEPTH_PAIRS:
        return {"error": "unsupported_pair", "supported_pairs": list(DEPTH_PAIRS)}
    sizes = [500.0, 5000.0, 25000.0]
    raw = str(params.get("size_usd") or "").strip()
    if raw:
        try:
            v = float(raw)
            if 1 <= v <= 1_000_000:
                sizes = sorted(set(sizes + [v]))
        except ValueError:
            pass
    base, quote = pair.split("/")
    asks, bids = _book(base, quote, "asks"), _book(base, quote, "bids")
    amm = rpc("amm_info", {"amm_account": POOLS[pair]}).get("amm") or {}
    r_base, r_quote = (_amt(amm["amount"]), _amt(amm["amount2"])) if amm else (0.0, 0.0)
    fee = int(amm.get("trading_fee", 0)) / 100000 if amm else 0.0
    best_ask = asks[0][0] if asks else None
    best_bid = bids[0][0] if bids else None
    amm_px = r_quote / r_base if r_base else None
    mid = (best_ask + best_bid) / 2 if best_ask and best_bid else amm_px
    if not mid:
        raise XrplLookupError("no order book or AMM liquidity")

    def depth_within(pct: float) -> dict[str, float]:
        ask_q = sum(p * a for p, a in asks if p <= mid * (1 + pct / 100))
        bid_q = sum(p * a for p, a in bids if p >= mid * (1 - pct / 100))
        return {"pct": pct, "asks_quote": round(ask_q, 2), "bids_quote": round(bid_q, 2)}

    def bps(px: float | None, side: str) -> float | None:
        if not px:
            return None
        return round((px / mid - 1) * 10000 if side == "buy" else (1 - px / mid) * 10000, 2)

    quotes = []
    for s in sizes:
        row: dict[str, Any] = {"size_quote": s}
        for side, levels in (("buy", asks), ("sell", bids)):
            clob_px, filled = _walk(levels, s)
            amm_p = _amm_avg(r_base, r_quote, fee, s, side == "buy") if amm else None
            clob_ok = filled >= s * 0.999
            cands = {}
            if clob_ok and clob_px:
                cands["clob"] = bps(clob_px, side)
            if amm_p:
                cands["amm"] = bps(amm_p, side)
            row[side] = {
                "clob_slippage_bps": bps(clob_px, side) if clob_ok else None,
                "clob_fillable_quote": round(filled, 2),
                "amm_slippage_bps": bps(amm_p, side),
                "best_venue": min(cands, key=lambda k: cands[k]) if cands else None,
            }
        quotes.append(row)
    return {
        "schema": "asm.xrpl.depth.v1",
        "sku": "xrpl-depth-slippage",
        "network": "xrpl:0",
        "pair": pair,
        "quote_currency": quote,
        "mid": round(mid, 8),
        "best_bid": best_bid and round(best_bid, 8),
        "best_ask": best_ask and round(best_ask, 8),
        "spread_bps": round((best_ask - best_bid) / mid * 10000, 2) if best_ask and best_bid else None,
        "amm": {"price": amm_px and round(amm_px, 8), "fee_bps": round(fee * 10000, 2), "reserve_base": round(r_base, 4), "reserve_quote": round(r_quote, 4)},
        "clob_levels": {"asks": len(asks), "bids": len(bids)},
        "depth": [depth_within(p) for p in (0.5, 1.0, 2.0)],
        "slippage": quotes,
        "notes": ["Slippage vs mid in basis points, per venue; sizes are in the quote currency (USD-like).", "CLOB uses funded amounts from the top 200 offers per side; AMM uses constant-product math with the pool fee. Venues are quoted separately, not combined."],
        "disclaimer": DISCLAIMER,
        "timestamp": _now(),
    }


# ---------------- issuer risk ----------------
_FLAGS = {
    "lsfDefaultRipple": 0x00800000,
    "lsfRequireAuth": 0x00040000,
    "lsfGlobalFreeze": 0x00400000,
    "lsfNoFreeze": 0x00200000,
    "lsfDisableMaster": 0x00100000,
    "lsfRequireDestTag": 0x00020000,
    "lsfDisallowXRP": 0x00080000,
    "lsfAllowTrustLineClawback": 0x80000000,
    "lsfDepositAuth": 0x01000000,
}


def _toml_check(domain: str, issuer: str) -> dict[str, Any]:
    if not domain or not re.fullmatch(r"[A-Za-z0-9.-]{3,253}", domain):
        return {"checked": False}
    url = f"https://{domain}/.well-known/xrp-ledger.toml"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "asm-xrpl-intel/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            text = resp.read(200_000).decode("utf-8", "replace")
        return {"checked": True, "url": url, "found": True, "lists_issuer": issuer in text}
    except Exception as exc:  # noqa: BLE001
        return {"checked": True, "url": url, "found": False, "error": type(exc).__name__}


def parse_issuer(params: Any) -> tuple[str, dict[str, Any] | None]:
    raw = str((params.get("issuer") if params is not None else "") or (params.get("account") if params is not None else "") or "").strip()
    if raw.upper() in ISSUERS:
        return ISSUERS[raw.upper()]["issuer"], None
    if not _CLASSIC.fullmatch(raw):
        return "", {
            "error": "missing_or_invalid_issuer",
            "message": "Pass ?issuer=r… (XRPL classic address) or a known code (RLUSD, USD.BS, USD.GH). This request was not charged.",
            "example": "/x402/v1/xrpl/issuer-risk?issuer=rMxCKbEDwqr76QuheSUMdEGf4B9xJ8m5De",
        }
    return raw, None


def run_issuer_risk(params: Any = None) -> dict[str, Any]:
    params = params or {}
    issuer, err = parse_issuer(params)
    if err:
        return err
    info = rpc("account_info", {"account": issuer, "ledger_index": "validated", "signer_lists": True})
    if info.get("error") == "actNotFound":
        return {"schema": "asm.xrpl.issuer-risk.v1", "sku": "xrpl-issuer-risk", "issuer": issuer, "verdict": "HIGH", "riskScore": 90,
                "flags": [{"code": "account_not_found", "severity": "high", "detail": "Account does not exist on XRPL mainnet."}],
                "disclaimer": DISCLAIMER, "timestamp": _now()}
    acct = info.get("account_data") or {}
    if not acct:
        raise XrplLookupError("account_info returned no data")
    fl = int(acct.get("Flags", 0))
    on = {k: bool(fl & v) for k, v in _FLAGS.items()}
    domain = bytes.fromhex(acct.get("Domain", "")).decode("utf-8", "replace") if acct.get("Domain") else ""
    rate = int(acct.get("TransferRate", 0) or 0)
    transfer_fee_pct = round((rate - 1_000_000_000) / 10_000_000, 4) if rate else 0.0
    regular_key = acct.get("RegularKey")
    signer_lists = info.get("signer_lists") or acct.get("signer_lists") or []
    host = re.sub(r"^[a-zA-Z]+://", "", domain).split("/")[0].strip().lower() if domain else ""
    gb = rpc("gateway_balances", {"account": issuer, "ledger_index": "validated", "strict": True})
    obligations = gb.get("obligations") or {}
    toml = _toml_check(host, issuer)

    flags: list[dict[str, str]] = []
    score = 0

    def add(code: str, sev: str, detail: str, pts: int) -> None:
        nonlocal score
        flags.append({"code": code, "severity": sev, "detail": detail})
        score += pts

    if on["lsfGlobalFreeze"]:
        add("global_freeze_active", "high", "Issuer has a global freeze on; its tokens cannot move.", 50)
    if on["lsfAllowTrustLineClawback"]:
        add("clawback_enabled", "medium", "Issuer can claw back tokens from holders.", 15)
    if not on["lsfNoFreeze"]:
        add("can_freeze", "info", "Issuer has not given up the right to freeze trust lines (normal for regulated stablecoins).", 3)
    if on["lsfRequireAuth"]:
        add("require_auth", "info", "Holders need issuer authorization.", 3)
    if not on["lsfDefaultRipple"] and obligations:
        add("default_ripple_off", "medium", "DefaultRipple off on an issuing account; rippling and DEX paths may fail.", 10)
    if transfer_fee_pct > 0:
        sev = "medium" if transfer_fee_pct >= 0.5 else "low"
        add("transfer_fee", sev, f"Issuer charges a {transfer_fee_pct}% transfer fee on every transfer.", 10 if sev == "medium" else 3)
    if not domain:
        add("no_domain", "medium", "No Domain set; identity not linked on-ledger.", 15)
    elif toml.get("checked") and not toml.get("found"):
        add("toml_unreachable", "low", "Domain set but xrp-ledger.toml could not be fetched (the site may block automated reads).", 5)
    elif toml.get("found") and not toml.get("lists_issuer"):
        add("toml_missing_issuer", "medium", "xrp-ledger.toml does not list this issuer address.", 15)
    if on["lsfDisableMaster"] and not signer_lists and (not regular_key or regular_key in BLACKHOLES):
        add("blackholed", "info", "Master key disabled with no usable regular key: settings can never change (supply fixed).", 0)
    if not obligations:
        add("no_obligations", "low", "Account has no issued token balances outstanding.", 5)
    score = min(score, 100)
    verdict = "HIGH" if score >= 50 else "MEDIUM" if score >= 20 else "LOW"
    return {
        "schema": "asm.xrpl.issuer-risk.v1",
        "sku": "xrpl-issuer-risk",
        "network": "xrpl:0",
        "issuer": issuer,
        "verdict": verdict,
        "riskScore": score,
        "flags": flags,
        "account": {
            "domain": domain or None,
            "xrp_balance": round(int(acct.get("Balance", 0)) / 1e6, 6),
            "sequence": acct.get("Sequence"),
            "owner_count": acct.get("OwnerCount"),
            "transfer_fee_pct": transfer_fee_pct,
            "tick_size": acct.get("TickSize"),
            "regular_key_set": bool(regular_key),
            "multisig": bool(signer_lists),
            "flags": on,
        },
        "obligations": {k: float(v) for k, v in obligations.items()},
        "toml": toml,
        "notes": ["Score is a heuristic of on-ledger settings and domain verification; lookup failures return 503 and are never scored."],
        "disclaimer": DISCLAIMER,
        "timestamp": _now(),
    }


# ---------------- preview (free) ----------------
def run_preview(params: Any = None) -> dict[str, Any]:
    pools = run_amm_pools({})
    top = [{"rank": p["rank"], "pair": p["pair"], "tvl_usd_est": p["tvl_usd_est"]} for p in pools["pools"] if p.get("available")][:3]
    import sys
    from pathlib import Path

    agents = Path(__file__).resolve().parents[2] / "packages" / "agents"
    if str(agents) not in sys.path:
        sys.path.insert(0, str(agents))
    from t54_xrp_quote import current_xrp_usd, drops_for_usd

    rate, source = current_xrp_usd()
    paid = []
    for s in catalog_rows():
        usd = s["price_default"]
        paid.append({
            "id": s["id"],
            "path": s["path"],
            "price_usd": float(usd),
            "price_drops": drops_for_usd(usd, rate),
            "drops": "dynamic",
        })
    return {
        "schema": "asm.xrpl.preview.v1",
        "free": True,
        "xrp_usd_ref": float(rate),
        "xrp_usd_ref_source": source,
        "top_pools": top,
        "paid_skus": paid,
        "disclaimer": DISCLAIMER,
        "timestamp": _now(),
    }


# ---------------- catalog + wiring ----------------
SKU_IDS = ("xrpl-amm-pool-rankings", "xrpl-depth-slippage", "xrpl-issuer-risk")

def catalog_rows() -> list[dict[str, Any]]:
    """Metadata for config.base_x402_skus.MarketplaceSku (minus network/asset/receiver)."""
    return [
        {
            "id": "xrpl-amm-pool-rankings",
            "name": "XRPL AMM Pool Rankings",
            "version": "1.0.0",
            "method": "GET",
            "path": "/x402/v1/xrpl/amm-pools",
            "description": "Live XRPL mainnet AMM pool rankings for the major XRP, RLUSD and USD pools: reserves, pool price, estimated TVL in USD, trading fee, LP token supply, auction-slot status and freeze state. Optional ?pair=XRP/RLUSD. Free preview at /xrpl/v1/preview.",
            "price_default": "0.025",
            "price_env": "X402_XRPL_AMM_POOLS_PRICE",
            "tags": ("xrpl", "amm", "defi", "rlusd", "market-data"),
            "use_cases": ("pool selection", "liquidity research", "treasury routing"),
            "expected_latency_ms": 2500,
            "status": "active",
            "input_schema": {"type": "object", "properties": {"pair": {"type": "string", "enum": list(POOLS)}}},
            "output_schema": {"type": "object", "required": ["schema", "pools", "timestamp"], "properties": {"schema": {"type": "string", "const": "asm.xrpl.amm-pools.v1"}, "pools": {"type": "array"}}},
            "example_request": {"pair": "XRP/RLUSD"},
            "example_response": {"schema": "asm.xrpl.amm-pools.v1", "pools": [{"rank": 1, "pair": "XRP/RLUSD", "tvl_usd_est": 3240000.0, "trading_fee_bps": 31.5}]},
        },
        {
            "id": "xrpl-depth-slippage",
            "name": "XRPL Depth and Slippage Quote",
            "version": "1.0.0",
            "method": "GET",
            "path": "/x402/v1/xrpl/depth",
            "description": "XRPL mainnet DEX order-book depth and slippage quotes for XRP/RLUSD, XRP/USD.BS or XRP/USD.GH: mid, spread, depth within 0.5/1/2%, and buy/sell slippage in bps at $500/$5k/$25k (plus optional ?size_usd=) for the CLOB and the AMM separately, with the cheaper venue named.",
            "price_default": "0.035",
            "price_env": "X402_XRPL_DEPTH_PRICE",
            "tags": ("xrpl", "dex", "orderbook", "slippage", "rlusd"),
            "use_cases": ("pre-trade sizing", "venue choice", "treasury execution planning"),
            "expected_latency_ms": 3000,
            "status": "active",
            "input_schema": {"type": "object", "properties": {"pair": {"type": "string", "enum": list(DEPTH_PAIRS), "default": "XRP/RLUSD"}, "size_usd": {"type": "number"}}},
            "output_schema": {"type": "object", "required": ["schema", "pair", "mid", "slippage", "timestamp"], "properties": {"schema": {"type": "string", "const": "asm.xrpl.depth.v1"}}},
            "example_request": {"pair": "XRP/RLUSD", "size_usd": 10000},
            "example_response": {"schema": "asm.xrpl.depth.v1", "pair": "XRP/RLUSD", "spread_bps": 9.2},
        },
        {
            "id": "xrpl-issuer-risk",
            "name": "XRPL Issuer Risk Flags",
            "version": "1.0.0",
            "method": "GET",
            "path": "/x402/v1/xrpl/issuer-risk",
            "description": "Risk flags for any XRPL token issuer (?issuer=r… or RLUSD / USD.BS / USD.GH): global freeze, clawback, freeze rights, transfer fee, DefaultRipple, domain and xrp-ledger.toml verification, blackhole status and outstanding obligations, with a LOW / MEDIUM / HIGH heuristic score. Invalid input returns a free 400.",
            "price_default": "0.045",
            "price_env": "X402_XRPL_ISSUER_RISK_PRICE",
            "tags": ("xrpl", "issuer", "risk", "trustline", "compliance"),
            "use_cases": ("token due diligence", "trust-line screening", "counterparty check"),
            "expected_latency_ms": 4000,
            "status": "active",
            "input_schema": {"type": "object", "properties": {"issuer": {"type": "string", "description": "XRPL classic address or RLUSD / USD.BS / USD.GH"}}, "required": ["issuer"]},
            "output_schema": {"type": "object", "required": ["schema", "issuer", "verdict", "riskScore", "flags", "timestamp"], "properties": {"schema": {"type": "string", "const": "asm.xrpl.issuer-risk.v1"}, "verdict": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH"]}}},
            "example_request": {"issuer": "rMxCKbEDwqr76QuheSUMdEGf4B9xJ8m5De"},
            "example_response": {"schema": "asm.xrpl.issuer-risk.v1", "verdict": "LOW", "riskScore": 18},
        },
    ]


def prepay_validate(path: str, query: Any) -> dict[str, Any] | None:
    """Free 400 before settlement for bad input."""
    if path.endswith("/seller-quality"):
        from marketplace.skus.seller_quality import prepay_validate as _sq_prepay

        return _sq_prepay(query)
    if path.endswith("/issuer-risk"):
        _, err = parse_issuer(query)
        return err
    if path.endswith("/depth"):
        pair = str(query.get("pair") or "XRP/RLUSD").strip().upper()
        if pair not in DEPTH_PAIRS:
            return {"error": "unsupported_pair", "message": "This request was not charged.", "supported_pairs": list(DEPTH_PAIRS)}
    if path.endswith("/amm-pools"):
        pair = str(query.get("pair") or "").strip().upper()
        if pair and pair not in POOLS:
            return {"error": "unknown_pair", "message": "This request was not charged.", "supported_pairs": list(POOLS)}
    return None


def register_routes(app: Any, with_next_actions: Callable[[str, dict], dict] | None = None) -> None:
    wrap = with_next_actions or (lambda _sid, body: body)

    def _serve(fn: Callable[[Any], dict], sku_id: str, request: Request):
        try:
            body = fn(dict(request.query_params))
        except XrplLookupError as exc:
            return JSONResponse(status_code=503, content={"error": "xrpl_lookup_failed", "detail": str(exc)[:200], "message": "Public XRPL lookup failed. Not charged."})
        if isinstance(body, dict) and body.get("error"):
            return JSONResponse(status_code=400, content=body)
        return wrap(sku_id, body) if sku_id else body

    @app.get("/x402/v1/xrpl/amm-pools")
    async def xrpl_amm_pools(request: Request):
        return await run_in_threadpool(_serve, run_amm_pools, "xrpl-amm-pool-rankings", request)

    @app.get("/x402/v1/xrpl/depth")
    async def xrpl_depth(request: Request):
        return await run_in_threadpool(_serve, run_depth, "xrpl-depth-slippage", request)

    @app.get("/x402/v1/xrpl/issuer-risk")
    async def xrpl_issuer_risk(request: Request):
        return await run_in_threadpool(_serve, run_issuer_risk, "xrpl-issuer-risk", request)

    @app.get("/xrpl/v1/preview")
    async def xrpl_preview(request: Request):
        return await run_in_threadpool(_serve, run_preview, "", request)
