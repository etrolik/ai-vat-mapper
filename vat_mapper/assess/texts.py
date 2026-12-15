"""Texts (EN / PL) for the Intrastat assessment (v3.9.0). Results store codes and parameters; texts are rendered here per language."""

from __future__ import annotations

import pandas as pd

CAT_TEXT = {
    "en": {"MD": "Master data", "TX": "Transactional data", "FLD": "Relevant fields", "CUST": "Customizing", "AUTH": "Authorization"},
    "pl": {"MD": "Dane podstawowe", "TX": "Dane transakcyjne", "FLD": "Pola istotne", "CUST": "Customizing", "AUTH": "Uprawnienia"},
}
PRIORITY_TEXT = {"en": {"high": "high", "medium": "medium", "low": "low"}, "pl": {"high": "wysoki", "medium": "średni", "low": "niski"}}
OWNER_TEXT = {
    "en": {"consultant": "SAP S/4HANA International Trade consultant", "master_data": "Master data team (material / business partner)",
           "key_users": "OTC / STP key users (logistics, purchasing)", "consultant_tax": "SAP consultant + tax team (field mapping)",
           "security": "SAP security / Basis", "tax": "Tax team"},
    "pl": {"consultant": "Konsultant SAP S/4HANA International Trade", "master_data": "Zespół danych podstawowych (materiały / partnerzy)",
           "key_users": "Key userzy OTC / STP (logistyka, zakupy)", "consultant_tax": "Konsultant SAP + zespół podatkowy (mapowanie pól)",
           "security": "SAP security / Basis", "tax": "Zespół podatkowy"},
}
SIDE_TEXT = {"en": {"OTC": "Sales (OTC)", "STP": "Purchasing (STP)", "OTC + STP": "Sales + purchasing (OTC + STP)", "": "-"},
             "pl": {"OTC": "Sprzedaż (OTC)", "STP": "Zakupy (STP)", "OTC + STP": "Sprzedaż + zakupy (OTC + STP)", "": "-"}}
FLOW_TEXT = {"en": {"D": "dispatch", "A": "arrival"}, "pl": {"D": "wywóz", "A": "przywóz"}}
DIM_TEXT = {
    "en": {"plant": "Plant", "doc_type": "Billing type (OTC) / movement type (STP)", "item_category": "Item category (OTC) / PO item category (STP)",
           "tax_code": "Tax code", "shipping_point": "Shipping point (OTC)", "partner_country": "Partner country"},
    "pl": {"plant": "Zakład", "doc_type": "Rodzaj faktury (OTC) / rodzaj ruchu (STP)", "item_category": "Typ pozycji (OTC) / typ pozycji zamówienia (STP)",
           "tax_code": "Kod VAT", "shipping_point": "Punkt wysyłki (OTC)", "partner_country": "Kraj partnera"},
}
FINDING_TEXT = {
    "en": {"ok": "OK - reaches Intrastat", "partial": "Partly missing - check the documents", "zero_vs_ref": "Never reaches Intrastat (reference does) - customizing gap (inferred)",
           "zero_new": "Never reaches Intrastat, not used in the reference - check relevance (inferred)", "zero_both": "Not reported in either company code - check relevance",
           "ref_only": "Used only in the reference company code"},
    "pl": {"ok": "OK - trafia do Intrastat", "partial": "Częściowo brak - sprawdź dokumenty", "zero_vs_ref": "Nigdy nie trafia do Intrastat (w referencyjnej tak) - luka w customizingu (wniosek z danych)",
           "zero_new": "Nigdy nie trafia do Intrastat, nieużywane w spółce referencyjnej - sprawdź istotność (wniosek z danych)",
           "zero_both": "Nie trafia do Intrastat w żadnej spółce - sprawdź istotność", "ref_only": "Występuje tylko w spółce referencyjnej"},
}
FIELD_TEXT = {
    "en": {"md_cn8": "Material master: CN8 commodity code", "md_mass": "Material master: net mass > 0", "md_supp": "Material master: supplementary unit (where the CN8 needs one)",
           "md_origin": "Material master: country of origin", "md_partner_vat": "Partner master: VAT ID of ship-to (dispatches)",
           "tx_incoterms": "Document: Incoterms", "tx_mode": "Document: mode of transport", "tx_region": "Document: region (where the country requires it)",
           "int_cn8": "Intrastat line: CN8", "int_vat": "Intrastat line: partner VAT ID (dispatches)", "int_nature": "Intrastat line: nature of transaction",
           "int_mode": "Intrastat line: mode of transport", "int_region": "Intrastat line: region of origin / destination", "int_origin": "Intrastat line: country of origin"},
    "pl": {"md_cn8": "Kartoteka materiału: kod CN8", "md_mass": "Kartoteka materiału: masa netto > 0", "md_supp": "Kartoteka materiału: jednostka uzupełniająca (gdy CN8 jej wymaga)",
           "md_origin": "Kartoteka materiału: kraj pochodzenia", "md_partner_vat": "Kartoteka partnera: NIP VAT UE odbiorcy (wywóz)",
           "tx_incoterms": "Dokument: Incoterms", "tx_mode": "Dokument: rodzaj transportu", "tx_region": "Dokument: region (gdy kraj go wymaga)",
           "int_cn8": "Linia Intrastat: CN8", "int_vat": "Linia Intrastat: NIP VAT UE partnera (wywóz)", "int_nature": "Linia Intrastat: rodzaj transakcji",
           "int_mode": "Linia Intrastat: rodzaj transportu", "int_region": "Linia Intrastat: region pochodzenia / przeznaczenia", "int_origin": "Linia Intrastat: kraj pochodzenia"},
}
PHASE_TEXT = {
    "en": {"ASSESS": "1. Assessment", "FIX_CUST": "2a. Fixes - customizing & authorizations", "FIX_MD": "2b. Fixes - master data",
           "FIX_DATA": "2c. Fixes - transactional data & relevant fields", "SIT": "3. SIT", "UAT": "4. UAT", "GOLIVE": "5. First legally compliant Intrastat declaration"},
    "pl": {"ASSESS": "1. Ocena (assessment)", "FIX_CUST": "2a. Poprawki - customizing i uprawnienia", "FIX_MD": "2b. Poprawki - dane podstawowe",
           "FIX_DATA": "2c. Poprawki - dane transakcyjne i pola istotne", "SIT": "3. SIT", "UAT": "4. UAT", "GOLIVE": "5. Pierwsza zgodna z przepisami deklaracja Intrastat"},
}
PHASE_NOTE = {
    "en": {"ASSESS": "Confirm the hypotheses in the system: compare customizing of the reference and the problematic company code, run the selection with logs.",
           "FIX_CUST": "Customizing changes in DEV, transport to QAS; role / job-user changes with SAP security.",
           "FIX_MD": "Maintain CN8, net mass, supplementary unit, country of origin and partner VAT IDs (mass maintenance where possible).",
           "FIX_DATA": "Correct open documents (Incoterms, mode of transport, tax codes), field mapping for region / VAT ID / nature of transaction.",
           "SIT": "System integration test of OTC and STP scenarios end to end: document -> selection -> Intrastat line -> file.",
           "UAT": "Business acceptance with tax and logistics key users, sign-off of test cases and the reconciliation to the VAT register.",
           "GOLIVE": "Transport to production, first declaration on the corrected setup; submit corrections of earlier periods per the national rules (e.g. Destatis in DE) and agree cut-off with the tax team."},
    "pl": {"ASSESS": "Potwierdzenie hipotez w systemie: porównanie customizingu spółki referencyjnej i problematycznej, przebieg selekcji z logami.",
           "FIX_CUST": "Zmiany customizingu w DEV, transport do QAS; zmiany ról / użytkownika zadań z SAP security.",
           "FIX_MD": "Uzupełnienie CN8, masy netto, jednostki uzupełniającej, kraju pochodzenia i NIP VAT UE partnerów (masowo, gdzie się da).",
           "FIX_DATA": "Poprawa otwartych dokumentów (Incoterms, rodzaj transportu, kody VAT), mapowanie pól: region / NIP VAT UE / rodzaj transakcji.",
           "SIT": "Test integracyjny scenariuszy OTC i STP od początku do końca: dokument -> selekcja -> linia Intrastat -> plik.",
           "UAT": "Akceptacja biznesowa z key userami podatków i logistyki, odbiór przypadków testowych i uzgodnienie z rejestrem VAT.",
           "GOLIVE": "Transport na produkcję, pierwsza deklaracja na poprawionych ustawieniach; korekty wcześniejszych okresów zgodnie z krajowymi zasadami (np. Destatis w DE), cut-off uzgodniony z zespołem podatkowym."},
}

