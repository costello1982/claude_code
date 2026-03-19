"""
Config generation tasks using Nornir + Jinja2.

Renders full_config.j2 for each device, enriching the host context
with fabric-wide data (VLANs, VRFs, VPC domains) from JSON files.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from nornir.core import Nornir
from nornir.core.task import Task, Result
from nornir_jinja2.plugins.tasks import template_file
from nornir_utils.plugins.tasks.files import write_file
from rich.console import Console
from rich.table import Table

console = Console()

DATA_DIR = Path(__file__).parent.parent / "data"
OUTPUT_DIR = Path(__file__).parent.parent / "output" / "configs"
TEMPLATE_DIR = Path(__file__).parent.parent / "templates"


def _load_fabric_data() -> dict[str, Any]:
    """Load all JSON data files into a single context dict."""
    with open(DATA_DIR / "vlans.json") as f:
        vlan_data = json.load(f)
    with open(DATA_DIR / "fabric_params.json") as f:
        fabric = json.load(f)
    with open(DATA_DIR / "vpc_domains.json") as f:
        vpc = json.load(f)

    return {
        "vlans": vlan_data["vlans"],
        "vrfs": vlan_data["vrfs"],
        "vpc_domains": vpc["vpc_domains"],
        "fabric": fabric["fabric"],
    }


def render_device_config(task: Task, fabric_data: dict[str, Any]) -> Result:
    """
    Nornir task: render Jinja2 full_config.j2 for a single device.

    Extra vars injected into template context:
      - vlans, vrfs, vpc_domains, fabric  (from JSON data files)
      - inventory_hostname                (the host's name in Nornir)
    """
    extra_vars = {
        **fabric_data,
        "inventory_hostname": task.host.name,
    }

    result = task.run(
        task=template_file,
        template="nxos/full_config.j2",
        path=str(TEMPLATE_DIR),
        **extra_vars,
    )

    rendered_config: str = result.result

    # Write to output/configs/<hostname>.cfg
    output_path = OUTPUT_DIR / f"{task.host.name}.cfg"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    task.run(
        task=write_file,
        filename=str(output_path),
        content=rendered_config,
    )

    return Result(host=task.host, result=rendered_config)


def generate_all_configs(nr: Nornir, dry_run: bool = False) -> dict[str, str]:
    """
    Generate configs for ALL devices in the fabric.

    Returns a dict {hostname: rendered_config}.
    Prints a Rich summary table.
    """
    fabric_data = _load_fabric_data()

    results = nr.run(
        task=render_device_config,
        fabric_data=fabric_data,
        name="Generate NXOS Config",
    )

    table = Table(title="Config Generation Results")
    table.add_column("Host", style="cyan")
    table.add_column("Role", style="magenta")
    table.add_column("Status", style="green")
    table.add_column("Lines", justify="right")

    configs: dict[str, str] = {}
    for host_name, multi_result in results.items():
        host = nr.inventory.hosts[host_name]
        role = host.data.get("role", "unknown")

        if multi_result.failed:
            status = "[red]FAILED[/red]"
            lines = "-"
        else:
            # First sub-result is template_file, get its rendered content
            cfg = multi_result[0].result
            configs[host_name] = cfg
            lines = str(len(cfg.splitlines()))
            status = "[green]OK[/green]"

        table.add_row(host_name, role, status, lines)

    console.print(table)
    return configs


def generate_configs_by_role(nr: Nornir, role: str) -> dict[str, str]:
    """Generate configs for devices matching a specific role."""
    filtered = nr.filter(filter_func=lambda h: h.data.get("role") == role)
    return generate_all_configs(filtered)
