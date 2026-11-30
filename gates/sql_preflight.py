"""SQL preflight before dispatch (FIX_PLAN_v01 item 7; plant P6).

Checks a query against the pinned SELECT-only rules (gates.sql_select_only: static lint, then execution under the same
read-only authorizer) on a synthetic, empty schema built from table and column names only, so a query the guard or the
engine would refuse is caught before a packet goes out, not after a BLOCKED reply. No snapshot is opened and no data value
is read. SQLite compound-SELECT rules are covered by the engine itself (for example an ORDER BY term that does not match a
result column of a UNION; the keys_v04 lesson).

  python3 -m gates.sql_preflight <root> <sql file>... [--schema <schema.json>]
      schema.json: {"tables": {"<table>": ["<column>", ...]}}; default: the table/column names in the Stage 2F
      feasibility structure entries (artifacts/stage2f_feasibility.json).
Exit 0 every file PASS, 1 any FAIL, 2 usage.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys

from gates import sql_select_only as S
from gates.common import FAIL, PASS, load_json_strict, safe_rel

FEASIBILITY = "artifacts/stage2f_feasibility.json"
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def schema_from_feasibility(root):
    fz, err = load_json_strict(os.path.join(root, FEASIBILITY))
    tables = {}
    for q in (fz or {}).get("questions", []) if isinstance(fz, dict) else []:
        for it in (q.get("structure") or []) if isinstance(q, dict) else []:
            if isinstance(it, dict) and isinstance(it.get("table"), str) and isinstance(it.get("column"), str):
                tables.setdefault(it["table"], [])
                if it["column"] not in tables[it["table"]]:
                    tables[it["table"]].append(it["column"])
    return tables


def _q(name):
    return '"' + name.replace('"', '""') + '"'


def check(sql, tables):
    """[problem, ...]; empty means the query passes the pinned rules and runs on the synthetic schema."""
    probs = [f"pinned SELECT-only rule: {p}" for p in S.lint(sql)]
    if probs:
        return probs
    if not tables:
        return ["no synthetic schema (table and column names) to check against"]
    con = sqlite3.connect(":memory:")
    try:
        for t, cols in tables.items():
            if not cols:
                continue
            con.execute(f"CREATE TABLE {_q(t)} ({', '.join(_q(c) for c in cols)})")
        con.execute("PRAGMA query_only = ON")
        con.set_authorizer(S._authorizer)
        con.execute(sql).fetchall()
    except sqlite3.Error as e:
        probs.append(f"engine refused it on the synthetic schema: {e}")
    finally:
        con.close()
    return probs


def output_columns(sql, tables):
    """(names, problem): the result column names of a query, from the engine itself on the synthetic empty schema
    (names only, no data). Used by the check contract to verify that a SQL producer produces the columns it claims
    (rc2 review M6)."""
    probs = check(sql, tables)
    if probs:
        return None, "; ".join(probs)
    con = sqlite3.connect(":memory:")
    try:
        for t, cols in tables.items():
            if cols:
                con.execute(f"CREATE TABLE {_q(t)} ({', '.join(_q(c) for c in cols)})")
        con.execute("PRAGMA query_only = ON")
        con.set_authorizer(S._authorizer)
        cur = con.execute(sql)
        return [d[0] for d in cur.description or []], None
    except sqlite3.Error as e:
        return None, f"engine: {e}"
    finally:
        con.close()


# rc4 (review recheck v03r2): fixture values are exact text. Only an empty cell is NULL; only a number written in plain
# decimal form (no leading zeros, no edge spaces, no sign other than "-", no exponent) can be a number. "001", " 5" and
# " Alice " stay the exact text, so identifiers and edge spaces are never changed before the query runs.
# rc5 (review recheck v04): trailing zeros after a decimal point are ordinary numeric spelling ("3.0", "1.50" are numbers),
# and fixture input columns are typed per column, like a database column: a column is numeric only when every non-empty
# cell is a plain decimal number; one identifier such as "001" keeps the whole column as text. rc8: used only to check a
# declared numeric column and to find undeclared columns a query reads as numbers; no column is typed by inference.
CANON_INT = re.compile(r"-?(?:0|[1-9][0-9]*)\Z")
CANON_DEC = re.compile(r"-?(?:0|[1-9][0-9]*)\.[0-9]+\Z")


def _is_num_text(t):
    return bool(CANON_INT.match(t) or CANON_DEC.match(t))


def _typed(v, numeric=True):
    if v is None:
        return None
    t = str(v)
    if t == "":
        return None
    if numeric and CANON_INT.match(t):
        return int(t)
    if numeric and CANON_DEC.match(t):
        return float(t)
    return t


def numeric_columns(header, rows):
    """rc5: the columns whose every non-empty cell is a plain decimal number (typed per column, like a database column)."""
    return {c for c in header
            if all(_is_num_text(str(r.get(c))) for r in rows if r.get(c) not in (None, ""))}


def column_typing(tables, num_decl=(), text_columns=()):
    """rc8 (review recheck v07, SQL): ({table: numeric column set}, problem). No inference within or across tables: every
    fixture column is TEXT unless the run declares it numeric in `numeric_columns` as "table.column". A declaration must
    name a column of the run's tables and every non-empty cell of a declared column must be a plain decimal number; a bare
    column name is refused (it would type every table). A column declared both numeric and text is refused.
    rc9 (review recheck v08, SQL): a `text_columns` entry ("table.column", or a bare name for every table holding it) must
    name a column of the run's tables; its effect is in text_exempt."""
    out = {t: set() for t in tables}
    seen = set()
    for d in num_decl or ():
        if not (isinstance(d, str) and d.count(".") == 1 and all(NAME_RE.match(x) for x in d.split("."))):
            return None, f"numeric_columns entry {d!r} must be \"table.column\""
        hit = _resolve(tables, *d.split("."))
        if not hit:
            return None, f"declared numeric column {d} is not a column of the run's fixture tables"
        t, c = hit
        header, rows = tables[t]
        if c not in numeric_columns(header, rows):
            return None, f"declared numeric column {d} holds a cell that is not a plain number"
        out[t].add(c)
        seen.add(f"{t}.{c}")
    for d in text_columns or ():
        if not (isinstance(d, str) and _text_targets(tables, d)):
            return None, f"text_columns entry {d!r} is not a column of the run's fixture tables (\"table.column\")"
        if any(f"{t}.{c}" in seen for t, c in _text_targets(tables, d)):
            return None, f"column {d!r} is declared both numeric and text"
    return out, None


