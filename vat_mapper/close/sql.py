"""Read-only SQL layer (DuckDB, in memory) for the month-end close.

The queries are deliberately written in plain SQL (SELECT, WHERE, JOIN, GROUP BY, SUM, CASE WHEN, WITH).
Safety: one SELECT statement at a time, only the project tables, a row limit, no access to files or the
network, and a locked configuration.
"""

from __future__ import annotations

import io
import re
import threading
import zipfile

import duckdb
import pandas as pd

ROW_LIMIT = 500
ENGINE_LIMIT = 20000
TIMEOUT_S = 5.0

# table -> {column: SQL type}
TABLES: dict[str, dict[str, str]] = {
    "close_params": {"period": "VARCHAR", "period_end": "DATE", "tolerance": "DOUBLE"},
    "vat_report": {"company_code": "VARCHAR", "document_no": "VARCHAR", "posting_date": "DATE", "side": "VARCHAR",
                   "tax_code": "VARCHAR", "partner": "VARCHAR", "partner_country": "VARCHAR", "vat_id": "VARCHAR",
                   "net_amount": "DOUBLE", "vat_amount": "DOUBLE", "self_assessed": "VARCHAR"},
    "gl_postings": {"company_code": "VARCHAR", "gl_account": "VARCHAR", "document_no": "VARCHAR", "posting_date": "DATE",
                    "vat_side": "VARCHAR", "tax_code": "VARCHAR", "posting_type": "VARCHAR", "amount": "DOUBLE",
                    "description": "VARCHAR", "settled": "VARCHAR", "owner": "VARCHAR", "status": "VARCHAR",
                    "explanation": "VARCHAR", "item_id": "VARCHAR"},
    "intrastat_report": {"company_code": "VARCHAR", "document_no": "VARCHAR", "movement_date": "DATE", "flow": "VARCHAR",
                         "partner_country": "VARCHAR", "cn8": "VARCHAR", "net_kg": "DOUBLE", "value": "DOUBLE"},
}

# Shared first step: one row per VAT side. Self-assessed purchases (reverse charge, intra-EU acquisition)
# create both input and output VAT.
_VAT_BY_SIDE = """vat_by_side AS (
    -- VAT report lines on their own side
    SELECT company_code, document_no,
           CASE WHEN side = 'purchase' THEN 'input' ELSE 'output' END AS vat_side,
           vat_amount
    FROM vat_report
    UNION ALL
    -- self-assessed purchases also create output VAT
    SELECT company_code, document_no, 'output' AS vat_side, vat_amount
    FROM vat_report
    WHERE self_assessed = 'Y'
)"""

_DOC_MATCH = _VAT_BY_SIDE + """,
vat_docs AS (
    SELECT company_code, document_no, vat_side, SUM(vat_amount) AS vat_amount
    FROM vat_by_side
    WHERE vat_amount <> 0
    GROUP BY company_code, document_no, vat_side
),
gl_docs AS (
    SELECT company_code, document_no, vat_side, SUM(amount) AS gl_amount
    FROM gl_postings
    WHERE posting_type = 'invoice'
    GROUP BY company_code, document_no, vat_side
),
doc_match AS (
    SELECT COALESCE(v.company_code, g.company_code) AS company_code,
           COALESCE(v.document_no, g.document_no) AS document_no,
           COALESCE(v.vat_side, g.vat_side) AS vat_side,
           ROUND(COALESCE(v.vat_amount, 0), 2) AS vat_report_amount,
           ROUND(COALESCE(g.gl_amount, 0), 2) AS gl_amount,
           ROUND(COALESCE(g.gl_amount, 0) - COALESCE(v.vat_amount, 0), 2) AS difference,
           CASE
               WHEN g.document_no IS NULL THEN 'ONLY_IN_VAT'
               WHEN v.document_no IS NULL THEN 'ONLY_IN_GL'
               WHEN ABS(g.gl_amount - v.vat_amount) <= (SELECT tolerance FROM close_params) THEN 'MATCHED'
               ELSE 'AMOUNT_DIFF'
           END AS match_status
    FROM vat_docs v
    FULL OUTER JOIN gl_docs g
      ON v.company_code = g.company_code
     AND v.document_no = g.document_no
     AND v.vat_side = g.vat_side
)"""

