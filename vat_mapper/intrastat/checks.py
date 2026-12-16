"""Line-level Intrastat validation with severity and root-cause category."""

from __future__ import annotations

import re

import pandas as pd

from vat_mapper.intrastat.reference import (
    EU27, INCOTERMS, LEGACY_INCOTERMS, NATURE_CODES, TRANSPORT_CODES, UNKNOWN_VAT_ID, VALID_PARTNERS,
    check_vat_id, cn8_sample, country_rule, national_currency, vat_prefix,
)
from vat_mapper.cn import nomenclature as cnn

ERROR, WARNING, INFO = "ERROR", "WARNING", "INFO"
MATERIAL = "Material master"
PARTNER = "Business partner master"
DOCUMENT = "Transactional document"
CUSTOMIZING = "Customizing / mapping"
PROCESS = "Process (OTC vs STP)"
THRESHOLD = "Threshold & obligation"
ROOT_CAUSES = [MATERIAL, PARTNER, DOCUMENT, CUSTOMIZING, PROCESS, THRESHOLD]

# check_id -> (title, root cause, severity, where to fix in a typical ERP)
CHECKS: dict[str, tuple[str, str, str, str]] = {
    "CN8_MISSING": ("CN8 commodity code missing", MATERIAL, ERROR, "Material master: foreign trade data (SAP: commodity code / STAWN)"),
    "CN8_FORMAT": ("CN8 code not 8 digits", MATERIAL, ERROR, "Material master: commodity code maintained with wrong length or chapter only"),
    "CN8_NOT_IN_SAMPLE": ("CN year of the reference period not bundled (format checked only)", MATERIAL, INFO, "Check against the Combined Nomenclature of the reference year"),
    "CN8_NOT_IN_CN": ("CN8 code does not exist in the Combined Nomenclature of the reference year", MATERIAL, ERROR, "Material master commodity code (SAP: MARC-STAWN / foreign trade data per plant; Oracle: item category set / commodity code) - maintain a valid CN8 of the reference year"),
    "CN8_EXPIRED": ("CN8 code expired at the annual CN change (deleted from the CN of the reference year)", MATERIAL, ERROR, "Material master commodity code (SAP: MARC-STAWN; Oracle: commodity code) - replace with the successor code from the CN correlation table before the January declaration"),
    "CN8_NOT_YET_VALID": ("CN8 code of next year's CN used in an earlier reference period", MATERIAL, ERROR, "Material master commodity code changed too early (SAP: MARC-STAWN; Oracle: commodity code) - use the code valid in the reference period"),
    "CN8_CHANGES_NEXT_YEAR": ("CN8 code is deleted in next year's CN - maintain the successor before January", MATERIAL, INFO, "Material master commodity code (SAP: MARC-STAWN; Oracle: commodity code) - plan the update with the CN correlation table"),
    "CN8_INCONSISTENT": ("Same material reported with different CN8 codes", MATERIAL, WARNING, "Material master per plant / company code holds different commodity codes"),
    "SUPP_UNIT_MISSING": ("Supplementary unit quantity missing where CN8 requires it", MATERIAL, ERROR, "Material master: alternative unit of measure / supplementary unit conversion"),
    "SUPP_UNIT_NOT_EXPECTED": ("Supplementary quantity reported for CN8 without supplementary unit", MATERIAL, INFO, "Remove supplementary quantity or check CN8"),
    "NET_MASS_MISSING": ("Net mass zero or missing", MATERIAL, ERROR, "Material master: net weight per base unit (SAP: NTGEW) or delivery weight"),
    "NET_MASS_OUTLIER": ("Implausible kg per unit vs other lines with the same CN8", MATERIAL, WARNING, "Material master weight unit (g vs kg) or unit-of-measure conversion"),
    "VAT_ID_MISSING": ("Partner VAT ID missing on dispatch", PARTNER, ERROR, "Customer master VAT registration number (SAP: STCEG) or ship-to VAT ID"),
    "VAT_ID_FORMAT": ("Partner VAT ID has invalid format", PARTNER, ERROR, "Customer/vendor master VAT registration number"),
    "VAT_ID_CHECKSUM": ("Partner VAT ID fails the national check digit (likely typo)", PARTNER, ERROR, "Customer / vendor master VAT registration number (SAP: KNA1-STCEG / LFA1-STCEG or ship-to; Oracle: party tax profile registration number) - correct the typo"),
    "VAT_ID_VIES_INVALID": ("Partner VAT ID not valid in VIES", PARTNER, ERROR, "Customer master VAT registration number (SAP: KNA1-STCEG / ship-to; Oracle: party tax profile) - obtain the customer's valid EU VAT ID; without it the zero rate of the intra-EU supply and the EC Sales List line are at risk (vendors: LFA1-STCEG)"),
    "VAT_ID_VIES_UNAVAILABLE": ("VIES could not confirm the partner VAT ID (service unavailable) - re-check later", PARTNER, INFO, "Repeat the VIES check; keep the format / check-digit result until then"),
    "VAT_ID_COUNTRY": ("Partner VAT ID prefix differs from partner country", PARTNER, WARNING, "Check ship-to vs sold-to; partner country = destination of goods, VAT ID = acquirer's ID"),
    "VAT_ID_UNKNOWN": ("Partner VAT ID reported as unknown (QV999999999999)", PARTNER, INFO, "Use only when the acquirer's VAT ID is genuinely unknown"),
    "PARTNER_SAME_AS_REPORTING": ("Partner country equals reporting country", DOCUMENT, ERROR, "Domestic movement or wrong ship-to / plant country on the document"),
    "PARTNER_NOT_EU": ("Partner country not an EU Member State / XI", DOCUMENT, ERROR, "Extra-EU trade is reported via customs, not Intrastat (GB -> customs, NI -> XI)"),
    "PARTNER_CODE_EL": ("Country code EL used instead of GR", CUSTOMIZING, ERROR, "Map VAT prefix EL to country code GR"),
    "ORIGIN_MISSING_DISPATCH": ("Country of origin missing on dispatch", MATERIAL, ERROR, "Material master country of origin (SAP: HERKL) - mandatory on dispatches since 2022"),
    "ORIGIN_MISSING_ARRIVAL": ("Country of origin missing on arrival", DOCUMENT, WARNING, "Purchase order / goods receipt or vendor info record origin (collected nationally on arrivals)"),
    "ORIGIN_FORMAT": ("Country of origin not a 2-letter code", MATERIAL, ERROR, "Material master country of origin"),
    "NOT_MISSING": ("Nature of transaction missing", CUSTOMIZING, ERROR, "Customizing: business transaction type determination per item category / movement type"),
    "NOT_INVALID": ("Nature of transaction not a valid 2-digit code (Reg. 2020/1197)", CUSTOMIZING, ERROR, "Customizing still using legacy 1-digit codes or wrong mapping"),
    "NOT_FLOW_MISMATCH": ("Nature of transaction inconsistent with flow / process", PROCESS, WARNING, "Item category / movement type mapping (returns, processing, consignment)"),
    "NOT_PRIVATE_WITH_VAT": ("NoT 12 (private consumer) but partner has a VAT ID", CUSTOMIZING, WARNING, "B2B sale should use 11; check customer classification"),
    "STO_NOT": ("Stock transfer without suitable nature of transaction", PROCESS, ERROR, "Stock transport order item category -> business transaction type"),
    "STO_INTRA_ENTITY_11": ("Intra-entity stock transfer reported as sale (NoT 11)", PROCESS, WARNING, "Transfer of own goods: national guidance differs (often 31; e.g. DK uses 11)"),
    "STO_ZERO_VALUE": ("Stock transfer without value", PROCESS, ERROR, "Intercompany STO pricing / statistical value determination (cost or transfer price)"),
    "DELIVERY_TERMS_MISSING": ("Delivery terms missing where collected", PARTNER, WARNING, "Incoterms default on customer / vendor master or sales / purchase order"),
    "DELIVERY_TERMS_INVALID": ("Delivery terms not an Incoterms 2020 code", PARTNER, WARNING, "Legacy Incoterms (e.g. DAT/DDU) in master data"),
    "TRANSPORT_MISSING": ("Mode of transport missing where collected", CUSTOMIZING, WARNING, "Shipping type -> mode of transport mapping / foreign trade header data"),
    "TRANSPORT_INVALID": ("Mode of transport not in 1-9 (6 unused)", CUSTOMIZING, ERROR, "Shipping type mapping"),
    "VALUE_ZERO": ("Invoice / statistical value zero or missing", DOCUMENT, ERROR, "Free-of-charge items need a value (NoT 34); check pricing / billing"),
    "VALUE_NEGATIVE": ("Negative value (credit note)", PROCESS, ERROR, "Returned goods: NoT 21 in the opposite flow; price-only credit notes are generally not reported"),
    "CURRENCY_MISSING": ("Currency missing", DOCUMENT, ERROR, "Document currency not extracted"),
    "FX_MISSING": ("Currency conversion to national currency missing", CUSTOMIZING, ERROR, "Exchange-rate type for Intrastat (often the VAT rate) not applied in the extract"),
    "DUPLICATE_LINE": ("Duplicate line (same document, line, CN8, value)", DOCUMENT, ERROR, "Extract joins billing with deliveries twice, or the same document was extracted twice"),
    "DATE_MISSING": ("Document date missing or unreadable", DOCUMENT, ERROR, "Reporting period cannot be determined"),
    "FLOW_INVALID": ("Flow not arrival/dispatch", CUSTOMIZING, ERROR, "Flow determination in the extract"),
    "NO_PHYSICAL_MOVEMENT": ("No physical movement in reporting country (chain / triangulation)", PROCESS, ERROR, "Intermediary in a triangular deal does not report Intrastat - exclude"),
    "TRIANGULATION_CHECK": ("Triangulation flag - confirm the goods physically moved to/from the reporting country", PROCESS, INFO, "Chain transaction: only the moving supply's physical flow is reported"),
    "REPAIR_EXCLUDED": ("Goods for / after repair - excluded from Intrastat since 2022", PROCESS, WARNING, "Repair orders should be excluded from the Intrastat extract (verify national guidance)"),
    "ESL_FLAG_MISMATCH": ("Intra-EU dispatch (NoT 11) not flagged for EC Sales List", PROCESS, WARNING, "VAT tax code on the billing document is not an intra-EU supply code"),
    "VAT_CODE_MISSING": ("VAT tax code missing on the document", CUSTOMIZING, INFO, "Tax code determination; needed for ESL / VAT return reconciliation"),
    "RETURN_PROCESS_NOT": ("Return process line without NoT 21", PROCESS, WARNING, "Returns order (OTC) / return to vendor (STP) movement types should map to NoT 21"),
    "FLOW_DOC_TYPE_MISMATCH": ("Flow in the file contradicts the document / transaction type", CUSTOMIZING, ERROR, "Flow determination in the extract: billing types / goods-issue movement types (SAP VBRK-FKART, MSEG-BWART 641/643, 122) = dispatch; goods receipts / customer returns (101, 651) = arrival; Oracle MOVEMENT_TYPE vs DOCUMENT_SOURCE_TYPE"),
    "SERVICE_LINE": ("Service / non-goods line in the Intrastat extract", PROCESS, INFO, "Filter service items (no material, no commodity code) out of the Intrastat extract selection"),
}