def _resolve(tables, t, c):
    """rc10 (review recheck v09, SQL): (table, column) as written in the fixture for a declared name, matched without
    regard to case as SQLite matches table and column names; None when the run has no such column."""
    tt = next((x for x in tables if x.lower() == t.lower()), None)
    cc = next((x for x in tables[tt][0] if x.lower() == c.lower()), None) if tt is not None else None
    return (tt, cc) if cc is not None else None


def _text_targets(tables, d):
    if d.count(".") == 1:
        hit = _resolve(tables, *d.split("."))
        return [hit] if hit else []
    return [(t, c) for t, (header, _rows) in tables.items() for c in header if c.lower() == d.lower()]


def spelling_collisions(tables, typing, only=None):
    """rc9: {table: column set} of the columns holding a plain number that another cell of the run (in any column that is
    not declared numeric) spells differently with the same value, e.g. "1" and "1.0". As text those cells differ; read as
    numbers they are equal, so the numeric probe cannot tell an exact text join from a numeric read on them.
    rc10 (review recheck v09, SQL): only={table: column set} limits the cells looked at to those columns (text_exempt
    passes the declared text columns, so an undeclared column's spelling never exempts a declared one)."""
    from decimal import Decimal
    spell = {}
    for t, (header, rows) in tables.items():
        for c in header:
            if c in typing[t] or (only is not None and c not in only.get(t, ())):
                continue
            for r in rows:
                v = r.get(c)
                if v not in (None, "") and _is_num_text(str(v)):
                    spell.setdefault(Decimal(str(v)), {}).setdefault(str(v), set()).add((t, c))
    out = {t: set() for t in tables}
    for texts in spell.values():
        if len(texts) > 1:
            for cols in texts.values():
                for t, c in cols:
                    out[t].add(c)
    return out


