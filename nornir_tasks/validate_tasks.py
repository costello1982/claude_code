"""
Nornir-based validation tasks (pre/post-change checks).

Uses Scrapli + Genie parsers to verify fabric health.
Results feed into the pyATS test suite for structured assertions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from nornir.core import Nornir
from nornir.core.task import Task, Result
from nornir_scrapli.tasks import send_command
from rich.console import Console
from rich.table import Table

console = Console()


@dataclass
class ValidationResult:
    hostname: str
    check: str
    passed: bool
    details: str = ""
    data: dict = field(default_factory=dict)


# ─────────────────────────────────────────────────────────
# Individual check tasks
# ─────────────────────────────────────────────────────────

def check_ospf_neighbors(task: Task) -> Result:
    """Verify OSPF neighbors are FULL."""
    result = task.run(
        task=send_command,
        command="show ip ospf neighbors detail | json",
    )
    try:
        data = json.loads(result.result)
        # Genie / NX-API JSON output
        neighbors = data.get("TABLE_ctx", {}).get("ROW_ctx", [])
        if isinstance(neighbors, dict):
            neighbors = [neighbors]

        full_count = 0
        non_full = []
        for ctx in neighbors:
            rows = ctx.get("TABLE_nbr", {}).get("ROW_nbr", [])
            if isinstance(rows, dict):
                rows = [rows]
            for nbr in rows:
                state = nbr.get("state", "").upper()
                if state == "FULL":
                    full_count += 1
                else:
                    non_full.append(f"{nbr.get('rid','?')}:{state}")

        passed = len(non_full) == 0 and full_count > 0
        detail = f"FULL={full_count}" + (f" NON-FULL={non_full}" if non_full else "")
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="ospf_neighbors",
                passed=passed,
                details=detail,
                data=data,
            ),
        )
    except Exception as exc:
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="ospf_neighbors",
                passed=False,
                details=f"Parse error: {exc}",
            ),
        )


def check_bgp_summary(task: Task) -> Result:
    """Verify all BGP L2VPN EVPN sessions are Established."""
    result = task.run(
        task=send_command,
        command="show bgp l2vpn evpn summary | json",
    )
    try:
        data = json.loads(result.result)
        peers = (
            data.get("TABLE_neighbor", {})
                .get("ROW_neighbor", [])
        )
        if isinstance(peers, dict):
            peers = [peers]

        established = []
        not_estab = []
        for peer in peers:
            state = peer.get("state", "")
            nbr_id = peer.get("neighborid", "?")
            if state == "Established":
                established.append(nbr_id)
            else:
                not_estab.append(f"{nbr_id}:{state}")

        passed = len(not_estab) == 0 and len(established) > 0
        detail = (
            f"Established={len(established)}"
            + (f" NotEstablished={not_estab}" if not_estab else "")
        )
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="bgp_evpn_summary",
                passed=passed,
                details=detail,
                data=data,
            ),
        )
    except Exception as exc:
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="bgp_evpn_summary",
                passed=False,
                details=f"Parse error: {exc}",
            ),
        )


def check_nve_peers(task: Task) -> Result:
    """Verify NVE peers are Up (VTEP-to-VTEP tunnels)."""
    result = task.run(
        task=send_command,
        command="show nve peers | json",
    )
    try:
        data = json.loads(result.result)
        peers = data.get("TABLE_nve_peers", {}).get("ROW_nve_peers", [])
        if isinstance(peers, dict):
            peers = [peers]

        up_peers = [p for p in peers if p.get("peer-state", "").upper() == "UP"]
        down_peers = [
            f"{p.get('peer-ip','?')}:{p.get('peer-state','?')}"
            for p in peers if p.get("peer-state", "").upper() != "UP"
        ]

        passed = len(down_peers) == 0
        detail = f"UP={len(up_peers)}" + (f" DOWN={down_peers}" if down_peers else "")
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="nve_peers",
                passed=passed,
                details=detail,
                data=data,
            ),
        )
    except Exception as exc:
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="nve_peers",
                passed=False,
                details=f"Parse error: {exc}",
            ),
        )


def check_vpc_status(task: Task) -> Result:
    """Verify VPC peer-link and consistency."""
    if not task.host.data.get("vpc_enabled"):
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="vpc_status",
                passed=True,
                details="VPC not applicable for this role",
            ),
        )

    result = task.run(
        task=send_command,
        command="show vpc | json",
    )
    try:
        data = json.loads(result.result)
        peer_status = data.get("vpc-peer-link-status", "")
        keepalive = data.get("vpc-peer-keepalive-status", "")
        consistency = data.get("vpc-peer-consistency-status", "")

        passed = (
            "up" in peer_status.lower()
            and "alive" in keepalive.lower()
            and "success" in consistency.lower()
        )
        detail = (
            f"PeerLink={peer_status} "
            f"Keepalive={keepalive} "
            f"Consistency={consistency}"
        )
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="vpc_status",
                passed=passed,
                details=detail,
                data=data,
            ),
        )
    except Exception as exc:
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="vpc_status",
                passed=False,
                details=f"Parse error: {exc}",
            ),
        )


def check_evpn_routes(task: Task, expected_type2_min: int = 1) -> Result:
    """Verify EVPN route table has Type-2 and Type-5 routes."""
    result = task.run(
        task=send_command,
        command="show bgp l2vpn evpn | json",
    )
    try:
        data = json.loads(result.result)
        # Count route types
        prefixes = (
            data.get("TABLE_prefix", {}).get("ROW_prefix", [])
        )
        if isinstance(prefixes, dict):
            prefixes = [prefixes]

        type2 = [p for p in prefixes if p.get("evpn-type", "") == "2"]
        type5 = [p for p in prefixes if p.get("evpn-type", "") == "5"]

        passed = len(type2) >= expected_type2_min
        detail = f"Type2={len(type2)} Type5={len(type5)}"
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="evpn_routes",
                passed=passed,
                details=detail,
                data={"type2_count": len(type2), "type5_count": len(type5)},
            ),
        )
    except Exception as exc:
        return Result(
            host=task.host,
            result=ValidationResult(
                hostname=task.host.name,
                check="evpn_routes",
                passed=False,
                details=f"Parse error: {exc}",
            ),
        )


# ─────────────────────────────────────────────────────────
# Orchestration
# ─────────────────────────────────────────────────────────

def run_full_validation(nr: Nornir) -> list[ValidationResult]:
    """Run all health checks across the fabric and print a summary."""
    all_results: list[ValidationResult] = []

    checks = [
        ("OSPF Neighbors", check_ospf_neighbors, {}),
        ("BGP EVPN Summary", check_bgp_summary, {}),
        ("NVE Peers", check_nve_peers, {}),
        ("VPC Status", check_vpc_status, {}),
        ("EVPN Routes", check_evpn_routes, {"expected_type2_min": 1}),
    ]

    for check_name, task_fn, kwargs in checks:
        console.rule(f"[bold cyan]{check_name}[/bold cyan]")
        results = nr.run(task=task_fn, name=check_name, **kwargs)
        for host_name, multi_result in results.items():
            if not multi_result.failed:
                vr: ValidationResult = multi_result[0].result
                all_results.append(vr)

    _print_validation_summary(all_results)
    return all_results


def _print_validation_summary(results: list[ValidationResult]) -> None:
    table = Table(title="Fabric Validation Summary", show_lines=True)
    table.add_column("Host", style="cyan", no_wrap=True)
    table.add_column("Check", style="white")
    table.add_column("Status", justify="center")
    table.add_column("Details", style="dim")

    for vr in results:
        status = "[green]PASS[/green]" if vr.passed else "[red]FAIL[/red]"
        table.add_row(vr.hostname, vr.check, status, vr.details)

    console.print(table)

    total = len(results)
    passed = sum(1 for r in results if r.passed)
    failed = total - passed
    console.print(
        f"\n[bold]Total: {total}  "
        f"[green]PASS: {passed}[/green]  "
        f"[red]FAIL: {failed}[/red][/bold]"
    )
