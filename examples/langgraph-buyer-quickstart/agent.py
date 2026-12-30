"""LangGraph buyer agent workflow handling 402 challenges with offline mocks."""

from typing import TypedDict, Dict, Any, List, Optional
from langgraph.graph import StateGraph, END
from catalog import get_catalog_item

class BuyerState(TypedDict):
    item_id: str
    max_price: float
    budget: float
    catalog_item: Optional[Dict[str, Any]]
    challenge: Optional[Dict[str, Any]]
    decision: Optional[str]
    receipt: Optional[Dict[str, Any]]
    refusal_reason: Optional[str]

def discover_node(state: BuyerState) -> BuyerState:
    item_id = state.get("item_id")
    item = get_catalog_item(item_id)
    if not item:
        return {
            **state,
            "decision": "refuse",
            "refusal_reason": f"Item {item_id} not found in catalog."
        }
    return {
        **state,
        "catalog_item": item
    }

def check_402_node(state: BuyerState) -> BuyerState:
    if state.get("decision") == "refuse":
        return state
    
    item = state.get("catalog_item")
    if not item:
        return {
            **state,
            "decision": "refuse",
            "refusal_reason": "No catalog item loaded."
        }

    # Validate challenge/item properties
    if item.get("status") != 402:
        return {
            **state,
            "decision": "refuse",
            "refusal_reason": f"Invalid challenge status: expected 402, got {item.get('status')}."
        }

    price = item.get("price_usdc")
    if price is None or not isinstance(price, (int, float)) or price <= 0:
        return {
            **state,
            "decision": "refuse",
            "refusal_reason": f"Malformed price in challenge: {price}."
        }

    if not item.get("pay_to") or not isinstance(item.get("pay_to"), str):
        return {
            **state,
            "decision": "refuse",
            "refusal_reason": "Malformed or missing 'pay_to' address in challenge."
        }

    return {
        **state,
        "challenge": {
            "status": 402,
            "price_usdc": price,
            "pay_to": item.get("pay_to"),
            "currency": item.get("currency", "USDC")
        }
    }

def decide_node(state: BuyerState) -> BuyerState:
    if state.get("decision") == "refuse":
        return state

    challenge = state.get("challenge")
    if not challenge:
        return {
            **state,
            "decision": "refuse",
            "refusal_reason": "No payment challenge found to evaluate."
        }

    price = challenge["price_usdc"]
    max_price = state.get("max_price", 10.0)
    budget = state.get("budget", 100.0)

    if price > max_price:
        return {
            **state,
            "decision": "refuse",
            "refusal_reason": f"Price {price} exceeds max_price threshold {max_price}."
        }

    if price > budget:
        return {
            **state,
            "decision": "refuse",
            "refusal_reason": f"Price {price} exceeds available budget {budget}."
        }

    return {
        **state,
        "decision": "pay"
    }

def pay_or_refuse_node(state: BuyerState) -> BuyerState:
    if state.get("decision") == "pay":
        challenge = state["challenge"]
        return {
            **state,
            "receipt": {
                "status": "success",
                "paid_amount": challenge["price_usdc"],
                "pay_to": challenge["pay_to"],
                "currency": challenge["currency"],
                "stub_receipt_id": "receipt-mock-0001"
            }
        }
    return state

def should_continue(state: BuyerState) -> str:
    if state.get("decision") == "refuse":
        return "end"
    if state.get("catalog_item") is None:
        return "end"
    return "next"

def create_buyer_graph():
    workflow = StateGraph(BuyerState)

    workflow.add_node("discover", discover_node)
    workflow.add_node("check_402", check_402_node)
    workflow.add_node("decide", decide_node)
    workflow.add_node("pay_or_refuse", pay_or_refuse_node)

    workflow.set_entry_point("discover")
    workflow.add_conditional_edges(
        "discover",
        should_continue,
        {"next": "check_402", "end": END}
    )
    workflow.add_conditional_edges(
        "check_402",
        should_continue,
        {"next": "decide", "end": END}
    )
    workflow.add_conditional_edges(
        "decide",
        should_continue,
        {"next": "pay_or_refuse", "end": END}
    )
    workflow.add_edge("pay_or_refuse", END)

    return workflow.compile()
