"""MCP wrappers call the priced HTTP routes and do not read the feed engine."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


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


def test_paid_wrapper_uses_broker_and_skips_engine(monkeypatch):
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    import marketplace.skus.xrpl_intel as engine

    def _boom(*_a, **_k):
        raise AssertionError("engine must not run inside the MCP wrapper")

    monkeypatch.setattr(engine, "run_amm_pools", _boom)
    monkeypatch.setattr(engine, "run_depth", _boom)
    monkeypatch.setattr(engine, "run_issuer_risk", _boom)
    monkeypatch.setenv("T54_SELLER_PUBLIC_BASE_URL", "http://127.0.0.1:8765")

    seen = {}

    def _fake_execute(url, params):
        seen["url"] = url
        seen["params"] = params
        return {"status": 402, "body": {"accepts": [{"amount": "10000", "asset": "XRP"}]}, "error": "after_payment_http_402", "url": url}

    server = _server()
    monkeypatch.setattr(server, "_execute_paid_get", _fake_execute)
    out = server.call_xrpl_intel_http("/x402/v1/xrpl/amm-pools", {"pair": "XRP/RLUSD"}, "xrp")
    assert out["status"] == 402
    assert seen["url"] == "http://127.0.0.1:8765/x402/v1/xrpl/amm-pools"
    assert seen["params"]["pair"] == "XRP/RLUSD"
    assert server.call_xrpl_intel_http("/xrpl/v1/preview", {}, "xrp")["error"] == "unknown_xrpl_intel_path"


def test_usdc_rail_targets_base_origin(monkeypatch):
    monkeypatch.setenv("MARKETPLACE_PUBLIC_BASE_URL", "https://seller.example")
    monkeypatch.delenv("X402_SELLER_PUBLIC_URL", raising=False)
    server = _server()
    captured = {}

    def _fake(url, params):
        captured["url"] = url
        captured["params"] = params
        return {"status": 402, "body": {"price": "$0.045"}, "error": "payment_required_no_pay_fn", "url": url}

    monkeypatch.setattr(server, "_execute_paid_get", _fake)
    out = server.call_xrpl_intel_http("/x402/v1/xrpl/issuer-risk", {"issuer": "RLUSD"}, "usdc")
    assert out["status"] == 402
    assert captured["url"] == "https://seller.example/x402/v1/xrpl/issuer-risk"
    assert captured["params"]["issuer"] == "RLUSD"


def test_preview_does_not_settle_402(monkeypatch):
    import urllib.request

    monkeypatch.setenv("X402_SELLER_PUBLIC_URL", "https://seller.example/x402/v1/query")
    server = _server()
    paid = {"called": False}

    def _refuse(*_a, **_k):
        paid["called"] = True
        raise AssertionError("preview must not call the payment broker")

    monkeypatch.setattr(server, "_execute_paid_get", _refuse)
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
