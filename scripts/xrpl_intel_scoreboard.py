"""Outside-demand scoreboard for the XRPL intel SKUs (2-week plan, days 10-14).

Reads docs/proof/proof.json (house / probe / external already classified) and prints,
per XRPL intel SKU: outside calls, distinct outside wallets, outside USDC, house calls.
House payments are never counted as customers.

Success bar (from the ASM revenue-ideas page): >= 3 distinct outside wallets and a
run rate near $100/month across the feed.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

SKUS = ("xrpl-amm-pool-rankings", "xrpl-depth-slippage", "xrpl-issuer-risk")
LAUNCH = datetime(2026, 12, 12, 18, 0, tzinfo=timezone.utc)


def _t(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None


def scoreboard(proof: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows: dict[str, dict] = {s: {"outside_calls": 0, "outside_wallets": set(), "outside_usdc": 0.0, "house_calls": 0} for s in SKUS}
    for p in proof.get("payments", []):
        sku = p.get("sku_id")
        if sku not in rows:
            continue
        r = rows[sku]
        cls = p.get("payer_class")
        if cls == "house":
            r["house_calls"] += 1
        elif cls == "external":
            r["outside_calls"] += 1
            r["outside_wallets"].add((p.get("payer") or "").lower())
            r["outside_usdc"] += int(p.get("amount_atomic") or 0) / 1e6
    wallets = set().union(*(r["outside_wallets"] for r in rows.values()))
    usdc = sum(r["outside_usdc"] for r in rows.values())
    days = max((now - LAUNCH) / timedelta(days=1), 1.0)
    return {
        "as_of": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "days_live": round(days, 2),
        "per_sku": {s: {**r, "outside_wallets": len(r["outside_wallets"]), "outside_usdc": round(r["outside_usdc"], 6)} for s, r in rows.items()},
        "distinct_outside_wallets": len(wallets),
        "outside_usdc": round(usdc, 6),
        "monthly_run_rate_usd_est": round(usdc / days * 30, 2),
        "meets_bar": len(wallets) >= 3 and usdc / days * 30 >= 100,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--proof", default=str(Path(__file__).resolve().parents[1] / "docs" / "proof" / "proof.json"))
    a = ap.parse_args()
    print(json.dumps(scoreboard(json.loads(Path(a.proof).read_text(encoding="utf-8"))), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
