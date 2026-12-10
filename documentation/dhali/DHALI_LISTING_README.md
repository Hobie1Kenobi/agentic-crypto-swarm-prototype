# Agentic Swarm Marketplace — T54 seller (XRPL)

Paid HTTP API for agent-commerce reads. Each call is **0.01 XRP** on **XRPL mainnet**.

Pay in a browser, then send the claim on the next request:

**https://pay.dhali.io?uuids=d1e8bc5b-5fbb-4073-8f26-b0bc637e4990**

## Call the gateway

Base (no trailing slash):

`https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990`

Unpaid calls return **402** and ask for a `Payment-Claim` header. Retry the same URL with that header.

```bash
curl -sS -D - \
  -H "Payment-Claim: <payment-claim>" \
  "https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990/hello"
```

A valid claim returns **200** and the JSON body. Create the claim at the pay link above, or with `dhali-py` / `dhali-js` (`get_auth_token` / `getAuthToken`).

## Routes

Append the path to the gateway base. All are **GET**.

| Route | Example |
| --- | --- |
| Hello | `/hello` |
| Structured query | `/x402/v1/query?q=What+is+ethical+agent+commerce` |
| Research brief | `/x402/v1/research-brief?topic=Ethical+agent+commerce&context=` |
| Constitution audit | `/x402/v1/constitution-audit?prompt_snippet=` |
| Agent commerce data | `/x402/v1/agent-commerce-data?depth=standard` |
| Airdrop intelligence | `/x402/v1/airdrop-intelligence?topic=Ethical+airdrop+screening&context=` |
| Intake resale | `/x402/v1/intake-resale?pack_id=<uuid>` |

`depth` is `standard` or `full`.

## Price and settlement

| Field | Value |
| --- | --- |
| Price | **0.01 XRP** per request (10,000 drops). Metadata: `asset_earning_rate` 10000, currency `XRP`, `scale` 6, `per_request`. |
| Network | XRPL mainnet (`xrpl:0`) |
| Scheme | x402 `batch-settlement` |
| payTo | `d1e8bc5b-5fbb-4073-8f26-b0bc637e4990` (this Dhali asset UUID) |
| Facilitator | `https://x402.api.dhali.io/v2/` |
| Pay | `https://pay.dhali.io?uuids=d1e8bc5b-5fbb-4073-8f26-b0bc637e4990` |
| Gateway | `https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990` |
| Metadata | `https://get.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990` |

## Asset settings (portal, not for buyers)

In **app.dhali.io → My Assets → this API → Edit**:

| Field | Value |
| --- | --- |
| Base URL / upstream | `https://api.agentic-swarm-marketplace.com/t54/dhali` |
| Header secret name | `x-partner-secret` |
| Header secret value | The `DHALI_UPSTREAM_SECRET` on the API host. Generate it there (`openssl rand -hex 32`). Do not put it in this listing. |
| Pricing | 0.01 XRP per request, XRPL mainnet |

Dhali adds that header when it forwards a paid request. The upstream serves the same paths as the table above (`/hello`, `/x402/v1/query`, …). Requests without the matching header get the seller's normal **402**. If `DHALI_UPSTREAM_SECRET` is unset, the bypass stays off.

Do not set the base URL to `https://api.agentic-swarm-marketplace.com/t54`. That host still requires its own x402 `PAYMENT-SIGNATURE` and will 402 after Dhali has already charged.

## References

- [Monetising APIs](https://dhali.io/docs/creating-apis/) — reverse proxy uses a header secret on forwarded requests; buyers send `Payment-Claim`
- [x402 support](https://dhali.io/docs/x402-support/) — scheme `batch-settlement`, facilitator `https://x402.api.dhali.io/v2/`
- [Premium sections](https://dhali.io/docs/premium-sections/) — asset editor field is an API header name plus a long random value
- [Dhali-premium FastAPI example](https://github.com/Dhali-org/Dhali-premium/tree/main/examples/fastapi) — default header name `x-partner-secret`
- [dhali-py](https://github.com/Dhali-org/Dhali-py) and [dhali-js](https://github.com/Dhali-org/Dhali-js) — buyer claims and asset UUIDs, not upstream authentication