def text_exempt(tables, typing, text_columns=()):
    """rc9 (review recheck v08, SQL): {table: column set} of the declared text columns that are exact text in BOTH runs
    (column affinity TEXT, never read as numbers by the probe). A declaration takes effect only on a column with a spelling
    collision (see spelling_collisions): there the probe would equate "1" with "1.0", so the declaration says the cells are
    identifiers compared exactly. On any other column the declaration has no effect: text and number readings agree on
    equality there, so the probe still checks it and a quantity declared as text cannot silence a numeric comparison.
    rc10 (review recheck v09, SQL): strictly among declared columns. The collision must be between cells of declared text
    columns (the column itself, or another declared text column, e.g. both sides of an exact join); spellings in an
    undeclared column never exempt a declared one."""
    decl = declared_text(tables, text_columns)
    coll = spelling_collisions(tables, typing, decl)
    return {t: decl[t] & coll[t] for t in tables}


def declared_text(tables, text_columns=()):
    """rc10: {table: column set} named in text_columns (case-insensitive), whether or not the declaration takes effect."""
    out = {t: set() for t in tables}
    for d in text_columns or ():
        for t, c in _text_targets(tables, d) if isinstance(d, str) else []:
            out[t].add(c)
    return out


def _execute(sql, tables, typing, probe=False, text=None):
    """Run the query on the fixture tables in memory. typing: {table: numeric column set} (declared); text: {table:
    column set} exact text with TEXT affinity (text_exempt). rc9: a declared numeric column has NUMERIC affinity, as a
    numeric database column does (amount = '5' matches 5 in both runs; undeclared text stays exact). probe=True is the numeric probe: every other cell written as a
    plain number is stored as a number ("001" and other text stay exactly as written)."""
    text = text or {t: set() for t in tables}
    con = sqlite3.connect(":memory:")
    try:
        for t, (header, rows) in tables.items():
            if not (NAME_RE.match(t) and header):
                return None, f"fixture table {t!r} has no valid name or header"
            num, txt = typing[t], text.get(t, set())
            con.execute(f"CREATE TABLE {_q(t)} ({', '.join(_q(c) + (' TEXT' if c in txt else ' NUMERIC' if c in num else '') for c in header)})")
            con.executemany(f"INSERT INTO {_q(t)} VALUES ({', '.join('?' for _ in header)})",
                            [[_typed(r.get(c), c not in txt and (probe or c in num)) for c in header] for r in rows])
        con.execute("PRAGMA query_only = ON")
        con.set_authorizer(S._authorizer)
        cur = con.execute(sql)
        out = cur.fetchall()
        return [d[0] for d in cur.description or []], [list(r) for r in out]
    except sqlite3.Error as e:
        return None, f"engine: {e}"
    finally:
        con.close()


def _round_trips(lit):
    """rc9: True when SQLite writes the number back exactly as the literal spells it ('5', '1.5', '1.0'; not '1.50')."""
    con = sqlite3.connect(":memory:")
    try:
        return con.execute(f"SELECT CAST({lit} AS TEXT)").fetchone()[0] == lit
    except sqlite3.Error:
        return False
    finally:
        con.close()


def _quoted_numbers(sql):
    """(the query with quoted plain-number literals unquoted, rewritten?) helper: yields (start, end, literal text)."""
    out, i, n = [], 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch == "-" and sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j
        elif ch == "/" and sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif ch in "\"`[":
            close = "]" if ch == "[" else ch
            j = sql.find(close, i + 1)
            i = n if j < 0 else j + 1
        elif ch == "'":
            j, buf = i + 1, []
            while j < n:
                if sql[j] == "'" and j + 1 < n and sql[j + 1] == "'":
                    buf.append("'"); j += 2
                elif sql[j] == "'":
                    break
                else:
                    buf.append(sql[j]); j += 1
            lit = "".join(buf)
            if _is_num_text(lit):
                out.append((i, j + 1, lit))
            i = j + 1
        else:
            i += 1
    return out


