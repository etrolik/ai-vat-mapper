"""EN / PL texts of the CN8 check page and its Excel export (v3.10.0)."""

from __future__ import annotations

UI: dict[str, dict[str, str]] = {
    "en": {
        "nav_title": "🏷️ New: CN8 check against the Combined Nomenclature 2026",
        "nav_text": "Look up and bulk-check Intrastat commodity codes against the full official CN 2026 (and CN 2027): does the code exist in the "
                    "reference year, is a supplementary unit required and reported, was the code deleted at the annual CN change and what is the successor.",
        "open": "Open CN8 check",
        "title": "CN8 check (Combined Nomenclature)",
        "intro": "The bundled data hold all {n26} CN 2026 subheadings with the official English and Polish texts and supplementary units "
                 "(Eurostat), all {n27} CN 2027 subheadings and the official CN 2025 → 2026 and 2026 → 2027 correlation tables. "
                 "The CN of the **reference period's year** applies: January 2027 declarations use CN 2027.",
        "tab_lookup": "Lookup", "tab_bulk": "Bulk check",
        "year": "CN year (reference period)", "query": "CN8 code or words of the description",
        "query_help": "8 digits (spaces and dots allowed) for a full check, fewer digits for all codes starting with them, or words (e.g. 'portable data-processing').",
        "matches": "{n} matching codes (max 50)", "no_match": "No matching code.",
        "status": "Result", "su": "Supplementary unit", "su_none": "none - net mass only",
        "successors": "Successor code(s)", "predecessors": "Code(s) to use in {year}", "next_year": "Deleted in CN {year} - successor(s)",
        "similar": "Codes with the same first 6 digits (HS6)", "desc": "Official description",
        "src": "Codes to check", "src_paste": "Paste codes", "src_upload": "Upload a file", "src_intrastat": "Intrastat extract",
        "paste_label": "One code per line; optionally ';' and the supplementary quantity (e.g. 84713000;25)",
        "upload_label": "CSV or Excel file with CN8 codes", "col_code": "Column with the CN8 code",
        "col_qty": "Column with the supplementary quantity (optional)", "col_date": "Column with the document date (optional - sets the CN year per line)",
        "none_col": "(none)",
        "from_intrastat_run": "CN8, supplementary quantity and date of the Intrastat extract checked on the Intrastat page ({n} lines).",
        "from_intrastat_sample": "CN8, supplementary quantity and date of the bundled Intrastat example extract ({n} lines).",
        "run": "Check codes", "results": "Results",
        "k_total": "Codes checked", "k_valid": "Valid", "k_problem": "Not valid in the CN year", "k_supp": "Supplementary unit issues",
        "dl_xlsx": "Excel export",
        "cause_note": "Root cause of an invalid, expired or too-new code: the commodity code in the material master (SAP: MARC-STAWN, "
                      "foreign trade data per plant; Oracle: item category set / commodity code). Fix it there, not in the Intrastat file, "
                      "so the next extract is correct.",
        "source_note": "Data sources: Eurostat CN 2026 (EU Vocabularies, data.europa.eu) and Finnish Customs CN tables (CN 2027, correlation tables). "
                       "The correlation tables are indicative and have no legal value. Details: data/cn/SOURCES.md.",
        "error": "The check could not be completed",
        "c_input": "Input", "c_cn8": "CN8", "c_year": "CN year", "c_status": "Result", "c_su": "Supplementary unit",
        "c_qty": "Supplementary quantity", "c_supp": "Supplementary unit check", "c_succ": "Successor code(s)",
        "c_pred": "Valid predecessor(s)", "c_next": "Changes in next year's CN", "c_similar": "Same HS6", "c_desc": "Official description",
        "c_cause": "Root cause / where to fix",
        "sheet_results": "CN8 check", "sheet_about": "About",
        "about_rows": "CN 2026|Eurostat, Combined Nomenclature 2026 (SKOS, EU Vocabularies): https://data.europa.eu/data/datasets/combined-nomenclature-2026\n"
                      "CN 2027 and correlation tables|Finnish Customs: https://tilastot.tulli.fi/en/nomenclatures-and-classifications/combined-nomenclature-cn\n"
                      "Rule|The CN of the reference period's year applies; correlation tables are indicative and have no legal value\n"
                      "Disclaimer|Educational project - not tax or customs advice. Binding classification: Binding Tariff Information (BTI).",
    },
    "pl": {
        "nav_title": "🏷️ Nowość: kontrola kodów CN8 według Nomenklatury Scalonej 2026",
        "nav_text": "Wyszukaj i sprawdź masowo kody towarowe Intrastat według pełnej, oficjalnej CN 2026 (i CN 2027): czy kod istnieje w roku "
                    "okresu sprawozdawczego, czy wymaga jednostki uzupełniającej i czy jest ona podana, czy kod usunięto przy corocznej zmianie CN i jaki jest kod następczy.",
        "open": "Otwórz kontrolę CN8",
        "title": "Kontrola kodów CN8 (Nomenklatura Scalona)",
        "intro": "Dołączone dane zawierają wszystkie podpozycje CN 2026 ({n26}) z oficjalnymi opisami po angielsku i po polsku oraz jednostkami "
                 "uzupełniającymi (Eurostat), wszystkie {n27} podpozycje CN 2027 i oficjalne tabele korelacji CN 2025 → 2026 i 2026 → 2027. "
                 "Obowiązuje CN **roku okresu sprawozdawczego**: deklaracje za styczeń 2027 wypełnia się według CN 2027.",
        "tab_lookup": "Wyszukiwanie", "tab_bulk": "Kontrola masowa",
        "year": "Rok CN (okres sprawozdawczy)", "query": "Kod CN8 lub słowa z opisu",
        "query_help": "8 cyfr (spacje i kropki dozwolone) – pełna kontrola; mniej cyfr – wszystkie kody zaczynające się od nich; albo słowa (np. 'przenośne maszyny').",
        "matches": "{n} pasujących kodów (maks. 50)", "no_match": "Brak pasującego kodu.",
        "status": "Wynik", "su": "Jednostka uzupełniająca", "su_none": "brak – tylko masa netto",
        "successors": "Kod(y) następczy(e)", "predecessors": "Kod(y) do użycia w {year} r.", "next_year": "Usunięty w CN {year} – kod(y) następczy(e)",
        "similar": "Kody o tych samych pierwszych 6 cyfrach (HS6)", "desc": "Oficjalny opis",
        "src": "Kody do sprawdzenia", "src_paste": "Wklej kody", "src_upload": "Wczytaj plik", "src_intrastat": "Ekstrakt Intrastat",
        "paste_label": "Jeden kod w wierszu; opcjonalnie ';' i ilość w jednostce uzupełniającej (np. 84713000;25)",
        "upload_label": "Plik CSV lub Excel z kodami CN8", "col_code": "Kolumna z kodem CN8",
        "col_qty": "Kolumna z ilością w jednostce uzupełniającej (opcjonalnie)", "col_date": "Kolumna z datą dokumentu (opcjonalnie – ustala rok CN dla wiersza)",
        "none_col": "(brak)",
        "from_intrastat_run": "CN8, ilość uzupełniająca i data z ekstraktu Intrastat sprawdzonego na stronie Intrastat ({n} pozycji).",
        "from_intrastat_sample": "CN8, ilość uzupełniająca i data z dołączonego przykładowego ekstraktu Intrastat ({n} pozycji).",
        "run": "Sprawdź kody", "results": "Wyniki",
        "k_total": "Sprawdzone kody", "k_valid": "Poprawne", "k_problem": "Niepoprawne w roku CN", "k_supp": "Problemy z jednostką uzupełniającą",
        "dl_xlsx": "Eksport do Excela",
        "cause_note": "Przyczyna kodu nieistniejącego, wygasłego lub zbyt nowego: kod towaru w kartotece materiałowej (SAP: MARC-STAWN, "
                      "dane handlu zagranicznego per zakład; Oracle: zestaw kategorii / kod towaru). Popraw go tam, a nie w pliku Intrastat, "
                      "żeby kolejny ekstrakt był poprawny.",
        "source_note": "Źródła danych: Eurostat CN 2026 (EU Vocabularies, data.europa.eu) i tabele CN fińskiej służby celnej (CN 2027, tabele korelacji). "
                       "Tabele korelacji mają charakter pomocniczy i nie mają mocy prawnej. Szczegóły: data/cn/SOURCES.md.",
        "error": "Nie udało się dokończyć kontroli",
        "c_input": "Dane wejściowe", "c_cn8": "CN8", "c_year": "Rok CN", "c_status": "Wynik", "c_su": "Jednostka uzupełniająca",
        "c_qty": "Ilość uzupełniająca", "c_supp": "Kontrola jednostki uzupełniającej", "c_succ": "Kod(y) następczy(e)",
        "c_pred": "Obowiązujący poprzednik", "c_next": "Zmiana w przyszłorocznej CN", "c_similar": "To samo HS6", "c_desc": "Oficjalny opis",
        "c_cause": "Przyczyna / gdzie poprawić",
        "sheet_results": "Kontrola CN8", "sheet_about": "Informacje",
        "about_rows": "CN 2026|Eurostat, Nomenklatura Scalona 2026 (SKOS, EU Vocabularies): https://data.europa.eu/data/datasets/combined-nomenclature-2026\n"
                      "CN 2027 i tabele korelacji|Fińska służba celna: https://tilastot.tulli.fi/en/nomenclatures-and-classifications/combined-nomenclature-cn\n"
                      "Zasada|Obowiązuje CN roku okresu sprawozdawczego; tabele korelacji mają charakter pomocniczy i nie mają mocy prawnej\n"
                      "Zastrzeżenie|Projekt edukacyjny – to nie jest doradztwo podatkowe ani celne. Wiążąca klasyfikacja: Wiążąca Informacja Taryfowa (WIT).",
    },
}

