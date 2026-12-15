"""xrpl_seller_quality MCP tool and T54 route: unpaid calls return the 402 challenge (PR #36 behavior)."""
from __future__ import annotations

import asyncio
import base64
import importlib.util
import io
import json
import sys
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
AGENTS = REPO / "packages" / "agents"
PATH = "/x402/v1/xrpl/seller-quality"
PAY_TO = "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh"


def _server():
    spec = importlib.util.spec_from_file_location("asm_mcp_server_seller_quality", REPO / "scripts" / "mcp_server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _refuse(*_a, **_k):
    raise AssertionError("server must not sign or pay")


def _arm(monkeypatch, server):
    monkeypatch.setattr(server, "_pay_fn", _refuse)
    monkeypatch.setenv("T54_SELLER_PUBLIC_BASE_URL", "http://t54.test")
    monkeypatch.setenv("MARKETPLACE_PUBLIC_BASE_URL", "https://seller.test")
    monkeypatch.delenv("X402_SELLER_PUBLIC_URL", raising=False)


def _install(monkeypatch, status, body, header_challenge=None):
    seen = []

    def _open(req, timeout=None):
        seen.append(req)
        sent = {k.lower() for k, _ in req.header_items()}
        assert not sent & {"payment-signature", "x-payment", "authorization"}
        hdrs = None
        if header_challenge is not None:
            import email.message

            hdrs = email.message.Message()
            hdrs["payment-required"] = base64.b64encode(json.dumps(header_challenge).encode()).decode()
        raise urllib.error.HTTPError(req.full_url, status, "status", hdrs, io.BytesIO(body))

    monkeypatch.setattr(urllib.request, "urlopen", _open)
    return seen


def _challenge(network, amount, pay_to):
    return {"x402Version": 2, "accepts": [{"scheme": "exact", "network": network, "amount": amount,
                                          "asset": "XRP" if network == "xrpl:0" else "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                                          "payTo": pay_to}]}


def test_surface_lists_new_tools():
    if str(AGENTS) not in sys.path:
        sys.path.insert(0, str(AGENTS))
    from mcp_public_surface import public_tool_names

    assert "xrpl_seller_quality" in public_tool_names()
    assert "xrpl_seller_quality_preview" in public_tool_names()


def test_unpaid_calls_return_402_on_both_rails_and_forward_params(monkeypatch):
    server = _server()
    _arm(monkeypatch, server)
    params = {"url": "https://target.example/x", "payTo": "0xabc"}
    seen = _install(monkeypatch, 402, json.dumps(_challenge("xrpl:0", "15000", PAY_TO)).encode())
    out = server.call_seller_quality_http(params, "xrp")
    assert out["status"] == 402 and out["paid"] is False
    assert out["challenge"]["accepts"][0]["amount"] == "15000"
    assert seen[0].full_url.startswith("http://t54.test" + PATH + "?")
    assert "url=https%3A%2F%2Ftarget.example%2Fx" in seen[0].full_url and "payTo=0xabc" in seen[0].full_url

    ch = _challenge("eip155:8453", "20000", "0x408f39B19266022FeC03076091e59D1f4f163658")
    seen = _install(monkeypatch, 402, b"{}", header_challenge=ch)
    out = server.call_seller_quality_http(params, "usdc")
    assert out["status"] == 402 and out["challenge"]["accepts"][0]["amount"] == "20000"
    assert seen[0].full_url.startswith("https://seller.test" + PATH)


def test_tool_result_is_the_unpaid_402(monkeypatch):
    pytest.importorskip("mcp")
    server = _server()
    _arm(monkeypatch, server)
    mcp = server._build_fastmcp()
    ch = _challenge("xrpl:0", "15000", PAY_TO)
    _install(monkeypatch, 402, json.dumps(ch).encode())

    async def _run():
        tool = mcp._tool_manager.get_tool("xrpl_seller_quality")
        assert tool is not None
        assert mcp._tool_manager.get_tool("xrpl_seller_quality_preview") is not None
        return await tool.run({"url": "https://target.example/x"}, convert_result=True)

    res = asyncio.run(_run())
    assert res.isError is True
    assert res.structuredContent["accepts"][0]["payTo"] == PAY_TO


def test_paid_result_passes_through(monkeypatch):
    server = _server()
    _arm(monkeypatch, server)

    def _open(req, timeout=None):
        class R(io.BytesIO):
            status = 200
            headers = {}
        return R(json.dumps({"schema": "asm.x402.seller-quality.v1", "score": 97, "verdict": "PASS"}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", _open)
    out = server.call_seller_quality_http({"url": "https://target.example/x"}, "xrp")
    assert out["status"] == 200 and out["body"]["score"] == 97
    res = server.render_xrpl_intel_tool_result(out)
    assert res.isError is False


@pytest.fixture
def seller_app(monkeypatch):
    monkeypatch.setenv("XRPL_RECEIVER_ADDRESS", PAY_TO)
    monkeypatch.setenv("T54_SELLER_NETWORK", "xrpl:0")
    monkeypatch.setenv("XRPL_FACILITATOR_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("T54_SELLER_PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("T54_SELLER_SKUS_JSON", str(AGENTS / "config" / "t54_seller_skus.json"))
    from t54_xrp_quote import reset_rate_cache

    reset_rate_cache()
    monkeypatch.setattr("t54_xrp_quote.fetch_live_xrp_usd", lambda: Decimal("2"))
    from t54_seller_app import create_t54_seller_app

    return create_t54_seller_app()


def test_t54_unpaid_seller_quality_is_402_at_002_usd(seller_app):
    from fastapi.testclient import TestClient
    from t54_xrp_quote import drops_for_usd

    r = TestClient(seller_app).get(PATH, params={"url": "https://target.example/x"})
    assert r.status_code == 402
    acc = r.json()["accepts"][0]
    assert acc["network"] == "xrpl:0" and acc["payTo"] == PAY_TO
    assert acc["amount"] == str(drops_for_usd("0.020", "2"))
    assert acc["extra"]["priceUsd"] == "0.020"


def test_t54_bad_input_is_free_400(seller_app):
    from fastapi.testclient import TestClient

    c = TestClient(seller_app)
    assert c.get(PATH).json()["error"] == "missing_url"
    assert c.get(PATH).status_code == 400
    assert c.get(PATH, params={"url": "ftp://x"}).json()["error"] == "invalid_url"


def test_t54_existing_intel_402_unchanged(seller_app):
    from fastapi.testclient import TestClient

    r = TestClient(seller_app).get("/x402/v1/xrpl/amm-pools")
    assert r.status_code == 402
