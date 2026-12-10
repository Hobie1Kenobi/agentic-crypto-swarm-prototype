"""Credential check for the Dhali reverse-proxy upstream.

Dhali's portal stores a header name and a secret on the asset (Header secret /
API header). The gateway adds that header when it forwards a request it has
already settled. This module decides whether that header matches
DHALI_UPSTREAM_SECRET. The value is never logged.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from collections.abc import Iterable, Mapping

ENV_SECRET = "DHALI_UPSTREAM_SECRET"
ENV_HEADER = "DHALI_UPSTREAM_SECRET_HEADER"
DEFAULT_HEADER = "x-partner-secret"
# Longer prefix first so /t54/dhali/hello is not mistaken for a public path.
_PREFIXES = ("/t54/dhali", "/dhali")


def upstream_secret() -> str:
    return (os.getenv(ENV_SECRET) or "").strip()


def upstream_header_name() -> str:
    name = (os.getenv(ENV_HEADER) or DEFAULT_HEADER).strip()
    return name or DEFAULT_HEADER


def bypass_enabled() -> bool:
    return bool(upstream_secret())


def _header_value(headers: Mapping[str, str], name: str) -> str:
    direct = headers.get(name)
    if isinstance(direct, str):
        return direct
    wanted = name.lower()
    for key, value in headers.items():
        if str(key).lower() == wanted and isinstance(value, str):
            return value
    return ""


def credential_matches(headers: Mapping[str, str]) -> bool:
    """True only when the env secret is set and the header matches it.

    An unset or blank DHALI_UPSTREAM_SECRET disables the bypass, including
    when the client sends an empty header. Comparison is constant-time over
    SHA-256 digests so a length mismatch cannot skip the compare.
    """
    expected = upstream_secret()
    if not expected:
        return False
    provided = _header_value(headers, upstream_header_name())
    return hmac.compare_digest(
        hashlib.sha256(provided.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


def _normalize_path(path: str) -> str:
    if len(path) > 1 and path.endswith("/"):
        return path.rstrip("/")
    return path


def dhali_sku_path(request_path: str, sku_paths: Iterable[str]) -> str | None:
    """Return the public SKU path when request_path is that SKU under a Dhali prefix."""
    path = _normalize_path(request_path or "")
    known = set(sku_paths)
    for prefix in _PREFIXES:
        if not path.startswith(prefix + "/"):
            continue
        inner = path[len(prefix) :]
        if inner in known:
            return inner
    return None


def dhali_route_path(sku_path: str) -> str:
    return "/dhali" + sku_path