# area, item EN, item PL, how to verify EN, how to verify PL
AUTH_CHECKLIST = [
    ("selection", "Access to the Intrastat selection / declaration apps (International Trade, Fiori) and the related transactions for company code {prob}",
     "Dostęp do aplikacji selekcji / deklaracji Intrastat (International Trade, Fiori) i powiązanych transakcji dla spółki {prob}",
     "Run the selection with the test user; on an error check SU53 and the assigned business roles / catalogs.",
     "Uruchom selekcję użytkownikiem testowym; przy błędzie sprawdź SU53 i przypisane role biznesowe / katalogi."),
    ("org_levels", "Organizational levels in the roles: company code {prob}, plants, sales organization, purchasing organization",
     "Poziomy organizacyjne w rolach: spółka {prob}, zakłady, organizacja sprzedaży, organizacja zakupów",
     "Compare the role values with the user who runs {ref} successfully.", "Porównaj wartości w rolach z użytkownikiem, który poprawnie obsługuje {ref}."),
    ("display", "Display authorization for the source documents (billing documents, deliveries, purchase orders, material documents, supplier invoices)",
     "Uprawnienie do wyświetlania dokumentów źródłowych (faktury, dostawy, zamówienia zakupu, dokumenty materiałowe, faktury zakupu)",
     "Selection results with missing documents only for some plants / organizations point to authorization filters.",
     "Brak dokumentów tylko dla części zakładów / organizacji w wyniku selekcji wskazuje na filtry uprawnień."),
    ("job_user", "Background job user of the periodic Intrastat selection has the same authorizations (incl. {prob})",
     "Użytkownik zadania w tle (okresowa selekcja Intrastat) ma te same uprawnienia (w tym {prob})",
     "Check the job definition and log (SM37) and the job user's roles.", "Sprawdź definicję i log zadania (SM37) oraz role użytkownika zadania."),
    ("output", "Output / file download of the declaration (e.g. XML for the national portal) and access to the target folder",
     "Generowanie pliku / pobranie deklaracji (np. XML do portalu krajowego) i dostęp do katalogu docelowego",
     "Create the file in QAS with the business user and the job user.", "Utwórz plik w QAS użytkownikiem biznesowym i użytkownikiem zadania."),
    ("maintain", "Change authorization for Intrastat data corrections and for the master data fields (CN8, weights, origin, partner VAT ID)",
     "Uprawnienie do zmian danych Intrastat i pól danych podstawowych (CN8, wagi, pochodzenie, NIP VAT UE partnera)",
     "Agree who corrects what (tax, logistics, master data) and test it with those users.", "Ustal, kto co poprawia (podatki, logistyka, dane podstawowe) i przetestuj na tych użytkownikach."),
    ("sod", "Segregation of duties: preparing vs approving / submitting the declaration",
     "Rozdział obowiązków: przygotowanie vs zatwierdzenie / wysłanie deklaracji",
     "Check against the company's SoD rules.", "Sprawdź zgodność z zasadami SoD w firmie."),
]

