"""Display language for the texts the mapper layers produce (v3.8.1).

The rule engine, the validator and the offline mock write their review flags and justifications
as fixed sentence templates (flags in Polish, rule notes in English - kept for backward
compatibility of the data and the tests). tr(text, lang) turns any of those texts into the
selected UI language at render time, so a result computed (or cached) while one language was
selected is shown correctly after switching the language, and the Excel report follows the
language it is written in.

Every template exists in both languages; placeholders ({code}, {rate} ...) are carried over and
translated recursively (a reason inside a justification, a country name, a catalog description).
Texts that match no template (e.g. a real model's answer, which is requested in the UI language)
are returned unchanged.
"""

from __future__ import annotations

import csv
import functools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (Polish, English) - the same sentence in both languages.
TEMPLATES: list[tuple[str, str]] = [
    # ---- status
    ("do weryfikacji ręcznej", "manual review"),
    # ---- offline mock (llm.py)
    ("[MOCK] Reguły wskazały jedno traktowanie ({treatment}). Proponuję kod {code} ({desc}). {notes}",
     "[MOCK] The rules point to a single treatment ({treatment}). Suggested code {code} ({desc}). {notes}"),
    ("[MOCK] Reguły wskazały jedno traktowanie ({treatment}). Proponuję kod {code} ({desc}).",
     "[MOCK] The rules point to a single treatment ({treatment}). Suggested code {code} ({desc})."),
    ("[MOCK] Nie udało się dobrać kodu z katalogu.", "[MOCK] No matching code was found in the catalog."),
    ("[MOCK] Wiele możliwych kodów – biorę pierwszy z listy reguł ({code}). Wymagana weryfikacja.",
     "[MOCK] Several possible codes – taking the first one allowed by the rules ({code}). Review required."),
    ("[MOCK] Brak dozwolonego kodu z warstwy reguł.", "[MOCK] The rule layer allows no code."),
    ("[MOCK] {label}: {reason}. Proponuję kod {code}.", "[MOCK] {label}: {reason}. Suggested code {code}."),
    ("Sprzedaż/zakup krajowy", "Domestic sale / purchase"),
    ("Traktowanie {treatment}", "Treatment {treatment}"),
    ("{reason} Opis jest niejasny albo reguły wymagają weryfikacji, pewność jest niska.",
     "{reason} The description is unclear or the rules need review, so confidence is low."),
    ("brak słów kluczowych dla stawki obniżonej, przyjmuję stawkę podstawową {rate}%",
     "no keywords for a reduced rate, so the standard rate of {rate}% is used"),
    ("opis wskazuje na towar lub usługę objętą stawką {rate}% (np. {examples})",
     "the description points to goods or services taxed at {rate}% (e.g. {examples})"),
    ("opis wskazuje na towar objęty stawką {rate}% (np. {examples})",
     "the description points to goods taxed at {rate}% (e.g. {examples})"),
    ("opis wskazuje na towar lub usługę objętą stawką {rate}%",
     "the description points to goods or services taxed at {rate}%"),
    # ---- rule engine review flags (rules.py)
    ("Brak oznaczenia B2B/B2C – przyjęto ostrożną klasyfikację.",
     "B2B/B2C flag missing – a cautious classification was used."),
    ("Niepoprawny typ transakcji (oczekiwano sale/purchase).", "Invalid transaction type (expected sale or purchase)."),
    ("Niepoprawny typ: oczekiwano goods lub services.", "Invalid type: expected goods or services."),
    ("Reguła lokalna wymaga weryfikacji.", "A local rule requires review."),
    ("Sprzedaż: dostawca nie jest z {home}. To narzędzie zakłada podatnika z kraju modułu ({country}).",
     "Sale: the supplier is not from {home}. This tool assumes a taxpayer of the module country ({country})."),
    ("Zakup: nabywca nie jest z {home}. To narzędzie zakłada podatnika z kraju modułu ({country}).",
     "Purchase: the customer is not from {home}. This tool assumes a taxpayer of the module country ({country})."),
    ("Próbki / prezenty / wartość symboliczna – sprawdź zasady opodatkowania nieodpłatnych wydań.",
     "Samples / gifts / token value – check the rules for taxing free-of-charge supplies."),
    ("Brak kraju dostawy / nabywcy.", "Ship-to / customer country missing."),
    ("Zbyt krótki lub niejasny opis towaru – stawka {rates}% wymaga weryfikacji.",
     "Goods description too short or unclear – the rate ({rates}%) needs review."),
    ("WDT wymaga zwykle ważnego numeru VAT UE nabywcy (wynik kontroli numeru VAT – patrz kolumny kontroli VAT ID).",
     "An intra-EU supply (WDT) normally requires a valid EU VAT ID of the customer (see the VAT ID check columns for the result)."),
    ("Sprzedaż wysyłkowa B2C do innego kraju UE – sprawdź procedurę OSS / próg i stawkę kraju przeznaczenia.",
     "B2C distance sale to another EU country – check the OSS procedure / threshold and the destination country rate."),
    ("Nie udało się jednoznacznie ustalić miejsca opodatkowania dostawy towarów.",
     "The place of supply of the goods could not be determined unambiguously."),
    ("Opis sugeruje wyjątek od ogólnej zasady {rule} (np. instalacja, nieruchomość, hotel). Miejsce świadczenia wymaga ręcznej oceny.",
     "The description suggests an exception to the general rule {rule} (e.g. installation, real estate, hotel). The place of supply needs a manual assessment."),
    ("Możliwe krajowe odwrotne obciążenie.", "Possible domestic reverse charge."),
    ("Usługa B2C dla klienta spoza kraju modułu – sprawdź wyjątki od zasady ogólnej (np. nieruchomości, wstęp na imprezy).",
     "B2C service for a customer outside the module country – check the exceptions to the general rule (e.g. real estate, admission to events)."),
    ("Opis usługi może wskazywać na szczególne miejsce świadczenia.",
     "The service description may point to a special place-of-supply rule."),
    ("Zbyt krótki opis usługi – stawka wymaga weryfikacji.", "Service description too short – the rate needs review."),
    ("Zbyt krótki opis zakupu – stawka wymaga weryfikacji.", "Purchase description too short – the rate needs review."),
    ("WNT dotyczy zwykle transakcji B2B.", "An intra-EU acquisition (WNT) is normally a B2B transaction."),
    ("WNT: opis sugeruje towar z możliwą stawką obniżoną, a katalogowy kod {code} ma {rate}%.",
     "WNT: the description suggests goods with a possible reduced rate, but the catalog code {code} has {rate}%."),
    ("Import towarów spoza UE – rozliczenie zależy od odprawy celnej. Wymagana weryfikacja ręczna.",
     "Import of goods from outside the EU – the VAT treatment depends on customs clearance. Manual review required."),
    ("Nie udało się jednoznacznie ustalić traktowania zakupu.",
     "The purchase treatment could not be determined unambiguously."),
    ("Wykryto sformułowania typowe dla usług finansowych zwolnionych – potwierdź, czy zwolnienie z art. 43 rzeczywiście przysługuje.",
     "Wording typical of exempt financial services was found – confirm that the Art. 43 exemption really applies."),
    # ---- validator flags (validate.py)
    ("LLM nie zwrócił kodu podatkowego.", "The LLM returned no tax code."),
    ("Kod '{code}' nie istnieje w katalogu (możliwa halucynacja modelu).",
     "Code '{code}' does not exist in the catalog (possible model hallucination)."),
    ("Stawka z modelu ({rate}) nie zgadza się z katalogiem dla kodu {code} ({crate}%).",
     "The model rate ({rate}) does not match the catalog for code {code} ({crate}%)."),
    ("Stawka katalogowa {rate}% nie jest na liście stawek modułu {cc} ({rates}) – sprawdź konfigurację kraju.",
     "Catalog rate {rate}% is not in the rate list of module {cc} ({rates}) – check the country configuration."),
    ("Kod {code} jest kodem strony '{side}', a linia to '{ttype}'.",
     "Code {code} is a '{side}' code, but the line is a '{ttype}'."),
    ("Kod {code} obowiązuje w okresie {vfrom} – {vto}, a data dokumentu to {date} (zmiana stawki).",
     "Code {code} is valid from {vfrom} to {vto}, but the document date is {date} (rate change)."),
    ("Konflikt z regułami: model zaproponował {code}, a warstwa reguł dopuszcza tylko {allowed} (traktowanie: {treatment}).",
     "Conflict with the rules: the model proposed {code}, but the rule layer allows only {allowed} (treatment: {treatment})."),
    ("Niska pewność modelu ({conf} < {minc}).", "Low model confidence ({conf} < {minc})."),
    ("Brak uzasadnienia od modelu.", "No justification from the model."),
    ("Warstwa reguł wymaga weryfikacji ręcznej.", "The rule layer requires manual review."),
    ("Warstwa reguł nie ustaliła jednoznacznego traktowania VAT.",
     "The rule layer could not determine a single VAT treatment."),
    # ---- rule notes (rules.py, written in English)
    ("Niepoprawny transaction_type – oczekiwano 'sale' albo 'purchase'.", "transaction_type must be 'sale' or 'purchase'."),
    ("Niepoprawny goods_or_services – oczekiwano 'goods' albo 'services'.", "goods_or_services must be 'goods' or 'services'."),
    ("Opis wygląda na zwolnioną usługę finansową (uproszczona reguła słów kluczowych).",
     "Description looks like an exempt financial service (simplified keyword rule)."),
    ("Brak kraju dostawy / kraju nabywcy.", "Missing ship-to / customer country."),
    ("Krajowa dostawa towarów ({country}). Stawka ({rates}) zależy od produktu.",
     "Domestic supply of goods in {country}. Rate ({rates}) depends on the product."),
    ("Wygląda na wewnątrzwspólnotową dostawę towarów (WDT), ale brakuje numeru VAT UE nabywcy albo jest niepełny.",
     "Looks like an intra-EU supply of goods (WDT), but the customer VAT ID is missing or incomplete."),
    ("Wewnątrzwspólnotowa dostawa towarów (WDT): towary B2B wysłane z {home} do innego kraju UE.",
     "Intra-EU supply of goods (WDT): B2B goods dispatched from {home} to another EU country."),
    ("Możliwa sprzedaż wysyłkowa B2C w UE (OSS). To narzędzie edukacyjne nie wylicza stawki kraju przeznaczenia.",
     "Possible EU B2C distance sale (OSS). This educational tool does not calculate the destination rate."),
    ("Eksport towarów do kraju trzeciego (poza UE), np. do Wielkiej Brytanii po brexicie. W praktyce potrzebny jest dowód wywozu towarów z UE.",
     "Export of goods to a third country (outside the EU), e.g. the United Kingdom after Brexit. In real life, evidence that the goods left the EU is required."),
    ("Na podstawie podanych krajów nie da się ustalić jednego traktowania dostawy towarów.",
     "Could not determine a single goods-supply treatment from the countries provided."),
    ("Możliwa usługa {ref}, ale opis wygląda na wyjątek od zasady miejsca świadczenia.",
     "Possible {ref} service, but the description looks like a place-of-supply exception."),
    ("Usługi B2B, nabywca z siedzibą poza krajem modułu ({country}) – zasada ogólna {ref} (miejsce świadczenia u nabywcy).",
     "B2B services, customer established outside {country} – general rule of {ref} (place of supply at the customer)."),
    ("Możliwe krajowe odwrotne obciążenie ({country}, strona dostawcy): faktura bez VAT, podatek rozlicza nabywca. Warunki trzeba potwierdzić.",
     "Possible domestic reverse charge in {country} (supplier side): no VAT on the invoice, the customer accounts for it. Conditions must be confirmed."),
    ("Krajowe (lub traktowane jak krajowe) świadczenie usług ({country}). Stawka zależy od usługi.",
     "Domestic (or treated-as-domestic) supply of services in {country}. Rate depends on the service."),
    ("Zakup krajowy od dostawcy z kraju modułu ({adj}). Stawka zależy od towaru lub usługi.",
     "Domestic purchase from a {adj} supplier. Rate depends on the product or service."),
    ("Wewnątrzwspólnotowe nabycie towarów (WNT): towary nabyte z innego państwa członkowskiego UE.",
     "Intra-EU acquisition of goods (WNT): goods acquired from another EU Member State."),
    ("{notes} Domyślna stawka w katalogu to {rate}%; towary ze stawką obniżoną wymagałyby innego kodu.",
     "{notes} The catalog default rate is {rate}%; reduced-rate goods would need a different code."),
    ("{notes} Katalog ma kilka kodów WNT (po jednym na stawkę); stawka zależy od towaru.",
     "{notes} The catalog has several acquisition codes (one per rate); the rate follows the goods."),
    ("Import towarów z kraju trzeciego. Cło i VAT z importu są poza zakresem tego narzędzia.",
     "Import of goods from a third country. Customs and import-VAT handling are out of scope here."),
    ("Możliwe krajowe odwrotne obciążenie ({country}, strona nabywcy): VAT rozlicza nabywca. Warunki trzeba potwierdzić.",
     "Possible domestic reverse charge in {country} (customer side): the customer accounts for the VAT. Conditions must be confirmed."),
    ("Zakup krajowy usług od dostawcy z kraju modułu ({adj}). Stawka zależy od usługi.",
     "Domestic purchase of services from a {adj} supplier. Rate depends on the service."),
    ("Import usług z innego kraju UE – odwrotne obciążenie wg {ref}.",
     "Import of services from another EU country – reverse charge under {ref}."),
    ("Import usług spoza UE – odwrotne obciążenie (VAT rozlicza nabywca – {adj}).",
     "Import of services from outside the EU – reverse charge ({adj} customer accounts for VAT)."),
    # ---- country-module messages (countries/*/country.json, English)
    ("{country}: TEDB podaje dla tej kategorii kilka stawek ({rates}) – stawka zależy od dokładnego produktu (kod CN) – sprawdź ręcznie.",
     "{country}: TEDB lists this category at several rates ({rates}) – the rate depends on the exact product (CN code) – check manually."),
    ("Opis wskazuje na dostawę zwolnioną (np. usługi finansowe lub ubezpieczeniowe, art. 132/135 dyrektywy VAT) – potwierdź wg prawa krajowego ({adj}) i sprawdź możliwość opcji opodatkowania.",
     "Description suggests an exempt supply (e.g. financial or insurance services, Art. 132/135 VAT Directive) – confirm under {adj} law and check any option to tax."),
    ("Możliwe krajowe odwrotne obciążenie – {country} ({details}). Obowiązują warunki – sprawdź.",
     "Possible domestic reverse charge in {country} ({details}). Conditions apply – check."),
    # ---- column auto-mapping reasons (automap.py, English)
    ("nagłówek to własna nazwa pola aplikacji '{field}'", "header is the app's own field name '{field}'"),
    ("nagłówek '{header}' to pole ERP {code}", "header '{header}' is the ERP field {code}"),
    ("nagłówek '{header}' = synonim '{syn}'", "header '{header}' = synonym '{syn}'"),
    ("nagłówek '{header}' zawiera słowo '{word}'", "header '{header}' contains the word '{word}'"),
    ("nagłówek '{header}' zawiera '{syn}'", "header '{header}' contains '{syn}'"),
    ("nagłówek '{header}' przypomina '{syn}'", "header '{header}' resembles '{syn}'"),
    ("{pct} wartości to kody krajów ISO", "{pct} of values are ISO country codes"),
    ("{pct} wartości pasuje do wzorców numerów VAT UE", "{pct} of values match EU VAT number patterns"),
    ("{pct} wartości to daty", "{pct} of values are dates"),
    ("{pct} wartości to kody walut", "{pct} of values are currency codes"),
    ("{pct} wartości to kwoty", "{pct} of values are amounts"),
    ("{pct} wartości to typowe stawki VAT", "{pct} of values are common VAT rates"),
    ("{pct} wartości to flagi T/N", "{pct} of values are Y/N flags"),
    ("{pct} wartości wygląda jak wartości pola: {what}", "{pct} of values look like {what} values"),
    ("{pct} wartości to dowolny tekst", "{pct} of values are free text"),
    ("{pct} wartości to małe liczby całkowite", "{pct} of values are small whole numbers"),
    ("{pct} wartości wygląda jak identyfikatory scenariuszy", "{pct} of values look like scenario IDs"),
    ("{pct} wartości wygląda jak numery dokumentów", "{pct} of values look like document numbers"),
    ("{pct} wartości to krótkie kody", "{pct} of values are short code-like strings"),
    ("zaproponowane przez podpowiedź AI / zapisane mapowanie", "suggested by the AI hint / saved mapping"),
    ("nie znaleziono pasującej kolumny", "no matching column found"),
    # ---- VAT <-> Intrastat engine hints (sync/engine.py, English)
    ("dostawa {doc} nie jest w raporcie Intrastat", "delivery {doc} not in the Intrastat report"),
    ("faktura {doc} nie jest w wyciągu VAT WDT/WNT - sprawdź kod VAT", "billing document {doc} not in the intra-EU VAT extract - check the tax code"),
    ("brak / błędny kod CN8 (kartoteka materiału MARC-STAWN)", "CN8 missing / invalid (material master MARC-STAWN)"),
    ("masa netto 0 (kartoteka materiału / waga dostawy)", "net mass 0 (material master / delivery weight)"),
    # ---- terms used inside the templates and in result columns
    ("art. 44 i 196 dyrektywy VAT (usługi B2B – odwrotne obciążenie u nabywcy)",
     "Art. 44 and 196 VAT Directive (B2B services – reverse charge at the customer)"),
    ("art. 196 dyrektywy VAT (odwrotne obciążenie, dostawca z UE)", "Art. 196 VAT Directive (reverse charge, EU supplier)"),
    ("art. 44 dyrektywy VAT", "Art. 44 VAT Directive"),
    ("art. 28b", "Article 28b"),
    ("Opis wygląda na dostawę zwolnioną (np. usługi finansowe / ubezpieczenia, VATCA 2010 Schedule 1) – potwierdź zwolnienie i jego wpływ na odliczenie VAT naliczonego.",
     "Description looks like an exempt supply (e.g. financial services / insurance, VATCA 2010 Schedule 1) – confirm the exemption applies and the effect on input VAT recovery."),
    ("Możliwe usługi budowlane w systemie RCT (odwrotne obciążenie): dotyczy tylko podwykonawcy i wykonawcy głównego przy objętych umowach – potwierdź status RCT i treść faktury.",
     "Possible construction services under RCT (reverse charge): applies only between a sub-contractor and a principal contractor for relevant contracts – confirm RCT status and the invoice wording."),
    ("roboty budowlane i montażowe, złom / odpady – § 92a i nast. ZDPH", "construction and assembly works, scrap/waste – § 92a ff. ZDPH"),
    ("autoliquidation – podwykonawstwo w budownictwie", "autoliquidation – construction subcontracting in the building sector"),
    ("verleggingsregeling – podwykonawstwo budowlane, złom", "verleggingsregeling – construction subcontracting, scrap"),
    ("usługi budowlane, drewno, złom metali, telefony komórkowe i część elektroniki", "construction services, timber, scrap metal, mobile phones and some electronics"),
    ("Holandia", "the Netherlands"),
    ("znalezione", "found"), ("znalezione przez alias", "found via alias"),
    ("zmapowane (auto / potwierdzone)", "mapped (auto / confirmed)"), ("brak (wymagane)", "missing (required)"),
    ("brak (opcjonalne)", "missing (optional)"),
    ("ogólna zasada B2B", "the general B2B rule"),
    ("pieczywo, książki", "bread, books"),
    ("gastronomia, kwiaty", "catering, flowers"),
    ("zweryfikowane", "verified"),
    ("orientacyjne (ogólne)", "indicative (generic)"),
]

