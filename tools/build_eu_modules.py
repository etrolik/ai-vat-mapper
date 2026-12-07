"""Generate the EU-27 country modules (all except the hand-built PL, DE and IE).

Inputs (both official data, committed to the repo):
  countries/_sources/tedb_2026-12-06.json        - TEDB snapshot (tools/tedb_fetch.py)
  countries/_sources/tedb_changes_2025_2026.json - category rate changes with effective dates

Output for each country: countries/<CC>/country.json and tax_codes.csv.

What is official and what is not:
  * Rates (standard / reduced / super-reduced / parking) and the 2025-2026
    changes come from TEDB and, for the big changes, were cross-checked on the
    national tax authority website (see NATIONAL_SOURCES).
  * Keyword hints are derived automatically from TEDB category descriptions.
  * Return boxes: VERIFIED against the official national return form/guidance for the
    countries in tools/return_forms.py (FORMS); GENERIC for the rest (UNVERIFIABLE lists why).
  * Domestic reverse charge categories are well-known examples only (indicative).

Run:  python tools/build_eu_modules.py
"""

from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from return_forms import FORMS, UNVERIFIABLE, verified_box  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "countries" / "_sources"
SNAPSHOT_DATE = "2026-12-06"
CHECKED_ON = "2026-12-06"
TEDB_URL = "https://ec.europa.eu/taxation_customs/tedb/"
TEDB_WS = "https://ec.europa.eu/taxation_customs/tedb/ws/"
HAND_BUILT = {"PL", "DE", "IE"}
WINDOW_START = "2025-01-01"  # date-dependent rules are generated for changes from this date

# Rate entries that TEDB lists but that apply only to specific regions / are not VAT.
REGIONAL_CATEGORY = "Special reduced rate for specific regions"
EXCLUDED_DEFAULTS = {("ES", 7.0)}  # TEDB comment: "VAT - Canary Islands" (IGIC area, outside EU VAT)

# Keyword groups: TEDB category (prefix) -> English keywords used by the rule layer / mock.
KEYWORD_GROUPS = [
    ("food", ["Foodstuffs"], ["food products", "foodstuffs", "groceries", "bread", "milk"]),
    ("water", ["Supply of water"], ["water supply", "drinking water"]),
    ("pharma", ["Pharmaceutical products"], ["pharmaceutical", "medicines"]),
    ("medical", ["Medical equipment"], ["medical equipment", "wheelchair"]),
    ("passenger", ["Transport of passengers"], ["passenger transport", "bus ticket", "train ticket"]),
    ("books", ["Supply, including on loan by libraries, of books"], ["printed books", "textbook", "e-book"]),
    ("press", ["Newspapers", "Periodicals"], ["newspaper", "magazine", "periodical"]),
    ("culture", ["Admission to shows"], ["cinema", "theatre", "concert", "museum"]),
    ("sport_events", ["Admission to sporting events"], ["sporting event"]),
    ("sport_facilities", ["Use of sporting facilities"], ["gym membership", "sports facilit"]),
    ("hotel", ["Accommodation provided in hotels"], ["hotel", "accommodation", "guesthouse"]),
    ("restaurant", ["Restaurant and catering"], ["restaurant", "catering"]),
    ("hair", ["Hairdressing"], ["hairdress"]),
    ("electricity", ["Supply of electricity"], ["electricity"]),
    ("gas", ["Supply of natural gas"], ["natural gas"]),
    ("heating", ["Supply of district heating"], ["district heating"]),
    ("bicycles", ["Bicycles"], ["bicycle"]),
    ("shoe_repair", ["Minor repairs of shoes"], ["shoe repair"]),
    ("clothing_repair", ["Minor repairs of clothing"], ["clothing repair", "tailoring"]),
    ("care", ["Domestic care services"], ["home care", "elderly care"]),
    ("child_seats", ["Children’s car seats", "Children's car seats"], ["child car seat"]),
    ("plants", ["Live plants"], ["cut flowers", "ornamental plants"]),
    ("solar", ["Supply and installation of solar panels"], ["solar panel", "photovoltaic"]),
    ("cleaning", ["Window cleaning and cleaning in private households"], ["household cleaning", "window cleaning"]),
    ("renovation", ["The renovation and repair of private dwellings"], ["dwelling renovation", "home renovation"]),
    ("agri", ["Supply of goods and services of a kind normally intended for use in agricultural"], ["fertiliser", "fertilizer", "seeds for sowing"]),
    ("art", ["Supply of works of art"], ["work of art", "antiques"]),
    ("broadcast", ["Reception of radio and television"], ["tv licence", "broadcasting licence"]),
    ("authors", ["Supply of services by writers, composers"], ["author royalties", "performing artist"]),
    ("waste", ["Supply of services provided in connection with street cleaning"], ["refuse collection", "waste collection"]),
    ("funeral", ["Supply of services by undertakers"], ["funeral"]),
    ("firewood", ["Wood used as firewood", "Until 1 January 2030: Wood used as firewood"], ["firewood"]),
    ("social_housing", ["Provision, construction, renovation and alteration of housing"], ["social housing"]),
]

