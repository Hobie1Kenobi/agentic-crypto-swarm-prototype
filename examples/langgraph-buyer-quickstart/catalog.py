"""Local mock catalog and 402 challenge definitions for the buyer agent quickstart."""

from typing import Dict, Any, List

MOCK_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "item-001",
        "name": "Basic AI Prompt Brief",
        "price_usdc": 0.01,
        "status": 402,
        "pay_to": "0xMockMerchant1234567890123456789012345678",
        "currency": "USDC",
    },
    {
        "id": "item-002",
        "name": "Expensive Enterprise Dataset",
        "price_usdc": 50.0,
        "status": 402,
        "pay_to": "0xMockMerchant1234567890123456789012345678",
        "currency": "USDC",
    },
    {
        "id": "item-003",
        "name": "Malformed Challenge Item",
        "price_usdc": -1.0,
        "status": 200,  # Invalid 402 status or malformed
        "pay_to": "",
        "currency": "INVALID",
    }
]

def get_catalog_item(item_id: str) -> Dict[str, Any]:
    for item in MOCK_CATALOG:
        if item["id"] == item_id:
            return item
    return None
