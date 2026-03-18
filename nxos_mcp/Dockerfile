FROM python:3.12-slim

LABEL maintainer="nxos-mcp"
LABEL description="Enterprise MCP server for Cisco NX-OS VXLAN-EVPN"

WORKDIR /app

# Install system dependencies for Netmiko/paramiko
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first (Docker layer caching)
COPY pyproject.toml .
RUN pip install --no-cache-dir -e ".[dev]" || pip install --no-cache-dir mcp httpx netmiko pydantic pydantic-settings structlog tenacity pyyaml python-dotenv rich typer anyio

# Copy application code
COPY src/ ./src/
COPY config/ ./config/

# Create log directory
RUN mkdir -p logs

# Non-root user for security
RUN useradd -m -u 1000 mcpuser && chown -R mcpuser:mcpuser /app
USER mcpuser

ENV NXOS_MCP_LOG_FORMAT=json
ENV NXOS_MCP_LOG_LEVEL=INFO

ENTRYPOINT ["nxos-mcp"]
CMD ["--config", "config/settings.yaml"]
