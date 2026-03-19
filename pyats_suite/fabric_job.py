"""
pyATS Job file – runs all fabric test suites in order.

Usage:
  pyats run job pyats_suite/fabric_job.py --testbed pyats_suite/testbed.yaml
"""

import os
from pyats.easypy import run

TESTBED = os.path.join(os.path.dirname(__file__), "testbed.yaml")
TESTS_DIR = os.path.join(os.path.dirname(__file__), "tests")


def main(runtime):
    run(
        testscript=os.path.join(TESTS_DIR, "test_underlay.py"),
        runtime=runtime,
        taskid="Underlay_OSPF_BFD",
        testbed=TESTBED,
    )
    run(
        testscript=os.path.join(TESTS_DIR, "test_overlay.py"),
        runtime=runtime,
        taskid="Overlay_BGP_EVPN",
        testbed=TESTBED,
    )
    run(
        testscript=os.path.join(TESTS_DIR, "test_vxlan.py"),
        runtime=runtime,
        taskid="VXLAN_NVE_VNI",
        testbed=TESTBED,
    )
    run(
        testscript=os.path.join(TESTS_DIR, "test_vpc.py"),
        runtime=runtime,
        taskid="VPC_Consistency",
        testbed=TESTBED,
    )
