# Python LangGraph Buyer-Agent Quickstart

This guide provides a step-by-step process to set up and run the LangGraph buyer-agent in an offline mock environment without wallet/keys/payment.

## Prerequisites
- Python 3.x
- Virtual environment

## Setup
1. Clone the repository.
2. Create and activate a virtual environment.
3. Install dependencies.

```bash
python -m venv venv
source venv/bin/activate  # On Windows use `venv\Scripts\activate`
pip install -r requirements.txt
```

## Running the Buyer-Agent
1. Set up the offline mock environment.
2. Run the buyer-agent.

```bash
python buyer_agent.py
```

## Testing
Run the tests to ensure the buyer-agent behaves as expected.

```bash
pytest
```

## Notes
- The buyer-agent will refuse malformed or overpriced offers.
- Payment is stubbed in this offline mock environment.