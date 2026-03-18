"""
NX-API REST connector.

Uses the NX-OS NX-API (HTTPS JSON-RPC) interface, which is the preferred
transport for production because it returns structured JSON natively and
supports batch commands in a single HTTP request.

Enable NX-API on the switch:
    feature nxapi
    nxapi https port 443
"""

from __future__ import annotations

import time
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from nxos_mcp.connectors.base import BaseConnector, CommandResult
from nxos_mcp.exceptions import AuthenticationError, CommandError
from nxos_mcp.exceptions import ConnectionError as NXOSConnectionError
from nxos_mcp.logging_setup import get_logger

logger = get_logger(__name__)

# NX-API JSON-RPC endpoint
_NXAPI_PATH = "/ins"


def _build_payload(commands: list[str], output_format: str) -> dict[str, Any]:
    """Build a NX-API JSON-RPC batch payload."""
    cmd_list = [
        {"jsonrpc": "2.0", "method": "cli", "params": {"cmd": cmd, "version": 1}, "id": i + 1}
        for i, cmd in enumerate(commands)
    ]
    # NX-API accepts a list (batch) or a single dict
    return cmd_list if len(cmd_list) > 1 else cmd_list[0]


class NXAPIConnector(BaseConnector):
    """
    Async NX-API REST connector with connection pooling and retry logic.

    Uses httpx.AsyncClient with a persistent connection pool per device.
    """

    def __init__(
        self,
        device_id: str,
        hostname: str,
        username: str,
        password: str,
        port: int = 443,
        ssl_verify: bool = False,
        timeout: int = 30,
        **kwargs: Any,
    ) -> None:
        super().__init__(device_id, hostname, username, password)
        self._base_url = f"https://{hostname}:{port}"
        self._timeout = httpx.Timeout(timeout)
        self._client: httpx.AsyncClient | None = None
        self._ssl_verify = ssl_verify

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                auth=(self.username, self.password),
                verify=self._ssl_verify,
                timeout=self._timeout,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Cache-Control": "no-cache",
                },
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._client

    @retry(
        retry=retry_if_exception_type((httpx.TransportError, httpx.TimeoutException)),
        wait=wait_exponential(multiplier=2, min=1, max=16),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def _post(self, payload: Any) -> Any:
        """Send a JSON-RPC payload with retry logic."""
        try:
            response = await self._get_client().post(_NXAPI_PATH, json=payload)
        except httpx.TransportError as exc:
            raise NXOSConnectionError(self.device_id, str(exc)) from exc

        if response.status_code == 401:
            raise AuthenticationError(self.device_id)
        if response.status_code != 200:
            raise NXOSConnectionError(
                self.device_id,
                f"HTTP {response.status_code}: {response.text[:200]}",
            )
        return response.json()

    async def send_command(
        self,
        command: str,
        output_format: str = "json",
    ) -> CommandResult:
        results = await self.send_commands([command], output_format)
        return results[0]

    async def send_commands(
        self,
        commands: list[str],
        output_format: str = "json",
    ) -> list[CommandResult]:
        if not commands:
            return []

        payload = _build_payload(commands, output_format)
        t0 = time.perf_counter()

        try:
            raw_response = await self._post(payload)
        except (NXOSConnectionError, AuthenticationError):
            raise
        except Exception as exc:
            raise CommandError(self.device_id, str(commands), str(exc)) from exc

        elapsed_ms = (time.perf_counter() - t0) * 1000

        # Normalise to a list of responses
        responses = raw_response if isinstance(raw_response, list) else [raw_response]

        results: list[CommandResult] = []
        for cmd, resp in zip(commands, responses, strict=False):
            error: str | None = None
            raw_out = ""
            parsed: dict[str, Any] | None = None

            if "error" in resp:
                error = resp["error"].get("message", "Unknown NX-API error")
                logger.warning("nxapi_command_error", device=self.device_id, command=cmd, error=error)
            elif "result" in resp and resp["result"] is not None:
                body = resp["result"].get("body", {})
                if isinstance(body, dict):
                    parsed = body
                    raw_out = str(body)
                else:
                    raw_out = str(body)

            results.append(
                CommandResult(
                    device_id=self.device_id,
                    command=cmd,
                    raw_output=raw_out,
                    parsed_output=parsed,
                    duration_ms=elapsed_ms / len(commands),
                    error=error,
                )
            )

        logger.debug(
            "nxapi_commands_sent",
            device=self.device_id,
            count=len(commands),
            duration_ms=round(elapsed_ms, 2),
        )
        return results

    async def send_config(self, config_lines: list[str]) -> CommandResult:
        """Push configuration lines via NX-API."""
        config_cmd = " ; ".join(config_lines)
        payload = {
            "jsonrpc": "2.0",
            "method": "cli",
            "params": {"cmd": config_cmd, "version": 1},
            "id": 1,
        }
        t0 = time.perf_counter()
        raw = await self._post(payload)
        elapsed_ms = (time.perf_counter() - t0) * 1000

        error = None
        if "error" in raw:
            error = raw["error"].get("message", "Config push failed")

        return CommandResult(
            device_id=self.device_id,
            command=config_cmd,
            raw_output=str(raw),
            duration_ms=elapsed_ms,
            error=error,
        )

    async def health_check(self) -> bool:
        try:
            result = await self.send_command("show version", output_format="json")
            return result.success
        except Exception:
            return False

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None
