"""Offline tests for the LangGraph buyer-agent quickstart (local HTTP server, no network)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from buyer_agent import parse_offer, run_buyer, stub_payment


class SellerServer:
    """Tiny seller stub: 402 without X-PAYMENT, 200 with it. Records seen headers."""

    def __init__(self, challenge_body: bytes | None = None, status: int = 402):
        self.seen_payments: list[str] = []
        self.challenge_body = challenge_body
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                payment = self.headers.get("X-PAYMENT")
                if payment:
                    server.seen_payments.append(payment)
                    body = json.dumps({"answer": "paid answer"}).encode()
                    self.send_response(200)
                else:
                    if server.challenge_body is not None:
                        body = server.challenge_body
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
                                        "resource": server.url,
                                    }
                                ],
                            }
                        ).encode()
                    self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                return

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/resource"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def seller():
    s = SellerServer()
    yield s
    s.close()


def test_paid_when_offer_is_within_budget(seller):
    state = run_buyer("what is x402?", resource_url=seller.url, max_price_usdc=0.50)

    assert state["decision"] == "pay"
    assert state["result"]["source"] == "paid"
    assert state["result"]["data"] == {"answer": "paid answer"}
    assert state["result"]["payment"].startswith("mock-payment-")
    assert seller.seen_payments == [state["result"]["payment"]]


def test_overpriced_offer_falls_back_to_local_mock():
    seller = SellerServer()  # amount 0.25; we cap at 0.10
    try:
        state = run_buyer("what is x402?", resource_url=seller.url, max_price_usdc=0.10)
    finally:
        seller.close()

    assert state["decision"] == "local_mock"
    assert state["result"]["source"] == "local_mock"
    assert "overpriced" in state["result"]["reason"]
    assert seller.seen_payments == []


def test_malformed_402_body_is_refused():
    seller = SellerServer(challenge_body=b"not json at all")
    try:
        state = run_buyer("q", resource_url=seller.url)
    finally:
        seller.close()

    assert state["decision"] == "refuse"
    assert state["result"] == {"source": "refused", "reason": "402 body is not valid JSON"}
    assert seller.seen_payments == []


def test_unexpected_status_falls_back_to_local_mock():
    seller = SellerServer(status=500, challenge_body=b"boom")
    try:
        state = run_buyer("q", resource_url=seller.url)
    finally:
        seller.close()

    assert state["decision"] == "local_mock"
    assert "expected a 402 challenge, got HTTP 500" in state["result"]["reason"]
    assert seller.seen_payments == []


def test_discover_uses_first_catalog_provider(seller):
    state = run_buyer("q", catalog=[{"name": "demo", "url": seller.url}])

    assert state["resource_url"] == seller.url
    assert state["result"]["source"] == "paid"


@pytest.mark.parametrize(
    "challenge, reason_part",
    [
        ({"accepts": []}, "no accepts list"),
        ({"accepts": [{"scheme": "exact", "network": "base-sepolia", "asset": "USDC", "amount": "abc",
                       "payTo": "0x1", "resource": "http://x/resource"}]}, "invalid amount"),
        ({"accepts": [{"scheme": "exact", "network": "ethereum", "asset": "USDC", "amount": "0.1",
                       "payTo": "0x1", "resource": "http://x/resource"}]}, "no acceptable payment option"),
        ({"accepts": [{"scheme": "exact", "network": "base-sepolia", "asset": "USDC", "amount": "0.1",
                       "payTo": "", "resource": "http://x/resource"}]}, "missing payTo"),
        ({"accepts": [{"scheme": "exact", "network": "base-sepolia", "asset": "USDC", "amount": "0.1",
                       "payTo": "0x1", "resource": "http://other/resource"}]}, "does not match"),
        ("not-a-dict", "not a JSON object"),
    ],
)
def test_parse_offer_rejects_malformed_challenges(challenge, reason_part):
    offer, error = parse_offer(challenge, "http://x/resource")
    assert offer is None
    assert reason_part in error


def test_stub_payment_is_deterministic_and_not_a_real_payment():
    offer = {"resource": "http://x/resource", "amount": 0.25}
    first = stub_payment(offer)
    assert first == stub_payment(offer)
    assert first.startswith("mock-payment-")
    assert len(first) == len("mock-payment-") + 16
