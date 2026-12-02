"""Check contract before the first candidate (FIX_PLAN_v01 items 4 and 7; Stage 3 review section 3 fix 5).

artifacts/stage3/check_contract.json
  {"checks": [{"id", "rule", "producer": {"path"} , "columns": [..], "consumer", "stage",
               "scope": "snapshot" | "fixtures" | "both", "failing_example", "kind": "check" | "stop",
               "when": {"column", "op", "value"} (stop only), "hits_fixtures": [ids] (stop reaching fixtures)}],
   "negatives": [{"category", "fixture"} | {"category", "not_applicable": {"reason", "absent_columns": [..]}}]}
Each check names its rule, producer, columns, consumer, stage, dataset scope and a failing example.

rc2 review M6: what is checked is what is done, not what is declared.
  * Producers really produce the check: a SQL producer's result columns (from the engine, on the names-only Stage 2F
    schema) must include every declared column; any other producer must contain every declared column name. Every
    G3S source gate in artifacts/stage3/source_gates/manifest.json must be covered by a check whose producer is that
    gate's SQL (an omitted check is no longer invisible: the E7 lesson).
  * Overbroad stops come from the actual fixture reach: every stop states a machine condition `when`, evaluated on every
    fixture input whatever the declared scope (rc3: no scope "snapshot" bypass); the declared hits_fixtures must equal
    the computed reach, and the reach must not include a fixture expected to complete (one with a worked answer whose
    expected_outcome is not "stop"): the C17 lesson.
  * rc3: a SQL producer is verified by its result: fixture_runs [{tables {name: fixtures/*.csv ref}, expected:
    fixtures/*.csv ref}] are executed in memory under the SELECT-only rules (no snapshot, no database file); the result
    must equal the expected rows, with one run that returns rows and one that returns none; a stop's `when` must agree
    with whether its query returns rows.
  * rc4: values are compared exactly (sql_preflight.canon_value): an empty cell is NULL, a canonical number is a number,
    anything else is the exact text, so "001" never equals 1 and edge spaces are never trimmed (inputs or results).
    rc5: "3.0" and "1.50" are numbers (trailing zeros are ordinary numeric spelling), and fixture input columns are typed
    per column (numeric only when every non-empty cell is a plain decimal number; an identifier such as "001" keeps the
    column as text).
    rc6: typed by column NAME across every fixture table of the run (one "001" under a name keeps that name text in every
    table, so joins on "1" match); a run may declare `text_columns`.
    rc7: only an identifier-like (mixed) column pools its name as text across tables; a descriptive text column never
    changes a numeric column of another table; `text_columns` / `numeric_columns` accept `table.column`.
    rc8: no inference at all: every fixture column is text unless the run declares it in `numeric_columns` as
    "table.column"; a query whose result changes when undeclared plain-number cells are read as numbers is refused.
    rc9: `text_columns` exempts a column where one number is spelled two ways ("1" / "1.0"); quoted literals are read as
    numbers by the probe only when SQLite writes them back exactly; declared numeric columns have NUMERIC affinity.
    rc10: text_columns acts only among declared columns; names match without regard to case; a text function on an
    undeclared plain-number column is refused until it is declared (see sql_preflight).
  * rc6: producer_sha256 covers the producer and every local file it runs as code (R source(), Python local imports,
    producer.helpers), recursively; an unresolvable dependency fails the check (`python3 -m gates.check_contract closure`).
    rc8: declared, not traced: the hash covers the producer, every code file under its folder tree, producer.helpers and
    the contract's helper_roots; source()/import tracing only warns (a stray draft changes the hash, never blocks).
    rc9: every file (code or data) under the folder tree and helper_roots is hashed; a project file the producer or what
    it loads names literally (source()/import or a path string) outside the hashed files is refused unless declared.
    rc10: a load or file read through a path computed at run time is refused unless producer.reads declares its targets
    (hashed); under fixtures/ and data/ only data tables are inputs, code or config there is refused unless declared.
  * rc5: a code producer (R or Python script) is verified by its recorded result on synthetic fixtures (fixture_outputs:
    output equals the expected result, produced by the current producer hash; rows and no-rows runs; a stop's `when`
    agrees with its output). Data-file producers keep the column check.
    An aggregate or count producer declares "aggregate": true and gives, instead of an empty-result run, a zero-count
    run (every input table has no data rows) and a run on non-empty tables with a different result; a stop is never
    an aggregate.
  * Fixture negatives are verified by content (the named fixture really holds that case), and "not applicable" needs a
    valid reason: {reason, absent_columns} where the columns are absent from every fixture input and the Stage 2F
    structure, and (for the name categories) no name-like column exists at all. lost_or_duplicated_rows is never
    "not applicable"; stop_rule_scope is "not applicable" only when the contract has no stop rule.
"""
from __future__ import annotations

import csv
import io
import os
import re

from gates import sql_preflight as SP
from gates.common import PLACEHOLDER_RE, load_json_strict, safe_rel, sha256_file, text

CONTRACT = "artifacts/stage3/check_contract.json"
SCOPES = ("snapshot", "fixtures", "both")
FIELDS = ("id", "rule", "producer", "columns", "consumer", "stage", "scope", "failing_example", "kind")
NEGATIVES = ("null_empty_spaces_names", "case_edge_space_near_miss", "lost_or_duplicated_rows", "class_counts", "stop_rule_scope")


def _t(x):
    return text(x) and not PLACEHOLDER_RE.search(x)


OPS = ("<", "<=", ">", ">=", "==", "!=", "is_empty")
MANIFEST = "artifacts/stage3/source_gates/manifest.json"


def _csv_text(t):
    """rc11: (header, rows) of CSV text written by a traced producer run, or None."""
    if t is None:
        return None
    rd = csv.DictReader(io.StringIO(t))
    rows = list(rd)
    return list(rd.fieldnames or []), rows


