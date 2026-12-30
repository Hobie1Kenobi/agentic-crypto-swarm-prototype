# LangGraph Buyer-Agent Quickstart with Offline Mock 402

A lightweight, zero-key, fully offline quickstart demonstrating how a LangGraph agent discovers items, handles HTTP `402 Payment Required` challenges against a local mock catalog, evaluates price thresholds and budgets, and completes or refuses purchases with explicit guardrail reasons.

## Features
- **LangGraph StateGraph Pipeline**: Structured workflow (`discover` → `check_402` → `decide` → `pay_or_refuse`).
- **Offline Mock 402 Challenges**: Simulates HTTP 402 payment headers and payloads locally without needing real wallets, blockchain keys, or online rpc connections.
- **Robust Guardrails**: Explicitly refuses malformed challenges, items exceeding max price thresholds, or purchases over user budget constraints.
- **Comprehensive Unit Tests**: Full test suite verifying success paths and all edge cases.

## Usage

Run pytest to execute the quickstart tests:

```bash
python -m pytest examples/langgraph-buyer-quickstart/ -v
```
