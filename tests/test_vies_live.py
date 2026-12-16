"""Optional live smoke test against the real EC VIES REST API - run manually:

    VIES_LIVE=1 python -m pytest tests/test_vies_live.py -q
    VIES_LIVE=1 VIES_REQUESTER=<your EU VAT ID> python -m pytest tests/test_vies_live.py -q   # also checks the consultation number

Skipped by default so the normal test run never touches the network.
"""

from __future__ import annotations

import os

import pytest

from vat_mapper.vatid.vies import ERROR, INVALID, VALID, ViesClient

pytestmark = pytest.mark.skipif(os.environ.get("VIES_LIVE") != "1", reason="live VIES test: set VIES_LIVE=1")


def test_live_vies():
    client = ViesClient()
    status = client.status()
    assert status["error"] == "" and status["countries"], status
    requester = os.environ.get("VIES_REQUESTER", "")
    known = client.check("IE6388047V", requester=requester)  # Google Ireland Ltd - published VAT ID
    if known.status == ERROR:
        pytest.skip(f"VIES / Irish service unavailable: {known.error_code}")
    assert known.status == VALID and known.request_date
    if requester:
        assert known.consultation_number
    fake = client.check("DE123456788")  # synthetic number with a correct check digit
    assert fake.status in (INVALID, ERROR)
