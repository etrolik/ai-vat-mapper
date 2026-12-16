"""EN / PL texts of the VAT ID check (VIES) page and its Excel export (v3.10.0)."""

from __future__ import annotations

UI: dict[str, dict[str, str]] = {
    "en": {
        "nav_title": "🔎 New: VAT ID check (VIES) – check digits and live validation",
        "nav_text": "Validate customer and vendor VAT IDs: format and national check digits offline (typo vs wrong format), then a live check in the "
                    "official EU VIES service with name, address and consultation number as evidence for intra-EU supplies.",
        "open": "Open VAT ID check",
        "title": "VAT ID check (VIES)",
        "intro": "Two steps. **Offline**: the VIES format of each country plus the national check-digit algorithm (27 Member States + XI) – a "
                 "wrong check digit almost always means a typo in the customer / vendor master. **Live**: the official European Commission "
                 "VIES service confirms whether the number is active; with your own VAT ID as requester VIES returns a consultation number "
                 "that documents the check (evidence for the zero rate of an intra-EU supply).",
        "src": "Where do the VAT IDs come from?",
        "src_paste": "Paste a list", "src_upload": "Upload a file", "src_intrastat": "Intrastat extract", "src_sync": "VAT register (sync sample)",
        "paste_label": "VAT IDs (one per line, with country prefix, spaces and dots allowed)",
        "upload_label": "CSV or Excel file with a column of VAT IDs",
        "col_pick": "Column with the VAT IDs",
        "from_intrastat_run": "Partner VAT IDs of the Intrastat extract checked on the Intrastat page ({n} unique).",
        "from_intrastat_sample": "Partner VAT IDs of the bundled Intrastat example extract ({n} unique). Run your own extract on the Intrastat page to use it here.",
        "from_sync": "Partner VAT IDs (BSEG-STCEG) of the VAT register in the VAT ↔ Intrastat sync example ({n} unique).",
        "sample_note": "The example extracts use fictitious VAT IDs with correct check digits, so VIES will report most of them as not valid.",
        "n_ids": "{n} unique VAT IDs", "none": "No VAT IDs found.",
        "live": "Live check in VIES", "live_help": "Off = offline result only (format + check digit). Live calls the official EC VIES REST API.",
        "requester": "Your VAT ID as requester (optional)",
        "requester_help": "With a valid requester VAT ID VIES returns a consultation number (request identifier) - keep it as evidence of the check. It is sent only to VIES.",
        "limit": "At most {n} VAT IDs per run; calls are throttled (about 2 per second) and repeated with back-off when a Member State is busy or unavailable.",
        "run": "Check VAT IDs", "running": "Checking {done} / {total} …",
        "status_btn": "VIES availability per Member State",
        "status_ok": "VIES is available.", "status_down": "VIES not reachable: {err}. The offline check still works.",
        "results": "Results", "k_total": "Checked", "k_valid": "Valid in VIES", "k_invalid": "Not valid in VIES",
        "k_typo": "Check-digit errors", "k_format": "Format errors", "k_error": "VIES not reachable",
        "offline_fallback": "VIES could not be reached for {n} VAT ID(s) – their offline result (format + check digit) is shown; repeat the check later.",
        "filter": "Show", "dl_xlsx": "Excel with evidence",
        "evidence_note": "Evidence: keep the Excel (request date and consultation number per VAT ID) with the intra-EU supply documentation. "
                         "A VIES check documents the customer's status on that day only.",
        "disclaimer": "VIES answers come from the Member States' databases; some countries do not disclose name / address (e.g. DE). "
                      "Offline check-digit validation shows that a number can exist, not that it is active.",
        "error": "The check could not be completed",
        "is_vies_on": "Check partner VAT IDs in VIES during the run (live)",
        "is_vies_help": "Calls the official EC VIES service for each unique partner VAT ID (max 300). An ID that is not valid in VIES becomes an error on dispatches.",
        "is_vies_done": "VIES: {valid} valid, {invalid} not valid, {error} not reachable, {skipped} not sent (offline errors).",
        "c_input": "Input", "c_vat": "VAT ID", "c_country": "Country", "c_status": "VIES result", "c_offline": "Offline check",
        "c_reason": "Detail", "c_name": "Name (VIES)", "c_address": "Address (VIES)", "c_date": "VIES request date (UTC)",
        "c_consult": "Consultation number", "c_requester": "Requester VAT ID", "c_error": "Error", "c_source": "Source",
        "c_cause": "Root cause / where to fix", "c_checked": "Checked at (UTC)", "c_attempts": "Attempts",
        "sheet_results": "Results", "sheet_evidence": "Evidence", "sheet_about": "About",
        "about_rows": "Source|Official EC VIES REST API: https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number\n"
                      "Offline check|VIES format per country and the national check-digit algorithm (AT BE BG CY CZ DE DK EE EL ES FI FR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK XI)\n"
                      "Partial|CZ 9-digit birth numbers before 1954 and LV personal codes have no check digit (format only)\n"
                      "Evidence|The consultation number is returned only when a valid requester VAT ID was sent\n"
                      "Disclaimer|Educational project - not tax advice. A VIES check documents the status on the request date.",
    },
    "pl": {
        "nav_title": "🔎 Nowość: weryfikacja numerów VAT UE (VIES) – cyfry kontrolne i sprawdzenie online",
        "nav_text": "Sprawdź numery VAT klientów i dostawców: offline format i krajowa cyfra kontrolna (literówka czy zły format), a potem online w "
                    "oficjalnej usłudze VIES z nazwą, adresem i numerem potwierdzenia jako dowodem do WDT.",
        "open": "Otwórz weryfikację VAT",
        "title": "Weryfikacja numerów VAT UE (VIES)",
        "intro": "Dwa kroki. **Offline**: format VIES danego kraju i krajowy algorytm cyfry kontrolnej (27 państw UE + XI) – błędna cyfra "
                 "kontrolna to prawie zawsze literówka w kartotece klienta / dostawcy. **Online**: oficjalna usługa VIES Komisji Europejskiej "
                 "potwierdza, czy numer jest aktywny; po podaniu własnego numeru VAT jako pytającego VIES zwraca numer potwierdzenia "
                 "(dowód sprawdzenia przy stawce 0% dla WDT).",
        "src": "Skąd pochodzą numery VAT?",
        "src_paste": "Wklej listę", "src_upload": "Wczytaj plik", "src_intrastat": "Ekstrakt Intrastat", "src_sync": "Rejestr VAT (przykład sync)",
        "paste_label": "Numery VAT (jeden w wierszu, z prefiksem kraju, spacje i kropki dozwolone)",
        "upload_label": "Plik CSV lub Excel z kolumną numerów VAT",
        "col_pick": "Kolumna z numerami VAT",
        "from_intrastat_run": "Numery VAT partnerów z ekstraktu Intrastat sprawdzonego na stronie Intrastat ({n} unikalnych).",
        "from_intrastat_sample": "Numery VAT partnerów z dołączonego przykładowego ekstraktu Intrastat ({n} unikalnych). Uruchom własny ekstrakt na stronie Intrastat, aby użyć go tutaj.",
        "from_sync": "Numery VAT partnerów (BSEG-STCEG) z rejestru VAT w przykładzie synchronizacji VAT ↔ Intrastat ({n} unikalnych).",
        "sample_note": "Przykładowe ekstrakty mają fikcyjne numery VAT z poprawną cyfrą kontrolną, więc VIES oznaczy większość z nich jako nieaktywne.",
        "n_ids": "{n} unikalnych numerów VAT", "none": "Nie znaleziono numerów VAT.",
        "live": "Sprawdzenie online w VIES", "live_help": "Wyłączone = tylko wynik offline (format + cyfra kontrolna). Włączone = oficjalne REST API VIES Komisji Europejskiej.",
        "requester": "Twój numer VAT jako pytający (opcjonalnie)",
        "requester_help": "Przy ważnym numerze pytającego VIES zwraca numer potwierdzenia (request identifier) – zachowaj go jako dowód sprawdzenia. Numer trafia tylko do VIES.",
        "limit": "Maksymalnie {n} numerów na jedno uruchomienie; zapytania są spowalniane (ok. 2 na sekundę) i ponawiane z opóźnieniem, gdy usługa państwa jest przeciążona lub niedostępna.",
        "run": "Sprawdź numery VAT", "running": "Sprawdzanie {done} / {total} …",
        "status_btn": "Dostępność VIES w państwach członkowskich",
        "status_ok": "VIES jest dostępny.", "status_down": "VIES nieosiągalny: {err}. Kontrola offline nadal działa.",
        "results": "Wyniki", "k_total": "Sprawdzone", "k_valid": "Aktywne w VIES", "k_invalid": "Nieaktywne w VIES",
        "k_typo": "Błędy cyfry kontrolnej", "k_format": "Błędy formatu", "k_error": "VIES nieosiągalny",
        "offline_fallback": "Dla {n} numerów nie udało się połączyć z VIES – pokazano wynik offline (format + cyfra kontrolna); powtórz sprawdzenie później.",
        "filter": "Pokaż", "dl_xlsx": "Excel z dowodami",
        "evidence_note": "Dowód: zachowaj plik Excel (data zapytania i numer potwierdzenia dla każdego numeru) w dokumentacji WDT. "
                         "Sprawdzenie w VIES potwierdza status kontrahenta tylko na dany dzień.",
        "disclaimer": "Odpowiedzi VIES pochodzą z baz państw członkowskich; niektóre kraje nie ujawniają nazwy i adresu (np. DE). "
                      "Poprawna cyfra kontrolna oznacza, że numer może istnieć, a nie że jest aktywny.",
        "error": "Nie udało się dokończyć sprawdzenia",
        "is_vies_on": "Sprawdź numery VAT partnerów w VIES podczas analizy (online)",
        "is_vies_help": "Wysyła zapytanie do oficjalnej usługi VIES dla każdego unikalnego numeru VAT partnera (maks. 300). Numer nieaktywny w VIES to błąd przy wywozie.",
        "is_vies_done": "VIES: {valid} aktywnych, {invalid} nieaktywnych, {error} bez odpowiedzi, {skipped} niewysłanych (błędy offline).",
        "c_input": "Dane wejściowe", "c_vat": "Numer VAT", "c_country": "Kraj", "c_status": "Wynik VIES", "c_offline": "Kontrola offline",
        "c_reason": "Szczegóły", "c_name": "Nazwa (VIES)", "c_address": "Adres (VIES)", "c_date": "Data zapytania VIES (UTC)",
        "c_consult": "Numer potwierdzenia", "c_requester": "Numer VAT pytającego", "c_error": "Błąd", "c_source": "Źródło",
        "c_cause": "Przyczyna / gdzie poprawić", "c_checked": "Sprawdzono (UTC)", "c_attempts": "Próby",
        "sheet_results": "Wyniki", "sheet_evidence": "Dowody", "sheet_about": "Informacje",
        "about_rows": "Źródło|Oficjalne REST API VIES Komisji Europejskiej: https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number\n"
                      "Kontrola offline|Format VIES danego kraju i krajowy algorytm cyfry kontrolnej (AT BE BG CY CZ DE DK EE EL ES FI FR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK XI)\n"
                      "Częściowo|Czeskie 9-cyfrowe numery osób urodzonych przed 1954 r. i łotewskie kody osobowe nie mają cyfry kontrolnej (tylko format)\n"
                      "Dowód|Numer potwierdzenia jest zwracany tylko po podaniu ważnego numeru VAT pytającego\n"
                      "Zastrzeżenie|Projekt edukacyjny – to nie jest doradztwo podatkowe. Sprawdzenie w VIES potwierdza status na dzień zapytania.",
    },
}

