"""
SSH connector using Netmiko.

Use this transport when NX-API is not available (older NX-OS versions,
management plane restrictions, or out-of-band access).

Output is always text; Genie TextFSM templates are used automatically
when the optional pyATS/Genie package is installed, otherwise the raw
CLI output is returned.
"""

from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from netmiko import ConnectHandler
from netmiko.exceptions import AuthenticationException, NetmikoTimeoutException

from nxos_mcp.connectors.base import BaseConnector, CommandResult
from nxos_mcp.exceptions import AuthenticationError, CommandError
from nxos_mcp.exceptions import ConnectionError as NXOSConnectionError
from nxos_mcp.logging_setup import get_logger

logger = get_logger(__name__)

# Netmiko uses a thread-pool because its SSH operations are synchronous
_executor = ThreadPoolExecutor(max_workers=20, thread_name_prefix="netmiko")


class SSHConnector(BaseConnector):
    """
    Async wrapper around Netmiko for NX-OS SSH access.

    Netmiko is inherently synchronous, so all blocking calls are dispatched
    to a thread-pool executor to avoid blocking the asyncio event loop.
    """

    def __init__(
        self,
        device_id: str,
        hostname: str,
        username: str,
        password: str,
        port: int = 22,
        timeout: int = 30,
        **kwargs: Any,
    ) -> None:
        super().__init__(device_id, hostname, username, password)
        self._port = port
        self._timeout = timeout
        self._conn: Any = None  # netmiko ConnectHandler

    # ------------------------------------------------------------------
    # Internal helpers (run in executor)
    # ------------------------------------------------------------------

    def _connect_sync(self) -> None:
        """Establish SSH connection (blocking, runs in thread pool)."""
        try:
            self._conn = ConnectHandler(
                device_type="cisco_nxos",
                host=self.hostname,
                username=self.username,
                password=self.password,
                port=self._port,
                timeout=self._timeout,
                global_delay_factor=2,
            )
        except AuthenticationException as exc:
            raise AuthenticationError(self.device_id) from exc
        except NetmikoTimeoutException as exc:
            raise NXOSConnectionError(self.device_id, f"SSH timeout: {exc}") from exc
        except Exception as exc:
            raise NXOSConnectionError(self.device_id, str(exc)) from exc

    def _ensure_connected_sync(self) -> None:
        if self._conn is None or not self._conn.is_alive():
            self._connect_sync()

    def _run_command_sync(self, command: str) -> str:
        self._ensure_connected_sync()
        try:
            return self._conn.send_command(command, use_genie=False)
        except Exception as exc:
            raise CommandError(self.device_id, command, str(exc)) from exc

    def _run_command_genie_sync(self, command: str) -> dict[str, Any] | None:
        """Try to parse with Genie; return None if Genie unavailable."""
        self._ensure_connected_sync()
        try:
            return self._conn.send_command(command, use_genie=True)  # type: ignore[return-value]
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Async public API
    # ------------------------------------------------------------------

    async def _connect(self) -> None:
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(_executor, self._connect_sync)

    async def send_command(
        self,
        command: str,
        output_format: str = "text",
    ) -> CommandResult:
        loop = asyncio.get_event_loop()
        t0 = time.perf_counter()

        # Try Genie structured parsing first when format is json
        parsed: dict[str, Any] | None = None
        if output_format == "json":
            try:
                parsed = await loop.run_in_executor(_executor, self._run_command_genie_sync, command)
            except Exception:
                parsed = None

        raw = await loop.run_in_executor(_executor, self._run_command_sync, command)
        elapsed_ms = (time.perf_counter() - t0) * 1000

        logger.debug("ssh_command_sent", device=self.device_id, command=command, duration_ms=round(elapsed_ms, 2))

        return CommandResult(
            device_id=self.device_id,
            command=command,
            raw_output=raw,
            parsed_output=parsed if parsed else None,
            duration_ms=elapsed_ms,
        )

    async def send_commands(
        self,
        commands: list[str],
        output_format: str = "text",
    ) -> list[CommandResult]:
        # Execute sequentially — SSH is stateful
        results = []
        for cmd in commands:
            results.append(await self.send_command(cmd, output_format))
        return results

    async def health_check(self) -> bool:
        try:
            result = await self.send_command("show version")
            return result.success and len(result.raw_output) > 0
        except Exception:
            return False

    async def close(self) -> None:
        if self._conn:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(_executor, self._conn.disconnect)
            self._conn = None
