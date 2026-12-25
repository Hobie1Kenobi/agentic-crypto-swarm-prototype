# LangGraph Buyer-Agent Quickstart

A Python LangGraph-based buyer agent that demonstrates offline 402 payment flow handling. This example shows how to discover services, check for payment challenges, validate pricing, and decide whether to pay or use local mock data.

## Features

- **Offline Operation**: No wallet, keys, or real payments required
- **402 Challenge Handling**: Detects and parses payment challenges
- **Price Validation**: Refuses malformed or overpriced requests
- **Mock Data**: Returns simulated responses for testing
- **LangGraph Workflow**: State machine with discover → check → validate → decide → execute

## Installation

```bash
cd examples/langgraph-buyer-quickstart
pip install -r requirements.txt
```

## Usage

### Run the buyer agent

```python
from buyer_agent import run_buyer_agent

# Query a service
result = run_buyer_agent("seller-quality")
print(result)
```

### Run tests

```bash
pytest test_buyer_agent.py -v
```

## Workflow

The buyer agent follows this state machine:

1. **Discover**: Look up service in catalog
2. **Check 402**: Detect payment challenge
3. **Validate**: Check challenge structure and pricing
4. **Decide**: Choose to pay, mock, or refuse
5. **Execute**: Return mock data (no real payment)

## Example Output

```json
{
  "service_url": "seller-quality",
  "challenge": {
    "x402Version": 2,
    "accepts": [
      {
        "scheme": "exact",
        "network": "xrpl:0",
        "amount": "30000",
        "asset": "XRP",
        "payTo": "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh",
        "extra": {
          "priceUsd": "0.020",
          "xrpUsd": "2.0"
        }
      }
    ]
  },
  "decision": "mock",
  "result": {
    "status": 200,
    "body": {
      "schema": "asm.x402.seller-quality.v1",
      "score": 97,
      "verdict": "PASS",
      "mock": true
    }
  },
  "error": null
}
```

## Configuration

### Price Limits

Edit `validate_challenge()` in `buyer_agent.py` to adjust the maximum acceptable price:

```python
if price > 0.05:  # Change this threshold
    return {"decision": "refuse", "error": f"Overpriced: ${price} > $0.05 limit"}
```

### Service Catalog

Edit `discover_service()` to add or modify available services:

```python
services = {
    "seller-quality": {
        "url": "https://api.example.com/x402/v1/xrpl/seller-quality",
        "price_usd": "0.020",
        "network": "xrpl:0",
    },
    # Add more services here
}
```

## Testing

The test suite covers:

- Valid service queries
- Invalid service handling
- Graph structure validation
- State model initialization
- Overpriced service refusal
- Malformed challenge handling

Run all tests:

```bash
pytest test_buyer_agent.py -v
```

## Dependencies

- `langgraph>=0.2.0` - State machine framework
- `pydantic>=2.0.0` - Data validation

See `requirements.txt` for pinned versions.

## Next Steps

To extend this example:

1. **Real HTTP**: Replace mock functions with actual HTTP requests
2. **Payment Integration**: Add wallet signing and payment submission
3. **LLM Decision**: Use LangChain to make intelligent pay/mock decisions
4. **Caching**: Store paid responses to avoid re-payment
5. **Multi-Service**: Query multiple services in parallel

## License

MIT
