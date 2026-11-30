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
from gates import sql_tree as T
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
            return None, (f"declared numeric column {d} holds a cell that is not a plain number: declare it in "
                          f"text_columns if it holds codes or labels, or correct the fixture cell")
        out[t].add(c)
        seen.add(f"{t}.{c}")
    for d in text_columns or ():
        if not (isinstance(d, str) and _text_targets(tables, d)):
            return None, f"text_columns entry {d!r} is not a column of the run's fixture tables (\"table.column\")"
        if any(f"{t}.{c}" in seen for t, c in _text_targets(tables, d)):
            return None, f"column {d!r} is declared both numeric and text"
        # rc13 (review recheck v12, SQL): explicit types, no inference: the rc12 value test on text declarations is
        # removed (a code such as "1.50" may be declared text and is then exact text)
        seen |= {f"{t}.{c}" for t, c in _text_targets(tables, d)}
    # rc13 (review recheck v12, SQL): every column of every fixture table of the run must be declared numeric or text
    missing = [f"{t}.{c}" for t, (header, _rows) in tables.items() for c in header if f"{t}.{c}" not in seen]
    if missing:
        return None, (f"columns without a declared type: {missing}; declare each in numeric_columns (quantities) or "
                      f"text_columns (identifiers, codes, labels) as \"table.column\" (on the run or on the check)")
    return out, None


def text_declaration_fits(rows, c):
    """rc13 (review recheck v12, SQL): superseded and no longer called (explicit types, no inference).
    rc12 (review recheck v11, SQL): True when the column's own non-empty fixture values include one that is not a plain
    decimal number, or two spellings of one number ("1" and "1.0"). Judged per column; other columns never count."""
    from decimal import Decimal
    seen = {}
    for r in rows:
        v = r.get(c)
        if v in (None, ""):
            continue
        v = str(v)
        if not _is_num_text(v):
            return True
        seen.setdefault(Decimal(v), set()).add(v)
    return any(len(sp) > 1 for sp in seen.values())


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
    # rc11 (review recheck v10, SQL): superseded: the declaration takes effect on its own column whatever the values of
    # any other column (never pooled); a numeric use of the column is refused instead (text_use_problems)
    return decl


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



# rc11 (review recheck v10, SQL): declarations, not value guessing. A column declared in text_columns is exact text
# (TEXT affinity, never probed) by its own declaration, per column; nothing is pooled across columns. It may be used only
# as text: output, = / IN / IS / joins with other text, LIKE/GLOB, || and text functions. Any ordering comparison
# (< > <= >= BETWEEN), arithmetic, numeric aggregate or function (SUM AVG MIN MAX TOTAL ...), CAST to a number, or numeric
# printf/format on it is refused (text_use_problems). In the numeric probe a quoted number is rewritten only where it is
# compared or combined with an undeclared column (_associated_literals); pure literal expressions and literals next to
# declared columns are left as written.
_TOK = re.compile(r"""\s+|(?P<s>'(?:[^']|'')*'?)|(?P<q>"(?:[^"]|"")*"?|`[^`]*`?|\[[^\]]*\]?)|(?P<n>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)"""
                  r"""|(?P<i>[A-Za-z_][A-Za-z0-9_$]*)|(?P<o><=|>=|<>|!=|==|\|\||<<|>>|[-+*/%<>=(),.;&|~])|(?P<x>.)""", re.S)
NUM_OPS = {"<", ">", "<=", ">=", "+", "-", "*", "/", "%", "<<", ">>", "&", "|", "~"}
CMP_ARITH = NUM_OPS | {"=", "==", "!=", "<>"}
NUMERIC_FUNCS = {"sum", "avg", "min", "max", "total", "abs", "round", "ceil", "ceiling", "floor", "trunc", "sqrt", "pow",
                 "power", "exp", "ln", "log", "log2", "log10", "mod", "sign", "pi", "sin", "cos", "tan", "asin", "acos",
                 "atan", "atan2", "degrees", "radians", "random", "zeroblob", "randomblob", "median", "stdev", "variance"}
TRANSPARENT_FUNCS = {"coalesce", "ifnull", "nullif", "iif", "likely", "unlikely", "likelihood"}
FORMAT_FUNCS = {"printf", "format"}
NUMERIC_TYPES = ("INT", "REAL", "FLOA", "DOUB", "NUM", "DEC", "BOOL")
_KW = {"select", "from", "where", "join", "on", "as", "and", "or", "not", "in", "is", "like", "glob", "between", "case",
       "when", "then", "else", "end", "group", "by", "order", "having", "limit", "offset", "union", "all", "distinct",
       "left", "right", "inner", "outer", "cross", "natural", "using", "with", "exists", "null", "asc", "desc", "escape",
       "except", "intersect", "cast", "collate", "values", "full", "filter", "over", "partition", "window", "recursive"}


