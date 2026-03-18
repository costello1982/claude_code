"""
EVPN (Ethernet VPN) control-plane tools.

EVPN is the BGP address family that carries MAC/IP routes (type-2),
IP prefix routes (type-5), multicast routes (type-6), and others
across a VXLAN fabric.
"""

from __future__ import annotations

from typing import Any

from nxos_mcp.connectors.pool import get_pool
from nxos_mcp.tools.base import nxos_tool
from nxos_mcp.utils.formatters import clean_result


@nxos_tool(
    description=(
        "Show the EVPN route table for a device, optionally filtered by "
        "route type (2=MAC/IP, 3=multicast, 5=IP prefix) and/or VNI. "
        "This is the primary tool for diagnosing EVPN control-plane issues."
    ),
    category="vxlan",
    tags=["evpn", "bgp", "routes", "control-plane"],
)
async def get_evpn_routes(
    device_id: str,
    route_type: int | None = None,
    vni: int | None = None,
    detail: bool = False,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param route_type: EVPN route type filter: 2 (MAC/IP), 3 (IMET), 5 (IP-prefix).
    :param vni: Filter by VNI number.
    :param detail: If True, return full route detail with attributes.
    """
    connector = get_pool().get(device_id)

    cmd_parts = ["show bgp l2vpn evpn"]
    if route_type is not None:
        cmd_parts.append(f"route-type {route_type}")
    if vni is not None:
        cmd_parts.append(f"vni {vni}")
    if detail:
        cmd_parts.append("detail")

    result = await connector.send_command(" ".join(cmd_parts), output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show EVPN MAC/IP (type-2) routes for a device. "
        "These routes advertise host MAC and IP addresses across the fabric. "
        "Filter by VLAN or specific MAC address."
    ),
    category="vxlan",
    tags=["evpn", "mac", "ip", "type2", "host-routes"],
)
async def get_evpn_mac_ip_routes(
    device_id: str,
    vlan: int | None = None,
    mac_address: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param vlan: VLAN ID to filter MAC/IP routes.
    :param mac_address: MAC address to look up (format: xxxx.xxxx.xxxx).
    """
    connector = get_pool().get(device_id)

    if mac_address:
        cmd = f"show bgp l2vpn evpn route-type 2 mac {mac_address}"
    elif vlan:
        cmd = f"show bgp l2vpn evpn route-type 2 vlan {vlan}"
    else:
        cmd = "show bgp l2vpn evpn route-type 2"

    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show EVPN IP prefix (type-5) routes — used for inter-VRF routing "
        "across the fabric. These carry subnet prefixes originated by leaf switches."
    ),
    category="vxlan",
    tags=["evpn", "type5", "ip-prefix", "inter-vrf", "routing"],
)
async def get_evpn_ip_prefix_routes(
    device_id: str,
    vrf: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param vrf: VRF name to filter (optional).
    """
    connector = get_pool().get(device_id)

    if vrf:
        cmd = f"show bgp l2vpn evpn route-type 5 vrf {vrf}"
    else:
        cmd = "show bgp l2vpn evpn route-type 5"

    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show EVPN BUM (Broadcast, Unknown unicast, Multicast) / IMET "
        "type-3 routes. These are used for flooding traffic across the fabric "
        "in ingress-replication or multicast mode."
    ),
    category="vxlan",
    tags=["evpn", "type3", "imet", "bum", "flooding"],
)
async def get_evpn_imet_routes(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    result = await connector.send_command("show bgp l2vpn evpn route-type 3", output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show EVPN Ethernet Segment (type-1 and type-4) routes. "
        "Used for multi-homing (ESI-LAG / vPC). "
        "Type-1 = Ethernet Auto-Discovery, Type-4 = Ethernet Segment."
    ),
    category="vxlan",
    tags=["evpn", "type1", "type4", "esi", "multihoming", "vpc"],
)
async def get_evpn_es_routes(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    results = await connector.send_commands(
        [
            "show bgp l2vpn evpn route-type 1",
            "show bgp l2vpn evpn route-type 4",
        ],
        output_format="json",
    )
    return {
        "device_id": device_id,
        "type1_auto_discovery": clean_result(results[0]),
        "type4_ethernet_segment": clean_result(results[1]),
    }


@nxos_tool(
    description=(
        "Show the full EVPN summary: number of route types, peers, and "
        "fabric health at a glance. Good starting point for any EVPN issue."
    ),
    category="vxlan",
    tags=["evpn", "summary", "health"],
)
async def get_evpn_summary(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    results = await connector.send_commands(
        [
            "show bgp l2vpn evpn summary",
            "show nve vni summary",
        ],
        output_format="json",
    )
    return {
        "device_id": device_id,
        "bgp_evpn_summary": clean_result(results[0]),
        "vni_summary": clean_result(results[1]),
    }