QUERIES: dict[str, dict] = {
    "gl_summary": {
        "needs": ("vat", "gl"),
        "title": ("VAT account to VAT report – summary", "Konto VAT a raport VAT – podsumowanie"),
        "explain": ("Totals the VAT report and the VAT account postings per company and VAT side. The difference is split into "
                    "non-invoice postings and invoice differences. Invoice differences are the unexplained part.",
                    "Sumuje raport VAT i księgowania na koncie VAT według spółki i strony VAT. Różnica jest dzielona na "
                    "księgowania niefakturowe i różnice na fakturach. Różnice na fakturach to część niewyjaśniona."),
        "sql": "WITH " + _VAT_BY_SIDE + """,
vat_totals AS (
    SELECT company_code, vat_side, SUM(vat_amount) AS vat_report_amount
    FROM vat_by_side
    GROUP BY company_code, vat_side
),
gl_totals AS (
    SELECT company_code, vat_side,
           MAX(gl_account) AS gl_account,
           SUM(amount) AS gl_amount,
           SUM(CASE WHEN posting_type <> 'invoice' THEN amount ELSE 0 END) AS non_invoice_amount
    FROM gl_postings
    WHERE settled = 'N'
    GROUP BY company_code, vat_side
)
SELECT COALESCE(v.company_code, g.company_code) AS company_code,
       COALESCE(v.vat_side, g.vat_side) AS vat_side,
       COALESCE(g.gl_account, '') AS gl_account,
       ROUND(COALESCE(g.gl_amount, 0), 2) AS gl_amount,
       ROUND(COALESCE(v.vat_report_amount, 0), 2) AS vat_report_amount,
       ROUND(COALESCE(g.gl_amount, 0) - COALESCE(v.vat_report_amount, 0), 2) AS difference,
       ROUND(COALESCE(g.non_invoice_amount, 0), 2) AS non_invoice_amount,
       ROUND(COALESCE(g.gl_amount, 0) - COALESCE(v.vat_report_amount, 0)
             - COALESCE(g.non_invoice_amount, 0), 2) AS unexplained_difference
FROM vat_totals v
FULL OUTER JOIN gl_totals g
  ON v.company_code = g.company_code AND v.vat_side = g.vat_side
ORDER BY company_code, vat_side DESC""",
    },
    "gl_documents": {
        "needs": ("vat", "gl"),
        "title": ("VAT account to VAT report – by document", "Konto VAT a raport VAT – według dokumentu"),
        "explain": ("Adds up both sources per document and joins them with a FULL OUTER JOIN, so documents present on one side only "
                    "stay visible. CASE WHEN assigns the match status.",
                    "Sumuje oba źródła według dokumentu i łączy je przez FULL OUTER JOIN, więc widać też dokumenty obecne tylko po "
                    "jednej stronie. CASE WHEN nadaje status dopasowania."),
        "sql": "WITH " + _DOC_MATCH + """
SELECT *
FROM doc_match
ORDER BY CASE WHEN match_status = 'MATCHED' THEN 1 ELSE 0 END, company_code, document_no""",
    },
    "open_items": {
        "needs": ("gl",),
        "title": ("Unsettled non-invoice items (balance sheet)", "Nierozliczone pozycje niefakturowe (bilans)"),
        "explain": ("Lists every unsettled posting that is not an invoice, with its age in days at period end. "
                    "An item without an explanation blocks the month-end close.",
                    "Wypisuje każde nierozliczone księgowanie, które nie jest fakturą, wraz z wiekiem w dniach na koniec okresu. "
                    "Pozycja bez wyjaśnienia blokuje zamknięcie miesiąca."),
        "sql": """SELECT g.item_id, g.company_code, g.document_no, g.amount,
       p.period_end - g.posting_date AS age_days,
       g.owner, g.status,
       CASE WHEN TRIM(g.explanation) = '' THEN 'BLOCKS_CLOSE' ELSE 'EXPLAINED' END AS close_check,
       g.explanation, g.description, g.posting_type, g.posting_date, g.gl_account
FROM gl_postings g
CROSS JOIN close_params p
WHERE g.posting_type <> 'invoice'
  AND g.settled = 'N'
ORDER BY age_days DESC, g.item_id""",
    },
    "aging": {
        "needs": ("gl",),
        "title": ("Aging of unsettled items", "Wiekowanie nierozliczonych pozycji"),
        "explain": ("Groups the unsettled non-invoice items into age buckets with CASE WHEN and sums them.",
                    "Dzieli nierozliczone pozycje niefakturowe na przedziały wiekowe za pomocą CASE WHEN i je sumuje."),
        "sql": """WITH aged AS (
    SELECT g.company_code, g.amount,
           CASE
               WHEN p.period_end - g.posting_date <= 30 THEN '0-30'
               WHEN p.period_end - g.posting_date <= 90 THEN '31-90'
               ELSE '90+'
           END AS age_bucket
    FROM gl_postings g
    CROSS JOIN close_params p
    WHERE g.posting_type <> 'invoice' AND g.settled = 'N'
)
SELECT company_code, age_bucket, COUNT(*) AS items, ROUND(SUM(amount), 2) AS amount
FROM aged
GROUP BY company_code, age_bucket
ORDER BY company_code, age_bucket""",
    },
    "vat_by_code": {
        "needs": ("vat",),
        "title": ("VAT report totals by tax code", "Sumy raportu VAT według kodu podatku"),
        "explain": ("Sums the net and VAT amounts per tax code and shows the effective rate.",
                    "Sumuje kwoty netto i VAT według kodu podatku i pokazuje efektywną stawkę."),
        "sql": """SELECT company_code, side, tax_code,
       COUNT(*) AS lines,
       ROUND(SUM(net_amount), 2) AS net_amount,
       ROUND(SUM(vat_amount), 2) AS vat_amount,
       CASE WHEN SUM(net_amount) = 0 THEN 0
            ELSE ROUND(100 * SUM(vat_amount) / SUM(net_amount), 1) END AS effective_rate
FROM vat_report
GROUP BY company_code, side, tax_code
ORDER BY company_code, side DESC, tax_code""",
    },
    "duplicates": {
        "needs": ("vat",),
        "title": ("Possible duplicate VAT lines", "Możliwe zdublowane linie VAT"),
        "explain": ("Finds lines with the same document, tax code and amount that occur more than once.",
                    "Wyszukuje linie o tym samym dokumencie, kodzie podatku i kwocie, które występują więcej niż raz."),
        "sql": """SELECT company_code, document_no, tax_code, net_amount, COUNT(*) AS occurrences
FROM vat_report
GROUP BY company_code, document_no, tax_code, net_amount
HAVING COUNT(*) > 1
ORDER BY company_code, document_no""",
    },
    "intrastat_by_country": {
        "needs": ("intrastat",),
        "title": ("Intrastat by partner country", "Intrastat według kraju kontrahenta"),
        "explain": ("Sums Intrastat value and net mass per partner country and flow, and counts lines without a CN8 code.",
                    "Sumuje wartość Intrastat i masę netto według kraju kontrahenta i kierunku oraz liczy linie bez kodu CN8."),
        "sql": """SELECT company_code, flow, partner_country,
       COUNT(*) AS lines,
       ROUND(SUM(value), 2) AS value,
       ROUND(SUM(net_kg), 1) AS net_kg,
       SUM(CASE WHEN cn8 = '' THEN 1 ELSE 0 END) AS lines_without_cn8
FROM intrastat_report
GROUP BY company_code, flow, partner_country
ORDER BY company_code, flow DESC, partner_country""",
    },
}