# rule -> (title EN, title PL, evidence EN, evidence PL, root cause EN, root cause PL, recommendation EN, recommendation PL)
RULE_TEXT = {
    "CUST_PLANT": ("Plant {value} never reaches Intrastat", "Zakład {value} nigdy nie trafia do Intrastat",
                   "{lines} Intrastat-relevant lines of plant {value} in {prob} ({value_eur}, {months}) have no Intrastat line; other plants of {prob} ({others}) do.",
                   "{lines} linii zakładu {value} w {prob} ({value_eur}, {months}) bez linii Intrastat; inne zakłady {prob} ({others}) trafiają.",
                   "Inferred from data: plant {value} is likely not assigned / not flagged Intrastat-relevant in customizing (e.g. a new plant). Hypothesis - verify in SPRO / International Trade settings.",
                   "Wniosek z danych: zakład {value} prawdopodobnie nie jest przypisany / oznaczony jako istotny dla Intrastat w customizingu (np. nowy zakład). Hipoteza - sprawdź w SPRO / ustawieniach International Trade.",
                   "Compare the Intrastat settings of plant {value} with a working plant, add the plant (reporting unit, region), transport, re-run the selection for the affected months.",
                   "Porównaj ustawienia Intrastat zakładu {value} z działającym zakładem, dodaj zakład (jednostka sprawozdawcza, region), transport, ponowna selekcja za objęte miesiące."),
    "CUST_DOC_TYPE": ("{what} {value} never reaches Intrastat", "{what} {value} nigdy nie trafia do Intrastat",
                      "{lines} Intrastat-relevant lines with {what_l} {value} in {prob} ({value_eur}, {months}) have no Intrastat line; {ref_part}",
                      "{lines} linii z: {what_l} {value} w {prob} ({value_eur}, {months}) bez linii Intrastat; {ref_part}",
                      "Inferred from data: {what_l} {value} is likely not flagged Intrastat-relevant in customizing of {prob}. Hypothesis - verify in SPRO / International Trade settings.",
                      "Wniosek z danych: {what_l} {value} prawdopodobnie nie jest oznaczony jako istotny dla Intrastat w customizingu {prob}. Hipoteza - sprawdź w SPRO / ustawieniach International Trade.",
                      "Compare the Intrastat relevance of {what_l} {value} with {ref}, set it consistently, transport, re-run the selection and check the declaration lines.",
                      "Porównaj istotność dla Intrastat ({what_l} {value}) z {ref}, ustaw spójnie, transport, ponowna selekcja i kontrola linii deklaracji."),
    "CUST_ITEM_CAT": ("Item category {value} never reaches Intrastat", "Typ pozycji {value} nigdy nie trafia do Intrastat",
                      "{lines} Intrastat-relevant lines with item category {value} in {prob} ({value_eur}, {months}) have no Intrastat line; {ref_part}",
                      "{lines} linii z typem pozycji {value} w {prob} ({value_eur}, {months}) bez linii Intrastat; {ref_part}",
                      "Inferred from data: item category {value} (often a customer copy of a standard one, e.g. ZTAN of TAN) is likely missing in the Intrastat relevance settings. Hypothesis - verify in SPRO.",
                      "Wniosek z danych: typ pozycji {value} (często kopia standardowego, np. ZTAN z TAN) prawdopodobnie nie jest w ustawieniach istotności Intrastat. Hipoteza - sprawdź w SPRO.",
                      "Add item category {value} to the Intrastat relevance settings like its standard original, transport, re-run the selection.",
                      "Dodaj typ pozycji {value} do ustawień istotności Intrastat jak jego standardowy pierwowzór, transport, ponowna selekcja."),
    "CUST_NATURE": ("Wrong nature of transaction for {doc_type} / {item_category}", "Błędny rodzaj transakcji dla {doc_type} / {item_category}",
                    "{n_docs} Intrastat lines of {doc_type} / {item_category} in {prob} carry nature of transaction {prob_nature}; {ref} reports {ref_nature}; the documents carry {doc_nature}.",
                    "{n_docs} linii Intrastat ({doc_type} / {item_category}) w {prob} ma rodzaj transakcji {prob_nature}; {ref} wykazuje {ref_nature}; dokumenty mają {doc_nature}.",
                    "Inferred from data: the default nature of transaction (business transaction type) for {doc_type} / {item_category} likely differs in customizing of {prob}. Hypothesis - verify the defaults in SPRO.",
                    "Wniosek z danych: domyślny rodzaj transakcji dla {doc_type} / {item_category} prawdopodobnie inaczej ustawiony w customizingu {prob}. Hipoteza - sprawdź wartości domyślne w SPRO.",
                    "Align the default with {ref} ({ref_nature}), correct the reported lines of past months (correcting declarations).",
                    "Ujednolić wartość domyślną z {ref} ({ref_nature}), skorygować wykazane linie z poprzednich miesięcy (deklaracje korygujące)."),
    "MD_CN8": ("Commodity code (CN8) missing in the material master", "Brak kodu CN8 w kartotece materiału",
               "{n_objects} material / plant combinations without a valid CN8: {items}; {n_docs} documents, {value_eur}.",
               "{n_objects} kombinacji materiał / zakład bez poprawnego CN8: {items}; {n_docs} dokumentów, {value_eur}.",
               "Commodity code not maintained per plant (e.g. new plant or material extended without foreign-trade data).",
               "Kod CN nieutrzymany dla zakładu (np. nowy zakład lub materiał rozszerzony bez danych handlu zagranicznego).",
               "Maintain the commodity code per plant (mass maintenance), add a check to the material-creation workflow, correct the lines already reported.",
               "Uzupełnij kod CN dla zakładu (masowo), dodaj kontrolę do procesu zakładania materiału, popraw już wykazane linie."),
    "MD_MASS": ("Net mass missing in the material master", "Brak masy netto w kartotece materiału",
                "{n_objects} material / plant combinations with net mass 0: {items}; {n_docs} documents, {value_eur}.",
                "{n_objects} kombinacji materiał / zakład z masą netto 0: {items}; {n_docs} dokumentów, {value_eur}.",
                "Net weight not maintained in the material master, so the Intrastat line gets 0 kg.",
                "Masa netto nieutrzymana w kartotece materiału, więc linia Intrastat ma 0 kg.",
                "Maintain net weight and weight unit; check the conversion to kg on the Intrastat line.",
                "Uzupełnij masę netto i jednostkę wagi; sprawdź przeliczenie na kg w linii Intrastat."),
    "MD_SUPP": ("Supplementary unit missing", "Brak jednostki uzupełniającej",
                "{n_objects} material / plant combinations whose CN8 needs a supplementary unit ({units}) have none: {items}; {n_docs} documents.",
                "{n_objects} kombinacji materiał / zakład, których CN8 wymaga jednostki uzupełniającej ({units}), jej nie ma: {items}; {n_docs} dokumentów.",
                "Unit of measure conversion to the supplementary unit not maintained.",
                "Brak przeliczenia jednostki miary na jednostkę uzupełniającą.",
                "Maintain the unit conversion (e.g. pairs, pieces, litres) for these materials.",
                "Uzupełnij przeliczniki jednostek (np. pary, sztuki, litry) dla tych materiałów."),
    "MD_ORIGIN": ("Country of origin missing in the material master", "Brak kraju pochodzenia w kartotece materiału",
                  "{n_objects} material / plant combinations without country of origin: {items}; {n_docs} documents, {value_eur}.",
                  "{n_objects} kombinacji materiał / zakład bez kraju pochodzenia: {items}; {n_docs} dokumentów, {value_eur}.",
                  "Country of origin not maintained per plant; it is mandatory for arrivals and (since 2022) for dispatches.",
                  "Kraj pochodzenia nieutrzymany dla zakładu; obowiązkowy dla przywozu i (od 2022) dla wywozu.",
                  "Maintain the country of origin (supplier declarations), correct the reported lines.",
                  "Uzupełnij kraj pochodzenia (deklaracje dostawców), popraw wykazane linie."),
    "MD_PARTNER_VAT": ("Customer VAT ID missing (dispatches)", "Brak NIP VAT UE klienta (wywóz)",
                       "Ship-to parties without VAT ID: {items}; {n_docs} dispatch documents, {value_eur}.",
                       "Odbiorcy bez NIP VAT UE: {items}; {n_docs} dokumentów wywozu, {value_eur}.",
                       "Partner VAT ID not maintained in the business partner; it is mandatory on dispatch lines (and needed for the EC Sales List).",
                       "NIP VAT UE nieutrzymany w danych partnera; obowiązkowy w liniach wywozu (i potrzebny do informacji podsumowującej).",
                       "Maintain and validate the VAT IDs (VIES), block new intra-EU customers without one.",
                       "Uzupełnij i zweryfikuj NIP VAT UE (VIES), blokuj nowych klientów UE bez numeru."),
    "MD_PARTNER_MISSING": ("Partner not in the partner extract", "Partner spoza wyciągu partnerów",
                           "Partners used on Intrastat-relevant documents but missing in the partner extract: {items}.",
                           "Partnerzy z dokumentów istotnych dla Intrastat, których brak w wyciągu partnerów: {items}.",
                           "Incomplete extract or partner not extended to the company code / sales area.",
                           "Niepełny wyciąg lub partner nierozszerzony na spółkę / obszar sprzedaży.",
                           "Complete the extract and check the partner data (country, VAT ID).",
                           "Uzupełnij wyciąg i sprawdź dane partnera (kraj, NIP VAT UE)."),
    "TX_TAX_CODE": ("Cross-border goods posted with a domestic tax code", "Towar transgraniczny z krajowym kodem VAT",
                    "{n_docs} intra-EU goods documents ({countries}) with domestic tax code {codes}, {value_eur}.",
                    "{n_docs} dokumentów wewnątrzunijnych ({countries}) z krajowym kodem VAT {codes}, {value_eur}.",
                    "Tax determination on the document (customer / material tax classification, condition records) gave a domestic code; Intrastat and VAT register (WDT / WNT) diverge.",
                    "Ustalanie podatku na dokumencie (klasyfikacja klienta / materiału, rekordy warunków) dało kod krajowy; Intrastat i rejestr VAT (WDT / WNT) się rozjeżdżają.",
                    "Correct the VAT treatment with the tax team (corrective invoice / reposting), fix the tax determination; reconcile with the VAT <-> Intrastat sync.",
                    "Popraw rozliczenie VAT z zespołem podatkowym (faktura korygująca / przeksięgowanie), popraw ustalanie podatku; uzgodnij w synchronizacji VAT <-> Intrastat."),
    "TX_TRANSPORT": ("Mode of transport missing on documents", "Brak rodzaju transportu na dokumentach",
                     "{lines} Intrastat-relevant lines without mode of transport ({n_docs} documents, {value_eur}).",
                     "{lines} linii istotnych dla Intrastat bez rodzaju transportu ({n_docs} dokumentów, {value_eur}).",
                     "Mode of transport not entered on the delivery / purchase order (no default per shipping point or route).",
                     "Rodzaj transportu niewprowadzony na dostawie / zamówieniu (brak wartości domyślnej per punkt wysyłki lub trasa).",
                     "Make the field mandatory or default it (shipping point / route / vendor), correct the open documents.",
                     "Ustaw pole jako obowiązkowe lub z wartością domyślną (punkt wysyłki / trasa / dostawca), popraw otwarte dokumenty."),
    "TX_INCOTERMS": ("Incoterms missing on documents", "Brak Incoterms na dokumentach",
                     "{lines} Intrastat-relevant lines without Incoterms ({n_docs} documents, {value_eur}).",
                     "{lines} linii istotnych dla Intrastat bez Incoterms ({n_docs} dokumentów, {value_eur}).",
                     "Incoterms not copied from the customer / vendor master or the order; needed for the statistical value and plausibility checks.",
                     "Incoterms nieprzeniesione z kartoteki klienta / dostawcy ani zamówienia; potrzebne do wartości statystycznej i kontroli wiarygodności.",
                     "Maintain Incoterms in the partner master and the order types, correct the open documents.",
                     "Uzupełnij Incoterms w kartotekach partnerów i rodzajach zleceń, popraw otwarte dokumenty."),
    "TX_NOT_SELECTED": ("Documents not selected for Intrastat", "Dokumenty niewybrane do Intrastat",
                        "{lines} Intrastat-relevant {side_l} lines in {prob} ({value_eur}) have no Intrastat line and no common customizing pattern.",
                        "{lines} linii istotnych dla Intrastat ({side_l}) w {prob} ({value_eur}) bez linii Intrastat i bez wspólnego wzorca w customizingu.",
                        "Document-level cause: not released to accounting, incomplete, blocked, wrong period in the selection or created after the selection run.",
                        "Przyczyna na poziomie dokumentu: nieprzekazany do księgowości, niekompletny, zablokowany, zły okres selekcji lub utworzony po selekcji.",
                        "Check the selection log and the documents one by one, re-run the selection for the period.",
                        "Sprawdź log selekcji i dokumenty pojedynczo, ponowna selekcja za okres."),
    "FLD_REGION": ("Region of origin / destination empty on Intrastat lines", "Pusty region pochodzenia / przeznaczenia w liniach Intrastat",
                   "{lines} Intrastat lines of {prob} (plants {plants}) have no region, required in {country}; the documents carry it on {with_source} of them.",
                   "{lines} linii Intrastat {prob} (zakłady {plants}) bez regionu, wymaganego w {country}; dokumenty mają go w {with_source} z nich.",
                   "Relevant field not transferred to the Intrastat line (region determination from the plant / shipping point not set up).",
                   "Pole istotne nieprzenoszone do linii Intrastat (brak ustalania regionu z zakładu / punktu wysyłki).",
                   "Set up the region determination (plant address / region per plant), test it, correct the reported months.",
                   "Ustaw ustalanie regionu (adres zakładu / region per zakład), przetestuj, popraw wykazane miesiące."),
    "FLD_PARTNER_VAT": ("Partner VAT ID not transferred to Intrastat", "NIP VAT UE partnera nieprzenoszony do Intrastat",
                        "{lines} dispatch lines without partner VAT ID although the partner master has it ({items}).",
                        "{lines} linii wywozu bez NIP VAT UE partnera, choć kartoteka partnera go ma ({items}).",
                        "The VAT ID is read from another partner function (e.g. sold-to instead of ship-to) or not mapped to the Intrastat field.",
                        "NIP VAT UE czytany z innej funkcji partnera (np. zleceniodawca zamiast odbiorcy) lub niezmapowany do pola Intrastat.",
                        "Check which partner function feeds the Intrastat VAT ID and align it with {ref}; correct the reported lines.",
                        "Sprawdź, która funkcja partnera zasila NIP VAT UE w Intrastat, i ujednolić z {ref}; popraw wykazane linie."),
    "FLD_NATURE": ("Nature of transaction empty on Intrastat lines", "Pusty rodzaj transakcji w liniach Intrastat",
                   "{lines} Intrastat lines without nature of transaction.", "{lines} linii Intrastat bez rodzaju transakcji.",
                   "No default and no value on the document.", "Brak wartości domyślnej i brak wartości na dokumencie.",
                   "Set the defaults per billing type / item category / movement type.", "Ustaw wartości domyślne per rodzaj faktury / typ pozycji / rodzaj ruchu."),
    "FLD_MODE": ("Mode of transport lost on the way to Intrastat", "Rodzaj transportu gubiony w drodze do Intrastat",
                 "{lines} Intrastat lines without mode of transport although the documents carry it.",
                 "{lines} linii Intrastat bez rodzaju transportu, choć dokumenty go mają.",
                 "Field not mapped from the delivery / foreign-trade header to the Intrastat line.",
                 "Pole niemapowane z dostawy / nagłówka handlu zagranicznego do linii Intrastat.",
                 "Check the field mapping, correct the reported lines.", "Sprawdź mapowanie pól, popraw wykazane linie."),
    "AUTH_FLOW": ("No {side_l} lines reach Intrastat in {prob}", "Żadna linia ({side_l}) nie trafia do Intrastat w {prob}",
                  "{lines} Intrastat-relevant {side_l} lines in {prob}, none in Intrastat; {ref} reports this flow.",
                  "{lines} linii istotnych dla Intrastat ({side_l}) w {prob}, żadna w Intrastat; {ref} wykazuje ten strumień.",
                  "Hypothesis (cannot be proven from data): the selection for {prob} / this flow is not set up (customizing) or the selection / job user lacks authorization for {prob}.",
                  "Hipoteza (niemożliwa do udowodnienia z danych): selekcja dla {prob} / tego strumienia nie jest ustawiona (customizing) albo użytkownik selekcji / zadania nie ma uprawnień do {prob}.",
                  "Run the selection for {prob} with an authorized test user and check SU53 / the job log; compare with the {ref} setup.",
                  "Uruchom selekcję dla {prob} uprawnionym użytkownikiem testowym, sprawdź SU53 / log zadania; porównaj z ustawieniami {ref}."),
    "AUTH_CHECKLIST": ("Authorization checklist - to verify", "Lista kontrolna uprawnień - do weryfikacji",
                       "Authorizations cannot be detected from extracted data: {items} checks to verify with SAP security (see the checklist).",
                       "Uprawnień nie da się wykryć z wyciągów danych: {items} punktów do weryfikacji z SAP security (patrz lista kontrolna).",
                       "Unknown - to verify.", "Nieznana - do weryfikacji.",
                       "Walk through the checklist with SAP security for {prob}; compare roles and the job user with {ref}.",
                       "Przejdź listę kontrolną z SAP security dla {prob}; porównaj role i użytkownika zadania z {ref}."),
    "SYNC": ("VAT <-> Intrastat sync: {diag}", "Synchronizacja VAT <-> Intrastat: {diag}",
             "{items} open items of company code {company} in the VAT <-> Intrastat sync, {value_eur}.",
             "{items} otwartych pozycji spółki {company} w synchronizacji VAT <-> Intrastat, {value_eur}.",
             "{reason}", "{reason}", "{actions}", "{actions}"),
}

