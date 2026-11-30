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
# cell is a plain decimal number; one identifier such as "001" keeps the whole column as text.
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


def _decl(table, col, names):
    """a run's column declaration entry is a column name (every table) or `table.column` (rc7)."""
    names = set(names or ())
    return col in names or f"{table}.{col}" in names


def column_typing(tables, text_columns=(), num_decl=()):
    """rc7 (review recheck v06): ({table: numeric column set}, pooled names, changed [table.column], problem).

    Each table's column is typed on its own (rc5: numeric when every non-empty cell is a plain decimal number). A column
    NAME is pooled as text in every table when some table holds it as a MIXED column (plain numbers and other text, such
    as "001" next to "1": an identifier) or the run declares the bare name in `text_columns`; so a join on that name
    compares text with text and "1" matches "1" (rc6's join fix). A purely descriptive text column ("red") that only
    shares its name with a numeric column of another table changes nothing there (rc6 pooled every name). `text_columns`
    and `numeric_columns` entries may be `table.column`; a declared numeric column must hold only plain numbers."""
    per, mixed = {}, set()
    for t, (header, rows) in tables.items():
        per[t] = numeric_columns(header, rows)
        for c in header:
            cells = [str(r.get(c)) for r in rows if r.get(c) not in (None, "")]
            if any(_is_num_text(v) for v in cells) and not all(_is_num_text(v) for v in cells):
                mixed.add(c)
    pooled = mixed | {c for c in (text_columns or ()) if isinstance(c, str) and "." not in c}
    out, changed = {}, []
    for t, (header, rows) in tables.items():
        num = set()
        for c in header:
            if _decl(t, c, num_decl):
                if c not in per[t]:
                    return None, pooled, changed, f"declared numeric column {t}.{c} holds a cell that is not a plain number"
                num.add(c)
            elif _decl(t, c, text_columns) or c in pooled:
                if c in per[t]:
                    changed.append(f"{t}.{c}")
            elif c in per[t]:
                num.add(c)
        out[t] = num
    return out, pooled, changed, None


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


def run_on_fixture(sql, tables, text_columns=(), num_decl=()):
    """rc3 review M6: run a query, under the pinned SELECT-only rules and read-only authorizer, on synthetic fixture tables
    loaded into an in-memory database (tables: {name: (header, rows as dicts)}). Never opens a snapshot or any file.
    Returns (header, rows as lists) or (None, problem)."""
    probs = [f"pinned SELECT-only rule: {p}" for p in S.lint(sql)]
    if probs:
        return None, "; ".join(probs)
    typing, _pooled, _changed, tprob = column_typing(tables, text_columns, num_decl)
    if tprob:
        return None, tprob
    con = sqlite3.connect(":memory:")
    try:
        for t, (header, rows) in tables.items():
            if not (NAME_RE.match(t) and header):
                return None, f"fixture table {t!r} has no valid name or header"
            num = typing[t]
            con.execute(f"CREATE TABLE {_q(t)} ({', '.join(_q(c) for c in header)})")
            con.executemany(f"INSERT INTO {_q(t)} VALUES ({', '.join('?' for _ in header)})",
                            [[_typed(r.get(c), c in num) for c in header] for r in rows])
        con.execute("PRAGMA query_only = ON")
        con.set_authorizer(S._authorizer)
        cur = con.execute(sql)
        out = cur.fetchall()
        return [d[0] for d in cur.description or []], [list(r) for r in out]
    except sqlite3.Error as e:
        return None, f"engine: {e}"
    finally:
        con.close()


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