def _tokens(sql):
    """rc11: [(kind, text, start, end)] of the query: s string literal, q quoted identifier, n number, i identifier, o
    operator or punctuation; comments dropped."""
    out, i, n = [], 0, len(sql)
    while i < n:
        if sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j
            continue
        if sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        m = _TOK.match(sql, i)
        kind = m.lastgroup
        if kind:
            t = m.group(0)
            if kind == "q":
                kind, t = "i", t[1:-1].replace('""', '"')
            out.append((kind, t, m.start(), m.end()))
        i = m.end()
    return out


def _ident(tok):
    return tok[0] == "i" and tok[1].lower() not in _KW


def _query_tables(toks, tables):
    """rc11: ({alias or table name lower: table}, set of fixture tables named in the query)."""
    names = {t.lower(): t for t in tables}
    alias, used = {}, set()
    for k, tok in enumerate(toks):
        if tok[0] == "i" and tok[1].lower() in names and not (k > 0 and toks[k - 1][1] == "."):
            t = names[tok[1].lower()]
            used.add(t)
            alias[tok[1].lower()] = t
            j = k + 1
            if j < len(toks) and toks[j][1].lower() == "as":
                j += 1
            if j < len(toks) and _ident(toks[j]) and not (j + 1 < len(toks) and toks[j + 1][1] in ("(", ".")):
                alias[toks[j][1].lower()] = t
    return alias, used


def _mentions(toks, tables, cols, extra=()):
    """rc11: [(start, end) token index span] of each mention of a column in cols ({table: column set}) or of a derived
    name in extra. A qualifier naming a known table or alias must match the column's table; an unknown qualifier (a
    subquery) or a bare name matches the column name in any table the query names (fail closed)."""
    alias, used = _query_tables(toks, tables)
    by_name = {}
    for t in used:
        for c in cols.get(t, ()):
            by_name.setdefault(c.lower(), set()).add(t)
    extra = {e.lower() for e in extra}
    out = []
    for k, tok in enumerate(toks):
        if tok[0] != "i" or tok[1].lower() in _KW and tok[1].lower() not in by_name:
            continue
        if k + 1 < len(toks) and toks[k + 1][1] in ("(", "."):
            continue
        name = tok[1].lower()
        qual = toks[k - 2][1].lower() if k >= 2 and toks[k - 1][1] == "." and toks[k - 2][0] == "i" else None
        start = k - 2 if qual else k
        if name in extra and (qual is None or qual not in alias):
            out.append((start, k))
        elif name in by_name:
            if qual is not None and qual in alias and alias[qual] not in by_name[name]:
                continue
            out.append((start, k))
    return out


def _group(toks, a, b):
    """rc11: the innermost (open, close) paren pair enclosing tokens a..b, or None."""
    depth, k = 0, a - 1
    while k >= 0:
        t = toks[k][1]
        if t == ")":
            depth += 1
        elif t == "(":
            if depth == 0:
                j, d = b + 1, 0
                while j < len(toks):
                    if toks[j][1] == "(":
                        d += 1
                    elif toks[j][1] == ")":
                        if d == 0:
                            return k, j
                        d -= 1
                    j += 1
                return None
            depth -= 1
        k -= 1
    return None


def _case_span(toks, a, b):
    """rc11: when tokens a..b are a THEN/ELSE result of a CASE, the (CASE, END) token span; else None."""
    if not (a > 0 and toks[a - 1][1].lower() in ("then", "else")):
        return None
    j, depth = b + 1, 0
    if not (j < len(toks) and toks[j][1].lower() in ("when", "else", "end")):
        return None
    k, d = a - 1, 0
    while k >= 0:
        w = toks[k][1].lower()
        if w == "end" or toks[k][1] == ")":
            d += 1
        elif (w == "case" or toks[k][1] == "(") and d:
            d -= 1
        elif w == "case":
            break
        elif toks[k][1] == "(":
            return None
        k -= 1
    if k < 0:
        return None
    while j < len(toks):
        w = toks[j][1].lower()
        if w == "case" or toks[j][1] == "(":
            depth += 1
        elif (w == "end" or toks[j][1] == ")") and depth:
            depth -= 1
        elif w == "end":
            return k, j
        elif toks[j][1] == ")":
            return None
        j += 1
    return None


def _format_is_numeric(sql, toks, open_):
    fmt = toks[open_ + 1] if open_ + 1 < len(toks) else None
    if not (fmt and fmt[0] == "s"):
        return True                                # a computed format: fail closed
    spec = fmt[1][1:-1].replace("''", "'")
    convs = re.findall(r"%[-+ #0,!]*(?:\*|\d+)?(?:\.(?:\*|\d+))?(?:ll|l|h)?([a-zA-Z%])", spec)
    return any(c not in ("s", "q", "Q", "w", "%", "z") for c in convs)


