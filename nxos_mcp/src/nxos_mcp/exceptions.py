"""Custom exceptions for the NX-OS MCP server."""


class NXOSMCPError(Exception):
    """Base exception for all NX-OS MCP errors."""


class DeviceNotFoundError(NXOSMCPError):
    """Raised when a requested device ID is not in the inventory."""

    def __init__(self, device_id: str) -> None:
        super().__init__(f"Device '{device_id}' not found in inventory.")
        self.device_id = device_id


class ConnectionError(NXOSMCPError):  # noqa: A001
    """Raised when a connection to a device cannot be established."""

    def __init__(self, device_id: str, reason: str) -> None:
        super().__init__(f"Cannot connect to '{device_id}': {reason}")
        self.device_id = device_id
        self.reason = reason


class CommandError(NXOSMCPError):
    """Raised when a device command fails or returns an unexpected result."""

    def __init__(self, device_id: str, command: str, reason: str) -> None:
        super().__init__(f"Command '{command}' on '{device_id}' failed: {reason}")
        self.device_id = device_id
        self.command = command
        self.reason = reason


class AuthenticationError(NXOSMCPError):
    """Raised on authentication failure."""

    def __init__(self, device_id: str) -> None:
        super().__init__(f"Authentication failed for device '{device_id}'.")
        self.device_id = device_id


class ConfigurationError(NXOSMCPError):
    """Raised when the server or device configuration is invalid."""


class ToolNotFoundError(NXOSMCPError):
    """Raised when a requested tool name is not registered."""

    def __init__(self, tool_name: str) -> None:
        super().__init__(f"Tool '{tool_name}' is not registered.")
        self.tool_name = tool_name