def _numeric_literals(sql, round_trip_only=True):
    """The query with quoted plain-number literals written as numbers, for the numeric probe only (so a text comparison
    such as code = '5' reads the same both ways). rc9 (review recheck v08, SQL): round_trip_only=True rewrites only a
    literal SQLite writes back exactly ('5', '1.5', '1.0'), so a text use of '1.50' keeps its text (the second probe);
    round_trip_only=False rewrites every quoted plain number (the main probe, as in rc8)."""
    out, last = [], 0
    for a, b, lit in _quoted_numbers(sql):
        if round_trip_only and not _round_trips(lit):
            continue
        out.append(sql[last:a]); out.append(lit); last = b
    out.append(sql[last:])
    return "".join(out)


def _result_key(res):
    header, rows = res
    if header is None:
        return ("error", rows)
    return (tuple(header), tuple(sorted(tuple(canon_value(v) for v in r) for r in rows)))


def _named_number_columns(sql, tables, skip):
    """rc10 (review recheck v09, SQL): names are matched without regard to case, as SQLite matches them (AMOUNT names
    amount)."""
    words = {w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", sql)}
    return sorted(f"{t}.{c}" for t, (header, rows) in tables.items() for c in header
                  if c not in skip[t] and c.lower() in words and any(_is_num_text(str(r.get(c))) for r in rows if r.get(c)))


# rc10 (review recheck v09, SQL): a text function on a column that looks numeric but is declared neither numeric nor text
# is refused: its result depends on how the database stores the column ("1.50" or 1.5), which the fixture cannot tell, so
# the role must declare the column. Fixed list of SQLite text functions; names matched without regard to case.
TEXT_FUNCS = ("length", "substr", "substring", "instr", "replace", "upper", "lower", "trim", "ltrim", "rtrim", "printf",
              "format", "hex", "quote", "unicode", "like", "glob", "char_length", "octet_length", "unhex")


def _code_only(sql):
    """The query with string literals and comments blanked (quoted identifiers kept), for name matching."""
    out, i, n = [], 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch == "-" and sql.startswith("--", i):
            j = sql.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i)); i = j
        elif ch == "/" and sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(" " * (j - i)); i = j
        elif ch == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'" and j + 1 < n and sql[j + 1] == "'":
                    j += 2
                elif sql[j] == "'":
                    break
                else:
                    j += 1
            j = min(j + 1, n)
            out.append(("''" + " " * (j - i))[:j - i]); i = j
        else:
            out.append(ch); i += 1
    return "".join(out)


def _text_function_spans(sql):
    """rc10: (start, end) offsets of the arguments of every text function call in the query (string literals and
    comments do not count as calls)."""
    code, spans = _code_only(sql), []
    for m in re.finditer(r"(?<![A-Za-z0-9_])(" + "|".join(TEXT_FUNCS) + r")\s*\(", code, re.I):
        depth, j = 1, m.end()
        while j < len(code) and depth:
            depth += {"(": 1, ")": -1}.get(code[j], 0)
            j += 1
        spans.append((m.end(), j - 1))
    return spans


