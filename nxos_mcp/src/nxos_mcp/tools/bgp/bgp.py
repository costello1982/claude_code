"""
BGP tools — underlay (IPv4 unicast) and overlay (L2VPN EVPN).

In a VXLAN-EVPN fabric:
  - Underlay BGP: IPv4 unicast for loopback reachability between VTEPs
  - Overlay BGP: L2VPN EVPN address-family for MAC/IP distribution
"""

from __future__ import annotations

from typing import Any

from nxos_mcp.connectors.pool import get_pool
from nxos_mcp.tools.base import nxos_tool
from nxos_mcp.utils.formatters import clean_result


@nxos_tool(
    description=(
        "Show BGP summary for a device. Returns all BGP neighbors, "
        "their state (Established/Idle/Active), uptime, prefixes sent/received. "
        "Covers all address families by default."
    ),
    category="bgp",
    tags=["bgp", "summary", "neighbors"],
)
async def get_bgp_summary(
    device_id: str,
    vrf: str = "default",
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param vrf: VRF name (default = global/default VRF).
    """
    connector = get_pool().get(device_id)
    cmds = [
        f"show bgp {vrf} summary" if vrf != "default" else "show bgp summary",
        "show bgp l2vpn evpn summary",
    ]
    results = await connector.send_commands(cmds, output_format="json")
    return {
        "device_id": device_id,
        "vrf": vrf,
        "ipv4_summary": clean_result(results[0]),
        "evpn_summary": clean_result(results[1]),
    }


@nxos_tool(
    description=(
        "Show detailed BGP neighbor information for a specific peer. "
        "Includes session state, hold/keepalive timers, capability negotiation, "
        "and per-AF prefix counts."
    ),
    category="bgp",
    tags=["bgp", "neighbor", "peer"],
)
async def get_bgp_neighbor(
    device_id: str,
    neighbor_ip: str,
    vrf: str = "default",
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param neighbor_ip: IP address of the BGP neighbor to inspect.
    :param vrf: VRF context (default = global).
    """
    connector = get_pool().get(device_id)
    if vrf != "default":
        cmd = f"show bgp vrf {vrf} neighbors {neighbor_ip}"
    else:
        cmd = f"show bgp neighbors {neighbor_ip}"
    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show BGP IPv4 unicast routes — the underlay routing table. "
        "In a VXLAN fabric this contains loopback /32 routes between spine/leaf. "
        "Optionally filter by prefix."
    ),
    category="bgp",
    tags=["bgp", "ipv4", "unicast", "underlay", "routes"],
)
async def get_bgp_ipv4_routes(
    device_id: str,
    prefix: str | None = None,
    vrf: str = "default",
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param prefix: Optional prefix to filter (e.g. '10.0.0.1/32').
    :param vrf: VRF context.
    """
    connector = get_pool().get(device_id)

    if vrf != "default":
        base = f"show bgp vrf {vrf} ipv4 unicast"
    else:
        base = "show bgp ipv4 unicast"

    cmd = f"{base} {prefix}" if prefix else base
    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show BGP event history — last 100 BGP events (session changes, "
        "policy updates, etc). Valuable for diagnosing BGP instability."
    ),
    category="bgp",
    tags=["bgp", "events", "troubleshoot"],
)
async def get_bgp_event_history(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    result = await connector.send_command(
        "show bgp event-history events", output_format="text"
    )
    return clean_result(result)


@nxos_tool(
    description=(
        "Show BGP policy / route-map configuration applied to a neighbor. "
        "Helps verify that the correct import/export policies are in place "
        "for EVPN route distribution."
    ),
    category="bgp",
    tags=["bgp", "policy", "route-map", "evpn"],
)
async def get_bgp_neighbor_policy(
    device_id: str,
    neighbor_ip: str,
    vrf: str = "default",
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param neighbor_ip: BGP neighbor IP address.
    :param vrf: VRF context.
    """
    connector = get_pool().get(device_id)
    if vrf != "default":
        cmd = f"show bgp vrf {vrf} neighbors {neighbor_ip} policy"
    else:
        cmd = f"show bgp neighbors {neighbor_ip} policy"
    result = await connector.send_command(cmd, output_format="text")
    return clean_result(result)
