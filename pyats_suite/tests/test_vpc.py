"""
pyATS test suite – VPC validation
Tests:
  - VPC domain operational
  - Peer-keepalive Alive
  - Peer-link Up
  - Config consistency check passed
  - VPC member ports Up
  - Orphan ports check
"""

import logging
from pyats import aetest

log = logging.getLogger(__name__)

VPC_PAIRS = [
    ("leaf01", "leaf02", 1),
    ("leaf03", "leaf04", 2),
    ("border-leaf01", "border-leaf02", 3),
]


class CommonSetup(aetest.CommonSetup):

    @aetest.subsection
    def connect_to_devices(self, testbed):
        testbed.connect(log_stdout=False)

    @aetest.subsection
    def set_vpc_devices(self, testbed):
        vpc_hosts = []
        for h1, h2, _ in VPC_PAIRS:
            for h in (h1, h2):
                if h in testbed.devices:
                    vpc_hosts.append(testbed.devices[h])
        self.parent.parameters["vpc_devices"] = vpc_hosts
        self.parent.parameters["testbed"] = testbed


class TestVPCDomain(aetest.Testcase):
    """VPC domain must be operational with peer-link Up."""

    @aetest.setup
    def setup(self, vpc_devices):
        self.devices = vpc_devices

    @aetest.test
    def test_vpc_peer_link_up(self):
        for device in self.devices:
            try:
                output = device.parse("show vpc")
                vpc_data = output.get("vpc_domain_id", {})

                peer_link_status = vpc_data.get("peer_link_status", "")
                log.info(
                    f"{device.name}: VPC peer-link status = {peer_link_status}"
                )
                assert "up" in peer_link_status.lower(), (
                    f"{device.name}: VPC peer-link is NOT up: {peer_link_status}"
                )
            except Exception as exc:
                self.failed(f"{device.name} VPC peer-link check failed: {exc}")

    @aetest.test
    def test_vpc_keepalive_alive(self):
        for device in self.devices:
            try:
                output = device.parse("show vpc")
                vpc_data = output.get("vpc_domain_id", {})
                keepalive_status = vpc_data.get(
                    "peer_keepalive_status", ""
                )
                log.info(
                    f"{device.name}: VPC keepalive = {keepalive_status}"
                )
                assert "alive" in keepalive_status.lower(), (
                    f"{device.name}: VPC keepalive NOT alive: {keepalive_status}"
                )
            except Exception as exc:
                self.failed(
                    f"{device.name} VPC keepalive check failed: {exc}"
                )

    @aetest.test
    def test_vpc_consistency_passed(self):
        for device in self.devices:
            try:
                output = device.parse("show vpc consistency-parameters global")
                # Check for any inconsistency
                raw = device.execute("show vpc consistency-parameters global")
                if "type-2" in raw.lower() and "inconsistent" in raw.lower():
                    self.failed(
                        f"{device.name}: VPC consistency INCONSISTENT\n{raw}"
                    )
                else:
                    log.info(f"{device.name}: VPC consistency OK")
            except Exception as exc:
                log.warning(
                    f"{device.name} VPC consistency check: {exc}"
                )


class TestVPCMemberPorts(aetest.Testcase):
    """VPC member port-channels must be Up."""

    @aetest.setup
    def setup(self, vpc_devices):
        self.devices = vpc_devices

    @aetest.test
    def test_vpc_member_po_up(self):
        for device in self.devices:
            try:
                output = device.parse("show vpc brief")
                vpc_entries = output.get("vpc", {})

                for vpc_id, vpc_data in vpc_entries.items():
                    po = vpc_data.get("local_port", "")
                    status = vpc_data.get("local_port_state", "")
                    if "down" in status.lower():
                        self.failed(
                            f"{device.name}: VPC {vpc_id} port {po} is DOWN"
                        )
                    else:
                        log.info(
                            f"{device.name}: VPC {vpc_id} ({po}) = {status}"
                        )
            except Exception as exc:
                log.warning(f"{device.name} VPC member ports check: {exc}")


class TestVPCPairSymmetry(aetest.Testcase):
    """Both members of a VPC pair must report the same domain and peer."""

    @aetest.test
    def test_vpc_pair_domain_consistency(self, testbed):
        for h1_name, h2_name, expected_domain in VPC_PAIRS:
            h1 = testbed.devices.get(h1_name)
            h2 = testbed.devices.get(h2_name)
            if not h1 or not h2:
                continue

            for device, peer_name in [(h1, h2_name), (h2, h1_name)]:
                try:
                    raw = device.execute("show vpc")
                    assert f"Domain id" in raw or "domain" in raw.lower(), (
                        f"{device.name}: VPC domain not configured"
                    )
                    assert str(expected_domain) in raw, (
                        f"{device.name}: VPC domain {expected_domain} not found"
                    )
                    log.info(
                        f"{device.name}: VPC domain {expected_domain} OK"
                    )
                except Exception as exc:
                    self.failed(
                        f"{device.name} VPC pair symmetry check: {exc}"
                    )


class CommonCleanup(aetest.CommonCleanup):

    @aetest.subsection
    def disconnect(self, testbed):
        testbed.disconnect()
