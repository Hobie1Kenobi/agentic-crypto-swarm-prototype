"""
T54 XRPL x402 seller — FastAPI app: 402 + xrpl:0 terms; t54 facilitator verifies/settles.

Multi-SKU: paths and prices come from config/t54_seller_skus.json (override with T54_SELLER_SKUS_JSON).
Each SKU has its own require_payment middleware (per-path pricing).

Env (see documentation/x402-t54-base/T54_SELLER.md):
  XRPL_RECEIVER_ADDRESS or T54_LOCAL_MERCHANT_PAY_TO — receive XRP
  XRPL_FACILITATOR_URL — default https://xrpl-facilitator-mainnet.t54.ai
  T54_SELLER_NETWORK — xrpl:0 mainnet (default) or xrpl:1 testnet
"""
from __future__ import annotations

import os
from typing import Any


def _env(key: str, default: str = "") -> str:
    return (os.getenv(key, default) or "").strip()


DEFAULT_T54_PUBLIC_BASE_URL = "https://api.agentic-swarm-marketplace.com/t54"

_XRPL_INTEL_HANDLERS = {
    "xrpl_amm_pools": "xrpl-amm-pool-rankings",
    "xrpl_depth": "xrpl-depth-slippage",
    "xrpl_issuer_risk": "xrpl-issuer-risk",
    "seller_quality": "x402-seller-quality",
}


def t54_public_base_url() -> str:
    """Public origin buyers use. Includes the /t54 prefix."""
    return (_env("T54_SELLER_PUBLIC_BASE_URL") or DEFAULT_T54_PUBLIC_BASE_URL).rstrip("/")


def t54_resource_url(path: str) -> str:
    """402 resource URL for a SKU path, e.g. /hello -> https://api.../t54/hello.

    x402_xrpl otherwise copies request.url. A proxy that strips /t54 before the
    app, or one that forwards the prefix, must still advertise the public path.
    """
    return f"{t54_public_base_url()}/{path.lstrip('/')}"


def _dynamic_xrp_payment(sku: dict[str, Any], *, pay_to: str, facilitator_url: str, network: str, output_schema: Any) -> Any:
    """402 whose drop amount is computed when the challenge is issued.

    x402_xrpl freezes the amount onto the middleware options. Those options are
    read again on each unpaid request, so replacing amount just before the
    inner middleware runs is the quote.
    """
    from x402_xrpl.server.fastapi import RequireX402Options, require_x402

    from t54_xrp_quote import quote_drops

    options = RequireX402Options(
        pay_to=pay_to,
        amount=str(1000),
        scheme="exact",
        network=network,  # type: ignore[arg-type]
        asset="XRP",
        facilitator_url=facilitator_url,
        resource=t54_resource_url(sku["path"]),
        description=sku["description"],
        output_schema=dict(output_schema) if output_schema is not None else None,
        path=sku["path"],
    )
    inner = require_x402(options)

    async def middleware(request: Any, call_next: Any) -> Any:
        if request.url.path == sku["path"]:
            drops, rate, source = quote_drops(sku["price_usd"])
            object.__setattr__(options, "amount", str(drops))
            object.__setattr__(
                options,
                "extra",
                {
                    "priceUsd": sku["price_usd"],
                    "xrpUsd": format(rate, "f"),
                    "xrpUsdSource": source,
                    "drops": "dynamic",
                },
            )
        return await inner(request, call_next)

    return middleware


def _health_sku(sku: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "sku_id": sku["sku_id"],
        "path": sku["path"],
        "description": sku["description"],
    }
    if sku.get("price_usd"):
        from t54_xrp_quote import quote_drops

        drops, rate, source = quote_drops(sku["price_usd"])
        row["price_usd"] = sku["price_usd"]
        row["price_drops"] = drops
        row["xrp_usd_ref"] = format(rate, "f")
        row["xrp_usd_ref_source"] = source
        row["drops"] = "dynamic"
    else:
        row["price_drops"] = sku["price_drops"]
        row["drops"] = "fixed"
    return row