def code(key: str, lang: str = "en") -> str:
    sql = QUERIES[key]["sql"]
    if lang == "pl":
        sql = sql.replace("-- VAT report lines on their own side", "-- linie raportu VAT po swojej stronie")
        sql = sql.replace("-- self-assessed purchases also create output VAT", "-- zakupy z samonaliczeniem tworzą też VAT należny")
    return sql


OPERATORS = {"=": "=", "!=": "<>", ">": ">", ">=": ">=", "<": "<", "<=": "<=", "contains": "ILIKE"}
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|create|alter|attach|detach|copy|export|import|install|load|pragma|set|reset|call|"
    r"checkpoint|vacuum|truncate|merge|use|begin|commit|grant|execute|prepare|describe|show|summarize|pivot|unpivot|"
    r"read_\w+|glob|glob_\w+|duckdb_\w+|pragma_\w+|sqlite_\w+|postgres_\w+|mysql_\w+|iceberg_\w+|delta_\w+|parquet_\w+|"
    r"query|query_table|getenv|current_setting|range|generate_series|repeat|information_schema|pg_\w+|sniff_csv|"
    r"which_secret|json_execute_serialized_sql|system|temp|memory)\b", re.IGNORECASE)


class SqlRejected(ValueError):
    """The statement is not an allowed read-only query."""


