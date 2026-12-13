"""XRP prices on the T54 rail for the XRPL intelligence feed.

Unpaid calls stop at HTTP 402. Invalid input is a free 400. No wallet seed is used.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PAY_TO = "rTestXrplIntelT54Seller000000001"
AGENTS = Path(__file__).resolve().parents[1]
REPO = AGENTS.parents[1]


@pytest.fixture
def seller_app(monkeypatch):
    monkeypatch.setenv("XRPL_RECEIVER_ADDRESS", PAY_TO)
    monkeypatch.setenv("T54_SELLER_NETWORK", "xrpl:0")
    monkeypatch.setenv("XRPL_FACILITATOR_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("T54_SELLER_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("T54_SELLER_SKUS_JSON", str(AGENTS / "config" / "t54_seller_skus.json"))
    from t54_seller_app import create_t54_seller_app

    return create_t54_seller_app()


def _accepts(response):
    body = response.json()
    assert body["x402Version"] == 2
    accept = body["accepts"][0]
    assert accept["scheme"] == "exact"
    assert accept["network"] == "xrpl:0"
    assert accept["asset"] == "XRP"
    assert accept["payTo"] == PAY_TO
    return accept, body


def test_catalog_drops_match_usdc_and_json():
    import sys

    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from marketplace.skus.xrpl_intel import catalog_rows, t54_drop_prices

    prices = t54_drop_prices()
    raw = json.loads((AGENTS / "config" / "t54_seller_skus.json").read_text(encoding="utf-8"))
    by_id = {row["sku_id"]: row for row in raw["skus"]}
    usdc = {row["id"]: row["price_default"] for row in catalog_rows()}
    assert usdc == {
        "xrpl-amm-pool-rankings": "0.025",
        "xrpl-depth-slippage": "0.035",
        "xrpl-issuer-risk": "0.045",
    }
    for sku_id, drops in prices.items():
        assert by_id[sku_id]["price_drops"] == drops
        assert by_id[sku_id]["path"] in {
            "/x402/v1/xrpl/amm-pools",
            "/x402/v1/xrpl/depth",
            "/x402/v1/xrpl/issuer-risk",
        }


def test_unpaid_intel_paths_return_402_with_public_resource(seller_app):
    client = TestClient(seller_app)
    expected = {
        "/x402/v1/xrpl/amm-pools": ("10000", "/t54/x402/v1/xrpl/amm-pools"),
        "/x402/v1/xrpl/depth": ("14000", "/t54/x402/v1/xrpl/depth"),
        "/x402/v1/xrpl/issuer-risk?issuer=RLUSD": ("18000", "/t54/x402/v1/xrpl/issuer-risk"),
    }
    for path, (drops, resource_suffix) in expected.items():
        response = client.get(path)
        assert response.status_code == 402, path
        accept, body = _accepts(response)
        assert accept["amount"] == drops
        assert body["resource"]["url"].endswith(resource_suffix)
        assert "/t54/" in body["resource"]["url"]


def test_invalid_input_is_free_400(seller_app):
    client = TestClient(seller_app)
    bad_issuer = client.get("/x402/v1/xrpl/issuer-risk", params={"issuer": "nope"})
    assert bad_issuer.status_code == 400
    assert bad_issuer.json()["error"] == "missing_or_invalid_issuer"
    assert "accepts" not in bad_issuer.json()

    bad_pair = client.get("/x402/v1/xrpl/depth", params={"pair": "BTC/XRP"})
    assert bad_pair.status_code == 400
    assert bad_pair.json()["error"] == "unsupported_pair"

    unknown_pool = client.get("/x402/v1/xrpl/amm-pools", params={"pair": "FOO/BAR"})
    assert unknown_pool.status_code == 400
    assert unknown_pool.json()["error"] == "unknown_pair"


def test_preview_is_not_a_t54_paid_route(seller_app):
    response = TestClient(seller_app).get("/xrpl/v1/preview")
    assert response.status_code == 404


def test_public_t54_prefix_reaches_the_same_402(seller_app):
    response = TestClient(seller_app).get("/t54/x402/v1/xrpl/amm-pools")
    assert response.status_code == 402
    accept, body = _accepts(response)
    assert accept["amount"] == "10000"
    assert body["resource"]["url"] == "https://api.agentic-swarm-marketplace.com/t54/x402/v1/xrpl/amm-pools"

    hello = TestClient(seller_app).get("/t54/hello")
    assert hello.status_code == 402
    accept, body = _accepts(hello)
    assert accept["amount"] == "1000"
    assert body["resource"]["url"].endswith("/t54/hello")


def test_existing_hello_402_unchanged(seller_app):
    response = TestClient(seller_app).get("/hello")
    assert response.status_code == 402
    accept, body = _accepts(response)
    assert accept["amount"] == "1000"
    assert body["resource"]["url"].endswith("/t54/hello")
