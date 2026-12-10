# my-new-api

Dhali asset `d1e8bc5b-5fbb-4073-8f26-b0bc637e4990` (`agentic-swarm-marketplace`). Buyers pay **0.01 XRP per request** on **XRPL mainnet** (`xrpl:0`). Dhali settles with x402 scheme **`batch-settlement`**. **payTo** is the asset UUID, not an XRPL classic address.

Buyer pay link: [https://pay.dhali.io?uuids=d1e8bc5b-5fbb-4073-8f26-b0bc637e4990](https://pay.dhali.io?uuids=d1e8bc5b-5fbb-4073-8f26-b0bc637e4990)

Paste-ready listing: [`DHALI_LISTING_README.md`](DHALI_LISTING_README.md).

---

## Upstream (Dhali Portal base URL)

`https://api.agentic-swarm-marketplace.com/t54/dhali`

No trailing slash. Dhali appends the route (`/hello`, `/x402/v1/query`, …).

This path is the only one that can skip the seller's own x402 check. The public base `https://api.agentic-swarm-marketplace.com/t54` still returns **402** with `PAYMENT-SIGNATURE` until the caller pays that rail. Pointing Dhali at `/t54` charges the buyer twice.

## Header secret

Dhali stores a header **name** and **value** on the asset and sends that header on every proxied request.

| Portal field | Value |
| --- | --- |
| Header secret / API header name | `x-partner-secret` |
| Header secret value | Same string as `DHALI_UPSTREAM_SECRET` on the API host |

The seller compares the header to `DHALI_UPSTREAM_SECRET` in constant time. If that variable is unset or blank, the bypass is off and `/t54/dhali/...` returns the same **402** as the public route. The process never logs the secret.

Set the variable in the `.env` of the host that runs `scripts/t54_seller_server.py` (Cloudflare Tunnel → Caddy `:9080` → `127.0.0.1:8765`), then restart that process. Generate the value on that host (`openssl rand -hex 32`). Do not commit it.

Optional: `DHALI_UPSTREAM_SECRET_HEADER` if the portal name is not `x-partner-secret`.

---

## Gateway

`https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990`

| Route | Gateway example |
| --- | --- |
| Hello | `https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990/hello` |
| Query | `https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990/x402/v1/query?q=…` |
| Research brief | `https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990/x402/v1/research-brief?topic=…&context=…` |
| Constitution audit | `https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990/x402/v1/constitution-audit?prompt_snippet=…` |
| Agent commerce data | `https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990/x402/v1/agent-commerce-data?depth=standard` |
| Airdrop intelligence | `https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990/x402/v1/airdrop-intelligence?topic=…&context=…` |
| Intake resale | `https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990/x402/v1/intake-resale?pack_id=<uuid>` |

Upstream equivalents are the same paths under `https://api.agentic-swarm-marketplace.com/t54/dhali`.

The seller mirrors **every paid SKU** in `packages/agents/config/t54_seller_skus.json` under `/dhali`. `intake-resale` is on the live host's catalog; this git catalog skips x402 for it only when that SKU row exists.

---

## Pricing (Dhali, not the public T54 drops)

| Field | Value |
| --- | --- |
| Base cost | 0.01 XRP per request (10,000 drops; `asset_earning_rate` 10000, `scale` 6) |
| Network | XRPL mainnet (`xrpl:0`) |
| Scheme | `batch-settlement` |
| payTo | `d1e8bc5b-5fbb-4073-8f26-b0bc637e4990` |
| Facilitator | `https://x402.api.dhali.io/v2/` |
| Metadata | `https://get.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990` |

---

## Example

```bash
curl -sS -D - \
  -H "Payment-Claim: <payment-claim>" \
  "https://run.api.dhali.io/d1e8bc5b-5fbb-4073-8f26-b0bc637e4990/hello"
```

Without `Payment-Claim`, the gateway returns **402** and links to the pay URL above.

---

## References

- [Monetising APIs](https://dhali.io/docs/creating-apis/)
- [x402 on Dhali](https://dhali.io/docs/x402-support/)
- [Premium sections — API header](https://dhali.io/docs/premium-sections/)
- [dhali-py](https://github.com/Dhali-org/Dhali-py) · [dhali-js](https://github.com/Dhali-org/Dhali-js)