_PH = re.compile(r"\{(\w+)\}")


def _compile(template: str) -> re.Pattern:
    parts, pos = [], 0
    for m in _PH.finditer(template):
        parts.append(re.escape(template[pos:m.start()]))
        parts.append("(?P<" + m.group(1) + ">.+?)")
        pos = m.end()
    parts.append(re.escape(template[pos:]))
    return re.compile("".join(parts), re.DOTALL)


# per source language: (pattern, template in the other language, template in the same language)
_PATTERNS: dict[str, list[tuple[re.Pattern, str, str]]] = {"pl": [], "en": []}
_EXACT: dict[str, dict[str, str]] = {"pl": {}, "en": {}}  # target language -> {source text: translation}
for _pl, _en in TEMPLATES:
    if _PH.search(_pl):
        _PATTERNS["pl"].append((_compile(_pl), _en, _pl))
        _PATTERNS["en"].append((_compile(_en), _pl, _en))
    else:
        _EXACT["en"].setdefault(_pl, _en)
        _EXACT["pl"].setdefault(_en, _pl)


@functools.lru_cache(maxsize=1)
def _glossary() -> dict[str, dict[str, str]]:
    """Country names and tax-code catalog descriptions of all country modules, both directions."""
    to_en: dict[str, str] = {}
    to_pl: dict[str, str] = {}
    for cfg in sorted((ROOT / "countries").glob("*/country.json")):
        try:
            raw = json.loads(cfg.read_text(encoding="utf-8"))
        except Exception:
            continue
        en, pl = raw.get("name_en", ""), raw.get("name_pl", "")
        if en and pl and en != pl:
            to_en[pl], to_pl[en] = en, pl
        codes = cfg.parent / "tax_codes.csv"
        if codes.exists():
            with codes.open(encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    e, p = (row.get("description_en") or "").strip(), (row.get("description_pl") or "").strip()
                    if e and p and e != p:
                        to_en.setdefault(p, e)
                        to_pl.setdefault(e, p)
    return {"en": to_en, "pl": to_pl}


def norm_lang(lang: str | None) -> str:
    return "pl" if str(lang or "").lower().startswith("pl") else "en"


@functools.lru_cache(maxsize=50000)
def _tr(text: str, lang: str, depth: int = 0) -> str:
    if depth > 8 or not text:
        return text
    hit = _EXACT[lang].get(text) or _glossary()[lang].get(text)
    if hit:
        return hit
    src = "pl" if lang == "en" else "en"
    for pattern, other, _same in _PATTERNS[src]:
        m = pattern.fullmatch(text)
        if m:
            return other.format(**{k: _tr(v, lang, depth + 1) for k, v in m.groupdict().items()})
    # already in the target language: translate what is inside (e.g. a Polish reason in an English note)
    for pattern, _other, same in _PATTERNS[lang]:
        m = pattern.fullmatch(text)
        if m:
            return same.format(**{k: _tr(v, lang, depth + 1) for k, v in m.groupdict().items()})
    return text


def tr(text, lang: str | None = "en"):
    """Text in the selected language; flags joined with ' | ' are translated one by one."""
    if not isinstance(text, str) or not text.strip():
        return text
    lg = norm_lang(lang)
    if " | " in text:
        return " | ".join(_tr(part.strip(), lg) for part in text.split(" | "))
    return _tr(text.strip(), lg)


def tr_reasons(text, lang: str | None = "en"):
    """Auto-mapping reasons joined with '; '."""
    if not isinstance(text, str) or not text:
        return text
    return "; ".join(tr(part, lang) for part in text.split("; "))


def tr_list(items, lang: str | None = "en") -> list[str]:
    return [tr(x, lang) for x in items or []]
