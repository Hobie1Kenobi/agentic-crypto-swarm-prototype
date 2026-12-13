"""Discovery documents are the MCP server's public tool registry."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from mcp_public_surface import (
    MCP_IMPLEMENTATION_VERSION,
    MCP_PROTOCOL_VERSION,
    MCP_SERVER_NAME,
    public_tool_names,
    public_tools,
)
from well_known_discovery import build_mcp_manifest, build_mcp_server_card

REPO = Path(__file__).resolve().parents[3]


def _load_mcp_server():
    path = REPO / "scripts" / "mcp_server.py"
    spec = importlib.util.spec_from_file_location("asm_mcp_server", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_well_known_matches_public_registry(monkeypatch):
    monkeypatch.delenv("MCP_PROTOCOL_VERSION", raising=False)
    monkeypatch.delenv("MCP_SERVER_IMPLEMENTATION_VERSION", raising=False)
    monkeypatch.delenv("MARKETPLACE_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("X402_SELLER_PUBLIC_URL", raising=False)
    manifest = build_mcp_manifest()
    card = build_mcp_server_card()
    names = public_tool_names()
    assert manifest["version"] == MCP_IMPLEMENTATION_VERSION == "1.28.0"
    assert manifest["protocolVersion"] == MCP_PROTOCOL_VERSION == "2025-11-25"
    assert manifest["transport"] == "streamable-http"
    assert manifest["mcp_endpoint"].endswith("/mcp")
    assert manifest["mcp_sse"].endswith("/mcp/sse")
    assert manifest["tools"] == names
    assert [row["name"] for row in card["tools"]] == names
    assert card["tools"] == public_tools()
    assert card["resources"] == []
    assert card["capabilities"]["tools"]["listChanged"] is False
    assert card["capabilities"]["resources"]["listChanged"] is False
    assert card["serverInfo"]["version"] == "1.28.0"
    assert card["protocolVersion"] == "2025-11-25"
    assert "airdrop_intelligence" not in manifest["tools"]
    assert "preflight_check" in manifest["tools"]
    assert "xrpl_publisher_status" in manifest["tools"]
    assert "xrpl_amm_pools" in manifest["tools"]
    assert "xrpl_depth" in manifest["tools"]
    assert "xrpl_issuer_risk" in manifest["tools"]
    assert "xrpl_intel_preview" in manifest["tools"]


def test_sse_settings_pass_transport_security_and_mcp_mount(monkeypatch):
    monkeypatch.delenv("MCP_SSE_MOUNT_PATH", raising=False)
    monkeypatch.delenv("MCP_HTTP_ALLOWED_HOSTS", raising=False)
    server = _load_mcp_server()
    settings = server.sse_server_settings("127.0.0.1", 9051)
    assert settings["mount_path"] == "/mcp"
    assert settings["transport_security"] is not None
    monkeypatch.setenv("MCP_SSE_MOUNT_PATH", "mcp")
    assert server.sse_server_settings("127.0.0.1", 9051)["mount_path"] == "/mcp"


def test_fastmcp_registry_matches_discovery(monkeypatch):
    pytest.importorskip("mcp")
    monkeypatch.delenv("MCP_REGISTER_PER_OP_TOOLS", raising=False)
    server = _load_mcp_server()
    mcp = server._build_fastmcp()
    tools = mcp._tool_manager.list_tools()
    by_name = {tool.name: tool.description for tool in tools}
    assert sorted(by_name) == public_tool_names()
    for row in public_tools():
        assert by_name[row["name"]] == row["description"]
    options = mcp._mcp_server.create_initialization_options()
    assert options.server_name == MCP_SERVER_NAME
    assert options.server_version == MCP_IMPLEMENTATION_VERSION
    prompts = mcp._prompt_manager.list_prompts()
    assert len(prompts) == 3
    resources = mcp._resource_manager.list_resources()
    assert len(resources) == 1


def test_stdio_tools_list_needs_no_secrets():
    pytest.importorskip("mcp")
    import asyncio

    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", "/tmp"),
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }

    async def _run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-u", "scripts/mcp_server.py"],
            cwd=str(REPO),
            env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                listed = await session.list_tools()
                return init, listed

    init, listed = asyncio.run(_run())
    assert init.serverInfo.name == MCP_SERVER_NAME
    assert init.serverInfo.version == MCP_IMPLEMENTATION_VERSION
    assert sorted(tool.name for tool in listed.tools) == public_tool_names()
