"""Download VAT rates from the European Commission's TEDB web service.

TEDB ("Taxes in Europe Database", DG TAXUD) is the official EU database of
VAT rates notified by the Member States. It has a public SOAP web service:

    WSDL:     https://ec.europa.eu/taxation_customs/tedb/ws/VatRetrievalService.wsdl
    endpoint: https://ec.europa.eu/taxation_customs/tedb/ws/

Usage (no API key, no account needed):

    python tools/tedb_fetch.py 2026-12-06              # all 27 Member States
    python tools/tedb_fetch.py 2026-12-06 --from-xml saved_response.xml

It writes a compact JSON snapshot to countries/_sources/tedb_<date>.json:
rate type, rate value, the category descriptions and comments per country.
CN/CPA code lists are dropped to keep the file small.

Note: TEDB uses "EL" for Greece; this project's folder is countries/GR.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ENDPOINT = "https://ec.europa.eu/taxation_customs/tedb/ws/"
SOAP_ACTION = "urn:ec.europa.eu:taxud:tedb:services:v1:VatRetrievalService/RetrieveVatRates"
NS_MSG = "urn:ec.europa.eu:taxud:tedb:services:v1:IVatRetrievalService"
NS_TYPES = "urn:ec.europa.eu:taxud:tedb:services:v1:IVatRetrievalService:types"
MEMBER_STATES = [
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "ES", "FI", "FR", "HR", "HU",
    "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK",
]
OUT_DIR = Path(__file__).resolve().parent.parent / "countries" / "_sources"


def build_request(situation_on: str, member_states: list[str]) -> bytes:
    codes = "".join(f"<v1:isoCode>{ms}</v1:isoCode>" for ms in member_states)
    envelope = (
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        f'xmlns:urn="{NS_MSG}" xmlns:v1="{NS_TYPES}"><soapenv:Header/><soapenv:Body>'
        f"<urn:retrieveVatRatesReqMsg><v1:memberStates>{codes}</v1:memberStates>"
        f"<v1:situationOn>{situation_on}</v1:situationOn></urn:retrieveVatRatesReqMsg>"
        "</soapenv:Body></soapenv:Envelope>"
    )
    return envelope.encode("utf-8")


def fetch_xml(situation_on: str, member_states: list[str] = MEMBER_STATES) -> bytes:
    request = urllib.request.Request(
        ENDPOINT,
        data=build_request(situation_on, member_states),
        headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{SOAP_ACTION}"'},
    )
    with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310 (fixed official URL)
        return response.read()


def parse(xml_bytes: bytes) -> dict:
    """Group the response by country and (rate type, value)."""
    root = ET.fromstring(xml_bytes)
    t = f"{{{NS_TYPES}}}"
    grouped: dict = {}
    for result in root.iter(f"{t}vatRateResults"):
        ms = result.findtext(f"{t}memberState")
        rate_type = result.findtext(f"{t}rate/{t}type")
        value = result.findtext(f"{t}rate/{t}value")
        key = (rate_type, float(value) if value is not None else None)
        entry = grouped.setdefault(ms, {}).setdefault(
            key, {"situation_on": set(), "categories": set(), "comments": set()}
        )
        entry["situation_on"].add((result.findtext(f"{t}situationOn") or "")[:10])
        category = result.findtext(f"{t}category/{t}description")
        if category:
            entry["categories"].add(" ".join(category.split()))
        comment = result.findtext(f"{t}comment")
        if comment:
            entry["comments"].add(" ".join(comment.split())[:400])
    out = {}
    for ms in sorted(grouped):
        rows = []
        for (rate_type, value), entry in sorted(grouped[ms].items(), key=lambda kv: (kv[0][0], -(kv[0][1] or 0))):
            rows.append(
                {
                    "type": rate_type,
                    "rate": value,
                    "tedb_situation_on": sorted(entry["situation_on"]),
                    "categories": sorted(entry["categories"]),
                    "comments": sorted(entry["comments"]),
                }
            )
        out[ms] = rows
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("situation_on", help="Date, e.g. 2026-12-06")
    parser.add_argument("--from-xml", help="Parse a saved SOAP response instead of calling TEDB")
    args = parser.parse_args(argv)

    xml_bytes = Path(args.from_xml).read_bytes() if args.from_xml else fetch_xml(args.situation_on)
    data = parse(xml_bytes)
    snapshot = {
        "_source": "European Commission, TEDB VAT rates web service (DG TAXUD)",
        "_endpoint": ENDPOINT,
        "_situation_on": args.situation_on,
        "_note": "Compact copy: CN/CPA code lists removed. Rates as notified by Member States.",
        "countries": data,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUT_DIR / f"tedb_{args.situation_on}.json"
    target.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {target} ({len(data)} countries)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
