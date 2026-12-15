"""Public MCP surface shared by the server registry and /.well-known discovery.

Discovery JSON is built from this list so the well-known documents cannot
advertise tools the server does not register. scripts/mcp_server.py registers
these same names and descriptions.
"""

from __future__ import annotations

MCP_SERVER_NAME = "Swarm T54 x402"
MCP_IMPLEMENTATION_VERSION = "1.28.0"
MCP_PROTOCOL_VERSION = "2025-11-25"
MCP_CARD_SERVER_NAME = "agentic-swarm-marketplace"
MCP_CARD_TITLE = "Agentic Swarm Marketplace"
MCP_CARD_DESCRIPTION = (
    "MCP tools for pre-payment counterparty checks (preflight_check), EVM contract triage, "
    "audit and monitoring, XRPL publisher status, and x402/T54 seller operations. "
    "Primary transport: Streamable HTTP at /mcp; SSE at /mcp/sse. "
    "Paid REST SKUs: /.well-known/x402.json. XRPL Intelligence Feed (AMM pool rankings, DEX depth and "
    "slippage, issuer risk) is pay-per-call on Base USDC. On T54 the same USD list prices are quoted "
    "in XRP drops from the live XRP/USD rate. Free preview at /xrpl/v1/preview. "
    "Docs: https://www.agentic-swarm-marketplace.com/xrpl-intel/."
)

