# NX-OS MCP Server

> **Enterprise-grade Model Context Protocol (MCP) server for Cisco NX-OS**
> Focused on VXLAN-EVPN fabric operations, designed for production use.

Connect Claude, Ollama, or any MCP-compatible LLM directly to your Cisco
NX-OS switches. Ask questions in plain English and get structured, real-time
answers from your live network.

---

## What Is MCP?

Model Context Protocol (MCP) is an open standard by Anthropic that lets LLMs
call external tools in a structured, safe, and auditable way. Instead of
copy-pasting `show` command output into a chat, the AI queries your network
**directly** and reasons over live data.

```
You: "Is leaf-01 healthy? Do all its NVE peers show up?"
Claude: [calls health_check] [calls get_nve_peers] [calls get_evpn_summary]
        "leaf-01 is healthy. NVE interface nve1 is Up with 4 peers all in
         Established state. BGP EVPN has 2 neighbors sending 248 prefixes each.
         One anomaly: VNI 10042 is Down on leaf-01 but Up on all other VTEPs."
```

---

## Features

### VXLAN-EVPN Tools
| Tool | Description |
|---|---|
| `get_evpn_summary` | BGP EVPN peer summary + VNI count at a glance |
| `get_evpn_routes` | Full EVPN route table, filterable by type/VNI |
| `get_evpn_mac_ip_routes` | Type-2 MAC/IP routes, filter by VLAN or MAC |
| `get_evpn_ip_prefix_routes` | Type-5 IP prefix routes per VRF |
| `get_evpn_imet_routes` | Type-3 BUM/IMET routes |
| `get_evpn_es_routes` | Type-1/4 Ethernet Segment routes (multi-homing) |
| `get_nve_summary` | NVE interface + VNI binding overview |
| `get_nve_peers` | Remote VTEP peers + reachability state |
| `get_nve_peers_detail` | Peer detail with bytes sent/received |
| `get_nve_event_history` | Last 50 NVE events for flap diagnosis |
| `get_vni_list` | All VNIs with type (L2/L3), VLAN/VRF, state |
| `get_l2_vni_vlan_mapping` | VLAN → VNI mapping table |
| `get_l3_vni_vrf_mapping` | VRF → L3 VNI mapping |
| `compare_vni_config` | Cross-device VNI consistency check |

### BGP Tools
| Tool | Description |
|---|---|
| `get_bgp_summary` | All BGP neighbors + state + prefix counts |
| `get_bgp_neighbor` | Deep-dive into a specific BGP peer |
| `get_bgp_ipv4_routes` | Underlay routing table (loopback reachability) |
| `get_bgp_event_history` | BGP session event log |
| `get_bgp_neighbor_policy` | Route-map / import-export policy check |

### Fabric Tools
| Tool | Description |
|---|---|
| `get_mac_address_table` | MAC table with VTEP next-hops for remote MACs |
| `get_arp_table` | ARP entries per VRF |
| `get_ipv6_nd_table` | IPv6 Neighbor Discovery table |
| `get_vpc_status` | vPC role, peer-link, consistency parameters |
| `get_interface_status` | Interface state, speed, VLAN |
| `get_vrf_detail` | VRF list with RD, RT import/export |
| `get_ip_route` | IP routing table per VRF |

### System Tools
| Tool | Description |
|---|---|
| `list_devices` | Inventory of all devices in the server |
| `get_device_version` | NX-OS version, platform, uptime |
| `get_system_resources` | CPU, memory, top processes |
| `get_lldp_neighbors` | Physical topology discovery |
| `get_running_config` | Running config (full or section) |
| `get_syslog` | Recent syslog with keyword filter |
| `health_check` | Reachability check for one or all devices |

---

## Quick Start

### 1. Install

```bash
# Clone the repo
cd /path/to/nxos_mcp

# Create virtualenv and install
python -m venv .venv
source .venv/bin/activate

pip install -e .

# Optional: install pyATS support
pip install -e '.[pyats]'
```

### 2. Configure

```bash
# Copy env template
cp .env.example .env
# Edit .env with your credentials
nano .env

# Copy settings template and add your devices
cp config/settings.yaml config/my_settings.yaml
nano config/my_settings.yaml
```

The minimal configuration for a single device via NX-API:

```yaml
# config/settings.yaml
devices:
  - id: "leaf-01"
    hostname: "192.168.1.10"
    username: "${NXOS_USERNAME}"
    password: "${NXOS_PASSWORD}"
    transport: "nxapi"
    port: 443
    ssl_verify: false
```

Make sure NX-API is enabled on your switches:
```
! On the NX-OS switch:
feature nxapi
nxapi https port 443
```

### 3. Test the server

