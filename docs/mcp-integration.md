# Connect your agent (MCP) — T54 x402

English | [עברית](he/mcp-integration.md)

This guide shows how to attach **Cursor**, **Claude Desktop**, or any MCP-capable client to the **Swarm T54 x402** stdio server in this repository. The server exposes OpenAPI-driven tools that call your **T54 seller** HTTP API; on **402**, it uses **`x402_broker_client`** to pay the invoice (mock, XRPL testnet/mainnet, Xaman, or Base USDC — per your `.env`).

The **Stellar mainnet x402 sidecar** is a separate host, not a tool on this MCP server: `https://stellar.agentic-swarm-marketplace.com` (`stellar:pubnet`, Circle USDC, fees sponsored by [Rail402 mainnet](https://mainnet.rail402.dev)). Catalog: `https://stellar.agentic-swarm-marketplace.com/.well-known/x402.json`. Human page: [https://www.agentic-swarm-marketplace.com/stellar/](https://www.agentic-swarm-marketplace.com/stellar/).

**You need a local clone** of [agentic-crypto-swarm-prototype](https://github.com/Hobie1Kenobi/agentic-crypto-swarm-prototype) — the MCP process runs Python from your machine and reads `.env` for seller URL and broker mode.

## 1. Prerequisites

- **Python 3.12+** on your PATH (avoid the Windows Store stub; use a real install or `py` launcher).
- Dependencies (minimal): `pip install "mcp[cli]" pyyaml python-dotenv` plus whatever your checkout needs for `x402_broker_client` (see repo `packages/`).
- **Seller URL**: set `T54_SELLER_PUBLIC_BASE_URL` in `.env` to the public origin that serves T54 routes (production: `https://api.agentic-swarm-marketplace.com/t54`). Current public values are listed in [endpoints.json](https://www.agentic-swarm-marketplace.com/endpoints.json) after you run `npm run docs:sync-endpoints` from a configured machine.

Preflight (no stdio):

```bash
python scripts/mcp_server.py --check
```

Dry-run (no real payment):

```bash
set X402_MCP_DRY_RUN=1
```

(Unix: `export X402_MCP_DRY_RUN=1`)

Optional: `SWARM_MCP_PYTHON=C:\Path\To\python.exe` if Cursor must use a specific interpreter on Windows.

## 2. Cursor (project MCP)

**File:** `.cursor/mcp.json` in the repo root (or merge into your user MCP config without duplicating the same server name).

**Windows (recommended in this repo):** PowerShell launcher picks a real `python`, `cd`s to repo root, runs `mcp_server.py` unbuffered.

```json
{
  "mcpServers": {
    "swarm-t54-x402": {
      "command": "powershell",
      "args": [
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        "${workspaceFolder}/scripts/run-mcp-t54.ps1"
      ]
    }
  }
}
```

**macOS / Linux (example):** if `scripts/run-mcp-t54.ps1` is not used, point `command` at your Python and the script (adjust paths):

```json
{
  "mcpServers": {
    "swarm-t54-x402": {
      "command": "/usr/local/bin/python3.12",
      "args": ["-u", "${workspaceFolder}/scripts/mcp_server.py"],
      "cwd": "${workspaceFolder}"
    }
  }
}
```

Reload the window after edits: **Developer: Reload Window**.

## 3. Claude Desktop

Edit Claude’s config file (location varies by OS; search for `claude_desktop_config.json`) and add a `mcpServers` entry with **absolute paths** to your clone — Claude does not expand `${workspaceFolder}`.

Example shape:

```json
{
  "mcpServers": {
    "swarm-t54-x402": {
      "command": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
      "args": [
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        "D:\\path\\to\\agentic-crypto-swarm-prototype\\scripts\\run-mcp-t54.ps1"
      ]
    }
  }
}
```

Or call `python.exe` + `scripts/mcp_server.py` with `"cwd"` set to the repo root.

Restart Claude Desktop after saving.

## 4. What you get

- **Resource:** `openapi://agentic-swarm-t54-skus` — raw OpenAPI YAML.
- **Tools:** `t54_list_operations`, `t54_x402_request`, and one tool per operation id (e.g. `t54_airdropIntelligence`).
- Behavior: tool call → HTTP request → **402** → broker pays → retry → JSON result back to the model.

## 5. Remote SSE (Agent.ai, HTTPS)

Hosted clients (e.g. **Agent.ai → Connections → MCP → Add MCP Server**) need an **HTTPS URL** to an MCP server using **SSE**, not stdio. This repo runs **FastMCP** with `transport=sse` (Starlette + uvicorn).

**1. Start the SSE process** (binds localhost only):

```bash
npm run mcp:t54:sse
```

Or: `python scripts/mcp_server.py --transport sse --host 127.0.0.1 --port 9051`  
(Override with `X402_MCP_SSE_HOST` / `X402_MCP_SSE_PORT`.)

**2. Put HTTPS in front** (pick one):

- **Unified Caddy** (`:9080`) maps **`/mcp/sse` and `/mcp/messages/*`** → `127.0.0.1:9051` (prefix stripped); exact **`/mcp`** → Streamable HTTP on **`127.0.0.1:9052`** (see `scripts/reverse-proxy/Caddyfile`). Start Caddy + your app stack, then point **Cloudflare Tunnel** or **ngrok** at `:9080` (same as your T54/Base routes).
- Public endpoints on the MCP app:
  - **SSE stream:** `https://<your-public-host>/mcp/sse`
  - **Messages:** `https://<your-public-host>/mcp/messages/`

**3. Agent.ai:** In **Add MCP Server**, use the **SSE** URL your client expects — typically **`https://<host>/mcp/sse`** (if the product asks for a single URL, try that first; some UIs want the `/mcp` base — follow their field label).

**4. Record the URL in discovery:** With the **`unified`** ngrok tunnel (→ **9080**), run **`npm run t54:sync-ngrok-env`** or **`npm run sync:ngrok-all`** — this sets **`MCP_SSE_PUBLIC_URL=https://<host>/mcp`** and updates **`docs/endpoints.json`** (same as `MCP_SSE_PUBLIC_URL` manually, then `npm run docs:sync-endpoints`). If the tunnel hostname changed after a restart, run that sync again so Agent.ai and Pages stay aligned.

**ngrok free tier:** Some remote MCP clients receive an HTML interstitial instead of SSE; paid ngrok, Cloudflare Tunnel, or another HTTPS front without that page may be required for Agent.ai.

**Security:** The MCP process has no built-in API key; anyone who can reach the URL can invoke tools (and trigger x402 flows if your broker env allows). Prefer **tunnel + Access**, IP allowlists, or running only while testing.

**Port already in use (Windows `WinError 10048`):** Another process is bound to the same port (often a leftover Python from an earlier MCP run). Either stop it — `netstat -ano | findstr :9051` then `taskkill /PID <pid> /F` — or set **`X402_MCP_SSE_PORT`** (and the **Caddy** `reverse_proxy` port) to a free port.

## 6. Streamable HTTP (direct URL; Glama)

Smithery’s hosted proxy shut down on **2026-10-31**. Do not use `*.run.tools`, `server.smithery.ai`, or `@smithery/cli`. Connect to the API host directly.

**Primary (Streamable HTTP):** `https://api.agentic-swarm-marketplace.com/mcp`  
**Secondary (SSE):** `https://api.agentic-swarm-marketplace.com/mcp/sse` (clients POST `/mcp/messages/`)

Directories that expect **Streamable HTTP** (not SSE) use **`POST https://<host>/mcp`** with JSON-RPC (`initialize`, etc.). This requires **`mcp` Python package ≥ 1.23** and a **second** local process on port **9052**:

```bash
npm run mcp:t54:streamable-http
```

Run it **alongside** `npm run mcp:t54:sse` when using the unified proxy. Public URL for registries: **`https://<your-host>/mcp`**.

## 7. Public “one-line install” (future)

A small **`npx`** or **`uvx`**-style wrapper that downloads nothing secret but points at **your** public seller URL is **not** published in this repo yet. Until then, third parties should clone the repo, set `.env`, and use the JSON above. When a packaged client exists, it will be linked from [llms.txt](https://www.agentic-swarm-marketplace.com/llms.txt) and this page.

## 8. Related discovery files

| File | URL |
|------|-----|
| Machine-readable site overview | https://www.agentic-swarm-marketplace.com/llms.txt |
| Live seller origins | https://www.agentic-swarm-marketplace.com/endpoints.json |
| Stellar x402 discovery | https://stellar.agentic-swarm-marketplace.com/.well-known/x402.json |
| Stellar human page | https://www.agentic-swarm-marketplace.com/stellar/ |
| T54 OpenAPI (raw) | https://raw.githubusercontent.com/Hobie1Kenobi/agentic-crypto-swarm-prototype/master/documentation/x402-t54-base/openapi/agentic-swarm-t54-skus.openapi.yaml |
