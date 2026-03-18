"""
NVE (Network Virtualization Edge) interface tools.

NVE is the VTEP (VXLAN Tunnel Endpoint) on Cisco NX-OS.
These tools give visibility into the local VTEP state.
"""

from __future__ import annotations

from typing import Any

from nxos_mcp.connectors.pool import get_pool
from nxos_mcp.tools.base import nxos_tool
from nxos_mcp.utils.formatters import clean_result


@nxos_tool(
    description=(
        "Get NVE (VTEP) interface summary including source interface, "
        "primary IP, state, and all VNI bindings for a device. "
        "Use this for a quick health check of the local VTEP."
    ),
    category="vxlan",
    tags=["nve", "vtep", "vxlan"],
)
async def get_nve_summary(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory (e.g. 'leaf-01').
    """
    connector = get_pool().get(device_id)
    results = await connector.send_commands(
        ["show nve interface", "show nve vni"],
        output_format="json",
    )
    return {
        "device_id": device_id,
        "nve_interface": clean_result(results[0]),
        "vni_bindings": clean_result(results[1]),
    }


@nxos_tool(
    description=(
        "List all remote NVE peers (VTEPs) known to a device and show their "
        "reachability state, uptime, and learned VNIs. "
        "Critical for diagnosing VXLAN tunnel issues."
    ),
    category="vxlan",
    tags=["nve", "peers", "vtep", "tunnel"],
)
async def get_nve_peers(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    result = await connector.send_command("show nve peers", output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show the NVE internal event history (last 50 events). "
        "Useful for diagnosing flapping tunnels or peer reachability issues."
    ),
    category="vxlan",
    tags=["nve", "events", "troubleshoot"],
)
async def get_nve_event_history(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    result = await connector.send_command("show nve internal event-history", output_format="text")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show the NVE peers detail including encapsulation type, "
        "bytes sent/received, and adjacency state."
    ),
    category="vxlan",
    tags=["nve", "peers", "statistics"],
)
async def get_nve_peers_detail(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    result = await connector.send_command("show nve peers detail", output_format="json")
    return clean_result(result)