# Polish titles and where-to-fix texts for the checks added in v3.6.1 (EN stays the primary language)
CHECK_TEXT_PL: dict[str, tuple[str, str]] = {
    "FLOW_DOC_TYPE_MISMATCH": ("Kierunek w pliku jest sprzeczny z typem dokumentu / transakcji", "Ustalanie kierunku w ekstrakcie: typy faktur / ruchy wydania (SAP VBRK-FKART, MSEG-BWART 641/643, 122) = wywóz; przyjęcia / zwroty od klientów (101, 651) = przywóz; Oracle MOVEMENT_TYPE vs DOCUMENT_SOURCE_TYPE"),
    "SERVICE_LINE": ("Usługa / pozycja niebędąca towarem w ekstrakcie Intrastat", "Wyłącz usługi (bez materiału i kodu CN) z selekcji ekstraktu Intrastat"),
    "CN8_NOT_IN_SAMPLE": ("Rok CN okresu sprawozdawczego nie jest dołączony (sprawdzono tylko format)", "Sprawdź kod w Nomenklaturze Scalonej roku okresu sprawozdawczego"),
    "CN8_NOT_IN_CN": ("Kod CN8 nie istnieje w Nomenklaturze Scalonej roku okresu sprawozdawczego", "Kod towaru w kartotece materiałowej (SAP: MARC-STAWN / dane handlu zagranicznego per zakład; Oracle: zestaw kategorii / kod towaru) - wprowadź prawidłowy kod CN8 z danego roku"),
    "CN8_EXPIRED": ("Kod CN8 wygasł przy corocznej zmianie CN (usunięty z CN roku okresu sprawozdawczego)", "Kod towaru w kartotece materiałowej (SAP: MARC-STAWN; Oracle: kod towaru) - zastąp kodem następczym z tabeli korelacji CN przed deklaracją za styczeń"),
    "CN8_NOT_YET_VALID": ("Kod CN8 z przyszłorocznej CN użyty we wcześniejszym okresie", "Kod towaru w kartotece materiałowej zmieniony za wcześnie (SAP: MARC-STAWN; Oracle: kod towaru) - użyj kodu obowiązującego w okresie sprawozdawczym"),
    "CN8_CHANGES_NEXT_YEAR": ("Kod CN8 zostanie usunięty z CN w przyszłym roku - wprowadź kod następczy przed styczniem", "Kod towaru w kartotece materiałowej (SAP: MARC-STAWN; Oracle: kod towaru) - zaplanuj zmianę wg tabeli korelacji CN"),
    "VAT_ID_CHECKSUM": ("NIP VAT UE partnera ma błędną cyfrę kontrolną (prawdopodobnie literówka)", "Numer VAT w kartotece klienta / dostawcy (SAP: KNA1-STCEG / LFA1-STCEG lub odbiorca; Oracle: profil podatkowy strony) - popraw literówkę"),
    "VAT_ID_VIES_INVALID": ("NIP VAT UE partnera nieaktywny w VIES", "Numer VAT w kartotece klienta (SAP: KNA1-STCEG / odbiorca; Oracle: profil podatkowy strony) - uzyskaj ważny numer VAT UE nabywcy; bez niego stawka 0% WDT i pozycja w informacji podsumowującej są zagrożone (dostawcy: LFA1-STCEG)"),
    "VAT_ID_VIES_UNAVAILABLE": ("VIES nie potwierdził numeru (usługa niedostępna) - sprawdź ponownie później", "Powtórz sprawdzenie w VIES; do tego czasu obowiązuje wynik kontroli formatu i cyfry kontrolnej"),
}

