# Przewodnik: asystent mapowania kodów VAT

To jest część szkoleniowa projektu. README.md jest po angielsku, bo tak zwykle wygląda publiczne portfolio na GitHubie. Ten plik jest po polsku i tłumaczy **co, jak i dlaczego**.

Projekt możesz uczciwie wpisać do CV jako *AI-assisted tax automation* **dopiero wtedy**, gdy umiesz opowiedzieć o nim na rozmowie: co robi warstwa reguł, czym jest structured output, po co jest walidacja i kiedy linia trafia do ręcznej weryfikacji. Ten przewodnik ma Cię do tego przygotować.

> Ważne: to jest ćwiczenie edukacyjne na **przykładowych** danych. To nie jest porada podatkowa i nie służy do rozliczenia JPK_V7 (ani UStVA, ani VAT3) ani do księgowania w prawdziwym ERP.

**Wersja 2** dodaje: rdzeń UE + moduły krajów (PL, DE, IE) jako pliki konfiguracyjne oraz proste demo w przeglądarce (Streamlit). Opisuje je sekcja **3A–3C** i ćwiczenia 7–8. Reszta przewodnika (sekcje 1–6) nadal opisuje podstawy.

---

## 1. Po co w ogóle taki bot?

W codziennej pracy przy silnikach VAT (ONESOURCE, Vertex, kody podatkowe w SAP, mapowanie do JPK) największy problem często nie polega na tym, że „komputer nie umie liczyć 23%”. Trudne jest coś innego:

- **traktowanie transakcji** wynika z kraju, kierunku, towaru/usługi i B2B/B2C (WDT, WNT, art. 28b, eksport, OSS),
- **stawka** przy sprzedaży krajowej zależy od opisu towaru lub usługi (5%, 8% albo 23%),
- **pomyłka** modelu językowego (LLM) może wyglądać bardzo pewnie, a być zwyczajnie błędna.

Dlatego ten projekt nie polega na wrzuceniu faktury do ChatGPT i skopiowaniu odpowiedzi. Ma trzy warstwy, podobnie jak poważniejsze narzędzia tax-tech:

1. **Reguły w Pythonie** – najpierw ustalają traktowanie VAT (miejsce opodatkowania).
2. **Model AI** – proponuje kod, stawkę i krótkie uzasadnienie w formacie JSON.
3. **Walidacja w Pythonie** – sprawdza, czy propozycja w ogóle ma sens wobec katalogu i reguł. Jeśli nie, status to `do weryfikacji ręcznej`.

To jest właśnie *human-in-the-loop*: automat pomaga, ale nie księguje ślepo.

---

## 2. Jak uruchomić projekt

