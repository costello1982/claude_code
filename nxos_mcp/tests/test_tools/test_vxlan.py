"""
Unit tests for VXLAN/EVPN tools.

Uses respx to mock HTTP requests to NX-API — no real switches needed.
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from nxos_mcp.connectors.base import CommandResult
from nxos_mcp.connectors.pool import ConnectionPool
from nxos_mcp.tools.base import get_registry, discover_tools


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_registry():
    """Reset the tool registry between tests to avoid state bleed."""
    from nxos_mcp.tools import base as _base
    _base._registry = None
    yield
    _base._registry = None


@pytest.fixture
def mock_pool():
    """Return a ConnectionPool with a mock connector."""
    mock_connector = AsyncMock()
    mock_pool = MagicMock(spec=ConnectionPool)
    mock_pool.get.return_value = mock_connector
    mock_pool.list_devices.return_value = [
        {"id": "leaf-01", "hostname": "10.0.0.10", "transport": "nxapi", "tags": ["leaf"]},
        {"id": "leaf-02", "hostname": "10.0.0.11", "transport": "nxapi", "tags": ["leaf"]},
    ]
    return mock_pool, mock_connector


def make_result(device_id: str, command: str, parsed: dict) -> CommandResult:
    return CommandResult(
        device_id=device_id,
        command=command,
        raw_output=json.dumps(parsed),
        parsed_output=parsed,
    )


# ---------------------------------------------------------------------------
# Tool discovery tests
# ---------------------------------------------------------------------------


def test_discover_tools_registers_tools():
    """All @nxos_tool decorated tools should be discoverable."""
    discover_tools()
    registry = get_registry()
    assert len(registry) > 10, "Expected at least 10 tools to be registered"


def test_all_tools_have_descriptions():
    discover_tools()
    registry = get_registry()
    for tool in registry.all_tools():
        assert tool.description, f"Tool '{tool.name}' has no description"


def test_tool_mcp_schema():
    """Each tool should produce a valid MCP tool JSON."""
    discover_tools()
    registry = get_registry()
    for tool in registry.all_tools():
        schema = tool.to_mcp_tool()
        assert "name" in schema
        assert "description" in schema
        assert "inputSchema" in schema
        assert schema["inputSchema"]["type"] == "object"


# ---------------------------------------------------------------------------
# NVE tool tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_nve_peers(mock_pool):
    pool, connector = mock_pool
    connector.send_command.return_value = make_result(
        "leaf-01",
        "show nve peers",
        {"TABLE_nve_peers": {"ROW_nve_peers": [{"peer-ip": "10.0.255.2", "peer-state": "Up"}]}},
    )

    with patch("nxos_mcp.connectors.pool._pool", pool):
        from nxos_mcp.tools.vxlan.nve import get_nve_peers
        result = await get_nve_peers(device_id="leaf-01")

    assert result["success"] is True
    connector.send_command.assert_called_once_with("show nve peers", output_format="json")


@pytest.mark.asyncio
async def test_get_nve_summary_calls_two_commands(mock_pool):
    pool, connector = mock_pool
    connector.send_commands.return_value = [
        make_result("leaf-01", "show nve interface", {"interface": "nve1"}),
        make_result("leaf-01", "show nve vni", {"TABLE_nve_vni": {}}),
    ]

    with patch("nxos_mcp.connectors.pool._pool", pool):
        from nxos_mcp.tools.vxlan.nve import get_nve_summary
        result = await get_nve_summary(device_id="leaf-01")

    assert result["device_id"] == "leaf-01"
    assert "nve_interface" in result
    assert "vni_bindings" in result


# ---------------------------------------------------------------------------
# VNI comparison test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_compare_vni_config_detects_mismatch(mock_pool):
    pool, connector = mock_pool

    # Leaf-01 has VNI 10001, 10002; Leaf-02 has 10001, 10003
    def side_effect_a():
        return make_result("leaf-01", "show nve vni", {
            "TABLE_nve_vni": {"ROW_nve_vni": [{"vni": "10001"}, {"vni": "10002"}]}
        })

    def side_effect_b():
        return make_result("leaf-02", "show nve vni", {
            "TABLE_nve_vni": {"ROW_nve_vni": [{"vni": "10001"}, {"vni": "10003"}]}
        })

    connector_a = AsyncMock()
    connector_a.send_command.return_value = side_effect_a()
    connector_b = AsyncMock()
    connector_b.send_command.return_value = side_effect_b()

    mock_pool_obj = MagicMock(spec=ConnectionPool)
    mock_pool_obj.get.side_effect = lambda dev_id: connector_a if dev_id == "leaf-01" else connector_b

    with patch("nxos_mcp.connectors.pool._pool", mock_pool_obj):
        from nxos_mcp.tools.vxlan.vni import compare_vni_config
        result = await compare_vni_config(device_id_a="leaf-01", device_id_b="leaf-02")

    assert result["consistent"] is False
    assert 10002 in result["vnis_only_on_a"]
    assert 10003 in result["vnis_only_on_b"]


# ---------------------------------------------------------------------------
# System tools tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_devices(mock_pool):
    pool, _ = mock_pool
    with patch("nxos_mcp.connectors.pool._pool", pool):
        from nxos_mcp.tools.system.system import list_devices
        result = await list_devices()

    assert len(result["devices"]) == 2
    assert result["devices"][0]["id"] == "leaf-01"


@pytest.mark.asyncio
async def test_health_check_all_devices(mock_pool):
    pool, connector = mock_pool
    connector.health_check.return_value = True

    with patch("nxos_mcp.connectors.pool._pool", pool):
        from nxos_mcp.tools.system.system import health_check
        result = await health_check()

    assert result["reachable"] == 2
    assert result["unreachable"] == 0
