"""Quote T54 XRP drops from a USD list price and the live XRP/USD rate.

The rate is the same XRP/RLUSD AMM mid the intel preview already uses
(`marketplace.skus.xrpl_intel.xrp_usd_mid`). It is cached for about 60 seconds.
A failed fetch reuses the last good rate. With no rate at all, quotes use a
low static floor so the drop amount is not too small, and that fallback is logged.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
from typing import Callable

logger = logging.getLogger("t54_xrp_quote")

RATE_TTL_SECONDS = 60
DROPS_PER_XRP = 1_000_000
# 0.001 XRP. Below this, facilitators and the old hello ping treat the quote as dust.
MIN_DROPS = 1000
# Used only when a live rate has never succeeded. A low XRP price yields more drops.
FLOOR_XRP_USD = Decimal("0.50")

_lock = threading.Lock()
_cache: tuple[float, Decimal, str] | None = None
_last_good: Decimal | None = None
_fetch: Callable[[], Decimal] | None = None


def reset_rate_cache() -> None:
    global _cache, _last_good
    with _lock:
        _cache = None
        _last_good = None


def set_rate_fetch_for_tests(fetch: Callable[[], Decimal] | None) -> None:
    """Replace the live fetch. Pass None to restore the AMM mid. Tests only."""
    global _fetch
    _fetch = fetch


def drops_for_usd(price_usd: str | Decimal, xrp_usd: str | Decimal) -> int:
    """Whole drops for a USD list price at an XRP/USD rate. Rounds up, then applies the minimum."""
    usd = Decimal(str(price_usd))
    rate = Decimal(str(xrp_usd))
    if usd <= 0:
        raise ValueError("price_usd must be positive")
    if rate <= 0:
        raise ValueError("xrp_usd must be positive")
    raw = (usd / rate) * Decimal(DROPS_PER_XRP)
    drops = int(raw.to_integral_value(rounding=ROUND_CEILING))
    if drops < MIN_DROPS:
        return MIN_DROPS
    return drops


def fetch_live_xrp_usd() -> Decimal:
    """XRP/USD mid from the XRP/RLUSD AMM, same reference as the intel preview."""
    if _fetch is not None:
        return Decimal(str(_fetch()))
    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from marketplace.skus.xrpl_intel import xrp_usd_mid

    return Decimal(str(xrp_usd_mid()))


def current_xrp_usd() -> tuple[Decimal, str]:
    """Return (xrp_usd, source). source is live, cache, last_good, or floor."""
    global _cache, _last_good
    now = time.monotonic()
    with _lock:
        if _cache is not None and now - _cache[0] < RATE_TTL_SECONDS:
            return _cache[1], "cache"

    try:
        rate = Decimal(str(fetch_live_xrp_usd()))
        if rate <= 0:
            raise ValueError("non-positive xrp/usd")
    except Exception as exc:
        with _lock:
            if _last_good is not None:
                chosen, source = _last_good, "last_good"
            else:
                chosen, source = FLOOR_XRP_USD, "floor"
            _cache = (time.monotonic(), chosen, source)
        logger.warning(
            "t54 XRP/USD fetch failed (%s); using %s rate %s",
            exc.__class__.__name__,
            source,
            chosen,
        )
        return chosen, source

    with _lock:
        _last_good = rate
        _cache = (time.monotonic(), rate, "live")
    return rate, "live"


def quote_drops(price_usd: str | Decimal) -> tuple[int, Decimal, str]:
    """Drops to put on a 402, plus the rate and where it came from."""
    rate, source = current_xrp_usd()
    return drops_for_usd(price_usd, rate), rate, source
