"""
NX-OS MCP Server — main entry point.

This module wires together:
  - Settings loading
  - Logging configuration
  - Connection pool initialisation
  - Tool auto-discovery
  - MCP server lifecycle (stdio transport)

Run with:
    nxos-mcp                  # uses config/settings.yaml
    nxos-mcp --config /path   # custom config
    python -m nxos_mcp.server
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any

import typer

app = typer.Typer(
    name="nxos-mcp",
    help="Enterprise MCP server for Cisco NX-OS VXLAN-EVPN fabrics.",
    add_completion=False,
)

logger = logging.getLogger("nxos_mcp.server")


# ---------------------------------------------------------------------------
# MCP request/response helpers
# ---------------------------------------------------------------------------

def _make_text_content(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _make_error_response(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def _make_success_response(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------


class NXOSMCPServer:
    """
    Minimal but complete MCP 2024-11-05 server over stdio (JSON-RPC 2.0).

    Implements:
      - initialize
      - tools/list
      - tools/call
    """

    def __init__(self) -> None:
        from nxos_mcp.config import get_settings
        from nxos_mcp.connectors.pool import get_pool
        from nxos_mcp.tools.base import discover_tools, get_registry

        self._settings = get_settings()
        self._pool = get_pool()
        self._pool.load()

        # Auto-discover all @nxos_tool decorated functions
        discover_tools()
        self._registry = get_registry()

        logger.info(
            "server_ready",
            extra={"tools": len(self._registry), "devices": len(self._pool.list_devices())},
        )

    # ------------------------------------------------------------------
    # MCP Protocol handlers
    # ------------------------------------------------------------------

    def _handle_initialize(self, request_id: Any, _params: dict) -> dict[str, Any]:
        return _make_success_response(
            request_id,
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": self._settings.server.name,
                    "version": self._settings.server.version,
                },
            },
        )

    def _handle_tools_list(self, request_id: Any, _params: dict) -> dict[str, Any]:
        tools = [t.to_mcp_tool() for t in self._registry.all_tools()]
        return _make_success_response(request_id, {"tools": tools})

    async def _handle_tools_call(self, request_id: Any, params: dict) -> dict[str, Any]:
        tool_name: str = params.get("name", "")
        arguments: dict[str, Any] = params.get("arguments", {})

        # Audit log
        if self._settings.features.enable_audit_log:
            audit = logging.getLogger("nxos_mcp.audit")
            audit.info(
                "tool_called",
                extra={"tool": tool_name, "arguments": arguments},
            )

        tool = self._registry.get(tool_name)
        if tool is None:
            return _make_error_response(request_id, -32601, f"Tool not found: {tool_name}")

        try:
            result = await tool.handler(**arguments)
            text = json.dumps(result, indent=2, default=str)
            return _make_success_response(
                request_id,
                {"content": [_make_text_content(text)]},
            )
        except Exception as exc:
            logger.exception("tool_call_failed", extra={"tool": tool_name, "error": str(exc)})
            return _make_error_response(request_id, -32603, f"Tool '{tool_name}' error: {exc}")

    async def _dispatch(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Route an incoming JSON-RPC request to the right handler."""
        method = request.get("method", "")
        request_id = request.get("id")
        params = request.get("params") or {}

        if method == "initialize":
            return self._handle_initialize(request_id, params)
        elif method == "initialized":
            return None  # Notification — no response
        elif method == "tools/list":
            return self._handle_tools_list(request_id, params)
        elif method == "tools/call":
            return await self._handle_tools_call(request_id, params)
        elif method == "ping":
            return _make_success_response(request_id, {})
        else:
            if request_id is not None:
                return _make_error_response(request_id, -32601, f"Method not found: {method}")
            return None

    # ------------------------------------------------------------------
    # stdio transport
    # ------------------------------------------------------------------

    async def run_stdio(self) -> None:
        """Main loop: read newline-delimited JSON-RPC from stdin, write to stdout."""
        reader = asyncio.StreamReader()
        protocol = asyncio.StreamReaderProtocol(reader)
        loop = asyncio.get_event_loop()

        await loop.connect_read_pipe(lambda: protocol, sys.stdin.buffer)
        write_transport, _ = await loop.connect_write_pipe(
            lambda: asyncio.BaseProtocol(), sys.stdout.buffer
        )

        logger.info("mcp_stdio_ready")

        while True:
            try:
                line = await reader.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue

                request = json.loads(line)
                response = await self._dispatch(request)

                if response is not None:
                    out = json.dumps(response) + "\n"
                    write_transport.write(out.encode())

            except json.JSONDecodeError as exc:
                err = _make_error_response(None, -32700, f"Parse error: {exc}")
                write_transport.write((json.dumps(err) + "\n").encode())
            except Exception as exc:
                logger.exception("server_loop_error", extra={"error": str(exc)})

        await self._pool.close_all()
        logger.info("mcp_server_stopped")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


@app.command()
def main(
    config: str = typer.Option(
        None,
        "--config",
        "-c",
        help="Path to settings.yaml (overrides NXOS_MCP_CONFIG_FILE).",
        envvar="NXOS_MCP_CONFIG_FILE",
    ),
    log_level: str = typer.Option(
        None,
        "--log-level",
        help="Override log level (DEBUG/INFO/WARNING/ERROR).",
    ),
    log_format: str = typer.Option(
        None,
        "--log-format",
        help="Override log format (json/console).",
    ),
) -> None:
    """Start the NX-OS MCP server on stdio."""
    from nxos_mcp.config import load_settings
    from nxos_mcp.logging_setup import configure_logging

    # Allow CLI flags to override config
    settings = load_settings(config)
    effective_level = log_level or settings.server.log_level
    effective_format = log_format or settings.server.log_format

    configure_logging(
        log_level=effective_level,
        log_format=effective_format,
        audit_log_file=settings.audit_log_file if settings.features.enable_audit_log else None,
    )

    server = NXOSMCPServer()
    asyncio.run(server.run_stdio())


if __name__ == "__main__":
    app()
