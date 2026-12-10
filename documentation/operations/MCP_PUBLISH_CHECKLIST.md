# MCP publish checklist (terminal-first)

Use this when you want **distribution** beyond your own host: official MCP Registry and Glama. **Smithery’s proxy, accounts, and CLI shut down on 2026-10-31** — do not install `@smithery/cli` or publish to `server.smithery.ai` / `*.run.tools`. **A2A** discovery for agents is already covered by `https://api.agentic-swarm-marketplace.com/.well-known/agent-card.json` and related `/.well-known/*` routes; there is no single global `a2a register` CLI.

**Production MCP URL (Streamable HTTP):** `https://api.agentic-swarm-marketplace.com/mcp`  
**SSE (secondary):** `https://api.agentic-swarm-marketplace.com/mcp/sse`  
**Glama listing:** [Hobie1Kenobi/agentic-crypto-swarm-prototype](https://glama.ai/mcp/servers/Hobie1Kenobi/agentic-crypto-swarm-prototype)

---

## 1. Smithery — retired (2026-10-31)

Smithery hosting ended. Clients connect directly to `https://api.agentic-swarm-marketplace.com/mcp` (SSE at `/mcp/sse`). The old `@smithery/cli` publish flow (`smithery auth login`, `smithery mcp publish`) no longer works. Historical notes: [SMITHERY_OBSERVABILITY.md](./SMITHERY_OBSERVABILITY.md).

---

## 2. Official MCP Registry (`mcp-publisher`)

The registry stores **metadata**; you typically need a published **npm** package that matches your `server.json` (see the quickstart).

**Install (pick one):**

- macOS / Linux (Homebrew): `brew install mcp-publisher`
- Or download a release binary from [https://github.com/modelcontextprotocol/registry/releases](https://github.com/modelcontextprotocol/registry/releases) (Windows: extract `mcp-publisher.exe` and put it on `PATH`).

**Workflow:**

```bash
cd path/to/your-mcp-package
mcp-publisher init
# Edit server.json: name, description, packages[].identifier must match npm, etc.
mcp-publisher login github
mcp-publisher publish --dry-run   # optional
mcp-publisher publish
```

Verify (adjust search string):

```bash
curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.YOURUSER"
```

Docs: [https://modelcontextprotocol.io/registry/quickstart](https://modelcontextprotocol.io/registry/quickstart), [https://modelcontextprotocol.io/registry/authentication](https://modelcontextprotocol.io/registry/authentication)

---

## 3. MCPize (optional hosted duplicate + marketplace)

This repo includes **`mcpize.yaml`** at the repository root: **install** is `pip install -r requirements.txt`. MCPize’s generated Dockerfile runs **`COPY requirements.txt* ./`** at the repo root, then pip, then **`COPY . .`**; the canonical list is **`requirements.txt`** at the repository root ( **`packages/agents/requirements.txt`** is a `-r ../../requirements.txt` shim for existing `pip install -r packages/agents/...` docs). **Build** runs `pip install ./packages/agents` (installs **`x402_broker_client`**, **`external_commerce`**, **`integrations`** from `packages/agents/pyproject.toml`) then `python scripts/mcp_server.py --check`. **Start** runs Streamable HTTP on **`0.0.0.0`** with port from **`PORT`**. Local preflight:

```bash
npx mcpize@latest doctor
```

Authenticate (opens browser), then deploy from repo root:

```bash
npm install -g mcpize@latest
mcpize login
mcpize deploy --yes
mcpize publish --auto
```

Set paid-tool secrets (T54 / Base URLs, keys, `X402_MCP_DRY_RUN`, etc.) in the MCPize dashboard if you need live settlement. Do not use a top-level `env:` key in `mcpize.yaml` (MCPize ignores it); use **`secrets`** / **`credentials`** per [mcpize.yaml wiki](https://github.com/mcpize/cli/wiki/How-to-configure-your-deployment-via-mcpize.yaml).

Docs: [https://github.com/mcpize/cli](https://github.com/mcpize/cli)

---

## 4. Glama (web submit + optional `glama.json`)

No official one-line global CLI for **submitting**; add the server from [https://glama.ai](https://glama.ai) (GitHub repo or **Connector** URL for remote Streamable HTTP). Optional: add `glama.json` at the repo root for display name, description, env vars — see Glama’s “Add MCP Server” help.

Read-only API example (after listed):

```bash
curl -sS "https://glama.ai/api/mcp/v1/servers/OWNER/PACKAGE"
```

---

## 5. Post-publish verification (this project’s public API)

From any machine:

```bash
npm run probe:well-known
# or
python scripts/probe_well_known.py
```

Spot-check MCP discovery:

```bash
curl -sS -H "Accept: application/json" "https://api.agentic-swarm-marketplace.com/.well-known/mcp/server-card.json" | head -c 400
```

Spot-check the live MCP URL (Streamable HTTP). Ad-hoc `curl` to `/mcp` does not need a Smithery user-agent; Smithery’s gateway shut down on 2026-10-31.

```bash
curl -sS -H "Accept: application/json" -H "Content-Type: application/json" \
  -X POST "https://api.agentic-swarm-marketplace.com/mcp" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"checklist","version":"1"}}}'
```

---

## 6. What this checklist does not cover

- **Visa / Yellow.ai / enterprise CPaaS:** partner or “connect your MCP URL inside their product” flows, not a public `register` CLI.
- **Stellar / x402 / MPP:** payment and agentic HTTP layers ([https://developers.stellar.org/docs/build/agentic-payments](https://developers.stellar.org/docs/build/agentic-payments)); list your **API** in x402/MPP catalogs separately if you join those programs.

Keep `PUBLIC_API_ORIGIN` / tunnel routing aligned with `https://api.agentic-swarm-marketplace.com/mcp` (SSE `/mcp/sse`) whenever you change the live MCP endpoint. Smithery hosting ended 2026-10-31; see [SMITHERY_OBSERVABILITY.md](./SMITHERY_OBSERVABILITY.md).