STATUS = {
    "en": {"VALID": "Valid", "EXPIRED": "Expired - deleted at the CN change", "NOT_YET_VALID": "Not valid yet (next year's CN)",
           "NOT_IN_CN": "Does not exist in the CN", "FORMAT": "Not 8 digits", "YEAR_NOT_BUNDLED": "CN year not bundled - format only"},
    "pl": {"VALID": "Poprawny", "EXPIRED": "Wygasł – usunięty przy zmianie CN", "NOT_YET_VALID": "Jeszcze nieobowiązujący (CN przyszłego roku)",
           "NOT_IN_CN": "Nie istnieje w CN", "FORMAT": "Nie ma 8 cyfr", "YEAR_NOT_BUNDLED": "Rok CN niedołączony – tylko format"},
}
SUPP = {
    "en": {"OK": "OK", "MISSING": "Missing - the CN requires a supplementary unit", "NOT_EXPECTED": "Reported, but the CN has no supplementary unit", "": ""},
    "pl": {"OK": "OK", "MISSING": "Brak – CN wymaga jednostki uzupełniającej", "NOT_EXPECTED": "Podana, choć CN nie ma jednostki uzupełniającej", "": ""},
}
CAUSE = {
    "en": {"master": "Material master commodity code (SAP: MARC-STAWN; Oracle: commodity code) - maintain the code valid in the reference year",
           "supp": "Material master: alternative unit of measure / conversion to the supplementary unit", "plan": "Plan the update of the material master before January", "": ""},
    "pl": {"master": "Kod towaru w kartotece materiałowej (SAP: MARC-STAWN; Oracle: kod towaru) – wprowadź kod obowiązujący w roku okresu sprawozdawczego",
           "supp": "Kartoteka materiałowa: alternatywna jednostka miary / przeliczenie na jednostkę uzupełniającą", "plan": "Zaplanuj zmianę kartoteki materiałowej przed styczniem", "": ""},
}
COLOUR = {"VALID": "#C6EFCE", "EXPIRED": "#FFC7CE", "NOT_YET_VALID": "#FFC7CE", "NOT_IN_CN": "#FFC7CE", "FORMAT": "#FFC7CE",
          "YEAR_NOT_BUNDLED": "#FFEB9C"}


def L(lang: str) -> str:
    return "pl" if str(lang).lower().startswith("pl") else "en"


def ui(key: str, lang: str = "en", **kw) -> str:
    s = UI[L(lang)].get(key) or UI["en"].get(key, key)
    return s.format(**kw) if kw else s


def cause_key(status: str, supp: str, next_year: str) -> str:
    if status in ("EXPIRED", "NOT_YET_VALID", "NOT_IN_CN", "FORMAT"):
        return "master"
    if supp in ("MISSING", "NOT_EXPECTED"):
        return "supp"
    if next_year:
        return "plan"
    return ""
