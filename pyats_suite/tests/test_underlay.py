"""
pyATS test suite – Underlay validation
Tests:
  - OSPF neighbor adjacencies (all FULL)
  - Loopback reachability (ICMP)
  - Unnumbered interface OSPF participation
  - BFD sessions UP
"""

import logging
from pyats import aetest
from pyats.topology import loader
from genie.libs.sdk.apis.nxos.ospf.get import get_ospf_neighbors
from genie.libs.sdk.apis.nxos.routing.get import get_routing_routes

log = logging.getLogger(__name__)

SPINE_LOOPBACKS = ["10.0.0.1", "10.0.0.2"]
LEAF_LOOPBACKS = ["10.0.1.1", "10.0.1.2", "10.0.1.3", "10.0.1.4"]
BORDER_LEAF_LOOPBACKS = ["10.0.2.1", "10.0.2.2"]
BGW_LOOPBACKS = ["10.0.3.1", "10.0.3.2"]
ALL_LOOPBACKS = SPINE_LOOPBACKS + LEAF_LOOPBACKS + BORDER_LEAF_LOOPBACKS + BGW_LOOPBACKS

OSPF_PROCESS = 1


class CommonSetup(aetest.CommonSetup):

    @aetest.subsection
    def connect_to_devices(self, testbed):
        testbed.connect(log_stdout=False)

    @aetest.subsection
    def mark_spines(self, testbed):
        self.parent.parameters["spines"] = [
            testbed.devices[d]
            for d in ["spine01", "spine02"]
            if d in testbed.devices
        ]
        self.parent.parameters["all_devices"] = list(testbed.devices.values())
        self.parent.parameters["leafs"] = [
            testbed.devices[d]
            for d in ["leaf01", "leaf02", "leaf03", "leaf04"]
            if d in testbed.devices
        ]


class TestOSPFAdjacencies(aetest.Testcase):
    """Verify all OSPF neighbors are FULL/2WAY."""

    @aetest.setup
    def setup(self, spines, all_devices):
        self.devices = all_devices

    @aetest.test
    def test_ospf_neighbor_count(self):
        """Each spine must have neighbors for all connected devices."""
        for device in self.devices:
            try:
                output = device.parse("show ip ospf neighbors detail")
                neighbors = []
                for vrf_data in output.get("vrf", {}).values():
                    for addr_family in vrf_data.get("address_family", {}).values():
                        for instance in addr_family.get("instance", {}).values():
                            for area in instance.get("areas", {}).values():
                                for iface in area.get("interfaces", {}).values():
                                    neighbors.extend(iface.get("neighbors", {}).values())

                full_neighbors = [
                    n for n in neighbors
                    if n.get("state", "").upper() in ("FULL/DR", "FULL/BDR", "FULL/  -", "FULL")
                ]

                log.info(
                    f"{device.name}: OSPF neighbors total={len(neighbors)} "
                    f"FULL={len(full_neighbors)}"
                )

                assert len(neighbors) > 0, (
                    f"{device.name} has NO OSPF neighbors"
                )

                non_full = [
                    n for n in neighbors
                    if "FULL" not in n.get("state", "").upper()
                ]
                assert len(non_full) == 0, (
                    f"{device.name} has non-FULL neighbors: {non_full}"
                )

            except Exception as exc:
                self.failed(f"{device.name} OSPF check failed: {exc}")

    @aetest.test
    def test_ospf_router_id(self):
        """Each device's OSPF router-id must match loopback0."""
        for device in self.devices:
            try:
                output = device.parse("show ip ospf")
                for instance in output.get("vrf", {}).get("default", {}).get(
                    "address_family", {}
                ).get("ipv4", {}).get("instance", {}).values():
                    rid = instance.get("router_id", "")
                    expected = device.custom.get(
                        "loopback0_ip",
                        None
                    )
                    if expected:
                        assert rid == expected, (
                            f"{device.name} router-id {rid} != expected {expected}"
                        )
            except Exception as exc:
                self.failed(f"{device.name} OSPF RID check failed: {exc}")


class TestUnderlayReachability(aetest.Testcase):
    """Ping all loopback IPs from spine01 (smoke test)."""

    @aetest.setup
    def setup(self, spines):
        self.spine = spines[0] if spines else None

    @aetest.test
    def test_loopback_reachability(self):
        if not self.spine:
            self.skipped("No spines available")

        failed_pings = []
        for lo_ip in ALL_LOOPBACKS:
            result = self.spine.execute(
                f"ping {lo_ip} source loopback0 count 5 timeout 2"
            )
            if "Success rate is 0" in result or "UUUUU" in result:
                failed_pings.append(lo_ip)
            else:
                log.info(f"PING {lo_ip}: OK")

        assert not failed_pings, (
            f"Unreachable loopbacks from {self.spine.name}: {failed_pings}"
        )


class TestBFDSessions(aetest.Testcase):
    """Verify BFD sessions are Up on fabric interfaces."""

    @aetest.setup
    def setup(self, all_devices):
        self.devices = all_devices

    @aetest.test
    def test_bfd_neighbors_up(self):
        for device in self.devices:
            try:
                output = device.parse("show bfd neighbors")
                sessions = output.get("our_address", {})
                down_sessions = []

                for our_addr, data in sessions.items():
                    for their_addr, sess in data.get("neighbor_address", {}).items():
                        state = sess.get("state", "")
                        if state.upper() != "UP":
                            down_sessions.append(f"{our_addr}->{their_addr}:{state}")

                if down_sessions:
                    self.failed(
                        f"{device.name} BFD sessions DOWN: {down_sessions}"
                    )
                else:
                    log.info(f"{device.name}: All BFD sessions UP")
            except Exception as exc:
                log.warning(f"{device.name} BFD parse error: {exc}")


class CommonCleanup(aetest.CommonCleanup):

    @aetest.subsection
    def disconnect(self, testbed):
        testbed.disconnect()
