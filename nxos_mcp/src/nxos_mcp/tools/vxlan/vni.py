"""
VNI (VXLAN Network Identifier) tools.

Covers both L2 VNIs (bridging, mapped to a VLAN) and
L3 VNIs (routing, mapped to a VRF) in a VXLAN-EVPN fabric.
"""

from __future__ import annotations

from typing import Any

from nxos_mcp.connectors.pool import get_pool
from nxos_mcp.tools.base import nxos_tool
from nxos_mcp.utils.formatters import clean_result


@nxos_tool(
    description=(
        "List all VNIs on a device with their mode (L2/L3), "
        "associated VLAN or VRF, state, and multicast group / ingress replication mode. "
        "Optionally filter by a specific VNI number."
    ),
    category="vxlan",
    tags=["vni", "l2vni", "l3vni"],
)
async def get_vni_list(device_id: str, vni: int | None = None) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    :param vni: Optional VNI number to filter by (e.g. 10001).
    """
    connector = get_pool().get(device_id)

    if vni is not None:
        cmd = f"show nve vni {vni}"
    else:
        cmd = "show nve vni"

    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)


@nxos_tool(
    description=(
        "Get the L2 VNI to VLAN mapping table. "
        "Shows which VLANs are stretched across the VXLAN fabric "
        "and their associated VNI numbers."
    ),
    category="vxlan",
    tags=["vni", "l2vni", "vlan"],
)
async def get_l2_vni_vlan_mapping(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    results = await connector.send_commands(
        [
            "show vxlan",
            "show nve vni",
        ],
        output_format="json",
    )
    return {
        "device_id": device_id,
        "vxlan_info": clean_result(results[0]),
        "nve_vni": clean_result(results[1]),
    }


@nxos_tool(
    description=(
        "Get L3 VNI to VRF mapping — shows which VRFs have a L3 VNI assigned "
        "for inter-VRF routing across the VXLAN fabric."
    ),
    category="vxlan",
    tags=["vni", "l3vni", "vrf", "routing"],
)
async def get_l3_vni_vrf_mapping(device_id: str) -> dict[str, Any]:
    """
    :param device_id: Device ID from inventory.
    """
    connector = get_pool().get(device_id)
    results = await connector.send_commands(
        [
            "show vrf",
            "show nve vni",
        ],
        output_format="json",
    )

    # Filter only L3 VNIs from the NVE VNI table
    nve_data = results[1].parsed_output or {}
    l3_vnis: list[dict] = []

    table = nve_data.get("TABLE_nve_vni", {}).get("ROW_nve_vni", [])
    if isinstance(table, dict):
        table = [table]
    for row in table:
        if row.get("vni-type", "").upper() == "L3":
            l3_vnis.append(row)

    return {
        "device_id": device_id,
        "l3_vnis": l3_vnis,
        "vrf_table": clean_result(results[0]),
    }


@nxos_tool(
    description=(
        "Show VNI consistency check across multiple devices in the fabric. "
        "Compares VNI configurations between two devices to detect mismatches."
    ),
    category="vxlan",
    tags=["vni", "consistency", "troubleshoot"],
)
async def compare_vni_config(device_id_a: str, device_id_b: str) -> dict[str, Any]:
    """
    :param device_id_a: First device ID (e.g. 'leaf-01').
    :param device_id_b: Second device ID to compare against (e.g. 'leaf-02').
    """
    import asyncio

    pool = get_pool()
    conn_a = pool.get(device_id_a)
    conn_b = pool.get(device_id_b)

    results_a, results_b = await asyncio.gather(
        conn_a.send_command("show nve vni", output_format="json"),
        conn_b.send_command("show nve vni", output_format="json"),
    )

    def extract_vni_set(result: Any) -> set[int]:
        data = result.parsed_output or {}
        table = data.get("TABLE_nve_vni", {}).get("ROW_nve_vni", [])
        if isinstance(table, dict):
            table = [table]
        return {int(row["vni"]) for row in table if "vni" in row}

    vnis_a = extract_vni_set(results_a)
    vnis_b = extract_vni_set(results_b)

    return {
        "device_a": device_id_a,
        "device_b": device_id_b,
        "vnis_only_on_a": sorted(vnis_a - vnis_b),
        "vnis_only_on_b": sorted(vnis_b - vnis_a),
        "common_vnis_count": len(vnis_a & vnis_b),
        "consistent": vnis_a == vnis_b,
    }