def _literal(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return repr(float(v))
    return "'" + str(v).replace("'", "''") + "'"


class SqlWorkspace:
    """In-memory DuckDB holding only the project tables of one session."""

    def __init__(self, tables: dict[str, pd.DataFrame]):
        self._lock = threading.Lock()
        self.con = duckdb.connect(":memory:", config={
            "enable_external_access": False, "autoload_known_extensions": False, "autoinstall_known_extensions": False,
            "allow_community_extensions": False, "memory_limit": "256MB", "threads": 1})
        self.tables = {}
        for name, cols in TABLES.items():
            self.con.execute(f"CREATE TABLE {name} (" + ", ".join(f'"{c}" {t}' for c, t in cols.items()) + ")")
            frame = tables.get(name)
            if frame is not None and len(frame):
                frame = frame[list(cols)].copy()
                self.con.register("_load", frame)
                self.con.execute(f"INSERT INTO {name} SELECT " + ", ".join(f'CAST("{c}" AS {t})' for c, t in cols.items()) + " FROM _load")
                self.con.unregister("_load")
            self.tables[name] = frame
        self.con.execute("SET lock_configuration = true")

    def close(self):
        try:
            self.con.close()
        except Exception:
            pass

    def validate(self, sql: str) -> str:
        sql = (sql or "").strip().rstrip(";").strip()
        if not sql or len(sql) > 8000:
            raise SqlRejected("empty or too long statement")
        bare = re.sub(r"'(?:[^']|'')*'", "''", sql)
        bare = re.sub(r"--[^\n]*", " ", bare)
        if not re.match(r"\s*(select|with)\b", bare, re.IGNORECASE):
            raise SqlRejected("only SELECT statements are allowed")
        if ";" in bare or "/*" in bare or "$" in bare:
            raise SqlRejected("only one statement is allowed")
        bad = _FORBIDDEN.search(bare)
        if bad:
            raise SqlRejected(f"keyword not allowed: {bad.group(0)}")
        try:
            stmts = self.con.extract_statements(sql)
            if len(stmts) != 1 or stmts[0].type != duckdb.StatementType.SELECT:
                raise SqlRejected("only one SELECT statement is allowed")
            used = self.con.get_table_names(sql)
        except SqlRejected:
            raise
        except Exception as exc:
            raise SqlRejected(str(exc).splitlines()[0]) from exc
        outside = {t for t in used if t.lower() not in TABLES}
        if outside:
            raise SqlRejected("table not allowed: " + ", ".join(sorted(outside)))
        return sql

    def run(self, sql: str, limit: int = ROW_LIMIT, params: list | None = None, shown: str | None = None) -> pd.DataFrame:
        limit = max(1, min(int(limit), ENGINE_LIMIT))
        with self._lock:
            if params and shown:  # built by build_query: validate the rendered form, execute with bound parameters
                self.validate(shown)
            else:
                sql = self.validate(sql)
            timer = threading.Timer(TIMEOUT_S, self.con.interrupt)
            timer.start()
            try:
                return self.con.execute(f"SELECT * FROM (\n{sql}\n) AS q LIMIT {limit}", params or []).df()
            except Exception as exc:
                raise SqlRejected(str(exc).splitlines()[0]) from exc
            finally:
                timer.cancel()

    def named(self, key: str, limit: int = ENGINE_LIMIT) -> pd.DataFrame:
        return self.run(QUERIES[key]["sql"], limit)


def build_query(table: str, columns: list[str], filters: list[dict] | None = None, aggregate: bool = False,
                order_by: str = "", descending: bool = False, limit: int = 100) -> tuple[str, list, str]:
    """Ad-hoc extraction from allowlisted names only. -> (sql with ? placeholders, params, sql for display)."""
    if table not in TABLES:
        raise SqlRejected(f"table not allowed: {table}")
    cols = TABLES[table]
    columns = [c for c in dict.fromkeys(columns or []) if c]
    for c in columns + ([order_by] if order_by else []):
        if c not in cols:
            raise SqlRejected(f"column not allowed: {c}")
    if not columns:
        columns = list(cols)
    try:
        limit = max(1, min(int(limit or 100), ROW_LIMIT))
    except (TypeError, ValueError):
        limit = 100
    select, group = [], []
    for c in columns:
        if aggregate and cols[c] == "DOUBLE":
            select.append(f'ROUND(SUM("{c}"), 2) AS "{c}"')
        else:
            select.append(f'"{c}"')
            group.append(f'"{c}"')
    where, params = [], []
    for f in (filters or [])[:8]:
        c, op, val = f.get("column"), f.get("op", "="), f.get("value", "")
        if c not in cols:
            raise SqlRejected(f"column not allowed: {c}")
        if op not in OPERATORS:
            raise SqlRejected(f"operator not allowed: {op}")
        kind = cols[c]
        if op == "contains":
            where.append(f'CAST("{c}" AS VARCHAR) ILIKE ?')
            params.append(f"%{val}%")
            continue
        if kind == "DOUBLE":
            try:
                val = float(str(val).replace(",", "."))
            except ValueError as exc:
                raise SqlRejected(f"not a number: {val}") from exc
            where.append(f'"{c}" {OPERATORS[op]} ?')
        elif kind == "DATE":
            d = pd.to_datetime(str(val), errors="coerce")
            if pd.isna(d):
                raise SqlRejected(f"not a date: {val}")
            val = d.strftime("%Y-%m-%d")
            where.append(f'"{c}" {OPERATORS[op]} CAST(? AS DATE)')
        else:
            val = str(val)
            where.append(f'"{c}" {OPERATORS[op]} ?')
        params.append(val)
    sql = "SELECT " + ",\n       ".join(select) + f"\nFROM {table}"
    if where:
        sql += "\nWHERE " + "\n  AND ".join(where)
    if aggregate and group and len(group) < len(select):
        sql += "\nGROUP BY " + ", ".join(group)
    if order_by and order_by in columns:
        sql += f'\nORDER BY "{order_by}"' + (" DESC" if descending else "")
    sql += f"\nLIMIT {limit}"
    parts = sql.split("?")
    shown = parts[0] + "".join(_literal(p) + rest for p, rest in zip(params, parts[1:]))
    return sql, params, shown


def extract(ws: SqlWorkspace, **spec) -> tuple[str, pd.DataFrame]:
    sql, params, shown = build_query(**spec)
    return shown, ws.run(sql, ROW_LIMIT, params, shown)


def available(present) -> list[str]:
    return [k for k, q in QUERIES.items() if all(n in present for n in q["needs"])]


_README = {
    "en": """VAT month-end close – SQL pack for DuckDB
==========================================
1. Install DuckDB: https://duckdb.org/docs/installation  (or: pip install duckdb)
2. Unzip this folder and open a terminal in it.
3. Run:  duckdb < run_all.sql
   or:   python run_all.py
4. To try one query: duckdb, then  .read 00_load.sql  and  .read queries/01_gl_summary.sql

Sign convention: amounts are positive in their natural direction (output VAT payable, input VAT deductible).
Table and column names are the project's internal names.

Queries:
""",
    "pl": """Zamknięcie miesiąca VAT – pakiet SQL dla DuckDB
================================================
1. Zainstaluj DuckDB: https://duckdb.org/docs/installation  (lub: pip install duckdb)
2. Rozpakuj folder i otwórz w nim terminal.
3. Uruchom:  duckdb < run_all.sql
   lub:      python run_all.py
4. Aby wypróbować jedno zapytanie: duckdb, następnie  .read 00_load.sql  i  .read queries/01_gl_summary.sql

Konwencja znaków: kwoty są dodatnie w naturalnym kierunku (VAT należny do zapłaty, VAT naliczony do odliczenia).
Nazwy tabel i kolumn to wewnętrzne nazwy projektu.

Zapytania:
""",
}


def sql_pack(tables: dict[str, pd.DataFrame], lang: str = "en") -> bytes:
    """Zip with load script, queries, CSV data and instructions for a local DuckDB."""
    i = 1 if lang == "pl" else 0
    buf = io.BytesIO()
    load, files, doc = [], [], _README["pl" if i else "en"]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, cols in TABLES.items():
            frame = tables.get(name)
            frame = pd.DataFrame(columns=list(cols)) if frame is None else frame[list(cols)].copy()
            for c, t in cols.items():
                if t == "DATE":
                    frame[c] = pd.to_datetime(frame[c]).dt.strftime("%Y-%m-%d")
            z.writestr(f"data/{name}.csv", frame.to_csv(index=False))
            spec = ", ".join(f"'{c}': '{t}'" for c, t in cols.items())
            fill = ", ".join(f"COALESCE({c}, '') AS {c}" if t == "VARCHAR" else c for c, t in cols.items())
            load.append(f"CREATE OR REPLACE TABLE {name} AS\nSELECT {fill}\nFROM read_csv('data/{name}.csv', header = true, columns = {{{spec}}});")
        z.writestr("00_load.sql", "\n\n".join(load) + "\n")
        for n, (key, q) in enumerate(QUERIES.items(), start=1):
            fn = f"queries/{n:02d}_{key}.sql"
            files.append(fn)
            z.writestr(fn, f"-- {q['title'][i]}\n-- {q['explain'][i]}\n{code(key, lang)};\n")
            doc += f"- {fn}: {q['title'][i]}. {q['explain'][i]}\n"
        z.writestr("README.txt", doc)
        z.writestr("run_all.sql", ".read 00_load.sql\n" + "".join(f".read {f}\n" for f in files))
        z.writestr("run_all.py", "from pathlib import Path\nimport duckdb\n\ncon = duckdb.connect()\n"
                   "con.execute(Path('00_load.sql').read_text(encoding='utf-8'))\n"
                   "for f in sorted(Path('queries').glob('*.sql')):\n    print('\\n==', f.name)\n"
                   "    con.sql(f.read_text(encoding='utf-8')).show(max_width=400)\n")
    return buf.getvalue()
