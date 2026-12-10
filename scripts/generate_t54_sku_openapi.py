#!/usr/bin/env python3
"""Regenerate the T54 SKU OpenAPI document from the published SKU catalog.

Source of SKU identity, method, and path:
  packages/agents/identity/published_skus.json

Query parameters and summaries are the operation metadata below. Every catalog
SKU is emitted even when metadata is missing, so the spec cannot drop a SKU.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "packages" / "agents") not in sys.path:
    sys.path.insert(0, str(ROOT / "packages" / "agents"))

from identity.catalog import load_published_skus  # noqa: E402

OUT = ROOT / "documentation" / "x402-t54-base" / "openapi" / "agentic-swarm-t54-skus.openapi.yaml"

def _q(name: str, description: str, *, required: bool = False, schema: dict | None = None) -> dict:
    return {
        "name": name,
        "required": required,
        "description": description,
        "schema": schema or {"type": "string"},
    }


def _post(operation_id: str, summary: str, description: str) -> dict:
    return {
        "operationId": operation_id,
        "summary": summary,
        "description": description,
        "parameters": [
            _q(
                "payload",
                "Optional JSON object encoded as a query string. The POST JSON body is the primary input.",
            )
        ],
        "requestBody": description,
    }


HEALTH = {
    "operationId": "getHealth",
    "method": "GET",
    "path": "/health",
    "tag": "health",
    "summary": "Seller health and LLM probe",
    "description": "Returns JSON including `llm` probe; does not require payment.",
    "parameters": [],
}

# operationId / summary / query parameters. Paths and methods come from the catalog.
OPERATION_META: dict[str, dict] = {
    "hello": {
        "operationId": "helloPing",
        "summary": "Micropayment ping (cheapest SKU)",
        "description": "Confirms HTTP 402 + T54 facilitator path; minimal JSON body.",
        "parameters": [],
    },
    "agent-preflight-check": {
        "operationId": "preflightCheck",
        "summary": "Agent pre-flight check",
        "description": (
            "Screen a Base contract, a seller/payTo (Base 0x… or XRPL classic r…), "
            "and an optional resource URL. Returns SAFE, RISKY, or INCONCLUSIVE "
            "(lookup failures are never RISKY)."
        ),
        "parameters": [
            _q("contractAddress", "Base EVM contract to screen (0x + 40 hex)."),
            _q("payTo", "Seller settlement address: Base 0x… or XRPL classic r…."),
            _q("resource", "Optional x402 resource URL claimed by the seller."),
            _q(
                "network",
                "Optional CAIP-2 network.",
                schema={"type": "string", "enum": ["eip155:8453", "xrpl:mainnet", "xrpl:0"]},
            ),
        ],
    },
    "structured-query": {
        "operationId": "structuredQuery",
        "summary": "Constitution-safe short LLM answer",
        "description": "Listing-friendly GET with `q` query parameter.",
        "parameters": [
            _q(
                "q",
                "Natural-language question for a short constitution-safe answer (max 512 chars).",
                schema={
                    "type": "string",
                    "maxLength": 512,
                    "default": "What is ethical agent commerce?",
                },
            )
        ],
    },
    "research-brief": {
        "operationId": "researchBrief",
        "summary": "Multi-section research brief",
        "description": "GET topic and optional context. Optional URLs may appear in context.",
        "parameters": [
            _q("topic", "Subject line for the multi-section research brief (max 256 chars).", schema={"type": "string", "maxLength": 256}),
            _q("context", "Optional extra context, URLs, or constraints for the brief (max 2000 chars).", schema={"type": "string", "maxLength": 2000}),
        ],
    },
    "constitution-audit-lite": {
        "operationId": "constitutionAuditLite",
        "summary": "Heuristic constitution / ethics review",
        "description": "Heuristic constitution / ethics review of a prompt excerpt.",
        "parameters": [
            _q(
                "prompt_snippet",
                "Text or agent instruction excerpt to screen for constitution / ethics heuristics (max 4000 chars).",
                schema={"type": "string", "maxLength": 4000},
            )
        ],
    },
    "ecosystem-pulse": {
        "operationId": "ecosystemPulse",
        "summary": "PoCon ecosystem pulse",
        "description": "Operational marketplace snapshot for XRPL agents.",
        "parameters": [
            _q(
                "fresh",
                "0 returns the cached pulse. 1 rebuilds it.",
                schema={"type": "string", "enum": ["0", "1"], "default": "0"},
            )
        ],
    },
    "agent-commerce-data": {
        "operationId": "agentCommerceData",
        "summary": "Verifiable swarm proof + x402 commerce bundle (premium)",
        "description": "Verifiable swarm proof and x402 commerce bundle.",
        "parameters": [
            _q(
                "depth",
                "Payload size — standard (smaller bundle) or full (more evidence rows).",
                schema={"type": "string", "enum": ["standard", "full"], "default": "standard"},
            )
        ],
    },
    "airdrop-intelligence-report": {
        "operationId": "airdropIntelligence",
        "summary": "Airdrop / incentive screening (Farm Score, risk flags)",
        "description": "Constitution-first airdrop and incentive screening. Farm Score 0–100. No on-chain execution.",
        "parameters": [
            _q("topic", "Airdrop or incentive topic to score (Farm Score, narrative screening).", schema={"type": "string", "maxLength": 256}),
            _q("context", "Optional free-text context or links for the screening report (max 4000 chars).", schema={"type": "string", "maxLength": 4000}),
            _q(
                "contractAddress",
                "Optional EVM contract on Base for Tier-1 triage merge.",
                schema={"type": "string", "pattern": "^0x[a-fA-F0-9]{40}$"},
            ),
        ],
    },
    "peer-origin-verify": {
        "operationId": "peerOriginVerify",
        "summary": "Audit another XRPL x402 origin",
        "description": (
            "Read-only HTTP + XRPL RPC audit of a third-party origin (Domain, DID, Credential, "
            "catalog hash). Settlement is Hub/peer inbound to ASM payTo — not operator ignition. "
            "GET `url` must be https on a public host."
        ),
        "parameters": [
            _q("url", "Other merchant origin or well-known URL (https only).", required=True, schema={"type": "string", "maxLength": 512}),
            _q("identity", "Optional identity r-address to pin (otherwise discovered).", schema={"type": "string", "maxLength": 48}),
            _q("payTo", "Optional T54 payTo r-address to pin.", schema={"type": "string", "maxLength": 48}),
            _q(
                "credentialType",
                "Credential type hex label to check.",
                schema={"type": "string", "default": "ASM-T54-PayTo", "maxLength": 64},
            ),
        ],
    },
    "intake-resale-pack": {
        "operationId": "intakeResalePack",
        "summary": "Replay a minted intake resale pack",
        "description": "Replay a minted intake resale pack by pack_id. Dual-rail with the Base USDC listing.",
        "parameters": [
            _q("pack_id", "Intake resale pack id. Public demo: demo.", required=True, schema={"type": "string", "maxLength": 128})
        ],
    },
}


OPERATION_META.update(
    {
        "procurement-readiness": _post(
            "procurementReadiness",
            "LCG procurement readiness scan",
            "Analyzes a technology purchase request, RFQ, or BOM. Returns readiness score, missing specs, risks, and next actions. No live distributor pricing.",
        ),
        "specification-normalizer": _post(
            "specificationNormalizer",
            "LCG product specification normalizer",
            "Structured fields from inconsistent product language.",
        ),
        "quote-completeness-audit": _post(
            "quoteCompletenessAudit",
            "LCG quote completeness audit",
            "Line totals, MPNs, and freight, tax, expiry, or warranty gaps.",
        ),
        "rfp-requirement-extractor": _post(
            "rfpRequirementExtractor",
            "LCG RFP technology requirement extractor",
            "Mandatory requirements, deadlines, certifications, and clarification questions. Not legal advice.",
        ),
        "bid-fit-score": _post(
            "bidFitScore",
            "LCG bid fit score",
            "Pursue or no-go style fit for VARs, MSPs, and government contractors.",
        ),
        "bom-risk-audit": _post(
            "bomRiskAudit",
            "LCG technology BOM risk audit",
            "Incomplete configs, missing licenses or optics, duplicates, and EOL risks.",
        ),
        "purchase-readiness-package": _post(
            "purchaseReadinessPackage",
            "LCG purchase readiness package",
            "Normalized requirements, compliance matrix, supplier questions, and a draft inquiry. Distributor lookups are credentials_required.",
        ),
    }
)


def _y(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _schema_lines(schema: dict, indent: int) -> list[str]:
    pad = " " * indent
    lines: list[str] = []
    for key, val in schema.items():
        if isinstance(val, list):
            rendered = ", ".join(_y(item) if isinstance(item, str) else json.dumps(item) for item in val)
            lines.append(f"{pad}{key}: [{rendered}]")
        elif isinstance(val, bool):
            lines.append(f"{pad}{key}: {'true' if val else 'false'}")
        elif isinstance(val, int):
            lines.append(f"{pad}{key}: {val}")
        else:
            lines.append(f"{pad}{key}: {_y(str(val))}")
    return lines


def _operation_yaml(op: dict) -> str:
    method = op["method"].lower()
    lines = [
        f"  {op['path']}:",
        f"    {method}:",
        f"      tags: [{op['tag']}]",
        f"      summary: {_y(op['summary'])}",
        f"      description: {_y(op['description'])}",
        f"      operationId: {op['operationId']}",
    ]
    params = op.get("parameters") or []
    if params:
        lines.append("      parameters:")
        for param in params:
            lines.append(f"        - name: {param['name']}")
            lines.append("          in: query")
            lines.append(f"          required: {'true' if param.get('required') else 'false'}")
            lines.append(f"          description: {_y(param['description'])}")
            lines.append("          schema:")
            lines.extend(_schema_lines(param.get("schema") or {"type": "string"}, 12))
    if op["method"] == "POST":
        lines.extend(
            [
                "      requestBody:",
                "        required: true",
                "        content:",
                "          application/json:",
                "            schema:",
                "              type: object",
                "              additionalProperties: true",
                f"              description: {_y(op.get('requestBody') or op['description'])}",
            ]
        )
    lines.extend(
        [
            "      responses:",
            '        "200":',
            f"          description: {_y('OK' if op['tag'] == 'health' else 'Paid response')}",
        ]
    )
    if op["tag"] != "health":
        lines.extend(
            [
                '        "402":',
                '          $ref: "#/components/responses/PaymentRequiredT54"',
            ]
        )
    return "\n".join(lines)


def operations_from_catalog() -> list[dict]:
    ops = [dict(HEALTH)]
    seen: set[str] = set()
    for sku in load_published_skus():
        sid = sku["sku_id"]
        if sid in seen:
            raise SystemExit(f"duplicate sku_id in published catalog: {sid}")
        seen.add(sid)
        meta = OPERATION_META.get(sid, {})
        if not meta:
            raise SystemExit(f"missing OpenAPI metadata for catalog SKU {sid}")
        ops.append(
            {
                "sku_id": sid,
                "operationId": meta["operationId"],
                "method": str(sku["method"]).upper(),
                "path": sku["path"],
                "tag": "sku-paid",
                "summary": meta["summary"],
                "description": meta["description"],
                "parameters": meta.get("parameters") or [],
                "requestBody": meta.get("requestBody"),
            }
        )
    return ops


_HEADER = """openapi: 3.0.3
info:
  title: Agentic Swarm Marketplace — T54 XRPL x402 SKUs
  description: |
    Machine-readable catalog for LLM tool selection. Generated from
    packages/agents/identity/published_skus.json by scripts/generate_t54_sku_openapi.py.
    All paid routes return **HTTP 402 Payment Required** until the T54 facilitator
    accepts an XRPL payment proof (see `components.responses.PaymentRequiredT54`).
    Prices are enforced by the seller, not by this document.
    Base URL is your public origin: set **`T54_SELLER_PUBLIC_BASE_URL`** (no trailing slash).
  version: "1.1.0"
  contact:
    name: Agentic Swarm Marketplace
    url: https://github.com/Hobie1Kenobi/agentic-crypto-swarm-prototype