STATUS = {
    "en": {"VALID": "Valid in VIES", "INVALID": "Not valid in VIES", "ERROR": "VIES not reachable – offline result only",
           "SKIPPED": "Not sent – fails the offline check"},
    "pl": {"VALID": "Aktywny w VIES", "INVALID": "Nieaktywny w VIES", "ERROR": "VIES nieosiągalny – tylko wynik offline",
           "SKIPPED": "Nie wysłano – błąd kontroli offline"},
}
OFFLINE = {
    "en": {"FORMAT_ERROR": "Format error", "CHECKSUM_ERROR": "Check-digit error (likely typo)", "VALID_FORMAT": "Format and check digit OK",
           "UNKNOWN_PARTNER": "Unknown partner (QV999999999999)"},
    "pl": {"FORMAT_ERROR": "Błędny format", "CHECKSUM_ERROR": "Błędna cyfra kontrolna (prawdopodobnie literówka)",
           "VALID_FORMAT": "Format i cyfra kontrolna OK", "UNKNOWN_PARTNER": "Nieznany partner (QV999999999999)"},
}
REASON = {
    "en": {"empty": "empty", "unknown_prefix": "unknown country prefix", "bad_format": "length / characters do not match the country format",
           "check_digit": "check digit does not match", "check_digit_ok": "check digit correct",
           "no_check_digit": "format correct; this number type has no check digit", "unknown_partner": "allowed only when the acquirer's VAT ID is genuinely unknown"},
    "pl": {"empty": "pusty", "unknown_prefix": "nieznany prefiks kraju", "bad_format": "długość / znaki niezgodne z formatem kraju",
           "check_digit": "cyfra kontrolna się nie zgadza", "check_digit_ok": "cyfra kontrolna poprawna",
           "no_check_digit": "format poprawny; ten typ numeru nie ma cyfry kontrolnej", "unknown_partner": "dozwolony tylko, gdy numer nabywcy jest naprawdę nieznany"},
}
ERRORS = {
    "en": {"MS_UNAVAILABLE": "Member State service unavailable", "MS_MAX_CONCURRENT_REQ": "Member State busy (too many requests)",
           "GLOBAL_MAX_CONCURRENT_REQ": "VIES busy (too many requests)", "MS_MAX_CONCURRENT_REQ_TIME": "Member State busy (too many requests)",
           "SERVICE_UNAVAILABLE": "VIES unavailable", "TIMEOUT": "Timeout", "NETWORK_ERROR": "No connection to VIES",
           "HTTP_429": "Rate limit (HTTP 429)", "HTTP_5XX": "VIES server error", "INVALID_INPUT": "VIES rejected the input",
           "INVALID_REQUESTER_INFO": "Requester VAT ID rejected - no consultation number", "OFFLINE_MODE": "Live check switched off",
           "OFFLINE_FORMAT_ERROR": "Not sent: format error", "OFFLINE_CHECKSUM_ERROR": "Not sent: check-digit error",
           "OFFLINE_UNKNOWN_PARTNER": "Not sent: unknown partner", "OFFLINE_VALID_FORMAT": "Country not in VIES",
           "UNEXPECTED_RESPONSE": "Unexpected VIES response"},
    "pl": {"MS_UNAVAILABLE": "Usługa państwa członkowskiego niedostępna", "MS_MAX_CONCURRENT_REQ": "Państwo członkowskie przeciążone (za dużo zapytań)",
           "GLOBAL_MAX_CONCURRENT_REQ": "VIES przeciążony (za dużo zapytań)", "MS_MAX_CONCURRENT_REQ_TIME": "Państwo członkowskie przeciążone (za dużo zapytań)",
           "SERVICE_UNAVAILABLE": "VIES niedostępny", "TIMEOUT": "Przekroczony czas odpowiedzi", "NETWORK_ERROR": "Brak połączenia z VIES",
           "HTTP_429": "Limit zapytań (HTTP 429)", "HTTP_5XX": "Błąd serwera VIES", "INVALID_INPUT": "VIES odrzucił dane wejściowe",
           "INVALID_REQUESTER_INFO": "Numer pytającego odrzucony – brak numeru potwierdzenia", "OFFLINE_MODE": "Sprawdzenie online wyłączone",
           "OFFLINE_FORMAT_ERROR": "Niewysłany: błędny format", "OFFLINE_CHECKSUM_ERROR": "Niewysłany: błędna cyfra kontrolna",
           "OFFLINE_UNKNOWN_PARTNER": "Niewysłany: nieznany partner", "OFFLINE_VALID_FORMAT": "Kraj spoza VIES",
           "UNEXPECTED_RESPONSE": "Nieoczekiwana odpowiedź VIES"},
}
SOURCE = {"en": {"live": "VIES (live)", "cache": "VIES (cached)", "offline": "Offline"},
          "pl": {"live": "VIES (online)", "cache": "VIES (z pamięci podręcznej)", "offline": "Offline"}}
