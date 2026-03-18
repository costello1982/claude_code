"""
Mock NX-API JSON responses for unit tests.

These are representative samples of real NX-API output, trimmed for brevity.
"""

SHOW_VERSION = {
    "result": {
        "body": {
            "header_str": "Cisco Nexus Operating System (NX-OS) Software",
            "bios_ver_str": "07.66",
            "kickstart_ver_str": "9.3(12)",
            "chassis_id": "Nexus9000 C9372PX-E chassis",
            "cpu_name": "Intel(R) Xeon(R) CPU E5-2650",
            "memory": 16397672,
            "mem_type": "kB",
            "proc_board_id": "FDO12345678",
            "host_name": "leaf-01",
            "bootflash_size": 53298520,
            "kern_uptm_days": 42,
            "kern_uptm_hrs": 3,
            "kern_uptm_mins": 17,
            "kern_uptm_secs": 5,
            "rr_reason": "Unknown",
            "sys_ver_str": "9.3(12)",
        }
    },
    "id": 1,
    "jsonrpc": "2.0",
}

SHOW_NVE_PEERS = {
    "result": {
        "body": {
            "TABLE_nve_peers": {
                "ROW_nve_peers": [
                    {
                        "nve-if": "nve1",
                        "peer-ip": "10.0.255.2",
                        "peer-state": "Up",
                        "learn-type": "CP",
                        "uptime": "1d02h",
                        "router-mac": "0000.0000.0000",
                    },
                    {
                        "nve-if": "nve1",
                        "peer-ip": "10.0.255.3",
                        "peer-state": "Up",
                        "learn-type": "CP",
                        "uptime": "1d02h",
                        "router-mac": "0000.0000.0000",
                    },
                ]
            }
        }
    },
    "id": 1,
    "jsonrpc": "2.0",
}

SHOW_BGP_EVPN_SUMMARY = {
    "result": {
        "body": {
            "TABLE_vrf": {
                "ROW_vrf": {
                    "vrf-name-out": "default",
                    "vrf-router-id": "10.0.255.1",
                    "vrf-local-as": "65001",
                    "TABLE_af": {
                        "ROW_af": {
                            "af-name": "L2VPN EVPN",
                            "af-table-version": "12345",
                            "af-num-peers": "2",
                            "af-peer-pfx-up": "2",
                            "af-peer-pfx-down": "0",
                            "TABLE_neighbor": {
                                "ROW_neighbor": [
                                    {
                                        "neighborid": "10.0.255.2",
                                        "neighborversion": "4",
                                        "msgrecvd": "1234",
                                        "msgsent": "1230",
                                        "neighbortableversion": "12345",
                                        "inq": "0",
                                        "outq": "0",
                                        "neighboras": "65001",
                                        "time": "1d02h",
                                        "state": "Established",
                                        "prefixreceived": "250",
                                    },
                                    {
                                        "neighborid": "10.0.255.3",
                                        "neighborversion": "4",
                                        "msgrecvd": "1200",
                                        "msgsent": "1198",
                                        "neighbortableversion": "12340",
                                        "inq": "0",
                                        "outq": "0",
                                        "neighboras": "65001",
                                        "time": "1d01h",
                                        "state": "Established",
                                        "prefixreceived": "248",
                                    },
                                ]
                            },
                        }
                    },
                }
            }
        }
    },
    "id": 1,
    "jsonrpc": "2.0",
}

SHOW_NVE_VNI = {
    "result": {
        "body": {
            "TABLE_nve_vni": {
                "ROW_nve_vni": [
                    {
                        "if-name": "nve1",
                        "vni": "10001",
                        "mcast": "ingress-replication",
                        "vni-state": "Up",
                        "mode": "CE",
                        "type": "L2 [1001]",
                        "vni-type": "L2",
                        "vlan": "1001",
                    },
                    {
                        "if-name": "nve1",
                        "vni": "10002",
                        "mcast": "ingress-replication",
                        "vni-state": "Up",
                        "mode": "CE",
                        "type": "L2 [1002]",
                        "vni-type": "L2",
                        "vlan": "1002",
                    },
                    {
                        "if-name": "nve1",
                        "vni": "50001",
                        "mcast": "n/a",
                        "vni-state": "Up",
                        "mode": "CP",
                        "type": "L3 [TENANT-A]",
                        "vni-type": "L3",
                        "vlan": "n/a",
                    },
                ]
            }
        }
    },
    "id": 1,
    "jsonrpc": "2.0",
}
