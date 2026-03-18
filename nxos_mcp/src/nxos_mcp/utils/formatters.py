"""
Output formatting helpers.

Tools return Python dicts that the MCP server serialises to JSON for the LLM.
These helpers clean up connector output into a consistent shape.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from nxos_mcp.connectors.base import CommandResult


def clean_result(result: "CommandResult") -> dict[str, Any]:
    """
    Normalise a CommandResult into a clean dict for tool responses.

    Preference order:
      1. parsed_output  (structured JSON from NX-API or Genie)
      2. raw_output     (fallback plain text)
    """
    if not result.success:
        return {
            "device_id": result.device_id,
            "command": result.command,
            "error": result.error,
            "success": False,
        }

    output = result.parsed_output if result.parsed_output is not None else result.raw_output
    return {
        "device_id": result.device_id,
        "command": result.command,
        "output": output,
        "duration_ms": result.duration_ms,
        "success": True,
    }


def flatten_nxos_table(
    data: dict[str, Any],
    table_key: str,
    row_key: str,
) -> list[dict[str, Any]]:
    """
    NX-API JSON wraps tables as TABLE_xxx / ROW_xxx.
    When a table has one row it returns a dict instead of a list.
    This helper normalises both cases.

    Args:
        data:      The parsed_output dict from NX-API.
        table_key: e.g. 'TABLE_bgp_neighbor'
        row_key:   e.g. 'ROW_bgp_neighbor'
    """
    table = data.get(table_key, {})
    rows = table.get(row_key, [])
    if isinstance(rows, dict):
        return [rows]
    return rows


def format_uptime(seconds: int) -> str:
    """Convert seconds to human-readable uptime string."""
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def bytes_to_human(num_bytes: int) -> str:
    """Convert bytes to human-readable string (KB/MB/GB)."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024:
            return f"{num_bytes:.1f} {unit}"
        num_bytes //= 1024
    return f"{num_bytes:.1f} PB"
