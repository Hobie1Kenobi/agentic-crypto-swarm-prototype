"""OpenAPI document covers every published T54 SKU."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml

from identity.catalog import load_published_skus

REPO = Path(__file__).resolve().parents[3]
OPENAPI = REPO / "documentation" / "x402-t54-base" / "openapi" / "agentic-swarm-t54-skus.openapi.yaml"


def _generator():
    path = REPO / "scripts" / "generate_t54_sku_openapi.py"
    spec = importlib.util.spec_from_file_location("generate_t54_sku_openapi", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_openapi_lists_all_seventeen_skus():
    spec = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    catalog = {row["sku_id"]: row for row in load_published_skus()}
    found: dict[str, tuple[str, str]] = {}
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            if method not in {"get", "post"}:
                continue
            oid = op["operationId"]
            if oid == "getHealth":
                assert path == "/health"
                continue
            found[oid] = (method.upper(), path)
    assert len(found) == 17
    by_path = {path: method for method, path in found.values()}
    for sku in catalog.values():
        assert sku["path"] in by_path
        assert by_path[sku["path"]] == sku["method"]
    assert "preflightCheck" in found
    assert "ecosystemPulse" in found
    assert "intakeResalePack" in found
    assert "procurementReadiness" in found


def test_generator_matches_committed_yaml():
    module = _generator()
    assert module.render() == OPENAPI.read_text(encoding="utf-8")
    assert len(module.operations_from_catalog()) == 18
