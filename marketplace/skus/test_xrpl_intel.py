"""Offline tests for XRPL intel SKUs (RPC mocked; no network)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from marketplace.skus import xrpl_intel as x  # noqa: E402

RL = {"currency": x.RLUSD_HEX, "issuer": x.ISSUERS["RLUSD"]["issuer"]}


def _fake_rpc(method, params):
    if method == "amm_info":
        acct = params["amm_account"]
        if acct == x.POOLS["XRP/RLUSD"]:
            return {"amm": {"amount": str(2_000_000 * 10**6), "amount2": dict(RL, value="1600000"), "trading_fee": 315, "lp_token": {"value": "100"}}}
        return {"amm": {"amount": str(10_000 * 10**6), "amount2": {"currency": "USD", "issuer": "rX", "value": "8000"}, "trading_fee": 500, "lp_token": {"value": "5"}}}
    if method == "book_offers":
        gets = params["taker_gets"]
        if gets.get("currency") == "XRP":  # asks: sell XRP for RLUSD
            return {"offers": [{"TakerGets": str(1000 * 10**6), "TakerPays": dict(RL, value="801")}, {"TakerGets": str(100000 * 10**6), "TakerPays": dict(RL, value="81000")}]}
        return {"offers": [{"TakerGets": dict(RL, value="799"), "TakerPays": str(1000 * 10**6)}, {"TakerGets": dict(RL, value="79000"), "TakerPays": str(100000 * 10**6)}]}
    if method == "account_info":
        return {"account_data": {"Flags": 0x80000000 | 0x00800000 | 0x00100000, "Domain": "68747470733A2F2F726970706C652E636F6D2F", "Balance": "50000000"}, "signer_lists": [{}]}
    if method == "gateway_balances":
        return {"obligations": {x.RLUSD_HEX: "1000"}}
    raise AssertionError(method)


def setup_function(_fn):
    x._CACHE.clear()
    x.rpc = _fake_rpc  # type: ignore[assignment]
    x._toml_check = lambda host, issuer: {"checked": True, "found": True, "lists_issuer": True}  # type: ignore[assignment]


def test_amm_pools_ranked_by_tvl():
    out = x.run_amm_pools({})
    assert out["schema"] == "asm.xrpl.amm-pools.v1"
    assert out["pools"][0]["pair"] == "XRP/RLUSD" and out["pools"][0]["rank"] == 1
    assert abs(out["xrp_usd_ref"] - 0.8) < 1e-9
    assert out["pools"][0]["trading_fee_bps"] == 31.5


def test_depth_quotes_both_venues():
    out = x.run_depth({"pair": "XRP/RLUSD", "size_usd": "1000"})
    assert out["schema"] == "asm.xrpl.depth.v1"
    assert out["best_ask"] > out["best_bid"]
    row = out["slippage"][0]
    assert row["buy"]["best_venue"] in ("clob", "amm")


def test_issuer_risk_flags_and_no_blackhole_with_multisig():
    out = x.run_issuer_risk({"issuer": "RLUSD"})
    codes = {f["code"] for f in out["flags"]}
    assert "clawback_enabled" in codes and "blackholed" not in codes
    assert out["verdict"] in ("LOW", "MEDIUM", "HIGH")
    assert out["account"]["domain"] == "https://ripple.com/"


def test_prepay_validation_is_free_400_shape():
    assert x.prepay_validate("/x402/v1/xrpl/issuer-risk", {"issuer": "nope"})["error"] == "missing_or_invalid_issuer"
    assert x.prepay_validate("/x402/v1/xrpl/depth", {"pair": "BTC/XRP"})["error"] == "unsupported_pair"
    assert x.prepay_validate("/x402/v1/xrpl/amm-pools", {}) is None


def test_catalog_prices_unique_and_paths():
    rows = x.catalog_rows()
    assert [r["path"] for r in rows] == ["/x402/v1/xrpl/amm-pools", "/x402/v1/xrpl/depth", "/x402/v1/xrpl/issuer-risk"]
    assert [r["price_default"] for r in rows] == ["0.025", "0.035", "0.045"]


def test_preview_is_free_and_quotes_drops_from_the_amm_mid():
    import sys
    from pathlib import Path

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    agents = Path(__file__).resolve().parents[2] / "packages" / "agents"
    if str(agents) not in sys.path:
        sys.path.insert(0, str(agents))
    from t54_xrp_quote import drops_for_usd, reset_rate_cache

    reset_rate_cache()
    app = FastAPI()
    x.register_routes(app)
    preview = TestClient(app).get("/xrpl/v1/preview")
    assert preview.status_code == 200
    body = preview.json()
    assert body["free"] is True
    assert body["xrp_usd_ref"] == 0.8
    assert body["xrp_usd_ref_source"] == "live"
    assert [s["price_usd"] for s in body["paid_skus"]] == [0.025, 0.035, 0.045]
    assert [s["price_drops"] for s in body["paid_skus"]] == [
        drops_for_usd("0.025", "0.8"),
        drops_for_usd("0.035", "0.8"),
        drops_for_usd("0.045", "0.8"),
    ]
    assert "payment" not in {k.lower() for k in preview.headers}
