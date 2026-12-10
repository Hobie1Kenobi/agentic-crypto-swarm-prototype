"""Publisher catalog seal matches the committed snapshot, including Windows newlines."""

from __future__ import annotations

from pathlib import Path

from identity.catalog import (
    build_canonical,
    canonical_preimage,
    hash_snapshot_file,
    load_published_skus,
    normalize_text_bytes,
    recompute_hash,
    sha3_512_hex,
    snapshot_digest_path,
    verify_snapshot,
)


def test_published_catalog_has_seventeen_skus_including_preflight():
    skus = load_published_skus()
    assert len(skus) == 17
    ids = {row["sku_id"] for row in skus}
    assert "agent-preflight-check" in ids
    methods = {row["method"] for row in skus}
    assert methods == {"GET", "POST"}
    assert sum(1 for row in skus if row["method"] == "POST") == 7


def test_committed_snapshot_matches_recompute():
    report = verify_snapshot()
    assert report["ok"] is True
    assert report["skuCount"] == 17
    check = {row["name"]: row for row in report["checks"]}
    assert check["written_file_matches_recompute"]["ok"] is True
    assert check["written_file_matches_recompute"]["written"] == check["written_file_matches_recompute"]["recomputed"]
    stored = snapshot_digest_path().read_text(encoding="utf-8").strip()
    assert stored == recompute_hash()
    assert hash_snapshot_file() == stored


def test_crlf_snapshot_bytes_hash_like_lf_recompute(tmp_path: Path):
    preimage = canonical_preimage(build_canonical())
    crlf = preimage.replace(b"\n", b"\r\n")
    target = tmp_path / "xrpl_catalog_snapshot.json"
    target.write_bytes(b"\xef\xbb\xbf" + crlf)
    folded = normalize_text_bytes(target.read_bytes())
    assert sha3_512_hex(folded) == recompute_hash()
    assert b"\r" not in folded