W terminalu, w folderze projektu:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python run.py --mode mock                  # Polska (domyślnie, jak w wersji 1)
python run.py --country DE --mode mock     # Niemcy
python run.py --country IE --mode mock     # Irlandia
pytest -q
```

Po uruchomieniu powstanie plik `output/vat_mapping_report.xlsx` (dla DE i IE: `..._de.xlsx`, `..._ie.xlsx`). Otwórz go w Excelu. Gotowe raporty z trybu mock są też w folderze `examples/`.

Tryb `mock` **nie dzwoni do OpenAI**. Działa w całości offline i jest wyraźnie oznaczony w raporcie jako `MOCK`. Na początek używaj właśnie jego – tak możesz wszystko zobaczyć i zrozumieć bez klucza API i bez wysyłania danych na zewnątrz.

### Opcjonalnie: prawdziwy model OpenAI

1. Załóż konto na platformie OpenAI i wygeneruj klucz API (płatne, przy testach zwykle kilka dolarów).
2. Skopiuj plik `.env.example` do `.env`.
3. Wklej klucz: `OPENAI_API_KEY=sk-...`
4. Uruchom: `python run.py --mode openai`

Pliku `.env` **nigdy nie wgrywasz na GitHuba**. Jest wpisany w `.gitignore`.

Jeśli nie ustawisz klucza, zwykłe `python run.py` samo wybierze tryb mock.

---

## 3. Co jest w folderach – krok po kroku

### `data/sample_invoices.csv` (oraz `_de.csv`, `_ie.csv`)

To 21 **zmyślonych** linii faktur polskiej spółki (dla Niemiec 22 linie, dla Irlandii 25 – patrz sekcja 3A). Każdy wiersz ma kolumnę `is_example_data=YES`. Są tu typowe przypadki, które znasz z pracy:

- sprzedaż krajowa 23% / 8% / 5%,
- WDT do Niemiec i Francji,
- eksport do Wielkiej Brytanii (już państwo trzecie),
- usługa B2B art. 28b do Niderlandów,
- zwolnione usługi finansowe,
- B2C do Włoch (możliwe OSS),
- zakupy: WNT, import usług art. 28b, import usług spoza UE, zakup krajowy,
- trzy linie **celowo niejednoznaczne**: próbki towarów, montaż maszyny w Hiszpanii, opis „Towary – opis niepełny”.

Im lepiej rozumiesz te wiersze, tym łatwiej ocenisz, czy bot robi coś rozsądnego.

### `countries/PL/tax_codes.csv` (i `DE`, `IE`)

To mały **katalog kodów podatkowych**, wzorowany na tabeli z ERP (SAP / Oracle). Każdy kraj ma własny, w swoim folderze `countries/<KRAJ>/`. Każdy kod ma:

- stawkę,
- stronę (`sale` albo `purchase`),
- traktowanie (`domestic`, `wdt`, `export`, `art_28b_sale`, `wnt`, …),
- opis po polsku i angielsku,
- orientacyjne pola **deklaracji** danego kraju w kolumnie `return_boxes`: JPK_V7 (WDT → `K_21`, sprzedaż 23% → `K_19, K_20`), UStVA (WDT → `KZ 41`, 19% → `KZ 81`), VAT3 (WDT → `E1`, VAT od sprzedaży → `T1`).

W prawdziwym projekcie taki katalog jest sercem mapowania. Model **nie może** wymyślać kodów spoza tej listy – walidacja to odrzuci.

### `vat_mapper/models.py`

Same struktury danych: linia faktury, kod z katalogu, wynik reguł, propozycja modelu, wynik końcowy. Żadnej „magii”. Warto otworzyć ten plik jako pierwszy – widać, co przepływa przez program.

### `vat_mapper/rules.py` – warstwa 1

Tu jest logika, którą możesz obronić na rozmowie bez AI:

- Kraj „własny” (domyślnie Polska; w wersji 2 to kraj wybranego modułu) → ten sam kraj, towar lub usługa → sprzedaż/zakup krajowy (stawkę dopiero potem dobierze model albo słowa kluczowe).
- Towar, B2B, wysyłka z PL do innego kraju UE, jest numer VAT → **WDT**.
- Towar, B2C, wysyłka do innego kraju UE → możliwe **OSS**, zawsze do weryfikacji.
- Towar z PL do kraju trzeciego (np. GB) → **eksport**.
- Usługa B2B, klient poza PL → ogólna zasada **art. 28b** (miejsce świadczenia u nabywcy), chyba że opis wygląda na wyjątek (instalacja, nieruchomość, hotel).
- Zakup towaru z UE → **WNT**.
- Zakup usługi z UE → **import usług art. 28b**.
- Zakup usługi spoza UE → import usług z odwrotnym obciążeniem.
- Reguły lokalne z modułu kraju: krajowe odwrotne obciążenie (np. usługi budowlane w DE i IE), zwolnienia, dodatkowe flagi (np. napoje w DE).

Reguły są **świadomie uproszczone**. Nie ma VIES, transakcji łańcuchowych, pełnego OSS ani odprawy celnej. Gdy przypadek jest niepewny, reguły same stawiają flagę do ręcznej weryfikacji. To jest cecha, nie błąd.

### `vat_mapper/llm.py` – warstwa 2

Tu jest **wymienna** warstwa AI (`LlmClient`):

- `MockLlmClient` – działa bez internetu. Zwraca **ten sam kształt JSON** co prawdziwy model, ale decyzję bierze z reguł i prostych słów kluczowych, które w wersji 2 leżą w `country.json` kraju (PL: chleb → 5%, catering → 8%; DE: Lebensmittel → 7%; IE: bread → 0%, catering → 9% od 1.07.2026). W raporcie widać `[MOCK]`.
- `OpenAiLlmClient` – wysyła do API OpenAI opis linii, wynik reguł i katalog, i prosi o JSON:
  `{ "tax_code", "rate", "confidence", "justification" }`.

Dzięki tej wtyczce możesz później podmienić dostawcę (Azure OpenAI, inny model) bez przepisywania reszty programu.

### `vat_mapper/validate.py` – warstwa 3

To jest najważniejsza bariera przed halucynacją. Sprawdza m.in.:

- czy kod w ogóle jest w katalogu **danego kraju** (kod z polskiego katalogu w niemieckim przebiegu to „halucynacja”),
- czy stawka zgadza się z katalogiem,
- czy kod jest po właściwej stronie (sprzedaż/zakup),
- czy kod jest na liście dopuszczonej przez reguły (np. WDT nie może dostać `AO23`),
- czy pewność (`confidence`) jest co najmniej 0,75,
- czy jest uzasadnienie,
- czy same reguły nie kazały już wysłać linii do człowieka.

Tylko gdy **wszystko** przejdzie, status to `OK`. W przeciwnym razie: `do weryfikacji ręcznej` plus lista powodów w kolumnie `flags`.

Próg 0,75 jest w stałej `MIN_ACCEPT_CONFIDENCE`. Łatwo go zmienić – to jedno z ćwiczeń poniżej.

### `vat_mapper/report.py` i `pipeline.py`

`pipeline.py` składa trzy warstwy w kolejności: reguły → propozycja → walidacja. `report.py` zapisuje Excela z trzema arkuszami: linie, podsumowanie, zastrzeżenia. W trybie MOCK kolumna `llm_mode` jest wyróżniona na żółto, linie do weryfikacji na czerwono, zaakceptowane na zielono.

`run.py` to tylko wygodna „obudowa” do uruchamiania z terminala.

`tests/` to automatyczne testy: `test_vat_mapper.py` (rdzeń), `test_countries.py` (moduły krajów, regresja Polski), `test_eu27.py` (27 krajów: spójność, zgodność z TEDB, zmiany stawek 2025–2026), `test_app.py` (demo Streamlit). Dzięki nim po zmianie reguły od razu widzisz, czy nie popsułeś WDT, walidacji albo innego kraju.

---

## 3A. Wersja 2: rdzeń UE + moduły krajów (jak „tax content” w ONESOURCE / Vertex)

W silnikach VAT, które znasz, zwykle jest podział: **silnik obliczeń** (jedna logika) i **treść podatkowa per jurysdykcja** (stawki, kody, mapowanie do deklaracji, reguły lokalne). Ten projekt robi to samo w małej skali:

```
rdzeń UE (kod)                              moduł kraju (pliki konfiguracyjne)
vat_mapper/rules.py  – miejsce opodatk.     countries/PL/country.json + tax_codes.csv
vat_mapper/llm.py    – warstwa AI           countries/DE/country.json + tax_codes.csv
vat_mapper/validate.py – walidacja          countries/IE/country.json + tax_codes.csv
vat_mapper/report.py – raport Excel
```

**Co jest wspólne (rdzeń).** Zasady miejsca świadczenia z Dyrektywy VAT, którą wdrożyły wszystkie państwa UE: dostawa krajowa, dostawa wewnątrzwspólnotowa (WDT / IGL / E1), eksport, usługi B2B w miejscu nabywcy (art. 28b w PL), WNT, import usług z odwrotnym obciążeniem, OSS i zwolnienia (zawsze do weryfikacji). Do tego warstwa AI i walidacja. W kodzie rdzenia **nie ma** wpisanej żadnej stawki, żadnego kodu podatkowego ani pola deklaracji.

**Co jest krajowe (moduł).** W `country.json`:

| Klucz | Do czego służy |
|---|---|
| `code`, `name_en`, `currency`, `return_name` | kim jest kraj i jaka to deklaracja (JPK_V7 / UStVA / VAT3) |
| `standard_rate`, `rates` | stawki, które w ogóle wolno użyć w tym kraju |
| `rates_source` (`url`, `checked_on`) i `check_before_use` | **skąd** są stawki, **kiedy** je sprawdzono i ostrzeżenie „sprawdź przed użyciem” |
| `legal_refs`, `b2b_services_rule_label` | odniesienia do przepisów używane w opisach i w prompcie |
| `exempt_patterns`, `exempt_message` | słowa sugerujące zwolnienie (np. usługi finansowe) – linia zawsze idzie do weryfikacji |
| `domestic_reverse_charge` | krajowe odwrotne obciążenie, np. usługi budowlane w DE (§ 13b ust. 2 pkt 4 UStG) i IE (RCT) |
| `rate_rules` | słowa kluczowe → stawka, opcjonalnie z datami `valid_from` / `valid_to` |
| `local_review_rules` | dodatkowe „zawsze sprawdź”, np. w DE napoje mają 19%, a nie 7% |
| `standard_rate_keywords` | produkty, o których tryb mock „wie”, że mają stawkę podstawową |

Do tego `tax_codes.csv` – tabela kodów jak w ERP, z mapowaniem na pola deklaracji.

**Wybór kraju.** Kraj podmiotu raportującego to ustawienie przebiegu (`--country DE` albo lista w demo), a nie kolumna w pliku faktur. Moduł wybiera katalog, stawki i reguły lokalne, **prompt dla AI dostaje kontekst kraju** (stawki, przepisy, reguły lokalne), a **walidacja sprawdza kod wobec katalogu tego kraju**.

**Co różni kraje w danych przykładowych (zweryfikowano 6.12.2026 – sprawdź przed użyciem):**

- **Niemcy:** 19% i 7%. Od 1.01.2026 jedzenie w restauracji i catering (tylko *Speisen*) mają na stałe 7%, napoje nadal 19% (stąd reguła i flaga przy „Buffet inkl. Getränke”). Pola UStVA: `Kz 81` (19%), `Kz 86` (7%), `Kz 41` (dostawa wewnątrzwsp.), `Kz 43` (eksport), `Kz 21` (usługi B2B dla UE), `Kz 46/47` i `84/85` (§ 13b), `Kz 89/93` + `61` (WNT), `Kz 66`, `Kz 67`.
- **Irlandia:** 23%, 13,5%, 9%, 4,8% i 0%. Od 1.07.2026 gastronomia, jedzenie na wynos i fryzjerstwo przeszły z 13,5% na 9% – dlatego w `rate_rules` są reguły **zależne od daty** (faktura z maja 2026 ma 13,5%, z listopada 9%). Deklaracja VAT3: `T1` (VAT od sprzedaży oraz VAT rozliczony samodzielnie), `T2` (VAT naliczony), `E1/E2` (towary UE), `ES1/ES2` (usługi UE) – w polach E/ES jest **wartość**, nie VAT.
- **Odwrotne obciążenie w budownictwie:** w DE i IE to osobne traktowanie `domestic_reverse_charge`. W Polsce moduł tego nie włącza (`"enabled": false`), więc te same słowa dają zwykłą sprzedaż krajową – zobacz test `test_country_switch_changes_treatment_of_construction_services`. Linie z odwrotnym obciążeniem **zawsze** idą do weryfikacji, bo warunki (np. że nabywca sam jest wykonawcą robót budowlanych) wymagają człowieka.

**Polska działa jak w wersji 1.** Przed refaktoryzacją zapisano wyniki dla 21 linii; po zmianach kody, stawki, pewność, statusy, flagi i uzasadnienia są identyczne, a test `test_poland_results_unchanged_from_version_1` pilnuje tego na stałe.

**Uczciwe zastrzeżenie.** Moduły DE i IE są **orientacyjną treścią szkoleniową**, a nie gotowym silnikiem podatkowym. Pola deklaracji zmieniają się (UStVA co roku), przepisy mają wyjątki, a ja sprawdziłem tylko główne stawki i pola. Zawsze potwierdzaj je w źródle urzędowym i u lokalnego doradcy.

---

## 3B. Jak dodać nowy kraj (krok po kroku)

Przykład: Czechy (`CZ`). Nie dotykasz kodu w `vat_mapper/`.

1. **Folder:** `countries/CZ/`.
2. **Katalog kodów:** skopiuj `countries/DE/tax_codes.csv` jako wzór i zmień kody, stawki i pola deklaracji. Zachowaj słownik `treatment` rdzenia: `domestic`, `wdt`, `export`, `art_28b_sale` (usługi B2B w miejscu nabywcy – historyczna nazwa z PL), `wnt`, `import_services_28b`, `import_services_third`, `import_goods`, `exempt`, `oss`, `domestic_reverse_charge`. Każda stawka dostaje **własny kod** (np. osobny na 21% i na obniżoną).
3. **Konfiguracja:** skopiuj `countries/DE/country.json` i ustaw `code`, nazwy, `standard_rate`, `rates`, `rates_source` (adres URL oraz **dzisiejszą datę sprawdzenia**) i `check_before_use`. Stawki bierz ze źródła urzędowego (ministerstwo finansów, administracja podatkowa, Komisja Europejska) – nie z pamięci i nie od AI.
4. **Dane przykładowe:** dodaj `data/sample_invoices_cz.csv` (oznacz `is_example_data=YES`) i wpisz ścieżkę w kluczu `sample_invoices`.
5. **Uruchom:** `python run.py --country CZ --mode mock`. Kraj pojawi się też automatycznie na liście w demo.
6. **Testy:** uruchom `pytest -q`. Od wersji 3 wszystkie 27 krajów UE już istnieją (sekcja 3D), więc tę instrukcję stosujesz, gdy przebudowujesz moduł ręcznie (dopisz go wtedy do `HAND_BUILT` w `tools/build_eu_modules.py`, a jeśli staje się „detailed”, także do `DETAILED` w `tests/test_eu27.py`). Testy sprawdzą m.in., że stawki w katalogu są na liście stawek kraju, że jest źródło i data sprawdzenia, i że rdzeń działa z nowym modułem.

---

## 3C. Demo w przeglądarce (Streamlit) – uruchomienie na Macu

`app.py` to aplikacja webowa z pulpitem UE-27 (klikana mapa stawek, karty krajów z flagami, lista zmian stawek 2025–2026) i prostym trzystopniowym widokiem kraju: (1) wgraj plik albo użyj danych przykładowych, (2) „Mapuj kody VAT”, (3) kafelki OK / do weryfikacji, wykres statusu, tabela i pobranie Excela. Nagłówek kraju pokazuje flagę, stawki, nazwę formularza i odznakę „zweryfikowane / orientacyjne” z linkiem do źródła. Tryb Mock jest domyślny; OpenAI jest w sekcji „Zaawansowane”. Etykiety interfejsu można przełączyć między angielskim (domyślnie) i polskim. Na górze jest informacja „demo, nie porada podatkowa”.

**Uruchomienie na Macu (Terminal):**

```bash
cd ~/Downloads/ai-vat-mapper          # folder po rozpakowaniu ZIP-a (dostosuj ścieżkę)
python3 --version                     # zalecany Python 3.10 lub nowszy
# jeśli masz starszy: zainstaluj nowszy przez Homebrew:  brew install python

