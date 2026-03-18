# NX-OS MCP Server — Architecture Reference

## High-Level Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                        LLM Client Layer                             │
│   Claude Desktop │ Claude API │ Ollama (llama3.1, qwen2.5, etc.)   │
└───────────────────────────┬─────────────────────────────────────────┘
                            │ MCP Protocol (JSON-RPC 2.0 over stdio)
┌───────────────────────────▼─────────────────────────────────────────┐
│                    NX-OS MCP Server                                 │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │                    server.py (stdio transport)              │   │
│  │    initialize │ tools/list │ tools/call │ ping              │   │
│  └───────────────────────────┬─────────────────────────────────┘   │
│                              │                                      │
│  ┌───────────────────────────▼─────────────────────────────────┐   │
│  │               Tool Registry (auto-discovery)                │   │
│  │                                                             │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐  │   │
│  │  │  vxlan/      │  │  bgp/        │  │  fabric/         │  │   │
│  │  │  ├─ nve.py   │  │  └─ bgp.py   │  │  └─ fabric.py    │  │   │
│  │  │  ├─ vni.py   │  └──────────────┘  └──────────────────┘  │   │
│  │  │  └─ evpn.py  │  ┌──────────────┐  ┌──────────────────┐  │   │
│  │  └──────────────┘  │  system/     │  │  <your new cat>  │  │   │
│  │                    │  └─ system.py │  │  └─ mytool.py    │  │   │
│  │                    └──────────────┘  └──────────────────┘  │   │
│  └───────────────────────────┬─────────────────────────────────┘   │
│                              │                                      │
│  ┌───────────────────────────▼─────────────────────────────────┐   │
│  │               Connection Pool (singleton)                   │   │
│  │     Lazy-init one connector per device_id                   │   │
│  └──────┬──────────────────────────────────────┬───────────────┘   │
│         │                                      │                   │
│  ┌──────▼──────────┐                  ┌────────▼────────────────┐  │
│  │  NXAPIConnector │                  │  SSHConnector           │  │
│  │  (httpx async)  │                  │  (netmiko + threadpool) │  │
│  │  + retry/backoff│                  │  + Genie parsing        │  │
│  └──────┬──────────┘                  └────────┬────────────────┘  │
│         │                    ┌─────────────────┘                   │
│         │             ┌──────▼──────────────────┐                  │
│         │             │  PyATSConnector         │                  │
│         │             │  (optional, rich parsing│                  │
│         │             │   1000+ Genie parsers)  │                  │
│         │             └─────────────────────────┘                  │
└─────────┼───────────────────────────────────────────────────────────┘
          │
┌─────────▼───────────────────────────────────────────────────────────┐
│                       NX-OS Device Layer                            │
│                                                                     │
│   spine-01        spine-02        leaf-01        leaf-02           │
│   NX-API:443      NX-API:443      NX-API:443      SSH:22           │
│   (VXLAN BGP RR)  (VXLAN BGP RR)  (VTEP)          (VTEP)          │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Component Descriptions

### `server.py` — MCP Protocol Handler

Implements the MCP 2024-11-05 specification over stdio:
- **initialize**: Handshake, returns server capabilities
- **tools/list**: Returns all registered tools with their JSON schemas
- **tools/call**: Dispatches to the tool registry and returns results

Uses a simple `asyncio` readline loop for low overhead.

### `tools/base.py` — Decorator & Registry

The `@nxos_tool` decorator:
1. Inspects the function's type annotations with `inspect.signature()`
2. Generates a JSON Schema `properties` dict automatically
3. Registers the function in the `ToolRegistry` singleton
4. Wraps the function with structured logging

`discover_tools()` walks the `nxos_mcp.tools` package with `pkgutil.walk_packages`
and imports every module. Imports trigger decorator execution = registration.

### Connectors

| Connector | Transport | Best for |
|---|---|---|
| `NXAPIConnector` | HTTPS JSON-RPC | **Primary.** All modern NX-OS 9k. Structured JSON natively. |
| `SSHConnector` | SSH via Netmiko | Fallback. Older NX-OS, restricted management plane. |
| `PyATSConnector` | SSH via pyATS | Advanced. 1000+ Genie parsers, testbed-based inventory. |

All connectors implement `BaseConnector` — tools are transport-agnostic.

### Connection Pool

The `ConnectionPool` singleton:
- Reads device inventory from `settings.yaml` at startup
- Lazily creates one connector per `device_id` on first use
- Connectors are reused across tool calls (HTTP keepalive / SSH session reuse)
- `close_all()` is called on server shutdown

---

## Data Flow: A Single Tool Call

```
LLM                  MCP Server           ConnectionPool      NX-OS Switch
 │                       │                      │                   │
 │── tools/call ─────────▶                      │                   │
 │   {name: "get_nve_peers",                    │                   │
 │    args: {device_id: "leaf-01"}}             │                   │
 │                       │                      │                   │
 │                       │── get("leaf-01") ───▶│                   │
 │                       │◀─ NXAPIConnector ────│                   │
 │                       │                      │                   │
 │                       │── send_command("show nve peers") ────────▶
 │                       │                                          │
 │                       │◀─ JSON response ─────────────────────────│
 │                       │                      │                   │
 │                       │  clean_result()       │                   │
 │                       │  → {device_id, output, ...}              │
 │                       │                      │                   │
 │◀── {content: [...]} ──│                      │                   │
```

---

## Configuration Hierarchy

Settings are resolved in this order (highest priority first):

```
1. CLI flags         --log-level DEBUG
2. Environment vars  NXOS_MCP_LOG_LEVEL=DEBUG
3. .env file         NXOS_MCP_LOG_LEVEL=DEBUG
4. settings.yaml     server.log_level: DEBUG
5. Built-in defaults log_level = "INFO"
```

The `load_settings()` function in `config.py` handles the merge.
`${ENV_VAR}` placeholders in YAML are resolved automatically.

---

## Security Considerations

| Area | Mechanism |
|---|---|
| **No credentials in code** | All credentials via env vars or `.env` file |
| **Read-only by default** | Config push requires explicit `enable_config_push=true` |
| **Audit logging** | Every tool call logged to JSONL with tool name + arguments |
| **SSL verification** | NX-API SSL cert verification configurable per-device |
| **No secrets in logs** | Passwords never appear in structured logs |
| **Minimal surface** | stdio transport = no network listener, no HTTP server |

---

## pyATS Integration Benefits

When `pip install 'nxos-mcp[pyats]'` is installed and `enable_pyats=true`:

1. **1000+ Genie parsers** — structured output for virtually every NX-OS show command
2. **Unified testbed** — single YAML manages all devices across the network
3. **Diff & rollback** — compare config snapshots before/after changes
4. **Health check library** — `pyATS Health Check` framework integration
5. **YANG/MDT ready** — pyATS supports model-driven telemetry

The `PyATSConnector` wraps Genie in a thread-pool executor so it integrates
cleanly with the async MCP server event loop.