_COLUMNS = ["check_id", "title", "severity", "root_cause", "row_id", "document_id", "line_no", "reporting_country",
            "flow", "field", "value", "message", "where_to_fix"]

PROCESSING_NOT = {"41", "42", "51", "52"}
RETURN_NOT = {"21", "22", "23"}
STO_OK_NOT = {"11", "31", "32", "34", "41", "42", "51", "52", "99"}


def _blank(value) -> bool:
    return value is None or (isinstance(value, float) and pd.isna(value)) or (isinstance(value, str) and not value.strip())


class _Collector:
    def __init__(self):
        self.rows: list[dict] = []

    def add(self, check_id: str, row, field: str = "", value="", message: str = "", severity: str | None = None):
        title, cause, default_sev, fix = CHECKS[check_id]
        self.rows.append({
            "check_id": check_id, "title": title, "severity": severity or default_sev, "root_cause": cause,
            "row_id": getattr(row, "row_id", None), "document_id": getattr(row, "document_id", ""),
            "line_no": getattr(row, "line_no", ""), "reporting_country": getattr(row, "reporting_country", ""),
            "flow": getattr(row, "flow", ""), "field": field, "value": "" if _blank(value) else str(value),
            "message": message or title, "where_to_fix": fix,
        })

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=_COLUMNS)