def _fname(toks, o):
    """rc11: the function name before the paren at token o, or None (a keyword such as WHERE or IN is no function)."""
    if o > 0 and toks[o - 1][0] == "i" and (_ident(toks[o - 1]) or toks[o - 1][1].lower() in ("cast", "like", "glob")):
        return toks[o - 1][1].lower()
    return None


def _numeric_use(sql, toks, a, b):
    """rc11: why the operand at tokens a..b is used as a number, or None (used as text)."""
    while True:
        cs = _case_span(toks, a, b)
        if cs:
            a, b = cs
            continue
        g = _group(toks, a, b)
        if not g:
            break
        o, c = g
        whole = toks[a - 1][1] in ("(", ",") and toks[b + 1][1] in (")", ",")
        fn = _fname(toks, o)
        if fn == "cast" and toks[b + 1][1].lower() == "as" and toks[a - 1][1] == "(":
            typ = " ".join(t[1] for t in toks[b + 2:c]).upper()
            if any(x in typ for x in NUMERIC_TYPES):
                return f"CAST to {typ}"
            return None
        if not whole:
            break
        if fn in NUMERIC_FUNCS:
            return f"{fn.upper()}()"
        if fn in FORMAT_FUNCS:
            return f"{fn}() with a numeric format" if _format_is_numeric(sql, toks, o) else None
        if fn in [f.lower() for f in TEXT_FUNCS]:
            return None
        if fn in TRANSPARENT_FUNCS or (fn is None and toks[a - 1][1] == "(" and toks[b + 1][1] == ")"):
            a, b = (o - 1, c) if fn else (o, c)
            continue
        return None                                # count(), group_concat(), typeof() ...: not a numeric use
    p = toks[a - 1][1].lower() if a > 0 else ""
    n = toks[b + 1][1].lower() if b + 1 < len(toks) else ""
    if p in NUM_OPS:
        return f"'{toks[a - 1][1]}'"
    if n in NUM_OPS:
        return f"'{toks[b + 1][1]}'"
    if n == "between" or (n == "not" and b + 2 < len(toks) and toks[b + 2][1].lower() == "between") or p == "between":
        return "BETWEEN"
    if p == "and":
        k, d = a - 2, 0
        while k >= 0:
            t = toks[k][1].lower()
            if t == ")":
                d += 1
            elif t == "(":
                if d == 0:
                    break
                d -= 1
            elif d == 0 and t in ("and", "or", "where", "on", "when", "then", "select", "having", "case"):
                break
            elif d == 0 and t == "between":
                return "BETWEEN"
            k -= 1
    return None


def _aliases_of(toks, a, b):
    """rc11: a select-list alias given to the operand at a..b (operand AS name, or operand name before , or FROM)."""
    j = b + 1
    if j < len(toks) and toks[j][1].lower() == "as" and j + 1 < len(toks) and toks[j + 1][0] == "i":
        return toks[j + 1][1]
    if j < len(toks) and _ident(toks[j]) and j + 1 < len(toks) and toks[j + 1][1].lower() in (",", "from", ")"):
        return toks[j][1]
    return None


def text_use_problems(sql, tables, declared):
    """rc12 (review recheck v11, SQL): superseded and no longer called; gates.sql_tree reads the query as a tree.
    rc11 (review recheck v10, SQL): refusals for a declared text column used as a number (see the block comment).
    A select-list alias of a declared text column (directly, or through parentheses, CASE results or COALESCE-like
    functions) is followed as the same column."""
    toks = _tokens(sql)
    toks_pad = toks + [("o", "", len(sql), len(sql))]
    extra, probs = set(), []
    for _round in range(5):
        found = set()
        for a, b in _mentions(toks, tables, declared, extra):
            why = _numeric_use(sql, toks_pad, a, b)
            name = "".join(t[1] for t in toks[a:b + 1])
            if a == b:                                  # a bare name: report the declared column(s) as table.column
                hit = sorted(f"{t}.{c}" for t in _query_tables(toks, tables)[1] for c in declared.get(t, ())
                             if c.lower() == name.lower())
                name = ", ".join(hit) or name
            if why:
                probs.append(f"{name} declared as text but used as a number; declare it numeric (used with {why})")
                continue
            a2, b2 = a, b
            while True:                                 # follow the operand outward to its alias, if any
                cs = _case_span(toks_pad, a2, b2)
                g = _group(toks_pad, a2, b2)
                if cs:
                    a2, b2 = cs
                elif g and (_fname(toks_pad, g[0]) in TRANSPARENT_FUNCS | {"cast"} or
                            (_fname(toks_pad, g[0]) is None and toks_pad[a2 - 1][1] == "(" and toks_pad[b2 + 1][1] == ")")) \
                        and toks_pad[a2 - 1][1] in ("(", ",") and toks_pad[b2 + 1][1] in (")", ",", "as"):
                    a2, b2 = (g[0] - 1, g[1]) if _fname(toks_pad, g[0]) else g
                else:
                    break
            al = _aliases_of(toks_pad, a2, b2)
            if al and al.lower() not in extra:
                found.add(al.lower())
        if not found - extra:
            break
        extra |= found
    return list(dict.fromkeys(probs))