UI = {
    "en": {
        "title": "Intrastat assessment - company-code comparison",
        "nav_title": "🧭 New in v3.9: Intrastat assessment - company-code comparison, gaps, effort and plan",
        "nav_text": "Compare a working reference company code with a problematic one (e.g. a German company code): what reaches Intrastat, gaps by master data / transactional data / relevant fields / customizing / authorization, effort estimate and a phased remediation plan - with an Excel report and a one-page summary.",
        "open": "Open assessment",
        "intro": "A short assessment of an existing Intrastat solution on **extracted data** (OTC and STP documents, Intrastat lines, material and partner master): compare a working **reference** company code with the **problematic** one, find gaps or root causes, and get a recommendation with an implementation and remediation effort estimate. Customizing and authorization findings are **inferred from data - hypotheses to verify in the system** (SPRO, roles); the demo never reads SAP configuration.",
        "data": "Data", "src_sample": "Sample data (NL01 reference, DE01 problematic, Oct-Dec 2026)", "src_upload": "Upload my extracts",
        "sample_info": "Fictional SAP-like extracts of one client: NL01 (Netherlands) runs Intrastat without findings, DE01 (Germany) has an urgent Intrastat issue. Sales (OTC: billing / delivery), purchasing (STP: PO / goods receipt / MIRO), Intrastat lines, material master per plant and partners.",
        "upload_help": "One file per extract (CSV or Excel), several company codes in one file. Columns are matched by SAP technical name or alias; check the mapping below.",
        "upload_missing": "Upload at least the OTC or STP extract and the Intrastat lines.",
        "mapping": "Column mapping - {kind}", "not_mapped": "(not mapped)", "missing_fields": "Required fields not mapped: {fields}",
        "kind_otc": "Sales (OTC): billing / delivery items", "kind_stp": "Purchasing (STP): PO / goods receipt / invoice", "kind_intrastat": "Intrastat lines",
        "kind_materials": "Material master (per plant)", "kind_partners": "Partners (customers / vendors)",
        "ref": "Reference company code (works)", "prob": "Problematic company code", "same_cc": "Pick two different company codes.",
        "home": "Country of {cc}",
        "tab_cmp": "1. Comparison", "tab_gaps": "2. Gap list", "tab_effort": "3. Effort & plan", "tab_auth": "4. Authorization checklist", "tab_export": "5. Export",
        "kpi_cand": "Intrastat-relevant lines", "kpi_cov": "Value coverage", "kpi_complete": "Complete Intrastat lines", "kpi_otc": "OTC coverage", "kpi_stp": "STP coverage",
        "kpi_value": "Relevant value",
        "cmp_head": "What reaches Intrastat - {ref} (reference) vs {prob} (problematic)",
        "cmp_caption": "Intrastat-relevant = goods to / from another EU Member State (services, value-only credit / debit memos, domestic and non-EU documents excluded). Coverage = value of the relevant documents that have an Intrastat line.",
        "dim": "Compare by", "cov_chart": "Value coverage by {dim}",
        "fields_head": "Completeness of master data, documents and Intrastat lines",
        "nature_head": "Nature of transaction per billing type / item category / movement type",
        "inferred_note": "Findings marked 'inferred' come from comparing data of the two company codes. They point to where to look in customizing - verify in SPRO / International Trade settings before changing anything.",
        "gaps_head": "Gap list for {prob}", "gaps_caption": "Each gap belongs to exactly one category of the scope: master data, transactional data, relevant fields, customizing, authorization. Effort = base effort of the rule x volume factor (editable in tab 3).",
        "filter_cat": "Categories", "gap_pick": "Details for gap", "sync_add": "Add findings of the VAT <-> Intrastat sync",
        "sync_help": "Takes the diagnosis of the VAT <-> Intrastat sync (data loaded there, or its sample) for one company code and adds it to the gap list.",
        "sync_cc": "Company code in the sync data", "sync_none": "No open sync items for this company code.",
        "sync_added": "{n} gaps added from the VAT <-> Intrastat sync (company code {cc}).",
        "evidence": "Evidence", "root_cause": "Root cause", "recommendation": "Recommendation", "documents": "Affected documents", "inferred_flag": "inferred - verify in the system",
        "effort_head": "Effort estimate and remediation plan", "effort_caption": "Transparent rule-based estimate in person-days: base effort per gap type x volume factor (affected documents / materials / partners), rounded up to half a day. Edit the assumptions; everything recalculates.",
        "base_edit": "Base effort per gap type (person-days)", "vol_edit": "Volume factor", "plan_params": "Plan assumptions",
        "assess_days": "Assessment (days)", "sit_pct": "SIT (% of fixes)", "uat_pct": "UAT (% of fixes)", "sit_min": "SIT minimum (days)", "uat_min": "UAT minimum (days)",
        "golive_days": "First declaration (days)", "corr_days": "Corrections per affected month (days)", "fte": "People in parallel per stream", "start": "Start date",
        "total_effort": "Total effort", "by_cat": "Effort by category", "by_phase": "Effort by phase", "timeline": "Remediation timeline", "duration": "Duration",
        "weeks": "{n} weeks", "days_unit": "person-days",
        "auth_head": "Authorization checklist (to verify - not detectable from data)",
        "auth_caption": "A generic checklist for the problematic company code. Nothing here was checked in a system.",
        "export_head": "Assessment report", "dl_xlsx": "Download assessment report (Excel)", "dl_html": "Download one-page summary (HTML)", "dl_md": "Download summary (Markdown)",
        "export_caption": "Excel: summary, comparison, coverage, field completeness, gap list, effort, plan, authorization checklist, assumptions and disclaimer. The one-page summary is meant for a client e-mail (edit before sending).",
        "error": "Could not run the assessment",
        "col_side": "Side", "col_value": "Value", "col_finding": "Finding", "col_lines": "lines", "col_reached": "in Intrastat", "col_cov": "coverage %",
        "col_value_eur": "value EUR", "col_check": "Check", "col_id": "ID", "col_category": "Category", "col_title": "Gap", "col_docs": "Documents",
        "col_amount": "Value (EUR)", "col_priority": "Priority", "col_effort": "Effort (days)", "col_owner": "Owner", "col_inferred": "Inferred",
        "col_rule": "Gap type", "col_base": "Base (days)", "col_up_to": "Up to (objects)", "col_factor": "Factor", "col_phase": "Phase", "col_start": "Start",
        "col_end": "End", "col_note": "What happens", "col_area": "Area", "col_item": "Check", "col_how": "How to verify", "col_status": "Status",
        "col_doc_type": "Billing / movement type", "col_item_cat": "Item category", "col_ref_nature": "{ref}: nature", "col_prob_nature": "{prob}: nature",
        "col_doc_nature": "On the documents", "col_objects": "Objects", "col_effort_days": "Effort (days)", "col_duration": "Duration (working days)",
        "yes": "yes", "no": "no", "to_verify": "to verify",
        "nat_ok": "same as reference", "nat_differs": "differs from reference", "nat_empty": "empty",
        "summary_title": "Intrastat assessment - summary", "rec_head": "Recommendation",
        "fixes_label": "Fixes (2a-2c)", "kpi_otc_stp": "OTC / STP coverage", "lbl_ref": "reference", "lbl_prob": "problematic", "period": "Period", "effort_per_gap": "Effort per gap",
    },
    "pl": {
        "title": "Ocena Intrastat - porównanie spółek",
        "nav_title": "🧭 Nowość w v3.9: ocena Intrastat - porównanie spółek, luki, pracochłonność i plan",
        "nav_text": "Porównaj działającą spółkę referencyjną z problematyczną (np. niemiecką): co trafia do Intrastat, luki w podziale na dane podstawowe / dane transakcyjne / pola istotne / customizing / uprawnienia, szacunek pracochłonności i plan naprawczy w fazach - z raportem Excel i jednostronicowym podsumowaniem.",
        "open": "Otwórz ocenę",
        "intro": "Krótka ocena istniejącego rozwiązania Intrastat na **wyciągach danych** (dokumenty OTC i STP, linie Intrastat, kartoteki materiałów i partnerów): porównanie działającej spółki **referencyjnej** z **problematyczną**, wskazanie luk lub przyczyn źródłowych oraz rekomendacja z szacunkiem pracochłonności wdrożenia i naprawy. Wnioski o customizingu i uprawnieniach są **wyprowadzone z danych - to hipotezy do sprawdzenia w systemie** (SPRO, role); demo nigdy nie czyta konfiguracji SAP.",
        "data": "Dane", "src_sample": "Dane przykładowe (NL01 referencyjna, DE01 problematyczna, X-XII 2026)", "src_upload": "Wgraj moje wyciągi",
        "sample_info": "Fikcyjne wyciągi w stylu SAP jednego klienta: NL01 (Holandia) raportuje Intrastat bez uwag, DE01 (Niemcy) ma pilny problem z Intrastat. Sprzedaż (OTC: faktury / dostawy), zakupy (STP: zamówienia / przyjęcia / MIRO), linie Intrastat, kartoteka materiałów per zakład i partnerzy.",
        "upload_help": "Jeden plik na wyciąg (CSV lub Excel), kilka spółek w jednym pliku. Kolumny dopasowane po nazwie technicznej SAP lub aliasie; sprawdź mapowanie poniżej.",
        "upload_missing": "Wgraj co najmniej wyciąg OTC lub STP oraz linie Intrastat.",
        "mapping": "Mapowanie kolumn - {kind}", "not_mapped": "(niezmapowane)", "missing_fields": "Niezmapowane pola wymagane: {fields}",
        "kind_otc": "Sprzedaż (OTC): pozycje faktur / dostaw", "kind_stp": "Zakupy (STP): zamówienia / przyjęcia / faktury", "kind_intrastat": "Linie Intrastat",
        "kind_materials": "Kartoteka materiałów (per zakład)", "kind_partners": "Partnerzy (klienci / dostawcy)",
        "ref": "Spółka referencyjna (działa)", "prob": "Spółka problematyczna", "same_cc": "Wybierz dwie różne spółki.",
        "home": "Kraj spółki {cc}",
        "tab_cmp": "1. Porównanie", "tab_gaps": "2. Lista luk", "tab_effort": "3. Pracochłonność i plan", "tab_auth": "4. Lista kontrolna uprawnień", "tab_export": "5. Eksport",
        "kpi_cand": "Linie istotne dla Intrastat", "kpi_cov": "Pokrycie wartości", "kpi_complete": "Kompletne linie Intrastat", "kpi_otc": "Pokrycie OTC", "kpi_stp": "Pokrycie STP",
        "kpi_value": "Wartość istotna",
        "cmp_head": "Co trafia do Intrastat - {ref} (referencyjna) vs {prob} (problematyczna)",
        "cmp_caption": "Istotne dla Intrastat = towary do / z innego państwa UE (bez usług, korekt samej wartości, dokumentów krajowych i spoza UE). Pokrycie = wartość istotnych dokumentów, które mają linię Intrastat.",
        "dim": "Porównaj według", "cov_chart": "Pokrycie wartości według: {dim}",
        "fields_head": "Kompletność danych podstawowych, dokumentów i linii Intrastat",
        "nature_head": "Rodzaj transakcji per rodzaj faktury / typ pozycji / rodzaj ruchu",
        "inferred_note": "Wnioski oznaczone jako 'wniosek z danych' wynikają z porównania danych obu spółek. Wskazują, gdzie szukać w customizingu - przed zmianą sprawdź w SPRO / ustawieniach International Trade.",
        "gaps_head": "Lista luk dla {prob}", "gaps_caption": "Każda luka należy do dokładnie jednej kategorii zakresu: dane podstawowe, dane transakcyjne, pola istotne, customizing, uprawnienia. Pracochłonność = bazowa pracochłonność reguły x współczynnik wolumenu (do edycji w zakładce 3).",
        "filter_cat": "Kategorie", "gap_pick": "Szczegóły luki", "sync_add": "Dodaj wnioski z synchronizacji VAT <-> Intrastat",
        "sync_help": "Pobiera diagnozę z synchronizacji VAT <-> Intrastat (dane tam wczytane albo jej dane przykładowe) dla jednej spółki i dodaje ją do listy luk.",
        "sync_cc": "Spółka w danych synchronizacji", "sync_none": "Brak otwartych pozycji synchronizacji dla tej spółki.",
        "sync_added": "Dodano {n} luk z synchronizacji VAT <-> Intrastat (spółka {cc}).",
        "evidence": "Dowody", "root_cause": "Przyczyna źródłowa", "recommendation": "Rekomendacja", "documents": "Dokumenty", "inferred_flag": "wniosek z danych - sprawdź w systemie",
        "effort_head": "Szacunek pracochłonności i plan naprawczy", "effort_caption": "Przejrzysty szacunek regułowy w osobodniach: bazowa pracochłonność typu luki x współczynnik wolumenu (dokumenty / materiały / partnerzy), zaokrąglony w górę do pół dnia. Zmień założenia - wszystko przelicza się od nowa.",
        "base_edit": "Bazowa pracochłonność typu luki (osobodni)", "vol_edit": "Współczynnik wolumenu", "plan_params": "Założenia planu",
        "assess_days": "Ocena (dni)", "sit_pct": "SIT (% poprawek)", "uat_pct": "UAT (% poprawek)", "sit_min": "SIT minimum (dni)", "uat_min": "UAT minimum (dni)",
        "golive_days": "Pierwsza deklaracja (dni)", "corr_days": "Korekty za każdy objęty miesiąc (dni)", "fte": "Osoby równolegle w strumieniu", "start": "Data startu",
        "total_effort": "Łączna pracochłonność", "by_cat": "Pracochłonność według kategorii", "by_phase": "Pracochłonność według faz", "timeline": "Harmonogram naprawy", "duration": "Czas trwania",
        "weeks": "{n} tyg.", "days_unit": "osobodni",
        "auth_head": "Lista kontrolna uprawnień (do weryfikacji - niewykrywalne z danych)",
        "auth_caption": "Ogólna lista kontrolna dla spółki problematycznej. Nic z tego nie zostało sprawdzone w systemie.",
        "export_head": "Raport z oceny", "dl_xlsx": "Pobierz raport z oceny (Excel)", "dl_html": "Pobierz jednostronicowe podsumowanie (HTML)", "dl_md": "Pobierz podsumowanie (Markdown)",
        "export_caption": "Excel: podsumowanie, porównanie, pokrycie, kompletność pól, lista luk, pracochłonność, plan, lista kontrolna uprawnień, założenia i zastrzeżenia. Jednostronicowe podsumowanie nadaje się do e-maila do klienta (zredaguj przed wysłaniem).",
        "error": "Nie udało się wykonać oceny",
        "col_side": "Strona", "col_value": "Wartość", "col_finding": "Wniosek", "col_lines": "linie", "col_reached": "w Intrastat", "col_cov": "pokrycie %",
        "col_value_eur": "wartość EUR", "col_check": "Kontrola", "col_id": "ID", "col_category": "Kategoria", "col_title": "Luka", "col_docs": "Dokumenty",
        "col_amount": "Wartość (EUR)", "col_priority": "Priorytet", "col_effort": "Pracochłonność (dni)", "col_owner": "Odpowiedzialny", "col_inferred": "Wniosek z danych",
        "col_rule": "Typ luki", "col_base": "Baza (dni)", "col_up_to": "Do (obiektów)", "col_factor": "Współczynnik", "col_phase": "Faza", "col_start": "Start",
        "col_end": "Koniec", "col_note": "Co się dzieje", "col_area": "Obszar", "col_item": "Kontrola", "col_how": "Jak sprawdzić", "col_status": "Status",
        "col_doc_type": "Rodzaj faktury / ruchu", "col_item_cat": "Typ pozycji", "col_ref_nature": "{ref}: rodzaj transakcji", "col_prob_nature": "{prob}: rodzaj transakcji",
        "col_doc_nature": "Na dokumentach", "col_objects": "Obiekty", "col_effort_days": "Pracochłonność (dni)", "col_duration": "Czas trwania (dni robocze)",
        "yes": "tak", "no": "nie", "to_verify": "do weryfikacji",
        "nat_ok": "jak w referencyjnej", "nat_differs": "inny niż w referencyjnej", "nat_empty": "pusty",
        "summary_title": "Ocena Intrastat - podsumowanie", "rec_head": "Rekomendacja",
        "fixes_label": "Poprawki (2a-2c)", "kpi_otc_stp": "Pokrycie OTC / STP", "lbl_ref": "referencyjna", "lbl_prob": "problematyczna", "period": "Okres", "effort_per_gap": "Pracochłonność per luka",
    },
}
DISCLAIMER = {
    "en": ["Demo / educational project on extracted, fictional or user-provided data - not tax advice and not a system audit.",
           "Customizing findings are inferred from what reaches Intrastat in the two company codes; the demo never reads SAP configuration. Verify every customizing hypothesis in the system (SPRO, International Trade settings) before changing it.",
           "Authorizations cannot be detected from data: the checklist lists what to verify with SAP security.",
           "The effort estimate is rule-based (base effort per gap type x volume factor) and meant as a starting point for a fixed-scope offer; adjust it to the client's landscape, transport process and test scope.",
           "Intrastat rules (thresholds, deadlines, mandatory fields, corrections) differ by Member State - check the national rules (e.g. Destatis for Germany)."],
    "pl": ["Projekt demo / edukacyjny na wyciągach danych (fikcyjnych lub wgranych przez użytkownika) - to nie jest porada podatkowa ani audyt systemu.",
           "Wnioski o customizingu wynikają z tego, co trafia do Intrastat w obu spółkach; demo nigdy nie czyta konfiguracji SAP. Każdą hipotezę dotyczącą customizingu sprawdź w systemie (SPRO, ustawienia International Trade) przed zmianą.",
           "Uprawnień nie da się wykryć z danych: lista kontrolna wskazuje, co sprawdzić z SAP security.",
           "Szacunek pracochłonności jest regułowy (baza per typ luki x współczynnik wolumenu) i stanowi punkt wyjścia do oferty; dostosuj go do środowiska klienta, procesu transportów i zakresu testów.",
           "Zasady Intrastat (progi, terminy, pola obowiązkowe, korekty) różnią się między państwami UE - sprawdź przepisy krajowe (np. Destatis dla Niemiec)."],
}
WHAT = {"en": {"OTC": ("Billing type", "billing type"), "STP": ("Movement type", "movement type")},
        "pl": {"OTC": ("Rodzaj faktury", "rodzaj faktury"), "STP": ("Rodzaj ruchu", "rodzaj ruchu")}}


