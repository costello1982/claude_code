# Nornir VXLAN EVPN Generator – Cisco NXOS

Fully automated VXLAN EVPN fabric provisioning and validation for Cisco NXOS.

```
┌──────────┐        ┌──────────┐
│  spine01 │        │  spine02 │   BGP AS 65000, iBGP Route Reflectors
│ 10.0.0.1 │        │ 10.0.0.2 │   OSPF Process 1, Area 0.0.0.0
└────┬─────┘        └────┬─────┘   Unnumbered P2P links (OSPF p2p)
     │  ╲            ╱   │
     │   ╲          ╱    │         BGP Neighbor: subnet-based (10.0.x.0/24)
┌────┴──┐  ╲        ╱  ┌─┴──────┐  ← ONE neighbor statement covers all spines
│leaf01 │   ╲      ╱   │leaf03  │
│leaf02 │    ╲    ╱    │leaf04  │  VPC Pairs (shared anycast VTEP on Lo10)
│VPC#1  │     ╲  ╱     │VPC#2   │
└───────┘      \/      └────────┘
           ┌───────────────┐
           │border-leaf01/02│  VPC Pair 3, external routing
           └───────┬───────┘
               ┌───┴───┐
               │ bgw01  │   EVPN Multi-Site, eBGP DCI (AS 65100)
               │ bgw02  │
               └───────┘
```

## Design Highlights

| Feature | Implementation |
|---------|---------------|
| Underlay | OSPF Area 0, unnumbered P2P interfaces (borrows Lo0) |
| BGP Neighbors (Leaf→Spine) | **Subnet-based** `neighbor 10.0.0.0/24` – one statement covers all spines |
| BGP Neighbors (Spine→Leaf) | Dynamic `bgp listen range` per subnet |
| Overlay | iBGP L2VPN EVPN, Spines as Route Reflectors |
| VTEP Redundancy | VPC pairs share anycast VTEP (Lo10) |
| DCI | EVPN Multi-Site on BGWs, eBGP to remote fabric |
| Config generation | Nornir + Jinja2, role-based templates |
| Deployment | Scrapli async SSH, checkpoint + diff + rollback |
| Validation | Nornir tasks + pyATS/Genie test suites |
| AI Assistant | OpenWebUI (local LLM) for review, troubleshoot, VLAN gen |

---

## Project Structure

```
.
├── main.py                     # CLI entry point (click)
├── requirements.txt
├── config/
│   └── nornir_config.yaml      # Nornir config (inventory, runner)
├── inventory/
│   ├── hosts.yaml              # All 10 devices (2 spines, 4 leafs, 2 BL, 2 BGW)
│   ├── groups.yaml             # Role-based groups with BGP/OSPF params
│   └── defaults.yaml           # Shared credentials & defaults
├── templates/nxos/
│   ├── full_config.j2          # Master template (includes all sub-templates)
│   ├── base.j2                 # Hostname, features, NTP, SNMP, AAA
│   ├── underlay/
│   │   ├── loopbacks.j2        # Lo0 (RID), Lo1 (VTEP), Lo10 (anycast), Lo100 (DCI)
│   │   ├── interfaces.j2       # Unnumbered fabric links + mgmt + DCI/external
│   │   └── ospf.j2             # OSPF process, BFD, passive loopbacks
│   ├── overlay/
│   │   ├── bgp_spine.j2        # Spine RR: dynamic listen-range per subnet
│   │   ├── bgp_leaf.j2         # Leaf/BL: subnet neighbor (10.0.0.0/24)
│   │   └── bgp_bgw.j2          # BGW: local iBGP + DCI eBGP + evpn multisite
│   ├── vxlan/
│   │   ├── vni_vlan.j2         # VLAN/VNI mapping, VRFs, SVIs, anycast-GW
│   │   ├── evpn.j2             # EVPN control-plane (rd/rt auto per VNI)
│   │   └── nve_vtep.j2         # NVE interface, VNI members, suppress-arp
│   └── vpc/
│       └── vpc.j2              # VPC domain, peer-link PO, member ports
├── data/
│   ├── fabric_params.json      # Fabric-wide addressing schema
│   ├── vlans.json              # VLANs + VRFs (L2 VNI, L3 VNI, SVI IPs)
│   └── vpc_domains.json        # VPC pair definitions
├── nornir_tasks/
│   ├── generate.py             # Render Jinja2 → output/configs/<host>.cfg
│   ├── deploy.py               # Push via Scrapli (diff, checkpoint, rollback)
│   └── validate_tasks.py       # Health checks: OSPF, BGP, NVE, VPC, EVPN
├── pyats_suite/
│   ├── testbed.yaml            # pyATS testbed (all 10 devices)
│   ├── fabric_job.py           # pyATS job runner
│   └── tests/
│       ├── test_underlay.py    # OSPF adj, BFD, loopback reachability
│       ├── test_overlay.py     # BGP EVPN sessions, RR clients, DCI
│       ├── test_vxlan.py       # NVE state, peers, VNI membership, anycast VTEP
│       └── test_vpc.py         # VPC domain, peer-link, consistency, member ports
├── llm/
│   ├── openwebui.py            # OpenAI-compatible client → local OpenWebUI
│   └── fabric_assistant.py     # config review, troubleshoot, VLAN gen, Q&A
└── utils/
    └── ip_helper.py            # Loopback pool, VNI calc, subnet summarize
```