def add_national_value(lines: pd.DataFrame) -> pd.DataFrame:
    """Value in the reporting country's currency: value_national, else invoice_value * fx_rate, else same currency."""
    frame = lines.copy()
    nat = frame["reporting_country"].map(national_currency)
    same = frame["currency"].eq(nat) | frame["currency"].eq("")
    converted = frame["invoice_value"] * frame["fx_rate"]
    frame["national_currency"] = nat
    frame["value_nat"] = frame["value_national"].where(frame["value_national"].notna(), converted)
    frame["value_nat"] = frame["value_nat"].where(frame["value_nat"].notna(), frame["invoice_value"].where(same))
    frame["period"] = frame["document_date"].dt.strftime("%Y-%m")
    return frame


def _vies_status(vies: dict | None, vat: str) -> tuple[str, str]:
    """(status, request_date) of a VIES result given as ViesResult or dict; ("", "") when not checked."""
    if not vies:
        return "", ""
    res = vies.get(vat)
    if res is None:
        return "", ""
    get = res.get if isinstance(res, dict) else (lambda k, d="": getattr(res, k, d))
    return str(get("status", "") or ""), str(get("request_date", "") or "")


def _fmt_codes(pairs) -> str:
    return ", ".join(c + (" (partly)" if p else "") for c, p in pairs) or "see the CN correlation table"


