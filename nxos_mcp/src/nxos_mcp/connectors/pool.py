"""
Connection pool — manages a named pool of device connectors.

The pool is instantiated once at server startup and reused across all
tool invocations, avoiding the overhead of re-establishing connections.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nxos_mcp.config import DeviceConfig, get_settings
from nxos_mcp.exceptions import DeviceNotFoundError
from nxos_mcp.logging_setup import get_logger

if TYPE_CHECKING:
    from nxos_mcp.connectors.base import BaseConnector

logger = get_logger(__name__)


def _make_connector(device: DeviceConfig) -> "BaseConnector":
    """Factory: instantiate the right connector based on device transport."""
    kwargs = {
        "device_id": device.id,
        "hostname": device.hostname,
        "username": device.username,
        "password": device.password,
    }

    if device.transport == "nxapi":
        from nxos_mcp.connectors.nxapi import NXAPIConnector
        return NXAPIConnector(port=device.port, ssl_verify=device.ssl_verify, **kwargs)

    elif device.transport == "ssh":
        from nxos_mcp.connectors.ssh import SSHConnector
        return SSHConnector(port=device.port, **kwargs)

    elif device.transport == "pyats":
        from nxos_mcp.connectors.pyats_connector import PyATSConnector
        return PyATSConnector(**kwargs)

    else:
        raise ValueError(f"Unknown transport '{device.transport}' for device '{device.id}'")


class ConnectionPool:
    """
    Singleton connection pool.

    Keeps one connector per device_id.  Connectors are lazy-initialised
    on first use so the server starts up instantly even with large inventories.
    """

    def __init__(self) -> None:
        self._connectors: dict[str, BaseConnector] = {}
        self._configs: dict[str, DeviceConfig] = {}
        self._loaded = False

    def load(self) -> None:
        """Populate the pool from the current Settings. Call once at startup."""
        settings = get_settings()
        for device in settings.devices:
            self._configs[device.id] = device
        self._loaded = True
        logger.info("connection_pool_loaded", device_count=len(self._configs))

    def get(self, device_id: str) -> "BaseConnector":
        """
        Return (and lazily create) a connector for the given device_id.

        Raises:
            DeviceNotFoundError: if device_id is not in the inventory.
        """
        if not self._loaded:
            self.load()

        if device_id not in self._configs:
            raise DeviceNotFoundError(device_id)

        if device_id not in self._connectors:
            cfg = self._configs[device_id]
            self._connectors[device_id] = _make_connector(cfg)
            logger.debug("connector_created", device=device_id, transport=cfg.transport)

        return self._connectors[device_id]

    def list_devices(self) -> list[dict]:
        """Return device inventory metadata (no credentials)."""
        if not self._loaded:
            self.load()
        return [
            {"id": d.id, "hostname": d.hostname, "transport": d.transport, "tags": d.tags}
            for d in self._configs.values()
        ]

    async def close_all(self) -> None:
        """Gracefully close all open connections."""
        for connector in self._connectors.values():
            try:
                await connector.close()
            except Exception as exc:
                logger.warning("connector_close_error", error=str(exc))
        self._connectors.clear()
        logger.info("connection_pool_closed")


# Module-level singleton
_pool: ConnectionPool | None = None


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool()
    return _pool
