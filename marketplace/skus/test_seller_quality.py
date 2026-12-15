"""x402 seller quality score: offline tests (probe and TLS mocked, no network)."""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from marketplace.skus import seller_quality as sq  # noqa: E402

BASE_PAYTO = "0x408f39B19266022FeC03076091e59D1f4f163658"
XRPL_PAYTO = "rHyLmYewCQABAx6MMRBBuYYUUYWve2E1Lf"
URL = "https://seller.example/x402/v1/thing"
TLS_OK = {"checked": True, "verified": True, "tls_version": "TLSv1.3", "cert_days_left": 60}


def challenge(network="eip155:8453", pay_to=BASE_PAYTO, amount="25000", asset="0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", **extra):
    term = {"scheme": "exact", "network": network, "asset": asset, "payTo": pay_to, "amount": amount, "maxTimeoutSeconds": 300}
    term.update(extra)
    return {"x402Version": 2, "resource": {"url": URL}, "accepts": [term]}


def probe(status=402, body=None, headers=None, latency=200.0, redirects=None, final=None):
    raw = b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    return {"status": status, "headers": headers or {}, "body": raw, "truncated": False, "latency_ms": latency,
            "final_url": final or URL, "redirects": redirects or []}


def run(p, tls=TLS_OK, params=None, err=None):
    def pf(_url):
        if err:
            raise sq.ProbeError(err)
        return p
    return sq.run_seller_quality(params or {"url": URL}, probe_fn=pf, tls_fn=lambda *a: tls)


def test_good_base_seller_passes():
    r = run(probe(body=challenge()))
    assert r["verdict"] == "PASS" and r["score"] >= 90
    assert r["hard_filters"]["valid_402"] is True
    assert r["probe"]["paid"] is False and r["probe"]["signed"] is False
    assert r["evidence"]["accepts"][0]["amount_usd_est"] == 0.025


def test_good_xrpl_seller_passes_with_header_challenge():
    ch = challenge(network="xrpl:0", pay_to=XRPL_PAYTO, amount="33610", asset="XRP")
    hdr = base64.b64encode(json.dumps(ch).encode()).decode()
    r = run(probe(body=b"", headers={"payment-required": hdr}))
    assert r["verdict"] == "PASS"
    assert r["evidence"]["challenge_source"] == "header:payment-required"
    assert r["evidence"]["accepts"][0]["amount_xrp"] == 0.03361


def test_multichain_accepts_do_not_flag_payto_disagreement():
    ch = challenge()
    ch["accepts"].append({"scheme": "exact", "network": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
                          "asset": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
                          "payTo": "EjwKsavtpL4MeboquZgFerQy6voUbKqJv5TyukEH8vPN", "amount": "1000"})
    r = run(probe(body=ch))
    assert "accepts_payto_disagree" not in r["flags"]
    assert r["verdict"] == "PASS"


def test_xrpl_iou_decimal_amount_is_valid():
    ch = challenge(network="xrpl:0", pay_to=XRPL_PAYTO, amount="0.001", asset="524C555344000000000000000000000000000000")
    r = run(probe(body=ch))
    assert "amount_not_positive_atomic" not in r["flags"]


def test_http_200_without_payment_fails():
    r = run(probe(status=200, body={"ok": True}))
    assert r["verdict"] == "FAIL" and r["score"] <= 25
    assert "no_payment_required" in r["flags"]


def test_unparseable_402_fails_hard_filter():
    r = run(probe(body=b"payment required"))
    assert r["verdict"] == "FAIL" and r["hard_filters"]["valid_402"] is False


def test_vercel_style_non_x402_402_fails():
    r = run(probe(body={"error": {"code": "402", "message": "Payment required"}}))
    assert r["verdict"] == "FAIL"


def test_plain_http_fails_https_filter():
    r = run(probe(body=challenge(), final="http://seller.example/x402/v1/thing"), tls=None, params={"url": "http://seller.example/x402/v1/thing"})
    assert r["verdict"] == "FAIL" and r["hard_filters"]["https"] is False


def test_invalid_tls_certificate_fails():
    r = run(probe(body=challenge()), tls={"checked": True, "verified": False, "error": "certificate_verification_failed: Hostname mismatch"})
    assert r["verdict"] == "FAIL" and "tls_certificate_invalid" in r["flags"]


def test_bad_payto_for_chain_fails():
    r = run(probe(body=challenge(pay_to=XRPL_PAYTO)))
    assert r["verdict"] == "FAIL" and "payto_invalid" in r["flags"]


