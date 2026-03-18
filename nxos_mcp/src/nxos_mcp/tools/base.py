"""
Tool decorator and registry.

---------------------------------------------------------------------------
HOW IT WORKS
---------------------------------------------------------------------------
1. Any async function decorated with @nxos_tool becomes an MCP tool.
2. The decorator reads the function's signature (via Python's `inspect`
   module) to auto-generate the MCP InputSchema — you never write JSON
   schemas by hand.
3. On server startup, `discover_tools()` walks every sub-package under
   `nxos_mcp/tools/` and imports all modules, triggering registration.
4. The MCP server iterates `registry.all_tools()` to expose them.
---------------------------------------------------------------------------

ADDING A NEW TOOL (TL;DR):
  1. Create or open any .py file under nxos_mcp/tools/<category>/
  2. Write an async function, add @nxos_tool(description="…")
  3. Restart the server — it is automatically discovered.

See docs/ADDING_TOOLS.md for the full guide.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from functools import wraps
from typing import Any

from nxos_mcp.logging_setup import get_logger

logger = get_logger(__name__)

# Type alias for tool handler functions
ToolHandler = Callable[..., Coroutine[Any, Any, Any]]


@dataclass
class ToolDefinition:
    """
    Metadata + handler for a single MCP tool.

    Attributes:
        name:         The MCP tool name (snake_case).
        description:  Human-readable description shown to the LLM.
        handler:      The async function that implements the tool.
        parameters:   JSON Schema dict for the tool's input parameters.
        category:     Grouping label (vxlan, bgp, system, …).
        read_only:    True = only runs show commands (safe to auto-approve).
        tags:         Extra labels for filtering / documentation.
    """

    name: str
    description: str
    handler: ToolHandler
    parameters: dict[str, Any]
    category: str = "general"
    read_only: bool = True
    tags: list[str] = field(default_factory=list)

    def to_mcp_tool(self) -> dict[str, Any]:
        """Serialise to the MCP Tool JSON structure."""
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": {
                "type": "object",
                "properties": self.parameters,
                "required": _required_params(self.parameters),
            },
        }


def _python_type_to_json_schema(annotation: Any) -> dict[str, Any]:
    """Convert a Python type annotation to a JSON Schema fragment."""
    import types

    origin = getattr(annotation, "__origin__", None)

    # Handle Optional[X] / X | None
    if origin is types.UnionType or origin is getattr(__builtins__, "Union", None):
        args = [a for a in annotation.__args__ if a is not type(None)]
        if args:
            return _python_type_to_json_schema(args[0])
        return {"type": "string"}

    type_map: dict[Any, dict[str, Any]] = {
        str: {"type": "string"},
        int: {"type": "integer"},
        float: {"type": "number"},
        bool: {"type": "boolean"},
        list: {"type": "array", "items": {}},
        dict: {"type": "object"},
    }
    return type_map.get(annotation, {"type": "string"})


def _build_parameters_schema(func: Callable) -> dict[str, Any]:
    """
    Inspect a function's signature and build a JSON Schema properties dict.

    Parameters that have defaults become optional; those without are required.
    Docstring lines starting with ':param name:' are used as descriptions.
    """
    sig = inspect.signature(func)
    doc = inspect.getdoc(func) or ""

    # Parse ':param name: description' from docstring
    param_docs: dict[str, str] = {}
    for line in doc.splitlines():
        line = line.strip()
        if line.startswith(":param "):
            rest = line[len(":param ") :]
            if ":" in rest:
                pname, pdesc = rest.split(":", 1)
                param_docs[pname.strip()] = pdesc.strip()

    properties: dict[str, Any] = {}
    for pname, param in sig.parameters.items():
        if pname in ("self", "cls"):
            continue

        schema: dict[str, Any] = {}
        if param.annotation is not inspect.Parameter.empty:
            schema = _python_type_to_json_schema(param.annotation)

        if pname in param_docs:
            schema["description"] = param_docs[pname]

        if param.default is not inspect.Parameter.empty and param.default is not None:
            schema["default"] = param.default

        properties[pname] = schema

    return properties


def _required_params(properties: dict[str, Any]) -> list[str]:
    """Return parameter names that have no 'default' key in their schema."""
    return [k for k, v in properties.items() if "default" not in v]


def nxos_tool(
    description: str,
    category: str = "general",
    read_only: bool = True,
    tags: list[str] | None = None,
    name: str | None = None,
) -> Callable[[ToolHandler], ToolHandler]:
    """
    Decorator that registers an async function as an MCP tool.

    Args:
        description:  What this tool does (shown to the LLM).
        category:     Logical grouping (vxlan, bgp, system, fabric, …).
        read_only:    True if the tool only reads from devices (show cmds).
                      Set False for any config-push tools.
        tags:         Optional list of labels for documentation / filtering.
        name:         Override the tool name (defaults to function name).

    Example::

        @nxos_tool(
            description="Return the VNI summary for a device.",
            category="vxlan",
        )
        async def get_vni_summary(device_id: str, vni: int | None = None) -> dict:
            ...
    """

    def decorator(func: ToolHandler) -> ToolHandler:
        tool_name = name or func.__name__
        params_schema = _build_parameters_schema(func)

        tool_def = ToolDefinition(
            name=tool_name,
            description=description,
            handler=func,
            parameters=params_schema,
            category=category,
            read_only=read_only,
            tags=tags or [],
        )

        get_registry().register(tool_def)

        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            return await func(*args, **kwargs)

        return wrapper

    return decorator


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class ToolRegistry:
    """Thread-safe in-memory registry of all registered MCP tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        if tool.name in self._tools:
            logger.warning("tool_already_registered", name=tool.name, overwriting=True)
        self._tools[tool.name] = tool
        logger.debug("tool_registered", name=tool.name, category=tool.category)

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def all_tools(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def by_category(self, category: str) -> list[ToolDefinition]:
        return [t for t in self._tools.values() if t.category == category]

    def summary(self) -> list[dict[str, Any]]:
        return [
            {"name": t.name, "category": t.category, "description": t.description, "read_only": t.read_only}
            for t in sorted(self._tools.values(), key=lambda t: (t.category, t.name))
        ]

    def __len__(self) -> int:
        return len(self._tools)


# Module-level singleton
_registry: ToolRegistry | None = None


def get_registry() -> ToolRegistry:
    global _registry
    if _registry is None:
        _registry = ToolRegistry()
    return _registry


# ---------------------------------------------------------------------------
# Auto-discovery
# ---------------------------------------------------------------------------


def discover_tools(package: str = "nxos_mcp.tools") -> None:
    """
    Walk all sub-packages of `package` and import every module.

    Importing a module that contains @nxos_tool-decorated functions triggers
    their registration automatically.

    Args:
        package: The Python package path to scan (default: nxos_mcp.tools).
    """
    import importlib.util
    import sys

    pkg = importlib.import_module(package)
    pkg_path = getattr(pkg, "__path__", [])

    for _finder, module_name, _is_pkg in pkgutil.walk_packages(
        path=pkg_path,
        prefix=package + ".",
        onerror=lambda name: logger.error("tool_discovery_error", module=name),
    ):
        if module_name == f"{package}.base":
            continue  # Skip the base module itself
        try:
            importlib.import_module(module_name)
            logger.debug("tool_module_imported", module=module_name)
        except ImportError as exc:
            logger.warning("tool_module_import_failed", module=module_name, error=str(exc))

    logger.info("tool_discovery_complete", total=len(get_registry()))
