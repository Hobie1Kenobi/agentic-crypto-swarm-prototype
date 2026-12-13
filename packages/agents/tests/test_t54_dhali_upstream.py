"""Dhali upstream bypass: valid header skips x402; otherwise the public 402 stands."""
from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

SECRET = "dhali-test-secret"
HEADER = "x-partner-secret"
PAY_TO = "rTestDhaliUpstream000000000001"


@pytest.fixture
def seller_app(monkeypatch):
    monkeypatch.setenv("XRPL_RECEIVER_ADDRESS", PAY_TO)
    monkeypatch.setenv("T54_SELLER_NETWORK", "xrpl:0")
    monkeypatch.setenv("XRPL_FACILITATOR_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("DHALI_UPSTREAM_SECRET", raising=False)
    monkeypatch.delenv("DHALI_UPSTREAM_SECRET_HEADER", raising=False)
    from t54_xrp_quote import reset_rate_cache

    reset_rate_cache()
    monkeypatch.setattr("t54_xrp_quote.fetch_live_xrp_usd", lambda: Decimal("2"))
    from t54_seller_app import create_t54_seller_app

    return create_t54_seller_app()


def _client(app) -> TestClient:
    return TestClient(app)


def _accepts(response):
    body = response.json()
    assert body["x402Version"] == 2
    accept = body["accepts"][0]
    assert accept["scheme"] == "exact"
    assert accept["network"] == "xrpl:0"
    assert accept["payTo"] == PAY_TO
    return accept


def test_valid_secret_returns_200(seller_app, monkeypatch):
    monkeypatch.setenv("DHALI_UPSTREAM_SECRET", SECRET)
    response = _client(seller_app).get("/dhali/hello", headers={HEADER: SECRET})
    assert response.status_code == 200
    body = response.json()
    assert body["message"] == "paid"
    assert body["path"] == "/hello"
    assert SECRET not in response.text


def test_valid_secret_on_t54_prefixed_path_returns_200(seller_app, monkeypatch):
    monkeypatch.setenv("DHALI_UPSTREAM_SECRET", SECRET)
    response = _client(seller_app).get("/t54/dhali/hello", headers={HEADER: SECRET})
    assert response.status_code == 200
    assert response.json()["message"] == "paid"


def test_wrong_secret_returns_402(seller_app, monkeypatch):
    monkeypatch.setenv("DHALI_UPSTREAM_SECRET", SECRET)
    client = _client(seller_app)
    for path in ("/dhali/hello", "/t54/dhali/hello"):
        response = client.get(path, headers={HEADER: "not-the-secret"})
        assert response.status_code == 402
        assert _accepts(response)["amount"] == "1000"
        assert "payment-required" in {k.lower() for k in response.headers}


def test_missing_secret_returns_402(seller_app, monkeypatch):
    monkeypatch.setenv("DHALI_UPSTREAM_SECRET", SECRET)
    response = _client(seller_app).get("/dhali/hello")
    assert response.status_code == 402
    assert _accepts(response)["amount"] == "1000"


def test_env_unset_disables_bypass(seller_app):
    response = _client(seller_app).get("/dhali/hello", headers={HEADER: SECRET})
    assert response.status_code == 402
    assert _accepts(response)["amount"] == "1000"
    assert SECRET not in response.text


def test_blank_env_disables_bypass(seller_app, monkeypatch):
    monkeypatch.setenv("DHALI_UPSTREAM_SECRET", "   ")
    response = _client(seller_app).get("/dhali/hello", headers={HEADER: ""})
    assert response.status_code == 402


def test_public_route_stays_402_with_valid_header(seller_app, monkeypatch):
    monkeypatch.setenv("DHALI_UPSTREAM_SECRET", SECRET)
    response = _client(seller_app).get("/hello", headers={HEADER: SECRET})
    assert response.status_code == 402
    assert _accepts(response)["amount"] == "1000"


def test_custom_header_name(seller_app, monkeypatch):
    monkeypatch.setenv("DHALI_UPSTREAM_SECRET", SECRET)
    monkeypatch.setenv("DHALI_UPSTREAM_SECRET_HEADER", "X-Dhali-Upstream")
    client = _client(seller_app)
    denied = client.get("/dhali/hello", headers={HEADER: SECRET})
    assert denied.status_code == 402
    allowed = client.get("/dhali/hello", headers={"X-Dhali-Upstream": SECRET})
    assert allowed.status_code == 200