CAUSE = {
    "en": {"fix_master": "Customer / vendor master: VAT registration number (SAP KNA1-STCEG / LFA1-STCEG or ship-to; Oracle party tax profile) - correct it",
           "fix_invalid": "Ask the partner for the valid EU VAT ID and update the master data; without it the zero rate of an intra-EU supply is at risk",
           "fix_retry": "Repeat the VIES check later", "fix_none": ""},
    "pl": {"fix_master": "Kartoteka klienta / dostawcy: numer VAT (SAP KNA1-STCEG / LFA1-STCEG lub odbiorca; Oracle profil podatkowy strony) – popraw go",
           "fix_invalid": "Poproś kontrahenta o ważny numer VAT UE i popraw kartotekę; bez niego stawka 0% dla WDT jest zagrożona",
           "fix_retry": "Powtórz sprawdzenie w VIES później", "fix_none": ""},
}
COLOUR = {"VALID": "#C6EFCE", "INVALID": "#FFC7CE", "ERROR": "#FFEB9C", "SKIPPED": "#F8CBAD"}


def L(lang: str) -> str:
    return "pl" if str(lang).lower().startswith("pl") else "en"


def ui(key: str, lang: str = "en", **kw) -> str:
    s = UI[L(lang)].get(key) or UI["en"].get(key, key)
    return s.format(**kw) if kw else s


def error_text(code: str, lang: str = "en") -> str:
    if not code:
        return ""
    known = ERRORS[L(lang)].get(code)
    if known:
        return known
    return (f"Błąd VIES {code}" if L(lang) == "pl" else f"VIES error {code}")


def cause_key(status: str, offline_status: str) -> str:
    if offline_status in ("FORMAT_ERROR", "CHECKSUM_ERROR"):
        return "fix_master"
    if status == "INVALID":
        return "fix_invalid"
    if status == "ERROR":
        return "fix_retry"
    return "fix_none"
