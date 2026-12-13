"""402 resource URLs use the public /t54 path buyers can actually call."""
from __future__ import annotations

from t54_seller_app import DEFAULT_T54_PUBLIC_BASE_URL, t54_resource_url


def test_default_resource_url_keeps_t54_prefix(monkeypatch):
    monkeypatch.delenv("T54_SELLER_PUBLIC_BASE_URL", raising=False)
    assert t54_resource_url("/hello") == f"{DEFAULT_T54_PUBLIC_BASE_URL}/hello"
    assert t54_resource_url("/x402/v1/xrpl/amm-pools") == (
        "https://api.agentic-swarm-marketplace.com/t54/x402/v1/xrpl/amm-pools"
    )


def test_env_base_url_trailing_slash(monkeypatch):
    monkeypatch.setenv("T54_SELLER_PUBLIC_BASE_URL", "https://example.test/t54/")
    assert t54_resource_url("/x402/v1/query") == "https://example.test/t54/x402/v1/query"
