"""
System tools: device inventory, version, resources, LLDP, logging.
"""

from __future__ import annotations

from typing import Any

from nxos_mcp.connectors.pool import get_pool
from nxos_mcp.tools.base import nxos_tool
from nxos_mcp.utils.formatters import clean_result


@nxos_tool(
    description=(
        "List all devices in the MCP server inventory with their hostname, "
        "transport type, and tags. Use this before calling any device-specific tool "
        "to discover valid device_id values."
    ),
    category="system",
    tags=["inventory", "devices"],
)
async def list_devices() -> dict[str, Any]:
    """No parameters required."""
    pool = get_pool()
    return {"devices": pool.list_devices()}


@nxos_tool(
    description=(
        "Show NX-OS version, platform model, uptime, and installed feature set. "
        "Returns software version, BIOS version, and kickstart image path."
    ),
    category="system",
    tags=["version", "inventory"],
)
async def get_device_version(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    result = await connector.send_command("show version", output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show system resource utilization: CPU usage (per-process and total), "
        "memory used/free, and load average. "
        "Essential for capacity planning and detecting resource exhaustion."
    ),
    category="system",
    tags=["resources", "cpu", "memory", "health"],
)
async def get_system_resources(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    results = await connector.send_commands(
        [
            "show system resources",
            "show processes memory sorted",
        ],
        output_format="json",
    )
    return {
        "device_id": device_id,
        "resources": clean_result(results[0]),
        "top_memory_processes": clean_result(results[1]),
    }


@nxos_tool(
    description=(
        "Show LLDP (Link Layer Discovery Protocol) neighbors — physical topology. "
        "Returns each neighbor's device ID, port, platform, and capabilities. "
        "Critical for verifying cabling and building topology maps."
    ),
    category="system",
    tags=["lldp", "cdp", "topology", "neighbors"],
)
async def get_lldp_neighbors(
    device_id: str,
    interface: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param interface: Specific interface to query (optional).
    """
    connector = get_pool().get(device_id)

    if interface:
        cmd = f"show lldp neighbors interface {interface} detail"
    else:
        cmd = "show lldp neighbors detail"

    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show the NX-OS running configuration for the entire device or a "
        "specific section (e.g. 'nve', 'bgp', 'evpn', 'interface nve1'). "
        "Use section to narrow output for large configs."
    ),
    category="system",
    tags=["config", "running-config"],
)
async def get_running_config(
    device_id: str,
    section: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param section: Configuration section keyword (e.g. 'nve', 'bgp', 'evpn').
    """
    connector = get_pool().get(device_id)

    if section:
        cmd = f"show running-config | section {section}"
    else:
        cmd = "show running-config"

    # Running config is always text
    result = await connector.send_command(cmd, output_format="text")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show recent syslog messages from the device. "
        "Filter by severity level or keyword to narrow output. "
        "Useful for diagnosing link flaps, BGP resets, or hardware errors."
    ),
    category="system",
    tags=["syslog", "logging", "events"],
)
async def get_syslog(
    device_id: str,
    last_n_lines: int = 50,
    filter_keyword: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param last_n_lines: Number of recent log lines to retrieve (default 50).
    :param filter_keyword: Optional keyword to filter log output.
    """
    connector = get_pool().get(device_id)

    cmd = f"show logging last {last_n_lines}"
    if filter_keyword:
        cmd += f" | grep {filter_keyword}"

    result = await connector.send_command(cmd, output_format="text")
    return clean_result(result)


@nxos_tool(
    description=(
        "Perform a connectivity health check on one or all devices. "
        "Returns reachability status and response time. "
        "Use this to quickly verify which devices the MCP server can reach."
    ),
    category="system",
    tags=["health", "connectivity", "ping"],
)
async def health_check(device_id: str | None = None) -> dict[str, Any]:
    """
    :param device_id: Device to check. If None, checks all devices in inventory.
    """
    import asyncio

    pool = get_pool()
    devices = pool.list_devices()

    if device_id:
        devices = [d for d in devices if d["id"] == device_id]

    async def check_one(dev: dict) -> dict[str, Any]:
        try:
            connector = pool.get(dev["id"])
            ok = await connector.health_check()
            return {"device_id": dev["id"], "hostname": dev["hostname"], "reachable": ok}
        except Exception as exc:
            return {"device_id": dev["id"], "hostname": dev["hostname"], "reachable": False, "error": str(exc)}

    results = await asyncio.gather(*[check_one(d) for d in devices])
    reachable_count = sum(1 for r in results if r["reachable"])

    return {
        "total": len(results),
        "reachable": reachable_count,
        "unreachable": len(results) - reachable_count,
        "devices": list(results),
    }
