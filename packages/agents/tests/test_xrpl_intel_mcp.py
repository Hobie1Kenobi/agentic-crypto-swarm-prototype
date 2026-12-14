"""MCP wrappers call the priced HTTP routes and do not read the feed engine.

Unpaid calls return the seller HTTP 402 challenge. The server does not sign or pay.
"""
from __future__ import annotations

import base64
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]

XRP_CHALLENGES = {
    "/x402/v1/xrpl/amm-pools": "32328",
    "/x402/v1/xrpl/depth": "45259",
    "/x402/v1/xrpl/issuer-risk": "58189",
}
USDC_CHALLENGES = {
    "/x402/v1/xrpl/amm-pools": "25000",
    "/x402/v1/xrpl/depth": "35000",
    "/x402/v1/xrpl/issuer-risk": "45000",
}
TOOL_ARGS = {
    "xrpl_amm_pools": {},
    "xrpl_depth": {},
    "xrpl_issuer_risk": {"issuer": "RLUSD"},
}


def _server():
    path = REPO / "scripts" / "mcp_server.py"
    spec = importlib.util.spec_from_file_location("asm_mcp_server_xrpl_intel", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_paid_paths_match_catalog():
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from marketplace.skus.xrpl_intel import catalog_rows

    server = _server()
    assert set(server.XRPL_INTEL_PAID_PATHS.values()) == {row["path"] for row in catalog_rows()}
    assert server.XRPL_INTEL_PREVIEW_PATH == "/xrpl/v1/preview"


def _refuse_payment(*_a, **_k):
    raise AssertionError("server must not sign or pay an XRPL intel invoice")


def _arm_seller(monkeypatch, server):
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    import marketplace.skus.xrpl_intel as engine

    monkeypatch.setattr(engine, "run_amm_pools", _refuse_payment)
    monkeypatch.setattr(engine, "run_depth", _refuse_payment)
    monkeypatch.setattr(engine, "run_issuer_risk", _refuse_payment)
    monkeypatch.setattr(server, "_pay_fn", _refuse_payment)
    monkeypatch.setenv("T54_SELLER_PUBLIC_BASE_URL", "http://t54.test")
    monkeypatch.setenv("MARKETPLACE_PUBLIC_BASE_URL", "https://seller.test")
    monkeypatch.delenv("X402_SELLER_PUBLIC_URL", raising=False)
    try:
        import x402_broker_client.client as broker
    except ImportError:
        return
    monkeypatch.setattr(broker, "execute_x402_request", _refuse_payment)
    monkeypatch.setattr(broker, "xrpl_mainnet_pay_invoice", _refuse_payment)
    monkeypatch.setattr(broker, "xrpl_testnet_pay_invoice", _refuse_payment)
    monkeypatch.setattr(broker, "get_pay_invoice_fn", _refuse_payment)
    monkeypatch.setattr(broker, "mock_pay_invoice", _refuse_payment)


def _challenge(network: str, amount: str, pay_to: str) -> dict:
    asset = "XRP" if network == "xrpl:0" else "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
    return {
        "x402Version": 2,
        "error": "PAYMENT-SIGNATURE header is required",
        "resource": {"url": "https://seller.example/resource", "mimeType": "application/json"},
        "accepts": [
            {
                "scheme": "exact",
                "network": network,
                "amount": amount,
                "asset": asset,
                "payTo": pay_to,
                "maxTimeoutSeconds": 600,
            }
        ],
    }


def _install_urlopen(monkeypatch, *, status: int, body: bytes, header_challenge: dict | None = None):
    import io
    import urllib.error
    import urllib.request

    seen: list = []

    def _open(req, timeout=None):
        seen.append(req)
        sent = {key.lower(): value for key, value in req.header_items()}
        assert "payment-signature" not in sent
        assert "authorization" not in sent
        assert "x-payment" not in sent
        hdrs = None
        if header_challenge is not None:
            import email.message

            hdrs = email.message.Message()
            encoded = base64.b64encode(json.dumps(header_challenge).encode()).decode()
            hdrs["payment-required"] = encoded
        raise urllib.error.HTTPError(req.full_url, status, "status", hdrs, io.BytesIO(body))

    monkeypatch.setattr(urllib.request, "urlopen", _open)
    return seen


def test_unpaid_xrp_calls_return_402_terms_and_do_not_pay(monkeypatch):
    server = _server()
    _arm_seller(monkeypatch, server)
    for path, amount in XRP_CHALLENGES.items():
        challenge = _challenge("xrpl:0", amount, "rTestPayTo111111111111111111111")
        seen = _install_urlopen(monkeypatch, status=402, body=json.dumps(challenge).encode())
        params = {"issuer": "RLUSD"} if path.endswith("issuer-risk") else {"pair": "XRP/RLUSD"}
        out = server.call_xrpl_intel_http(path, params, "xrp")
        assert out["status"] == 402
        assert out["paid"] is False
        assert "challenge" in out
        term = out["challenge"]["accepts"][0]
        assert term["amount"] == amount
        assert term["payTo"] == "rTestPayTo111111111111111111111"
        assert term["network"] == "xrpl:0"
        assert seen[0].full_url.startswith("http://t54.test" + path)
        assert "PAYMENT-SIGNATURE" not in seen[0].full_url
    assert server.call_xrpl_intel_http("/xrpl/v1/preview", {}, "xrp")["error"] == "unknown_xrpl_intel_path"


def test_unpaid_usdc_calls_read_402_header_and_do_not_pay(monkeypatch):
    server = _server()
    _arm_seller(monkeypatch, server)
    for path, amount in USDC_CHALLENGES.items():
        challenge = _challenge("eip155:8453", amount, "0x408f39B19266022FeC03076091e59D1f4f163658")
        seen = _install_urlopen(monkeypatch, status=402, body=b"{}", header_challenge=challenge)
        params = {"issuer": "RLUSD"} if path.endswith("issuer-risk") else {}
        out = server.call_xrpl_intel_http(path, params, "usdc")
        assert out["status"] == 402
        assert out["paid"] is False
        term = out["challenge"]["accepts"][0]
        assert term["network"] == "eip155:8453"
        assert term["amount"] == amount
        assert term["payTo"] == "0x408f39B19266022FeC03076091e59D1f4f163658"
        assert seen[0].full_url.startswith("https://seller.test" + path)


def test_unparseable_402_is_not_settled(monkeypatch):
    server = _server()
    _arm_seller(monkeypatch, server)
    _install_urlopen(monkeypatch, status=402, body=b"{}")
    out = server.call_xrpl_intel_http("/x402/v1/xrpl/amm-pools", {}, "xrp")
    assert out["status"] == 402
    assert out["paid"] is False
    assert out["error"] == "unparseable_402"
    assert "challenge" not in out


def test_free_400_is_not_a_payment_challenge(monkeypatch):
    server = _server()
    _arm_seller(monkeypatch, server)
    _install_urlopen(
        monkeypatch,
        status=400,
        body=json.dumps({"error": "unsupported_pair"}).encode(),
    )
    out = server.call_xrpl_intel_http("/x402/v1/xrpl/depth", {"pair": "BTC/XRP"}, "xrp")
    assert out["status"] == 400
    assert out["paid"] is False
    assert "challenge" not in out
    assert out["body"]["error"] == "unsupported_pair"
    assert out["error"] == "http_400"


def test_tool_results_are_402_challenges_on_both_rails(monkeypatch):
    import asyncio

    pytest.importorskip("mcp")
    server = _server()
    _arm_seller(monkeypatch, server)
    mcp = server._build_fastmcp()

    async def _run(name: str, arguments: dict):
        tool = mcp._tool_manager.get_tool(name)
        assert tool is not None
        return await tool.run(arguments, convert_result=True)

    for name, path in server.XRPL_INTEL_PAID_PATHS.items():
        for rail, network, amount, pay_to in (
            ("xrp", "xrpl:0", XRP_CHALLENGES[path], "rTestPayTo111111111111111111111"),
            ("usdc", "eip155:8453", USDC_CHALLENGES[path], "0x408f39B19266022FeC03076091e59D1f4f163658"),
        ):
            challenge = _challenge(network, amount, pay_to)
            if rail == "usdc":
                _install_urlopen(monkeypatch, status=402, body=b"{}", header_challenge=challenge)
            else:
                _install_urlopen(monkeypatch, status=402, body=json.dumps(challenge).encode())
            result = asyncio.run(_run(name, {**TOOL_ARGS[name], "rail": rail}))
            assert result.isError is True
            term = result.structuredContent["accepts"][0]
            assert term["amount"] == amount
            assert term["payTo"] == pay_to
            assert term["network"] == network
            assert json.loads(result.content[0].text) == result.structuredContent
            assert "same sender and destination" not in result.content[0].text
            assert "expected network xrpl:0" not in result.content[0].text


def test_t54_x402_request_still_passes_a_pay_function(monkeypatch):
    pytest.importorskip("x402_broker_client")
    import asyncio

    import x402_broker_client.client as broker

    server = _server()
    seen = {}

    def _exec(url, payload=None, method="GET", params=None, timeout=120.0, pay_invoice=None, session=None):
        seen["pay_invoice"] = pay_invoice
        seen["url"] = url
        return 200, {"ok": True}, None

    monkeypatch.setattr(broker, "execute_x402_request", _exec)
    monkeypatch.setenv("T54_SELLER_PUBLIC_BASE_URL", "http://t54.test")
    monkeypatch.setenv("X402_BROKER_PAY_MODE", "mock")
    monkeypatch.delenv("X402_MCP_DRY_RUN", raising=False)
    registry = {"helloPing": {"path": "/hello", "method": "GET", "parameters": []}}
    raw = asyncio.run(server._run_t54_operation(registry, "helloPing", None, None))
    body = json.loads(raw)
    assert body["status"] == 200
    assert seen["url"] == "http://t54.test/hello"
    assert callable(seen["pay_invoice"])
    assert seen["pay_invoice"] is not _refuse_payment


def test_preview_does_not_settle_402(monkeypatch):
    import urllib.request

    monkeypatch.setenv("X402_SELLER_PUBLIC_URL", "https://seller.example/x402/v1/query")
    server = _server()
    paid = {"called": False}

    def _refuse(*_a, **_k):
        paid["called"] = True
        raise AssertionError("preview must not call the payment broker")

    monkeypatch.setattr(server, "_probe_unpaid_get", _refuse)
    monkeypatch.setattr(server, "_pay_fn", _refuse)

    class _Resp:
        status = 200

        def read(self):
            return json.dumps({"free": True, "schema": "asm.xrpl.preview.v1"}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda *_a, **_k: _Resp())
    out = server.fetch_xrpl_intel_preview()
    assert out["status"] == 200
    assert out["paid"] is False
    assert out["body"]["free"] is True
    assert out["url"] == "https://seller.example/xrpl/v1/preview"
    assert paid["called"] is False


def test_preview_surfaces_402_without_paying(monkeypatch):
    import io
    import urllib.error
    import urllib.request

    monkeypatch.setenv("MARKETPLACE_PUBLIC_BASE_URL", "https://seller.example")
    server = _server()

    def _raise(*_a, **_k):
        raise urllib.error.HTTPError(
            url="https://seller.example/xrpl/v1/preview",
            code=402,
            msg="Payment Required",
            hdrs=None,
            fp=io.BytesIO(b'{"accepts":[]}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", _raise)
    out = server.fetch_xrpl_intel_preview()
    assert out["status"] == 402
    assert out["paid"] is False
    assert out["error"] == "payment_required"
