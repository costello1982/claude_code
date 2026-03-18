"""Abstract base connector that all transport implementations must satisfy."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class CommandResult:
    """Structured result from a device command."""

    device_id: str
    command: str
    raw_output: str
    parsed_output: dict[str, Any] | list[Any] | None = None
    duration_ms: float = 0.0
    timestamp: float = field(default_factory=time.time)
    error: str | None = None

    @property
    def success(self) -> bool:
        return self.error is None

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "command": self.command,
            "raw_output": self.raw_output,
            "parsed_output": self.parsed_output,
            "duration_ms": round(self.duration_ms, 2),
            "timestamp": self.timestamp,
            "error": self.error,
            "success": self.success,
        }


class BaseConnector(ABC):
    """
    Abstract base class for all NX-OS device connectors.

    Each connector must be able to:
    - Send show commands and return structured results
    - Optionally send configuration (when enable_config_push is True)
    - Perform a connectivity health check
    """

    def __init__(self, device_id: str, hostname: str, username: str, password: str, **kwargs: Any) -> None:
        self.device_id = device_id
        self.hostname = hostname
        self.username = username
        self.password = password

    @abstractmethod
    async def send_command(
        self,
        command: str,
        output_format: str = "json",
    ) -> CommandResult:
        """
        Execute a single show command on the device.

        Args:
            command:       The NX-OS CLI command (e.g. 'show bgp l2vpn evpn summary').
            output_format: 'json' for structured output, 'text' for raw CLI output.

        Returns:
            CommandResult with raw and optionally parsed output.
        """

    @abstractmethod
    async def send_commands(
        self,
        commands: list[str],
        output_format: str = "json",
    ) -> list[CommandResult]:
        """Execute multiple commands in a single connection."""

    async def send_config(self, config_lines: list[str]) -> CommandResult:
        """
        Push configuration lines to the device.
        Override in connectors that support write operations.
        Disabled by default for safety.
        """
        raise NotImplementedError(
            f"Config push is not enabled for connector type {type(self).__name__}. "
            "Set features.enable_config_push=true in settings.yaml."
        )

    @abstractmethod
    async def health_check(self) -> bool:
        """Return True if the device is reachable and responsive."""

    @abstractmethod
    async def close(self) -> None:
        """Release any held connections or sessions."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}(device_id={self.device_id!r}, hostname={self.hostname!r})"
