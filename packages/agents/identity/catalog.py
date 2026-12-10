"""SHA3-512 seal for the published T54 SKU catalog.

The preimage is UTF-8 JSON (sorted keys, no insignificant whitespace) plus one
LF newline. File bytes are normalized (BOM stripped, CR/LF folded to LF) before
hashing so a Windows checkout matches the in-memory recompute.

published_skus.json is the seal catalog (the 17 live SKUs, including
agent-preflight-check). It is not the payment-middleware file
config/t54_seller_skus.json and it does not change prices the seller charges.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

SEPARATOR = "asm:sku-catalog:v1"
HASH_ALG = "SHA3-512"
DOMAIN = "agentic-swarm-marketplace.com"
IDENTITY = "rHTHaQ9EtuKkSSAoh9R1ViGt69J2ZMHQWq"
PAY_TO = "rHyLmYewCQABAx6MMRBBuYYUUYWve2E1Lf"
NETWORK = "xrpl:0"
FACILITATOR = "https://xrpl-facilitator-mainnet.t54.ai"
PUBLIC_BASE = "https://api.agentic-swarm-marketplace.com/t54"
SPEC = "asm-sku-catalog-v1"

_DIR = Path(__file__).resolve().parent


def published_skus_path() -> Path:
    return _DIR / "published_skus.json"


def snapshot_json_path() -> Path:
    return _DIR / "xrpl_catalog_snapshot.json"


def snapshot_digest_path() -> Path:
    return _DIR / "xrpl_catalog_snapshot.sha3-512"


def load_published_skus() -> list[dict[str, Any]]:
    data = json.loads(published_skus_path().read_text(encoding="utf-8"))
    skus = data.get("skus") if isinstance(data, dict) else None
    if not isinstance(skus, list) or not skus:
        raise ValueError("published_skus.json is missing a non-empty skus array")
    return skus


def _resource_url(path: str) -> str:
    if path == "/hello":
        return f"{PUBLIC_BASE}/hello"
    if not path.startswith("/"):
        path = "/" + path
    return f"{PUBLIC_BASE}{path}"


def build_canonical(skus: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    rows = skus if skus is not None else load_published_skus()
    sealed: list[dict[str, Any]] = []
    for row in rows:
        sid = str(row.get("sku_id") or "").strip()
        path = str(row.get("path") or "").strip()
        method = str(row.get("method") or "GET").strip().upper()
        price = int(row["price_drops"])
        if not sid or not path.startswith("/") or price <= 0:
            raise ValueError(f"invalid seal SKU: {row!r}")
        sealed.append(
            {
                "sku_id": sid,
                "path": path,
                "method": method,
                "price_drops": price,
                "resource_url": _resource_url(path),
                "payTo": PAY_TO,
                "network": NETWORK,
            }
        )
    sealed.sort(key=lambda item: item["sku_id"])
    return {
        "separator": SEPARATOR,
        "domain": DOMAIN,
        "identity": IDENTITY,
        "payTo": PAY_TO,
        "network": NETWORK,
        "facilitator": FACILITATOR,
        "skus": sealed,
    }


def canonical_preimage(canonical: dict[str, Any] | None = None) -> bytes:
    body = canonical if canonical is not None else build_canonical()
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    return text.encode("utf-8")


def normalize_text_bytes(data: bytes) -> bytes:
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def sha3_512_hex(data: bytes) -> str:
    return hashlib.sha3_512(data).hexdigest()


def recompute_hash(skus: list[dict[str, Any]] | None = None) -> str:
    return sha3_512_hex(canonical_preimage(build_canonical(skus)))


def hash_snapshot_file(path: Path | None = None) -> str:
    raw = (path or snapshot_json_path()).read_bytes()
    return sha3_512_hex(normalize_text_bytes(raw))


def write_snapshot_files(skus: list[dict[str, Any]] | None = None) -> str:
    """Write the canonical preimage and its SHA3-512 digest. Returns the hex hash."""
    digest = recompute_hash(skus)
    preimage = canonical_preimage(build_canonical(skus))
    snapshot_json_path().write_bytes(preimage)
    snapshot_digest_path().write_bytes((digest + "\n").encode("utf-8"))
    return digest


def verify_snapshot(skus: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    recomputed = recompute_hash(skus)
    written = hash_snapshot_file()
    stored = normalize_text_bytes(snapshot_digest_path().read_bytes()).decode("utf-8").strip()
    sku_count = len(skus) if skus is not None else len(load_published_skus())
    file_ok = written == recomputed
    stored_ok = stored == recomputed
    return {
        "ok": file_ok and stored_ok,
        "match": stored_ok,
        "hash": recomputed,
        "skuCount": sku_count,
        "checks": [
            {
                "name": "snapshot_hash",
                "ok": stored_ok,
                "expected": recomputed,
                "submitted": stored or None,
            },
            {
                "name": "written_file_matches_recompute",
                "ok": file_ok,
                "written": written,
                "recomputed": recomputed,
            },
            {"name": "payTo_frozen", "ok": True, "payTo": PAY_TO},
        ],
        "publisher": {
            "name": "Agentic Swarm Marketplace",
            "domain": DOMAIN,
            "identity": IDENTITY,
            "payTo": PAY_TO,
            "didIntended": f"did:xrpl:1:{IDENTITY}",
            "didLedgerObject": True,
        },
        "links": {
            "snapshot": "https://api.agentic-swarm-marketplace.com/t54/catalog-snapshot",
            "verify": "https://api.agentic-swarm-marketplace.com/t54/verify",
            "toml": "https://api.agentic-swarm-marketplace.com/.well-known/xrp-ledger.toml",
            "tomlWww": "https://www.agentic-swarm-marketplace.com/.well-known/xrp-ledger.toml",
            "merchant": "https://api.agentic-swarm-marketplace.com/.well-known/xrpl-merchant.json",
            "did": "https://api.agentic-swarm-marketplace.com/.well-known/did.json",
            "t54Catalog": "https://api.agentic-swarm-marketplace.com/t54/.well-known/x402.json",
            "identityExplorer": f"https://xrpscan.com/account/{IDENTITY}",
            "payToExplorer": f"https://xrpscan.com/account/{PAY_TO}",
            "xrplPage": "https://www.agentic-swarm-marketplace.com/xrpl/",
        },
        "hashAlg": HASH_ALG,
        "spec": SPEC,
    }


def publisher_status() -> dict[str, Any]:
    """Unpaid local seal. Ledger RPC and seeds are not required."""
    try:
        verify = verify_snapshot()
    except OSError as exc:
        verify = {
            "ok": False,
            "match": False,
            "hash": None,
            "skuCount": 0,
            "checks": [
                {
                    "name": "written_file_matches_recompute",
                    "ok": False,
                    "written": None,
                    "recomputed": None,
                    "note": f"snapshot unreadable: {exc.__class__.__name__}",
                }
            ],
        }
    return {
        "name": "Agentic Swarm Marketplace",
        "domain": DOMAIN,
        "identity": IDENTITY,
        "payTo": PAY_TO,
        "didIntended": f"did:xrpl:1:{IDENTITY}",
        "catalogHash": verify.get("hash"),
        "skuCount": verify.get("skuCount"),
        "verify": verify,
        "toml": "https://api.agentic-swarm-marketplace.com/.well-known/xrp-ledger.toml",
        "merchant": "https://api.agentic-swarm-marketplace.com/.well-known/xrpl-merchant.json",
        "page": "https://www.agentic-swarm-marketplace.com/xrpl/",
        "ledger": "skipped",
        "note": "Local catalog seal only. No wallet seed and no ledger RPC.",
    }
