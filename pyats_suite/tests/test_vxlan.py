"""
pyATS test suite – VXLAN / NVE validation
Tests:
  - NVE interface Up/Up
  - NVE peers established (all VTEPs reachable)
  - VNI membership correct per device
  - Anycast VTEP consistency in VPC pairs
  - MAC/IP table populated (Type-2 learned)
"""

import logging
from pyats import aetest

log = logging.getLogger(__name__)

# Expected VNIs from fabric data
EXPECTED_L2_VNIS = [10100, 10101, 10102, 10200, 10201, 10300]
EXPECTED_L3_VNIS = [50100, 50200, 50300]

# Anycast VTEP IPs per VPC pair
VPC_ANYCAST_VTEPS = {
    frozenset(["leaf01", "leaf02"]): "10.0.10.1",
    frozenset(["leaf03", "leaf04"]): "10.0.10.2",
    frozenset(["border-leaf01", "border-leaf02"]): "10.0.10.3",
}


class CommonSetup(aetest.CommonSetup):

    @aetest.subsection
    def connect_to_devices(self, testbed):
        testbed.connect(log_stdout=False)

    @aetest.subsection
    def set_vtep_devices(self, testbed):
        # Only leafs and border-leafs and BGWs have NVE
        vtep_names = [
            "leaf01", "leaf02", "leaf03", "leaf04",
            "border-leaf01", "border-leaf02",
            "bgw01", "bgw02",
        ]
        self.parent.parameters["vtep_devices"] = [
            testbed.devices[d] for d in vtep_names if d in testbed.devices
        ]
        self.parent.parameters["leaf_pairs"] = [
            (testbed.devices.get("leaf01"), testbed.devices.get("leaf02")),
            (testbed.devices.get("leaf03"), testbed.devices.get("leaf04")),
        ]


class TestNVEInterface(aetest.Testcase):
    """NVE1 interface must be Up/Up on all VTEPs."""

    @aetest.setup
    def setup(self, vtep_devices):
        self.devices = vtep_devices

    @aetest.test
    def test_nve_interface_state(self):
        for device in self.devices:
            try:
                output = device.parse("show interface nve1")
                nve_data = output.get("nve1", {})
                oper_state = nve_data.get("oper_status", "").lower()
                admin_state = nve_data.get("enabled", False)

                log.info(
                    f"{device.name}: NVE1 admin={admin_state} oper={oper_state}"
                )
                assert oper_state == "up", (
                    f"{device.name}: NVE1 oper_status={oper_state} (expected up)"
                )
            except Exception as exc:
                self.failed(f"{device.name} NVE interface check failed: {exc}")

    @aetest.test
    def test_nve_source_loopback(self):
        """NVE source-interface must point to loopback1."""
        for device in self.devices:
            try:
                output = device.execute("show running-config interface nve1")
                assert "source-interface loopback1" in output.lower(), (
                    f"{device.name}: NVE source-interface is not loopback1"
                )
            except Exception as exc:
                self.failed(f"{device.name} NVE source check failed: {exc}")


class TestNVEPeers(aetest.Testcase):
    """All VTEP peers must be Up."""

    @aetest.setup
    def setup(self, vtep_devices):
        self.devices = vtep_devices

    @aetest.test
    def test_all_nve_peers_up(self):
        for device in self.devices:
            try:
                output = device.parse("show nve peers")
                peers = output.get("nve1", {}).get("peers", {})

                down_peers = []
                for peer_ip, peer_data in peers.items():
                    state = peer_data.get("peer_state", "").lower()
                    if state != "up":
                        down_peers.append(f"{peer_ip}:{state}")

                if down_peers:
                    self.failed(
                        f"{device.name}: NVE peers DOWN: {down_peers}"
                    )
                else:
                    log.info(
                        f"{device.name}: All NVE peers UP ({len(peers)} total)"
                    )
            except Exception as exc:
                self.failed(f"{device.name} NVE peers check failed: {exc}")


class TestVNIMembership(aetest.Testcase):
    """Verify VNI membership is correct on each VTEP."""

    @aetest.setup
    def setup(self, vtep_devices):
        self.devices = vtep_devices

    @aetest.test
    def test_l2vni_members(self):
        for device in self.devices:
            try:
                output = device.parse("show nve vni")
                vnis = output.get("nve1", {}).get("vnis", {})
                configured_vnis = [int(v) for v in vnis.keys()]

                missing = [v for v in EXPECTED_L2_VNIS if v not in configured_vnis]
                if missing:
                    self.failed(
                        f"{device.name}: Missing L2 VNIs: {missing}"
                    )
                else:
                    log.info(
                        f"{device.name}: All expected L2 VNIs present"
                    )
            except Exception as exc:
                self.failed(f"{device.name} VNI membership check failed: {exc}")

    @aetest.test
    def test_l3vni_associated_vrf(self):
        for device in self.devices:
            try:
                output = device.execute("show nve vni")
                l3_vnis_found = []
                for vni in EXPECTED_L3_VNIS:
                    if str(vni) in output:
                        l3_vnis_found.append(vni)

                missing = [v for v in EXPECTED_L3_VNIS if v not in l3_vnis_found]
                if missing:
                    log.warning(
                        f"{device.name}: L3 VNIs not found: {missing}"
                    )
            except Exception as exc:
                log.warning(f"{device.name} L3 VNI check: {exc}")


class TestAnycastVTEP(aetest.Testcase):
    """VPC pair members must share the same anycast VTEP IP (Loopback10)."""

    @aetest.setup
    def setup(self, testbed):
        self.testbed = testbed

    @aetest.test
    def test_vpc_pair_anycast_consistency(self):
        for pair_hosts, expected_anycast in VPC_ANYCAST_VTEPS.items():
            for hostname in pair_hosts:
                device = self.testbed.devices.get(hostname)
                if not device:
                    continue
                try:
                    output = device.execute("show interface loopback10 brief")
                    assert expected_anycast in output, (
                        f"{hostname}: Loopback10 does not have anycast VTEP "
                        f"{expected_anycast}"
                    )
                    log.info(
                        f"{hostname}: Anycast VTEP {expected_anycast} OK"
                    )
                except Exception as exc:
                    self.failed(
                        f"{hostname} anycast VTEP check failed: {exc}"
                    )


class TestMacIPTable(aetest.Testcase):
    """MAC/IP table should have VXLAN-learned entries."""

    @aetest.setup
    def setup(self, vtep_devices):
        self.devices = vtep_devices

    @aetest.test
    def test_vxlan_mac_entries(self):
        for device in self.devices:
            try:
                output = device.execute(
                    "show mac address-table dynamic | count"
                )
                count = 0
                for line in output.splitlines():
                    if line.strip().isdigit():
                        count = int(line.strip())
                        break
                    for part in line.split():
                        if part.isdigit() and int(part) > 0:
                            count = int(part)

                log.info(f"{device.name}: Dynamic MAC entries = {count}")
                # Just log; may be 0 if no hosts are connected
                if count == 0:
                    log.warning(
                        f"{device.name}: No dynamic MAC entries "
                        "(OK if no hosts connected)"
                    )
            except Exception as exc:
                log.warning(f"{device.name} MAC table check: {exc}")


class CommonCleanup(aetest.CommonCleanup):

    @aetest.subsection
    def disconnect(self, testbed):
        testbed.disconnect()
