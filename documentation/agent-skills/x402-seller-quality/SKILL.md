---
name: x402-seller-quality
description: Score an x402 seller 0-100 before paying it, from an unpaid GET probe of its endpoint. Checks the 402 challenge (scheme, network, asset, payTo, amount), HTTPS/TLS, payTo format and listing match, schema and latency, and flags suspicious patterns. Never pays or signs.
---

# x402 Seller Quality Score

Use this skill when a buyer agent needs to decide whether an x402 seller is reliable **before** it pays.
Part of the ASM XRPL Intelligence Feed (2-week plan, Dec 15-16).

## Call it

| Surface | Path / tool | Price |
|---|---|---|
| HTTP (Base USDC x402) | `GET /x402/v1/xrpl/seller-quality?url=<endpoint>` | $0.020 USDC |
| HTTP (T54 XRPL x402) | same path under `/t54` | $0.020 quoted in XRP drops from the live XRP/USD rate |
| HTTP free preview | `GET /xrpl/v1/seller-quality/preview` | free (methodology only, no probe) |
| MCP | `xrpl_seller_quality` (paid, returns the unpaid 402 challenge like the other feed tools) | same |
| MCP free preview | `xrpl_seller_quality_preview` | free |
| Local | `python marketplace/skus/seller_quality.py <url> [listing-json]` | n/a |

Inputs: `url` (or `resource`/`endpoint`), or `listing` (JSON object with `url`/`resource`, optional `payTo`,
`network`, `amount`, or `accepts`). `payTo` / `expected_pay_to` can be passed directly as the expected payTo.
Missing or invalid input is a free 400 before settlement.

## Output (`asm.x402.seller-quality.v1`)

- `score` 0-100 (null when INCONCLUSIVE), `verdict`: PASS (>= 80), CAUTION (55-79), FAIL (< 55 or a hard filter failed, score capped at 25), INCONCLUSIVE (probe failed or endpoint not evaluable).
- `hard_filters`: `valid_402`, `https`, `payto_matches_listing`, `no_wash_trade_pattern` (not_measured from one probe).
- `components` with weights: challenge 30, transport (HTTPS/TLS) 15, payTo 20, schema_validity 20, latency 10, hygiene 5.
- `reasons` (code, severity pass/warn/fail/info, text), `flags`, `evidence` (status, latency, TLS, accepts rows with payTo checks and price estimates).
- `router_ranking_inputs`: the router spec terms; price_rank, uptime_7d and organic_buyers_signal are reported as not_measured because one unpaid probe cannot observe them.

## How the score works

1. Validate input locally (no network).
2. HTTPS targets: one TLS handshake with certificate and hostname verification.
3. One unpaid GET (no payment, signature or auth header). Up to 2 redirects followed, each hop re-checked to be a public host. Private/loopback targets are refused.
4. Parse the challenge from the JSON body or the base64 `PAYMENT-REQUIRED` header (x402 v1 and v2).
5. Score components; apply hard filters from `documentation/specs/x402-tool-router.md` (valid 402, HTTPS, payTo matches listing).

Checks: 402 with non-empty `accepts`; each accepts entry has scheme, network, asset, payTo, amount; payTo format valid for its chain (EVM, XRPL classic with checksum, Solana base58); burn/zero/blackhole payTo; listing payTo match (on the listed network when named); amount/network differing from listing (flag); x402Version, positive atomic amount (XRPL issued-currency decimals allowed), known scheme; latency bands (<=1.5s full); redirects, resource host mismatch, resource URL advertised as http, placeholder text, same-network payTo disagreement.

Honesty: probe failures, HTTP 400/404/405/422 and 429/5xx are INCONCLUSIVE, never FAIL. Nothing is paid or signed.

Safety limits: results cached 60 s per (url, listing); at most 6 probes per seller host per minute (over budget returns INCONCLUSIVE); 8 s probe timeout; 256 KB body cap.

## Ethics

Read-only. Do not use this to hammer sellers. Scores are heuristics, not endorsements.