GENERIC_EXEMPT = [
    "insurance", "credit intermediation", "financial service", "granting of credit",
    "medical treatment", "residential letting", "exempt under",
]
GENERIC_STANDARD_KEYWORDS = [
    "laptop", "it hardware", "furniture", "consulting", "software", "components", "machinery",
    "steel", "advertising", "marketing", "legal services", "accounting", "office supplies",
]
CONSTRUCTION = ["construction services", "construction work", "subcontractor", "drywall"]
SCRAP = ["scrap metal", "waste metal", "scrap"]

# National tax-authority / official pages used to cross-check the 2025-2026 changes.
NATIONAL_SOURCES = {
    "AT": ["https://www.bmf.gv.at/rechtsnews/steuern-rechtsnews/aktuelle-infos-und-erlaesse/fachinformationen---umsatzsteuer/umsatzsteuersenkung-auf-ausgewaehlte-nahrungsmittel.html",
           "https://www.usp.gv.at/aktuelles/newsliste/neuer_ustsatz.html"],
    "BE": ["https://www.ejustice.just.fgov.be/eli/arrete/2026/02/14/2026001322/justel"],
    "EE": ["https://www.emta.ee/ariklient/maksud-ja-tasumine/kaibemaks/kaibemaksumaarad-ja-maksuvaba-kaive/uldine-kaibemaksumaar",
           "https://www.emta.ee/ariklient/maksud-ja-tasumine/kaibemaks"],
    "FI": ["https://www.vero.fi/en/businesses-and-corporations/taxes-and-charges/vat/rates-of-vat/"],
    "LT": ["https://www.vmi.lt/evmi/lengvatinis-12-proc.-pvm-tarifas-19-str.-"],
    "RO": ["https://static.anaf.ro/static/10/Anaf/AsistentaContribuabili_r/Cotele_de_TVA_09.2025.pdf"],
    "SE": ["https://www.skatteverket.se/foretag/moms/saljavarorochtjanster/momssatserochundantagfranmoms.4.58d555751259e4d66168000409.html",
           "https://data.riksdagen.se/dokumentstatus/hdc320260225sku9.html"],
}