def text_function_only(sql, tables, cols):
    """rc10: {table: column set} of the given columns whose every mention in the query is an argument of a text function
    (names matched without regard to case). Such a declared text column is used only as text, so it is exact text in both
    runs; a mention anywhere else (a comparison, join, ordering, output) keeps it probed."""
    code = list(_code_only(sql))
    inside = set()
    for a, b in _text_function_spans(sql):
        inside |= {w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", "".join(code[a:b]))}
        code[a:b] = " " * (b - a)
    outside = {w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", "".join(code))}
    return {t: {c for c in cols.get(t, ()) if c.lower() in inside and c.lower() not in outside} for t in tables}


def text_function_columns(sql, tables, skip):
    """rc10: the undeclared plain-number columns named inside a text function call (LENGTH(x), SUBSTR(x, ...), ...)."""
    code, hits = _code_only(sql), set()
    for a, b in _text_function_spans(sql):
        hits |= set(_named_number_columns(code[a:b], tables, skip))
    return sorted(hits)


def reads_digits_as_numbers(sql, tables, typing, base=None, text=None, declared_text=None):
    """rc8/rc9: (columns, problem, hint). The query's result on the fixture is compared with a numeric probe in which every
    undeclared cell written as a plain number is a number and every quoted plain number is a number (the rc8 probe).
    Declared numeric columns and effective text columns (text_exempt) read the same in both runs. If the probe agrees,
    reading the undeclared cells as numbers does not change the result on this fixture: no refusal. A difference means
    the query reads undeclared text as numbers (a numeric comparison, range, MIN/MAX, numeric literal or ordering on it),
    or joins two spellings of one number ("1" and "1.0", which then needs text_columns): refused.
    rc9 (review recheck v08, SQL): one exception, so a quoted number used as text is not refused. When the query holds a
    quoted number SQLite writes differently ('1.50' becomes 1.5), a second probe rewrites only the quoted numbers SQLite
    writes back exactly; if that probe agrees with the query as written and the query names no undeclared plain-number
    column, the difference came only from rewriting the literal's text (LENGTH('1.50')) and is not refused. If the query
    names an undeclared plain-number column it is still refused (fail closed)."""
    text = text or {t: set() for t in tables}
    declared_text = declared_text or text
    base = base or _execute(sql, tables, typing, text=text)
    if base[0] is None:
        return [], base[1], ""
    skip = {t: typing[t] | text[t] for t in tables}
    # rc10 (review recheck v09, SQL): a column the role declared text (even where the declaration does not change the
    # probe) does not block the round-trip forgiveness below; an undeclared plain-number column still does.
    skip_decl = {t: skip[t] | declared_text.get(t, set()) for t in tables}
    probe = _execute(_numeric_literals(sql, round_trip_only=False), tables, typing, probe=True, text=text)
    if _result_key(probe) == _result_key(base):
        return [], None, ""
    cols = _named_number_columns(sql, tables, skip_decl)
    oddpos = [(a, b, lit) for a, b, lit in _quoted_numbers(sql) if not _round_trips(lit)]
    odd = [lit for _a, _b, lit in oddpos]
    # rc10 (review recheck v09, SQL): forgiven only when every such literal is an argument of a text function
    # (LENGTH('1.50')); a comparison with '1.50' is never forgiven, whatever the columns are declared.
    spans = _text_function_spans(sql)
    in_text_fn = all(any(sa <= a and b <= sb for sa, sb in spans) for a, b, _l in oddpos)
    if odd and not cols and in_text_fn:
        rt = _execute(_numeric_literals(sql), tables, typing, probe=True, text=text)
        if _result_key(rt) == _result_key(base):
            return [], None, ""
    coll = spelling_collisions(tables, typing)
    both = [x for x in cols if x.split(".")[1] in coll[x.split(".")[0]]]
    hint = (f"; {both} hold one number spelled two ways (e.g. \"1\" and \"1.0\"): if they are identifiers compared "
            f"exactly, declare them in text_columns") if both else ""
    if odd:
        hint += (f"; the quoted number(s) {odd} change their text when read as numbers: write them as SQLite writes the "
                 f"number (e.g. '1.5') or unquoted")
    if cols:
        hint += (f"; if {cols} are identifiers or codes compared as text, declare them in text_columns; if they are "
                 f"quantities, declare them in numeric_columns")
    return _named_number_columns(sql, tables, skip) or ["(columns not named directly)"], None, hint


def canon_value(v):
    """Comparison key for one fixture or result value (rc4): ('z', '') NULL/empty, ('n', Decimal) a number (Python int or
    float, or text in canonical number form), ('t', text) anything else, exactly as written (no strip, no case change)."""
    from decimal import Decimal
    if v is None:
        return ("z", "")
    if isinstance(v, bool):
        return ("n", Decimal(int(v)))
    if isinstance(v, int):
        return ("n", Decimal(v))
    if isinstance(v, float):
        return ("n", Decimal(repr(v)))
    t = v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)
    if t == "":
        return ("z", "")
    if _is_num_text(t):
        return ("n", Decimal(t))
    return ("t", t)


def run_on_fixture(sql, tables, num_decl=(), text_columns=()):
    """rc3 review M6: run a query, under the pinned SELECT-only rules and read-only authorizer, on synthetic fixture tables
    loaded into an in-memory database (tables: {name: (header, rows as dicts)}). Never opens a snapshot or any file.
    rc8 (review recheck v07, SQL): every column is text unless declared in `numeric_columns` ("table.column"); text is
    compared exactly ("001" != "1", no trim). If the query's result on the fixture changes when undeclared plain-number
    cells are read as numbers (a numeric comparison, range, MIN/MAX or numeric literal on them), the run is refused.
    rc9 (review recheck v08, SQL): `text_columns` exempts a column from the probe only where one number is spelled two
    ways in the run ("1" and "1.0"); such a column is exact text (TEXT affinity) in both runs. Quoted literals are read as
    numbers in the probe; a difference caused only by rewriting a quoted number's text ('1.50') is not refused when the
    query names no undeclared plain-number column; see reads_digits_as_numbers.
    Returns (header, rows as lists) or (None, problem)."""
    probs = [f"pinned SELECT-only rule: {p}" for p in S.lint(sql)]
    if probs:
        return None, "; ".join(probs)
    typing, tprob = column_typing(tables, num_decl, text_columns)
    if tprob:
        return None, tprob
    text = text_exempt(tables, typing, text_columns)
    declared = declared_text(tables, text_columns)
    only = text_function_only(sql, tables, declared)
    text = {t: text[t] | only[t] for t in tables}
    base = _execute(sql, tables, typing, text=text)
    if base[0] is None:
        return base
    tf = text_function_columns(sql, tables, {t: typing[t] | declared[t] for t in tables})
    if tf:
        return None, (f"the query applies a text function to {tf}, which hold plain numbers but are declared neither "
                      f"numeric nor text; the result depends on how the database stores them (\"1.50\" or 1.5): declare "
                      f"them in text_columns (exact text) or numeric_columns [\"table.column\"]")
    hits, prob, hint = reads_digits_as_numbers(sql, tables, typing, base, text, declared)
    if prob:
        return None, prob
    if hits:
        return None, (f"the query reads undeclared text as numbers (its result on this fixture changes when plain-number "
                      f"cells are numbers; columns {hits}); every fixture column is text unless declared: add numeric "
                      f"columns to numeric_columns [\"table.column\"], or compare them as text{hint}")
    return base


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    schema = None
    if "--schema" in a:
        i = a.index("--schema")
        schema, a = a[i + 1], a[:i] + a[i + 2:]
    if len(a) < 2 or not os.path.isdir(a[0]):
        print(__doc__)
        return 2
    root = a[0]
    if schema:
        sj, err = load_json_strict(schema)
        tables = (sj or {}).get("tables") if isinstance(sj, dict) else None
        if err or not isinstance(tables, dict):
            print(json.dumps({"result": "USAGE", "error": f"schema: {err or 'tables missing'}"}))
            return 2
    else:
        tables = schema_from_feasibility(root)
    out, ok = [], True
    for rel in a[1:]:
        full = safe_rel(root, rel) or (rel if os.path.isabs(rel) else None)
        try:
            with open(full, encoding="utf-8") as fh:
                sql = fh.read()
        except (OSError, TypeError) as e:
            out.append({"file": rel, "result": FAIL, "problems": [f"unreadable: {type(e).__name__}"]})
            ok = False
            continue
        p = check(sql, tables)
        ok = ok and not p
        out.append({"file": rel, "result": PASS if not p else FAIL, "problems": p})
    print(json.dumps({"result": PASS if ok else FAIL, "files": out}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
