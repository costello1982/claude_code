"""
Fabric-wide tools: MAC address tables, ARP/ND, vPC, interfaces, VRF.
"""

from __future__ import annotations

from typing import Any

from nxos_mcp.connectors.pool import get_pool
from nxos_mcp.tools.base import nxos_tool
from nxos_mcp.utils.formatters import clean_result


@nxos_tool(
    description=(
        "Show the MAC address table for a device. "
        "Optionally filter by VLAN, MAC address, or interface. "
        "In VXLAN fabrics, remote MACs show VTEP IP as the next-hop."
    ),
    category="fabric",
    tags=["mac", "l2", "forwarding"],
)
async def get_mac_address_table(
    device_id: str,
    vlan: int | None = None,
    mac_address: str | None = None,
    interface: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param vlan: Filter by VLAN ID.
    :param mac_address: Filter by MAC address (xxxx.xxxx.xxxx format).
    :param interface: Filter by interface name (e.g. 'Ethernet1/1').
    """
    connector = get_pool().get(device_id)

    cmd = "show mac address-table"
    if vlan:
        cmd += f" vlan {vlan}"
    if mac_address:
        cmd += f" address {mac_address}"
    if interface:
        cmd += f" interface {interface}"

    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show ARP table entries for a device or a specific VRF. "
        "Useful to correlate MAC/IP bindings seen in EVPN routes with local ARP state."
    ),
    category="fabric",
    tags=["arp", "l3", "host-tracking"],
)
async def get_arp_table(
    device_id: str,
    vrf: str | None = None,
    ip_address: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param vrf: VRF name to query (optional).
    :param ip_address: Filter by specific IP address.
    """
    connector = get_pool().get(device_id)

    cmd = "show ip arp"
    if vrf:
        cmd += f" vrf {vrf}"
    if ip_address:
        cmd += f" {ip_address}"

    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show IPv6 Neighbor Discovery table. "
        "Equivalent to ARP for IPv6 — correlates IPv6 addresses with MACs."
    ),
    category="fabric",
    tags=["nd", "ipv6", "l3"],
)
async def get_ipv6_nd_table(
    device_id: str,
    vrf: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param vrf: VRF name (optional).
    """
    connector = get_pool().get(device_id)
    cmd = "show ipv6 neighbor"
    if vrf:
        cmd += f" vrf {vrf}"
    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Show vPC (Virtual Port-Channel) status and consistency. "
        "vPC is used for dual-homed servers in VXLAN fabrics. "
        "Reports role (primary/secondary), keep-alive state, and peer-link status."
    ),
    category="fabric",
    tags=["vpc", "lag", "dual-homing", "ha"],
)
async def get_vpc_status(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    results = await connector.send_commands(
        [
            "show vpc",
            "show vpc consistency-parameters global",
            "show vpc brief",
        ],
        output_format="json",
    )
    return {
        "device_id": device_id,
        "vpc_status": clean_result(results[0]),
        "consistency": clean_result(results[1]),
        "brief": clean_result(results[2]),
    }


@nxos_tool(
    description=(
        "Show interface status for one or all interfaces on a device. "
        "Returns operational state, speed, duplex, VLAN mode, and description."
    ),
    category="fabric",
    tags=["interface", "port", "status"],
)
async def get_interface_status(
    device_id: str,
    interface: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param interface: Interface name to query (e.g. 'Ethernet1/1'). If None, returns all.
    """
    connector = get_pool().get(device_id)

    if interface:
        cmds = [f"show interface {interface}", f"show interface {interface} status"]
    else:
        cmds = ["show interface status", "show interface brief"]

    results = await connector.send_commands(cmds, output_format="json")
    return {
        "device_id": device_id,
        "interface": interface or "all",
        "detail": clean_result(results[0]),
        "brief": clean_result(results[1]),
    }


@nxos_tool(
    description=(
        "List all VRFs on a device with their associated interfaces, "
        "route distinguisher (RD), and route targets (RT import/export). "
        "Critical for verifying tenant VRF configuration in EVPN."
    ),
    category="fabric",
    tags=["vrf", "tenant", "l3vni", "rd", "rt"],
)
async def get_vrf_detail(
    device_id: str,
    vrf: str | None = None,
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param vrf: VRF name to query. If None, lists all VRFs.
    """
    connector = get_pool().get(device_id)

    if vrf:
        cmds = [f"show vrf {vrf} detail", f"show vrf {vrf} interface"]
    else:
        cmds = ["show vrf all detail", "show vrf"]

    results = await connector.send_commands(cmds, output_format="json")
    return {
        "device_id": device_id,
        "vrf": vrf or "all",
        "detail": clean_result(results[0]),
        "interfaces": clean_result(results[1]),
    }


@nxos_tool(
    description=(
        "Show IP routing table for a device/VRF. "
        "Supports filtering by prefix. In VXLAN, type-5 EVPN routes "
        "appear here as remote prefixes via the L3 VNI."
    ),
    category="fabric",
    tags=["routing", "rib", "ip", "forwarding"],
)
async def get_ip_route(
    device_id: str,
    prefix: str | None = None,
    vrf: str = "default",
) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param prefix: IP prefix to look up (e.g. '10.1.0.0/24').
    :param vrf: VRF name.
    """
    connector = get_pool().get(device_id)

    if vrf and vrf != "default":
        base = f"show ip route vrf {vrf}"
    else:
        base = "show ip route"

    cmd = f"{base} {prefix}" if prefix else base
    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)
