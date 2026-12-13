"""
Load T54 seller SKU definitions from JSON (see config/t54_seller_skus.json).
"""
from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any


def _agents_dir() -> Path:
    return Path(__file__).resolve().parent


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_t54_seller_skus() -> list[dict[str, Any]]:
    env_path = (os.getenv("T54_SELLER_SKUS_JSON") or "").strip()
    candidates: list[Path] = []
    if env_path:
        p = Path(env_path)
        candidates.append(p)
        if not p.is_absolute():
            candidates.append(_repo_root() / env_path)
            candidates.append(_agents_dir() / env_path)
    candidates.append(_agents_dir() / "config" / "t54_seller_skus.json")

    data: dict[str, Any] | None = None
    for p in candidates:
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            break
    if not data:
        raise FileNotFoundError("T54 seller SKU file not found; set T54_SELLER_SKUS_JSON or add config/t54_seller_skus.json")

    skus = data.get("skus") if isinstance(data, dict) else data
    if not isinstance(skus, list) or not skus:
        raise ValueError("t54_seller_skus.json: missing non-empty 'skus' array")

    out: list[dict[str, Any]] = []
    for row in skus:
        if not isinstance(row, dict):
            continue
        sid = str(row.get("sku_id", "")).strip()
        path = str(row.get("path", "")).strip()
        handler = str(row.get("handler", "")).strip()
        desc = str(row.get("description", sid)).strip()
        price_usd = _price_usd(row.get("price_usd"))
        price_drops = _price_drops(row.get("price_drops"))
        if not sid or not path.startswith("/") or not handler:
            raise ValueError(f"invalid SKU row: {row!r}")
        if price_usd is None and price_drops is None:
            raise ValueError(f"SKU {sid} needs price_usd or price_drops")
        item = {
            "sku_id": sid,
            "path": path,
            "description": desc,
            "handler": handler,
        }
        if price_usd is not None:
            item["price_usd"] = price_usd
            item["drops_dynamic"] = True
        if price_drops is not None:
            item["price_drops"] = price_drops
        out.append(item)
    return out


def _price_usd(raw: Any) -> str | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        usd = Decimal(str(raw).strip())
    except Exception as exc:
        raise ValueError(f"invalid price_usd {raw!r}") from exc
    if usd <= 0:
        raise ValueError(f"invalid price_usd {raw!r}")
    return format(usd, "f")


def _price_drops(raw: Any) -> int | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        drops = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid price_drops {raw!r}") from exc
    if drops <= 0:
        raise ValueError(f"invalid price_drops {raw!r}")
    return drops
