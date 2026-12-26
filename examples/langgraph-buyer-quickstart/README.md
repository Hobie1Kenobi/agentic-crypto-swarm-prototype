# LangGraph buyer-agent quickstart (offline)

A small, runnable buyer agent built with LangGraph. It asks a seller for a resource,
reads the `402 Payment Required` challenge, decides whether the offer is acceptable,
and only then sends a **stubbed** payment header. No wallet, no private key, no real
payment, no network access: the tests use a local HTTP server on 127.0.0.1.

## Flow

```
discover -> probe (GET -> 402 challenge) -> decide -> pay (stubbed) -> result
                                            |-> local_mock (overpriced / seller error)
                                            |-> refuse (malformed challenge)
```

- **discover** picks a provider URL from the catalog (or uses the one you pass).
- **probe** performs a GET and expects HTTP 402 with a JSON challenge:
  `{"accepts": [{"scheme": "exact", "network": "base-sepolia", "asset": "USDC",
  "amount": "0.25", "payTo": "0x...", "resource": "<the requested URL>"}]}`.
- **decide** validates the challenge: network, asset, positive amount, `payTo` present,
  `resource` matching the requested URL, and amount below your `max_price_usdc` cap.
  A malformed challenge is refused; an overpriced one falls back to the local mock answer.
- **pay** sends `X-PAYMENT: mock-payment-<hash>` (placeholder, not a payment) and reads
  the 200 JSON answer. If the seller fails after that, the agent falls back to local mock.
- **local_mock** returns a deterministic offline answer, no seller involved.

## Run

```bash
cd examples/langgraph-buyer-quickstart
python -m pip install -r requirements.txt
python buyer_agent.py        # runs the demo against a local 402 seller
python -m pytest -q          # offline tests, no external network
```

## Use it from Python

```python
from buyer_agent import run_buyer

state = run_buyer("what is x402?", resource_url="http://127.0.0.1:8080/resource",
                  max_price_usdc=0.50)
print(state["result"])   # {"source": "paid" | "local_mock" | "refused", ...}
```

## What is stubbed, and how to go live later

`stub_payment()` only builds a placeholder header from a hash of the offer. To pay for
real you would replace it with an x402 client that signs a payment for the `accepts`
entry (same graph, one node changed), keep the same `max_price_usdc` guard, and store
keys outside the repository. Everything else stays as is.

## Files

- `buyer_agent.py` — graph, challenge validation, stub payment, local demo seller.
- `test_buyer_agent.py` — offline tests (valid 402, overpriced, malformed, wrong status,
  catalog discovery, offer parser cases, stub determinism).
- `requirements.txt` — pinned to the versions the example was tested with.