# Country metadata. tedb = code used by TEDB (Greece: EL). return_name is for orientation only.
META = {
    "AT": dict(en="Austria", pl="Austria", adj="Austrian", cur="EUR", ret="UVA – Umsatzsteuervoranmeldung (U30)",
               ex=["versicherung", "kreditvermittlung"], drc=CONSTRUCTION + SCRAP + ["bauleistung"],
               drc_msg="Possible domestic reverse charge in Austria (e.g. construction services passed to a construction contractor, scrap – § 19 Abs. 1a ff. UStG 1994). Conditions apply – check."),
    "BE": dict(en="Belgium", pl="Belgia", adj="Belgian", cur="EUR", ret="Periodic VAT return (déclaration TVA / btw-aangifte)",
               ex=["assurance", "verzekering"], drc=CONSTRUCTION + ["travaux immobiliers", "werk in onroerende staat"],
               drc_msg="Possible domestic reverse charge in Belgium (works on immovable property for a VAT-registered contractor filing periodic returns). Conditions apply – check."),
    "BG": dict(en="Bulgaria", pl="Bułgaria", adj="Bulgarian", cur="EUR", ret="VAT return (справка-декларация по ЗДДС)",
               ex=[], drc=SCRAP + ["cereals", "waste"],
               drc_msg="Possible domestic reverse charge in Bulgaria (e.g. waste/scrap, certain cereals and industrial crops). Conditions apply – check."),
    "CY": dict(en="Cyprus", pl="Cypr", adj="Cypriot", cur="EUR", ret="VAT return (VAT 4)",
               ex=[], drc=CONSTRUCTION + SCRAP,
               drc_msg="Possible domestic reverse charge in Cyprus (construction services, scrap metal). Conditions apply – check."),
    "CZ": dict(en="Czechia", pl="Czechy", adj="Czech", cur="CZK", ret="VAT return (přiznání k DPH) + control statement",
               ex=["pojisten"], drc=CONSTRUCTION + SCRAP + ["stavebni prace"],
               drc_msg="Possible domestic reverse charge in Czechia (construction and assembly works, scrap/waste – § 92a ff. ZDPH). Conditions apply – check."),
    "DK": dict(en="Denmark", pl="Dania", adj="Danish", cur="DKK", ret="VAT return (momsangivelse)",
               ex=["forsikring"], drc=SCRAP + ["mobile phones"],
               drc_msg="Possible domestic reverse charge in Denmark (e.g. scrap metal, mobile phones above thresholds). Conditions apply – check."),
    "EE": dict(en="Estonia", pl="Estonia", adj="Estonian", cur="EUR", ret="VAT return (KMD)",
               ex=["kindlustus"], drc=SCRAP + ["immovable property", "real estate"],
               drc_msg="Possible domestic reverse charge in Estonia (e.g. metal scrap, taxable immovable property supplies, investment gold). Conditions apply – check."),
    "GR": dict(en="Greece", pl="Grecja", adj="Greek", cur="EUR", ret="Periodic VAT return (F2)", tedb="EL",
               ex=[], drc=[], drc_msg=""),
    "ES": dict(en="Spain", pl="Hiszpania", adj="Spanish", cur="EUR", ret="VAT return (Modelo 303)",
               ex=["seguro"], drc=CONSTRUCTION + SCRAP + ["ejecucion de obra"],
               drc_msg="Possible domestic reverse charge in Spain (inversión del sujeto pasivo – e.g. certain building works, scrap, gold, mobile phones). Conditions apply – check."),
    "FI": dict(en="Finland", pl="Finlandia", adj="Finnish", cur="EUR", ret="VAT return (OmaVero periodic tax return)",
               ex=["vakuutus"], drc=CONSTRUCTION + SCRAP + ["rakentamispalvelu"],
               drc_msg="Possible domestic reverse charge in Finland (construction services to a construction-service buyer, scrap metal). Conditions apply – check."),
    "FR": dict(en="France", pl="Francja", adj="French", cur="EUR", ret="VAT return (CA3)",
               ex=["assurance"], drc=CONSTRUCTION + ["sous-traitance", "sous traitance"],
               drc_msg="Possible domestic reverse charge in France (autoliquidation – construction subcontracting in the building sector). Conditions apply – check."),
    "HR": dict(en="Croatia", pl="Chorwacja", adj="Croatian", cur="EUR", ret="VAT return (obrazac PDV)",
               ex=["osiguranj"], drc=CONSTRUCTION + SCRAP,
               drc_msg="Possible domestic reverse charge in Croatia (construction services, scrap/waste). Conditions apply – check."),
    "HU": dict(en="Hungary", pl="Węgry", adj="Hungarian", cur="HUF", ret="VAT return (áfabevallás)",
               ex=["biztositas"], drc=CONSTRUCTION + SCRAP,
               drc_msg="Possible domestic reverse charge in Hungary (building/construction services subject to building permit, scrap/waste). Conditions apply – check."),
    "IT": dict(en="Italy", pl="Włochy", adj="Italian", cur="EUR", ret="Periodic VAT communication (LIPE) / annual VAT return",
               ex=["assicura"], drc=CONSTRUCTION + SCRAP + ["subappalto"],
               drc_msg="Possible domestic reverse charge in Italy (inversione contabile – construction subcontracting, cleaning/installation services in buildings, scrap). Conditions apply – check."),
    "LT": dict(en="Lithuania", pl="Litwa", adj="Lithuanian", cur="EUR", ret="VAT return (FR0600)",
               ex=["draudim"], drc=CONSTRUCTION + SCRAP + ["timber"],
               drc_msg="Possible domestic reverse charge in Lithuania (e.g. construction works by subcontractors, scrap metal, timber). Conditions apply – check."),
    "LU": dict(en="Luxembourg", pl="Luksemburg", adj="Luxembourg", cur="EUR", ret="VAT return (déclaration TVA, eCDF)",
               ex=["assurance"], drc=[], drc_msg=""),
    "LV": dict(en="Latvia", pl="Łotwa", adj="Latvian", cur="EUR", ret="VAT return (PVN deklarācija)",
               ex=["apdrosin"], drc=CONSTRUCTION + SCRAP + ["timber", "mobile phones"],
               drc_msg="Possible domestic reverse charge in Latvia (construction services, timber, scrap metal, mobile phones and some electronics). Conditions apply – check."),
    "MT": dict(en="Malta", pl="Malta", adj="Maltese", cur="EUR", ret="VAT return", ex=[], drc=[], drc_msg=""),
    "NL": dict(en="Netherlands", pl="Holandia", adj="Dutch", cur="EUR", ret="VAT return (btw-aangifte)",
               ex=["verzekering"], drc=CONSTRUCTION + SCRAP + ["onderaanneming"],
               drc_msg="Possible domestic reverse charge in the Netherlands (verleggingsregeling – construction subcontracting, scrap). Conditions apply – check."),
    "PT": dict(en="Portugal", pl="Portugalia", adj="Portuguese", cur="EUR", ret="Periodic VAT return (declaração periódica do IVA)",
               ex=["seguro"], drc=CONSTRUCTION + SCRAP + ["construcao civil"],
               drc_msg="Possible domestic reverse charge in Portugal (autoliquidação – construction services to a VAT-registered customer, scrap/waste). Conditions apply – check."),
    "RO": dict(en="Romania", pl="Rumunia", adj="Romanian", cur="RON", ret="VAT return (decont de TVA, D300)",
               ex=["asigurar"], drc=SCRAP + ["cereals", "timber", "mobile phones"],
               drc_msg="Possible domestic reverse charge in Romania (taxare inversă – e.g. cereals, timber, scrap/waste, mobile phones). Conditions apply – check."),
    "SE": dict(en="Sweden", pl="Szwecja", adj="Swedish", cur="SEK", ret="VAT return (momsdeklaration)",
               ex=["forsakring"], drc=CONSTRUCTION + SCRAP + ["byggtjanst", "mobile phones"],
               drc_msg="Possible domestic reverse charge in Sweden (omvänd betalningsskyldighet – construction services to a construction company, scrap, mobile phones). Conditions apply – check."),
    "SI": dict(en="Slovenia", pl="Słowenia", adj="Slovenian", cur="EUR", ret="VAT return (DDV-O)",
               ex=["zavarovan"], drc=CONSTRUCTION + SCRAP,
               drc_msg="Possible domestic reverse charge in Slovenia (construction services, scrap/waste). Conditions apply – check."),
    "SK": dict(en="Slovakia", pl="Słowacja", adj="Slovak", cur="EUR", ret="VAT return (daňové priznanie k DPH) + control statement",
               ex=["poistenie"], drc=CONSTRUCTION + SCRAP + ["mobile phones"],
               drc_msg="Possible domestic reverse charge in Slovakia (construction works, scrap metal, mobile phones above thresholds). Conditions apply – check."),
}

