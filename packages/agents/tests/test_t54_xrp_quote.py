"""Conversion, cache, and fallback for live T54 XRP drop quotes."""
from __future__ import annotations

import logging
from decimal import Decimal

import t54_xrp_quote as q


def setup_function(_fn):
    q.reset_rate_cache()
    q.set_rate_fetch_for_tests(None)


def test_drops_round_up_and_honor_minimum():
    assert q.drops_for_usd("0.025", "2") == 12500
    assert q.drops_for_usd("0.025", "2.5") == 10000
    assert q.drops_for_usd("0.025", "2.0001") == 12500
    assert q.drops_for_usd("0.01", "3") == 3334
    assert q.drops_for_usd("0.0001", "10") == q.MIN_DROPS


def test_rate_is_cached_for_about_a_minute(monkeypatch):
    calls = {"n": 0}
    clock = {"t": 1_000.0}

    def fetch():
        calls["n"] += 1
        return Decimal("2")

    monkeypatch.setattr(q, "fetch_live_xrp_usd", fetch)
    monkeypatch.setattr(q.time, "monotonic", lambda: clock["t"])
    rate, source = q.current_xrp_usd()
    assert (rate, source, calls["n"]) == (Decimal("2"), "live", 1)
    rate, source = q.current_xrp_usd()
    assert (rate, source, calls["n"]) == (Decimal("2"), "cache", 1)
    clock["t"] += q.RATE_TTL_SECONDS + 1
    rate, source = q.current_xrp_usd()
    assert (rate, source, calls["n"]) == (Decimal("2"), "live", 2)


def test_failed_fetch_uses_last_good_then_floor(monkeypatch, caplog):
    clock = {"t": 50.0}
    state = {"fail": False}

    def fetch():
        if state["fail"]:
            raise RuntimeError("amm down")
        return Decimal("1.25")

    monkeypatch.setattr(q, "fetch_live_xrp_usd", fetch)
    monkeypatch.setattr(q.time, "monotonic", lambda: clock["t"])
    caplog.set_level(logging.WARNING, logger="t54_xrp_quote")

    assert q.current_xrp_usd() == (Decimal("1.25"), "live")
    state["fail"] = True
    clock["t"] += q.RATE_TTL_SECONDS + 1
    assert q.current_xrp_usd() == (Decimal("1.25"), "last_good")
    assert "last_good" in caplog.text
    assert "RuntimeError" in caplog.text

    clock["t"] += 1
    assert q.current_xrp_usd() == (Decimal("1.25"), "cache")

    q.reset_rate_cache()
    caplog.clear()
    assert q.current_xrp_usd() == (q.FLOOR_XRP_USD, "floor")
    assert "floor" in caplog.text
    assert str(q.FLOOR_XRP_USD) in caplog.text
