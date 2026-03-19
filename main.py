#!/usr/bin/env python3
"""
Nornir VXLAN EVPN Generator – Main CLI

Usage examples:
  python main.py generate                      # Generate configs for all devices
  python main.py generate --role spine         # Only spines
  python main.py deploy --dry-run              # Diff without pushing
  python main.py deploy --role leaf            # Push leaf configs
  python main.py validate                      # Run all Nornir health checks
  python main.py pyats                         # Run full pyATS suite
  python main.py llm review spine01            # LLM config review
  python main.py llm troubleshoot              # Analyse last validation failures
  python main.py llm chat                      # Interactive assistant session
  python main.py llm add-vlan "Finance VLAN"   # Generate VLAN JSON via LLM
"""

from __future__ import annotations

import json
import os
import sys
import subprocess
from pathlib import Path

import click
from nornir import InitNornir
from nornir_utils.plugins.functions import print_result
from rich.console import Console
from rich.panel import Panel
from rich.tree import Tree

console = Console()

PROJECT_ROOT = Path(__file__).parent
NORNIR_CONFIG = PROJECT_ROOT / "config" / "nornir_config.yaml"
OUTPUT_DIR = PROJECT_ROOT / "output" / "configs"
PYATS_TESTBED = PROJECT_ROOT / "pyats_suite" / "testbed.yaml"
PYATS_JOB = PROJECT_ROOT / "pyats_suite" / "fabric_job.py"


def _init_nornir(workers: int = 10) -> "Nornir":
    return InitNornir(
        config_file=str(NORNIR_CONFIG),
        runner={"plugin": "threaded", "options": {"num_workers": workers}},
    )


@click.group()
@click.version_option(version="1.0.0", prog_name="nornir-vxlan-evpn")
def cli():
    """Nornir VXLAN EVPN Fabric Automation for Cisco NXOS."""
    console.print(Panel(
        "[bold cyan]VXLAN EVPN Fabric Automation[/bold cyan]\n"
        "Spine/Leaf/Border-Leaf/BGW  |  OSPF Unnumbered  |  BGP EVPN  |  VPC  |  DCI",
        border_style="cyan",
    ))


# ─────────────────────────────────────────────────────────────
# GENERATE
# ─────────────────────────────────────────────────────────────

@cli.command()
@click.option("--role", default=None, help="Filter by role (spine/leaf/border_leaf/border_gateway)")
@click.option("--host", default=None, help="Filter by single hostname")
@click.option("--workers", default=10, show_default=True, help="Nornir thread workers")
def generate(role, host, workers):
    """Generate Jinja2 configs for all (or filtered) devices."""
    from nornir_tasks.generate import generate_all_configs, generate_configs_by_role

    nr = _init_nornir(workers)

    if host:
        nr = nr.filter(name=host)
    elif role:
        nr = nr.filter(filter_func=lambda h: h.data.get("role") == role)

    console.rule("[bold]Config Generation[/bold]")
    configs = generate_all_configs(nr)
    console.print(
        f"\n[green]Generated {len(configs)} config(s)[/green] "
        f"→ {OUTPUT_DIR}/"
    )


# ─────────────────────────────────────────────────────────────
# DEPLOY
# ─────────────────────────────────────────────────────────────

@cli.command()
@click.option("--dry-run/--no-dry-run", default=True, show_default=True,
              help="Show diff only (no push)")
@click.option("--role", default=None, help="Deploy only this role")
@click.option("--host", default=None, help="Deploy single host")
@click.option("--no-checkpoint", is_flag=True, default=False,
              help="Skip pre-change checkpoint")