# Extra notes / items we could not verify, per country.
EXTRA_UNVERIFIED = {
    "FR": ["TEDB shows electricity/natural gas leaving the 5.5% list on 2026-03-01 (TEDB snapshots only, not cross-checked nationally): such lines are left at the standard rate and flagged by keyword."],
    "BG": ["Currency set to EUR (euro adoption on 1 Jan 2026); informational only, not tax content."],
    "GR": ["Folder code GR; Greek VAT numbers and TEDB use 'EL'. Island rates (17% etc.) are not modelled."],
    "PT": ["Madeira (22%) and Azores (16%) standard rates are listed in TEDB but not modelled; this module covers mainland Portugal."],
    "AT": ["The 19% rate for Jungholz and Mittelberg (TEDB regional rate) is not modelled."],
    "ES": ["Canary Islands (IGIC 7%), Ceuta and Melilla are outside the EU VAT area and not modelled."],
    "SE": ["Food rate 6% is temporary (1 Apr 2026 – 31 Dec 2027, Riksdagen SkU9). The 12% rule from 2028-01-01 assumes the law is not changed again."],
}

GENERIC_UNVERIFIED = [
    "Return boxes: generic mapping (return_boxes_verified = false) – not checked against the national return form.",
    "Domestic reverse charge: only well-known categories, as keyword hints; national conditions are not modelled.",
    "Domestic zero rates: TEDB reports them together with exemptions ('EXEMPTED'); the 0% domestic code is a placeholder to be confirmed per product.",
    "Keyword hints are derived from TEDB category descriptions (English). Product/CN-code level splits are flagged, not decided.",
]

BOX_TEXT = {
    ("sale", "domestic"): ("[generic] Output VAT – domestic supplies at {r}% (taxable base + VAT)", "[ogólne] VAT należny – sprzedaż krajowa {r}%"),
    ("sale", "domestic_zero"): ("[generic] Domestic 0% supplies (only where national law provides)", "[ogólne] Sprzedaż krajowa 0% (tylko gdy przewiduje to prawo krajowe)"),
    ("sale", "exempt"): ("[generic] Exempt supplies", "[ogólne] Sprzedaż zwolniona"),
    ("sale", "wdt"): ("[generic] Intra-EU supplies of goods (+ EC Sales List)", "[ogólne] WDT (+ informacja podsumowująca)"),
    ("sale", "export"): ("[generic] Exports outside the EU", "[ogólne] Eksport towarów"),
    ("sale", "art_28b_sale"): ("[generic] B2B services to EU customers, Art. 44/196 (+ EC Sales List)", "[ogólne] Usługi B2B dla firm z UE, art. 44/196 (+ informacja podsumowująca)"),
    ("sale", "oss"): ("OSS (separate return)", "OSS (osobna deklaracja)"),
    ("sale", "domestic_reverse_charge"): ("[generic] Domestic reverse charge – supplies (no VAT charged)", "[ogólne] Krajowe odwrotne obciążenie – sprzedaż (bez VAT)"),
    ("purchase", "domestic"): ("[generic] Input VAT – domestic purchases", "[ogólne] VAT naliczony – zakupy krajowe"),
    ("purchase", "wnt"): ("[generic] Intra-EU acquisitions: output VAT + input VAT", "[ogólne] WNT: VAT należny + naliczony"),
    ("purchase", "import_services_28b"): ("[generic] Reverse charge – services from EU suppliers: output + input VAT", "[ogólne] Import usług z UE: VAT należny + naliczony"),
    ("purchase", "import_services_third"): ("[generic] Reverse charge – services from non-EU suppliers: output + input VAT", "[ogólne] Import usług spoza UE: VAT należny + naliczony"),
    ("purchase", "domestic_reverse_charge"): ("[generic] Domestic reverse charge – purchases: output + input VAT", "[ogólne] Krajowe odwrotne obciążenie – zakupy: VAT należny + naliczony"),
    ("purchase", "import_goods"): ("[generic] Import VAT (customs or postponed accounting where available)", "[ogólne] VAT z importu towarów (cło lub rozliczenie w deklaracji, jeśli dostępne)"),
}


def tag(rate: float) -> str:
    return f"{rate:g}".replace(".", "_")