def _ensure_repo_on_path() -> None:
    import sys
    from pathlib import Path

    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)


def create_t54_seller_app() -> Any:
    from fastapi import FastAPI, Query, Request

    _ensure_repo_on_path()

    try:
        from x402_xrpl.server.fastapi import require_payment
    except ImportError as e:
        raise RuntimeError("pip install fastapi uvicorn x402-xrpl python-dotenv") from e

    from pydantic import ValidationError

    from t54_seller_catalog import load_t54_seller_skus
    from t54_seller_handlers import (
        run_agent_commerce_data,
        run_airdrop_intelligence_report,
        run_constitution_audit_lite,
        run_hello,
        run_research_brief,
        run_preflight_check,
        run_structured_query,
    )
    from t54_seller_models import (
        AgentCommerceDataResponse,
        AirdropIntelligenceReportResponse,
        ConstitutionAuditLiteResponse,
        HelloResponse,
        PreflightCheckResponse,
        ResearchBriefResponse,
        StructuredQueryResponse,
        XrplIntelResponse,
    )
    from marketplace.skus.xrpl_intel import (
        XrplLookupError,
        catalog_rows as xrpl_catalog_rows,
        prepay_validate as xrpl_prepay_validate,
        run_amm_pools,
        run_depth,
        run_issuer_risk,
    )

    pay_to = _env("T54_LOCAL_MERCHANT_PAY_TO") or _env("XRPL_RECEIVER_ADDRESS") or _env("T54_SELLER_PAY_TO")
    if not pay_to.startswith("r"):
        raise RuntimeError(
            "Set XRPL_RECEIVER_ADDRESS or T54_LOCAL_MERCHANT_PAY_TO to your XRPL r-address (seller receives here)."
        )

    fac = _env("XRPL_FACILITATOR_URL", "https://xrpl-facilitator-mainnet.t54.ai")
    network = _env("T54_SELLER_NETWORK", "xrpl:0")

    skus = load_t54_seller_skus()
    sku_paths = {s["path"] for s in skus}

    model_for_handler: dict[str, type] = {
        "hello": HelloResponse,
        "structured_query": StructuredQueryResponse,
        "research_brief": ResearchBriefResponse,
        "constitution_audit_lite": ConstitutionAuditLiteResponse,
        "agent_commerce_data": AgentCommerceDataResponse,
        "airdrop_intelligence_report": AirdropIntelligenceReportResponse,
        "preflight_check": PreflightCheckResponse,
        "xrpl_amm_pools": XrplIntelResponse,
        "xrpl_depth": XrplIntelResponse,
        "xrpl_issuer_risk": XrplIntelResponse,
        "seller_quality": XrplIntelResponse,
    }
    from marketplace.skus.seller_quality import (
        catalog_rows as sq_catalog_rows,
        run_seller_quality,
    )

    xrpl_output_schema = {
        row["id"]: row["output_schema"]
        for row in list(xrpl_catalog_rows()) + list(sq_catalog_rows())
        if row["id"] in set(_XRPL_INTEL_HANDLERS.values())
    }
    xrpl_fns = {
        "xrpl_amm_pools": run_amm_pools,
        "xrpl_depth": run_depth,
        "xrpl_issuer_risk": run_issuer_risk,
        "seller_quality": run_seller_quality,
    }

    app = FastAPI(title="T54 XRPL x402 Seller", version="1.1.0")

    for sku in skus:
        hid = sku["handler"]
        if hid not in model_for_handler:
            raise RuntimeError(f"Unknown handler {hid!r} for sku {sku.get('sku_id')}")
        model_cls = model_for_handler[hid]
        output_schema = xrpl_output_schema.get(_XRPL_INTEL_HANDLERS.get(hid, ""), model_cls.model_json_schema())
        if sku.get("price_usd"):
            app.middleware("http")(
                _dynamic_xrp_payment(
                    sku,
                    pay_to=pay_to,
                    facilitator_url=fac,
                    network=network,
                    output_schema=output_schema,
                )
            )
        else:
            app.middleware("http")(
                require_payment(
                    path=sku["path"],
                    price=str(sku["price_drops"]),
                    pay_to_address=pay_to,
                    facilitator_url=fac,
                    network=network,
                    asset="XRP",
                    description=sku["description"],
                    resource=t54_resource_url(sku["path"]),
                    output_schema=output_schema,
                )
            )

    from fastapi.responses import JSONResponse

    @app.middleware("http")
    async def prepay_before_settlement(request, call_next):
        path = request.url.path
        if path == "/x402/v1/preflight":
            from marketplace.skus.preflight_check import parse_preflight_request

            _target, err = parse_preflight_request(request.query_params)
            if err:
                return JSONResponse(status_code=400, content=err)
        if path.startswith("/x402/v1/xrpl/"):
            err = xrpl_prepay_validate(path, request.query_params)
            if err:
                return JSONResponse(status_code=400, content=err)
        return await call_next(request)

    from t54_dhali_upstream import credential_matches, dhali_route_path, dhali_sku_path

    @app.middleware("http")
    async def dhali_upstream_gate(request, call_next):
        # Runs outside require_payment. A matching Dhali header is rewritten onto
        # /dhali<sku>, which is not a priced path. Anything else is rewritten onto
        # the public SKU path so the existing middleware returns the same 402.
        sku_path = dhali_sku_path(request.url.path, sku_paths)
        if sku_path is None:
            return await call_next(request)
        if credential_matches(request.headers):
            target = dhali_route_path(sku_path)
        else:
            target = sku_path
        if request.scope.get("path") != target:
            request.scope["path"] = target
            request.scope["raw_path"] = target.encode("utf-8")
        return await call_next(request)

    @app.middleware("http")
    async def accept_public_t54_prefix(request, call_next):
        # scripts/reverse-proxy/Caddyfile forwards /t54/* without stripping.
        # A proxy that strips the prefix still hits the inner route directly.
        path = request.url.path
        if path.startswith("/t54/"):
            inner = path[len("/t54") :] or "/"
            if inner in sku_paths or inner == "/health" or inner.startswith("/dhali/"):
                request.scope["path"] = inner
                request.scope["raw_path"] = inner.encode("utf-8")
        return await call_next(request)

    def _dump(model: Any) -> dict[str, Any]:
        if isinstance(model, dict):
            return model
        return model.model_dump()

    def _err_val(e: ValidationError) -> JSONResponse:
        return JSONResponse(status_code=500, content={"error": "validation_failed", "detail": e.errors()})

    def _err_exc(exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"error": "handler_failed", "detail": str(exc)[:500]})

    def _mk_hello(pp: str) -> Any:
        async def _route() -> Any:
            try:
                return _dump(run_hello(pp))
            except ValidationError as e:
                return _err_val(e)
            except Exception as exc:
                return _err_exc(exc)

        return _route

    def _mk_structured(sku_id: str) -> Any:
        async def _route(
            q: str = Query(default="What is ethical agent commerce?", max_length=512),
        ) -> Any:
            try:
                return _dump(run_structured_query(q))
            except ValidationError as e:
                return _err_val(e)
            except Exception as exc:
                return _err_exc(exc)

        _route.__name__ = f"t54_route_{sku_id.replace('-', '_')}"
        return _route

    def _mk_research(sku_id: str) -> Any:
        async def _route(
            topic: str = Query(default="Ethical agent commerce on testnets", max_length=256),
            context: str | None = Query(default=None, max_length=2000),
        ) -> Any:
            try:
                return _dump(run_research_brief(topic, context))
            except ValidationError as e:
                return _err_val(e)
            except Exception as exc:
                return _err_exc(exc)

        _route.__name__ = f"t54_route_{sku_id.replace('-', '_')}"
        return _route

    def _mk_constitution(sku_id: str) -> Any:
        async def _route(
            prompt_snippet: str = Query(default="", max_length=4000),
        ) -> Any:
            try:
                return _dump(run_constitution_audit_lite(prompt_snippet))
            except ValidationError as e:
                return _err_val(e)
            except Exception as exc:
                return _err_exc(exc)

        _route.__name__ = f"t54_route_{sku_id.replace('-', '_')}"
        return _route

    def _mk_agent_data(sku_id: str) -> Any:
        async def _route(
            depth: str = Query(default="standard", max_length=16),
        ) -> Any:
            try:
                return _dump(run_agent_commerce_data(depth))
            except ValidationError as e:
                return _err_val(e)
            except Exception as exc:
                return _err_exc(exc)

        _route.__name__ = f"t54_route_{sku_id.replace('-', '_')}"
        return _route

    def _mk_airdrop(sku_id: str) -> Any:
        async def _route(
            topic: str = Query(default="Ethical airdrop and incentive screening", max_length=256),
            context: str | None = Query(default=None, max_length=4000),
        ) -> Any:
            try:
                return _dump(run_airdrop_intelligence_report(topic, context))
            except ValidationError as e:
                return _err_val(e)
            except Exception as exc:
                return _err_exc(exc)

        _route.__name__ = f"t54_route_{sku_id.replace('-', '_')}"
        return _route


    def _mk_preflight(sku_id: str) -> Any:
        async def _route(request: Request) -> Any:
            try:
                raw = run_preflight_check(dict(request.query_params))
                return _dump(PreflightCheckResponse.model_validate(raw))
            except ValidationError as e:
                return _err_val(e)
            except Exception as exc:
                return _err_exc(exc)

        _route.__name__ = f"t54_route_{sku_id.replace('-', '_')}"
        return _route

    def _mk_xrpl(fn: Any, sku_id: str) -> Any:
        async def _route(request: Request) -> Any:
            try:
                raw = fn(dict(request.query_params))
            except XrplLookupError as exc:
                return JSONResponse(
                    status_code=503,
                    content={
                        "error": "xrpl_lookup_failed",
                        "detail": str(exc)[:200],
                        "message": "Public XRPL lookup failed. Not charged.",
                    },
                )
            except Exception as exc:
                return _err_exc(exc)
            if isinstance(raw, dict) and raw.get("error"):
                return JSONResponse(status_code=400, content=raw)
            if isinstance(raw, dict):
                raw.setdefault("seller", "t54_xrpl")
                raw.setdefault("rail", "xrpl_t54")
                return raw
            return _dump(raw)

        _route.__name__ = f"t54_route_{sku_id.replace('-', '_')}"
        return _route

    for sku in skus:
        hid = sku["handler"]
        p = sku["path"]
        sid = sku["sku_id"]

        if hid == "hello":
            endpoint = _mk_hello(p)
        elif hid == "structured_query":
            endpoint = _mk_structured(sid)
        elif hid == "research_brief":
            endpoint = _mk_research(sid)
        elif hid == "constitution_audit_lite":
            endpoint = _mk_constitution(sid)
        elif hid == "agent_commerce_data":
            endpoint = _mk_agent_data(sid)
        elif hid == "airdrop_intelligence_report":
            endpoint = _mk_airdrop(sid)
        elif hid == "preflight_check":
            endpoint = _mk_preflight(sid)
        elif hid in xrpl_fns:
            endpoint = _mk_xrpl(xrpl_fns[hid], sid)
        else:
            raise RuntimeError(f"Unhandled handler {hid}")

        app.add_api_route(p, endpoint, methods=["GET"])
        app.add_api_route(
            "/dhali" + p,
            endpoint,
            methods=["GET"],
            name=f"dhali_{sid}",
            operation_id=f"dhali_{sid}",
        )

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "seller": "t54_xrpl",
            "pay_to": pay_to[:9] + "...",
            "network": network,
            "facilitator": fac,
            "skus": [_health_sku(s) for s in skus],
        }

    return app
