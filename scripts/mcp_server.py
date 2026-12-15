#!/usr/bin/env python3
"""
MCP server: T54 / x402 SKUs from OpenAPI, brokered via x402_broker_client (XRPL/USDC invoice → PAYMENT-SIGNATURE → data).

Run (stdio, for Cursor / Claude Desktop / OpenClaw):
  pip install "mcp[cli]" pyyaml
  python scripts/mcp_server.py

Remote SSE (Agent.ai, hosted clients) — bind localhost, put Caddy/ngrok in front:
  python scripts/mcp_server.py --transport sse --host 127.0.0.1 --port 9051
  Paths: GET /sse locally. The SSE endpoint event uses mount_path /mcp (MCP_SSE_MOUNT_PATH)
  so clients POST /mcp/messages/. Public URL with unified proxy: https://<origin>/mcp/sse
  Transport security uses the same host allow-list helper as streamable HTTP.

Streamable HTTP (Smithery, Glama URL publish) — requires mcp>=1.23; separate port behind Caddy:
  python scripts/mcp_server.py --transport streamable-http --host 127.0.0.1 --port 9052
  Public URL: https://<origin>/mcp (Caddy routes exact /mcp → 9052; /mcp/sse → 9051 SSE).

Validate without starting stdio (CI / preflight):
  python scripts/mcp_server.py --check

Cursor: project MCP is wired in .cursor/mcp.json (stdio → this file). Reload the window or restart
Cursor after changing MCP config. If ${workspaceFolder} is not expanded, set cwd + args to absolute paths.

Env (see .env.example):
  T54_SELLER_PUBLIC_BASE_URL — public seller origin (no trailing slash)
  X402_BROKER_PAY_MODE — mock | xrpl_testnet | xrpl_mainnet | xumm | base_usdc (see x402_broker_client)
  XRPL seeds / caps for real XRPL payment
  X402_MCP_DRY_RUN=1 — use mock_pay_invoice (no real settlement)

OpenAPI catalog:
  documentation/x402-t54-base/openapi/agentic-swarm-t54-skus.openapi.yaml
  Override: X402_MCP_OPENAPI_PATH
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Annotated, Any, Literal

logger = logging.getLogger("mcp.server")

# Imported on first server build, not at process start. Cloud Run's startup
# probe must be able to connect before FastMCP, pydantic, and payment clients load.
Context: Any = None
ToolAnnotations: Any = None
Field: Any = None
TransportSecuritySettings: Any = None

_HEAVY_STARTUP_MODULES = (
    "web3",
    "xrpl",
    "x402",
    "stripe",
    "eth_account",
    "x402_broker_client",
    "x402_broker_client.client",
    "marketplace",
    "marketplace.skus.preflight_check",
)


def _ensure_mcp_imports() -> None:
    """Load the MCP SDK. Payment, chain, and x402 clients stay out of this path."""
    global Context, ToolAnnotations, Field, TransportSecuritySettings
    if Context is not None and Field is not None and TransportSecuritySettings is not None:
        return
    from mcp.server.fastmcp import Context as _Context
    from mcp.server.transport_security import TransportSecuritySettings as _TSS
    from mcp.types import ToolAnnotations as _ToolAnnotations
    from pydantic import Field as _Field

    Context = _Context
    ToolAnnotations = _ToolAnnotations
    Field = _Field
    TransportSecuritySettings = _TSS


def _repo_root() -> Path:
    script = Path(__file__).resolve()
    here = script.parent
    if here.name == "scripts" and (here.parent / "packages" / "agents" / "x402_broker_client").is_dir():
        return here.parent
    for d in (here, *here.parents):
        if d == Path("/"):
            continue
        if (d / "packages" / "agents" / "x402_broker_client").is_dir():
            return d
    if here.name == "scripts":
        return here.parent
    try:
        return here.parents[1]
    except IndexError:
        return here.parent


root = _repo_root()
sys.path.insert(0, str(root / "packages" / "agents"))

from dotenv import load_dotenv
from mcp_public_surface import MCP_IMPLEMENTATION_VERSION, MCP_SERVER_NAME, tool_description

load_dotenv(root / ".env", override=False)
if (root / ".env.local").exists():
    load_dotenv(root / ".env.local", override=True)

DEFAULT_OPENAPI_REL = "documentation/x402-t54-base/openapi/agentic-swarm-t54-skus.openapi.yaml"


def _default_openapi_path() -> Path:
    p = (os.getenv("X402_MCP_OPENAPI_PATH") or "").strip()
    if not p:
        return root / DEFAULT_OPENAPI_REL
    raw = Path(p)
    if raw.is_file():
        return raw
    if raw.is_absolute():
        anchored = root / str(raw).lstrip("/\\")
        if anchored.is_file():
            return anchored
        return raw
    return root / p


def _load_openapi() -> dict[str, Any]:
    import yaml

    path = _default_openapi_path()
    if not path.is_file():
        raise FileNotFoundError(f"OpenAPI file not found: {path}")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _operations_from_spec(spec: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    paths = spec.get("paths") or {}
    for path, methods in paths.items():
        if not isinstance(methods, dict):
            continue
        for method, op in methods.items():
            if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                continue
            if not isinstance(op, dict):
                continue
            oid = op.get("operationId")
            if not oid:
                continue
            params: list[dict[str, Any]] = []
            for p in op.get("parameters") or []:
                if not isinstance(p, dict):
                    continue
                if p.get("in") != "query":
                    continue
                name = p.get("name")
                if not name:
                    continue
                params.append(
                    {
                        "name": name,
                        "required": bool(p.get("required")),
                        "schema": p.get("schema") or {},
                        "description": (p.get("description") or "").strip(),
                    }
                )
            out.append(
                {
                    "operationId": oid,
                    "path": path,
                    "method": method.upper(),
                    "summary": (op.get("summary") or "").strip(),
                    "description": (op.get("description") or "").strip(),
                    "parameters": params,
                }
            )
    return out


def _join_url(base: str, path: str) -> str:
    b = base.rstrip("/")
    p = path if path.startswith("/") else "/" + path
    return b + p


def _camel_to_snake(name: str) -> str:
    s1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return s1.lower()


def _tool_name_for_operation(operation_id: str) -> str:
    return "t54_" + _camel_to_snake(operation_id)


def _python_param_name(openapi_name: str) -> str:
    if openapi_name == "context":
        return "context_note"
    return _camel_to_snake(openapi_name)


def _param_description(p: dict[str, Any], op: dict[str, Any]) -> str:
    d = (p.get("description") or "").strip()
    if d:
        return d
    schema = p.get("schema") or {}
    oid = op.get("operationId", "")
    extras: list[str] = []
    if schema.get("maxLength"):
        extras.append(f"max length {schema['maxLength']}")
    if schema.get("enum"):
        extras.append("allowed values: " + ", ".join(str(x) for x in schema["enum"]))
    if "default" in schema:
        extras.append(f"default: {schema['default']!r}")
    base = (
        f"Query parameter `{p['name']}` for operation `{oid}` "
        f"({op.get('method')} {op.get('path')})."
    )
    if extras:
        base += " " + "; ".join(extras) + "."
    return base


def _tool_docstring_for_registry(meta: dict[str, Any], oid: str) -> str:
    parts: list[str] = []
    if meta.get("summary"):
        parts.append(meta["summary"])
    if meta.get("description"):
        parts.append(meta["description"])
    parts.append(
        f"HTTP {meta['method']} `{meta['path']}` (`operationId` `{oid}`). "
        "Paid routes may return HTTP 402 until the x402 broker settles on the configured rail."
    )
    return "\n\n".join(parts)


def _annotations_t54_network() -> ToolAnnotations:
    return ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )


def _annotations_t54_local() -> ToolAnnotations:
    return ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )


def _emit_per_op_tool_source(oid: str, meta: dict[str, Any]) -> str:
    doc_short = (meta.get("summary") or oid).replace('"', "'")
    params = meta["parameters"]
    sig_lines: list[str] = []
    body_lines: list[str] = ["    q: dict[str, str] = {}"]
    for p in params:
        api_name = p["name"]
        py_name = _python_param_name(api_name)
        desc = _param_description(p, meta)
        sch = p.get("schema") or {}
        enum = sch.get("enum")
        req = bool(p.get("required"))
        if enum:
            lit = ", ".join(repr(x) for x in enum)
            typ = f"Literal[{lit}]"
            if sch.get("default") is not None:
                d = repr(sch["default"])
                sig_lines.append(
                    f"    {py_name}: Annotated[{typ}, Field(default={d}, description={desc!r})]"
                )
                body_lines.append(f"    q[{api_name!r}] = str({py_name})")
            else:
                sig_lines.append(
                    f"    {py_name}: Annotated[{typ} | None, Field(default=None, description={desc!r})] = None"
                )
                body_lines.append(
                    f"    if {py_name} is not None:\n        q[{api_name!r}] = str({py_name})"
                )
        elif req:
            sig_lines.append(f"    {py_name}: Annotated[str, Field(description={desc!r})]")
            body_lines.append(f"    q[{api_name!r}] = str({py_name})")
        else:
            sig_lines.append(
                f"    {py_name}: Annotated[str | None, Field(default=None, description={desc!r})] = None"
            )
            body_lines.append(
                f"    if {py_name} is not None:\n        q[{api_name!r}] = str({py_name})"
            )
    sig_text = ",\n".join(sig_lines)
    body_text = "\n".join(body_lines)
    return f"""
