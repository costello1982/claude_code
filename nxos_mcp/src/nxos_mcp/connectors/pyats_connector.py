"""
pyATS/Genie connector.

This connector uses Cisco pyATS as the transport and leverages Genie parsers
for rich, vendor-neutral structured output.  It is the most feature-rich
option but requires the optional 'pyats' extra to be installed:

    pip install 'nxos-mcp[pyats]'

Benefits over the other connectors:
  - 1000+ Genie parsers for structured data
  - Built-in testbed-based multi-device inventory management
  - Health checks, diff, and rollback capabilities
  - Interoperability with Cisco DCNM / NDI / CX Cloud
"""

from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from nxos_mcp.connectors.base import BaseConnector, CommandResult
from nxos_mcp.exceptions import ConfigurationError
from nxos_mcp.exceptions import ConnectionError as NXOSConnectionError
from nxos_mcp.logging_setup import get_logger

logger = get_logger(__name__)

_executor = ThreadPoolExecutor(max_workers=10, thread_name_prefix="pyats")


class PyATSConnector(BaseConnector):
    """
    pyATS-backed connector with full Genie parsing support.

    Usage:
        Provide a pyATS testbed YAML via the PYATS_TESTBED_FILE env var or
        pass testbed_file= to the constructor. The device_id must match the
        device name in the testbed.
    """

    def __init__(
        self,
        device_id: str,
        hostname: str,
        username: str,
        password: str,
        testbed_file: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(device_id, hostname, username, password)
        self._testbed_file = testbed_file
        self._device: Any = None  # pyATS Device object

    def _load_device_sync(self) -> None:
        """Load the pyATS testbed and connect to the device (blocking)."""
        try:
            from genie.testbed import load as genie_load  # type: ignore[import]
        except ImportError as exc:
            raise ConfigurationError(
                "pyATS/Genie is not installed. Run: pip install 'nxos-mcp[pyats]'"
            ) from exc

        import os

        testbed_file = self._testbed_file or os.environ.get("PYATS_TESTBED_FILE")
        if not testbed_file:
            raise ConfigurationError(
                "No pyATS testbed file specified. Set PYATS_TESTBED_FILE env var "
                "or pass testbed_file= to PyATSConnector."
            )

        try:
            tb = genie_load(testbed_file)
            self._device = tb.devices[self.device_id]
            if not self._device.is_connected():
                self._device.connect(learn_hostname=True, log_stdout=False)
        except KeyError:
            raise NXOSConnectionError(
                self.device_id, f"Device not found in testbed '{testbed_file}'"
            )
        except Exception as exc:
            raise NXOSConnectionError(self.device_id, str(exc)) from exc

    def _parse_sync(self, command: str) -> tuple[str, dict[str, Any] | None]:
        """Run a command + Genie parse (blocking)."""
        if self._device is None:
            self._load_device_sync()
        raw = self._device.execute(command)
        try:
            parsed = self._device.parse(command)
        except Exception:
            parsed = None
        return raw, parsed

    async def send_command(
        self,
        command: str,
        output_format: str = "json",
    ) -> CommandResult:
        loop = asyncio.get_event_loop()
        t0 = time.perf_counter()

        raw, parsed = await loop.run_in_executor(_executor, self._parse_sync, command)
        elapsed_ms = (time.perf_counter() - t0) * 1000

        logger.debug("pyats_command", device=self.device_id, command=command, duration_ms=round(elapsed_ms, 2))
        return CommandResult(
            device_id=self.device_id,
            command=command,
            raw_output=raw,
            parsed_output=parsed,
            duration_ms=elapsed_ms,
        )

    async def send_commands(
        self,
        commands: list[str],
        output_format: str = "json",
    ) -> list[CommandResult]:
        results = []
        for cmd in commands:
            results.append(await self.send_command(cmd, output_format))
        return results

    async def health_check(self) -> bool:
        try:
            result = await self.send_command("show version")
            return result.success
        except Exception:
            return False

    async def close(self) -> None:
        if self._device and self._device.is_connected():
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(_executor, self._device.disconnect)
            self._device = None
