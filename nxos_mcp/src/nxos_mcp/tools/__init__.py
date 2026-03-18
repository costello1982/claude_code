"""
Tool registry and auto-discovery.

Every module inside nxos_mcp/tools/**/ that defines functions decorated
with @nxos_tool is automatically registered at server startup.
"""

from nxos_mcp.tools.base import nxos_tool, ToolRegistry, get_registry

__all__ = ["nxos_tool", "ToolRegistry", "get_registry"]