@click.option("--workers", default=5, show_default=True)
def deploy(dry_run, role, host, no_checkpoint, workers):
    """Push configs to devices via Scrapli SSH."""
    from nornir_tasks.deploy import deploy_all

    if dry_run:
        console.print("[yellow]DRY RUN mode – no changes will be pushed[/yellow]")
    else:
        console.print("[red bold]LIVE mode – configs WILL be pushed[/red bold]")
        if not click.confirm("Are you sure?"):
            console.print("Aborted.")
            return

    nr = _init_nornir(workers)
    if host:
        nr = nr.filter(name=host)

    deploy_all(
        nr,
        dry_run=dry_run,
        checkpoint=not no_checkpoint,
        role_filter=role,
    )


# ─────────────────────────────────────────────────────────────
# VALIDATE (Nornir)
# ─────────────────────────────────────────────────────────────

@cli.command()
@click.option("--role", default=None, help="Validate only this role")
@click.option("--check", default=None,
              type=click.Choice([
                  "ospf", "bgp", "nve", "vpc", "evpn", "all"
              ]),
              default="all", show_default=True,
              help="Which check to run")
@click.option("--workers", default=10, show_default=True)
@click.option("--output-json", is_flag=True, help="Dump results as JSON")
def validate(role, check, workers, output_json):
    """Run Nornir-based fabric health checks."""
    from nornir_tasks.validate_tasks import (
        run_full_validation,
        check_ospf_neighbors,
        check_bgp_summary,
        check_nve_peers,
        check_vpc_status,
        check_evpn_routes,
    )

    nr = _init_nornir(workers)
    if role:
        nr = nr.filter(filter_func=lambda h: h.data.get("role") == role)

    console.rule("[bold]Fabric Validation[/bold]")
    results = run_full_validation(nr)

    if output_json:
        out = [
            {
                "hostname": r.hostname,
                "check": r.check,
                "passed": r.passed,
                "details": r.details,
            }
            for r in results
        ]
        out_path = PROJECT_ROOT / "output" / "validation_results.json"
        out_path.parent.mkdir(exist_ok=True)
        out_path.write_text(json.dumps(out, indent=2))
        console.print(f"Results saved to {out_path}")

    failed = [r for r in results if not r.passed]
    sys.exit(1 if failed else 0)


# ─────────────────────────────────────────────────────────────
# PYATS
# ─────────────────────────────────────────────────────────────

@cli.command()
@click.option("--testbed", default=str(PYATS_TESTBED), show_default=True)
@click.option("--suite", default="all",
              type=click.Choice(["underlay", "overlay", "vxlan", "vpc", "all"]),
              show_default=True)
def pyats(testbed, suite):
    """Run pyATS/Genie test suites against the fabric."""
    console.rule("[bold]pyATS Fabric Validation[/bold]")

    if suite == "all":
        cmd = [
            "pyats", "run", "job", str(PYATS_JOB),
            "--testbed-file", testbed,
        ]
    else:
        test_map = {
            "underlay": "test_underlay.py",
            "overlay": "test_overlay.py",
            "vxlan": "test_vxlan.py",
            "vpc": "test_vpc.py",
        }
        script = PROJECT_ROOT / "pyats_suite" / "tests" / test_map[suite]
        cmd = [
            "pyats", "run", "script", str(script),
            "--testbed-file", testbed,
        ]

    console.print(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd)
    sys.exit(result.returncode)


# ─────────────────────────────────────────────────────────────
# LLM
# ─────────────────────────────────────────────────────────────

@cli.group()
def llm():
    """LLM-powered fabric assistant (via OpenWebUI)."""
    pass


@llm.command()
@click.argument("hostname")
def review(hostname):
    """Review a generated config with the LLM."""
    from llm.fabric_assistant import review_config
    from rich.markdown import Markdown

    cfg_path = OUTPUT_DIR / f"{hostname}.cfg"
    if not cfg_path.exists():
        console.print(f"[red]Config not found:[/red] {cfg_path}")
        console.print("Run 'generate' first.")
        sys.exit(1)

    config_text = cfg_path.read_text()
    console.rule(f"[bold]LLM Config Review – {hostname}[/bold]")
    result = review_config(config_text, hostname)
    console.print(Markdown(result))


