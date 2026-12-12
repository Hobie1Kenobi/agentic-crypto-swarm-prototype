# XRPL Intelligence Feed — directory listing updates (2026-12-12)

Approved copy (Hobie, 2026-12-12 12:23 PM CT):

> New: XRPL Intelligence Feed — pay-per-call XRPL mainnet data over x402 (USDC on Base): AMM pool rankings ($0.025), DEX depth and slippage quotes ($0.035), issuer risk flags ($0.045). Free preview at https://api.agentic-swarm-marketplace.com/xrpl/v1/preview · Docs: https://www.agentic-swarm-marketplace.com/xrpl-intel/

Dhali is excluded. Free listings only.

| Directory | How it updates | Status |
|---|---|---|
| Official MCP Registry (feeds Serverdex, PulseMCP and others) | `server.json` v1.27.1 published by `.github/workflows/publish-mcp-registry.yml` on merge | repo change in PR |
| GitHub README | this PR | repo change in PR |
| Glama (server page) | re-reads README from GitHub on its own schedule; description edits need the Glama admin page (signed in) | pending re-index |
| Glama (connector) | reads `/.well-known/mcp/server-card.json` from the API host | needs the API host to serve the new card |
| MCPize | dashboard description field (signed in); `mcpize.yaml` description updated in repo | needs browser |
| Coinbase Bazaar / Agentic.Market | indexed automatically after CDP-facilitator settlement | live |
| x402scan | indexes resources from discovery | check page |
| XRPL AI Hub (xrpl-ai.org) | only registers endpoints whose 402 advertises `xrpl:0`; the new SKUs are Base USDC | waits for the T54 XRP price (plan Dec 13-14) |
| Smithery | retired 2026-10-31 | nothing to update |
| Docker MCP catalog PR, awesome-remote-mcp-servers PR | open third-party PRs | left as submitted |