def L(lang: str) -> str:
    return "pl" if str(lang).lower().startswith("pl") else "en"


def ui(key: str, lang: str = "en", **kw) -> str:
    s = UI[L(lang)].get(key) or UI["en"].get(key, key)
    return s.format(**kw) if kw else s


def eur(v: float, lang: str = "en") -> str:
    s = f"{v:,.0f}"
    return (s.replace(",", " ") if L(lang) == "pl" else s) + " EUR"


def days(v: float, lang: str = "en") -> str:
    s = f"{v:g}"
    return s.replace(".", ",") if L(lang) == "pl" else s


def months_text(months: list[str]) -> str:
    if not months:
        return "-"
    return months[0] if len(months) == 1 else f"{months[0]} - {months[-1]}"


def render_gap(g: dict, lang: str, ref: str, prob: str) -> dict:
    """Title, evidence, root cause and recommendation of one gap in the chosen language."""
    lg = L(lang)
    i = 1 if lg == "pl" else 0
    t = RULE_TEXT[g["rule"]]
    p = dict(g["params"])
    side = p.get("side", g.get("side", "OTC"))
    p.setdefault("ref", ref)
    p.update(prob=prob, n_docs=g["n_docs"], n_objects=g["n_objects"], value_eur=eur(g["value"], lg), months=months_text(g.get("months", [])))
    if g["rule"] in ("CUST_DOC_TYPE",):
        p["what"], p["what_l"] = WHAT[lg].get(side, WHAT[lg]["OTC"])
    p["side_l"] = SIDE_TEXT[lg].get(side, side)
    if g["rule"] in ("CUST_DOC_TYPE", "CUST_ITEM_CAT"):
        if p.get("new"):
            p["ref_part"] = ("not used in " + ref + " either - check whether it should be relevant.") if lg == "en" else ("w " + ref + " też nieużywane - sprawdź, czy powinno być istotne.")
        else:
            p["ref_part"] = (f"in {ref} {p.get('ref_lines', 0)} lines of it reach Intrastat.") if lg == "en" else (f"w {ref} trafia do Intrastat {p.get('ref_lines', 0)} takich linii.")
    if g["rule"] == "SYNC":
        from vat_mapper.sync.diagnose import diag_label
        p["diag"] = diag_label(p.get("code", ""), lg)
        p["reason"] = p.get("reason_pl" if lg == "pl" else "reason_en", "")
        p["actions"] = p.get("actions_pl" if lg == "pl" else "actions_en", "")
    for k in ("items", "others", "units", "plants", "codes", "countries"):
        p.setdefault(k, "-")
    for k in ("lines", "with_source"):
        p.setdefault(k, g["n_docs"])

    def f(s):
        try:
            return s.format(**p)
        except (KeyError, IndexError):
            return s
    return dict(title=f(t[0 + i]), evidence=f(t[2 + i]), root_cause=f(t[4 + i]), recommendation=f(t[6 + i]))


