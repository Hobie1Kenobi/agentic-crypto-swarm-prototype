# Glama (and other catalogs) build this image and speak MCP over stdio.
# No secrets, wallet seeds, or network credentials are required for initialize
# and tools/list. Paid tool calls fail with a JSON error until a broker is configured.
FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir "mcp[cli]>=1.23,<2" pyyaml python-dotenv

COPY scripts/mcp_server.py scripts/mcp_server.py
COPY documentation/x402-t54-base/openapi/agentic-swarm-t54-skus.openapi.yaml \
     documentation/x402-t54-base/openapi/agentic-swarm-t54-skus.openapi.yaml
COPY packages/agents/mcp_public_surface.py packages/agents/mcp_public_surface.py
COPY packages/agents/identity packages/agents/identity
COPY packages/agents/x402_broker_client packages/agents/x402_broker_client

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER nobody

ENTRYPOINT ["python", "-u", "scripts/mcp_server.py"]
