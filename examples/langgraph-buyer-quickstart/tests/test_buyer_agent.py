"""Comprehensive tests for the LangGraph buyer agent quickstart."""

import pytest
from agent import create_buyer_graph

def test_successful_purchase():
    app = create_buyer_graph()
    initial_state = {
        "item_id": "item-001",
        "max_price": 1.0,
        "budget": 10.0,
        "catalog_item": None,
        "challenge": None,
        "decision": None,
        "receipt": None,
        "refusal_reason": None,
    }
    result = app.invoke(initial_state)
    assert result["decision"] == "pay"
    assert result["receipt"] is not None
    assert result["receipt"]["status"] == "success"
    assert result["receipt"]["paid_amount"] == 0.01

def test_refuse_over_max_price():
    app = create_buyer_graph()
    initial_state = {
        "item_id": "item-002",
        "max_price": 10.0,
        "budget": 100.0,
        "catalog_item": None,
        "challenge": None,
        "decision": None,
        "receipt": None,
        "refusal_reason": None,
    }
    result = app.invoke(initial_state)
    assert result["decision"] == "refuse"
    assert "exceeds max_price threshold" in result["refusal_reason"]
    assert result["receipt"] is None

def test_refuse_malformed_challenge():
    app = create_buyer_graph()
    initial_state = {
        "item_id": "item-003",
        "max_price": 10.0,
        "budget": 100.0,
        "catalog_item": None,
        "challenge": None,
        "decision": None,
        "receipt": None,
        "refusal_reason": None,
    }
    result = app.invoke(initial_state)
    assert result["decision"] == "refuse"
    assert "Invalid challenge status" in result["refusal_reason"]
    assert result["receipt"] is None

def test_refuse_unknown_item():
    app = create_buyer_graph()
    initial_state = {
        "item_id": "item-999",
        "max_price": 10.0,
        "budget": 100.0,
        "catalog_item": None,
        "challenge": None,
        "decision": None,
        "receipt": None,
        "refusal_reason": None,
    }
    result = app.invoke(initial_state)
    assert result["decision"] == "refuse"
    assert "not found in catalog" in result["refusal_reason"]
    assert result["receipt"] is None