@llm.command()
@click.option("--results-file", default="output/validation_results.json",
              show_default=True)
def troubleshoot(results_file):
    """Analyse validation failures using the LLM."""
    from llm.fabric_assistant import troubleshoot_failures
    from rich.markdown import Markdown

    results_path = PROJECT_ROOT / results_file
    if not results_path.exists():
        console.print(f"[red]No validation results at {results_path}[/red]")
        console.print("Run: python main.py validate --output-json")
        sys.exit(1)

    results = json.loads(results_path.read_text())
    console.rule("[bold]LLM Troubleshoot[/bold]")
    analysis = troubleshoot_failures(results)
    console.print(Markdown(analysis))


@llm.command()
def chat():
    """Interactive fabric assistant chat session."""
    from llm.fabric_assistant import interactive_session
    interactive_session()


@llm.command("add-vlan")
@click.argument("description")
@click.option("--output", default="data/vlans.json", show_default=True,
              help="JSON file to append the new VLAN to")
def add_vlan(description, output):
    """Generate a new VLAN JSON entry from a natural language description."""
    from llm.fabric_assistant import generate_vlan_json

    console.rule("[bold]LLM VLAN Generator[/bold]")
    console.print(f"Request: [italic]{description}[/italic]")

    new_vlan = generate_vlan_json(description)
    if not new_vlan:
        sys.exit(1)

    console.print_json(json.dumps(new_vlan, indent=2))

    out_path = PROJECT_ROOT / output
    with open(out_path) as f:
        data = json.load(f)

    # Check for VLAN ID conflict
    existing_ids = {v["id"] for v in data.get("vlans", [])}
    if new_vlan["id"] in existing_ids:
        console.print(
            f"[red]VLAN {new_vlan['id']} already exists![/red] "
            "Edit the JSON or choose a different VLAN ID."
        )
        sys.exit(1)

    data["vlans"].append(new_vlan)
    with open(out_path, "w") as f:
        json.dump(data, f, indent=2)

    console.print(
        f"[green]VLAN {new_vlan['id']} ({new_vlan['name']}) "
        f"added to {out_path}[/green]"
    )
    console.print(
        "Run [bold]python main.py generate[/bold] to regenerate configs."
    )


# ─────────────────────────────────────────────────────────────
# SHOW (inventory / topology summary)
# ─────────────────────────────────────────────────────────────

@cli.command()
@click.option("--role", default=None, help="Filter by role")
def show(role):
    """Display fabric inventory summary."""
    nr = _init_nornir()
    if role:
        nr = nr.filter(filter_func=lambda h: h.data.get("role") == role)

    tree = Tree("[bold cyan]Fabric Inventory[/bold cyan]")
    roles: dict[str, list] = {}

    for hostname, host in sorted(nr.inventory.hosts.items()):
        r = host.data.get("role", "unknown")
        roles.setdefault(r, []).append((hostname, host))

    role_icons = {
        "spine": "🔵",
        "leaf": "🟢",
        "border_leaf": "🟡",
        "border_gateway": "🔴",
    }

    for r in ["spine", "leaf", "border_leaf", "border_gateway"]:
        if r not in roles:
            continue
        icon = role_icons.get(r, "⚪")
        branch = tree.add(f"{icon} [bold]{r.upper()}[/bold]")
        for hostname, host in roles[r]:
            lo0 = host.data.get("loopback0_ip", "?")
            anycast = host.data.get("anycast_vtep_ip", "")
            vpc = f"  VPC-domain={host.data.get('vpc_domain','')}" if host.data.get("vpc_domain") else ""
            branch.add(
                f"[cyan]{hostname}[/cyan]  lo0={lo0}"
                + (f"  anycast={anycast}" if anycast else "")
                + vpc
            )

    console.print(tree)


if __name__ == "__main__":
    cli()