def gaps_frame(gaps: list[dict], effort: pd.DataFrame, lang: str, ref: str, prob: str, with_text: bool = True) -> pd.DataFrame:
    lg = L(lang)
    eff = dict(zip(effort["id"], effort["days"])) if len(effort) else {}
    rows = []
    for g in gaps:
        r = render_gap(g, lg, ref, prob)
        row = {ui("col_id", lg): g["id"], ui("col_category", lg): CAT_TEXT[lg][g["category"]], ui("col_title", lg): r["title"],
               ui("col_side", lg): SIDE_TEXT[lg].get(g["side"], g["side"]), ui("col_docs", lg): g["n_docs"], ui("col_amount", lg): g["value"],
               ui("col_priority", lg): PRIORITY_TEXT[lg][g["priority"]], ui("col_effort", lg): eff.get(g["id"], 0.0),
               ui("col_owner", lg): OWNER_TEXT[lg].get(g["owner"], g["owner"]), ui("col_inferred", lg): ui("yes", lg) if g["inferred"] else ui("no", lg)}
        if with_text:
            row[ui("evidence", lg)] = r["evidence"]
            row[ui("root_cause", lg)] = r["root_cause"]
            row[ui("recommendation", lg)] = r["recommendation"]
        rows.append(row)
    return pd.DataFrame(rows)