---

## Quick Start

### 1. Install dependencies
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure OpenWebUI (optional)
```bash
export OPENWEBUI_BASE_URL="http://localhost:3000/api"
export OPENWEBUI_API_KEY="your-key-or-none"
export OPENWEBUI_MODEL="llama3"
```

### 3. Generate configs
```bash
# All devices
python main.py generate

# Single role
python main.py generate --role spine

# Single device
python main.py generate --host leaf01
```
Generated configs appear in `output/configs/<hostname>.cfg`.

### 4. Review with diff (dry-run, no push)
```bash
python main.py deploy --dry-run
```

### 5. Deploy (live push)
```bash
python main.py deploy --no-dry-run
```

### 6. Validate (Nornir)
```bash
python main.py validate
python main.py validate --output-json   # saves output/validation_results.json
```

### 7. Validate (pyATS)
```bash
python main.py pyats                    # full suite
python main.py pyats --suite underlay   # single suite
```

### 8. LLM tools
```bash
# Review a generated config
python main.py llm review spine01

# Troubleshoot last validation failures
python main.py llm troubleshoot

# Interactive chat
python main.py llm chat

# Generate a new VLAN from natural language
python main.py llm add-vlan "Add a VLAN for Finance team, production VRF, around VLAN 400"
```

---

## Key BGP Design: Subnet-Based Neighbors

The critical minimization feature. Instead of explicit per-spine neighbors on each leaf:

```nxos
! ── Traditional (per-IP, verbose) ───────────────────────────
router bgp 65000
  neighbor 10.0.0.1 remote-as 65000      ! spine01
    update-source loopback0
    address-family l2vpn evpn
      send-community extended
  neighbor 10.0.0.2 remote-as 65000      ! spine02
    update-source loopback0
    address-family l2vpn evpn
      send-community extended

! ── This framework: SUBNET (one statement covers all spines) ─
router bgp 65000
  template peer SPINE-RR-TEMPLATE
    remote-as 65000
    update-source loopback0
    address-family l2vpn evpn
      send-community extended

  neighbor 10.0.0.0/24                   ! ALL spines in /24
    inherit peer SPINE-RR-TEMPLATE
```

On spines (Route Reflectors), `bgp listen range` accepts any leaf in the defined
subnets dynamically — zero per-leaf configuration on spines.

---

## IP Addressing Schema

| Role | Loopback0 (RID/BGP) | Loopback1 (VTEP) | Loopback10 (Anycast) | Management |
|------|---------------------|-------------------|----------------------|------------|
| spine01 | 10.0.0.1/32 | 10.0.0.1/32 | — | 10.255.1.1 |
| spine02 | 10.0.0.2/32 | 10.0.0.2/32 | — | 10.255.1.2 |
| leaf01/02 | 10.0.1.1-2/32 | 10.0.1.1-2/32 | **10.0.10.1/32** | 10.255.2.1-2 |
| leaf03/04 | 10.0.1.3-4/32 | 10.0.1.3-4/32 | **10.0.10.2/32** | 10.255.2.3-4 |
| border-leaf01/02 | 10.0.2.1-2/32 | 10.0.2.1-2/32 | **10.0.10.3/32** | 10.255.3.1-2 |
| bgw01/02 | 10.0.3.1-2/32 | 10.0.3.1-2/32 | — | 10.255.4.1-2 |

---

## VLANs / VNIs (default dataset)

| VLAN | Name | VRF | L2 VNI | SVI Gateway |
|------|------|-----|--------|-------------|
| 100 | PROD_WEB | PROD | 10100 | 10.100.100.1/24 |
| 101 | PROD_APP | PROD | 10101 | 10.100.101.1/24 |
| 102 | PROD_DB | PROD | 10102 | 10.100.102.1/24 |
| 200 | DEV_WEB | DEV | 10200 | 10.200.200.1/24 |
| 201 | DEV_APP | DEV | 10201 | 10.200.201.1/24 |
| 300 | SHARED_SERVICES | SHARED | 10300 | 10.30.0.1/24 |

L3 VNIs: PROD=50100, DEV=50200, SHARED=50300
