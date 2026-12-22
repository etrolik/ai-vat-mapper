"""EC Sales List (ESL) aggregation, VAT ID validation, and 3-way reconciliation engine (v3.12.0)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from vat_mapper.esl.rules import (
    CAT_EXCLUDED,
    CAT_GOODS,
    CAT_SERVICES,
    CAT_TRIANGULATION,
    ESL_CATEGORIES,
    ESL_VAT_PREFIXES,
    classify_line,
    form_name_for,
    normalize_country,
    normalize_intrastat_frame,
    normalize_sales_frame,
    vat_prefix_to_iso,
)
from vat_mapper.vatid.checksum import (
    CHECKSUM_ERROR,
    FORMAT_ERROR,
    UNKNOWN,
    normalize as normalize_vat_id,
    validate as validate_vat_id,
)
from vat_mapper.vatid.vies import ERROR as VIES_ERR_STATUS, INVALID as VIES_INV_STATUS, VALID as VIES_VAL_STATUS, ViesClient

BLOCKER_STATUSES: frozenset[str] = frozenset({
    "MISSING_VAT_ID",
    "DOMESTIC_VAT_ID",
    "INVALID_FORMAT",
    "INVALID_CHECKSUM",
    "NON_EU_VAT_ID",
    "VIES_INVALID",
})


@dataclass
class EslFinding:
    code: str
    severity: str               # ERROR / WARNING / INFO
    category: str               # G / S / T / ALL
    amount_impact: float
    documents: str
    vat_id: str
    root_cause_en: str
    root_cause_pl: str
    fix_en: str
    fix_pl: str


@dataclass
class EslResult:
    reporting_country: str
    form_name: str
    lines: pd.DataFrame
    esl_summary: pd.DataFrame
    recon_table: pd.DataFrame
    findings: list[EslFinding] = field(default_factory=list)
    kpis: dict[str, Any] = field(default_factory=dict)
    live_vies_used: bool = False


def _within_tolerance(diff: float, base: float, tol_abs: float, tol_pct: float) -> bool:
    limit = max(float(tol_abs), abs(float(base)) * float(tol_pct))
    return abs(float(diff)) <= limit + 1e-9


def _check_vat_ids(
    lines: pd.DataFrame,
    reporting_country: str,
    live_vies: bool = False,
    requester_vat_id: str = "",
    vies_client: ViesClient | None = None,
    progress=None,
) -> pd.DataFrame:
    """Attach offline (and optional live EC VIES) VAT ID validation columns to classified lines."""
    rep_cc = normalize_country(reporting_country)
    df = lines.copy()

    norm_ids: list[str] = []
    statuses: list[str] = []
    blockers: list[bool] = []
    consults: list[str] = []
    vies_names: list[str] = []

    # First pass: offline validation on every row
    candidates_for_vies: list[str] = []
    for row in df.itertuples(index=False):
        cat = row.esl_category
        raw_vat = str(getattr(row, "customer_vat_id", "") or "").strip()
        cust_cc = normalize_country(getattr(row, "customer_country", ""))
        norm = normalize_vat_id(raw_vat)
        norm_ids.append(norm)

        if cat == CAT_EXCLUDED:
            statuses.append("EXCLUDED")
            blockers.append(False)
            consults.append("")
            vies_names.append("")
            continue

        if not norm:
            statuses.append("MISSING_VAT_ID")
            blockers.append(True)
            consults.append("")
            vies_names.append("")
            continue

        off = validate_vat_id(norm)
        prefix = off.country
        prefix_iso = vat_prefix_to_iso(prefix)

        if prefix_iso == rep_cc:
            statuses.append("DOMESTIC_VAT_ID")
            blockers.append(True)
        elif off.status == FORMAT_ERROR:
            if prefix and prefix not in ESL_VAT_PREFIXES:
                statuses.append("NON_EU_VAT_ID")
            else:
                statuses.append("INVALID_FORMAT")
            blockers.append(True)
        elif off.status == CHECKSUM_ERROR:
            statuses.append("INVALID_CHECKSUM")
            blockers.append(True)
        elif off.status == UNKNOWN or prefix not in ESL_VAT_PREFIXES:
            statuses.append("NON_EU_VAT_ID")
            blockers.append(True)
        elif cust_cc and prefix_iso != cust_cc:
            statuses.append("COUNTRY_MISMATCH")
            blockers.append(False)
            candidates_for_vies.append(norm)
        else:
            statuses.append("OFFLINE_OK")
            blockers.append(False)
            candidates_for_vies.append(norm)

        consults.append("")
        vies_names.append("")

    # Optional second pass: live EC VIES lookup for offline-valid ESL VAT IDs
    if live_vies and candidates_for_vies:
        client = vies_client or ViesClient()
        vies_results = client.check_many(candidates_for_vies, requester=requester_vat_id, progress=progress)
        by_id = {r.vat_id: r for r in vies_results}
        for i, norm in enumerate(norm_ids):
            if statuses[i] not in ("OFFLINE_OK", "COUNTRY_MISMATCH"):
                continue
            vr = by_id.get(norm)
            if vr is None:
                continue
            consults[i] = vr.consultation_number or ""
            vies_names[i] = vr.name or ""
            if vr.status == VIES_VAL_STATUS:
                if statuses[i] == "OFFLINE_OK":
                    statuses[i] = "VIES_VALID"
            elif vr.status == VIES_INV_STATUS:
                statuses[i] = "VIES_INVALID"
                blockers[i] = True
            elif vr.status == VIES_ERR_STATUS:
                if statuses[i] == "OFFLINE_OK":
                    statuses[i] = "VIES_ERROR"

    df["normalized_vat_id"] = norm_ids
    df["vat_id_status"] = statuses
    df["filing_blocker"] = blockers
    df["vies_consultation_number"] = consults
    df["vies_trader_name"] = vies_names
    return df


def aggregate_esl(classified_lines: pd.DataFrame, reporting_country: str) -> pd.DataFrame:
    """Aggregate ESL-reportable lines (G, S, T) by (period, customer_vat_id, esl_category)."""
    rep_cc = normalize_country(reporting_country)
    form = form_name_for(rep_cc)
    cols = [
        "reporting_country", "form_name", "period", "customer_vat_id",
        "customer_country", "esl_category", "line_count", "net_amount",
        "vat_id_status", "filing_blocker", "vies_consultation_number",
    ]
    esl_rows = classified_lines.loc[classified_lines["esl_category"].isin(ESL_CATEGORIES)].copy()
    if esl_rows.empty:
        return pd.DataFrame(columns=cols)

    esl_rows["_key_vat"] = esl_rows["normalized_vat_id"].replace("", "(MISSING)")
    esl_rows["_period"] = esl_rows["period"].astype(str).str.strip().replace("", "—")

    records = []
    for (period, vat_key, cat), grp in esl_rows.groupby(["_period", "_key_vat", "esl_category"], sort=True):
        # Prioritize any blocker status if mixed
        grp_statuses = list(grp["vat_id_status"])
        blocker_flag = bool(grp["filing_blocker"].any())
        status = next((s for s in grp_statuses if s in BLOCKER_STATUSES), grp_statuses[0])
        consult = next((c for c in grp["vies_consultation_number"] if c), "")
        country = next((normalize_country(c) for c in grp["customer_country"] if str(c).strip()), "")
        if not country and vat_key != "(MISSING)":
            country = vat_prefix_to_iso(vat_key[:2])
        records.append({
            "reporting_country": rep_cc,
            "form_name": form,
            "period": period,
            "customer_vat_id": vat_key,
            "customer_country": country,
            "esl_category": cat,
            "line_count": int(len(grp)),
            "net_amount": round(float(grp["net_amount"].sum()), 2),
            "vat_id_status": status,
            "filing_blocker": blocker_flag,
            "vies_consultation_number": consult,
        })

    out = pd.DataFrame(records, columns=cols)
    cat_order = {CAT_GOODS: 0, CAT_SERVICES: 1, CAT_TRIANGULATION: 2}
    out["_ord"] = out["esl_category"].map(cat_order).fillna(9)
    out = out.sort_values(["period", "_ord", "customer_vat_id"]).drop(columns=["_ord"]).reset_index(drop=True)
    return out


def _extract_vat_return_totals(
    vat_return: dict[str, float] | pd.DataFrame | None,
    esl_totals: dict[str, float],
) -> dict[str, float]:
    """Normalize VAT Return totals into {'G': float, 'S': float, 'T': float}."""
    if vat_return is None:
        return dict(esl_totals)
    if isinstance(vat_return, dict):
        return {
            CAT_GOODS: round(float(vat_return.get(CAT_GOODS, vat_return.get("goods", 0.0))), 2),
            CAT_SERVICES: round(float(vat_return.get(CAT_SERVICES, vat_return.get("services", 0.0))), 2),
            CAT_TRIANGULATION: round(float(vat_return.get(CAT_TRIANGULATION, vat_return.get("triangulation", 0.0))), 2),
        }
    if isinstance(vat_return, pd.DataFrame) and not vat_return.empty:
        totals = {CAT_GOODS: 0.0, CAT_SERVICES: 0.0, CAT_TRIANGULATION: 0.0}
        cols_lower = {str(c).strip().lower(): c for c in vat_return.columns}
        cat_col = next((cols_lower[k] for k in ("esl_category", "category", "box", "type") if k in cols_lower), None)
        amt_col = next((cols_lower[k] for k in ("net_amount", "amount", "value", "vat_return", "amount_eur") if k in cols_lower), None)
        if cat_col and amt_col:
            for row in vat_return.itertuples(index=False):
                raw_c = str(getattr(row, cat_col, "")).strip().upper()
                val = float(pd.to_numeric(getattr(row, amt_col, 0.0), errors="coerce") or 0.0)
                if raw_c in ("G", "GOODS", "ICS", "WDT"):
                    totals[CAT_GOODS] += val
                elif raw_c in ("S", "SERVICES", "SERVICE", "B2B_SERVICES"):
                    totals[CAT_SERVICES] += val
                elif raw_c in ("T", "TRIANGULATION", "TRI"):
                    totals[CAT_TRIANGULATION] += val
            return {k: round(v, 2) for k, v in totals.items()}
    return dict(esl_totals)


def _classify_intrastat_lines(
    intrastat_df: pd.DataFrame | None,
    sales_lines: pd.DataFrame,
) -> tuple[dict[str, float], dict[str, list[str]]]:
    """Sum Intrastat Dispatches by ESL category (G/S/T) and collect leaked doc refs for S/T."""
    totals = {CAT_GOODS: 0.0, CAT_SERVICES: 0.0, CAT_TRIANGULATION: 0.0}
    docs_by_cat: dict[str, list[str]] = {CAT_GOODS: [], CAT_SERVICES: [], CAT_TRIANGULATION: []}
    if intrastat_df is None or intrastat_df.empty:
        return totals, docs_by_cat

    idf = normalize_intrastat_frame(intrastat_df)
    doc_to_cat: dict[str, str] = {}
    if not sales_lines.empty and "document_number" in sales_lines.columns:
        for row in sales_lines.itertuples(index=False):
            doc = str(getattr(row, "document_number", "") or "").strip()
            if doc:
                doc_to_cat[doc] = str(getattr(row, "esl_category", CAT_GOODS))

    for row in idf.itertuples(index=False):
        val = float(getattr(row, "invoice_value", 0.0) or 0.0)
        doc = str(getattr(row, "document_number", "") or "").strip()
        stype = str(getattr(row, "supply_type", "") or "").strip().lower()
        cat = CAT_GOODS
        if any(k in stype for k in ("triang", "art_141")) or stype == "t":
            cat = CAT_TRIANGULATION
        elif any(k in stype for k in ("service", "uslug", "rc")) or stype == "s":
            cat = CAT_SERVICES
        elif doc and doc in doc_to_cat and doc_to_cat[doc] in ESL_CATEGORIES:
            cat = doc_to_cat[doc]
        totals[cat] += val
        if doc:
            docs_by_cat[cat].append(doc)

    return {k: round(v, 2) for k, v in totals.items()}, docs_by_cat


def reconcile_three_way(
    lines: pd.DataFrame,
    esl_summary: pd.DataFrame,
    vat_return: dict[str, float] | pd.DataFrame | None = None,
    intrastat_df: pd.DataFrame | None = None,
    tolerance_abs: float = 1.0,
    tolerance_pct: float = 0.01,
) -> tuple[pd.DataFrame, list[EslFinding]]:
    """Run 3-way reconciliation: VAT Return <-> EC Sales List <-> Intrastat Dispatches."""
    esl_totals = {
        cat: round(float(esl_summary.loc[esl_summary["esl_category"] == cat, "net_amount"].sum()), 2)
        if not esl_summary.empty else 0.0
        for cat in ESL_CATEGORIES
    }
    vat_totals = _extract_vat_return_totals(vat_return, esl_totals)
    int_totals, int_docs = _classify_intrastat_lines(intrastat_df, lines)

    findings: list[EslFinding] = []
    recon_rows: list[dict[str, Any]] = []

    # 1. VAT ID filing blockers on ESL lines
    if not lines.empty and "filing_blocker" in lines.columns:
        blocked = lines.loc[lines["filing_blocker"] == True]  # noqa: E712
        for status, grp in blocked.groupby("vat_id_status", sort=True):
            docs = ", ".join(str(d) for d in grp["document_number"].dropna().astype(str).unique() if d)[:120]
            vats = ", ".join(str(v) or "(missing)" for v in grp["normalized_vat_id"].unique())[:100]
            amt = round(float(grp["net_amount"].sum()), 2)
            cats = sorted(grp["esl_category"].unique())
            cat_str = cats[0] if len(cats) == 1 else "ALL"
            findings.append(EslFinding(
                code="ESL_VAT_ID_BLOCKER",
                severity="ERROR",
                category=cat_str,
                amount_impact=amt,
                documents=docs,
                vat_id=vats,
                root_cause_en=(
                    f"{len(grp)} ESL line(s) ({amt:,.2f} EUR) failed VAT ID validation ({status}). "
                    "A valid, active EU VAT ID of the customer is mandatory for zero-rated ICS and ESL filing."
                ),
                root_cause_pl=(
                    f"{len(grp)} pozycji VAT-UE ({amt:,.2f} EUR) nie przeszło walidacji numeru VAT ID ({status}). "
                    "Poprawny i aktywny unijny numer VAT kontrahenta jest obowiązkowy do zastosowania 0% WDT i złożenia VAT-UE."
                ),
                fix_en=(
                    "Verify and correct the customer VAT registration in ERP master data (SAP KNA1-STCEG / Oracle Tax Registration), "
                    "re-verify in EC VIES, and re-extract the ESL report before submission."
                ),
                fix_pl=(
                    "Zweryfikuj i popraw numer VAT kontrahenta w danych podstawowych ERP (SAP KNA1-STCEG / Oracle Tax Registration), "
                    "potwierdź aktywność w EC VIES i wygeneruj ponownie raport VAT-UE przed wysyłką."
                ),
            ))

    # 2. Category-by-category 3-way reconciliation
    for cat in ESL_CATEGORIES:
        v_amt = vat_totals[cat]
        e_amt = esl_totals[cat]
        i_amt = int_totals[cat]
        diff_ve = round(v_amt - e_amt, 2)
        expected_int = cat == CAT_GOODS

        if expected_int:
            diff_ei = round(e_amt - i_amt, 2)
            ve_exact = abs(diff_ve) < 0.005
            ei_exact = abs(diff_ei) < 0.005
            ve_tol = _within_tolerance(diff_ve, max(abs(v_amt), abs(e_amt)), tolerance_abs, tolerance_pct)
            ei_tol = _within_tolerance(diff_ei, max(abs(e_amt), abs(i_amt)), tolerance_abs, tolerance_pct)

            if ve_exact and ei_exact:
                status = "MATCH"
            elif ve_tol and ei_tol:
                status = "TOLERANCE"
            else:
                status = "MISMATCH"

            # Diagnose Goods VAT vs ESL mismatch
            if not ve_exact:
                if ve_tol:
                    findings.append(EslFinding(
                        code="TOLERANCE_VARIANCE",
                        severity="INFO",
                        category=cat,
                        amount_impact=diff_ve,
                        documents="",
                        vat_id="",
                        root_cause_en=f"Goods (G): minor VAT Return vs ESL difference of {diff_ve:,.2f} EUR is within configured tolerance.",
                        root_cause_pl=f"Towary (G): niewielka różnica VAT vs VAT-UE ({diff_ve:,.2f} EUR) mieści się w ustawionej tolerancji.",
                        fix_en="Document rounding/FX variance in month-end close workpaper; no filing adjustment required.",
                        fix_pl="Udokumentuj różnicę zaokrągleń/kursów w pliku zamknięcia miesiąca; korekta deklaracji nie jest wymagana.",
                    ))
                else:
                    findings.append(EslFinding(
                        code="VAT_ESL_MISMATCH",
                        severity="ERROR",
                        category=cat,
                        amount_impact=diff_ve,
                        documents="",
                        vat_id="",
                        root_cause_en=(
                            f"Goods (G): VAT Return ICS box ({v_amt:,.2f} EUR) differs from EC Sales List ({e_amt:,.2f} EUR) "
                            f"by {diff_ve:,.2f} EUR. Typical causes: credit-note/period cutoff mismatch, tax-code mapping error, or missing VAT ID."
                        ),
                        root_cause_pl=(
                            f"Towary (G): pole WDT w deklaracji VAT ({v_amt:,.2f} EUR) różni się od VAT-UE ({e_amt:,.2f} EUR) "
                            f"o {diff_ve:,.2f} EUR. Typowe przyczyny: przesunięcie korekty/okresu, błąd mapowania kodu VAT lub brak VAT ID."
                        ),
                        fix_en="Reconcile SAP/ERP VAT register tax codes for ICS (Art. 138) against ESL selection criteria and check period-end credit notes.",
                        fix_pl="Uzgodnij kody VAT dla WDT (art. 138) w rejestrze ERP z kryteriami raportu VAT-UE i sprawdź faktury korygujące na przełomie okresu.",
                    ))

            # Diagnose Goods ESL vs Intrastat mismatch
            if not ei_exact:
                if ei_tol:
                    findings.append(EslFinding(
                        code="TOLERANCE_VARIANCE",
                        severity="INFO",
                        category=cat,
                        amount_impact=diff_ei,
                        documents="",
                        vat_id="",
                        root_cause_en=f"Goods (G): ESL vs Intrastat Dispatches variance of {diff_ei:,.2f} EUR is within configured tolerance (e.g. ancillary freight/rounding).",
                        root_cause_pl=f"Towary (G): różnica VAT-UE vs Intrastat Wywóz ({diff_ei:,.2f} EUR) mieści się w ustawionej tolerancji (np. fracht/zaokrąglenia).",
                        fix_en="Retain tolerance note in reconciliation pack; verify statistical value vs invoice value rules if recurring.",
                        fix_pl="Zachowaj notatkę o tolerancji w pakiecie uzgodnienia; jeśli się powtarza, sprawdź zasady wartości statystycznej vs fakturowej.",
                    ))
                elif diff_ei > 0:
                    findings.append(EslFinding(
                        code="GOODS_MISSING_FROM_INTRASTAT",
                        severity="ERROR",
                        category=cat,
                        amount_impact=diff_ei,
                        documents="",
                        vat_id="",
                        root_cause_en=(
                            f"Goods (G): EC Sales List ({e_amt:,.2f} EUR) exceeds Intrastat Dispatches ({i_amt:,.2f} EUR) "
                            f"by {diff_ei:,.2f} EUR. Physical ICS dispatches are missing from Intrastat (e.g. incomplete SAP SD/MM foreign trade data, "
                            "missing CN8/net mass, or goods-issue vs invoice period cutoff)."
                        ),
                        root_cause_pl=(
                            f"Towary (G): VAT-UE ({e_amt:,.2f} EUR) przewyższa Intrastat Wywóz ({i_amt:,.2f} EUR) "
                            f"o {diff_ei:,.2f} EUR. Brakuje fizycznych wywozów WDT w Intrastat (np. niekompletne dane handlu zagranicznego w SAP SD/MM, "
                            "brak CN8/masy netto lub różnica daty wydania towaru vs faktury)."
                        ),
                        fix_en="Compare ICS document numbers against Intrastat Dispatches extract, fix missing foreign-trade fields (CN8, net mass, Nature of Transaction), and re-run Intrastat.",
                        fix_pl="Porównaj numery dokumentów WDT z raportem Intrastat Wywóz, uzupełnij brakujące pola (CN8, masa netto, rodzaj transakcji) i wygeneruj ponownie Intrastat.",
                    ))
                else:
                    findings.append(EslFinding(
                        code="INTRASTAT_EXCEEDS_VAT_ESL",
                        severity="ERROR",
                        category=cat,
                        amount_impact=diff_ei,
                        documents="",
                        vat_id="",
                        root_cause_en=(
                            f"Goods (G): Intrastat Dispatches ({i_amt:,.2f} EUR) exceeds EC Sales List ({e_amt:,.2f} EUR) "
                            f"by {abs(diff_ei):,.2f} EUR. Typical causes: non-goods freight/packaging surcharges included in Intrastat, "
                            "period timing mismatch (goods shipped before invoice), or own-goods stock transfers missing from ESL."
                        ),
                        root_cause_pl=(
                            f"Towary (G): Intrastat Wywóz ({i_amt:,.2f} EUR) przewyższa VAT-UE ({e_amt:,.2f} EUR) "
                            f"o {abs(diff_ei):,.2f} EUR. Typowe przyczyny: doliczenie kosztów frachtu/opakowań do Intrastat, "
                            "różnica okresu (wysyłka przed fakturą) lub nietransakcyjne przesunięcia towarów własnych pominięte w VAT-UE."
                        ),
                        fix_en="Inspect Intrastat Dispatches for freight/ancillary lines or period-cutoff deliveries, and verify whether stock transfers require a pro-forma ICS posting.",
                        fix_pl="Sprawdź w Intrastat Wywóz pozycje frachtowe/dodatkowe oraz dostawy na przełomie miesiąca; zweryfikuj, czy przesunięcia własne wymagają wykazania jako WDT.",
                    ))
        else:
            # Services (S) & Triangulation (T): must tie VAT <-> ESL and must be 0 in Intrastat
            diff_ei = round(-i_amt, 2)
            ve_exact = abs(diff_ve) < 0.005
            ve_tol = _within_tolerance(diff_ve, max(abs(v_amt), abs(e_amt)), tolerance_abs, tolerance_pct)
            int_leaked = abs(i_amt) >= 0.005

            if int_leaked or not ve_tol:
                status = "MISMATCH"
            elif not ve_exact:
                status = "TOLERANCE"
            else:
                status = "MATCH"

            if not ve_exact:
                if ve_tol:
                    findings.append(EslFinding(
                        code="TOLERANCE_VARIANCE",
                        severity="INFO",
                        category=cat,
                        amount_impact=diff_ve,
                        documents="",
                        vat_id="",
                        root_cause_en=f"Category {cat}: minor VAT Return vs ESL difference ({diff_ve:,.2f} EUR) within tolerance.",
                        root_cause_pl=f"Kategoria {cat}: niewielka różnica VAT vs VAT-UE ({diff_ve:,.2f} EUR) w ramach tolerancji.",
                        fix_en="Document rounding variance in reconciliation workpaper.",
                        fix_pl="Udokumentuj różnicę zaokrągleń w pliku uzgodnienia.",
                    ))
                else:
                    findings.append(EslFinding(
                        code="VAT_ESL_MISMATCH",
                        severity="ERROR",
                        category=cat,
                        amount_impact=diff_ve,
                        documents="",
                        vat_id="",
                        root_cause_en=(
                            f"Category {cat}: VAT Return ({v_amt:,.2f} EUR) does not match EC Sales List ({e_amt:,.2f} EUR); "
                            f"variance {diff_ve:,.2f} EUR."
                        ),
                        root_cause_pl=(
                            f"Kategoria {cat}: deklaracja VAT ({v_amt:,.2f} EUR) nie zgadza się z VAT-UE ({e_amt:,.2f} EUR); "
                            f"różnica {diff_ve:,.2f} EUR."
                        ),
                        fix_en="Check VAT tax-code to ESL category mapping and verify period-end credit notes or reversals.",
                        fix_pl="Sprawdź mapowanie kodów VAT na kategorię VAT-UE oraz korekty/storna z przełomu okresu.",
                    ))

            if int_leaked:
                leak_code = "SERVICES_IN_INTRASTAT" if cat == CAT_SERVICES else "TRIANGULATION_IN_INTRASTAT"
                leaked_docs = ", ".join(sorted(set(int_docs.get(cat, []))))[:120]
                if cat == CAT_SERVICES:
                    rc_en = (
                        f"B2B Services ({i_amt:,.2f} EUR) were wrongly included in Intrastat Dispatches. "
                        "Intrastat covers physical movements of goods only; Art. 44/196 services must be excluded."
                    )
                    rc_pl = (
                        f"Usługi B2B ({i_amt:,.2f} EUR) zostały omyłkowo ujęte w Intrastat Wywóz. "
                        "Intrastat obejmuje wyłącznie fizyczne przemieszczenie towarów; usługi (art. 44/196) muszą być wyłączone."
                    )
                    fx_en = "Exclude service material types / item categories from the SAP/ERP Intrastat selection variant and remove these lines before filing."
                    fx_pl = "Wyłącz typy materiałów/kategorie pozycji usługowych z wariantu selekcji Intrastat w ERP i usuń te linie przed wysyłką."
                else:
                    rc_en = (
                        f"Simplified Triangulation supplies ({i_amt:,.2f} EUR) were wrongly included in Intrastat Dispatches. "
                        "In Art. 141 triangulation the intermediary does not physically ship goods from its Member State."
                    )
                    rc_pl = (
                        f"Uproszczone transakcje trójstronne ({i_amt:,.2f} EUR) zostały omyłkowo ujęte w Intrastat Wywóz. "
                        "W procedurze trójstronnej (art. 141) drugi podmiot nie wysyła fizycznie towaru ze swojego kraju."
                    )
                    fx_en = "Filter triangulation tax codes / plant-abroad indicators out of the Intrastat Dispatches extract and remove these lines."
                    fx_pl = "Odfiltruj kody VAT dla transakcji trójstronnych z ekstraktu Intrastat Wywóz i usuń te pozycje przed złożeniem deklaracji."

                findings.append(EslFinding(
                    code=leak_code,
                    severity="ERROR",
                    category=cat,
                    amount_impact=-i_amt,
                    documents=leaked_docs,
                    vat_id="",
                    root_cause_en=rc_en,
                    root_cause_pl=rc_pl,
                    fix_en=fx_en,
                    fix_pl=fx_pl,
                ))

        recon_rows.append({
            "category": cat,
            "vat_return": v_amt,
            "esl": e_amt,
            "intrastat": i_amt,
            "expected_intrastat": expected_int,
            "diff_vat_esl": diff_ve,
            "diff_esl_intrastat": diff_ei,
            "status": status,
        })

    # Total ESL row
    tot_v = round(sum(r["vat_return"] for r in recon_rows), 2)
    tot_e = round(sum(r["esl"] for r in recon_rows), 2)
    tot_i = round(sum(r["intrastat"] for r in recon_rows), 2)
    any_mismatch = any(r["status"] == "MISMATCH" for r in recon_rows)
    any_tol = any(r["status"] == "TOLERANCE" for r in recon_rows)
    recon_rows.append({
        "category": "TOTAL",
        "vat_return": tot_v,
        "esl": tot_e,
        "intrastat": tot_i,
        "expected_intrastat": False,
        "diff_vat_esl": round(tot_v - tot_e, 2),
        "diff_esl_intrastat": round(esl_totals[CAT_GOODS] - tot_i, 2),
        "status": "MISMATCH" if any_mismatch else ("TOLERANCE" if any_tol else "MATCH"),
    })

    recon_df = pd.DataFrame(recon_rows)
    return recon_df, findings


def run_esl_check(
    sales_df: pd.DataFrame,
    reporting_country: str = "DE",
    vat_return: dict[str, float] | pd.DataFrame | None = None,
    intrastat_df: pd.DataFrame | None = None,
    tolerance_abs: float = 1.0,
    tolerance_pct: float = 0.01,
    live_vies: bool = False,
    requester_vat_id: str = "",
    vies_client: ViesClient | None = None,
    progress=None,
) -> EslResult:
    """End-to-end EC Sales List preparation, VAT ID validation, and 3-way reconciliation."""
    rep_cc = normalize_country(reporting_country)
    form = form_name_for(rep_cc)
    norm_sales = normalize_sales_frame(sales_df)

    cats, excl_reasons = [], []
    for row in norm_sales.to_dict(orient="records"):
        cat, reason = classify_line(row, rep_cc)
        cats.append(cat)
        excl_reasons.append(reason)
    norm_sales["esl_category"] = cats
    norm_sales["exclusion_reason"] = excl_reasons

    checked_lines = _check_vat_ids(
        norm_sales,
        reporting_country=rep_cc,
        live_vies=live_vies,
        requester_vat_id=requester_vat_id,
        vies_client=vies_client,
        progress=progress,
    )
    esl_summary = aggregate_esl(checked_lines, reporting_country=rep_cc)
    recon_table, findings = reconcile_three_way(
        checked_lines,
        esl_summary,
        vat_return=vat_return,
        intrastat_df=intrastat_df,
        tolerance_abs=tolerance_abs,
        tolerance_pct=tolerance_pct,
    )

    esl_total = round(float(esl_summary["net_amount"].sum()), 2) if not esl_summary.empty else 0.0
    excl_total = round(float(checked_lines.loc[checked_lines["esl_category"] == CAT_EXCLUDED, "net_amount"].sum()), 2) if not checked_lines.empty else 0.0
    blocker_lines = int(checked_lines["filing_blocker"].sum()) if not checked_lines.empty else 0
    error_findings = sum(1 for f in findings if f.severity == "ERROR")

    kpis = {
        "total_input_lines": int(len(checked_lines)),
        "esl_input_lines": int(checked_lines["esl_category"].isin(ESL_CATEGORIES).sum()) if not checked_lines.empty else 0,
        "excluded_lines": int((checked_lines["esl_category"] == CAT_EXCLUDED).sum()) if not checked_lines.empty else 0,
        "esl_filing_rows": int(len(esl_summary)),
        "esl_total": esl_total,
        "excluded_total": excl_total,
        "blocker_lines": blocker_lines,
        "findings_total": len(findings),
        "error_findings": error_findings,
    }
    return EslResult(
        reporting_country=rep_cc,
        form_name=form,
        lines=checked_lines,
        esl_summary=esl_summary,
        recon_table=recon_table,
        findings=findings,
        kpis=kpis,
        live_vies_used=bool(live_vies),
    )
