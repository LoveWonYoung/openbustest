"""Example OpenBusTest suite combining Restbus simulation, signal assertions, and UDS diagnostics.

Run on Windows hardware with:
    openbustest run --bench examples/bench.example.yaml examples/test_bcm_example.py
"""

from __future__ import annotations


def test_ign_on_and_read_vin(bench, step):
    can = bench.can("body_can")
    bcm = bench.uds("bcm")

    with step("Restbus: switch VCU_PowerMode to IGN_ON and verify BCM wakes up"):
        can.restbus.set_signal("VCU_PowerMode", 2)
        sample = can.wait_signal("BCM_PowerState", 2, timeout_ms=1000)
        assert sample.value == 2

    with step("UDS: enter extended session, unlock security level 1, read VIN"):
        bcm.session(0x03).expect_positive()
        bcm.unlock(level=1)
        vin_resp = bcm.read_did(0xF190).expect_positive()
        assert len(vin_resp.data) == 17


def test_clear_and_verify_no_confirmed_dtc(bench, step):
    bcm = bench.uds("bcm")

    with step("Clear all DTCs and verify none remain confirmed"):
        bcm.clear_dtc().expect_positive()
        dtc_resp = bcm.read_dtc(subfunction=0x02, status_mask=0x08).expect_positive()
        confirmed = [d for d in dtc_resp.parse_dtcs() if d.confirmed]
        assert not confirmed, f"Unexpected confirmed DTCs: {confirmed}"