PUBLIC_TOOLS: list[dict[str, str]] = [
    {
        "name": "contract_audit",
        "description": (
            "Run a full 5-phase security audit on up to 3 EVM contract addresses. Handles EIP-1167 "
            "proxy/implementation pairs. Returns complete intelligence card including Slither findings, "
            "Echidna fuzz results, deployer profiling, EIP-7702 delegate detection, money flow trace, "
            "and holder analysis."
        ),
    },
    {
        "name": "contract_monitor_subscribe",
        "description": (
            "Subscribe to 30-day continuous monitoring of up to 10 EVM contract addresses. "
            "Fires webhook alerts on admin key movement, liquidity drops, claim condition changes, "
            "or new critical Slither findings."
        ),
    },
    {
        "name": "contract_triage",
        "description": (
            "Screen an EVM smart contract address for malicious patterns, honeypots, rug mechanics, "
            "and known scam frameworks. Returns risk score (0-100), verdict (SAFE/SUSPICIOUS/MALICIOUS), "
            "and top threat flags. Completes in under 30 seconds."
        ),
    },
    {
        "name": "preflight_check",
        "description": (
            "HEADLINE TOOL — start here. Pre-flight a counterparty before you pay: a Base EVM "
            "contract address, a seller/payTo (Base 0x… or XRPL classic r…), and an optional "
            "resource URL. Combines contract-triage (proxy-aware source verification) with "
            "seller-trust checks (catalogs, explorer metadata, XRPL account age/flags/domain TOML). "
            "Returns stable asm.preflight.v1 JSON: verdict SAFE, RISKY, or INCONCLUSIVE, plus "
            "riskScore, reasons, evidence, sources, and a timestamp. Lookup failures are "
            "INCONCLUSIVE, never RISKY. First 5 calls per caller per UTC day are free; further "
            "calls require a $0.01 USDC x402 payment at /x402/v1/preflight. This tool does not "
            "auto-pay when the free quota is exhausted."
        ),
    },
    {
        "name": "t54_list_operations",
        "description": (
            "Returns operationIds, HTTP methods, paths, and query parameter names from the bundled "
            "OpenAPI spec (no network). Use before t54_x402_request or per-SKU tools."
        ),
    },
    {
        "name": "t54_x402_request",
        "description": (
            "Execute any T54 seller operation by operationId with an optional query map. "
            "Prefer per-operation t54_* tools when available for clearer arguments. "
            "On HTTP 402, x402_broker_client pays then retries."
        ),
    },
    {
        "name": "xrpl_amm_pools",
        "description": (
            "XRPL AMM pool rankings: reserves, estimated TVL, fee, LP auction slot, freeze state. "
            "Optional pair (XRP/RLUSD and the tracked USD pools). "
            "Calls the paid HTTP endpoint on the selected rail and does not read the engine directly. "
            "List price $0.025 USD. rail=usdc settles that on Base. rail=xrp (default) settles T54 drops "
            "quoted from the live XRP/USD rate when the 402 is issued (cached about 60 seconds, rounded up). "
            "Unpaid calls return that HTTP 402 challenge (accepts, amount, payTo, network). "
            "This server does not sign or settle it. Invalid pair is a free 400. Free snapshot: xrpl_intel_preview."
        ),
    },
    {
        "name": "xrpl_depth",
        "description": (
            "XRPL DEX depth and slippage quotes for XRP/RLUSD, XRP/USD.BS, or XRP/USD.GH: "
            "mid, spread, depth within 0.5/1/2%, and CLOB vs AMM slippage. Optional size_usd. "
            "Calls the paid HTTP endpoint and does not read the engine directly. "
            "List price $0.035 USD. rail=usdc settles that on Base. rail=xrp (default) settles T54 drops "
            "quoted from the live XRP/USD rate when the 402 is issued (cached about 60 seconds, rounded up). "
            "Unpaid calls return that HTTP 402 challenge (accepts, amount, payTo, network). "
            "This server does not sign or settle it. Unsupported pair is a free 400."
        ),
    },
    {
        "name": "xrpl_intel_preview",
        "description": (
            "Free XRPL Intelligence Feed preview: top AMM pools by estimated TVL, the USD list prices, "
            "and the current XRP drop quote from the same live XRP/USD reference the T54 402 uses. "
            "GET /xrpl/v1/preview with no payment header. Does not settle a 402."
        ),
    },
    {
        "name": "xrpl_issuer_risk",
        "description": (
            "XRPL issuer risk flags for a classic r-address or RLUSD / USD.BS / USD.GH: "
            "freeze, clawback, transfer fee, domain, blackhole, obligations, and a LOW/MEDIUM/HIGH score. "
            "Calls the paid HTTP endpoint and does not read the engine directly. "
            "List price $0.045 USD. rail=usdc settles that on Base. rail=xrp (default) settles T54 drops "
            "quoted from the live XRP/USD rate when the 402 is issued (cached about 60 seconds, rounded up). "
            "Unpaid calls return that HTTP 402 challenge (accepts, amount, payTo, network). "
            "This server does not sign or settle it. Invalid issuer is a free 400."
        ),
    },
    {
        "name": "xrpl_seller_quality",
        "description": (
            "x402 seller quality score: given an x402 endpoint URL (or a listing JSON), returns a 0-100 score "
            "with verdict PASS, CAUTION, FAIL or INCONCLUSIVE and reasons, from an unpaid GET probe of the seller. "
            "Checks a valid 402 challenge with accepts (scheme, network, asset, payTo, amount), HTTPS/TLS, payTo "
            "format for its chain, payTo matches the listing or expected payTo when given, challenge schema and "
            "latency, and flags suspicious patterns. Never pays or signs the seller. Probe failures are INCONCLUSIVE. "
            "Calls the paid HTTP endpoint on the selected rail. List price $0.020 USD. rail=usdc settles that on Base. "
            "rail=xrp (default) settles T54 drops quoted from the live XRP/USD rate. Unpaid calls return that HTTP 402 "
            "challenge (accepts, amount, payTo, network). This server does not sign or settle it. Missing or invalid "
            "url is a free 400. Free methodology preview: xrpl_seller_quality_preview."
        ),
    },
    {
        "name": "xrpl_seller_quality_preview",
        "description": (
            "Free x402 seller quality preview: what the score checks, component weights, verdict bands, and the "
            "paid endpoint and price. GET /xrpl/v1/seller-quality/preview with no payment header. Does not probe "
            "sellers and does not settle a 402."
        ),
    },
    {
        "name": "xrpl_publisher_status",
        "description": (
            "Bound Agentic Swarm Marketplace XRPL record: identity vs payTo, Domain, catalog SHA3-512, "
            "toml/merchant/verify URLs. No payment. Does not submit txs."
        ),
    },
]


def public_tools() -> list[dict[str, str]]:
    return sorted(PUBLIC_TOOLS, key=lambda row: row["name"])


def public_tool_names() -> list[str]:
    return [row["name"] for row in public_tools()]


def tool_description(name: str) -> str:
    for row in PUBLIC_TOOLS:
        if row["name"] == name:
            return row["description"]
    raise KeyError(name)