def day_before(iso: str) -> str:
    return (date.fromisoformat(iso) - timedelta(days=1)).isoformat()


def pl_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def load_json(name: str) -> dict:
    return json.loads((SOURCES / name).read_text(encoding="utf-8"))


def current_rates(rows: list[dict], cc: str) -> tuple[float, dict[float, set[str]], dict[str, set[float]]]:
    """Return (standard, {rate: {types}}, {category: {rates}}) without regional/non-VAT rows."""
    standard = None
    rate_types: dict[float, set[str]] = {}
    categories: dict[str, set[float]] = {}
    for row in rows:
        rtype, value = row["type"], row["rate"]
        if rtype in ("EXEMPTED", "NOT_APPLICABLE", "OUT_OF_SCOPE") or value is None:
            continue
        cats = [c for c in row["categories"] if not c.startswith(REGIONAL_CATEGORY)]
        if rtype == "DEFAULT":
            if (cc, value) in EXCLUDED_DEFAULTS:
                continue
            standard = value
            continue
        if not cats:  # regional-only row (e.g. Corsica, Madeira, Jungholz)
            continue
        rate_types.setdefault(value, set()).add(rtype)
        for c in cats:
            categories.setdefault(c, set()).add(value)
    if standard is None:
        raise ValueError(f"No standard rate for {cc}")
    return standard, rate_types, categories


def group_rates(categories: dict[str, set[float]], prefixes: list[str]) -> set[float]:
    rates: set[float] = set()
    for cat, values in categories.items():
        if any(cat.startswith(p) for p in prefixes):
            rates |= values
    return rates