python3 -m venv .venv                 # osobne środowisko dla projektu
source .venv/bin/activate             # po aktywacji w wierszu poleceń pojawia się (.venv)
python -m pip install --upgrade pip
pip install -r requirements.txt

streamlit run app.py                  # otworzy się http://localhost:8501
```

- Przy pierwszym uruchomieniu Streamlit może zapytać o adres e-mail – naciśnij po prostu **Enter**.
- Zatrzymanie aplikacji: **Ctrl+C** w Terminalu. Wyjście ze środowiska: `deactivate`.
- Następnym razem wystarczy: `cd` do folderu, `source .venv/bin/activate`, `streamlit run app.py`.
- Tryb **Mock** nie wysyła niczego na zewnątrz. Tryb **OpenAI** (w sekcji „Advanced” / „Zaawansowane”) wysyła opisy linii do API OpenAI – używaj wyłącznie danych przykładowych. W aplikacji Streamlit klucz wklejasz w tej sekcji (zostaje tylko w Twojej sesji przeglądarki); klucz ustawiony na serwerze obsługuje wyłącznie asystenta zamknięcia miesiąca. Wiersz poleceń `run.py` nadal czyta `OPENAI_API_KEY` z pliku `.env`.
- Zrzuty ekranu: pulpit UE-27 w `examples/app_screenshot.png`, widok kraju w `examples/app_country_screenshot.png`.

---

## 3D. Wersja 3: wszystkie 27 krajów UE i utrzymanie treści podatkowej

**Co się zmieniło?** Do ręcznie zbudowanych modułów PL, DE i IE doszły 24 kolejne. Kod rdzenia (reguły miejsca świadczenia) **nie zmienił się**: skalowanie z 3 do 27 krajów to wyłącznie nowe foldery w `countries/`. Dokładnie tak działa „tax content” w ONESOURCE czy Vertex: silnik jest jeden, a treść jest osobno, dla każdej jurysdykcji.

**Skąd stawki?** Z oficjalnej bazy Komisji Europejskiej **TEDB** (Taxes in Europe Database, DG TAXUD). Ma ona publiczny serwis SOAP, więc nie potrzeba konta ani klucza API.
- `tools/tedb_fetch.py 2026-12-06` pobiera stan stawek na dany dzień dla 27 państw. Zwięzła kopia leży w `countries/_sources/tedb_2026-12-06.json`, jako „dowód”, skąd wzięła się każda liczba.
- Zmiany z lat 2025–2026 znalazłem, pytając TEDB o **dzień przed** i **dzień zmiany**. Przykłady: EE 22 → 24 % od 1.07.2025, RO 19 → 21 % i jedna stawka obniżona 11 % od 1.08.2025, FI 14 → 13,5 % od 1.01.2026, SE żywność 12 → 6 % od 1.04.2026 (czasowo, do 31.12.2027), AT nowa stawka 4,9 % od 1.07.2026. Wynik jest w `countries/_sources/tedb_changes_2025_2026.json`.
- Największe zmiany sprawdziłem dodatkowo na stronach krajowych administracji (EMTA, ANAF, vero.fi, VMI, Skatteverket/Riksdagen, BMF/USP, belgijski Dziennik Urzędowy). Adresy są w `rates_source.additional_sources` każdego kraju.

**Jak powstają moduły?** `tools/build_eu_modules.py` generuje `country.json` i `tax_codes.csv` dla 24 krajów:
- stawki z TEDB (bez stawek regionalnych, np. Madera, Korsyka, wyspy greckie),
- kody stawek historycznych z `valid_to` (np. `EE-S22` do 30.06.2025), które walidacja sprawdza z datą faktury,
- reguły słów kluczowych tworzone z nazw kategorii TEDB (np. „Accommodation provided in hotels…” → `hotel`, `accommodation`),
- reguły zależne od daty (`valid_from` / `valid_to`),
- orientacyjne kategorie krajowego odwrotnego obciążenia (budowlanka, złom, telefony).

**Dwa poziomy jakości (bądź z tym szczery na rozmowie!):**
- **detailed** (23 kraje): pola deklaracji sprawdzone z oficjalnym formularzem lub instrukcją urzędu skarbowego (stan na 6.12.2026), `return_boxes_verified = true`. PL, DE, IE są zbudowane ręcznie (JPK_V7, UStVA, VAT3). Od wersji 3.1 jest 20 krajów generowanych (AT, BE, CY, CZ, DK, EE, ES, FI, FR, HR, HU, IT, LU, LV, NL, PT, RO, SE, SI, SK). W wersji 3.2 doszły BG (справка-декларация, załącznik 13 – formularz z 24.11.2020, nadal publikowany przez NRA; stopka wciąż mówi o lewach), GR (δήλωση Φ.Π.Α. 050, wydanie 2026; pola dla stawek na stałym lądzie, bez stawek wysp egejskich) i LT (FR0600 v03 – od 1.01.2026 nowe pole 29A na 12 %; atmintinė KM1739 ostrzega, że część opisu stawek jest nieaktualna). Pola są zapisane w `tools/return_forms.py`, a każdy `country.json` ma `return_boxes_source` (formularz, wersja, link, data sprawdzenia).
- **indicative** (Malta): pola deklaracji są **ogólne** („[generic] Output VAT – domestic supplies at 21 %”), `return_boxes_verified = false`, a w `country.json` jest powód: brak aktualnej oficjalnej instrukcji pole po polu (S.L. 406.09 ma tylko obrazy formularzy z 2010/2016). Nie użyłem nieoficjalnych poradników. Raport Excel ma kolumnę `return_boxes_status`, arkusz Summary ma wiersz „Return boxes”, a aplikacja Streamlit pokazuje odznakę „VERIFIED” albo „INDICATIVE”.

**Zasada „nie zgaduj”:**
- Gdy TEDB podaje jedną kategorię w kilku stawkach (np. żywność w AT: 4,9/10/13 %), linia idzie do weryfikacji: decyduje kod CN.
- Gdy TEDB przestaje wymieniać kategorię (FR energia, LT ogrzewanie i woda), narzędzie **nie zakłada** stawki podstawowej, tylko oznacza linię do sprawdzenia.
- Wszystko, czego nie zweryfikowałem, jest wypisane w polu `unverified` w `country.json`, na arkuszu Disclaimer i w aplikacji.

**Plik przykładowy dla każdego kraju:** `data/sample_invoices_generic.csv` używa zastępników `HOME` (wybrany kraj), `EU_OTHER` (inny kraj UE) i `HOME_CCY` (waluta kraju). Ten sam plik działa więc z każdym modułem: `python run.py --country SE --mode mock`.

**Jak utrzymywać treść podatkową (tak jak w zespole tax technology):**
1. Raz na kwartał, i zawsze po ogłoszeniu zmiany stawek, uruchom `python tools/tedb_fetch.py <data>`.
2. Nową zmianę dopisz do `tedb_changes_2025_2026.json` (data wejścia w życie, stawka przed i po) i sprawdź ją na stronie krajowej administracji.
3. Uruchom `python tools/build_eu_modules.py`. Nie edytuj ręcznie wygenerowanych plików JSON, bo zmiana zniknie przy następnym generowaniu.
4. Uruchom `pytest -q`. Testy porównują stawkę podstawową **każdego** modułu (także PL/DE/IE) z migawką TEDB, sprawdzają katalogi i przeliczają przykład dla 27 krajów.
5. Pola deklaracji krajów generowanych zmieniasz w `tools/return_forms.py` (nie w CSV), potem znowu generator i testy. Test sprawdza, że każdy kod z katalogu ma pole zapisane z oficjalnego formularza. Formularze zmieniają się co roku – sprawdzaj wersję.

### Ćwiczenie 9. Zrób z Malty moduł „detailed”
Otwórz w przeglądarce aktualną oficjalną instrukcję deklaracji VAT Komisarza ds. Przychodów (Commissioner for Revenue). W `tools/return_forms.py` dodaj wpis `MT` (wzoruj się na `AT`): `form`, `version`, `url`, `note` i pola dla każdego traktowania (`S`, `EXM`, `WDT`, …, `IMP`). Usuń Maltę z `UNVERIFIABLE`. Uruchom `python tools/build_eu_modules.py`, przenieś `MT` do `VERIFIED_GENERATED` w `tests/test_eu27.py` i uruchom `pytest -q`. Nie wpisuj żadnego numeru pola, którego nie widzisz w oficjalnym dokumencie.

---

## 3E. Wersja 3.5: presety ERP (SAP, Oracle) i import z dowolnego systemu

- **Wybór systemu** (Mapper i testy regresji): Ogólny, SAP ECC, SAP S/4HANA, Oracle EBS 11i, Oracle EBS R12 / Fusion Cloud oraz **Inny system / dowolny plik**. Pole „System i wersja” (np. Dynamics 365 F&O) trafia do nagłówka raportu.
- **Mapowanie w obie strony**: plik z polami SAP (BELNR, BUZEI, MWSKZ, KBETR…) lub Oracle (TRX_NUMBER, TAX_RATE_CODE, SELF_ASSESSED_FLAG…) jest wczytywany, a szablony i raporty można pobrać w tych samych nazwach. Wszystkie mapowania są w jednym pliku: `vat_mapper/erp_presets.py` (tabela w README).
- **Opisy nad kolumnami**: w Excelu nad wierszem kodów (MWSKZ, BELNR) jest jasnoniebieski wiersz z czytelnym opisem („Tax code”, „Document number”). Przy wczytywaniu ten wiersz jest wykrywany i pomijany – plik działa z nim i bez niego.
- **Kontrola pól przed analizą**: dla każdego pola opis, kod, status (znalezione / alias / zmapowane / brak wymaganego / brak opcjonalnego), dodatkowe kolumny i podpowiedź, jeśli nagłówki pasują do innego systemu. Analizę można uruchomić dopiero, gdy są wszystkie wymagane pola. Raport do pobrania w Excelu.
- **Dowolny plik**: `vat_mapper/automap.py` dopasowuje kolumny po synonimach nagłówków (EN/PL/DE, nazwy w stylu SAP, Oracle, Dynamics, NetSuite, JDE) i po zawartości pierwszych 2000 wierszy (kody krajów, numery VAT, daty, kwoty, stawki, flagi T/N, B2B/B2C). Każda propozycja ma pewność i uzasadnienie; można ją zmienić w tabeli, zapisać mapowanie (JSON/Excel) i wczytać następnym razem. Wszystko działa **bez klucza API**; AI jest tylko opcjonalną podpowiedzią.
- **Odporność**: separator , ; tab |, kodowania UTF-8 / Windows-1250, wiele arkuszy Excela, przecinek dziesiętny, różne formaty dat, limit 50 MB, czytelne komunikaty zamiast błędów. Pliki nie są zapisywane – przetwarzanie tylko w pamięci sesji.
- Przykłady dla każdego systemu w `data/` (`sample_invoices_sap_s4.csv`, `sample_tax_engine_results_oracle_fusion.csv` itd.), także plik „w stylu Dynamics” z nietypowymi nagłówkami. Testów: 504.

## 3F. Wersja 3.7–3.8: synchronizacja VAT ↔ Intrastat i automatyczna diagnoza różnic

W standardzie SAP raport Intrastat powstaje z **zafakturowanych dokumentów** (VBRK / VBRP, przywozy z MIRO), więc w danym miesiącu VAT i Intrastat obejmują te same faktury. Strona *VAT ↔ Intrastat* (dashboard → **Open VAT ↔ Intrastat**) łączy rejestr VAT (WDT / WNT) z raportem Intrastat (faktura ↔ dokument VAT, XBLNR, zamówienie, VBFA) i rozbija różnicę kraj × miesiąc × kierunek na **wyjaśnione**, **do sprawdzenia** i **niewyjaśnione**.

**Nowość w v3.8: żadna różnica nie zostaje "goła".** Moduł vat_mapper/sync/diagnose.py dla każdej pozycji do sprawdzenia lub niewyjaśnionej szuka przyczyny w danych:

* **Brak w VAT** – numer faktury z linii Intrastat jest szukany w **pełnym rejestrze VAT** (także kody krajowe, inne okresy i spółki). Przykład z grudnia: *faktura FV/2026/12/165 zaksięgowana z kodem A1 (krajowy) – powinna mieć kod WDT E1* → **Korekta VAT** (kod, JPK_V7 za 2026-12, VAT-UE). Gdy faktury nie ma wcale: nieprzekazana do księgowości (VFX3) albo brak faktury zakupu (MIRO).
* **Brak w Intrastat** – zakład (WERKS) albo rodzaj faktury (FKART), których w ogóle nie ma w raporcie, spółka bez raportu (próg?), dostawa z VBFA niewykazana.
* **Różnica wartości** – rozbicie na wartość statystyczną (fracht / ubezpieczenie, Incoterms – jeśli wyjaśnia całość, pozycja jest **poprawna**), kurs (KURSF vs KURRF), ilość × cena (MENGE vs FKIMG) i brakującą pozycję faktury (luka w POSNR).
* **Różnica kierunku** – kod VAT niezgodny z rodzajem dokumentu (faktura sprzedaży F2 z kodem WNT), zwrot bez kodu 21, zły kierunek w Intrastat.
* Do tego: różnica kraju (NIP UE vs adres dostawy), okresu (data faktury vs data księgowania), naprawa (brak rodzaju transakcji), dane podstawowe (CN8 / masa netto), przemieszczenie bez dokumentu VAT, kod spoza mapy.

Każda pozycja dostaje: diagnozę, uzasadnienie (EN / PL), dowody (numery dokumentów i porównane pola), **decyzję** (*Poprawne – bez korekty*, *Korekta VAT*, *Korekta Intrastat*, *Poprawa danych podstawowych*, *Wymaga ręcznej analizy*), kroki, odpowiedzialnego (dział podatkowy, logistyka, dane podstawowe, księgowość AP / AR), **wskazówkę terminu** (ogólną – zawsze "sprawdź krajowe przepisy") i poziom pewności. *Wymaga ręcznej analizy* pojawia się tylko, gdy żadna reguła nie pasuje – wtedy z listą kontrolną.

**Log wyjaśnień** (zakładka *📝 Log wyjaśnień*): propozycje są wypełnione, akceptujesz albo zmieniasz decyzję, dopisujesz komentarz i status *Otwarte / Rozwiązane / Przeniesione*. Log pobierasz jako CSV na koniec miesiąca i wgrywasz w kolejnym – nierozwiązane pozycje wracają jako przeniesione. Cel: **Niewyjaśnione bez działania: 0 EUR**.

Grudzień w danych przykładowych: VAT 1 186 622 → Intrastat 1 179 447 EUR, do sprawdzenia 11 600, niewyjaśnione 9 900 – po diagnozie **wszystko ma decyzję**: 9 900 korekta VAT (kod A1 zamiast E1), 4 800 korekta VAT (okres), 6 800 korekta Intrastat (naprawa bez rodzaju transakcji), poprawa CN8 dla jednej linii. Excel ma arkusze *Diagnosis & actions* i *Resolution log*.

**Jak to powiedzieć na rozmowie:** "Uzgodnienie VAT ↔ Intrastat nie kończy się na liście różnic: każda różnica dostaje przyczynę z danych (np. faktura z krajowym kodem VAT, zakład nieustawiony dla Intrastat, fracht w wartości statystycznej), decyzję, odpowiedzialnego i ślad w logu, który przechodzi na kolejny miesiąc – tak jak robiliśmy to w zespole Tax Technology przed zamknięciem miesiąca."

## 3H. Wersja 3.10: weryfikacja numerów VAT (VIES) i kodów CN8

Dwie nowe strony na dashboardzie.

**Weryfikacja numerów VAT UE (VIES).** Najpierw kontrola offline: format VIES i krajowa cyfra kontrolna (27 państw + XI). Błędna cyfra kontrolna to prawie zawsze literówka w kartotece klienta lub dostawcy (SAP KNA1-STCEG / LFA1-STCEG). Potem sprawdzenie online w oficjalnym REST API VIES Komisji Europejskiej. Jeśli podasz własny numer VAT jako pytającego, VIES zwróci numer potwierdzenia, który zapisujesz w Excelu jako dowód do WDT. Kod: `vat_mapper/vatid/checksum.py` (algorytmy), `vat_mapper/vatid/vies.py` (klient z ponawianiem, pamięcią podręczną i trybem offline). Testy nigdy nie łączą się z siecią: transport HTTP jest podmieniany (`tests/test_vatid.py`). Test na żywo uruchamiasz ręcznie: `VIES_LIVE=1 pytest tests/test_vies_live.py -q`.

**Kontrola kodów CN8.** Pełna Nomenklatura Scalona 2026 (9 791 kodów, oficjalne opisy po angielsku i po polsku, jednostki uzupełniające) i CN 2027 z tabelami korelacji. Dla kodu sprawdzasz: czy istnieje w CN roku okresu sprawozdawczego, czy wymaga jednostki uzupełniającej, czy wygasł (i jaki jest kod następczy) oraz czy zmieni się od stycznia. Źródła danych są opisane w `data/cn/SOURCES.md`, a skrypt `tools/build_cn_data.py` odtwarza pliki z oficjalnych plików Eurostatu i fińskiej służby celnej.

Oba moduły są też podpięte do kontroli Intrastat: nowe kontrole `VAT_ID_CHECKSUM`, `VAT_ID_VIES_INVALID`, `CN8_NOT_IN_CN`, `CN8_EXPIRED`, `CN8_NOT_YET_VALID` i `CN8_CHANGES_NEXT_YEAR`.

## 3G. Wersja 3.9: ocena Intrastat – porównanie spółek, lista luk, pracochłonność i plan

Typowe zlecenie freelance: *pilny problem z Intrastat w niemieckiej spółce*, zakres początkowy: **krótka ocena istniejącego rozwiązania, wskazanie luk lub przyczyn źródłowych, konkretna rekomendacja z szacunkiem pracochłonności wdrożenia i naprawy**. Strona *Ocena Intrastat* (dashboard → **Otwórz ocenę**) robi to na wyciągach danych.

* **Dane** (moduł vat_mapper/assess): pięć wyciągów – sprzedaż OTC (faktury / dostawy), zakupy STP (zamówienia / przyjęcia / MIRO), linie Intrastat, kartoteka materiałów per zakład (CN8, masa netto, jednostka uzupełniająca, kraj pochodzenia) i partnerzy (kraj, NIP VAT UE). Dane przykładowe: NL01 (działa) i DE01 (problem), X–XII 2026. Własne pliki wgrywasz z mapowaniem kolumn.
* **Porównanie**: co trafia do Intrastat w obu spółkach – pokrycie według zakładu, rodzaju faktury / ruchu, typu pozycji, kodu VAT, punktu wysyłki, kraju; rodzaj transakcji; kompletność pól.
* **Lista luk** – każda luka w dokładnie jednej kategorii z ogłoszenia: *dane podstawowe, dane transakcyjne, pola istotne, customizing, uprawnienia*; z dowodami, dokumentami, wartością, przyczyną, rekomendacją, stroną OTC / STP, priorytetem, odpowiedzialnym i osobodniami. **Customizing to wniosek z danych** (np. *ZF2 nigdy nie trafia do Intrastat w DE01, a w NL01 tak → prawdopodobnie brak oznaczenia w customizingu; sprawdź w SPRO*) – demo nie czyta konfiguracji SAP. **Uprawnień nie da się wykryć z danych** – jest lista kontrolna do weryfikacji z SAP security.
* **Pracochłonność i plan**: baza per typ luki × współczynnik wolumenu (do edycji), podział na kategorie i fazy, harmonogram: ocena → poprawki (równolegle) → SIT → UAT → pierwsza zgodna z przepisami deklaracja (korekty wcześniejszych miesięcy wg zasad krajowych).
* **Eksport**: raport Excel i jednostronicowe podsumowanie (HTML / Markdown) do e-maila do klienta. Opcjonalnie dochodzą wnioski z synchronizacji VAT ↔ Intrastat.

Wynik dla DE01 na danych przykładowych: 65 % wartości trafia do Intrastat (NL01: 100 %), 16 luk (customizing 5, dane podstawowe 5, dane transakcyjne 3, pola istotne 2, uprawnienia 1), ok. 32 osobodni i 6 tygodni przy domyślnych założeniach.

**Jak to powiedzieć na rozmowie:** "Zanim zacznę zmieniać customizing, porównuję spółkę, w której Intrastat działa, z tą, w której nie działa: co z OTC i STP trafia do selekcji, czego brakuje w danych podstawowych i na dokumentach, które pola gubią się po drodze. Z tego powstaje lista hipotez do sprawdzenia w SPRO, lista kontrolna uprawnień i szacunek w osobodniach z planem SIT / UAT aż do pierwszej poprawnej deklaracji."

## 4. Kluczowe pojęcia AI (warto umieć je powiedzieć swoimi słowami)

**Prompt.** To instrukcja dla modelu: kim ma być, czego nie wolno mu robić i w jakim formacie ma odpowiedzieć. W tym projekcie prompt mówi wprost: używaj tylko kodów z katalogu, obniż pewność gdy nie wiesz, nie zmyślaj przepisów.

**Structured output.** Zamiast luźnego tekstu w stylu „chyba to 23%”, model musi zwrócić JSON z polami `tax_code`, `rate`, `confidence`, `justification`. Dzięki temu program może to sprawdzić i wpisać do Excela. Gdyby model napisał esej, automatyczna walidacja byłaby bardzo trudna.

**Kontekst w prompcie (country context).** Ten sam model dostaje do każdej linii opis kraju: dozwolone stawki, odniesienia do przepisów i reguły lokalne. Dzięki temu nie „miesza” krajów (np. nie proponuje 7% w Irlandii). To nadal tylko podpowiedź – decyzję kontroluje walidacja wobec katalogu kraju.

**Walidacja (guardrail).** Model nie ma ostatniego słowa. Python porównuje odpowiedź z katalogiem i regułami. To jest różnica między „wrzuciłem faktury do ChatGPT” a „zaprojektowałem kontrolowany proces”.

**Ryzyko halucynacji.** Model potrafi z pełnym spokojem wymyślić kod `VAT23-PL-X`, którego nie ma w ERP, albo podać stawkę 8% przy kodzie 23%. Dlatego testujemy właśnie te sytuacje. Pewny ton odpowiedzi **nie oznacza**, że jest prawdziwa.

**Human-in-the-loop.** Linie niepewne, sprzeczne z regułami albo z niską pewnością idą do specjalisty. W podatkach to normalne i pożądane: automat ma przyspieszyć pracę, a nie podpisać deklaracji.

**RODO / prywatność.** Faktura to często dane kontrahenta, a bywa że też dane osobowe (B2C). Wysyłka prawdziwych faktur do publicznego API (OpenAI, ChatGPT) bez podstawy prawnej i umowy powierzenia jest ryzykowna. Do nauki i do demo używaj danych przykładowych. W firmie pytałbyś o zatwierdzone środowisko (np. Azure OpenAI w ramach umowy spółki, anonimizację, zakaz treningu na danych klienta).

**Pewność modelu (`confidence`).** To nie jest statystyczna pewność jak w modelu podatku VAT. To deklaracja modelu (albo prosty wskaźnik w trybie mock). Dlatego i tak stosujemy twarde reguły i próg.

---

## 5. Jak czytać raport Excel

1. Arkusz **Mapped lines** – każda faktura, kod, stawka, pola JPK_V7, uzasadnienie, `confidence`, `llm_mode`, `status`, `flags`.
2. Arkusz **Summary** – ile linii przyjęto, ile poszło do recenzji, sumy według kodu i według traktowania.
3. Arkusz **Disclaimer** – przypomnienie, że to przykład i jaki był tryb (MOCK albo OPENAI).

Dobre pytanie do siebie po pierwszym uruchomieniu: *czy linie, które ja też bym sprawdził ręcznie, naprawdę mają status „do weryfikacji ręcznej”?* W danych przykładowych tak powinno być m.in. przy OSS (INV-1010), próbkach (INV-3001), montażu w ES (INV-3002) i pustym opisie (INV-3003).

---

## 6. Ćwiczenia – zrób je samodzielnie

Nie musisz robić wszystkich od razu. Każde zostawia w projekcie ślad, o którym możesz opowiedzieć na rozmowie.

### Ćwiczenie 1. Dodaj nowy kod i nową fakturę

Dopisz do `countries/PL/tax_codes.csv` kod sprzedaży krajowej, którego jeszcze nie ma (albo doprecyzuj istniejący), i dodaj wiersz w `data/sample_invoices.csv`, np. „Usługi noclegowe w hotelu w Poznaniu” albo „Transport osób na terenie kraju”. Uruchom `python run.py --mode mock` i sprawdź, jaki kod i jaka stawka wyszły. Czy zgadzasz się z wynikiem?

### Ćwiczenie 2. Naucz tryb mock nowego słowa kluczowego

Otwórz `countries/PL/country.json` i sekcję `rate_rules` (w wersji 1 te listy były w `llm.py` jako `RATE_5_KEYWORDS` i `RATE_8_KEYWORDS`). Dodaj słowo typowe dla stawki obniżonej (np. związane z książką albo cateringiem). Dodaj też linię faktury, która to słowo zawiera, i uruchom testy: `pytest -q`.

### Ćwiczenie 3. Zmień próg pewności

W `vat_mapper/validate.py` stała `MIN_ACCEPT_CONFIDENCE` wynosi `0.75`. Zmień ją na `0.90` i uruchom ponownie `python run.py --mode mock`. Ile linii wpadło do weryfikacji ręcznej? A ile przy progu `0.50`? To dobry sposób, żeby zobaczyć kompromis między automatyzacją a kontrolą.

### Ćwiczenie 4. Dopisz nową regułę

W `vat_mapper/rules.py` dodaj prostą flagę, np. gdy w opisie pojawia się „transakcja łańcuchowa”, „triangulacja” albo „magazyn konsygnacyjny”, traktowanie ma być `unclear` i linia zawsze idzie do recenzji. Dopisz krótką fakturę testową i test w `tests/test_vat_mapper.py`. To jest bardzo „tax-techowe” ćwiczenie: najpierw kontrola ryzyka, potem automatyzacja.

### Ćwiczenie 5. Kolumna z kodem towaru (CN / PKWiU)

Dodaj w pliku faktur opcjonalną kolumnę, np. `commodity_code`. Wczytaj ją w `io_utils.py` i użyj w regułach: konkretny kod może wymusić stawkę 5% albo 8% bez zgadywania z opisu. To zbliża projekt do prawdziwego mapowania tax codes, które znasz z silników VAT.

### Ćwiczenie 6. Porównaj MOCK z OpenAI (gdy masz klucz)

Uruchom ten sam plik dwa razy: `--mode mock` i `--mode openai` (zapisz raporty pod różnymi nazwami, np. `--output output/report_mock.xlsx`). Porównaj kody, stawki i flagi. Gdzie model się nie zgodził z regułami? Czy walidacja to złapała? To najlepsza ilustracja, po co istnieje warstwa 3.

### Ćwiczenie 7. Dodaj własny moduł kraju (tylko pliki konfiguracyjne)

Od wersji 3 wszystkie kraje UE mają moduł wygenerowany z TEDB. Weź jeden, który znasz z pracy (np. Czechy, Francję, Niderlandy), i **przebuduj go ręcznie** według sekcji **3B**: dopisz go do `HAND_BUILT` w generatorze, a potem popraw folder w `countries/`: `tax_codes.csv` na wzór niemieckiego, `country.json`, słowa kluczowe w języku lokalnym, ok. 15 przykładowych linii faktur i uruchomienie `python run.py --country XX --mode mock`. **Stawki sprawdź w źródle urzędowym** i wpisz do `rates_source` adres oraz datę sprawdzenia – to jest część ćwiczenia, a nie dodatek. Na końcu uruchom `pytest -q`. Jeśli musisz zmienić cokolwiek w `vat_mapper/`, zastanów się, czy to nie jest reguła lokalna, która powinna być w `country.json`.

### Ćwiczenie 8. Rozbuduj demo w przeglądarce

Otwórz `app.py` i dodaj do sekcji wyników: (a) wykres słupkowy sum netto według `rule_treatment` (`st.bar_chart` na `frame.groupby("rule_treatment")["net_amount"].sum()`), (b) filtr według `rule_treatment` obok istniejącego przełącznika „Show”, (c) przycisk pobierania wyniku także jako CSV (`frame.to_csv(index=False)`). Uruchom `streamlit run app.py`, sprawdź trzy kraje i dopisz jeden asercyjny test w `tests/test_app.py` (np. że po kliknięciu pojawia się metryka „Lines”).

---

## 7. Co wpisać do CV (po angielsku, uczciwie)

Gdy projekt jest na Twoim GitHubie i potrafisz go omówić:

- Built a VAT tax-code mapping tool in Python covering all 27 EU Member States. It has a common EU place-of-supply rule core and per-country configuration modules: rates, date-dependent rate changes and ERP-style tax-code catalogs.
- Sourced the VAT rates for all 27 countries from the European Commission's TEDB web service (a SOAP client written in Python). I captured the 2025–2026 rate changes with effective dates and cross-checked the major ones on national tax-authority sites. Automated tests keep every module consistent with the official snapshot.
- Mapped every tax code to periodic VAT-return boxes for 26 of the 27 EU countries, verified against the official national forms or guidance current in 2026 (e.g. JPK_V7, UStVA, VAT3, CA3, Modelo 303, U 30, Φ2 050, FR0600, справка-декларация). Each mapping records the form version and source. Malta is labelled as indicative, with the reason, because no current official box-level guidance could be retrieved.
- Added an LLM suggestion layer (OpenAI, country context in the prompt) with structured JSON output and validation against the country's catalog, including code validity dates. A human-in-the-loop workflow flags low-confidence results, unknown codes, rule conflicts and products split across several rates. Offline mock mode; 504 automated pytest tests.
- Delivered a Streamlit web demo: an EU-27 dashboard (clickable map, country cards, rate-change list) and a 3-step country flow (sample or upload, map, review and download), with English/Polish UI labels, as a proof of concept on fictional example data.

Wersja krótka do jednej linijki: *„Python proof of concept: EU-27 VAT tax-code mapping (official TEDB rates, return boxes verified for 26 countries against official forms) with rules + LLM + validation, Streamlit demo.”*

Czego **nie** wpisuj:
- że zbudowałeś produkcyjny silnik VAT albo że „wytrenowałeś własny model AI”,
- że narzędzie zastępuje doradcę podatkowego,
- że mapuje deklaracje VAT wszystkich 27 krajów (dla Malty pola są ogólne) ani że obsługuje wszystkie przypadki szczególne (korekty, proporcja, procedury marży),
- że liczy pełny JPK_V7 / UStVA / VAT3,
- że jesteś ekspertem od VAT w 27 krajach. Stawki pochodzą z oficjalnego źródła, ale reguły lokalne są orientacyjne.

---

## 8. Jak wrzucić to na GitHuba (samodzielnie)

1. Załóż darmowe konto na [github.com](https://github.com), jeśli jeszcze go nie masz.
2. Zainstaluj `git`, jeśli nie jest zainstalowany.
3. W folderze projektu:

```bash
git init
git add .
git status          # upewnij się, że nie ma pliku .env ani klucza API
git commit -m "Initial commit: AI-assisted VAT tax-code mapper"
```

4. Na GitHubie utwórz nowe **publiczne** repozytorium (np. `ai-vat-mapper`) i wykonaj instrukcje, które GitHub pokaże (`git remote add origin ...`, `git push`).

Nie commituj folderu `.venv`, pliku `.env` ani prawdziwych faktur klientów. Przykładowy raport możesz dodać do portfolio, jeśli chcesz, ale nie jest wymagany – rekruter i tak może uruchomić `python run.py --mode mock`.

---

## 9. Jak opowiedzieć o tym na rozmowie (szkic)

„Zrobiłem małe narzędzie do mapowania kodów VAT, bo chciałem pokazać AI w kontekście, który znam – nie chatbot do wszystkiego. Najpierw Python ustala traktowanie transakcji (WDT, art. 28b, WNT, eksport). Potem model proponuje kod i stawkę w JSON, a program sprawdza to wobec katalogu kodów jak w ERP. Jeśli jest konflikt albo niska pewność, linia idzie do mnie, a nie do księgowania. Jest też tryb offline, żeby dało się to zademonstrować bez klucza API. W drugiej wersji rozdzieliłem rdzeń UE od modułów krajów w plikach konfiguracyjnych – tak jak w produktach tax-content rozdziela się silnik od treści per jurysdykcja – i pokazałem to na Polsce, Niemczech i Irlandii, z prostym demo w Streamlit. Stawki i pola deklaracji są orientacyjne, mają źródło i datę sprawdzenia, i wymagają weryfikacji przed realnym użyciem.”

Jeśli rekruter zapyta o ryzyko: wspomnij halucynacje, RODO i to, że confidence modelu to nie dowód poprawności.

Powodzenia w ćwiczeniach. Po ich zrobieniu projekt naprawdę staje się Twoim, a nie tylko przykładu do skopiowania.