def _associated_literals(sql, tables, typing, declared, tree=None):
    """rc11 (review recheck v10, SQL): the query for the numeric probe with a quoted plain number unquoted only where it is
    compared or combined with an undeclared column (=, <>, <, >, arithmetic, IN list, BETWEEN, CASE operand).
    rc12 (review recheck v11, SQL): found on the expression tree (gates.sql_tree), so brackets, unary +, COLLATE,
    COALESCE-like functions, CASE results and renamed columns (CTE column lists, subquery and select-list aliases) around
    the column or the literal do not hide the pair. The rc11 token scan is superseded."""
    tree = tree or T.analyze(sql, tables, declared, typing)
    out, last = [], 0
    for s_, e_ in tree["literals"]:
        out.append(sql[last:s_]); out.append(sql[s_ + 1:e_ - 1].replace("''", "'")); last = e_
    out.append(sql[last:])
    return "".join(out)


def text_use_messages(uses):
    """rc12 (review recheck v11, SQL): one refusal per declared text column used as a number, giving both repairs.
    rc13 (review recheck v12, SQL): the repair follows the use: a truth value is compared explicitly, a computed printf
    format is written as a literal, any other numeric use is declared numeric (a quantity) or written as a text
    comparison (a code)."""
    out = []
    for col, why in uses:
        if "truth value" in why:
            fix = f"compare it explicitly, e.g. {col.split('.')[1]} <> '' or {col.split('.')[1]} IS NOT NULL"
        elif "computed format" in why:
            fix = "write the format as a literal string, e.g. printf('%s', ...), so each argument's conversion is known"
        else:
            fix = (f"declare it numeric (numeric_columns) if it is a quantity; if it is a code, compare it with text, e.g. "
                   f"{col.split('.')[1]} > 'M', {col.split('.')[1]} = '10', LENGTH({col.split('.')[1]}) > 3, printf %s")
        out.append(f"{col} declared as text but used as a number (use: {why}): {fix}")
    return list(dict.fromkeys(out))


def reads_digits_as_numbers(sql, tables, typing, base=None, text=None, declared_text=None, tree=None):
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
    # rc11 (review recheck v10, SQL): a quoted number is rewritten only where it is compared or combined with an
    # undeclared column; the rc9/rc10 second probe (literal forgiveness) is removed
    psql = _associated_literals(sql, tables, typing, declared_text, tree=tree)
    probe = _execute(psql, tables, typing, probe=True, text=text)
    if _result_key(probe) == _result_key(base):
        return [], None, ""
    cols = _named_number_columns(sql, tables, skip_decl)
    odd = [lit for a, b, lit in _quoted_numbers(sql) if not _round_trips(lit) and sql[a:b] not in psql[a:]]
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
    rc11 (review recheck v10, SQL): superseded: a declared text column is exact text by its declaration alone (per
    column, never pooled) and is refused when used as a number (text_use_problems); the probe rewrites a quoted number
    only where it meets an undeclared column (_associated_literals); the rc9/rc10 literal forgiveness is gone.
    Returns (header, rows as lists) or (None, problem)."""
    probs = [f"pinned SELECT-only rule: {p}" for p in S.lint(sql)]
    if probs:
        return None, "; ".join(probs)
    typing, tprob = column_typing(tables, num_decl, text_columns)
    if tprob:
        return None, tprob
    # rc11 (review recheck v10, SQL): every declared text column is exact text by its own declaration (per column), and
    # may be used only as text
    declared = declared_text(tables, text_columns)
    text = text_exempt(tables, typing, text_columns)
    # rc12 (review recheck v11, SQL): the query is read as an expression tree (gates.sql_tree); every column resolves to
    # its origin through brackets, unary +, COLLATE, CTE column lists, subquery and select-list aliases. A query the tree
    # cannot read, or a column whose origin cannot be resolved, is refused (fail closed).
    tree = T.analyze(sql, tables, declared, typing)
    if tree["problems"]:
        return None, "the type check refused the query: " + "; ".join(tree["problems"])
    tu = text_use_messages(tree["text_uses"])
    if tu:
        return None, "; ".join(tu)
    base = _execute(sql, tables, typing, text=text)
    # rc13 (review recheck v12, SQL): explicit types, no inference: every column is declared (column_typing), so the
    # query runs once on the declared types; the rc8-rc12 probe of undeclared plain-number cells and the undeclared
    # text-function refusal no longer apply (no column is undeclared)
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