def validate_lines(lines: pd.DataFrame, vies: dict | None = None) -> pd.DataFrame:
    """Run every line-level check. lines = normalize_lines(...).frame. Returns a findings DataFrame.
    vies: optional {normalised VAT ID: ViesResult or dict(status=VALID/INVALID/ERROR, request_date=...)} from vat_mapper.vatid.vies."""
    from vat_mapper.vatid.checksum import CHECKSUM_ERROR, validate as vat_offline  # lazy: vatid imports intrastat.reference

    out = _Collector()
    if lines is None or lines.empty:
        return out.frame()
    frame = add_national_value(lines)

    for row in frame.itertuples(index=False):
        flow, rc, pc = row.flow, row.reporting_country, row.partner_country
        rule = country_rule(rc) or {}
        dispatch, arrival = flow == "dispatch", flow == "arrival"
        nat_ = str(row.nature_of_transaction or "")

        if getattr(row, "doc_kind", "") == "service":
            out.add("SERVICE_LINE", row, "document_type", getattr(row, "document_type", ""))
            continue
        if flow not in ("arrival", "dispatch"):
            out.add("FLOW_INVALID", row, "flow", flow)
        derived = getattr(row, "flow_derived", "")
        if derived and getattr(row, "flow_source", "") == "file" and derived != flow:
            src = {"document_type": "document type", "process": "process", "ship": "ship-from / ship-to"}.get(getattr(row, "flow_derived_from", ""), "")
            out.add("FLOW_DOC_TYPE_MISMATCH", row, "flow", flow, f"Flow '{flow}' in the file, but the {src} indicates '{derived}'")
        if pd.isna(row.document_date):
            out.add("DATE_MISSING", row, "document_date")

        # --- material master ---
        negative = row.invoice_value is not None and not pd.isna(row.invoice_value) and row.invoice_value < 0
        cn = row.cn8
        if _blank(cn):
            out.add("CN8_MISSING", row, "cn8")
        elif not re.fullmatch(r"\d{8}", cn):
            out.add("CN8_FORMAT", row, "cn8", cn, f"CN8 '{cn}' must have exactly 8 digits")
        else:
            year = int(row.document_date.year) if not pd.isna(row.document_date) else 2026
            res = cnn.check_code(cn, year)
            unit = None
            if res.status == cnn.YEAR_NOT_BUNDLED:
                out.add("CN8_NOT_IN_SAMPLE", row, "cn8", cn, f"CN {year} is not bundled (CN {'/'.join(map(str, cnn.BUNDLED_YEARS))} are); CN8 {cn} format checked only")
            elif res.status == cnn.NOT_IN_CN:
                hint = f"; codes with the same HS6: {', '.join(res.similar[:5])}" if res.similar else f"; no CN {year} code starts with {cn[:6]}"
                out.add("CN8_NOT_IN_CN", row, "cn8", cn, f"CN8 {cn} does not exist in CN {year}{hint}")
            elif res.status == cnn.EXPIRED:
                out.add("CN8_EXPIRED", row, "cn8", cn, f"CN8 {cn} was deleted from CN {year}; successor(s): {_fmt_codes(res.successors)}")
            elif res.status == cnn.NOT_YET_VALID:
                out.add("CN8_NOT_YET_VALID", row, "cn8", cn, f"CN8 {cn} exists only from CN {year + 1}; in {year} use: {_fmt_codes(res.predecessors)}")
            else:
                unit = res.su
                if res.next_year_successors:
                    out.add("CN8_CHANGES_NEXT_YEAR", row, "cn8", cn, f"CN8 {cn} is deleted in CN {year + 1}; successor(s): {_fmt_codes(res.next_year_successors)}")
            if unit is not None and not negative:
                qty = row.supplementary_qty
                if unit and (qty is None or pd.isna(qty) or qty <= 0):
                    out.add("SUPP_UNIT_MISSING", row, "supplementary_qty", qty, f"CN8 {cn} requires supplementary unit '{unit}'")
                elif not unit and qty is not None and not pd.isna(qty) and qty > 0:
                    out.add("SUPP_UNIT_NOT_EXPECTED", row, "supplementary_qty", qty)
        mass = row.net_mass_kg
        if not negative and (mass is None or pd.isna(mass) or mass <= 0):
            has_su = row.supplementary_qty is not None and not pd.isna(row.supplementary_qty) and row.supplementary_qty > 0
            out.add("NET_MASS_MISSING", row, "net_mass_kg", mass,
                    "Net mass missing (some Member States waive it when a supplementary unit is reported)" if has_su else "",
                    WARNING if has_su else None)

        # --- partner / country ---
        if pc == "EL":
            out.add("PARTNER_CODE_EL", row, "partner_country", pc)
        elif pc and pc == rc:
            out.add("PARTNER_SAME_AS_REPORTING", row, "partner_country", pc)
        elif pc not in VALID_PARTNERS:
            out.add("PARTNER_NOT_EU", row, "partner_country", pc, f"Partner country '{pc or '(blank)'}' is not EU-27/XI")
        vat = row.partner_vat_id
        if dispatch:
            if _blank(vat):
                out.add("VAT_ID_MISSING", row, "partner_vat_id")
            elif vat == UNKNOWN_VAT_ID:
                out.add("VAT_ID_UNKNOWN", row, "partner_vat_id", vat)
        if not _blank(vat) and vat != UNKNOWN_VAT_ID:
            ok, reason = check_vat_id(vat)
            if not ok:
                out.add("VAT_ID_FORMAT", row, "partner_vat_id", vat, f"VAT ID {vat}: {reason}", ERROR if dispatch else WARNING)
            else:
                if dispatch and pc in VALID_PARTNERS and vat[:2] != vat_prefix(pc):
                    out.add("VAT_ID_COUNTRY", row, "partner_vat_id", vat, f"VAT prefix {vat[:2]} vs partner country {pc}")
                off = vat_offline(vat)
                if off.status == CHECKSUM_ERROR:
                    out.add("VAT_ID_CHECKSUM", row, "partner_vat_id", vat, f"VAT ID {vat}: the {off.country} check digit does not match (typo?)",
                            ERROR if dispatch else WARNING)
                else:
                    v_status, v_date = _vies_status(vies, off.vat_id)
                    if v_status == "INVALID":
                        out.add("VAT_ID_VIES_INVALID", row, "partner_vat_id", vat,
                                f"VIES: {vat} is not valid (checked {v_date[:10] or 'now'})" + ("" if dispatch else " - informative on arrivals"),
                                ERROR if dispatch else WARNING)
                    elif v_status == "ERROR":
                        out.add("VAT_ID_VIES_UNAVAILABLE", row, "partner_vat_id", vat)

        origin = row.country_of_origin
        if _blank(origin):
            if dispatch:
                out.add("ORIGIN_MISSING_DISPATCH", row, "country_of_origin")
            elif arrival:
                out.add("ORIGIN_MISSING_ARRIVAL", row, "country_of_origin")
        elif not re.fullmatch(r"[A-Z]{2}", origin):
            out.add("ORIGIN_FORMAT", row, "country_of_origin", origin)

        # --- nature of transaction ---
        if _blank(nat_):
            out.add("NOT_MISSING", row, "nature_of_transaction")
        elif nat_ not in NATURE_CODES:
            out.add("NOT_INVALID", row, "nature_of_transaction", nat_)
        else:
            proc = row.process
            if nat_ == "12" and not _blank(vat) and vat != UNKNOWN_VAT_ID:
                out.add("NOT_PRIVATE_WITH_VAT", row, "nature_of_transaction", nat_)
            if proc == "OTC" and dispatch and nat_ in RETURN_NOT - {"22", "23"}:
                out.add("NOT_FLOW_MISMATCH", row, "nature_of_transaction", nat_, "Sales dispatch coded as return (21) - should be 11, or 22/23 for replacements")
            if proc == "STP" and arrival and nat_ == "21":
                out.add("NOT_FLOW_MISMATCH", row, "nature_of_transaction", nat_, "Purchase receipt coded as return (21) - should be 11")
            if proc in ("OTC", "STP") and nat_ in PROCESSING_NOT:
                out.add("NOT_FLOW_MISMATCH", row, "nature_of_transaction", nat_, f"Processing code {nat_} on a {proc} document - check subcontracting flag")
        if row.process == "RET" and nat_ != "21":
            out.add("RETURN_PROCESS_NOT", row, "nature_of_transaction", nat_)
        if row.process == "STO":
            if _blank(nat_) or nat_ not in STO_OK_NOT:
                out.add("STO_NOT", row, "nature_of_transaction", nat_, f"Stock transfer with NoT '{nat_ or '(blank)'}'")
            elif nat_ == "11" and row.same_legal_entity is True:
                out.add("STO_INTRA_ENTITY_11", row, "nature_of_transaction", nat_)
            if row.value_nat is None or pd.isna(row.value_nat) or row.value_nat == 0:
                out.add("STO_ZERO_VALUE", row, "invoice_value", row.invoice_value)
        if row.process == "REP" or re.search(r"\brepair|reparatur|naprawa", str(row.description or ""), re.I):
            out.add("REPAIR_EXCLUDED", row, "process", row.process)

        # --- delivery terms / transport (where the reporting country collects them) ---
        if rule.get("delivery_terms_collected"):
            if _blank(row.delivery_terms):
                out.add("DELIVERY_TERMS_MISSING", row, "delivery_terms", "", f"{rc} collects delivery terms")
        if not _blank(row.delivery_terms) and row.delivery_terms not in INCOTERMS:
            legacy = " (legacy Incoterms)" if row.delivery_terms in LEGACY_INCOTERMS else ""
            out.add("DELIVERY_TERMS_INVALID", row, "delivery_terms", row.delivery_terms, f"'{row.delivery_terms}' is not Incoterms 2020{legacy}")
        mot = str(row.mode_of_transport or "")
        if rule.get("mode_of_transport_collected") and _blank(mot):
            out.add("TRANSPORT_MISSING", row, "mode_of_transport", "", f"{rc} collects mode of transport")
        if not _blank(mot) and mot not in TRANSPORT_CODES:
            out.add("TRANSPORT_INVALID", row, "mode_of_transport", mot)

        # --- values ---
        if row.invoice_value is not None and not pd.isna(row.invoice_value) and row.invoice_value < 0:
            out.add("VALUE_NEGATIVE", row, "invoice_value", row.invoice_value)
        elif row.process != "STO" and (row.invoice_value is None or pd.isna(row.invoice_value) or row.invoice_value == 0):
            out.add("VALUE_ZERO", row, "invoice_value", row.invoice_value)
        if _blank(row.currency):
            out.add("CURRENCY_MISSING", row, "currency")
        elif row.national_currency and row.currency != row.national_currency and (row.value_nat is None or pd.isna(row.value_nat)):
            out.add("FX_MISSING", row, "currency", row.currency, f"{row.currency} -> {row.national_currency}: no exchange rate or converted value")

        # --- chain / triangulation ---
        sf, st = row.ship_from_country, row.ship_to_country
        if sf and st and rc and rc not in (sf, st):
            out.add("NO_PHYSICAL_MOVEMENT", row, "ship_from_country", f"{sf}->{st}", f"Goods move {sf} -> {st}, not to/from {rc}")
        elif row.triangulation is True:
            out.add("TRIANGULATION_CHECK", row, "triangulation", "Y")

        # --- VAT link ---
        if dispatch and nat_ == "11" and row.esl_flag is False and row.process != "REP":
            out.add("ESL_FLAG_MISMATCH", row, "esl_flag", "N", f"VAT code '{row.vat_tax_code}' not reported in ESL")
        if _blank(row.vat_tax_code) and row.process in ("OTC", "STP"):
            out.add("VAT_CODE_MISSING", row, "vat_tax_code")

    # --- dataset-level checks ---
    key = ["document_id", "line_no", "cn8", "invoice_value", "flow"]
    dup = frame[frame.duplicated(key, keep="first")]
    for row in dup.itertuples(index=False):
        out.add("DUPLICATE_LINE", row, "document_id", row.document_id)

    valid_mat = frame[(frame["material_id"] != "") & frame["cn8"].str.fullmatch(r"\d{8}")]
    multi = valid_mat.groupby("material_id")["cn8"].nunique()
    for material in multi[multi > 1].index:
        sub = valid_mat[valid_mat["material_id"] == material]
        counts = sub["cn8"].value_counts()
        codes = ", ".join(sorted(counts.index))
        majority = counts.index[0] if counts.iloc[0] > counts.iloc[1] else None
        for row in sub.itertuples(index=False):
            if row.cn8 != majority:
                out.add("CN8_INCONSISTENT", row, "cn8", row.cn8, f"Material {material} has CN8 {codes}")

    per_unit = frame[(frame["net_mass_kg"] > 0) & (frame["supplementary_qty"] > 0)].copy()
    if not per_unit.empty:
        per_unit["kg_per_unit"] = per_unit["net_mass_kg"] / per_unit["supplementary_qty"]
        med = per_unit.groupby("cn8")["kg_per_unit"].transform("median")
        cnt = per_unit.groupby("cn8")["kg_per_unit"].transform("size")
        ratio = per_unit["kg_per_unit"] / med
        bad = per_unit[(cnt >= 3) & ((ratio > 5) | (ratio < 0.2))]
        for row, r in zip(bad.itertuples(index=False), ratio[bad.index]):
            out.add("NET_MASS_OUTLIER", row, "net_mass_kg", row.net_mass_kg,
                    f"{row.kg_per_unit:.3f} kg/unit is {r:.1f}x the median for CN8 {row.cn8}")
    result = out.frame()
    order = {ERROR: 0, WARNING: 1, INFO: 2}
    return result.sort_values(["severity", "row_id"], key=lambda s: s.map(order) if s.name == "severity" else s,
                              kind="stable").reset_index(drop=True)


def summarize_findings(findings: pd.DataFrame) -> pd.DataFrame:
    if findings.empty:
        return pd.DataFrame(columns=["root_cause", "severity", "check_id", "title", "lines"])
    return (findings.groupby(["root_cause", "severity", "check_id", "title"], as_index=False)
            .agg(lines=("row_id", "nunique")).sort_values(["root_cause", "severity", "lines"], ascending=[True, True, False]))