def _csv(root, ref):
    """(header, rows) of a fixture CSV ref, or None."""
    p = ref.get("path") if isinstance(ref, dict) else None
    full = safe_rel(root, p) if text(p) else None
    if full is None or not os.path.isfile(full):
        return None
    with open(full, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(io.StringIO(fh.read()))
        rows = list(rd)
        return list(rd.fieldnames or []), rows


def _num(v):
    # rc4: only a canonical number is a number ("001" and " 5" are text, compared exactly)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    k = SP.canon_value(v) if v is not None else ("z", "")
    if k[0] != "n":
        return None
    try:
        return float(k[1])
    except (TypeError, ValueError):
        return None


def _match(cell, op, value):
    if op == "is_empty":
        return cell is None or str(cell).strip() == ""
    a, b = _num(cell), _num(value)
    if a is not None and b is not None:
        x, y = a, b
    else:
        x, y = (cell or ""), str(value)
        if op not in ("==", "!="):
            return False
    return {"<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y, "==": x == y, "!=": x != y}[op]


def stop_reach(root, x, fx):
    """(reach, problem): the fixture ids where the stop's condition holds on at least one input row."""
    w = x.get("when")
    if not (isinstance(w, dict) and _t(w.get("column")) and w.get("op") in OPS and ("value" in w or w.get("op") == "is_empty")):
        return None, "no machine condition when {column, op, value}"
    reach = []
    for fid, f in sorted(fx.items()):
        tb = _csv(root, f.get("input"))
        if tb is None:
            return None, f"fixture {fid} input not readable"
        header, rows = tb
        if w["column"] not in header:
            return None, f"column {w['column']!r} not in fixture {fid} input"
        if any(_match(r.get(w["column"]), w["op"], w.get("value")) for r in rows):
            reach.append(fid)
    return reach, None


def _expected_complete(f):
    return isinstance(f.get("worked_answer"), dict) and f.get("expected_outcome") != "stop"


def _structure_columns(root):
    fz, err = load_json_strict(os.path.join(root, SP.FEASIBILITY))
    cols = set()
    for q in (fz or {}).get("questions", []) if isinstance(fz, dict) else []:
        for it in (q.get("structure") or []) if isinstance(q, dict) else []:
            if isinstance(it, dict) and isinstance(it.get("column"), str):
                cols.add(it["column"])
    return cols


def _all_columns(root, fx):
    cols = set(_structure_columns(root))
    for f in fx.values():
        for k in ("input", "worked_answer"):
            tb = _csv(root, f.get(k))
            if tb:
                cols |= set(tb[0])
    return cols


FIXTURE_DIR = "fixtures/"


def _typed_str(v):
    """rc4: exact comparison key (sql_preflight.canon_value): numbers by exact decimal value, text exactly as written."""
    return SP.canon_value(v)


def _exact_str(v):
    """rc12 (review recheck v11, M6): the cell exactly as text (None and "" are both empty); "1.50" and "1.5" differ."""
    return "" if v is None else str(v)


def _cell_key(v, exact):
    """rc12 (review recheck v11, M6): comparison key of an output cell: exact text on a declared text output column, else _typed_str."""
    return ("t", _exact_str(v)) if exact else _typed_str(v)


def text_output_columns(x):
    """rc12 (review recheck v11, M6): (the check's text_output_columns, problem): output columns compared exactly as text with the expected
    result (identifiers or codes such as "1.50" that must not equal "1.5")."""
    v = x.get("text_output_columns", [])
    if not (isinstance(v, list) and all(isinstance(c, str) and c for c in v)):
        return [], "text_output_columns must be a list of output column names"
    return list(v), None


def output_types(x, header):
    """rc13 (review recheck v12, M6/SQL): explicit types, no inference: (set of text output columns, problem). Every output
    column of the check must be declared in text_output_columns (compared exactly as text: "1.50" is not "1.5") or in
    numeric_output_columns (compared by value: "1.50" equals "1.5"); a missing declaration is refused."""
    tout, prob = text_output_columns(x)
    nout = x.get("numeric_output_columns", [])
    if prob or not (isinstance(nout, list) and all(isinstance(c, str) and c for c in nout)):
        return set(), prob or "numeric_output_columns must be a list of output column names"
    both = sorted(set(tout) & set(nout))
    if both:
        return set(), f"output columns {both} are declared both text and numeric: keep each in one list"
    extra = [c for c in tout + nout if c not in header]
    if extra:
        return set(), f"declared output columns {extra} are not output columns {list(header)}: remove or rename them"
    miss = [c for c in header if c not in tout and c not in nout]
    if miss:
        return set(), (f"output columns without a declared type: {miss}; declare each in text_output_columns (identifiers, "
                       f"codes, labels: compared exactly as text) or numeric_output_columns (quantities: compared by value)")
    return set(tout), None


def declared_columns(x, run):
    """rc13 (review recheck v12, M6/SQL): (numeric_columns, text_columns, problem) of one fixture run: the check's lists
    (applying to every run) plus the run's own. Every column of every fixture table of the run must be in one of them
    (sql_preflight.column_typing refuses a missing declaration)."""
    nc, tc = [], []
    for src in (x, run):
        for k, acc in (("numeric_columns", nc), ("text_columns", tc)):
            v = src.get(k, [])
            if not (isinstance(v, list) and all(isinstance(d, str) for d in v)):
                return [], [], f'{k} must be a list of "table.column"'
            acc += [d for d in v if d not in acc]
    return nc, tc, None


def _fixture_table(root, ref):
    """(header, rows) of a synthetic fixture table: a current CSV under fixtures/ only (never data/, never a database)."""
    p = ref.get("path") if isinstance(ref, dict) else None
    if not (text(p) and p.startswith(FIXTURE_DIR) and p.endswith(".csv") and ".." not in p):
        return None, f"{p!r} is not a fixture CSV under {FIXTURE_DIR}"
    from gates.common import ref_current
    if not ref_current(root, ref):
        return None, f"{p} missing or changed (hash)"
    return _csv(root, ref), None


def _comparison_rows(rows, x):
    """rc24: preserve report order only when the check explicitly requires it."""
    return list(rows) if x.get("ordered_output") is True else sorted(rows)


def _order_problem(x):
    if "ordered_output" in x and type(x["ordered_output"]) is not bool:
        return "ordered_output must be a boolean"
    return None


def sql_result_problem(root, x, body, sql_path, flags=None):
    """rc3 review M6: a SQL producer is verified by its result on synthetic fixtures (in memory). Every SQL check carries
    fixture_runs [{tables {name: fixture CSV ref}, expected: fixture CSV ref}]: the query must return exactly the expected
    rows (order preserved when ordered_output is true), with at least one run where it returns rows (the check catches its case) and
    one where it returns none. For a stop, the machine condition `when` evaluated on the run's tables must agree with
    whether the query returns rows."""
    if _order_problem(x):
        return _order_problem(x)
    runs = x.get("fixture_runs")
    if not (isinstance(runs, list) and runs):
        return f"{sql_path}: no fixture_runs (a SQL producer is verified by its result on synthetic fixtures)"
    agg = x.get("aggregate") is True
    if agg and x.get("kind") == "stop":
        return f"{sql_path}: a stop cannot be an aggregate producer (a stop fires when its query returns rows)"
    fired, empty_in, results = [], [], []
    for i, run in enumerate(runs):
        run = run if isinstance(run, dict) else {}
        tabs = run.get("tables") if isinstance(run.get("tables"), dict) else {}
        loaded = {}
        for name, ref in tabs.items():
            tb, prob = _fixture_table(root, ref)
            if prob or tb is None:
                return f"{sql_path} run {i + 1}: table {name}: {prob or 'not readable'}"
            loaded[name] = tb
        exp, prob = _fixture_table(root, run.get("expected"))
        if prob or exp is None or not loaded:
            return f"{sql_path} run {i + 1}: expected result {prob or 'not readable'}" if (prob or exp is None) else \
                f"{sql_path} run {i + 1}: no fixture tables"
        # rc13 (review recheck v12, SQL): explicit types: the check's and the run's declarations; every column declared
        nc, tc, dprob = declared_columns(x, run)
        if dprob:
            return f"{sql_path} run {i + 1}: {dprob}"
        # rc8 (review recheck v07, SQL): every fixture column is text unless the run declares it in numeric_columns
        header, rows = SP.run_on_fixture(body, loaded, nc, tc, flags=flags)    # rc22: flags collected
        if header is None:
            return f"{sql_path} run {i + 1}: {rows}"
        if header != exp[0]:
            return f"{sql_path} run {i + 1}: result columns {header} != expected {exp[0]}"
        # rc13 (review recheck v12, SQL): every result column declared text (exact) or numeric (by value)
        tout, tprob = output_types(x, header)
        if tprob:
            return f"{sql_path} run {i + 1}: {tprob}"
        got = _comparison_rows((tuple(_cell_key(v, c in tout) for c, v in zip(header, r)) for r in rows), x)
        want = _comparison_rows((tuple(_cell_key(r.get(c), c in tout) for c in exp[0]) for r in exp[1]), x)
        if got != want:
            return (f"{sql_path} run {i + 1}: result ({len(got)} row(s)) differs from the expected result ({len(want)} "
                    f"row(s)); text output columns are compared exactly, numeric ones by value")
        fired.append(bool(rows))
        empty_in.append(all(not t[1] for t in loaded.values()))
        results.append(got)
        if x.get("kind") == "stop":
            w = x.get("when") if isinstance(x.get("when"), dict) else {}
            col = w.get("column")
            hit = [t for t in loaded.values() if col in t[0]]
            if not hit:
                return f"{sql_path} run {i + 1}: when column {col!r} is in no fixture table of the run"
            by_when = any(_match(r.get(col), w.get("op"), w.get("value")) for t in hit for r in t[1])
            if by_when != bool(rows):
                return (f"{sql_path} run {i + 1}: the stop's condition `when` {'holds' if by_when else 'does not hold'} but the "
                        f"query {'returns rows' if rows else 'returns none'} (when is not the producer's behaviour)")
    if agg:
        # rc4: an aggregate/count producer returns a row even on empty input, so instead of an empty-result run it needs
        # a zero-count run (every input table has no data rows) and a run on non-empty tables, with different results
        zero = [results[i] for i, e in enumerate(empty_in) if e]
        full = [results[i] for i, e in enumerate(empty_in) if not e]
        if not zero or not full:
            return (f"{sql_path}: an aggregate producer needs a zero-count fixture run (every table with no data rows) and a "
                    f"run on non-empty tables")
        if all(f == z for f in full for z in zero):
            return f"{sql_path}: an aggregate producer gives the same result on empty and non-empty fixtures (it reacts to nothing)"
        return None
    if not (any(fired) and not all(fired)):
        return (f"{sql_path}: fixture_runs must include a run where the query returns rows and one where it returns none "
                f"(an aggregate or count producer declares aggregate: true and gives a zero-count run instead)")
    return None


def _producer_problem(root, x, tables, helper_roots=None, flags=None):
    prod = x.get("producer")
    p = prod.get("path") if isinstance(prod, dict) else None
    full = safe_rel(root, p) if text(p) else None
    if full is None or not os.path.isfile(full) or os.path.getsize(full) == 0:
        return f"missing producer {p!r}", None
    cols = [c for c in x.get("columns") or [] if isinstance(c, str)]
    with open(full, encoding="utf-8", errors="replace") as fh:
        body = fh.read()
    if p.endswith(".sql"):
        names, prob = SP.output_columns(body, tables)
        if prob:
            return f"{p}: result columns cannot be read ({prob})", p
        gone = [c for c in cols if c not in names]
        if gone:
            return f"{p} does not produce {gone} (result columns {names})", p
        return sql_result_problem(root, x, body, p, flags), p
    gone = [c for c in cols if not re.search(r"(?<![A-Za-z0-9_])" + re.escape(c) + r"(?![A-Za-z0-9_])", body)]
    if gone:
        return f"{p} never names {gone}", p
    if os.path.splitext(p)[1].lower() in CODE_EXT:
        return code_result_problem(root, x, full, p, helper_roots, flags), p
    return None, p


# rc5 (review recheck v04, M6): a code producer (R or Python script) is verified by its recorded result on synthetic
# fixtures, as a SQL producer is verified by its executed result. Each check gives fixture_outputs
# [{tables {name: fixtures/*.csv ref} (required for a stop), output: fixtures/*.csv ref (what the producer wrote when run
# on those fixtures), expected: fixtures/*.csv ref, producer_sha256: the producer's sha256 when it was run}]. The output
# must equal the expected result exactly, carry the declared columns, and come from the current producer (a producer
# changed after its run makes the output stale); one run must return rows and one none (or, for aggregate: true, a run on
# empty tables and a differing run); a stop's `when` must agree with whether the output has rows. G3 does not run R or
# Python itself: a hand-written output would be a forged record (known limit (b)); an honest wrong producer shows as a
# mismatch against the expected result.
CODE_EXT = (".r", ".py", ".rmd")


# rc6 (review recheck v05, M6): producer_sha256 covers the producer AND every local file it runs as code: R source() /
# sys.source() / parse(file=), Python imports that resolve to a project file (absolute, relative, importlib with a literal
# name), and any `producer.helpers` list, recursively. A dependency that cannot be resolved (a non-literal source(), a
# relative import with no file, exec / runpy / dynamic import of a computed name, a helper path that does not exist) makes
# the check fail; it is never a silent pass. With no local dependency the hash is the producer file's own sha256.
# rc8 (review recheck v07, M6): superseded. The parsers below (_r_deps, _py_deps) now feed closure_warnings only; the hash
# is producer_closure over the producer's folder tree, producer.helpers and helper_roots, and parsing never refuses.
# rc10 (review recheck v09, M6): superseded again: a computed load found by these parsers is a refusal unless
# producer.reads is declared (computed_paths); only missing files remain warnings.
_R_CALL = re.compile(r"(?<![A-Za-z0-9_.])(sys\.source|source|parse)\s*\(")
_R_LIT = re.compile(r"""\s*(?:file\s*=\s*)?(['"])([^'"]+)\1""")


def _strip_r_comments(text):
    out = []
    for ln in text.splitlines():
        q, buf = None, []
        for ch in ln:
            if q:
                buf.append(ch)
                if ch == q:
                    q = None
            elif ch in "'\"":
                q = ch
                buf.append(ch)
            elif ch == "#":
                break
            else:
                buf.append(ch)
        out.append("".join(buf))
    return "\n".join(out)


def _resolve_local(root, base_dir, rel):
    """rc7: every project file the relative path can name (from the producer's folder and from the project root); both
    are hashed when both exist, so the file the script really runs is always covered."""
    out = []
    for cand in (os.path.normpath(os.path.join(base_dir, rel)), os.path.normpath(rel)):
        if cand.startswith("..") or os.path.isabs(cand) or cand in out:
            continue
        full = safe_rel(root, cand)
        if full and os.path.isfile(full):
            out.append(cand)
    return out


COMPUTED = "computed"      # problem marker: a dependency whose path is computed at run time (rc7: see producer_closure)


def _r_deps(root, rel, text):
    deps, probs = [], []
    body = _strip_r_comments(text)
    for m in _R_CALL.finditer(body):
        fn = m.group(1)
        rest = body[m.end():]
        if fn == "parse" and not re.match(r"\s*file\s*=", rest):
            if re.match(r"\s*text\s*=\s*(?!['\"])", rest):
                probs.append((COMPUTED, f"{rel}: parse(text = ...) of computed code"))   # e.g. eval(parse(text = readLines(f)))
            continue                              # parse(text = "literal") is not a file
        lit = _R_LIT.match(rest)
        if not lit:
            probs.append((COMPUTED, f"{rel}: {fn}() with a computed path"))
            continue
        hits = _resolve_local(root, os.path.dirname(rel), lit.group(2))
        if not hits:
            probs.append(("missing", f"{rel}: {fn}({lit.group(2)!r}) not found in the project"))
        deps += hits
    return deps, probs


def _py_module_files(root, base_dir, dotted, level):
    """rc7: every project file Python runs for this import: the module (pkg/mod.py or pkg/mod/__init__.py) AND each
    package __init__.py on the way (pkg/__init__.py). Absolute imports are looked up from the producer's folder (the
    script's own folder comes first on sys.path) and from the project root; files found under both are all hashed."""
    parts = [q for q in dotted.split(".") if q] if dotted else []
    if level:
        d = base_dir
        for _ in range(level - 1):
            d = os.path.dirname(d)
        bases = [d]
    else:
        bases = [base_dir, ""]
    out = []

    def have(c):
        c = os.path.normpath(c)
        if c.startswith("..") or os.path.isabs(c):
            return None
        full = safe_rel(root, c)
        return c if full and os.path.isfile(full) else None
    for b in dict.fromkeys(bases):
        found = []
        if level:
            init = have(os.path.join(b, "__init__.py"))
            if init:
                found.append(init)
        for i in range(1, len(parts)):
            init = have(os.path.join(b, *parts[:i], "__init__.py"))
            if init:
                found.append(init)
        stem = os.path.join(b, *parts) if parts else b
        mod = have(stem + ".py") if parts else None
        mod = mod or have(os.path.join(stem, "__init__.py"))
        if mod:
            out += found + [mod]
        elif level and found:
            out += found
    return list(dict.fromkeys(out))


def _py_deps(root, rel, text):
    import ast
    deps, probs = [], []
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return [], [("missing", f"{rel}: not valid Python ({e.msg})")]
    base = os.path.dirname(rel)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                deps += _py_module_files(root, base, a.name, 0)
        elif isinstance(node, ast.ImportFrom):
            hits = _py_module_files(root, base, node.module or "", node.level)
            if node.level and not hits:
                probs.append(("missing", f"{rel}: relative import {'.' * node.level}{node.module or ''} not found"))
            deps += hits
            for a in node.names:                  # from pkg import module
                deps += _py_module_files(root, base, ((node.module or "") + "." + a.name).strip("."), node.level)
        elif isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else (f"{getattr(f.value, 'id', '')}.{f.attr}" if isinstance(f, ast.Attribute) else "")
            if name in ("exec", "runpy.run_path", "runpy.run_module", "execfile"):
                probs.append((COMPUTED, f"{rel}: {name}() runs code that cannot be resolved"))
            elif name in ("__import__", "importlib.import_module"):
                arg = node.args[0] if node.args else None
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    deps += _py_module_files(root, base, arg.value, 0)
                else:
                    probs.append((COMPUTED, f"{rel}: {name}() of a computed module name"))
    return deps, probs


CODE_FILE_EXT = (".r", ".rmd", ".py", ".sql")


def _folder_code_files(root, folder):
    """Every code file under a folder (recursive; dot folders and __pycache__ skipped), as project-relative paths."""
    return [f for f in _folder_files(root, folder) if os.path.splitext(f)[1].lower() in CODE_FILE_EXT]


def _folder_files(root, folder):
    """rc9 (review recheck v08, M6): EVERY file under a folder, code or data (recursive; dot folders, __pycache__ and
    compiled .pyc files skipped), as project-relative paths."""
    out = []
    base = safe_rel(root, folder or ".")
    if not base or not os.path.isdir(base):
        return out
    for dp, dns, fns in os.walk(base):
        # rc12 (review recheck v11, M6): dot folders are hashed too (an edit under .settings/ makes outputs stale); only .git is skipped
        dns[:] = sorted(d for d in dns if d not in (".git", "__pycache__"))
        for fn in sorted(fns):
            if not fn.endswith(".pyc"):
                out.append(os.path.relpath(os.path.join(dp, fn), root))
    return out


# rc9 (review recheck v08, M6): input folders a producer may name without hashing them: its synthetic fixture tables and
# outputs (verified by G3 against the expected results) and the frozen data (never opened or hashed by the gate).
INPUT_DIRS = ("fixtures/", "data/")
# rc10 (review recheck v09, M6): fixtures/ and data/ are exempt only for data tables. Any other file there (code, or a
# config or lookup such as .json/.yaml/.ini/.txt/.rds) that the producer names or loads is treated like any other project
# file: hashed when declared in producer.helpers, refused otherwise.
DATA_EXT = (".csv", ".tsv", ".sqlite", ".sqlite3", ".db", ".parquet")
# rc15 (review recheck v14, M6 A6/A7): no data file is traced without being typed. A file in any table or data format
# (or compressed), read by the producer and not one of the run's tables (CSV files under fixtures/ with typed
# columns), is refused; so is any other file under fixtures/ or data/ it reads. A configuration-format file (settings,
# not rows) elsewhere must be declared in producer.reads or producer.helpers before the producer may read it.
TABLE_EXT = DATA_EXT + (".tab", ".psv", ".dat", ".jsonl", ".ndjson", ".feather", ".arrow", ".ipc", ".orc", ".avro",
                        ".rds", ".rda", ".rdata", ".xlsx", ".xls", ".xlsm", ".xlsb", ".ods", ".duckdb", ".pkl",
                        ".pickle", ".dta", ".sav", ".zsav", ".por", ".sas7bdat", ".xpt", ".h5", ".hdf5", ".npy", ".npz",
                        ".mat", ".dbf", ".sqlite-wal", ".db-journal", ".fst", ".qs")
COMPRESSED_EXT = (".gz", ".bz2", ".xz", ".zip", ".zst", ".7z", ".tar", ".tgz", ".lz4", ".br")
# rc16 (review recheck v15, M6 N5): there is no list of settings extensions any more. Every non-code file the producer
# reads (traced, or named by a literal path) that is not one of the run's typed tables must be declared in
# producer.reads or producer.helpers, whatever its extension or lack of one. TABLE_EXT, COMPRESSED_EXT and fixtures/ /
# data/ only add refusals: such a file is refused even when declared (it holds rows, so it must be a typed run table).
CODE_FILE_EXT = (".py", ".r", ".rmd")


def table_like(f):
    """rc16: a file that holds rows (a table, data or compressed format, or any file under fixtures/ or data/)."""
    f = os.path.normpath(f).replace(os.sep, "/")
    ext = os.path.splitext(f)[1].lower()
    return ext in TABLE_EXT or ext in COMPRESSED_EXT or f.startswith(INPUT_DIRS)


def untyped_reads(reads, table_paths, helpers=None, reads_decl=None):
    """rc15: (tables, configs): traced reads that are data files outside the run's typed tables, and configuration
    files that are not declared. rc16 (N5): configs is every other non-code file read and not declared, whatever its
    extension or lack of one."""
    norm = lambda q: os.path.normpath(q).replace(os.sep, "/")
    runs = {norm(v) for v in table_paths}
    decl = [norm(d) for d in (helpers or []) + (reads_decl or []) if isinstance(d, str)]
    under = lambda x, d: x == d or x.startswith(d.rstrip("/") + "/")
    tables, configs = [], []
    for f in reads:
        f = norm(f)
        ext = os.path.splitext(f)[1].lower()
        if f in runs or ext in CODE_FILE_EXT:
            continue
        if table_like(f):
            tables.append(f)
        elif not any(under(f, d) for d in decl):
            configs.append(f)
    return tables, configs


def _input_data(x):
    p = x.replace(os.sep, "/")
    return p.startswith(INPUT_DIRS) and os.path.splitext(p)[1].lower() in DATA_EXT
_R_STR = re.compile(r"""(['"])((?:\\.|(?!\1).)*?)\1""")


def _literal_strings(f, text_):
    ext = os.path.splitext(f)[1].lower()
    if ext == ".py":
        import ast
        try:
            tree = ast.parse(text_)
        except SyntaxError:
            return []
        return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    if ext in (".r", ".rmd"):
        return [m.group(2) for m in _R_STR.finditer(_strip_r_comments(text_))]
    return []


def outside_references(root, rel, helpers=None, hashed=()):
    """rc9 (review recheck v08, M6): refusals (fail closed). The producer, its declared helpers and every file they load by
    a literal source()/import are read; any project file they name - by a literal source()/import or by a literal path
    string (a lookup table, a config file, another script) - that is outside the hashed files is refused unless declared
    (in producer.helpers, or under helper_roots, which hashes it). Files under fixtures/ and data/ are inputs and are not
    hashed. Only the producer and what it loads are read, so an unrelated draft in its folder never blocks it.
    rc10 (review recheck v09, M6): only data tables under fixtures/ and data/ (DATA_EXT) are inputs; code or config there
    is refused unless declared. A load or file read whose path is computed at run time is refused unless the producer
    declares producer.reads (computed_paths, producer_closure)."""
    hashed = set(hashed)
    out, seen, todo = [], set(), [rel] + [h for h in helpers or [] if isinstance(h, str)]
    while todo:
        f = os.path.normpath(todo.pop(0))
        if f in seen:
            continue
        seen.add(f)
        full = safe_rel(root, f)
        if not (full and os.path.isfile(full)):
            continue
        ext = os.path.splitext(f)[1].lower()
        if ext not in (".r", ".rmd", ".py"):
            continue
        with open(full, encoding="utf-8", errors="replace") as fh:
            text_ = fh.read()
        d, _pr = (_r_deps(root, f, text_) if ext in (".r", ".rmd") else _py_deps(root, f, text_))
        named = list(d)
        for s_ in _literal_strings(f, text_):
            if s_ and len(s_) < 300 and "\n" not in s_ and not os.path.isabs(s_):
                named += _resolve_local(root, os.path.dirname(f), s_)
        for x in dict.fromkeys(os.path.normpath(n) for n in named):
            if _input_data(x):
                continue
            if x not in hashed:
                out.append(f"{f} names {x}, which is outside the hashed files (declare it in producer.helpers or put it "
                           f"under helper_roots)")
            elif x in d:
                todo.append(x)
    return list(dict.fromkeys(out))


def unseen_literal_paths(root, rel, helpers, code_files, seen, reads, run_tables=None, run_table_names=None, flags=None):
    """rc12 (review recheck v11, M6): refusals. Every project file named by a literal path string (or a literal source()/import) in the producer,
    its declared helpers and the code files the traced runs loaded, that the traced runs never opened and that is not
    hashed (seen: the static hashed files plus every traced read over all runs) and not declared in producer.reads or
    producer.helpers. A file used only on a branch the fixtures never take is then declared, and so hashed. A path
    computed at run time on such a branch stays a known limit (fixture coverage)."""
    from gates import producer_trace as PT
    from gates.path_literals import literal_paths, read_args, r_parse_problem
    norm = lambda q: os.path.normpath(q).replace(os.sep, "/") if isinstance(q, str) else ""
    seen = {norm(f) for f in seen}
    declared = [norm(r) for r in reads or []] + [norm(h) for h in helpers or []]
    under = lambda x, d: bool(d) and (x == d or x.startswith(d.rstrip("/") + "/"))
    out = []
    scan = [rel] + [h for h in helpers or [] if isinstance(h, str)] + [f for f in code_files if f not in (rel,)]
    # rc13 (review recheck v12, M6): recursive through statically discovered helpers (a literal import or source()
    # found in a scanned file is scanned too, whether or not a fixture run loaded it), and absolute paths inside the
    # project are scanned like relative ones
    rroot = os.path.realpath(root)
    todo, done = [norm(x) for x in scan], set()
    while todo:
        f = todo.pop(0)
        if f in done:
            continue
        done.add(f)
        full = safe_rel(root, f)
        if not (full and os.path.isfile(full)) or os.path.splitext(f)[1].lower() not in (".r", ".rmd", ".py"):
            continue
        with open(full, encoding="utf-8", errors="replace") as fh:
            text_ = fh.read()
        d, _pr = (_r_deps(root, f, text_) if f.lower().endswith((".r", ".rmd")) else _py_deps(root, f, text_))
        named = list(d)
        todo += [norm(q) for q in d if norm(q) not in done]
        # rc15 (review recheck v14, M6 A4/A5): literal paths come from parsing the file (gates.path_literals: Python ast,
        # an R call parser), so formatting does not matter; a path named only where the code writes it (open(p, "w"),
        # write.csv(x, p)) is not a read, every other literal is (fail closed); a file that cannot be parsed is refused
        lp = literal_paths(f, text_)
        if lp is None:
            out.append(f"{f} cannot be parsed for its literal paths: fix its syntax")
            continue
        # rc17 (review recheck v16, M6 F4): R's own parser must accept an R helper (the call parser is lenient on
        # incomplete expressions such as `x <-`)
        if f.lower().endswith((".r", ".rmd")):
            rp = r_parse_problem(f, text_)
            if rp and rp.startswith(("Rscript is not available", "Rscript could not run")):
                # rc18 (review recheck v17, (c)): a missing R is not a syntax error
                out.append(f"{f} cannot be checked by R's parser ({rp}): install R so that Rscript is on the gate "
                           f"machine's PATH (or set GATE_RSCRIPT to it); the file itself may be fine")
                continue
            if rp:
                out.append(f"{f} cannot be parsed by R ({rp}): fix its syntax")
                continue
        # rc17 (review recheck v16, M6 F2/F5): the path argument of every known read call, on any branch, is the run's
        # table or output path exactly (GATE_TABLE_<name> / GATE_OUTPUT) or one literal path naming a declared run table
        # or declared settings file; string building that never reaches a read call is not judged
        ra = read_args(f, text_)
        for r in ra or []:
            if r["kind"] == "gate" and run_table_names is not None and r["value"].startswith("GATE_TABLE_") \
                    and r["value"][len("GATE_TABLE_"):] not in run_table_names:
                out.append(f"{f} reads {r['value']} ({r['show']}), but no fixture run has a table named "
                           f"{r['value'][len('GATE_TABLE_'):]!r}: read only the run's declared tables "
                           f"({sorted(run_table_names)}), or add that table to the runs")
            elif r["kind"] == "flag":
                # rc22 (owner ruling: REFUSE and FLAG): a read path form no realistic mistake depends on passes with a
                # named flag; the traced runs still refuse any file the fixture runs actually read outside the run
                if flags is not None:
                    fl = (f"FLAG {r.get('code', 'read-path')}: {f} reads a file through a path the gate does not allow "
                          f"without a Risk Reviewer clearance ({r['show']}: {r['value']}): write the run's table or "
                          f"output path exactly (os.environ['GATE_TABLE_<name>'], Sys.getenv('GATE_TABLE_<name>'), "
                          f"GATE_OUTPUT), or a literal path to a declared run table or settings file, or have the "
                          f"Risk Reviewer clear this flag")
                    if fl not in flags:
                        flags.append(fl)
            elif r["kind"] == "bad":
                out.append(f"{f} reads a file through a path the gate does not allow ({r['show']}: {r['value']}): a "
                           f"read's path must be the run's table or output path exactly (os.environ['GATE_TABLE_<name>'], "
                           f"Sys.getenv('GATE_TABLE_<name>'), GATE_OUTPUT, no default), or a literal path to a declared "
                           f"run table or a settings file declared in producer.reads")
            elif r["kind"] == "path":
                v = r["value"]
                if os.path.isabs(v):
                    ab = os.path.realpath(v)
                    cands = [os.path.relpath(ab, rroot)] if ab.startswith(rroot + os.sep) and os.path.isfile(ab) else []
                else:
                    cands = _resolve_local(root, os.path.dirname(f), v)
                if not cands:
                    out.append(f"{f} reads {v} ({r['show']}), which is not a file of the project: a read's literal path "
                               f"must name a declared run table or a settings file declared in producer.reads")
                else:
                    named += cands               # judged below like every literal file: declared or a run table
        for s_ in [v for v, c in lp if c == "read"]:
            if s_ and len(s_) < 300 and "\n" not in s_ and os.path.isabs(s_):
                ab = os.path.realpath(s_)
                if ab.startswith(rroot + os.sep) and os.path.isfile(ab):
                    named.append(os.path.relpath(ab, rroot))
            elif s_ and len(s_) < 300 and "\n" not in s_:
                named += _resolve_local(root, os.path.dirname(f), s_)
        # rc14 (review recheck v13, M6): a code file named by a literal path (absolute or relative: source('/abs/x.R'),
        # runpy.run_path('x.py')) is a helper load and is scanned too, so its own literal dependencies are found
        todo += [norm(q) for q in named if norm(q).lower().endswith((".r", ".rmd", ".py")) and norm(q) not in done]
        for x in dict.fromkeys(norm(n) for n in named):
            if PT.ignored(x):
                continue
            # rc16 (review recheck v15, M6 N5): a literal file that holds rows and is not one of the run's typed tables is
            # refused even when declared (and so hashed): it must be one of the run's typed tables
            if (table_like(x) and not x.lower().endswith(CODE_FILE_EXT)
                    and (x not in (run_tables or set()) if run_tables is not None else x not in seen)):
                out.append(f"{f} names {x}, a file of rows that is not one of the run's typed tables: convert it to a CSV "
                           f"under fixtures/, add it to the run's tables (read it through GATE_TABLE_<name>) and declare "
                           f"its columns")
                continue
            if any(under(x, dd) for dd in declared):
                continue                         # PT.ignored: .git, bytecode caches, package libraries (never hashed)
            # rc17 (review recheck v16, M6 F3): being hashed (a file of the producer's folder) or traced is not being
            # declared; only code files (loaded and hashed as code) and the run's own tables count as seen
            if x.lower().endswith(CODE_FILE_EXT) and x in seen:
                continue
            if run_tables is not None and x in run_tables:
                continue
            if run_tables is None and x in seen:
                continue                         # trace-run hints: no run tables are known there
            out.append(f"{f} names {x}, which is not declared in producer.reads or producer.helpers (a file that is "
                       f"only hashed, e.g. one in the producer's folder, is not declared): declare it in producer.reads "
                       f"(a settings file) or producer.helpers (code), or, if it holds rows, add it to the run's tables")
    return list(dict.fromkeys(out))


# rc11 (review recheck v10, M6): the rc10 fixed lists of file-reading calls (_PY_READ_NAMES, _PY_READ_ATTRS, _R_READ)
# and computed_paths are removed. What the producer reads is found by running it under file tracing (traced_closure).


def _read_files(root, reads, probs):
    """rc10: the hashed files of producer.reads: each entry is a project file or folder (all files under it); data tables
    under fixtures/ and data/ are inputs and are not hashed."""
    out = []
    for r in reads or []:
        full = safe_rel(root, r) if isinstance(r, str) and r.strip("./") else None
        if full and os.path.isfile(full):
            out += [os.path.normpath(r)]
        elif full and os.path.isdir(full):
            out += _folder_files(root, r)
        else:
            probs.append(f"declared read {r!r} is not a file or folder of the project")
    # rc12 (review recheck v11, M6): every declared read is hashed, data tables under fixtures/ and data/ included (no exemption from hashing)
    return out


def producer_closure(root, rel, helpers=None, helper_roots=None, reads=None):
    """(sha256, files, problem): the hash recorded as producer_sha256 for a code producer (rc8, review recheck v07, M6).

    Declared, not traced: the hash covers the producer, every file under the producer's folder tree, every file listed in
    `producer.helpers`, and every file under the project's declared `helper_roots` folders (rc9: code AND data files, not
    only code). So an edit to any file the producer can load from these places makes recorded outputs stale, and a stray
    or unfinished script in its folder only changes the hash; it never blocks. Problems (fail closed): a producer in the
    project root (its folder tree would be the whole project: put it in its own folder), a declared helper that is not a
    file, a declared helper root that is not a folder, and (rc9, review recheck v08, M6) any project file the producer or
    what it loads names literally that is outside the hashed files and not declared (outside_references).
    rc10 (review recheck v09, M6): also refused, unless the producer declares `producer.reads` (files or folders, hashed
    except data tables under fixtures/ and data/): any load or file read whose path is computed at run time
    (computed_paths); and code or config under fixtures/ or data/ that is not declared.
    rc11 (review recheck v10, M6): superseded: this is the static part of the hash only (no refusal for outside or
    computed references, which are advisory hints in closure_warnings). The recorded producer_sha256 is traced_closure:
    these files plus every project file the producer opened for reading when run under file tracing."""
    probs = []
    folder = os.path.dirname(rel)
    if not folder:
        probs.append(f"code producer {rel!r} is in the project root; put it in its own folder (its folder tree is hashed)")
    files = [os.path.normpath(rel)]
    if folder:
        files += _folder_files(root, folder)
    for h in helpers or []:
        if not (isinstance(h, str) and safe_rel(root, h) and os.path.isfile(safe_rel(root, h))):
            probs.append(f"declared helper {h!r} not found")
        else:
            files.append(os.path.normpath(h))
    for d in helper_roots or []:
        if not (isinstance(d, str) and d.strip("./") and safe_rel(root, d) and os.path.isdir(safe_rel(root, d))):
            probs.append(f"declared helper root {d!r} is not a folder of the project")
        else:
            files += _folder_files(root, d)
    if reads is not None and not isinstance(reads, list):
        probs.append("producer.reads must be a list of project files or folders")
        reads = None
    files += _read_files(root, reads, probs)
    files = sorted(dict.fromkeys(files))
    # rc11 (review recheck v10, M6): outside_references and computed_paths are advisory hints only (closure_warnings);
    # what the producer really reads is found by running it under file tracing (traced_closure).
    if probs:
        return None, files, "; ".join(dict.fromkeys(probs))
    import hashlib
    lines = "\n".join(f"{f}  {sha256_file(safe_rel(root, f))}" for f in files)
    return hashlib.sha256(lines.encode("utf-8")).hexdigest(), files, None


def closure_warnings(root, rel, helpers=None, hashed=()):
    """rc8: warnings only. The literal source()/import calls of the producer and its declared helpers are followed; a
    named file that does not exist is reported so the role can declare what it loads. rc9: a named file outside the hashed
    set is a refusal (outside_references), not a warning. rc10 (review recheck v09, M6): a computed load or read is a
    refusal unless producer.reads is declared (computed_paths); only missing files remain warnings."""
    hashed, out, seen, todo = set(hashed), [], set(), [rel] + [h for h in helpers or [] if isinstance(h, str)]
    while todo:
        f = todo.pop(0)
        if f in seen:
            continue
        seen.add(f)
        full = safe_rel(root, f)
        if not (full and os.path.isfile(full)):
            continue
        with open(full, encoding="utf-8", errors="replace") as fh:
            text_ = fh.read()
        ext = os.path.splitext(f)[1].lower()
        d, pr = (_r_deps(root, f, text_) if ext in (".r", ".rmd") else _py_deps(root, f, text_) if ext == ".py"
                 else ([], []))
        out += [why for kind, why in pr if kind != COMPUTED]
        out += [f"advisory: {why} (the gate traces what it really loads)" for kind, why in pr if kind == COMPUTED]
        todo += [x for x in d if x in hashed]
    # rc11 (review recheck v10, M6): the rc9/rc10 static refusals are advisory hints; tracing decides
    out += [f"advisory: {w}" for w in outside_references(root, rel, helpers, hashed)]
    return list(dict.fromkeys(out))


# rc11 (review recheck v10, M6): runtime tracing. The gate runs the producer on each fixture run under strace
# (gates.producer_trace) and hashes every project file it opened for reading, together with the static files of
# producer_closure. A read outside the producer's folder tree, helper_roots, fixtures/, data/, producer.helpers and
# producer.reads is refused. Tracing unavailable at gate time: refused.
TRACE_FREE_DIRS = ("fixtures/", "data/")


def _read_allowed(rel, producer, helpers, helper_roots, reads):
    folder = os.path.dirname(producer)
    under = lambda d: bool(d) and (rel == d.rstrip("/") or rel.startswith(d.rstrip("/") + "/"))
    norm = lambda q: os.path.normpath(q).replace(os.sep, "/") if isinstance(q, str) else ""
    return (rel == norm(producer) or under(folder) or rel.startswith(TRACE_FREE_DIRS)
            or rel in {norm(h) for h in helpers or []}
            or any(under(norm(d)) for d in helper_roots or []) or any(under(norm(r)) for r in reads or []))


def traced_hash(root, files):
    import hashlib
    lines = "\n".join(f"{f}  {sha256_file(safe_rel(root, f))}" for f in sorted(dict.fromkeys(files)))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def traced_closure(root, rel, tables, helpers=None, helper_roots=None, reads=None):
    """rc11: run the producer on one fixture run's tables ({name: project-relative CSV path}) under file tracing.
    Returns a dict: sha (the producer_sha256 to record: static files plus traced reads), files (the hashed files), reads
    (traced project reads), outside (reads outside the allowed places), output (CSV text the producer wrote), problem
    (static or tracing problem), failed (non-zero exit, with stderr)."""
    from gates import producer_trace as PT
    out = {"sha": None, "files": [], "reads": [], "outside": [], "output": None, "problem": None, "failed": None,
}
    _s, files, prob = producer_closure(root, rel, helpers, helper_roots, reads)
    if prob:
        out["problem"] = prob
        return out
    r = PT.run_traced(root, rel, tables)
    if r["problem"]:
        out["problem"] = r["problem"]
        return out
    out["reads"] = r["reads"]
    out["outside"] = [f for f in r["reads"] if not _read_allowed(f, rel, helpers, helper_roots, reads)]
    out["files"] = sorted(dict.fromkeys(files + r["reads"]))
    out["sha"] = traced_hash(root, out["files"])
    out["output"] = r["output"]
    if r["exit"] != 0:
        out["failed"] = f"exit {r['exit']}: {r['stderr']}"
    return out


def main(argv=None):
    """python3 -m gates.check_contract closure <root> <producer> [helper ...] [--helper-root DIR ...] [--reads PATH ...]:
    the static hashed files and any warnings (rc8; rc10: --reads as producer.reads).
    rc11: python3 -m gates.check_contract trace-run <root> <producer> [helper ...] --table NAME=fixtures/x.csv ...
    [--helper-root DIR ...] [--reads PATH ...] [--out OUTPUT.csv]: runs the producer under file tracing and prints the
    producer_sha256 to record for that run (the static files plus every project file it read)."""
    import sys
    a = list(sys.argv[1:] if argv is None else argv)
    roots, reads, tabs, outp = [], [], [], []
    for opt, acc in (("--helper-root", roots), ("--reads", reads), ("--table", tabs), ("--out", outp)):
        while opt in a:
            i = a.index(opt)
            if i + 1 >= len(a):
                a = []
                break
            acc.append(a[i + 1])
            a = a[:i] + a[i + 2:]
    if len(a) >= 3 and a[0] == "trace-run":
        # rc11 (review recheck v10, M6): run the producer on one fixture run's tables under file tracing; print the
        # producer_sha256 to record (static files plus traced reads) and write the output CSV to --out.
        tables = dict(t.split("=", 1) for t in tabs if "=" in t)
        tr = traced_closure(a[1], a[2], tables, a[3:], roots, reads or None)
        if tr["problem"]:
            print(f"REFUSED: {tr['problem']}")
            return 1
        if tr["failed"]:
            print(f"FAILED: {tr['failed']}")
            return 1
        if tr["outside"]:
            print(f"REFUSED: read outside the allowed places, declare in --reads: {tr['outside']}")
            return 1
        if outp and tr["output"] is not None:
            with open(outp[-1], "w", encoding="utf-8", newline="") as fh:
                fh.write(tr["output"])
        print(tr["sha"])
        for f in tr["files"]:
            print(f"  {f}")
        for w in closure_warnings(a[1], a[2], a[3:], tr["files"]):
            print(f"HINT: {w}")
        # rc12 (review recheck v11, M6): the gate refuses these unless another fixture run reads them or they are declared
        code = [f for f in tr["reads"] if f.lower().endswith((".r", ".rmd", ".py"))]
        for w in unseen_literal_paths(a[1], a[2], a[3:], code, tr["files"], reads):
            print(f"UNSEEN (refused at G3 unless another run reads it): {w}")
        return 0
    if len(a) < 3 or a[0] != "closure":
        print("usage: python3 -m gates.check_contract closure <root> <producer> [helper ...] [--helper-root DIR ...] "
              "[--reads PATH ...]")
        return 2
    sha, files, prob = producer_closure(a[1], a[2], a[3:], roots, reads or None)
    if prob:
        print(f"UNRESOLVED: {prob}")
        return 1
    print(sha)
    for f in files:
        print(f"  {f}")
    for w in closure_warnings(a[1], a[2], a[3:], files):
        print(f"WARNING: {w}")
    return 0



def code_result_problem(root, x, full, p, helper_roots=None, flags=None):
    if _order_problem(x):
        return _order_problem(x)
    runs = x.get("fixture_outputs")
    if not (isinstance(runs, list) and runs):
        return (f"{p}: no fixture_outputs (a code producer is verified by its recorded result on synthetic fixtures: "
                f"[{{tables, output, expected, producer_sha256}}])")
    agg = x.get("aggregate") is True
    if agg and x.get("kind") == "stop":
        return f"{p}: a stop cannot be an aggregate producer"
    prod = x.get("producer") if isinstance(x.get("producer"), dict) else {}
    cur, files, dprob = producer_closure(root, p, prod.get("helpers"), helper_roots, prod.get("reads"))
    if dprob:
        return f"{p}: the producer's hashed files cannot be formed ({dprob}); the recorded fixture outputs cannot be trusted"
    cols = [c for c in x.get("columns") or [] if isinstance(c, str)]
    fired, empty_in, results = [], [], []
    seen_all, code_seen = set(files), []
    run_tables = set()                                   # rc16: every run's typed tables
    run_table_names = set()                              # rc17: the names the runs give them (GATE_TABLE_<name>)
    for i, run in enumerate(runs):
        run = run if isinstance(run, dict) else {}
        lab = f"{p} fixture output {i + 1}"
        # rc11 (review recheck v10, M6): the gate runs the producer on this run's tables under file tracing; the hash
        # covers the static files and every project file it opened for reading, re-hashed now.
        tabs_ = run.get("tables") if isinstance(run.get("tables"), dict) else {}
        tpaths, loaded_ = {}, {}
        for name, ref in tabs_.items():
            tb, prob = _fixture_table(root, ref)
            if prob or tb is None:
                return f"{lab}: table {name}: {prob or 'not readable'}"
            tpaths[name] = ref["path"]
            loaded_[name] = tb
        # rc13 (review recheck v12, M6): explicit types: every column of the run's input tables is declared
        nc, tc, dprob = declared_columns(x, run)
        _typ, tprob = (None, dprob) if dprob else SP.column_typing(loaded_, nc, tc)
        if tprob:
            return f"{lab}: {tprob}"
        run_tables |= {os.path.normpath(v).replace(os.sep, '/') for v in tpaths.values() if isinstance(v, str)}
        run_table_names |= set(tpaths)
        tr = traced_closure(root, p, tpaths, prod.get("helpers"), helper_roots, prod.get("reads"))
        if tr["problem"]:
            return f"{lab}: {tr['problem']}"
        if tr["outside"]:
            return (f"{lab}: the producer read {tr['outside']} outside its folder, helper_roots, fixtures/ and data/; "
                    f"declare them in producer.reads (or producer.helpers)")
        # rc14 (review recheck v13, M6): every data table the producer read (traced) is one of the run's declared,
        # typed tables. rc15 (review recheck v14, M6 A6/A7): in any format, and the repair can be followed: a run table
        # is a CSV under fixtures/, so a table in another format is converted first
        untyped, configs = untyped_reads(tr["reads"], tpaths.values(), prod.get("helpers"), prod.get("reads"))
        if untyped:
            return (f"{lab}: the producer read {untyped} directly, but only the run's tables are typed inputs (CSV files "
                    f"under fixtures/ with every column declared): convert each to a CSV under fixtures/ if it is not "
                    f"one, add it to the run's tables (read it through GATE_TABLE_<name>) and declare its columns in "
                    f"numeric_columns or text_columns")
        if configs:
            return (f"{lab}: the producer read {configs} without declaring them: if a file holds settings (not rows of "
                    f"data), declare it in producer.reads (hashed); if it holds rows, convert it to a CSV under fixtures/, "
                    f"add it to the run's tables (read it through GATE_TABLE_<name>) and declare its columns")
        if run.get("producer_sha256") != tr["sha"]:
            return (f"{lab}: stale (producer_sha256 is not the current hash {tr['sha'][:12]} of the producer, its folder's "
                    f"files, declared helpers, helper roots, reads and the files it read when traced: "
                    f"{len(tr['files'])} file(s): {tr['files'][:6]}; rerun it with `trace-run` and record the new hash)")
        if tr["failed"]:
            return f"{lab}: the producer failed when the gate ran it on the run's tables ({tr['failed']})"
        seen_all |= set(tr["files"])
        code_seen += [f for f in tr["reads"] if f.lower().endswith((".r", ".rmd", ".py"))]
        out, prob = _fixture_table(root, run.get("output"))
        if prob or out is None:
            return f"{lab}: output {prob or 'not readable'}"
        g = _csv_text(tr["output"])
        # rc12 (review recheck v11, M6): the gate's run must reproduce the recorded output exactly, cell for cell as text ("1.50" is not "1.5")
        if g is None or g[0] != out[0] or _comparison_rows((tuple(_exact_str(r.get(c)) for c in g[0]) for r in g[1]), x) != \
                _comparison_rows((tuple(_exact_str(r.get(c)) for c in out[0]) for r in out[1]), x):
            return (f"{lab}: the producer's output when the gate ran it differs from the recorded output (compared "
                    f"exactly as text; rerun it with `trace-run` and record the output)")
        exp, prob = _fixture_table(root, run.get("expected"))
        if prob or exp is None:
            return f"{lab}: expected result {prob or 'not readable'}"
        if out[0] != exp[0]:
            return f"{lab}: output columns {out[0]} != expected {exp[0]}"
        miss = [c for c in cols if c not in out[0]]
        if miss:
            return f"{lab}: output lacks the declared columns {miss}"
        # rc13 (review recheck v12, M6): every output column declared text (exact) or numeric (by value)
        tout, tprob = output_types(x, out[0])
        if tprob:
            return f"{lab}: {tprob}"
        got = _comparison_rows((tuple(_cell_key(r.get(c), c in tout) for c in out[0]) for r in out[1]), x)
        want = _comparison_rows((tuple(_cell_key(r.get(c), c in tout) for c in exp[0]) for r in exp[1]), x)
        if got != want:
            return (f"{lab}: output ({len(got)} row(s)) differs from the expected result ({len(want)} row(s))"
                    + (f"; text_output_columns {sorted(tout)} are compared exactly as text" if tout else ""))
        tabs = run.get("tables") if isinstance(run.get("tables"), dict) else {}
        loaded = {}
        for name, ref in tabs.items():
            tb, prob = _fixture_table(root, ref)
            if prob or tb is None:
                return f"{lab}: table {name}: {prob or 'not readable'}"
            loaded[name] = tb
        fired.append(bool(out[1]))
        empty_in.append(bool(loaded) and all(not t[1] for t in loaded.values()))
        results.append(got)
        if x.get("kind") == "stop":
            w = x.get("when") if isinstance(x.get("when"), dict) else {}
            col = w.get("column")
            hit = [t for t in loaded.values() if col in t[0]]
            if not hit:
                return f"{lab}: a stop's run names its input tables, and the when column {col!r} is in none of them"
            by_when = any(_match(r.get(col), w.get("op"), w.get("value")) for t in hit for r in t[1])
            if by_when != bool(out[1]):
                return (f"{lab}: the stop's condition `when` {'holds' if by_when else 'does not hold'} but the output "
                        f"{'has rows' if out[1] else 'has none'} (when is not the producer's behaviour)")
    # rc12 (review recheck v11, M6): a literal project path in the producer, its helpers or the code it loaded that no traced run opened
    unseen = unseen_literal_paths(root, p, prod.get("helpers"), code_seen, seen_all, prod.get("reads"), run_tables,
                                  run_table_names, flags)
    if unseen:
        return f"{p}: {unseen[0]}" + (f" (and {len(unseen) - 1} more)" if len(unseen) > 1 else "")
    if agg:
        zero = [results[i] for i, e in enumerate(empty_in) if e]
        rest = [results[i] for i, e in enumerate(empty_in) if not e]
        if not zero or not rest:
            return f"{p}: an aggregate producer needs a run on empty fixture tables and a run on non-empty tables"
        if all(f == z for f in rest for z in zero):
            return f"{p}: an aggregate producer gives the same result on empty and non-empty fixtures (it reacts to nothing)"
        return None
    if not (any(fired) and not all(fired)):
        return f"{p}: fixture_outputs must include a run whose output has rows and one whose output has none"
    return None


NAME_LIKE = re.compile(r"name", re.I)


def _negative_by_content(root, cat, f, stops):
    """True when the named fixture really holds the negative case (rc2 review M6)."""
    tb = _csv(root, f.get("input"))
    if tb is None:
        return False
    header, rows = tb
    if cat == "null_empty_spaces_names":
        return any(NAME_LIKE.search(h) and any((r.get(h) or "").strip() == "" for r in rows) for h in header)
    if cat == "case_edge_space_near_miss":
        for h in header:
            vals = {(r.get(h) or "") for r in rows}
            norm = {}
            for v in vals:
                norm.setdefault(v.strip().casefold(), set()).add(v)
            if any(len(s) > 1 for s in norm.values()):
                return True
        return False
    if cat == "lost_or_duplicated_rows":
        keys = [k for k in f.get("keys") or [] if isinstance(k, str)]
        if not keys or any(k not in header for k in keys):
            return False
        seen = [tuple(r.get(k) for k in keys) for r in rows]
        return len(seen) != len(set(seen))
    if cat == "class_counts":
        wa = _csv(root, f.get("worked_answer"))
        keys = set(f.get("keys") or [])
        return bool(wa) and any(len({(r.get(h) or "") for r in wa[1]}) >= 2 and
                                len({(r.get(h) or "") for r in wa[1]}) < len(wa[1]) for h in wa[0] if h not in keys)
    if cat == "stop_rule_scope":
        return bool(stops) and all((s.get("when") or {}).get("column") in header for s in stops)
    return False


def _na_problem(root, cat, na, fx, stops):
    if cat == "lost_or_duplicated_rows":
        return "lost or duplicated rows can always arise; a fixture is required"
    if cat == "stop_rule_scope":
        return None if not stops and isinstance(na, (dict, str)) else "the contract has stop rules; a fixture is required"
    if not (isinstance(na, dict) and _t(na.get("reason")) and isinstance(na.get("absent_columns"), list)
            and na["absent_columns"] and all(_t(c) for c in na["absent_columns"])):
        return "not_applicable must be {reason, absent_columns [..]}"
    present = _all_columns(root, fx)
    there = [c for c in na["absent_columns"] if c in present]
    if there:
        return f"declared absent but present: {there}"
    if cat in ("null_empty_spaces_names", "case_edge_space_near_miss"):
        named = sorted(c for c in present if NAME_LIKE.search(c))
        if named:
            return f"name-like column(s) exist: {named}"
    return None


FLAG_PREFIX = "Flag (Risk Reviewer must clear): "


def flag_id(cid, flag, basis=""):
    """rc22: a stable id for one flag of one check: FL-<check id>-<first 10 hex of sha256 of the flag text>.
    rc23 (owner ruling of 2026-12-01, 09:59 CT, review recheck v22 gap 8): the hash also covers basis, the producer's
    content hash and its fixture references (flag_basis), so a clearance does not survive an edit of the producer, its
    helpers or its fixtures: the edited script gets a new id the Risk Reviewer must clear again."""
    import hashlib
    return f"FL-{cid}-{hashlib.sha256((flag + chr(10) + basis).encode('utf-8')).hexdigest()[:10]}"


def flag_basis(root, x, p, hroots):
    """rc23: what a flag id is tied to: the producer_sha256 the producer would record (the closure hash for a code
    producer, the file hash for a SQL file) and each fixture file named by fixture_runs or fixture_outputs (path and hash), plus their declarations."""
    import json
    parts = []
    if p and safe_rel(root, p) and os.path.isfile(os.path.join(root, p)):
        if os.path.splitext(p)[1].lower() in CODE_EXT:
            pr_ = x.get("producer") if isinstance(x.get("producer"), dict) else {}
            parts.append(str(producer_closure(root, p, pr_.get("helpers"), hroots, pr_.get("reads"))[0]))
        else:
            parts.append(str(sha256_file(os.path.join(root, p))))
    for declaration in ("fixture_runs", "fixture_outputs"):
        if declaration == "fixture_outputs" and declaration not in x:
            continue
        runs = x.get(declaration)
        for run in runs if isinstance(runs, list) else []:
            refs = (list((run.get("tables") or {}).values()) +
                    [run.get("expected"), run.get("output")]) if isinstance(run, dict) else []
            for rf in refs:
                rp = rf.get("path") if isinstance(rf, dict) else None
                if isinstance(rp, str) and safe_rel(root, rp) and os.path.isfile(os.path.join(root, rp)):
                    parts.append(f"{rp}={sha256_file(os.path.join(root, rp))}")
        parts.append(json.dumps(runs, sort_keys=True, default=str))
    # A changed ordering requirement also changes what the reviewer cleared.
    if x.get("ordered_output") is True:
        parts.append("ordered_output=true")
    return chr(10).join(parts)


def contract_checks(g, d):
    root = g.root
    c = g.load(CONTRACT, "Check contract")
    if c is None:
        return
    checks = c.get("checks") if isinstance(c.get("checks"), list) else []
    fx = {f.get("id"): f for f in d.get("fixtures", []) if isinstance(f, dict)} if isinstance(d.get("fixtures"), list) else {}
    for f in fx.values():
        for k in ("input", "worked_answer"):
            if isinstance(f.get(k), dict) and text(f[k].get("path")) and safe_rel(root, f[k]["path"]):
                g.use(f[k]["path"])
    tables = SP.schema_from_feasibility(root)
    g.use(SP.FEASIBILITY)
    incomplete, noprod, scope_bad, overbroad, warns = [], [], [], [], []
    # rc8 (review recheck v07, M6): project helper roots, hashed into every code producer's producer_sha256
    hroots = c.get("helper_roots", [])
    if not (isinstance(hroots, list) and all(isinstance(d, str) for d in hroots)):
        noprod.append("helper_roots must be a list of project folders")
        hroots = []
    produced = set()
    for x in checks:
        x = x if isinstance(x, dict) else {}
        cid = x.get("id")
        miss = [k for k in FIELDS if k not in x or x.get(k) in (None, "", [], {})]
        if _order_problem(x):
            incomplete.append(f"{cid}: {_order_problem(x)}")
        if miss or not all(_t(x.get(k)) for k in ("id", "rule", "consumer", "stage", "failing_example")) \
                or not (isinstance(x.get("columns"), list) and all(_t(v) for v in x["columns"])) or x.get("kind") not in ("check", "stop"):
            incomplete.append(f"{cid}: {miss or 'malformed'}")
        xflags = []
        prob, p = _producer_problem(root, x, tables, hroots, xflags)
        if prob:
            noprod.append(f"{cid}: {prob}")
        else:
            # rc22 (owner ruling: REFUSE and FLAG): each flag of a passing producer is a named, passing line of the gate
            # record; the stage cannot close until the Risk Reviewer clears it (gates/close.py)
            basis = flag_basis(root, x, p, hroots) if xflags else ""
            for fl in xflags:
                g.add(f"{FLAG_PREFIX}{flag_id(cid, fl, basis)}", True, f"{cid}: {fl}")
        if p and os.path.splitext(p)[1].lower() in CODE_EXT and not prob:
            pr_ = x.get("producer") if isinstance(x.get("producer"), dict) else {}
            _s, hashed, _q = producer_closure(root, p, pr_.get("helpers"), hroots, pr_.get("reads"))
            warns += [f"{cid}: {w}" for w in closure_warnings(root, p, pr_.get("helpers"), hashed)]
        if p:
            g.use(p)
            produced.add(p)
        for run in x.get("fixture_runs") if isinstance(x.get("fixture_runs"), list) else []:
            refs = list(((run or {}).get("tables") or {}).values()) + [(run or {}).get("expected")] if isinstance(run, dict) else []
            for rf in refs:
                rp = rf.get("path") if isinstance(rf, dict) else None
                if text(rp) and rp.startswith(FIXTURE_DIR) and safe_rel(root, rp):
                    g.use(rp)
        if x.get("scope") not in SCOPES:
            scope_bad.append(f"{cid}: scope {x.get('scope')!r}")
        if x.get("kind") == "stop":
            reach, rprob = stop_reach(root, x, fx)
            if rprob:
                overbroad.append(f"{cid}: {rprob}")
            else:
                # rc3 review M6: the reach is computed whatever the declared scope (no scope:"snapshot" bypass); a fixture
                # models the snapshot, so a stop that would fire on a completing fixture is overbroad on the snapshot too.
                hits = x.get("hits_fixtures")
                bad = [h for h in reach if _expected_complete(fx[h])]
                if not isinstance(hits, list) or sorted(hits) != sorted(reach):
                    overbroad.append(f"{cid}: hits_fixtures {hits!r} differs from the computed reach {reach}")
                if bad:
                    overbroad.append(f"{cid}: fires on {bad} (expected to complete)")
    man, merr = load_json_strict(os.path.join(root, MANIFEST))
    uncovered = []
    if isinstance(man, dict) and isinstance(man.get("gates"), list):
        g.use(MANIFEST)
        for gt in man["gates"]:
            sp = ((gt or {}).get("sql") or {}).get("path") if isinstance(gt, dict) else None
            if sp not in produced:
                uncovered.append((gt or {}).get("id") if isinstance(gt, dict) else gt)
    g.add("Check contract: every check states rule, producer, columns, consumer, stage, scope and a failing example",
          bool(checks) and not incomplete, f"{len(checks)} checks" + (f"; incomplete: {incomplete[:5]}" if incomplete else ""))
    g.add("Check contract: every producer exists", bool(checks) and not noprod and not uncovered,
          "; ".join(filter(None, [f"producer problems: {noprod[:5]}" if noprod else "",
                                  f"source gates with no contract check: {uncovered}" if uncovered else ""]))
          or "every producer exists, produces its declared columns (SQL: and its expected result on synthetic fixtures), and every source gate is covered")
    if warns:
        # rc8: missing or computed loads only warn; rc9: a literal load or path outside the hashed files is refused
        # (outside_references, through producer_closure)
        g.add("Check contract: code producer loads outside the hashed files (warning only)", True, "; ".join(warns[:8]))
    g.add("Check contract: every scope stated", bool(checks) and not scope_bad, f"{scope_bad[:5]}" if scope_bad else f"scopes in {SCOPES}")
    g.add("Check contract: no stop rule reaches a fixture expected to complete", bool(checks) and not overbroad,
          f"overbroad stop: {overbroad[:5]}" if overbroad else "stop reach computed on the fixture inputs")
    # FIX_PLAN_v01 item 7: fixture-only negatives, one per required category, verified by content (rc2 review M6).
    stops = [x for x in checks if isinstance(x, dict) and x.get("kind") == "stop"]
    neg = c.get("negatives") if isinstance(c.get("negatives"), list) else []
    covered, why = {}, []
    for n in neg:
        n = n if isinstance(n, dict) else {}
        cat = n.get("category")
        if cat not in NEGATIVES:
            continue
        if "fixture" in n:
            f = fx.get(n.get("fixture"))
            if f is not None and _negative_by_content(root, cat, f, stops):
                covered[cat] = True
            else:
                why.append(f"{cat}: fixture {n.get('fixture')!r} does not hold the case")
        elif "not_applicable" in n:
            prob = _na_problem(root, cat, n.get("not_applicable"), fx, stops)
            if prob is None:
                covered[cat] = True
            else:
                why.append(f"{cat}: {prob}")
    miss = [k for k in NEGATIVES if k not in covered]
    g.add("Check contract: fixture-only negatives cover every required category", not miss,
          (f"missing (a fixture holding the case, or a valid not_applicable): {miss}" + (f"; {why[:5]}" if why else ""))
          if miss else f"categories {list(NEGATIVES)} verified")


if __name__ == "__main__":
    raise SystemExit(main())
