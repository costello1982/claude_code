# Adding New Tools to the NX-OS MCP Server

This guide walks you through creating, registering, and testing a new tool
from scratch — in **under 5 minutes**.

---

## Why This Architecture?

| Benefit | Explanation |
|---|---|
| **Zero boilerplate** | The `@nxos_tool` decorator auto-generates the MCP JSON schema from your Python type hints. No manual schema writing. |
| **Auto-discovery** | Drop any `.py` file into `src/nxos_mcp/tools/<category>/` and restart. No registration step needed. |
| **Self-documenting** | Descriptions become the LLM's prompt. Good descriptions = better tool selection by the AI. |
| **Type-safe** | Pydantic validates inputs before your function runs. Malformed requests are rejected early. |
| **Testable** | Pure async functions are trivially mockable with `pytest-asyncio`. |

---

## Step-by-Step: Add a New Tool

### 1. Choose the right category

| Category | Use for |
|---|---|
| `vxlan/` | NVE, VNI, EVPN routes, peers, BUM flooding |
| `bgp/` | BGP neighbors, RIB, policy, event history |
| `fabric/` | MAC tables, ARP, vPC, interfaces, routing table |
| `system/` | Inventory, version, resources, LLDP, syslog |

Create a new sub-category if your tool doesn't fit:
```
src/nxos_mcp/tools/qos/qos.py        ← QoS tools
src/nxos_mcp/tools/acl/acl.py        ← ACL tools
src/nxos_mcp/tools/multicast/pim.py  ← PIM/multicast tools
```

### 2. Write the function

Open (or create) a `.py` file in the appropriate category folder:

```python
# src/nxos_mcp/tools/fabric/stp.py

from nxos_mcp.connectors.pool import get_pool
from nxos_mcp.tools.base import nxos_tool
from nxos_mcp.utils.formatters import clean_result

@nxos_tool(
    description=(
        "Show Spanning Tree Protocol (STP) status for a device. "
        "Returns the STP mode, root bridge, and port states per VLAN. "
        "Use this to verify STP is not blocking unexpected ports."
    ),
    category="fabric",
    tags=["stp", "spanning-tree", "l2"],
)
async def get_stp_status(
    device_id: str,
    vlan: int | None = None,
) -> dict:
    """
    :param device_id: Device ID from inventory.
    :param vlan: VLAN ID to query (optional, returns all VLANs if omitted).
    """
    connector = get_pool().get(device_id)
    cmd = f"show spanning-tree vlan {vlan}" if vlan else "show spanning-tree"
    result = await connector.send_command(cmd, output_format="json")
    return clean_result(result)
```

### 3. That's it. Restart the server.

```bash
nxos-mcp
# Output includes: tool_registered name=get_stp_status category=fabric
```

The tool is now visible to Claude and any LLM connected via MCP.

---

## Tool Decorator Reference

```python
@nxos_tool(
    description="...",   # Required. What the tool does — shown to the LLM.
    category="fabric",   # Grouping label. Used in docs and filtering.
    read_only=True,      # Default True. Set False for config-push tools.
    tags=["stp", "l2"],  # Optional labels for documentation generation.
    name="custom_name",  # Override the tool name (defaults to function name).
)
```

### Writing good descriptions

The description is the LLM's **only signal** for choosing whether to call
your tool. Write it like you're explaining it to a junior engineer:

❌ **Too vague:**
```python
description="Show STP."
```

✅ **Good:**
```python
description=(
    "Show Spanning Tree Protocol (STP) status for a device. "
    "Returns STP mode (RSTP/MST/PVST), root bridge election state, "
    "and port roles (Root/Designated/Blocking) per VLAN. "
    "Use this to diagnose L2 loops or unexpected port blocking."
)
```

### Parameter documentation

Parameters are auto-discovered from the function signature. Use
`:param name: description` in the docstring to add per-parameter help:

```python
async def get_stp_status(
    device_id: str,
    vlan: int | None = None,
) -> dict:
    """
    :param device_id: Device ID from inventory (e.g. 'leaf-01').
    :param vlan: VLAN ID to query. Omit for all VLANs.
    """
```

Parameters **without defaults** become required in the MCP schema.
Parameters **with defaults** become optional.

---

## Running Multiple Commands

Many show commands need to be combined for a complete picture.
Use `send_commands` for efficiency (single HTTP round-trip on NX-API):

```python
@nxos_tool(description="...", category="qos")
async def get_qos_summary(device_id: str) -> dict:
    connector = get_pool().get(device_id)
    results = await connector.send_commands(
        [
            "show policy-map interface summary",
            "show queueing interface",
        ],
        output_format="json",
    )
    return {
        "device_id": device_id,
        "policy_map": clean_result(results[0]),
        "queueing": clean_result(results[1]),
    }
```

---

## Multi-Device Tools

Query two devices in parallel using `asyncio.gather`:

```python
import asyncio

@nxos_tool(description="...", category="fabric")
async def compare_mac_tables(device_id_a: str, device_id_b: str) -> dict:
    pool = get_pool()
    conn_a = pool.get(device_id_a)
    conn_b = pool.get(device_id_b)

    result_a, result_b = await asyncio.gather(
        conn_a.send_command("show mac address-table", output_format="json"),
        conn_b.send_command("show mac address-table", output_format="json"),
    )
    # ... compare and return
```

---

## Write / Config-Push Tools

For tools that **change device configuration**, set `read_only=False`
and verify `enable_config_push` is set in settings.yaml:

```python
@nxos_tool(
    description="Shut down an interface on a device.",
    category="fabric",
    read_only=False,  # ← Mark as write operation
    tags=["config", "interface"],
)
async def shutdown_interface(device_id: str, interface: str) -> dict:
    from nxos_mcp.config import get_settings
    if not get_settings().features.enable_config_push:
        return {"error": "Config push is disabled. Set features.enable_config_push=true."}

    connector = get_pool().get(device_id)
    result = await connector.send_config([
        f"interface {interface}",
        "shutdown",
    ])
    return clean_result(result)
```

> ⚠️ **IMPORTANT:** Config push tools should be protected by additional
> RBAC controls in production. The `enable_config_push` flag is a
> safety interlock, not a security boundary.

---

## Testing Your Tool

Create a test file next to your module:

```python
# tests/test_tools/test_stp.py

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from nxos_mcp.connectors.base import CommandResult
from nxos_mcp.connectors.pool import ConnectionPool


@pytest.mark.asyncio
async def test_get_stp_status():
    mock_connector = AsyncMock()
    mock_connector.send_command.return_value = CommandResult(
        device_id="leaf-01",
        command="show spanning-tree",
        raw_output='{"stp": "active"}',
        parsed_output={"stp": "active"},
    )

    mock_pool = MagicMock(spec=ConnectionPool)
    mock_pool.get.return_value = mock_connector

    with patch("nxos_mcp.connectors.pool._pool", mock_pool):
        from nxos_mcp.tools.fabric.stp import get_stp_status
        result = await get_stp_status(device_id="leaf-01")

    assert result["success"] is True
    mock_connector.send_command.assert_called_once_with(
        "show spanning-tree", output_format="json"
    )
```

Run:
```bash
pytest tests/ -v
```

---

## Checklist for Production Tools

- [ ] Description explains **what** it does and **when to use it**
- [ ] All parameters documented with `:param name: desc`
- [ ] Required vs optional parameters correctly typed (use `| None = None` for optional)
- [ ] Returns a consistent `dict` shape (always include `device_id`, `success`)
- [ ] `read_only=False` set if the tool makes any configuration changes
- [ ] Unit test covering happy path and error case
- [ ] Tags added for documentation filtering
