# x402 Tool Router — design spec (draft, not built)

Status: design only (2-week plan, days 10–14). Build only if the XRPL intel feed shows at least
3 distinct outside buyers by Dec 26, 2026. Nothing here spends money or signs anything.

## What it is

One ASM endpoint per category (web search, enrichment, on-chain data) that picks the best live
x402 seller by price, uptime and quality score, pays it from an ASM-funded Base USDC wallet, and
returns the result with a receipt (upstream URL, price paid, settlement tx).

## Guardrails

- Upstreams: x402-native sellers only, or providers whose terms explicitly allow resale.
  Brave, Tavily and Exa terms prohibit resale, so they are excluded unless they consent in writing.
- ASM buys as the principal and sells its own service. ASM never holds buyer funds for others and
  never pays sellers out on a buyer's behalf (money-transmission risk; lawyer review first).
- Spend caps: per-call ceiling (upstream price <= 60% of ASM price), daily float cap set by Hobie,
  automatic stop when the float wallet drops below the cap.
- No retries that could double-pay: one paid attempt per upstream per request, then fall back to
  the next upstream only if the first returned an unpaid 4xx/5xx.

## Ranking

score = 0.4 * price_rank + 0.3 * uptime_7d + 0.2 * schema_validity + 0.1 * organic_buyers_signal,
with the ASM preflight / seller-quality checks as hard filters (valid 402, HTTPS, payTo matches the
listing, no wash-trade pattern).

## Pricing (estimate)

Upstream price + max($0.002, 15%). Example: a $0.01 search upstream sells at $0.012.

## Open questions for Hobie

1. Daily float cap for the router wallet (suggest $5/day).
2. Lawyer consult on the principal-vs-agent question before launch.
3. Which three upstream categories to start with.