def checklist_frame(lang: str, ref: str, prob: str) -> pd.DataFrame:
    lg = L(lang)
    i = 1 if lg == "pl" else 0
    return pd.DataFrame([{ui("col_id", lg): f"A{n}", ui("col_item", lg): it[1 + i].format(ref=ref, prob=prob),
                          ui("col_how", lg): it[3 + i].format(ref=ref, prob=prob), ui("col_status", lg): ui("to_verify", lg)}
                         for n, it in enumerate(AUTH_CHECKLIST, 1)])


def finding_text(code: str, lang: str) -> str:
    return FINDING_TEXT[L(lang)].get(code, code)


RULE_LABEL = {
    "en": {"CUST_PLANT": "Plant never reaches Intrastat", "CUST_DOC_TYPE": "Billing type / movement type never reaches Intrastat",
           "CUST_ITEM_CAT": "Item category never reaches Intrastat", "CUST_NATURE": "Wrong default nature of transaction",
           "AUTH_FLOW": "Whole flow (OTC / STP) never reaches Intrastat", "SYNC": "Finding of the VAT <-> Intrastat sync"},
    "pl": {"CUST_PLANT": "Zakład nigdy nie trafia do Intrastat", "CUST_DOC_TYPE": "Rodzaj faktury / rodzaj ruchu nigdy nie trafia do Intrastat",
           "CUST_ITEM_CAT": "Typ pozycji nigdy nie trafia do Intrastat", "CUST_NATURE": "Błędny domyślny rodzaj transakcji",
           "AUTH_FLOW": "Cały strumień (OTC / STP) nie trafia do Intrastat", "SYNC": "Wniosek z synchronizacji VAT <-> Intrastat"},
}


def rule_label(rule: str, lang: str) -> str:
    """Short generic label of a gap type (for the effort editor)."""
    lg = L(lang)
    return RULE_LABEL[lg].get(rule) or RULE_TEXT[rule][1 if lg == "pl" else 0]