async def _dyn_{oid}(
{sig_text},
    context: Context | None = None,
) -> str:
    \"\"\"{doc_short}\"\"\"
{body_text}
    return await _run_t54_operation(_registry, {oid!r}, q, context)
"""


def _make_no_param_per_op_tool(
    registry: dict[str, dict[str, Any]],
    _run_t54_operation: Any,
    oid_local: str,
    meta: dict[str, Any],
) -> Any:
    async def _fn(context: Context | None = None) -> str:
        return await _run_t54_operation(registry, oid_local, None, context)

    _fn.__name__ = f"t54_{_camel_to_snake(oid_local)}"
    _fn.__doc__ = (meta.get("summary") or oid_local).replace('"', "'")
    return _fn


def _register_per_op_tools(
    mcp: Any,
    registry: dict[str, dict[str, Any]],
    _run_t54_operation: Any,
) -> None:
    for oid, meta in sorted(registry.items()):
        if not oid.isalnum():
            continue
        params_list = meta["parameters"]
        if not params_list:
            _no_params = _make_no_param_per_op_tool(registry, _run_t54_operation, oid, meta)
            mcp.add_tool(
                _no_params,
                name=_tool_name_for_operation(oid),
                title=meta.get("summary") or oid,
                description=_tool_docstring_for_registry(meta, oid),
                annotations=_annotations_t54_network(),
            )
            continue

        ns: dict[str, Any] = {
            "Annotated": Annotated,
            "Field": Field,
            "Literal": Literal,
            "Context": Context,
            "_run_t54_operation": _run_t54_operation,
            "_registry": registry,
        }
        src = _emit_per_op_tool_source(oid, meta)
        exec(src, ns)
        fn = ns[f"_dyn_{oid}"]
        mcp.add_tool(
            fn,
            name=_tool_name_for_operation(oid),
            title=meta.get("summary") or oid,
            description=_tool_docstring_for_registry(meta, oid),
            annotations=_annotations_t54_network(),
        )


def _register_per_op_tools_enabled() -> bool:
    return (os.getenv("MCP_REGISTER_PER_OP_TOOLS") or "").strip().lower() in {"1", "true", "yes", "on"}


def _pay_fn():
    from x402_broker_client.client import get_pay_invoice_fn, mock_pay_invoice

    if (os.getenv("X402_MCP_DRY_RUN") or "").strip().lower() in {"1", "true", "yes", "on"}:
        return mock_pay_invoice
    return get_pay_invoice_fn()


XRPL_INTEL_PAID_PATHS = {
    "xrpl_amm_pools": "/x402/v1/xrpl/amm-pools",
    "xrpl_depth": "/x402/v1/xrpl/depth",
    "xrpl_issuer_risk": "/x402/v1/xrpl/issuer-risk",
}
XRPL_INTEL_PREVIEW_PATH = "/xrpl/v1/preview"
SELLER_QUALITY_PATH = "/x402/v1/xrpl/seller-quality"
SELLER_QUALITY_PREVIEW_PATH = "/xrpl/v1/seller-quality/preview"


def _base_seller_origin() -> str:
    origin = (os.getenv("MARKETPLACE_PUBLIC_BASE_URL") or os.getenv("X402_SELLER_PUBLIC_URL") or "").strip()
    if not origin:
        return ""
    return origin.rstrip("/").split("/x402")[0]


def _normalize_rail(rail: str | None) -> str:
    value = (rail or "xrp").strip().lower()
    if value in {"xrp", "t54", "xrpl"}:
        return "xrp"
    if value in {"usdc", "base", "base_usdc"}:
        return "usdc"
    return ""


def _challenge_terms(challenge: dict[str, Any]) -> dict[str, Any] | None:
    accepts = challenge.get("accepts")
    if not isinstance(accepts, list) or not accepts or not isinstance(accepts[0], dict):
        return None
    term = accepts[0]
    if not all(str(term.get(key) or "").strip() for key in ("amount", "payTo", "network")):
        return None
    return term


def _decode_payment_required_header(value: str) -> dict[str, Any] | None:
    import base64

    raw = (value or "").strip()
    if not raw:
        return None
    padded = raw + ("=" * (-len(raw) % 4))
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            parsed = json.loads(decoder(padded).decode("utf-8"))
        except Exception:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _header_value(headers: Any, name: str) -> str:
    if headers is None:
        return ""
    getter = getattr(headers, "get", None)
    if callable(getter):
        found = getter(name)
        if found:
            return str(found)
    try:
        items = headers.items()
    except Exception:
        return ""
    wanted = name.lower()
    for key, item in items:
        if str(key).lower() == wanted and item:
            return str(item)
    return ""


def _select_payment_challenge(body: Any, header_challenge: dict[str, Any] | None) -> dict[str, Any] | None:
    if isinstance(body, dict) and _challenge_terms(body):
        return body
    if isinstance(header_challenge, dict) and _challenge_terms(header_challenge):
        return header_challenge
    return None


def _probe_unpaid_get(url: str, params: dict[str, str]) -> dict[str, Any]:
    """GET a priced route and return the seller's response. Does not sign or pay."""
    import urllib.error
    import urllib.parse
    import urllib.request

    query = urllib.parse.urlencode(params) if params else ""
    full = url + (("?" + query) if query else "")
    req = urllib.request.Request(
        full,
        headers={"Accept": "application/json", "User-Agent": "asm-mcp/xrpl-intel"},
        method="GET",
    )
    timeout = float((os.getenv("X402_MCP_TIMEOUT_SEC") or "120").strip() or "120")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            status = int(getattr(resp, "status", 200))
            headers = getattr(resp, "headers", None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        status = int(exc.code)
        headers = exc.headers
    except Exception as exc:
        return {
            "error": "xrpl_intel_fetch_failed",
            "message": str(exc)[:300],
            "url": full,
            "paid": False,
        }
    try:
        parsed: Any = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        parsed = {"raw": raw[:2000]}
    header_raw = _header_value(headers, "payment-required") or _header_value(headers, "x-payment-required")
    header_challenge = _decode_payment_required_header(header_raw) if header_raw else None
    out: dict[str, Any] = {"status": status, "url": full, "paid": False}
    if status == 402:
        challenge = _select_payment_challenge(parsed, header_challenge)
        if challenge is None:
            out["error"] = "unparseable_402"
            out["body"] = parsed
            return out
        out["challenge"] = challenge
        return out
    out["body"] = parsed
    if status != 200:
        out["error"] = f"http_{status}"
    return out


def call_xrpl_intel_http(
    path: str,
    params: dict[str, Any] | None,
    rail: str | None,
    extra_paths: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Unpaid GET of one XRPL intel route. A 402 is returned to the caller and is not settled."""
    if path not in XRPL_INTEL_PAID_PATHS.values() and path not in extra_paths:
        return {"error": "unknown_xrpl_intel_path", "path": path}
    chosen = _normalize_rail(rail)
    if not chosen:
        return {"error": "unknown_rail", "rail": rail, "allowed": ["xrp", "usdc"]}
    clean = {str(k): str(v) for k, v in (params or {}).items() if v not in (None, "")}
    if chosen == "usdc":
        origin = _base_seller_origin()
        if not origin:
            return {
                "error": "base_seller_unconfigured",
                "message": "Set MARKETPLACE_PUBLIC_BASE_URL or X402_SELLER_PUBLIC_URL to the Base seller origin",
            }
        return _probe_unpaid_get(_join_url(origin, path), clean)
    base = (os.getenv("T54_SELLER_PUBLIC_BASE_URL") or "http://127.0.0.1:8765").rstrip("/")
    return _probe_unpaid_get(_join_url(base, path), clean)


def render_xrpl_intel_tool_result(payload: dict[str, Any]) -> Any:
    """Tool result for an XRPL intel call. A 402 challenge is returned unpaid."""
    from mcp.types import CallToolResult, TextContent

    challenge = payload.get("challenge")
    if payload.get("status") == 402 and isinstance(challenge, dict) and _challenge_terms(challenge):
        text = json.dumps(challenge, indent=2)
        return CallToolResult(
            isError=True,
            structuredContent=challenge,
            content=[TextContent(type="text", text=text)],
        )
    return CallToolResult(
        isError=False,
        content=[TextContent(type="text", text=json.dumps(payload, indent=2, default=str))],
    )


def call_seller_quality_http(params: dict[str, Any] | None, rail: str | None) -> dict[str, Any]:
    """Unpaid GET of /x402/v1/xrpl/seller-quality. A 402 is returned to the caller and is not settled."""
    return call_xrpl_intel_http(SELLER_QUALITY_PATH, params, rail, extra_paths=(SELLER_QUALITY_PATH,))


def fetch_xrpl_intel_preview(path: str = XRPL_INTEL_PREVIEW_PATH) -> dict[str, Any]:
    """Unpaid GET of /xrpl/v1/preview (or the seller-quality preview). A 402 is returned as-is and is not settled."""
    import urllib.error
    import urllib.request

    origin = _base_seller_origin()
    if not origin:
        return {
            "error": "base_seller_unconfigured",
            "message": "Set MARKETPLACE_PUBLIC_BASE_URL or X402_SELLER_PUBLIC_URL. The preview is not fetched from a default host.",
        }
    url = _join_url(origin, path)
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "asm-mcp/xrpl-intel-preview"})
    try:
        with urllib.request.urlopen(req, timeout=float((os.getenv("X402_MCP_TIMEOUT_SEC") or "30").strip() or "30")) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            status = getattr(resp, "status", 200)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        status = exc.code
    except Exception as exc:
        return {"error": "preview_fetch_failed", "message": str(exc)[:300], "url": url, "paid": False}
    try:
        body = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        body = {"raw": raw[:2000]}
    out: dict[str, Any] = {"status": status, "body": body, "url": url, "paid": False}
    if status == 402:
        out["error"] = "payment_required"
        out["message"] = "Preview returned HTTP 402. This tool does not settle it."
    elif status != 200:
        out["error"] = f"http_{status}"
    return out


def _build_registry(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    reg: dict[str, dict[str, Any]] = {}
    for op in _operations_from_spec(spec):
        reg[op["operationId"]] = op
    return reg


async def _run_t54_operation(
    registry: dict[str, dict[str, Any]],
    operation_id: str,
    query: dict[str, Any] | None,
    context: Any,
) -> str:
    op = registry.get(operation_id.strip())
    if not op:
        known = ", ".join(sorted(registry.keys()))
        raise ValueError(f"Unknown operation_id={operation_id!r}. Known: {known}")

    try:
        from x402_broker_client.client import default_base_url, execute_x402_request
    except ImportError:
        return json.dumps(
            {
                "error": "x402_broker_client_unavailable",
                "message": "The x402 broker client is not installed. Tool listing does not need it.",
            },
            indent=2,
        )
    try:
        base = default_base_url()
    except Exception as exc:
        return json.dumps(
            {"error": "t54_seller_unconfigured", "message": str(exc)[:300]},
            indent=2,
        )
    url = _join_url(base, op["path"])
    method = op["method"]
    allowed = {p["name"] for p in op["parameters"]}
    qraw = query or {}
    params: dict[str, str] = {}
    for k, v in qraw.items():
        if k not in allowed:
            continue
        if v is None:
            continue
        params[str(k)] = str(v)

    if context:
        await context.info(f"t54 {operation_id} {method} {url} params={params}")

    pay = _pay_fn()
    status, body, err = execute_x402_request(
        url,
        payload=None,
        method=method,
        params=params if method == "GET" else None,
        timeout=float((os.getenv("X402_MCP_TIMEOUT_SEC") or "120").strip() or "120"),
        pay_invoice=pay,
    )
    return json.dumps(
        {"status": status, "body": body, "error": err, "url": url, "operation_id": operation_id},
        indent=2,
        default=str,
    )


def check_mcp_stack() -> int:
    """Load OpenAPI, registry, and imports; print JSON summary. Exits 0 on success."""
    try:
        import importlib

        importlib.import_module("mcp.server.fastmcp")

        spec = _load_openapi()
        registry = _build_registry(spec)
        from x402_broker_client.client import default_base_url, get_pay_invoice_fn

        base = default_base_url()
        pay_mode = (os.getenv("X402_BROKER_PAY_MODE") or os.getenv("X402_PAY_MODE") or "mock").strip()
        if not callable(get_pay_invoice_fn()):
            raise RuntimeError("get_pay_invoice_fn() did not return a callable")
        out = {
            "ok": True,
            "openapi_path": str(_default_openapi_path().resolve()),
            "operation_count": len(registry),
            "operation_ids": sorted(registry.keys()),
            "tool_count_estimate": 2 + len(registry),
            "t54_seller_base_url": base,
            "x402_broker_pay_mode": pay_mode,
            "mcp_package": "mcp",
        }
        print(json.dumps(out, indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}), file=sys.stderr)
        return 1


def _mcp_transport_security() -> Any:
    """Behind Cloudflare+Caddy, Host is the public API hostname, not 127.0.0.1."""
    _ensure_mcp_imports()
    raw = (os.getenv("MCP_HTTP_DNS_REBINDING") or "").strip().lower()
    if raw in {"0", "false", "off", "no"}:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    hosts = (os.getenv("MCP_HTTP_ALLOWED_HOSTS") or "").strip()
    if not hosts:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    allowed = []
    for h in hosts.split(","):
        h = h.strip()
        if not h:
            continue
        allowed.append(h if ":" in h else f"{h}:*")
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed,
        allowed_origins=[],
    )


def _warn_if_heavy_modules_loaded() -> None:
    loaded = [name for name in _HEAVY_STARTUP_MODULES if name in sys.modules]
    if loaded:
        logger.warning("heavy clients imported during startup: %s", ", ".join(loaded))


def _install_health_routes(mcp: Any) -> None:
    if not hasattr(mcp, "custom_route"):
        return
    from starlette.requests import Request
    from starlette.responses import JSONResponse

    @mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
    async def health_check(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "healthy"})

    @mcp.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "healthy"})


def _build_fastmcp(**settings: Any):
    _ensure_mcp_imports()
    from mcp.server.fastmcp import FastMCP
    from mcp.types import CallToolResult as _CallToolResult

    globals()["CallToolResult"] = _CallToolResult

    spec = _load_openapi()
    registry = _build_registry(spec)
    openapi_path = _default_openapi_path()
    openapi_text = openapi_path.read_text(encoding="utf-8")

    mcp = FastMCP(
        MCP_SERVER_NAME,
        instructions=(
            "Headline tool: preflight_check — screen a contract, seller/payTo, and optional "
            "resource URL on Base or XRPL before you pay. First 5 calls per caller per UTC day "
            "are free; after that pay $0.01 USDC at /x402/v1/preflight (the tool will not auto-pay). "
            "XRPL Intelligence tools (xrpl_amm_pools, xrpl_depth, xrpl_issuer_risk) call the same paid "
            "HTTP routes as the sellers. An unpaid call returns the seller HTTP 402 challenge "
            "(accepts, amount, payTo, network) and this server does not sign or settle it. "
            "They do not call the feed engine directly. xrpl_intel_preview is the free unpaid preview. "
            "Other tools call the Agentic Swarm T54 seller HTTP API. Paid routes return HTTP 402 until "
            "x402_broker_client pays the XRPL (or configured rail) invoice and retries. "
            "Use t54_list_operations before invoking T54 SKUs. Set T54_SELLER_PUBLIC_BASE_URL and broker env."
        ),
        **settings,
    )
    mcp._mcp_server.version = MCP_IMPLEMENTATION_VERSION

    _known_operation_ids = ", ".join(sorted(registry.keys()))
    _t54_generic_op_id_desc = (
        "Exact OpenAPI operationId. Call t54_list_operations first. Known: "
        + _known_operation_ids
    )
    _t54_query_desc = (
        "Query string parameters as a JSON object. Keys must match OpenAPI query "
        "names for this operation (see resource openapi://agentic-swarm-t54-skus)."
    )
    globals()["_T54_MCP_GENERIC_OP_ID_DESC"] = _t54_generic_op_id_desc
    globals()["_T54_MCP_QUERY_DESC"] = _t54_query_desc

    @mcp.resource("openapi://agentic-swarm-t54-skus")
    def openapi_yaml() -> str:
        """Raw OpenAPI 3 YAML for T54 SKUs."""
        return openapi_text

    @mcp.tool(
        name="t54_list_operations",
        title="List T54 OpenAPI operations",
        description=tool_description("t54_list_operations"),
        annotations=_annotations_t54_local(),
    )
    async def t54_list_operations() -> str:
        """List T54 seller operationIds, paths, and query parameters from the loaded OpenAPI spec (no HTTP)."""
        rows = []
        for op in _operations_from_spec(spec):
            rows.append(
                {
                    "operationId": op["operationId"],
                    "method": op["method"],
                    "path": op["path"],
                    "summary": op["summary"],
                    "query_parameters": [p["name"] for p in op["parameters"]],
                }
            )
        try:
            openapi_display = str(openapi_path.resolve().relative_to(root))
        except ValueError:
            openapi_display = openapi_path.name
        return json.dumps(
            {
                "openapi_path": openapi_display,
                "base_url_env": "T54_SELLER_PUBLIC_BASE_URL",
                "operations": rows,
            },
            indent=2,
        )

    @mcp.tool(
        name="t54_x402_request",
        title="T54 x402 request (generic)",
        description=tool_description("t54_x402_request"),
        annotations=_annotations_t54_network(),
    )
    async def t54_x402_request(
        operation_id: Annotated[str, Field(description=_T54_MCP_GENERIC_OP_ID_DESC)],
        query: Annotated[
            dict[str, Any] | None,
            Field(default=None, description=_T54_MCP_QUERY_DESC),
        ] = None,
        context: Context | None = None,
    ) -> str:
        """Execute one T54 HTTP operation by operationId. On 402, pays via x402_broker_client then retries."""
        return await _run_t54_operation(registry, operation_id, query, context)

    @mcp.tool(
        name="preflight_check",
        title="Agent pre-flight check (headline)",
        description=tool_description("preflight_check"),
        annotations=_annotations_t54_network(),
    )
    async def preflight_check(
        contract_address: Annotated[
            str | None,
            Field(default=None, description="Base EVM contract to screen (0x + 40 hex). Alias of contractAddress."),
        ] = None,
        pay_to: Annotated[
            str | None,
            Field(default=None, description="Seller settlement address: Base 0x… or XRPL classic r…."),
        ] = None,
        resource: Annotated[
            str | None,
            Field(default=None, description="Optional x402 resource URL claimed by the seller."),
        ] = None,
        network: Annotated[
            str | None,
            Field(default=None, description="Optional CAIP-2 network: eip155:8453 or xrpl:mainnet (alias xrpl:0)."),
        ] = None,
        context: Context | None = None,
    ) -> str:
        import sys
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        agents = root / "packages" / "agents"
        if str(agents) not in sys.path:
            sys.path.insert(0, str(agents))
        try:
            from marketplace.skus.preflight_check import parse_preflight_request, run_preflight
            from preflight_quota import caller_ip_from_mcp_context, try_consume
        except ImportError as exc:
            return json.dumps(
                {
                    "error": "preflight_unavailable",
                    "message": "Preflight dependencies are not installed in this process. Tool listing does not need them.",
                    "detail": exc.__class__.__name__,
                },
                indent=2,
            )

        params = {}
        if contract_address:
            params["contractAddress"] = contract_address
        if pay_to:
            params["payTo"] = pay_to
        if resource:
            params["resource"] = resource
        if network:
            params["network"] = network
        _target, err = parse_preflight_request(params)
        if err:
            if context:
                await context.info("preflight_check invalid input")
            return json.dumps({"http_status": 400, **err}, indent=2)
        quota = try_consume(caller_ip_from_mcp_context(context))
        if not quota.get("allowed"):
            origin = (os.getenv("MARKETPLACE_PUBLIC_BASE_URL") or os.getenv("X402_SELLER_PUBLIC_URL") or "https://api.agentic-swarm-marketplace.com").strip().rstrip("/").split("/x402")[0]
            from urllib.parse import urlencode

            url = origin.rstrip("/") + "/x402/v1/preflight"
            if params:
                url = url + "?" + urlencode(params)
            if context:
                await context.info("preflight_check quota exhausted")
            return json.dumps(
                {
                    "error": "payment_required",
                    "http_status": 402,
                    "price": "$0.01",
                    "network": "eip155:8453",
                    "resource": url,
                    "message": (
                        "Free daily preflight quota exhausted. Pay $0.01 USDC via x402 at the "
                        "resource URL; this tool does not auto-pay."
                    ),
                    "quota": {"free": False, "remaining": 0, "limit": quota.get("limit"), "day": quota.get("day")},
                },
                indent=2,
            )
        if context:
            await context.info("preflight_check free tier")
        body = run_preflight(params)
        if isinstance(body, dict):
            body["quota"] = {
                "free": True,
                "remaining": quota.get("remaining"),
                "limit": quota.get("limit"),
                "day": quota.get("day"),
            }
        return json.dumps(body, indent=2, default=str)

    if _register_per_op_tools_enabled():
        _register_per_op_tools(mcp, registry, _run_t54_operation)

    def _base_seller_origin() -> str:
        o = (os.getenv("MARKETPLACE_PUBLIC_BASE_URL") or os.getenv("X402_SELLER_PUBLIC_URL") or "").strip()
        if not o:
            return ""
        return o.rstrip("/").split("/x402")[0]

    async def _run_base_x402(
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> str:
        try:
            from x402_broker_client.client import execute_x402_request
        except ImportError:
            return json.dumps(
                {
                    "error": "x402_broker_client_unavailable",
                    "message": "The x402 broker client is not installed. Tool listing does not need it.",
                },
                indent=2,
            )

        origin = _base_seller_origin()
        if not origin:
            return json.dumps(
                {
                    "error": "set MARKETPLACE_PUBLIC_BASE_URL or X402_SELLER_PUBLIC_URL to the Base seller origin",
                },
                indent=2,
            )
        url = _join_url(origin, path)
        pay = _pay_fn()
        status, body, err = execute_x402_request(
            url,
            payload=json_body,
            method=method,
            params=params,
            timeout=float((os.getenv("X402_MCP_TIMEOUT_SEC") or "120").strip() or "120"),
            pay_invoice=pay,
        )
        return json.dumps(
            {"status": status, "body": body, "error": err, "url": url},
            indent=2,
            default=str,
        )

    @mcp.tool(
        name="contract_triage",
        title="EVM contract triage (Base USDC x402)",
        description=tool_description("contract_triage"),
        annotations=_annotations_t54_network(),
    )
    async def contract_triage(
        contract_address: Annotated[str, Field(description="0x-prefixed EVM contract address to screen")],
        chain_id: Annotated[
            str,
            Field(description="CAIP-2 chain id (default Base mainnet eip155:8453)"),
        ] = "eip155:8453",
        context: Context | None = None,
    ) -> str:
        if context:
            await context.info(f"contract_triage {contract_address}")
        return await _run_base_x402(
            "GET",
            "/x402/v1/contract-triage",
            params={"contractAddress": contract_address, "chainId": chain_id},
        )

    @mcp.tool(
        name="contract_audit",
        title="Full contract audit (Base USDC x402)",
        description=tool_description("contract_audit"),
        annotations=_annotations_t54_network(),
    )
    async def contract_audit(
        addresses: Annotated[str, Field(description="Comma-separated 0x addresses (max 3 proxy/implementation pairs)")],
        chain_id: Annotated[
            str,
            Field(description="CAIP-2 chain id (default Base mainnet eip155:8453)"),
        ] = "eip155:8453",
        context: Context | None = None,
    ) -> str:
        if context:
            await context.info("contract_audit")
        return await _run_base_x402(
            "GET",
            "/x402/v1/contract-audit",
            params={"addresses": addresses, "chainId": chain_id},
        )

    @mcp.tool(
        name="contract_monitor_subscribe",
        title="Contract monitoring subscription (Base USDC x402)",
        description=tool_description("contract_monitor_subscribe"),
        annotations=_annotations_t54_network(),
    )
    async def contract_monitor_subscribe(
        addresses: Annotated[list[str], Field(description="Up to 10 0x-prefixed EVM addresses to watch")],
        webhook_url: Annotated[str, Field(description="HTTPS URL that receives POST alerts when risk thresholds breach")],
        thresholds: Annotated[
            dict[str, Any] | None,
            Field(
                default=None,
                description=(
                    "Optional JSON object for alert sensitivity (e.g. liquidity drop %, admin key moves). "
                    "Omit or {} for seller defaults."
                ),
            ),
        ] = None,
        duration_days: Annotated[
            int,
            Field(
                default=30,
                description="Subscription length in days (default 30; max per seller policy).",
            ),
        ] = 30,
        context: Context | None = None,
    ) -> str:
        if context:
            await context.info("contract_monitor_subscribe")
        body = {
            "addresses": addresses[:10],
            "webhookUrl": webhook_url,
            "durationDays": duration_days,
            "thresholds": thresholds or {},
        }
        return await _run_base_x402("POST", "/x402/v1/contract-monitor", json_body=body)

    @mcp.tool(
        name="xrpl_amm_pools",
        title="XRPL AMM pool rankings (x402)",
        description=tool_description("xrpl_amm_pools"),
        annotations=_annotations_t54_network(),
    )
    async def xrpl_amm_pools(
        pair: Annotated[
            str | None,
            Field(default=None, description="Optional pool pair filter, for example XRP/RLUSD."),
        ] = None,
        rail: Annotated[
            str,
            Field(description="Payment rail. xrp (default) is the T54 XRP challenge. usdc is the Base USDC challenge."),
        ] = "xrp",
        context: Context | None = None,
    ) -> CallToolResult:
        if context:
            await context.info(f"xrpl_amm_pools rail={rail}")
        params = {"pair": pair} if pair else {}
        return render_xrpl_intel_tool_result(call_xrpl_intel_http(XRPL_INTEL_PAID_PATHS["xrpl_amm_pools"], params, rail))

    @mcp.tool(
        name="xrpl_depth",
        title="XRPL depth and slippage (x402)",
        description=tool_description("xrpl_depth"),
        annotations=_annotations_t54_network(),
    )
    async def xrpl_depth(
        pair: Annotated[
            str | None,
            Field(default=None, description="XRP/RLUSD (default), XRP/USD.BS, or XRP/USD.GH."),
        ] = None,
        size_usd: Annotated[
            str | None,
            Field(default=None, description="Optional extra trade size in USD for a slippage quote."),
        ] = None,
        rail: Annotated[
            str,
            Field(description="Payment rail. xrp (default) is the T54 XRP challenge. usdc is the Base USDC challenge."),
        ] = "xrp",
        context: Context | None = None,
    ) -> CallToolResult:
        if context:
            await context.info(f"xrpl_depth rail={rail}")
        params: dict[str, Any] = {}
        if pair:
            params["pair"] = pair
        if size_usd not in (None, ""):
            params["size_usd"] = size_usd
        return render_xrpl_intel_tool_result(call_xrpl_intel_http(XRPL_INTEL_PAID_PATHS["xrpl_depth"], params, rail))

    @mcp.tool(
        name="xrpl_issuer_risk",
        title="XRPL issuer risk flags (x402)",
        description=tool_description("xrpl_issuer_risk"),
        annotations=_annotations_t54_network(),
    )
    async def xrpl_issuer_risk(
        issuer: Annotated[
            str,
            Field(description="XRPL classic address or RLUSD / USD.BS / USD.GH."),
        ],
        rail: Annotated[
            str,
            Field(description="Payment rail. xrp (default) is the T54 XRP challenge. usdc is the Base USDC challenge."),
        ] = "xrp",
        context: Context | None = None,
    ) -> CallToolResult:
        if context:
            await context.info("xrpl_issuer_risk")
        return render_xrpl_intel_tool_result(
            call_xrpl_intel_http(XRPL_INTEL_PAID_PATHS["xrpl_issuer_risk"], {"issuer": issuer}, rail)
        )

    @mcp.tool(
        name="xrpl_intel_preview",
        title="XRPL intelligence preview (free)",
        description=tool_description("xrpl_intel_preview"),
        annotations=_annotations_t54_local(),
    )
    async def xrpl_intel_preview(context: Context | None = None) -> str:
        if context:
            await context.info("xrpl_intel_preview unpaid")
        return json.dumps(fetch_xrpl_intel_preview(), indent=2, default=str)

    @mcp.tool(
        name="xrpl_seller_quality",
        title="x402 seller quality score (x402)",
        description=tool_description("xrpl_seller_quality"),
        annotations=_annotations_t54_network(),
    )
    async def xrpl_seller_quality(
        url: Annotated[
            str | None,
            Field(default=None, description="x402 endpoint URL to score, for example https://seller.example/api/resource."),
        ] = None,
        listing: Annotated[
            str | None,
            Field(default=None, description="Optional listing as a JSON object string (url, payTo, network, amount)."),
        ] = None,
        pay_to: Annotated[
            str | None,
            Field(default=None, description="Optional expected payTo from the listing; checked against the challenge payTo."),
        ] = None,
        rail: Annotated[
            str,
            Field(description="Payment rail. xrp (default) is the T54 XRP challenge. usdc is the Base USDC challenge."),
        ] = "xrp",
        context: Context | None = None,
    ) -> CallToolResult:
        if context:
            await context.info(f"xrpl_seller_quality rail={rail}")
        params: dict[str, Any] = {}
        if url:
            params["url"] = url
        if listing:
            params["listing"] = listing
        if pay_to:
            params["payTo"] = pay_to
        return render_xrpl_intel_tool_result(call_seller_quality_http(params, rail))

    @mcp.tool(
        name="xrpl_seller_quality_preview",
        title="x402 seller quality preview (free)",
        description=tool_description("xrpl_seller_quality_preview"),
        annotations=_annotations_t54_local(),
    )
    async def xrpl_seller_quality_preview(context: Context | None = None) -> str:
        if context:
            await context.info("xrpl_seller_quality_preview unpaid")
        return json.dumps(fetch_xrpl_intel_preview(SELLER_QUALITY_PREVIEW_PATH), indent=2, default=str)

    @mcp.tool(
        name="xrpl_publisher_status",
        title="XRPL publisher status (unpaid)",
        description=tool_description("xrpl_publisher_status"),
        annotations=_annotations_t54_local(),
    )
    async def xrpl_publisher_status() -> str:
        """Local XRPL publisher catalog seal. No payment and no wallet seed."""
        from identity.catalog import publisher_status

        return json.dumps(publisher_status(), indent=2)

    @mcp.prompt(
        name="t54_swarm_intro",
        title="T54 x402 MCP — intro",
        description="Explains how to use this MCP server with Agentic Swarm.",
    )
    def prompt_t54_swarm_intro() -> str:
        return (
            "You are connected to Agentic Swarm T54 x402 MCP tools. "
            "1) Call t54_list_operations to see operationIds and HTTP paths. "
            "2) Prefer per-operation tools (t54_* snake_case) with explicit parameters. "
            "3) Or use t54_x402_request(operation_id, query) for generic calls. "
            "4) Paid routes return HTTP 402 until the broker settles; set T54_SELLER_PUBLIC_BASE_URL "
            "and X402_BROKER_PAY_MODE in the environment. "
            "5) Open openapi://agentic-swarm-t54-skus for full OpenAPI."
        )

    @mcp.prompt(
        name="t54_call_sku",
        title="T54 — call a SKU",
        description=(
            "Structured prompt for a specific operationId "
            "(e.g. structuredQuery, getHealth, researchBrief, constitutionAuditLite, "
            "agentCommerceData, airdropIntelligence, helloPing, preflightCheck)."
        ),
    )
    def prompt_t54_call_sku(operation_id: str = "structuredQuery") -> str:
        return (
            f"Call the T54 seller operation `{operation_id}`. "
            "First use t54_list_operations to confirm query parameters, then invoke the matching "
            f"t54_* tool or t54_x402_request with operation_id={operation_id!r}. "
            "If the response is HTTP 402, the x402 broker must pay before the body returns."
        )

    @mcp.prompt(
        name="t54_x402_troubleshooting",
        title="T54 x402 — troubleshooting",
        description="When 402, env, or broker issues appear.",
    )
    def prompt_t54_troubleshoot() -> str:
        return (
            "If tools return JSON with status 402: the seller requires payment. Ensure "
            "X402_BROKER_PAY_MODE and keys match your rail (mock for dry runs). "
            "Set T54_SELLER_PUBLIC_BASE_URL to the public seller origin (no trailing slash). "
            "Use X402_MCP_DRY_RUN=1 only for mock settlement. Check openapi://agentic-swarm-t54-skus "
            "for parameter names and paths."
        )

    _install_health_routes(mcp)
    _warn_if_heavy_modules_loaded()
    return mcp


def run_stdio_server() -> None:
    mcp = _build_fastmcp()
    mcp.run(transport="stdio")


def sse_server_settings(host: str, port: int) -> dict[str, Any]:
    """SSE settings that accept the public Host and advertise POST /mcp/messages/."""
    mount = (os.getenv("MCP_SSE_MOUNT_PATH") or "/mcp").strip() or "/mcp"
    if not mount.startswith("/"):
        mount = "/" + mount
    return {
        "host": host,
        "port": port,
        "mount_path": mount,
        "transport_security": _mcp_transport_security(),
    }


def run_sse_server(host: str, port: int) -> None:
    settings = sse_server_settings(host, port)
    mount = settings.pop("mount_path")
    mcp = _build_fastmcp(**settings)
    mcp.run(transport="sse", mount_path=mount)


_HEALTH_BODY = b'{"status":"healthy"}'
_UNHEALTHY_BODY = b'{"status":"unhealthy"}'


class _EarlyStreamableHttpApp:
    """ASGI app that listens before the MCP SDK and payment clients are imported.

    GET /health is answered as soon as uvicorn accepts. MCP requests wait until
    the tool registry is built, then they are handled by the FastMCP app.
    The session manager is entered and exited on the same task.
    """

    def __init__(self, build_kwargs: dict[str, Any]) -> None:
        self._build_kwargs = build_kwargs
        self._inner: Any = None
        self._ready: asyncio.Event | None = None
        self._stop = asyncio.Event()
        self._error: BaseException | None = None

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            await self._handle_lifespan(receive, send)
            return
        if scope["type"] == "http" and scope.get("method") == "GET" and scope.get("path") in {"/health", "/healthz"}:
            await _send_json(send, 200, _HEALTH_BODY)
            return
        await self._forward(scope, receive, send)

    async def _handle_lifespan(self, receive: Any, send: Any) -> None:
        self._ready = asyncio.Event()
        task = asyncio.create_task(self._build())
        try:
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    self._stop.set()
                    await task
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        except asyncio.CancelledError:
            self._stop.set()
            self._ready.set()
            raise

    async def _build(self) -> None:
        assert self._ready is not None
        try:
            def build() -> Any:
                kwargs = dict(self._build_kwargs)
                kwargs["transport_security"] = _mcp_transport_security()
                return _build_fastmcp(**kwargs)

            mcp = await asyncio.to_thread(build)
            inner = mcp.streamable_http_app()
            async with inner.router.lifespan_context(inner):
                self._inner = inner
                logger.info("mcp tool registry ready")
                self._ready.set()
                await self._stop.wait()
        except Exception as exc:
            self._error = exc
            self._ready.set()
            if self._stop.is_set():
                logger.exception("mcp session manager shutdown failed")
                return
            logger.exception("mcp tool registry failed to load")
            # /health may already be 200. Exit so Cloud Run does not keep a revision
            # that cannot complete MCP initialize.
            os._exit(1)

    async def _forward(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if self._ready is None:
            await _send_json(send, 503, _UNHEALTHY_BODY)
            return
        await self._ready.wait()
        if self._error is not None or self._inner is None:
            await _send_json(send, 503, _UNHEALTHY_BODY)
            return
        forwarded = dict(scope)
        forwarded["app"] = self._inner
        await self._inner(forwarded, receive, send)


async def _send_json(send: Any, status: int, body: bytes) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def run_streamable_http_server(host: str, port: int) -> None:
    import uvicorn

    app = _EarlyStreamableHttpApp(
        {
            "host": host,
            "port": port,
            "streamable_http_path": "/mcp",
            "stateless_http": True,
            "json_response": True,
        }
    )
    config = uvicorn.Config(app, host=host, port=port, log_level="info")
    uvicorn.Server(config).run()


def main() -> None:
    ap = argparse.ArgumentParser(
        description="MCP server for T54 x402: stdio (default), SSE (remote), or streamable-http (Smithery)"
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="Validate OpenAPI, registry, and imports; do not start a server",
    )
    ap.add_argument(
        "--transport",
        choices=("stdio", "sse", "streamable-http"),
        default="stdio",
        help="stdio for Cursor/Claude; sse for Agent.ai; streamable-http for Smithery/Glama URL (mcp>=1.23)",
    )
    ap.add_argument(
        "--host",
        default=(os.getenv("X402_MCP_SSE_HOST") or "127.0.0.1").strip(),
        help="Bind address for SSE (default 127.0.0.1; env X402_MCP_SSE_HOST)",
    )
    ap.add_argument(
        "--port",
        type=int,
        default=None,
        help="HTTP port (SSE default 9051 via X402_MCP_SSE_PORT; streamable-http default 9052 via X402_MCP_STREAMABLE_PORT)",
    )
    args = ap.parse_args()
    if args.check:
        raise SystemExit(check_mcp_stack())
    port = args.port
    if port is None:
        pe = (os.getenv("PORT") or "").strip()
        if pe.isdigit():
            port = int(pe)
        elif args.transport == "streamable-http":
            port = int((os.getenv("X402_MCP_STREAMABLE_PORT") or "9052").strip() or "9052")
        else:
            port = int((os.getenv("X402_MCP_SSE_PORT") or "9051").strip() or "9051")
    if args.transport == "stdio":
        run_stdio_server()
    elif args.transport == "sse":
        run_sse_server(host=args.host, port=port)
    else:
        run_streamable_http_server(host=args.host, port=port)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
