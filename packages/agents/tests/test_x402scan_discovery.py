"""x402scan discovery: unpaid bare probes reach the x402 paywall; param validation is unchanged."""
from __future__ import annotations

import sys
from pathlib import Path

AGENTS = Path(__file__).resolve().parents[1]
if str(AGENTS) not in sys.path:
    sys.path.insert(0, str(AGENTS))

from starlette.requests import Request  # noqa: E402

from x402_prepay_validate import is_bare_unpaid_probe, prepay_validate_x402  # noqa: E402


def _req(path: str, query: str = "", headers: dict[str, str] | None = None) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": query.encode(),
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
    }
    return Request(scope)


GATED = ("/x402/v1/preflight", "/x402/v1/contract-triage", "/x402/v1/intake-resale")


def test_bare_unpaid_probe_falls_through_to_paywall():
    for path in GATED:
        req = _req(path)
        assert is_bare_unpaid_probe(req)
        assert prepay_validate_x402(req) is None


def test_invalid_params_are_still_rejected_free():
    resp = prepay_validate_x402(_req("/x402/v1/contract-triage", "x=1"))
    assert resp is not None and resp.status_code == 400
    resp = prepay_validate_x402(_req("/x402/v1/intake-resale", "pack_id=__nope__"))
    assert resp is not None and resp.status_code == 400


def test_payment_header_keeps_validation():
    req = _req("/x402/v1/contract-triage", "", {"payment-signature": "abc"})
    assert not is_bare_unpaid_probe(req)
    resp = prepay_validate_x402(req)
    assert resp is not None and resp.status_code == 400
