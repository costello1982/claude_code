"""
IP addressing utilities for VXLAN EVPN fabric automation.

Provides helpers to:
  - Allocate loopback IPs from a prefix pool
  - Validate unnumbered interface assignments
  - Generate VNI from VLAN ID
  - Check for IP conflicts across inventory
"""

from __future__ import annotations

from netaddr import IPAddress, IPNetwork
from typing import Generator


def loopback_pool(subnet: str) -> Generator[str, None, None]:
    """
    Yield usable host IPs from a subnet (skips network and broadcast).

    Example:
        list(loopback_pool("10.0.0.0/24"))[:4]
        -> ["10.0.0.1", "10.0.0.2", "10.0.0.3", "10.0.0.4"]
    """
    net = IPNetwork(subnet)
    for ip in net.iter_hosts():
        yield str(ip)


def vlan_to_l2vni(vlan_id: int, base: int = 10000) -> int:
    """Map VLAN ID to L2 VNI using base offset."""
    if not 1 <= vlan_id <= 4094:
        raise ValueError(f"Invalid VLAN ID: {vlan_id}")
    return base + vlan_id


def vni_to_vlan(vni: int, base: int = 10000) -> int:
    """Reverse map L2 VNI back to VLAN ID."""
    return vni - base


def validate_no_ip_overlap(prefixes: list[str]) -> list[tuple[str, str]]:
    """
    Check a list of subnets for overlaps.

    Returns a list of (prefix_a, prefix_b) tuples for any overlap found.
    """
    networks = [IPNetwork(p) for p in prefixes]
    overlaps = []
    for i, net_a in enumerate(networks):
        for net_b in networks[i + 1:]:
            if net_a.overlaps(net_b):
                overlaps.append((str(net_a), str(net_b)))
    return overlaps


def is_in_subnet(ip: str, subnet: str) -> bool:
    """Check if an IP belongs to a subnet."""
    return IPAddress(ip) in IPNetwork(subnet)


def next_available_ip(subnet: str, used: list[str]) -> str:
    """Return the first IP in subnet not in the used list."""
    used_set = set(used)
    for ip in IPNetwork(subnet).iter_hosts():
        if str(ip) not in used_set:
            return str(ip)
    raise RuntimeError(f"Subnet {subnet} is exhausted")


def summarize_loopbacks(ips: list[str]) -> str:
    """
    Given a list of /32 loopback IPs, return the minimal covering prefix.

    Useful for generating the BGP neighbor subnet statement.

    Example:
        summarize_loopbacks(["10.0.0.1", "10.0.0.2"])
        -> "10.0.0.0/24"
    """
    from netaddr import cidr_merge, IPAddress
    ip_networks = [IPNetwork(f"{ip}/32") for ip in ips]
    merged = cidr_merge(ip_networks)
    if len(merged) == 1:
        # If they all summarize to one prefix, return it
        return str(merged[0].supernet(24)[0]) if merged[0].prefixlen > 24 else str(merged[0])
    # Fall back to /24 supernet of the first IP
    return str(IPNetwork(f"{ips[0]}/24").network) + "/24"