```bash
# Start the server and list tools
echo '{"jsonrpc":"2.0","method":"initialize","params":{},"id":1}' | nxos-mcp
echo '{"jsonrpc":"2.0","method":"tools/list","params":{},"id":2}' | nxos-mcp
```

---

## Integration with Claude Desktop

Add to your Claude Desktop config file:

**macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
**Windows:** `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "nxos": {
      "command": "nxos-mcp",
      "args": ["--config", "/absolute/path/to/config/settings.yaml"],
      "env": {
        "NXOS_USERNAME": "admin",
        "NXOS_PASSWORD": "yourpassword"
      }
    }
  }
}
```

Restart Claude Desktop. You should see the NX-OS tools appear in the tool panel.

**Example conversations:**
- *"Check if all my VXLAN peers are up on leaf-01"*
- *"Why is VNI 10042 down? Compare it across leaf-01 and leaf-02"*
- *"Show me the BGP EVPN route count per neighbor on all devices"*
- *"Is there a VNI configuration mismatch between leaf-01 and leaf-02?"*

---

## Integration with Ollama (Local LLM)

Run the MCP server locally with a local LLM — **no data leaves your network**:

```bash
# 1. Install Ollama: https://ollama.com
# 2. Pull a model with good tool-calling support
ollama pull llama3.1        # Meta Llama 3.1 8B (good balance)
ollama pull qwen2.5:14b    # Qwen 2.5 14B (excellent tool-calling)
ollama pull mistral-nemo   # Lightweight option

# 3. Run the integration
python examples/ollama_integration.py \
  --model qwen2.5:14b \
  --question "Give me a full EVPN fabric health report" \
  --verbose
```

See `examples/ollama_integration.py` for the full implementation.

**Model recommendations for network operations:**
| Model | Parameters | Tool-calling | Recommended for |
|---|---|---|---|
| `qwen2.5:14b` | 14B | ⭐⭐⭐⭐⭐ | Best quality, moderate hardware |
| `llama3.1:70b` | 70B | ⭐⭐⭐⭐⭐ | Best quality, high-end hardware |
| `llama3.1:8b` | 8B | ⭐⭐⭐⭐ | Good quality, laptop-friendly |
| `mistral-nemo` | 12B | ⭐⭐⭐ | Fast, lightweight |

---

## Integration with Claude API (Programmatic)

```bash
export ANTHROPIC_API_KEY=sk-ant-...

python examples/claude_api_integration.py \
  --question "Perform a comprehensive VXLAN-EVPN health audit" \
  --model claude-opus-4-6
```

Ideal for:
- **Automated daily health reports** via cron
- **CI/CD network validation** before/after deployments
- **Incident response automation** — detect and diagnose issues on alert
- **Custom dashboards** — query the MCP server via the Claude API

---

## Integration with pyATS

Enable in `config/settings.yaml`:

```yaml
features:
  enable_pyats: true

devices:
  - id: "leaf-01"
    hostname: "10.0.0.10"
    username: "${NXOS_USERNAME}"
    password: "${NXOS_PASSWORD}"
    transport: "pyats"       # ← Use pyATS connector
```

Provide a testbed file:

```bash
export PYATS_TESTBED_FILE=examples/pyats_testbed_example.yaml
pip install -e '.[pyats]'
nxos-mcp
```

**Benefits of pyATS over NX-API:**
- **1000+ structured parsers** — Genie handles output from virtually any `show` command
- **Unified multi-vendor** — same tool interface for IOS-XE, IOS-XR, NX-OS
- **Health checks** — built-in health check library for automated testing
- **Config diff** — compare before/after snapshots for change validation
- **YANG support** — MDT/streaming telemetry integration

---

## Running Tests

```bash
pip install -e '.[dev]'
pytest tests/ -v --cov=src/nxos_mcp
```

---

## Adding New Tools

See **[docs/ADDING_TOOLS.md](docs/ADDING_TOOLS.md)** for the complete guide.

TL;DR: Create an async function, decorate with `@nxos_tool`, restart the server.

---

## Production Deployment

### Docker

```bash
# Build
docker build -t nxos-mcp:1.0.0 .

# Run (Claude Desktop will spawn it as a subprocess)
docker run --rm -i \
  -e NXOS_USERNAME=admin \
  -e NXOS_PASSWORD=secret \
  -v /path/to/config:/app/config \
  nxos-mcp:1.0.0
```

### Security

- Credentials are **never** committed to source control (use `.env` or a secrets manager)
- MCP runs over **stdio** — no network listener, no exposed HTTP port
- All tool calls are **audit-logged** to `logs/audit.log` (JSONL)
- Config push is **disabled by default** (`enable_config_push: false`)
- Consider **network segmentation**: run the MCP server on a jump host with SSH access to the management network

---

## Architecture

See **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** for the full system diagram
and component descriptions.

---

## License

MIT