def test_xrpl_bad_checksum_fails():
    r = run(probe(body=challenge(network="xrpl:0", pay_to="rHyLmYewCQABAx6MMRBBuYYUUYWve2E1Lg", asset="XRP")))
    assert r["verdict"] == "FAIL" and "payto_invalid" in r["flags"]


def test_burn_payto_fails():
    r = run(probe(body=challenge(pay_to="0x" + "0" * 40)))
    assert r["verdict"] == "FAIL" and "payto_burn" in r["flags"]


def test_listing_payto_match_and_mismatch():
    ok = run(probe(body=challenge()), params={"url": URL, "listing": json.dumps({"payTo": BASE_PAYTO.lower(), "network": "base"})})
    assert ok["hard_filters"]["payto_matches_listing"] is True and ok["verdict"] == "PASS"
    bad = run(probe(body=challenge()), params={"url": URL, "payTo": "0x" + "1" * 40})
    assert bad["hard_filters"]["payto_matches_listing"] is False
    assert bad["verdict"] == "FAIL" and bad["score"] <= 25


def test_listing_url_used_when_url_missing():
    target, err = sq.parse_request({"listing": json.dumps({"resource": URL, "payTo": BASE_PAYTO})})
    assert err is None and target["url"] == URL


def test_amount_differs_from_listing_is_flagged_not_failed():
    r = run(probe(body=challenge()), params={"url": URL, "listing": json.dumps({"payTo": BASE_PAYTO, "amount": "10000"})})
    assert "amount_differs_from_listing" in r["flags"] and r["verdict"] in ("PASS", "CAUTION")


def test_missing_accepts_fields_lower_score():
    ch = challenge()
    del ch["accepts"][0]["asset"]
    r = run(probe(body=ch))
    assert r["components"]["challenge"] < 30
    assert any(x["code"] == "accepts_incomplete" for x in r["reasons"])


def test_slow_latency_reduces_score():
    fast = run(probe(body=challenge(), latency=300))
    slow = run(probe(body=challenge(), latency=7000))
    assert slow["score"] < fast["score"]


def test_probe_failure_is_inconclusive():
    r = run(None, err="timeout")
    assert r["verdict"] == "INCONCLUSIVE" and r["score"] is None


def test_private_target_blocked():
    r = run(None, err="blocked_non_public_address: localhost resolves to a non-public address")
    assert r["verdict"] == "FAIL" and r["score"] == 0


def test_not_evaluable_status_is_inconclusive():
    for st in (400, 405, 503, 429):
        r = run(probe(status=st, body={}))
        assert r["verdict"] == "INCONCLUSIVE" and r["score"] is None


def test_redirect_flagged():
    r = run(probe(body=challenge(), redirects=[{"url": URL, "status": 302}]))
    assert "redirected" in r["flags"]


@pytest.mark.parametrize("params,code", [
    ({}, "missing_url"),
    ({"url": "ftp://seller.example/x"}, "invalid_url"),
    ({"url": "https://user:pw@seller.example/x"}, "invalid_url"),
    ({"url": URL, "listing": "not json"}, "invalid_listing"),
    ({"listing": json.dumps({"payTo": BASE_PAYTO})}, "missing_url"),
])
def test_bad_input(params, code):
    assert sq.prepay_validate(params)["error"] == code
    assert sq.run_seller_quality(params)["error"] == code


def test_real_probe_refuses_private_hosts():
    with pytest.raises(sq.ProbeError, match="blocked_non_public_address"):
        sq.unpaid_get("http://127.0.0.1:9/x")
    with pytest.raises(sq.ProbeError, match="blocked_non_public_address"):
        sq.unpaid_get("http://localhost:9/x")


def test_preview_shape():
    p = sq.run_preview()
    assert p["free"] is True and p["paid_endpoint"] == sq.PAID_PATH
    assert p["price_usd"] == 0.02


def test_score_bounds():
    r = run(probe(body=challenge()))
    assert 0 <= r["score"] <= 100
    assert sum(sq.WEIGHTS.values()) == 100


def test_public_resource_url_is_https():
    assert sq.public_resource_url("/x402/v1/xrpl/depth", {}) == "https://api.agentic-swarm-marketplace.com/x402/v1/xrpl/depth"
    env = {"X402_SELLER_PUBLIC_URL": "https://seller.example/x402/v1/query"}
    assert sq.public_resource_url("/x402/v1/xrpl/depth", env) == "https://seller.example/x402/v1/xrpl/depth"
    env = {"MARKETPLACE_PUBLIC_BASE_URL": "http://127.0.0.1:8043"}
    assert sq.public_resource_url("x402/v1/xrpl/depth", env).startswith("https://")
