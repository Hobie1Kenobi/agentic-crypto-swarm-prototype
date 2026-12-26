"""LangGraph buyer-agent quickstart: discover -> probe 402 -> decide -> pay (stubbed) -> result.

Offline by design: no wallet, no private key, no real payment. The "payment" step
sends a placeholder header (``X-PAYMENT: mock-payment-...``) so the whole flow can be
exercised against a local HTTP server in tests.

Run the demo:

    python buyer_agent.py
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

ALLOWED_NETWORKS = ("base-sepolia",)
ASSET = "USDC"
DEFAULT_MAX_PRICE_USDC = 0.50


class BuyerState(TypedDict, total=False):
    query: str
    catalog: list[dict[str, str]]
    resource_url: str
    max_price_usdc: float
    http_status: int
    offer: dict[str, Any]
    probe_error: str
    decision: str
    reason: str
    payment_header: str
    result: dict[str, Any]


def default_http_get(url: str, headers: dict[str, str] | None = None) -> tuple[int, str]:
    """GET ``url`` and return (status, body text). HTTP errors are returned, not raised."""
    request = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def parse_offer(challenge: Any, resource_url: str) -> tuple[dict[str, Any] | None, str | None]:
    """Validate a 402 challenge and return the first usable offer, or (None, reason)."""
    if not isinstance(challenge, dict):
        return None, "challenge is not a JSON object"
    accepts = challenge.get("accepts")
    if not isinstance(accepts, list) or not accepts:
        return None, "challenge has no accepts list"
    for item in accepts:
        if not isinstance(item, dict):
            return None, "accepts entry is not an object"
        if item.get("scheme") != "exact":
            continue
        if item.get("network") not in ALLOWED_NETWORKS or item.get("asset") != ASSET:
            continue
        try:
            amount = float(item.get("amount"))
        except (TypeError, ValueError):
            return None, f"invalid amount: {item.get('amount')!r}"
        if amount <= 0:
            return None, "amount must be positive"
        pay_to = item.get("payTo")
        if not isinstance(pay_to, str) or not pay_to.strip():
            return None, "missing payTo"
        if item.get("resource") != resource_url:
            return None, "offer resource does not match the requested URL"
        return {
            "network": item["network"],
            "asset": ASSET,
            "amount": amount,
            "pay_to": pay_to,
            "resource": item["resource"],
        }, None
    return None, "no acceptable payment option in challenge"


def stub_payment(offer: dict[str, Any]) -> str:
    """Build a deterministic placeholder payment header. Not a real payment."""
    seed = f"{offer['resource']}|{offer['amount']}".encode()
    return "mock-payment-" + hashlib.sha256(seed).hexdigest()[:16]


def build_graph(http_get: Callable[..., tuple[int, str]] = default_http_get):
    """Compile the buyer-agent graph. ``http_get`` is injectable for tests."""

    def discover(state: BuyerState) -> BuyerState:
        if state.get("resource_url"):
            return {}
        catalog = state.get("catalog") or []
        if not catalog:
            return {"probe_error": "no provider in catalog"}
        return {"resource_url": catalog[0].get("url", "")}

    def probe(state: BuyerState) -> BuyerState:
        url = state.get("resource_url") or ""
        if not url:
            return {"probe_error": "no resource URL to probe"}
        status, body = http_get(url)
        if status != 402:
            return {
                "http_status": status,
                "probe_error": f"expected a 402 challenge, got HTTP {status}",
            }
        try:
            challenge = json.loads(body)
        except ValueError:
            return {"http_status": status, "probe_error": "402 body is not valid JSON"}
        offer, error = parse_offer(challenge, url)
        if error:
            return {"http_status": status, "probe_error": error}
        return {"http_status": status, "offer": offer}

    def decide(state: BuyerState) -> BuyerState:
        if state.get("probe_error"):
            if state.get("http_status") not in (402, None):
                # seller unreachable or not speaking 402 -> use the local mock answer
                return {"decision": "local_mock", "reason": state["probe_error"]}
            return {"decision": "refuse", "reason": state["probe_error"]}
        offer = state.get("offer")
        if not offer:
            return {"decision": "refuse", "reason": "no valid offer"}
        cap = float(state.get("max_price_usdc", DEFAULT_MAX_PRICE_USDC))
        if offer["amount"] > cap:
            return {
                "decision": "local_mock",
                "reason": f"overpriced: {offer['amount']} USDC is above the {cap} USDC cap",
            }
        return {"decision": "pay", "reason": "offer within budget"}

    def pay(state: BuyerState) -> BuyerState:
        header = stub_payment(state["offer"])
        status, body = http_get(state["resource_url"], headers={"X-PAYMENT": header})
        if status != 200:
            return {
                "payment_header": header,
                "reason": f"seller answered HTTP {status} after stubbed payment",
            }
        try:
            payload = json.loads(body)
        except ValueError:
            return {"payment_header": header, "reason": "seller answered non-JSON body"}
        return {
            "payment_header": header,
            "result": {"source": "paid", "payment": header, "data": payload},
        }

    def local_mock(state: BuyerState) -> BuyerState:
        return {
            "result": {
                "source": "local_mock",
                "answer": f"Local mock answer for: {state.get('query', '')}",
                "reason": state.get("reason", ""),
            }
        }

    def refuse(state: BuyerState) -> BuyerState:
        return {"result": {"source": "refused", "reason": state.get("reason", "")}}

    graph = StateGraph(BuyerState)
    graph.add_node("discover", discover)
    graph.add_node("probe", probe)
    graph.add_node("decide", decide)
    graph.add_node("pay", pay)
    graph.add_node("local_mock", local_mock)
    graph.add_node("refuse", refuse)
    graph.add_edge(START, "discover")
    graph.add_edge("discover", "probe")
    graph.add_edge("probe", "decide")
    graph.add_conditional_edges(
        "decide",
        lambda state: state.get("decision", "refuse"),
        {"pay": "pay", "local_mock": "local_mock", "refuse": "refuse"},
    )
    graph.add_conditional_edges(
        "pay",
        lambda state: "done" if state.get("result") else "fallback",
        {"done": END, "fallback": "local_mock"},
    )
    graph.add_edge("local_mock", END)
    graph.add_edge("refuse", END)
    return graph.compile()


def run_buyer(
    query: str,
    resource_url: str | None = None,
    catalog: list[dict[str, str]] | None = None,
    max_price_usdc: float = DEFAULT_MAX_PRICE_USDC,
    http_get: Callable[..., tuple[int, str]] = default_http_get,
) -> BuyerState:
    """Run the buyer agent once and return the final state."""
    app = build_graph(http_get=http_get)
    initial: BuyerState = {"query": query, "max_price_usdc": max_price_usdc}
    if resource_url:
        initial["resource_url"] = resource_url
    if catalog:
        initial["catalog"] = catalog
    return app.invoke(initial)


if __name__ == "__main__":
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class DemoHandler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if "X-PAYMENT" in self.headers:
                body = json.dumps({"answer": "Paid answer from the local demo seller."}).encode()
                self.send_response(200)
            else:
                body = json.dumps(
                    {
                        "x402Version": 1,
                        "accepts": [
                            {
                                "scheme": "exact",
                                "network": "base-sepolia",
                                "asset": "USDC",
                                "amount": "0.25",
                                "payTo": "0xMockSellerAddress",
                                "resource": f"http://127.0.0.1:{self.server.server_address[1]}/resource",
                            }
                        ],
                    }
                ).encode()
                self.send_response(402)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), DemoHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/resource"
    final = run_buyer("what is x402?", resource_url=url)
    print(json.dumps(final["result"], indent=2))
    server.shutdown()
