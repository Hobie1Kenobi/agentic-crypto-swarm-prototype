"""
LangGraph buyer-agent quickstart: offline mock 402 flow.

This example demonstrates a buyer agent that:
1. Discovers available services
2. Checks for 402 payment challenges
3. Decides whether to pay or use local mock
4. Refuses malformed/overpriced requests
5. Fully offline - no wallet/keys/payment required
"""
from __future__ import annotations

import json
from typing import Any, Literal
from typing_extensions import TypedDict
from langgraph.graph import StateGraph, END


class BuyerState(TypedDict):
    """State for the buyer agent workflow."""
    service_url: str
    challenge: dict[str, Any] | None
    decision: Literal["pay", "mock", "refuse"] | None
    result: dict[str, Any] | None
    error: str | None
    service: dict[str, Any] | None


def discover_service(state: BuyerState) -> dict[str, Any]:
    """
    Discover available services (mock implementation).
    In production, this would query a service registry.
    """
    # Mock service catalog
    services = {
        "seller-quality": {
            "url": "https://api.example.com/x402/v1/xrpl/seller-quality",
            "price_usd": "0.020",
            "network": "xrpl:0",
        },
        "amm-pools": {
            "url": "https://api.example.com/x402/v1/xrpl/amm-pools",
            "price_usd": "0.015",
            "network": "xrpl:0",
        },
    }
    
    # Check if requested service exists
    service_url = state.get("service_url", "")
    service_name = service_url.split("/")[-1] if "/" in service_url else service_url
    if service_name not in services:
        return {"error": f"Service not found: {service_name}", "decision": "refuse"}
    
    return {"service": services[service_name]}


def check_402_challenge(state: BuyerState) -> dict[str, Any]:
    """
    Check for 402 payment challenge (mock implementation).
    In production, this would make an HTTP request and parse the 402 response.
    """
    # If there's already an error, skip
    if state.get("error"):
        return {}
    
    # Mock 402 challenge
    challenge = {
        "x402Version": 2,
        "accepts": [
            {
                "scheme": "exact",
                "network": "xrpl:0",
                "amount": "30000",  # 30,000 drops
                "asset": "XRP",
                "payTo": "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh",
                "extra": {
                    "priceUsd": "0.020",
                    "xrpUsd": "2.0",
                }
            }
        ]
    }
    return {"challenge": challenge}


def validate_challenge(state: BuyerState) -> dict[str, Any]:
    """
    Validate the 402 challenge structure and pricing.
    Refuse malformed or overpriced requests.
    """
    challenge = state.get("challenge")
    if not challenge:
        return {}
    
    # Check structure
    if "accepts" not in challenge:
        return {"error": "Malformed challenge: missing accepts", "decision": "refuse"}
    
    if not challenge["accepts"]:
        return {"error": "Malformed challenge: empty accepts", "decision": "refuse"}
    
    accept = challenge["accepts"][0]
    
    # Check required fields
    required_fields = ["scheme", "network", "amount", "asset", "payTo"]
    for field in required_fields:
        if field not in accept:
            return {"error": f"Malformed challenge: missing {field}", "decision": "refuse"}
    
    # Check pricing (mock: refuse if > $0.05)
    price_usd = accept.get("extra", {}).get("priceUsd", "0")
    try:
        price = float(price_usd)
        if price > 0.05:
            return {"decision": "refuse", "error": f"Overpriced: ${price} > $0.05 limit"}
    except ValueError:
        return {"error": "Invalid price format", "decision": "refuse"}
    
    return {}


def decide_action(state: BuyerState) -> dict[str, Any]:
    """
    Decide whether to pay, use mock, or refuse.
    This is a simple rule-based decision; in production, could use LLM.
    """
    if state.get("error"):
        return {"decision": "refuse"}
    
    if state.get("decision") == "refuse":
        return {}
    
    # For this quickstart, always use mock (no real payment)
    return {"decision": "mock"}


def execute_mock(state: BuyerState) -> dict[str, Any]:
    """
    Execute mock response (no real payment).
    In production, this would either pay and fetch real data, or return cached data.
    """
    # Mock response data
    mock_data = {
        "status": 200,
        "body": {
            "schema": "asm.x402.seller-quality.v1",
            "score": 97,
            "verdict": "PASS",
            "mock": True,
        }
    }
    return {"result": mock_data}


def create_buyer_graph() -> Any:
    """Create the LangGraph workflow for the buyer agent."""
    
    workflow = StateGraph(BuyerState)
    
    # Add nodes
    workflow.add_node("discover", discover_service)
    workflow.add_node("check_402", check_402_challenge)
    workflow.add_node("validate", validate_challenge)
    workflow.add_node("decide", decide_action)
    workflow.add_node("execute_mock", execute_mock)
    
    # Add edges
    workflow.set_entry_point("discover")
    workflow.add_edge("discover", "check_402")
    workflow.add_edge("check_402", "validate")
    workflow.add_edge("validate", "decide")
    
    # Conditional edge: refuse or continue
    def should_continue(state: BuyerState) -> str:
        if state.get("decision") == "refuse":
            return "end"
        return "execute"
    
    workflow.add_conditional_edges(
        "decide",
        should_continue,
        {
            "execute": "execute_mock",
            "end": END,
        }
    )
    
    workflow.add_edge("execute_mock", END)
    
    return workflow.compile()


def run_buyer_agent(service_url: str) -> dict[str, Any]:
    """
    Run the buyer agent workflow.
    
    Args:
        service_url: URL or name of the service to access
        
    Returns:
        Final state with result or error
    """
    graph = create_buyer_graph()
    initial_state: BuyerState = {
        "service_url": service_url,
        "challenge": None,
        "decision": None,
        "result": None,
        "error": None,
        "service": None,
    }
    final_state = graph.invoke(initial_state)
    return final_state


if __name__ == "__main__":
    # Example usage
    result = run_buyer_agent("seller-quality")
    print(json.dumps(result, indent=2))