def build_country(cc: str, snapshot: dict, changes: list[dict]) -> None:
    meta = META[cc]
    tedb_cc = meta.get("tedb", cc)
    rows = snapshot["countries"][tedb_cc]
    standard, rate_types, categories = current_rates(rows, tedb_cc)
    reduced = sorted(rate_types, reverse=True)

    my_changes = [c for c in changes if c["country"] == tedb_cc and c["effective_from"] >= WINDOW_START]
    historical: dict[float, str] = {}  # rate -> valid_to
    standard_history = []
    change_notes = []
    for ch in my_changes:
        if ch["category"] == "__STANDARD__":
            old = ch["before"][0]
            standard_history.append({"rate": old, "valid_to": day_before(ch["effective_from"])})
            historical[old] = day_before(ch["effective_from"])
            change_notes.append(f"Standard rate {old:g}% -> {ch['after'][0]:g}% from {ch['effective_from']}.")

    # --- rate rules from keyword groups -------------------------------------------------
    rate_rules: list[dict] = []
    review_rules: list[dict] = []
    for group_id, prefixes, keywords in KEYWORD_GROUPS:
        now = group_rates(categories, prefixes)
        if group_id == "press" and not now:
            now = group_rates(categories, ["Supply, including on loan by libraries, of books"])
        dated = [
            ch for ch in my_changes
            if ch["category"] != "__STANDARD__" and any(ch["category"].startswith(p) for p in prefixes)
        ]
        # Aggregate per effective date over all TEDB categories of the group, so that a
        # category that TEDB merely RENAMED (old name removed, new name added) is not a change.
        by_date: dict[str, tuple[set, set]] = {}
        for ch in dated:
            b, a = by_date.setdefault(ch["effective_from"], (set(), set()))
            b.update(ch["before"])
            a.update(ch["after"])
        # Date-dependent rule: one rate before, one rate after.
        for eff, (b, a) in sorted(by_date.items()):
            before = sorted(b)
            after = sorted(a)
            if before == after:
                continue  # rename only
            if len(before) == 1 and not after and before[0] in now:
                continue  # still listed at the same rate under another category name
            if len(before) == 1 and not after:
                # TEDB no longer lists the category at a reduced rate: we do NOT assume the
                # standard rate - the old rate is kept until the change and later lines are flagged.
                old_rate = before[0]
                rate_rules.append({"rate": old_rate, "valid_to": day_before(eff), "keywords": keywords,
                                   "source": "TEDB change " + eff})
                if old_rate not in rate_types and old_rate != standard:
                    historical[old_rate] = max(historical.get(old_rate, ""), day_before(eff))
                review_rules.append({
                    "id": f"{cc.lower()}_{group_id}_delisted",
                    "patterns": keywords,
                    "message": f"{meta['en']}: from {eff} TEDB no longer lists this category at {old_rate:g}% – new rate not verified (standard rate?) – check manually.",
                })
                change_notes.append(f"{group_id}: {old_rate:g}% until {day_before(eff)}; not listed at a reduced rate from {eff} (unverified).")
                continue
            if len(before) == 1 and len(after) == 1:
                new_rate = after[0]
                old_rate = before[0]
                if old_rate == new_rate:
                    continue
                valid_to_new = None
                if cc == "SE" and group_id == "food":
                    valid_to_new = "2027-12-31"
                rule_new = {"rate": new_rate, "valid_from": eff, "keywords": keywords,
                            "source": "TEDB change " + eff}
                if valid_to_new:
                    rule_new["valid_to"] = valid_to_new
                rate_rules.append(rule_new)
                rate_rules.append({"rate": old_rate, "valid_to": day_before(eff), "keywords": keywords,
                                   "source": "TEDB change " + eff})
                if old_rate not in rate_types and old_rate != standard:
                    historical[old_rate] = max(historical.get(old_rate, ""), day_before(eff))
                change_notes.append(
                    f"{group_id}: {old_rate:g}% -> {new_rate:g}% from {eff}" + (f" (until {valid_to_new})" if valid_to_new else "") + "."
                )
                if valid_to_new:
                    rate_rules.append({"rate": old_rate, "valid_from": "2028-01-01", "keywords": keywords,
                                       "source": "Riksdagen SkU9: temporary cut ends 2027-12-31"})
            elif len(after) > 1:
                change_notes.append(f"{group_id}: from {eff} split across {', '.join(f'{r:g}%' for r in after)} (was {', '.join(f'{r:g}%' for r in before) or 'standard'}).")
        if any(r.get("keywords") == keywords for r in rate_rules):
            continue
        if len(now) == 1:
            rate_rules.append({"rate": next(iter(now)), "keywords": keywords, "source": "TEDB category"})
        elif len(now) > 1:
            listed = ", ".join(f"{r:g}%" for r in sorted(now, reverse=True))
            review_rules.append({
                "id": f"{cc.lower()}_{group_id}_split",
                "patterns": keywords,
                "message": f"{meta['en']}: TEDB lists this category at several rates ({listed}) – the rate depends on the exact product (CN code) – check manually.",
            })
    if cc == "FR" and not any(r["id"].startswith("fr_electricity") for r in review_rules):
        review_rules.append({
            "id": "fr_energy_change",
            "patterns": ["electricity", "natural gas"],
            "message": "France: TEDB shows electricity/natural gas removed from the 5.5% list from 2026-03-01 – rate not cross-checked nationally, check manually.",
        })

    # --- rates list -----------------------------------------------------------------------
    labels = {"REDUCED_RATE": "reduced", "SUPER_REDUCED_RATE": "super-reduced", "PARKING_RATE": "parking"}
    rates = [{"rate": standard, "label": "standard rate"}]
    for r in reduced:
        kinds = " / ".join(labels[t] for t in sorted(rate_types[r], key=lambda t: list(labels).index(t)))
        entry = {"rate": r, "label": f"{kinds} rate"}
        first_from = next((ch["effective_from"] for ch in my_changes if r in ch["after"] and r not in ch["before"] and ch["effective_from"] > WINDOW_START and not any(r in c2["before"] for c2 in my_changes)), None)
        if first_from and cc in ("AT",):
            entry["valid_from"] = first_from
            entry["label"] += f" (from {first_from})"
        rates.append(entry)
    for r, valid_to in sorted(historical.items(), reverse=True):
        rates.append({"rate": r, "label": f"former rate (until {valid_to})", "valid_to": valid_to})
    rates.append({"rate": 0, "label": "0%: exports, intra-EU supplies, reverse-charge/out-of-scope lines; domestic zero-rating only where national law provides"})

    # --- catalog --------------------------------------------------------------------------
    drc_enabled = bool(meta["drc"])
    rows_out = []

    verified = cc in FORMS
    form = FORMS.get(cc)

    def add(code, rate, side, treatment, en, pl, notes="", valid_from="", valid_to="", box_rate=None):
        if verified:
            if treatment == "domestic_zero" and form["S0"] is None:
                return  # the official return has no separate domestic 0% line -> no code
            boxes = verified_box(cc, side, treatment, rate, historical=bool(valid_to))
        else:
            box_en, _box_pl = BOX_TEXT[(side, treatment)]
            boxes = box_en.format(r=f"{box_rate if box_rate is not None else rate:g}")
        rows_out.append({
            "code": f"{cc}-{code}", "rate": f"{rate:g}", "side": side, "treatment": treatment,
            "description_en": en, "description_pl": pl,
            "return_boxes": boxes,
            "notes": notes, "valid_from": valid_from, "valid_to": valid_to,
        })

    sale_rates = [standard] + reduced
    for r in sale_rates:
        kind = "standard rate" if r == standard else "reduced rate"
        kind_pl = "stawka podstawowa" if r == standard else "stawka obniżona"
        vf = next((e.get("valid_from", "") for e in rates if e["rate"] == r and "valid_from" in e), "")
        add(f"S{tag(r)}", r, "sale", "domestic", f"Domestic supply at {r:g}% ({kind})", f"Sprzedaż krajowa {r:g}% ({kind_pl})",
            "Rate from TEDB; check the product category", valid_from=vf)
    for r, vt in sorted(historical.items(), reverse=True):
        add(f"S{tag(r)}", r, "sale", "domestic", f"Domestic supply at {r:g}% (former rate, until {vt})",
            f"Sprzedaż krajowa {r:g}% (dawna stawka, do {pl_date(vt)})", "Only for supplies before the rate change", valid_to=vt)
    add("S0", 0, "sale", "domestic_zero", "Domestic supply at 0% (only where national law provides a zero rate)",
        "Sprzedaż krajowa 0% (tylko gdy prawo krajowe przewiduje stawkę 0%)", "Placeholder – zero-rated categories not verified per product")
    add("EXM", 0, "sale", "exempt", "Exempt supply (Art. 132/135 VAT Directive + national law)",
        "Sprzedaż zwolniona (art. 132/135 dyrektywy VAT + prawo krajowe)", "E.g. financial services, insurance, medical care")
    add("WDT", 0, "sale", "wdt", "Intra-Community supply of goods (Art. 138 VAT Directive)",
        "Wewnątrzwspólnotowa dostawa towarów (art. 138 dyrektywy VAT)", "Customer VAT ID required; EC Sales List")
    add("EXP", 0, "sale", "export", "Export of goods outside the EU (Art. 146 VAT Directive)",
        "Eksport towarów poza UE (art. 146 dyrektywy VAT)", "Export evidence required")
    add("B2BEU", 0, "sale", "art_28b_sale", "B2B services to an EU business customer – reverse charge at the customer (Art. 44/196)",
        "Usługi B2B dla firmy z UE – odwrotne obciążenie u nabywcy (art. 44/196)", "EC Sales List")
    add("OSS", 0, "sale", "oss", "EU B2C distance sales (OSS) – not determined by this tool",
        "Sprzedaż wysyłkowa B2C w UE (OSS) – wymaga osobnego rozliczenia", "Always sent to manual review")
    if drc_enabled:
        add("DRC-S", 0, "sale", "domestic_reverse_charge", "Domestic reverse charge – supplier side (indicative categories)",
            "Krajowe odwrotne obciążenie – strona dostawcy (kategorie orientacyjne)", "Invoice without VAT; customer accounts for VAT – conditions apply")
    for r in sale_rates:
        vf = next((e.get("valid_from", "") for e in rates if e["rate"] == r and "valid_from" in e), "")
        add(f"P{tag(r)}", r, "purchase", "domestic", f"Domestic purchase at {r:g}% (input VAT)", f"Zakup krajowy {r:g}% – VAT naliczony", valid_from=vf)
    for r, vt in sorted(historical.items(), reverse=True):
        add(f"P{tag(r)}", r, "purchase", "domestic", f"Domestic purchase at {r:g}% (former rate, until {vt})",
            f"Zakup krajowy {r:g}% (dawna stawka, do {pl_date(vt)})", "Only for purchases before the rate change", valid_to=vt)
    for r in sale_rates:
        vf = next((e.get("valid_from", "") for e in rates if e["rate"] == r and "valid_from" in e), "")
        add(f"ACQ{tag(r)}", r, "purchase", "wnt", f"Intra-Community acquisition of goods at {r:g}%",
            f"Wewnątrzwspólnotowe nabycie towarów {r:g}%", "Self-assessed output VAT, deductible as input VAT", valid_from=vf)
    add("RCEU", standard, "purchase", "import_services_28b", "Services from an EU supplier – reverse charge (Art. 44/196)",
        "Usługi od dostawcy z UE – odwrotne obciążenie (art. 44/196)", "Customer accounts for VAT")
    add("RCNE", standard, "purchase", "import_services_third", "Services from a non-EU supplier – reverse charge",
        "Usługi od dostawcy spoza UE – odwrotne obciążenie", "Customer accounts for VAT")
    if drc_enabled:
        add("DRC-P", standard, "purchase", "domestic_reverse_charge", "Domestic reverse charge – purchases received (indicative categories)",
            "Krajowe odwrotne obciążenie – zakupy (kategorie orientacyjne)", "Customer accounts for VAT – conditions apply")
    add("IMP", standard, "purchase", "import_goods", "Import of goods from outside the EU (import VAT)",
        "Import towarów spoza UE (VAT z importu)", "Simplified – always flagged for review")

    folder = ROOT / "countries" / cc
    folder.mkdir(parents=True, exist_ok=True)
    fields = ["code", "rate", "side", "treatment", "description_en", "description_pl", "return_boxes", "notes", "valid_from", "valid_to"]
    with (folder / "tax_codes.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows_out)

    hints = [kw for rule in rate_rules if rule["rate"] != standard for kw in rule["keywords"][:2]]
    sources = [TEDB_URL, TEDB_WS] + NATIONAL_SOURCES.get(cc, [])
    if verified:
        coverage_word = "detailed"
        return_name = form["form"]
        boxes_note = (f"Boxes checked against the official {form['form']} ({form['version']}). "
                      f"{form['note']} Checked {form.get('checked_on', CHECKED_ON)}; forms change – check before use.")
        boxes_source = {"form": form["form"], "version": form["version"], "url": form["url"],
                        "additional_sources": form["additional_sources"],
                        "checked_on": form.get("checked_on", CHECKED_ON)}
        unverified = list(GENERIC_UNVERIFIED[1:])
        if form["S0"] is None:
            unverified[1] = ("Domestic 0% code omitted: the official return has no separate line for domestic 0% supplies "
                             "(exports / intra-EU supplies have their own codes).")
        unverified.insert(0, "Return boxes: verified against the official form named in return_boxes_source, at code level; "
                             "special cases (partial exemption, corrections, margin schemes, regional rates) are not mapped.")
        check_text = (f"Rates come from the EU TEDB database (checked {CHECKED_ON}); return boxes were checked against the "
                      f"official {form['form']} on {form.get('checked_on', CHECKED_ON)}. Verify product classification, "
                      "national conditions and the current form version with the tax authority or a local adviser before any real use.")
    else:
        coverage_word = "indicative"
        return_name = f"{meta['ret']} – name for orientation only; box mapping is generic"
        boxes_note = ("Generic mapping by VAT treatment – the official national return form could not be verified: "
                      + UNVERIFIABLE.get(cc, "not checked."))
        boxes_source = {"form": None, "url": None, "checked_on": CHECKED_ON, "reason_not_verified": UNVERIFIABLE.get(cc, "")}
        unverified = list(GENERIC_UNVERIFIED)
        unverified[0] = GENERIC_UNVERIFIED[0] + " Reason: " + UNVERIFIABLE.get(cc, "not checked.")
        check_text = (f"Indicative only. Rates come from the EU TEDB database (checked {CHECKED_ON}); return boxes are generic. "
                      f"Verify rates, product classification and the {meta['en']} VAT return with the national tax authority "
                      "or a local adviser before any real use.")
    config = {
        "_comment": f"Country module for {meta['en']} ({coverage_word} return boxes). GENERATED by tools/build_eu_modules.py from official TEDB data – edit the generator, not this file.",
        "code": cc,
        "name_en": meta["en"],
        "name_pl": meta["pl"],
        "adjective_en": meta["adj"],
        "currency": meta["cur"],
        "return_name": return_name,
        "catalog": "tax_codes.csv",
        "sample_invoices": "",
        "coverage": coverage_word,
        "return_boxes_verified": verified,
        "return_boxes_note": boxes_note,
        "return_boxes_source": boxes_source,
        "standard_rate": standard,
        "standard_rate_history": standard_history,
        "rates": rates,
        "rates_source": {
            "url": TEDB_URL,
            "checked_on": CHECKED_ON,
            "tedb_situation_on": SNAPSHOT_DATE,
            "tedb_snapshot": f"countries/_sources/tedb_{SNAPSHOT_DATE}.json",
            "tedb_country_code": tedb_cc,
            "additional_sources": sources[1:],
            "nationally_cross_checked": bool(NATIONAL_SOURCES.get(cc)),
            "changes_2025_2026": change_notes,
            "note": "Rates as notified to the European Commission (TEDB). Regional rates are not modelled.",
        },
        "check_before_use": check_text,
        "unverified": unverified + EXTRA_UNVERIFIED.get(cc, []),
        "legal_refs": {
            "art_28b_sale": "Art. 44 and 196 VAT Directive (B2B services – reverse charge at the customer)",
            "wdt": "Art. 138 VAT Directive (intra-Community supply)",
            "wnt": "Art. 2(1)(b) and 20 VAT Directive (intra-Community acquisition)",
            "export": "Art. 146 VAT Directive (export)",
            "import_services_28b": "Art. 196 VAT Directive (reverse charge, EU supplier)",
            "import_services_third": "Art. 44 VAT Directive + national reverse charge (non-EU supplier)",
            "domestic_reverse_charge": "Art. 199 / 199a VAT Directive + national law" if drc_enabled else "not modelled",
            "exempt": "Art. 132 and 135 VAT Directive + national law (exemptions)",
        },
        "b2b_services_rule_label": "Art. 44 VAT Directive",
        "exempt_patterns": GENERIC_EXEMPT + meta["ex"],
        "exempt_message": f"Description suggests an exempt supply (e.g. financial or insurance services, Art. 132/135 VAT Directive) – confirm under {meta['adj']} law and check any option to tax.",
        "domestic_reverse_charge": (
            {"enabled": True, "patterns": meta["drc"], "message": meta["drc_msg"]} if drc_enabled
            else {"enabled": False, "message": f"Domestic reverse charge not modelled for {meta['en']} in this module."}
        ),
        "local_review_rules": review_rules,
        "rate_rules": rate_rules,
        "standard_rate_keywords": GENERIC_STANDARD_KEYWORDS,
        "reduced_rate_hint_patterns": hints[:12],
    }
    (folder / "country.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{cc}: standard {standard:g}, reduced {', '.join(f'{r:g}' for r in reduced) or '-'}, "
          f"historical {', '.join(f'{r:g}' for r in historical) or '-'}, codes {len(rows_out)}, "
          f"rate rules {len(rate_rules)}, split rules {len(review_rules)}, boxes {coverage_word}")


def main() -> None:
    snapshot = load_json(f"tedb_{SNAPSHOT_DATE}.json")
    changes = load_json("tedb_changes_2025_2026.json")["changes"]
    for cc in sorted(META):
        if cc in HAND_BUILT:
            continue
        build_country(cc, snapshot, changes)


if __name__ == "__main__":
    main()
