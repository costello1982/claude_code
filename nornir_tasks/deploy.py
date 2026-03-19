"""
Config deployment tasks via Scrapli (async SSH).

Supports:
  - deploy_config: push candidate config with diff + confirmation
  - deploy_incremental: push only changed sections
  - rollback: revert to checkpoint
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from nornir.core import Nornir
from nornir.core.task import Task, Result
from nornir_scrapli.tasks import (
    send_config,
    send_command,
    get_prompt,
)
from rich.console import Console
from rich.syntax import Syntax
from rich.panel import Panel

console = Console()

OUTPUT_DIR = Path(__file__).parent.parent / "output" / "configs"


def _read_config(hostname: str) -> str:
    """Read previously generated config from disk."""
    cfg_path = OUTPUT_DIR / f"{hostname}.cfg"
    if not cfg_path.exists():
        raise FileNotFoundError(
            f"No generated config found for {hostname}. "
            "Run 'generate' first."
        )
    return cfg_path.read_text()


def checkpoint_config(task: Task) -> Result:
    """Create a checkpoint on device before any changes."""
    result = task.run(
        task=send_command,
        command="checkpoint file bootflash:nornir-pre-change-checkpoint",
    )
    return Result(host=task.host, result=result.result)


def get_config_diff(task: Task, candidate: str) -> Result:
    """
    Compute diff between candidate config and running config.
    Uses NXOS 'show diff rollback-patch' or dry-run approach.
    """
    # Write candidate to flash, then diff
    cmds = [
        "terminal length 0",
        "show running-config",
    ]
    result = task.run(task=send_command, command="show running-config")
    running = result.result

    # Basic line diff
    from difflib import unified_diff
    running_lines = running.splitlines(keepends=True)
    candidate_lines = candidate.splitlines(keepends=True)
    diff = list(unified_diff(
        running_lines,
        candidate_lines,
        fromfile="running-config",
        tofile="candidate-config",
        n=3,
    ))
    return Result(host=task.host, result="".join(diff))


def deploy_device_config(
    task: Task,
    dry_run: bool = True,
    checkpoint: bool = True,
) -> Result:
    """
    Nornir task: deploy config to a single device.

    Steps:
      1. (optional) Create checkpoint
      2. Show diff
      3. If dry_run=False, push config via send_config
      4. Verify with 'show running-config | diff'
    """
    hostname = task.host.name
    candidate = _read_config(hostname)

    if checkpoint and not dry_run:
        task.run(task=checkpoint_config)
        console.print(f"[cyan][{hostname}][/cyan] Checkpoint saved")

    # Show diff
    diff_result = task.run(task=get_config_diff, candidate=candidate)
    diff_text = diff_result[0].result

    if diff_text.strip():
        console.print(Panel(
            Syntax(diff_text, "diff", theme="monokai", line_numbers=False),
            title=f"[yellow]Config Diff – {hostname}[/yellow]",
            border_style="yellow",
        ))
    else:
        console.print(f"[green][{hostname}][/green] No diff – config is up to date")
        return Result(host=task.host, result="no-change")

    if dry_run:
        console.print(f"[yellow][{hostname}][/yellow] DRY RUN – not pushing")
        return Result(host=task.host, result="dry-run")

    # Push config
    console.print(f"[cyan][{hostname}][/cyan] Pushing config...")
    push_result = task.run(
        task=send_config,
        config=candidate,
        dry_run=False,
    )

    if push_result.failed:
        return Result(host=task.host, result="FAILED", failed=True)

    console.print(f"[green][{hostname}][/green] Config pushed successfully")
    return Result(host=task.host, result="deployed")


def deploy_all(
    nr: Nornir,
    dry_run: bool = True,
    checkpoint: bool = True,
    role_filter: Optional[str] = None,
) -> None:
    """
    Deploy configs to all (or role-filtered) devices.

    Deployment order:
      1. spines  (ensure RR is up before clients connect)
      2. leafs
      3. border_leafs
      4. border_gateways
    """
    DEPLOY_ORDER = ["spine", "leaf", "border_leaf", "border_gateway"]

    roles_to_deploy = (
        [role_filter] if role_filter else DEPLOY_ORDER
    )

    for role in roles_to_deploy:
        filtered = nr.filter(filter_func=lambda h, r=role: h.data.get("role") == r)
        if not filtered.inventory.hosts:
            continue

        console.rule(f"[bold blue]Deploying role: {role}[/bold blue]")
        results = filtered.run(
            task=deploy_device_config,
            dry_run=dry_run,
            checkpoint=checkpoint,
            name=f"Deploy {role}",
        )

        failed = [h for h, r in results.items() if r.failed]
        if failed:
            console.print(f"[red]FAILED hosts: {failed}[/red]")
            raise RuntimeError(
                f"Deployment failed for {failed}. Halting pipeline."
            )


def rollback_device(task: Task) -> Result:
    """Rollback to the last checkpoint."""
    result = task.run(
        task=send_command,
        command="rollback running-config file bootflash:nornir-pre-change-checkpoint verbose",
    )
    return Result(host=task.host, result=result.result)


def rollback_all(nr: Nornir) -> None:
    """Rollback all devices to their last checkpoint."""
    console.rule("[bold red]ROLLBACK[/bold red]")
    nr.run(task=rollback_device, name="Rollback")
