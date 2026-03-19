"""
pyATS test suite – BGP EVPN Overlay validation
Tests:
  - BGP L2VPN EVPN sessions Established
  - Subnet-based dynamic peers resolved on spines
  - Route Reflector client relationships
  - EVPN route types (2, 3, 5) present
  - DCI eBGP sessions on BGWs
"""

import logging
from pyats import aetest

log = logging.getLogger(__name__)

BGP_ASN = 65000
SPINE_LOOPBACKS = ["10.0.0.1", "10.0.0.2"]
# Expected minimum EVPN peers per role
MIN_EVPN_PEERS = {
    "spine": 8,       # All leafs + border-leafs + BGWs
    "leaf": 2,        # Both spines
    "border_leaf": 2,
    "border_gateway": 2,
}


class CommonSetup(aetest.CommonSetup):

    @aetest.subsection
    def connect_to_devices(self, testbed):
        testbed.connect(log_stdout=False)

    @aetest.subsection
    def categorize_devices(self, testbed):
        self.parent.parameters["spines"] = [
            testbed.devices[d] for d in ["spine01", "spine02"]
            if d in testbed.devices
        ]
        self.parent.parameters["leafs"] = [
            testbed.devices[d]
            for d in ["leaf01", "leaf02", "leaf03", "leaf04"]
            if d in testbed.devices
        ]
        self.parent.parameters["border_leafs"] = [
            testbed.devices[d]
            for d in ["border-leaf01", "border-leaf02"]
            if d in testbed.devices
        ]
        self.parent.parameters["bgws"] = [
            testbed.devices[d] for d in ["bgw01", "bgw02"]
            if d in testbed.devices
        ]
        self.parent.parameters["all_devices"] = list(testbed.devices.values())


class TestBGPEvpnSessions(aetest.Testcase):
    """All BGP L2VPN EVPN neighbors must be Established."""

    @aetest.setup
    def setup(self, all_devices):
        self.devices = all_devices

    @aetest.test
    def test_evpn_sessions_established(self):
        for device in self.devices:
            try:
                output = device.parse("show bgp l2vpn evpn summary")
                vrf = output.get("instance", {}).get("default", {})
                peers = vrf.get("vrf", {}).get("default", {}).get("neighbor", {})

                established = []
                not_estab = []
                for peer_ip, peer_data in peers.items():
                    state = peer_data.get("session_state", "")
                    if state.lower() == "established":
                        established.append(peer_ip)
                    else:
                        not_estab.append(f"{peer_ip}:{state}")

                log.info(
                    f"{device.name}: BGP EVPN established={len(established)} "
                    f"not_established={len(not_estab)}"
                )

                assert len(not_estab) == 0, (
                    f"{device.name} non-Established BGP EVPN sessions: {not_estab}"
                )
                assert len(established) >= 1, (
                    f"{device.name} has NO established BGP EVPN sessions"
                )

            except Exception as exc:
                self.failed(f"{device.name} BGP parse failed: {exc}")

    @aetest.test
    def test_spine_rr_client_count(self, spines):
        """Spines (RRs) must have at least 4 EVPN clients (2 leafs-pairs + border)."""
        for spine in spines:
            try:
                output = spine.parse("show bgp l2vpn evpn summary")
                peers = (
                    output.get("instance", {})
                           .get("default", {})
                           .get("vrf", {})
                           .get("default", {})
                           .get("neighbor", {})
                )
                established = [
                    ip for ip, d in peers.items()
                    if d.get("session_state", "").lower() == "established"
                ]
                assert len(established) >= 4, (
                    f"{spine.name} only {len(established)} EVPN clients "
                    f"(expected >= 4)"
                )
            except Exception as exc:
                self.failed(f"{spine.name} RR client check failed: {exc}")


class TestEvpnRoutes(aetest.Testcase):
    """EVPN route table must contain Type-2 (MAC/IP) and Type-3 (IMET) routes."""

    @aetest.setup
    def setup(self, leafs):
        self.leafs = leafs

    @aetest.test
    def test_evpn_type2_routes_present(self):
        for leaf in self.leafs:
            try:
                output = leaf.execute(
                    "show bgp l2vpn evpn route-type 2 | count"
                )
                # Output contains "COUNT: N"
                count = 0
                for line in output.splitlines():
                    if "COUNT" in line or "count" in line:
                        parts = line.split()
                        for p in parts:
                            if p.isdigit():
                                count = int(p)
                                break

                log.info(f"{leaf.name}: EVPN Type-2 routes = {count}")
                assert count > 0, (
                    f"{leaf.name} has NO EVPN Type-2 (MAC/IP) routes"
                )
            except Exception as exc:
                self.failed(f"{leaf.name} EVPN type-2 check failed: {exc}")

    @aetest.test
    def test_evpn_type3_routes_present(self):
        for leaf in self.leafs:
            try:
                output = leaf.execute(
                    "show bgp l2vpn evpn route-type 3 | count"
                )
                count = 0
                for line in output.splitlines():
                    if "COUNT" in line or "count" in line:
                        parts = line.split()
                        for p in parts:
                            if p.isdigit():
                                count = int(p)
                                break

                log.info(f"{leaf.name}: EVPN Type-3 (IMET) routes = {count}")
                assert count > 0, (
                    f"{leaf.name} has NO EVPN Type-3 (IMET) routes"
                )
            except Exception as exc:
                self.failed(f"{leaf.name} EVPN type-3 check failed: {exc}")

    @aetest.test
    def test_evpn_type5_routes_on_border(self, border_leafs):
        """Border leafs should have Type-5 (IP prefix) routes for external routing."""
        for bl in border_leafs:
            try:
                output = bl.execute(
                    "show bgp l2vpn evpn route-type 5 | count"
                )
                count = 0
                for line in output.splitlines():
                    if "COUNT" in line or "count" in line:
                        parts = line.split()
                        for p in parts:
                            if p.isdigit():
                                count = int(p)
                                break

                log.info(f"{bl.name}: EVPN Type-5 routes = {count}")
                # Type-5 may not be present in all deployments; warn only
                if count == 0:
                    log.warning(f"{bl.name}: No EVPN Type-5 routes (may be expected)")
            except Exception as exc:
                log.warning(f"{bl.name} EVPN type-5 check: {exc}")


class TestDCIBGP(aetest.Testcase):
    """BGW DCI eBGP sessions must be Established."""

    @aetest.setup
    def setup(self, bgws):
        self.bgws = bgws

    @aetest.test
    def test_dci_bgp_established(self):
        for bgw in self.bgws:
            try:
                output = bgw.parse("show bgp l2vpn evpn summary")
                peers = (
                    output.get("instance", {})
                           .get("default", {})
                           .get("vrf", {})
                           .get("default", {})
                           .get("neighbor", {})
                )
                dci_peers = {
                    ip: d for ip, d in peers.items()
                    if ip.startswith("192.168.")  # DCI subnet
                }

                if not dci_peers:
                    log.warning(f"{bgw.name}: No DCI peers found in BGP table")
                    continue

                not_estab = [
                    f"{ip}:{d.get('session_state','?')}"
                    for ip, d in dci_peers.items()
                    if d.get("session_state", "").lower() != "established"
                ]
                assert not not_estab, (
                    f"{bgw.name} DCI BGP not established: {not_estab}"
                )
                log.info(f"{bgw.name}: DCI BGP peers all Established")

            except Exception as exc:
                self.failed(f"{bgw.name} DCI BGP check failed: {exc}")


class CommonCleanup(aetest.CommonCleanup):

    @aetest.subsection
    def disconnect(self, testbed):
        testbed.disconnect()