servers:
  - url: "{origin}"
    description: |
      Public seller origin, no trailing slash. Must match env `T54_SELLER_PUBLIC_BASE_URL`.
      Unified stack example: `https://api.agentic-swarm-marketplace.com/t54`.

tags:
  - name: health
    description: Unpaid liveness (no 402).
  - name: sku-paid
    description: Paid SKUs — expect 402 on first request without payment proof.

paths:
"""

_COMPONENTS = """
components:
  responses:
    PaymentRequiredT54:
      description: |
        Payment required before content. The client must parse `accepts` (x402-style),
        submit an XRPL payment via the T54 facilitator, then retry with `PAYMENT-SIGNATURE`
        (base64 JSON payload) as implemented in `integrations.t54_xrpl.adapter`.
      headers:
        PAYMENT-REQUIRED:
          description: Optional base64-encoded JSON payment terms (x402 v2).
          schema:
            type: string
      content:
        application/json:
          schema:
            $ref: "#/components/schemas/PaymentRequiredBodyT54"

  schemas:
    PaymentRequiredBodyT54:
      type: object
      description: Typical x402 JSON body on 402 (may also include `payment` wrapper).
      properties:
        x402Version:
          type: integer
          example: 2
        accepts:
          type: array
          items:
            $ref: "#/components/schemas/X402AcceptItem"
        error:
          type: string
          description: Human-readable reason when payment cannot proceed.

    X402AcceptItem:
      type: object
      properties:
        scheme:
          type: string
          example: exact
        network:
          type: string
          description: e.g. xrpl:0 (mainnet) or xrpl:1 (testnet)
        asset:
          type: string
          example: XRP
        payTo:
          type: string
          description: XRPL destination address (r...)
        amount:
          type: string
          description: Amount in drops (string integer)
        maxTimeoutSeconds:
          type: integer
        extra:
          type: object
          properties:
            invoiceId:
              type: string
            sourceTag:
              type: integer
            destinationTag:
              type: integer
"""


def render() -> str:
    blocks = [_operation_yaml(op) for op in operations_from_catalog()]
    text = _HEADER + "\n".join(blocks) + "\n" + _COMPONENTS
    if "\r" in text:
        raise SystemExit("generator emitted CR; refuse to write")
    if not text.endswith("\n"):
        text += "\n"
    return text


def main() -> None:
    text = render()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    sku_ops = [op for op in operations_from_catalog() if op.get("sku_id")]
    print(f"wrote {OUT} operations={len(sku_ops)} skus")


if __name__ == "__main__":
    main()
