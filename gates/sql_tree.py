"""rc12 (review recheck v11, SQL): an expression tree for the type check of SQL producers.

The rc11 checks read the query token by token and missed forms they had no pattern for: a column in brackets, a column
renamed by a CTE column list. rc12 parses the query into a tree (SQLite SELECT grammar: WITH / RECURSIVE, compound
selects, VALUES, joins, subqueries, CASE, CAST, COLLATE, window functions, row values) and resolves every column name to
its origin (a fixture table column) through CTE column lists, subquery and select-list aliases and outer scopes. Wrappers
that pass a value through unchanged (brackets, unary +, COLLATE, CASE results, COALESCE-like functions, CAST AS TEXT,
MIN/MAX, scalar subqueries, LAG/LEAD-like window functions) keep the origin, so a check sees the column whatever is
written around it. A name whose origin cannot be resolved, or a query the parser cannot read, is refused (fail closed).

analyze(sql, tables, declared, typing) returns {"problems": [...], "text_uses": [...], "literals": [(start, end), ...]}:
  problems   - the query cannot be read or a column's origin cannot be resolved (refuse);
  text_uses  - (origin "table.column", why) for each declared text column used as a number;
  literals   - spans of quoted plain numbers compared or combined with an undeclared column (the numeric probe
               reads them as numbers).
Standard library only."""
from __future__ import annotations

import re

_TOK = re.compile(r"""\s+|(?P<s>'(?:[^']|'')*')|(?P<q>"(?:[^"]|"")*"|`(?:[^`]|``)*`|\[[^\]]*\])"""
                  r"""|(?P<b>[xX]'[0-9A-Fa-f]*')"""
                  r"""|(?P<n>0[xX][0-9A-Fa-f]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)"""
                  r"""|(?P<p>\?\d*|[:@$][A-Za-z_][A-Za-z0-9_]*)"""
                  r"""|(?P<i>[A-Za-z_][A-Za-z0-9_$]*)"""
                  r"""|(?P<o>->>|->|<=|>=|<>|!=|==|\|\||<<|>>|[-+*/%<>=(),.;&|~])""", re.S)

NUM_TEXT = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?\Z")   # rc23: 1e3 reads as 1000

# value-passing functions: the result is one of the arguments, unchanged (origins flow through)
FLOW_ALL = {"coalesce", "ifnull", "min", "max", "nullif_first", "first_value", "last_value", "any_value"}
FLOW_FIRST = {"nullif", "likely", "unlikely", "likelihood", "lag", "lead", "nth_value"}
FLOW_IIF_TAIL = {"iif", "if"}
# functions whose arguments are used as numbers (MIN/MAX are not here: lexical order is correct for text)
NUMERIC_FUNCS = {"sum", "avg", "total", "abs", "round", "ceil", "ceiling", "floor", "trunc", "sqrt", "pow", "power", "exp",
                 "ln", "log", "log2", "log10", "mod", "sign", "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sinh",
                 "cosh", "tanh", "asinh", "acosh", "atanh", "degrees", "radians", "zeroblob", "randomblob", "median",
                 "stdev", "variance", "percentile", "percentile_cont", "percentile_disc", "ntile"}
FORMAT_FUNCS = {"printf", "format"}
NUMERIC_TYPES = ("INT", "REAL", "FLOA", "DOUB", "NUM", "DEC", "BOOL")
# rc15 (review recheck v14, SQL): the origin of a computed number (a number literal, arithmetic, negation, a numeric
# function or a CAST to a number). It flows with the value through CTEs, subqueries and compound branches, so a text
# column ordered against such a column is still a numeric use. It is never a fixture column and has no affinity.
NUMX = ("#", "computed number")


def _unwrap(e):
    """rc15: the expression inside redundant brackets ((x)) and COLLATE wrappers."""
    while e.get("k") == "wrap" and e.get("why") in ("brackets", "collate"):
        e = e["e"]
    return e
def _strip_brackets(e):
    """rc20: the expression inside redundant brackets only (a COLLATE wrapper is kept: it changes the value's
    comparisons)"""
    while e.get("k") == "wrap" and e.get("why") == "brackets":
        e = e["e"]
    return e




STRFTIME_NUM = re.compile(r"(?:%[YmdHMSjWwsJ])+\Z|%f\Z")


def _numeric_strftime(e):
    """rc23 (review recheck v22, B1 / F4c): strftime() with a format of numeric fields only (%Y, %m, %d, %H, %M, %S, %j,
    %W, %w, %s, %J, or %f alone) returns digits or NULL, never other text: casting it to a number, or using it as one,
    gives the number it shows (CAST(strftime('%Y', start_date) AS INTEGER) is the year)."""
    u = _unwrap(e) if isinstance(e, dict) else None
    return bool(u and u.get("k") == "func" and u.get("name") == "strftime" and u.get("args")
                and _unwrap(u["args"][0]).get("k") == "lit" and _unwrap(u["args"][0]).get("typ") == "str"
                and STRFTIME_NUM.match(_unwrap(u["args"][0]).get("text", "")))


def _has_nonnum_text(e):
    """rc22: a quoted literal in e that does not read as a number ('amount', not '5')."""
    if not isinstance(e, dict):
        return False
    if _numeric_strftime(e):                      # rc23: its literal date argument is not its value
        return False
    if e.get("k") == "lit":
        return e.get("typ") == "str" and not NUM_TEXT.match(e.get("text", ""))
    return any(_has_nonnum_text(c) for c in _children(e))


def _numeric_text_only(e):
    """rc22: every value position of e is a numeric-looking text literal ('5', '2.5') or a number / NULL: SQLite reads
    the number it shows, so a CAST or aggregate of it is flagged, not refused (a quoted name such as 'amount' is 0)."""
    u = _unwrap(e)
    if _numeric_strftime(u):                      # rc23
        return True
    if u["k"] == "lit":
        return u["typ"] in ("num", "kw") or (u["typ"] == "str" and bool(NUM_TEXT.match(u["text"])))
    if u["k"] == "case":
        vals = [t for _c, t in u["whens"]] + ([u["else"]] if u["else"] is not None else [])
        return all(_numeric_text_only(v) for v in vals)
    if u["k"] == "func" and u["name"] in ("iif", "coalesce", "ifnull", "nullif", "min", "max"):
        args = u["args"][1:] if u["name"] == "iif" else (u["args"][:1] if u["name"] == "nullif" else u["args"])
        return all(_numeric_text_only(a) for a in args)
    return False

def _hoist_collate(n):
    """rc21 (applied-repair test of the A6 message): SQLite carries an explicit COLLATE out through operators (arithmetic,
    ||, unary, CAST, brackets; the left operand first), so code || id COLLATE NOCASE compares the whole concatenation
    without case. The collation is moved to the outermost such expression, so the refusal names the value it governs
    (lower(code || id), not lower(id)). Comparisons, functions and CASE stop it."""
    if n["k"] == "concat":
        slots = [(n["args"], i) for i in range(len(n["args"]))]
    elif n["k"] == "arith":
        slots = [(n, "l"), (n, "r")]
    else:
        slots = [(n, "e")]
    for holder, key in slots:
        o = holder[key]
        if o.get("k") == "wrap" and o.get("why") == "collate":
            holder[key] = o["e"]
            return {"k": "wrap", "why": "collate", "coll": o["coll"], "e": n}
    return n

def _is_agg_node(x):
    """rc21 (review recheck v20, A1): an aggregate or window call (whose value comes from the rows); a scalar min()/max()
    with two or more arguments is an ordinary function, not an aggregate."""
    if not isinstance(x, dict) or x.get("k") != "func":
        return False
    if x.get("over") is not None:
        return True
    return x.get("name") in AGG_FUNCS and not (x.get("name") in ("min", "max") and len(x.get("args") or []) != 1)


def _children(x):
    todo, out = list(x.values()), []
    while todo:
        v = todo.pop()
        if isinstance(v, dict):
            out.append(v)
        elif isinstance(v, (list, tuple)):
            todo.extend(v)
    return out


def _value_names_a_column(e):
    """rc21 (review recheck v20, A1): whether the VALUE of an expression comes from a column. Only value positions count:
    the THEN / ELSE branches of a CASE (not its conditions or base), the result arguments of iif(), the first argument of
    nullif(); a column read only in a condition does not make a literal branch a column value."""
    if not isinstance(e, dict):
        return False
    k = e.get("k")
    if k in ("col", "origin"):
        return True
    if _is_agg_node(e):
        return True
    if k == "case":
        return any(_value_names_a_column(t) for _c, t in e["whens"]) or _value_names_a_column(e.get("else"))
    if k == "func" and e.get("name") == "iif":
        return any(_value_names_a_column(a) for a in e["args"][1:])
    if k == "func" and e.get("name") == "nullif":
        return bool(e["args"]) and _value_names_a_column(e["args"][0])
    if k == "subq":
        return _names_a_column(e["sel"])
    if k == "exists":
        return True
    return any(_value_names_a_column(c) for c in _children(e))


def _select_names(sel):
    """the table names and aliases a subquery's own FROM clauses introduce (nested ones included)"""
    out, stack = set(), [sel]
    while stack:
        x = stack.pop()
        if not isinstance(x, dict):
            continue
        if x.get("k") in ("table", "subsrc", "nested"):
            # an aliased source is known inside only by its alias (FROM o p: o.x then means the outer o)
            nm = x.get("alias") if isinstance(x.get("alias"), str) and x.get("alias") else x.get("name")
            if isinstance(nm, str):
                out.add(nm.lower())
        if x.get("k") == "select":
            for c in x.get("ctes") or []:
                nm = c.get("name") if isinstance(c, dict) else None
                if isinstance(nm, str):
                    out.add(nm.lower())
        stack.extend(_children(x))
    return out


def _correlated(sel):
    """rc21 (review recheck v20, A5): whether a subquery refers to an outer column by a qualified name; an unqualified
    name is read as the subquery's own column. rc22 (review recheck v21, N4): judged by scope: each SELECT knows only
    the names of its own FROM clause and CTEs plus those of the SELECTs around it inside the subquery, so a nested
    EXISTS (... FROM contacts c) does not hide an outer c used one level up."""
    def level_names(frm):
        out, stack = set(), [frm]
        while stack:
            x = stack.pop()
            if not isinstance(x, dict):
                if isinstance(x, (list, tuple)):
                    stack.extend(x)
                continue
            if x.get("k") == "select":
                continue                                   # a derived table's body has its own scope
            if x.get("k") in ("table", "subsrc", "nested"):
                nm = x.get("alias") if isinstance(x.get("alias"), str) and x.get("alias") else x.get("name")
                if isinstance(nm, str):
                    out.add(nm.lower())
            stack.extend(v for kk, v in x.items() if kk != "on" and isinstance(v, (dict, list, tuple)))
        return out

    def walk(x, bound):
        if isinstance(x, (list, tuple)):
            return any(walk(v, bound) for v in x)
        if not isinstance(x, dict):
            return False
        if x.get("k") == "select":
            b = bound | {c["name"].lower() for c in x.get("ctes") or [] if isinstance(c, dict) and isinstance(c.get("name"), str)}
            return any(walk(v, b) for kk, v in x.items() if kk != "k")
        if x.get("k") == "core":
            b = bound | level_names(x.get("from"))
            return any(walk(v, b) for kk, v in x.items() if kk != "k")
        if x.get("k") == "col" and x.get("q") and str(x["q"]).split(".")[-1].lower() not in bound:
            return True
        return any(walk(v, bound) for kk, v in x.items() if isinstance(v, (dict, list, tuple)))
    try:
        return walk(sel, frozenset())
    except (KeyError, TypeError, AttributeError, RecursionError):
        return True


def _row_dependent(e):
    """rc21 (review recheck v20, A5): whether an ORDER BY / GROUP BY term can differ between rows: it reads a column
    outside a subquery, is an aggregate or window call, or is a correlated subquery. An uncorrelated subquery is the
    same for every row."""
    if not isinstance(e, dict):
        return False
    k = e.get("k")
    if k in ("col", "origin") or _is_agg_node(e):
        return True
    if k in ("subq", "exists"):
        return _correlated(e["sel"])
    return any(_row_dependent(c) for c in _children(e))


def _exact(e):
    """rc21 (review recheck v20, A4): the exact SQL text of a simple operand (a literal, an unquoted column or a negated
    one), or None. Only these are written into an executable repair; _show() is for messages only."""
    import re as _re
    if not isinstance(e, dict):
        return None
    k = e.get("k")
    if k == "lit" and e.get("typ") == "str":
        return "'" + e["text"].replace("'", "''") + "'"
    if k == "lit" and e.get("typ") == "num":
        return e["text"]
    if k == "lit" and e.get("typ") == "kw" and str(e.get("text")).lower() == "null":
        return "NULL"
    if k == "col" and not e.get("quoted") and _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", e["name"]) and \
            (e.get("q") is None or _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(e["q"]))):
        return (e["q"] + "." if e.get("q") else "") + e["name"]
    if k == "neg" and e.get("op") == "-":
        x = _exact(e["e"])
        return None if x is None else "-" + x
    return None


def _exact_expr(e, limit=120):
    """rc22 (review recheck v21, N3): the exact SQL text of an expression built only from simple operands (_exact),
    brackets, ||, arithmetic, unary minus, CAST and plain function calls (no DISTINCT, FILTER, OVER or *), with every
    compound part bracketed so the text keeps its meaning; None for anything else (a window call, a CASE, a subquery) or
    text longer than limit. Only such text is written into an executable repair."""
    def r(x):
        s0 = _exact(x)
        if s0 is not None:
            return s0, True
        if not isinstance(x, dict):
            return None, False
        k = x.get("k")
        if k == "wrap" and x.get("why") in ("brackets", "unary +"):
            return r(x["e"])
        if k == "concat" and x.get("op", "||") == "||":
            parts = [r(a) for a in x["args"]]
            if any(p is None for p, _ in parts):
                return None, False
            return " || ".join(p if leaf else f"({p})" for p, leaf in parts), False
        if k == "arith":
            a, b = r(x["l"]), r(x["r"])
            if a[0] is None or b[0] is None:
                return None, False
            return f"{a[0] if a[1] else '(' + a[0] + ')'} {x['op']} {b[0] if b[1] else '(' + b[0] + ')'}", False
        if k == "neg":
            a = r(x["e"])
            return (None, False) if a[0] is None else (f"{x['op']}({a[0]})", True)
        if k == "cast":
            a = r(x["e"])
            return (None, False) if a[0] is None else (f"CAST({a[0]} AS {x['typ']})", True)
        if k == "func" and not (x.get("star") or x.get("distinct") or x.get("filter") or x.get("over")) \
                and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", x.get("name", "")):
            parts = [r(a) for a in x["args"]]
            if any(p is None for p, _ in parts):
                return None, False
            return f"{x['name']}({', '.join(p for p, _ in parts)})", True
        return None, False
    try:
        t, _leaf = r(e)
    except (KeyError, TypeError):
        return None
    return t if t is not None and len(t) <= limit else None


def _names_a_column(e):
    """rc20 (review recheck v19, N1 / N4): whether an expression refers to a column (or is an aggregate or window
    function, whose value comes from the rows). A column-free value (a literal, +1, CAST('5' AS REAL), trim('amount'),
    1 + 0) is a constant for every row."""
    stack = [e]
    while stack:
        x = stack.pop()
        if not isinstance(x, dict):
            continue
        k = x.get("k")
        if k in ("col", "origin"):
            return True
        if _is_agg_node(x):                  # rc21 (A1): a scalar max('a', 'b') is not an aggregate
            return True
        todo = list(x.values())
        while todo:
            v = todo.pop()
            if isinstance(v, dict):
                stack.append(v)
            elif isinstance(v, (list, tuple)):
                todo.extend(v)       # CASE arms are (when, then) pairs inside a list
    return False


def _is_null(e):
    u = _unwrap(e)
    return u.get("k") == "lit" and u.get("typ") == "kw" and str(u.get("text", "")).lower() == "null"


# rc13: functions whose result is a number (an operand that makes an ordering comparison numeric)
NUMBER_RESULT_FUNCS = {"count", "length", "octet_length", "instr", "unicode", "random", "julianday", "unixepoch",
                       "changes", "total_changes", "last_insert_rowid", "row_number", "rank", "dense_rank",
                       "percent_rank", "cume_dist"}
TEXT_CONVERSIONS = set("sqQwz%c")
# rc14 (review recheck v13, SQL): functions whose result is text (an operand that keeps an ordering comparison textual)
TEXT_RESULT_FUNCS = {"upper", "lower", "trim", "ltrim", "rtrim", "substr", "substring", "replace", "quote", "hex", "char",
                     "date", "time", "datetime", "strftime", "timediff", "typeof", "printf", "format", "group_concat",
                     "string_agg", "soundex", "concat", "concat_ws", "unistr", "unistr_quote", "sqlite_version"}
# rc17 (review recheck v16, SQL F1): the return-type table, an allow-list. Every SQLite scalar, aggregate, date, math and
# window function the type check knows has one entry: "text", "num", "all" (same as its arguments: the merge of all of
# them), "first" (same as its first argument), "tail" (the merge of all but the first: iif), "lag" (the merge of the
# value and the default: lag / lead), "textarg" (text, unless the first argument's type is unknown: substr of a BLOB is
# a BLOB) or "unknown". A function that is not in the table returns unknown. kind() reads only this table.
FUNC_TYPES = {}
FUNC_TYPES.update({f: "text" for f in (
    "upper", "lower", "trim", "ltrim", "rtrim", "replace", "quote", "hex", "char", "date", "time", "datetime",
    "strftime", "timediff", "typeof", "printf", "format", "group_concat", "string_agg", "soundex", "concat",
    "concat_ws", "unistr", "unistr_quote", "sqlite_version", "sqlite_source_id", "sqlite_compileoption_get")})
FUNC_TYPES.update({f: "num" for f in (
    "abs", "round", "ceil", "ceiling", "floor", "trunc", "sqrt", "pow", "power", "exp", "ln", "log", "log2", "log10",
    "mod", "sign", "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sinh", "cosh", "tanh", "asinh", "acosh",
    "atanh", "degrees", "radians", "pi", "sum", "avg", "total", "count", "length", "octet_length", "instr", "unicode",
    "random", "julianday", "unixepoch", "changes", "total_changes", "last_insert_rowid", "row_number", "rank",
    "dense_rank", "percent_rank", "cume_dist", "ntile", "median", "stdev", "variance", "percentile",
    "percentile_cont", "percentile_disc", "glob", "like", "sqlite_compileoption_used")})
FUNC_TYPES.update({f: "all" for f in ("coalesce", "ifnull", "min", "max", "any_value")})
FUNC_TYPES.update({f: "first" for f in ("nullif", "likely", "unlikely", "likelihood", "first_value", "last_value",
                                         "nth_value")})
FUNC_TYPES.update({"iif": "tail", "if": "tail", "lag": "lag", "lead": "lag", "substr": "textarg",
                   "substring": "textarg"})
FUNC_TYPES.update({f: "unknown" for f in ("zeroblob", "randomblob", "unhex", "jsonb", "jsonb_extract", "jsonb_array",
                                           "jsonb_object", "jsonb_set", "jsonb_insert", "jsonb_replace", "jsonb_remove",
                                           "jsonb_patch", "jsonb_group_array", "jsonb_group_object",
                                           "load_extension")})
# rc18 (review recheck v17, SQL N4; owner ruling 5): JSON functions typed by what SQLite returns. json(), json_object(),
# json_array(), json_type(), json_set/insert/replace/remove/patch(), json_pretty() and json_group_array/object() always
# return JSON text; json_valid(), json_array_length() and json_error_position() return a number; json_extract() returns
# an SQL value of the JSON element's type (text, integer, real or NULL), so it is "mixed" (as is the ->> operator).
# rc19 (review recheck v18; owner ruling): json_quote() is text, as SQLite returns it (rc18 kept it unknown).
FUNC_TYPES.update({f: "text" for f in ("json", "json_object", "json_array", "json_type", "json_set", "json_insert",
                                        "json_replace", "json_remove", "json_patch", "json_pretty", "json_group_array",
                                        "json_group_object", "json_quote")})
FUNC_TYPES.update({f: "num" for f in ("json_valid", "json_array_length", "json_error_position")})
FUNC_TYPES.update({"json_extract": "mixed"})
# rc18 (review recheck v17, SQL N1b; owner ruling 2): argument positions (0-based) that SQLite reads as numbers outside
# NUMERIC_FUNCS ("*" = every argument)
NUM_ARG_POS = {"substr": (1, 2), "substring": (1, 2), "nth_value": (1,), "lag": (1,), "lead": (1,), "likelihood": (1,),
               "ntile": "*", "char": "*"}
ORDER_OPS = {"<", "<=", ">", ">="}
# rc19 (review recheck v18, F2; owner ruling: shrink the language): date and time functions and where their modifiers
# start (0-based). A time-value modifier ('unixepoch', 'julianday', 'auto') and a modifier that is not a literal are
# refused.
DATE_FUNCS = {"date": 1, "time": 1, "datetime": 1, "julianday": 1, "unixepoch": 1, "strftime": 2}
TIME_VALUE_MODIFIERS = {"unixepoch", "julianday", "auto"}
# rc19 (owner ruling): aggregate functions; an aggregate over a literal (count(1), sum('amount')) is refused
AGG_FUNCS = {"sum", "avg", "total", "count", "min", "max", "group_concat", "string_agg", "median", "stdev",
             "variance", "percentile", "percentile_cont", "percentile_disc", "any_value", "json_group_array",
             "json_group_object", "jsonb_group_array", "jsonb_group_object"}
ARITH_OPS = {"+", "-", "*", "/", "%", "<<", ">>", "&", "|"}
EQ_OPS = {"=", "==", "!=", "<>", "is", "is not", "is distinct from", "is not distinct from"}
LITERAL_KW = {"null", "true", "false", "current_date", "current_time", "current_timestamp"}
TABLE_FUNCS = {"json_each": ["key", "value", "type", "atom", "id", "parent", "fullkey", "path", "json", "root"],
               "json_tree": ["key", "value", "type", "atom", "id", "parent", "fullkey", "path", "json", "root"]}
# words that end an expression or cannot be an alias without AS
_STOP = {"from", "where", "group", "having", "order", "limit", "offset", "union", "except", "intersect", "window", "on",
         "using", "join", "left", "right", "full", "inner", "cross", "natural", "outer", "as", "and", "or", "not", "then",
         "when", "else", "end", "asc", "desc", "nulls", "collate", "between", "in", "is", "like", "glob", "match",
         "regexp", "escape", "isnull", "notnull", "filter", "over", "values", "select", "with", "indexed", "returning",
         "rows", "range", "groups", "partition", "exclude", "preceding", "following", "unbounded", "current", "do",
         "case", "cast", "exists", "distinct", "all", "materialized", "recursive"}


class Unreadable(Exception):
    pass


def tokens(sql):
    """[(kind, text, start, end)]: s string, q quoted identifier (unquoted text), b blob, n number, p parameter,
    i identifier/keyword, o operator; comments dropped. Unterminated literals or stray characters: Unreadable."""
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
        if not m or m.end() == i:
            raise Unreadable(f"unexpected character {sql[i]!r} at offset {i}")
        kind = m.lastgroup
        if kind:
            t = m.group(0)
            if kind == "q":
                t = t[1:-1].replace('""', '"').replace("``", "`") if t[0] in "\"`" else t[1:-1]
            out.append((kind, t, m.start(), m.end()))
        i = m.end()
    return out


# ---------------------------------------------------------------------------------------------------------------- parser
class _P:
    def __init__(self, sql):
        self.sql = sql
        self.t = tokens(sql)
        self.k = 0

    def peek(self, d=0):
        j = self.k + d
        return self.t[j] if j < len(self.t) else ("eof", "", len(self.sql), len(self.sql))

    def w(self, d=0):
        """lower-case keyword text of an unquoted identifier/operator token, else ''."""
        tok = self.peek(d)
        return tok[1].lower() if tok[0] in ("i", "o") else ""

    def eat(self, *words):
        if self.w() in words:
            self.k += 1
            return True
        return False

    def need(self, word):
        if not self.eat(word):
            tok = self.peek()
            raise Unreadable(f"expected {word.upper()} near {tok[1]!r} (offset {tok[2]})")

    def name(self):
        tok = self.peek()
        if tok[0] in ("i", "q") or (tok[0] == "s"):
            self.k += 1
            return tok[1] if tok[0] != "s" else tok[1][1:-1].replace("''", "'")
        raise Unreadable(f"expected a name near {tok[1]!r} (offset {tok[2]})")

    # statements ---------------------------------------------------------------------------------------------------
    def statement(self):
        s = self.select()
        self.eat(";")
        if self.peek()[0] != "eof":
            tok = self.peek()
            raise Unreadable(f"unexpected {tok[1]!r} after the statement (offset {tok[2]})")
        return s

    def select(self):
        node = {"k": "select", "ctes": [], "recursive": False, "cores": [], "ops": [], "order": [], "limit": []}
        if self.eat("with"):
            node["recursive"] = self.eat("recursive")
            while True:
                nm = self.name()
                cols = None
                if self.eat("("):
                    cols = [self.name()]
                    while self.eat(","):
                        cols.append(self.name())
                    self.need(")")
                self.need("as")
                self.eat("not")
                self.eat("materialized")
                self.need("(")
                body = self.select()
                self.need(")")
                node["ctes"].append({"name": nm, "cols": cols, "body": body})
                if not self.eat(","):
                    break
        node["cores"].append(self.core())
        while self.w() in ("union", "except", "intersect"):
            op = self.w()
            self.k += 1
            if op == "union" and self.eat("all"):
                op = "union all"
            node["ops"].append(op)
            node["cores"].append(self.core())
        if self.eat("order"):
            self.need("by")
            node["order"] = self.order_terms()
        if self.eat("limit"):
            node["limit"].append(self.expr())
            if self.eat("offset") or self.eat(","):
                node["limit"].append(self.expr())
        return node

    def order_terms(self):
        out = []
        while True:
            e = self.expr()
            self.eat("asc") or self.eat("desc")
            if self.eat("nulls"):
                self.eat("first") or self.eat("last")
            out.append(e)
            if not self.eat(","):
                return out

    def core(self):
        if self.eat("values"):
            rows = []
            while True:
                self.need("(")
                row = [self.expr()]
                while self.eat(","):
                    row.append(self.expr())
                self.need(")")
                rows.append(row)
                if not self.eat(","):
                    break
            return {"k": "values", "rows": rows}
        self.need("select")
        node = {"k": "core", "cols": [], "from": None, "where": None, "group": [], "having": None, "windows": {}}
        node["distinct"] = bool(self.eat("distinct"))                 # rc19: SELECT DISTINCT deduplicates rows
        if not node["distinct"]:
            self.eat("all")
        while True:
            node["cols"].append(self.result_col())
            if not self.eat(","):
                break
        if self.eat("from"):
            node["from"] = self.join_source()
        if self.eat("where"):
            node["where"] = self.expr()
        if self.eat("group"):
            self.need("by")
            node["group"].append(self.expr())
            while self.eat(","):
                node["group"].append(self.expr())
        if self.eat("having"):
            node["having"] = self.expr()
        if self.eat("window"):
            while True:
                nm = self.name()
                self.need("as")
                node["windows"][nm.lower()] = self.window_spec()
                if not self.eat(","):
                    break
        return node

    def alias(self):
        if self.eat("as"):
            return self.name()
        tok = self.peek()
        if tok[0] == "q" or (tok[0] == "s") or (tok[0] == "i" and tok[1].lower() not in _STOP):
            self.k += 1
            return tok[1] if tok[0] != "s" else tok[1][1:-1].replace("''", "'")
        return None

    def result_col(self):
        if self.w() == "*":
            self.k += 1
            return {"k": "star", "q": None}
        if self.peek()[0] in ("i", "q") and self.w(1) == "." and self.w(2) == "*":
            q = self.peek()[1]
            self.k += 3
            return {"k": "star", "q": q}
        start = self.peek()[2]
        e = self.expr()
        end = self.t[self.k - 1][3]
        return {"k": "rcol", "e": e, "alias": self.alias(), "text": self.sql[start:end]}

    def join_source(self):
        items = [self.table_or_sub()]
        joins = []
        while True:
            if self.eat(","):
                kind = "cross"
            else:
                save = self.k
                nat = self.eat("natural")
                kw = []
                while self.w() in ("left", "right", "full", "inner", "cross", "outer"):
                    kw.append(self.w())
                    self.k += 1
                if not self.eat("join"):
                    self.k = save
                    break
                kind = ("natural " if nat else "") + " ".join(kw)
            item = self.table_or_sub()
            on, using = None, None
            if self.eat("on"):
                on = self.expr()
            elif self.eat("using"):
                self.need("(")
                using = [self.name()]
                while self.eat(","):
                    using.append(self.name())
                self.need(")")
            items.append(item)
            joins.append({"kind": kind, "on": on, "using": using})
        return {"k": "from", "items": items, "joins": joins}

    def table_or_sub(self):
        if self.eat("("):
            if self.w() in ("select", "with", "values"):
                sub = self.select()
                self.need(")")
                return {"k": "subsrc", "sel": sub, "alias": self.alias()}
            inner = self.join_source()
            self.need(")")
            return {"k": "nested", "src": inner, "alias": self.alias()}
        nm = self.name()
        if self.eat("."):
            nm = self.name()                                   # schema.table: the fixture database has one schema
        args = None
        if self.eat("("):
            args = []
            if not self.eat(")"):
                args.append(self.expr())
                while self.eat(","):
                    args.append(self.expr())
                self.need(")")
        al = self.alias()
        if self.eat("indexed"):
            self.need("by")
            self.name()
        elif self.w() == "not" and self.w(1) == "indexed":
            self.k += 2
        return {"k": "table", "name": nm, "args": args, "alias": al}

    def window_spec(self):
        self.need("(")
        spec = {"part": [], "order": []}
        if self.peek()[0] in ("i", "q") and self.w() not in ("partition", "order", "rows", "range", "groups"):
            self.name()
        if self.eat("partition"):
            self.need("by")
            spec["part"].append(self.expr())
            while self.eat(","):
                spec["part"].append(self.expr())
        if self.eat("order"):
            self.need("by")
            spec["order"] = self.order_terms()
        if self.w() in ("rows", "range", "groups"):
            self.k += 1
            bounds = []
            if self.eat("between"):
                bounds.append(self.frame_bound())
                self.need("and")
                bounds.append(self.frame_bound())
            else:
                bounds.append(self.frame_bound())
            spec["frame"] = [b for b in bounds if b is not None]
            if self.eat("exclude"):
                if not (self.eat("ties") or self.eat("group")):
                    self.need("no") if self.w() == "no" else self.need("current")
                    self.need("others") if self.w() == "others" else self.need("row")
        self.need(")")
        return spec

    def frame_bound(self):
        if self.eat("unbounded"):
            self.eat("preceding") or self.need("following")
            return None
        if self.w() == "current" and self.w(1) == "row":
            self.k += 2
            return None
        e = self.bitor()
        self.eat("preceding") or self.need("following")
        return e

    # expressions (SQLite precedence) -------------------------------------------------------------------------------
    def expr(self):
        return self.or_()

    def or_(self):
        l = self.and_()
        while self.eat("or"):
            l = {"k": "logic", "op": "or", "args": [l, self.and_()]}
        return l

    def and_(self):
        l = self.not_()
        while self.eat("and"):
            l = {"k": "logic", "op": "and", "args": [l, self.not_()]}
        return l

    def not_(self):
        if self.w() == "not" and self.w(1) != "exists":
            self.k += 1
            return {"k": "logic", "op": "not", "args": [self.not_()]}
        return self.equality()

    def equality(self):
        l = self.relational()
        while True:
            w = self.w()
            neg = False
            if w == "not" and self.w(1) in ("in", "like", "glob", "match", "regexp", "between", "null"):
                neg = True
                self.k += 1
                w = self.w()
            if w in ("=", "==", "!=", "<>"):
                self.k += 1
                l = {"k": "cmp", "op": w, "l": l, "r": self.relational()}
            elif w == "is":
                self.k += 1
                op = "is"
                if self.eat("not"):
                    op = "is not"
                if self.eat("distinct"):
                    self.need("from")
                    op += " distinct from"
                l = {"k": "cmp", "op": op, "l": l, "r": self.relational()}
            elif w in ("isnull", "notnull"):
                self.k += 1
                l = {"k": "isnull", "e": l}
            elif w == "null" and neg:
                self.k += 1
                l = {"k": "isnull", "e": l}
            elif w == "between":
                self.k += 1
                lo = self.relational()
                self.need("and")
                hi = self.relational()
                l = {"k": "between", "e": l, "lo": lo, "hi": hi}
            elif w == "in":
                self.k += 1
                if self.eat("("):
                    if self.w() in ("select", "with", "values"):
                        sub = self.select()
                        self.need(")")
                        l = {"k": "in", "e": l, "items": None, "sel": sub, "table": None}
                    else:
                        items = []
                        if not self.eat(")"):
                            items.append(self.expr())
                            while self.eat(","):
                                items.append(self.expr())
                            self.need(")")
                        l = {"k": "in", "e": l, "items": items, "sel": None, "table": None}
                else:
                    nm = self.name()
                    l = {"k": "in", "e": l, "items": None, "sel": None, "table": nm}
            elif w in ("like", "glob", "match", "regexp"):
                self.k += 1
                r = self.relational()
                esc = None
                if self.eat("escape"):
                    esc = self.relational()
                l = {"k": "like", "op": w, "l": l, "r": r, "esc": esc}
            else:
                if neg:
                    raise Unreadable("dangling NOT")
                return l

    def relational(self):
        l = self.bitor()
        while self.w() in ORDER_OPS:
            op = self.w()
            self.k += 1
            l = {"k": "cmp", "op": op, "l": l, "r": self.bitor()}
        return l

    def bitor(self):
        l = self.additive()
        while self.w() in ("<<", ">>", "&", "|"):
            op = self.w()
            self.k += 1
            l = _hoist_collate({"k": "arith", "op": op, "l": l, "r": self.additive()})
        return l

    def additive(self):
        l = self.mult()
        while self.w() in ("+", "-"):
            op = self.w()
            self.k += 1
            l = _hoist_collate({"k": "arith", "op": op, "l": l, "r": self.mult()})
        return l

    def mult(self):
        l = self.concat()
        while self.w() in ("*", "/", "%"):
            op = self.w()
            self.k += 1
            l = _hoist_collate({"k": "arith", "op": op, "l": l, "r": self.concat()})
        return l

    def concat(self):
        l = self.collate()
        while self.w() in ("||", "->", "->>"):
            op = self.w()
            self.k += 1
            l = _hoist_collate({"k": "concat", "op": op, "args": [l, self.collate()]})
        return l

    def collate(self):
        e = self.unary()
        while self.eat("collate"):
            coll = self.name()
            e = {"k": "wrap", "why": "collate", "coll": str(coll).lower(), "e": e}   # rc21: the collation is kept
        return e

    def unary(self):
        w = self.w()
        if w == "-" or w == "~":
            self.k += 1
            return _hoist_collate({"k": "neg", "op": w, "e": self.unary()})
        if w == "+":
            self.k += 1
            return _hoist_collate({"k": "wrap", "why": "unary +", "e": self.unary()})
        return self.primary()

    def primary(self):
        tok = self.peek()
        kind, txt = tok[0], tok[1]
        low = txt.lower() if kind == "i" else ""
        if kind == "s":
            self.k += 1
            return {"k": "lit", "typ": "str", "span": (tok[2], tok[3]), "text": txt[1:-1].replace("''", "'")}
        if kind in ("n", "b", "p"):
            self.k += 1
            return {"k": "lit", "typ": {"n": "num", "b": "blob", "p": "param"}[kind], "span": (tok[2], tok[3]), "text": txt}
        if kind == "o" and txt == "(":
            self.k += 1
            if self.w() in ("select", "with", "values"):
                sub = self.select()
                self.need(")")
                return {"k": "subq", "sel": sub}
            items = [self.expr()]
            while self.eat(","):
                items.append(self.expr())
            self.need(")")
            if len(items) == 1:
                return _hoist_collate({"k": "wrap", "why": "brackets", "e": items[0]})
            return {"k": "row", "items": items}
        if kind == "i" and low == "case":
            self.k += 1
            base = None
            if self.w() != "when":
                base = self.expr()
            whens = []
            while self.eat("when"):
                c = self.expr()
                self.need("then")
                whens.append((c, self.expr()))
            if not whens:
                raise Unreadable("CASE without WHEN")
            els = self.expr() if self.eat("else") else None
            self.need("end")
            return {"k": "case", "base": base, "whens": whens, "else": els}
        if kind == "i" and low == "cast" and self.w(1) == "(":
            self.k += 2
            e = self.expr()
            self.need("as")
            typ, depth = [], 0
            # rc13 (review recheck v12, SQL): a type with its own brackets, e.g. DECIMAL(10,2), is read to its closing bracket
            while not (depth == 0 and self.w() == ")") and self.peek()[0] != "eof":
                depth += {"(": 1, ")": -1}.get(self.w(), 0)
                typ.append(self.peek()[1])
                self.k += 1
            self.need(")")
            return _hoist_collate({"k": "cast", "e": e, "typ": " ".join(typ).upper()})
        if kind == "i" and low == "exists" or (low == "not" and self.w(1) == "exists"):
            neg = self.eat("not")
            self.need("exists")
            self.need("(")
            sub = self.select()
            self.need(")")
            return {"k": "exists", "sel": sub, "neg": neg}
        if kind == "i" and low == "raise":
            raise Unreadable("RAISE is not part of a SELECT")
        if kind in ("i", "q"):
            if kind == "i" and self.w(1) == "(":
                return self.call()
            if kind == "i" and low in LITERAL_KW and self.w(1) != ".":
                self.k += 1
                return {"k": "lit", "typ": "kw", "span": (tok[2], tok[3]), "text": low}
            if kind == "i" and low in _STOP:
                raise Unreadable(f"unexpected keyword {txt.upper()} (offset {tok[2]})")
            self.k += 1
            parts = [(txt, kind)]
            while self.w() == "." and self.peek(1)[0] in ("i", "q"):
                self.k += 1
                parts.append((self.peek()[1], self.peek()[0]))
                self.k += 1
            if len(parts) > 3:
                raise Unreadable(f"name with too many parts near offset {tok[2]}")
            name, nkind = parts[-1]
            qual = parts[-2][0] if len(parts) >= 2 else None
            return {"k": "col", "q": qual, "name": name, "quoted": nkind == "q", "span": (tok[2], self.t[self.k - 1][3])}
        raise Unreadable(f"unexpected {txt!r} (offset {tok[2]})")

    def call(self):
        tok = self.peek()
        fname = tok[1].lower()
        self.k += 2
        node = {"k": "func", "name": fname, "args": [], "star": False, "distinct": False, "filter": None, "over": None,
                "span": (tok[2], tok[3]), "fmt": None}
        if self.eat("*"):
            node["star"] = True
            self.need(")")
        elif not self.eat(")"):
            node["distinct"] = self.eat("distinct")
            self.eat("all")
            node["args"].append(self.expr())
            while self.eat(","):
                node["args"].append(self.expr())
            if self.eat("order"):
                self.need("by")
                node["aorder"] = self.order_terms()
            self.need(")")
        if self.eat("filter"):
            self.need("(")
            self.need("where")
            node["filter"] = self.expr()
            self.need(")")
        if self.eat("over"):
            if self.w() == "(":
                node["over"] = self.window_spec()
            else:
                node["over"] = {"name": self.name(), "part": [], "order": []}
        return node


def parse(sql):
    return _P(sql).statement()


# -------------------------------------------------------------------------------------------------------------- analysis
class _Col:
    __slots__ = ("name", "orig", "lits", "kind", "dt", "lt", "nt")

    def __init__(self, name, orig=frozenset(), lits=frozenset(), kind=None, dt=None, lt=False, nt=False):
        # rc22 (review recheck v21, N1): lt, whether the value is literal text only, with a non-numeric literal
        # (CASE WHEN code = 'x' THEN 'amount' END in a CTE column): used as a number it is the quoting mistake of A1
        self.lt = lt
        self.nt = nt  # rc24: numeric-only date text, independent of its text origins
        # rc16 (review recheck v15, SQL N1): the column's type, "text", "num", "null" or "unknown"; None means derive it
        # from the origins (a fixture column has its declared type)
        # rc17 (review recheck v16, SQL F1): dt, whether the value is derived from a declared text column (upper(code)
        # in a CTE column); None means derive it from the origins
        self.name, self.orig, self.lits, self.kind, self.dt = name, frozenset(orig), frozenset(lits), kind, dt


class _Src:
    def __init__(self, alias, cols):
        self.alias = alias.lower() if alias else None
        self.cols = cols                     # [_Col]
        self.hide = set()                    # rc13: USING/NATURAL columns shown once by an unqualified *


class _Scope:
    def __init__(self, sources, parent, ctes, aliases=None):
        self.sources, self.parent, self.ctes = sources, parent, ctes
        self.aliases = aliases or {}         # select-list alias (lower) -> (orig, lits)
        self.akinds = {}                     # rc16: select-list alias (lower) -> type
        self.adts = {}                       # rc17: select-list alias (lower) -> derived from a declared text column
        self.ants = set()                    # rc24: numeric date-text aliases
        self.alts = set()                    # rc22: select-list aliases (lower) whose value is literal text only


def _show(e, limit=80):
    """rc18 (review recheck v17, SQL N4): the SQL text of an expression node, so a refusal names the operand."""
    def r(e):
        if e is None:
            return "NULL"
        k = e.get("k")
        if k == "lit":
            return "'" + e["text"].replace("'", "''") + "'" if e["typ"] == "str" else e["text"].upper() if e["typ"] == "kw" else e["text"]
        if k == "col":
            return (e["q"] + "." if e["q"] else "") + e["name"]
        if k == "wrap":
            return "(" + r(e["e"]) + ")" if e["why"] == "brackets" else ("+" if e["why"] == "unary +" else "") + r(e["e"])
        if k == "neg":
            return e["op"] + r(e["e"])
        if k in ("arith", "cmp"):
            return f"{r(e['l'])} {e['op']} {r(e['r'])}"
        if k == "concat":
            return f" {e.get('op', '||')} ".join(r(a) for a in e["args"])
        if k == "cast":
            return f"CAST({r(e['e'])} AS {e['typ']})"
        if k == "func":
            return e["name"] + "(" + ("*" if e.get("star") else ", ".join(r(a) for a in e["args"])) + ")"
        if k == "case":
            return "CASE ... END"
        if k == "subq":
            return "(SELECT ...)"
        if k == "origin":
            return "a subquery column"
        if k == "row":
            return "(" + ", ".join(r(a) for a in e["items"]) + ")"
        return "an expression"
    t = r(e)
    return t if len(t) <= limit else t[:limit - 3] + "..."


def _fmt_convs(fmt):
    """[(conversion letter, consumes star args)] of a printf format string."""
    out = []
    for m in re.finditer(r"%([-+ #0,!]*)(\*|\d+)?(?:\.(\*|\d+))?(?:ll|l|h)?([a-zA-Z%])", fmt):
        stars = (m.group(2) == "*") + (m.group(3) == "*")
        out.append((m.group(4), stars))
    return out


class Analyzer:
    def __init__(self, sql, tables, declared, typing):
        self.sql = sql
        self.tables = {t.lower(): t for t in tables}
        self.header = {t: list(h) for t, (h, _r) in tables.items()}
        self.declared = {(t, c) for t, cs in (declared or {}).items() for c in cs}
        self.numeric = {(t, c) for t, cs in (typing or {}).items() for c in cs}
        self.problems, self.text_uses, self.literals = [], [], set()
        self.flags = []                          # rc22: FLAG (passes; the reviewer must clear it)

    # helpers ------------------------------------------------------------------------------------------------------
    def undeclared(self, orig):
        return any(o not in self.declared and o not in self.numeric and o != NUMX for o in orig)

    def is_number(self, orig):
        """rc15 (review recheck v14, SQL): a numeric-declared origin or a computed number (NUMX: a number literal,
        arithmetic, a numeric function or CAST) that flowed here, also through a CTE, subquery or compound branch."""
        return any(o in self.numeric or o == NUMX for o in orig)

    def no_star(self, e, where):
        """rc15 (review recheck v14, SQL A2): a subquery used in a comparison must list its columns; with * the type
        check cannot judge what it returns, so it is refused (fail closed)."""
        e = _unwrap(e)
        if e["k"] == "subq" and any(c.get("k") == "core" and any(rc["k"] == "star" for rc in c["cols"])
                                    for c in e["sel"].get("cores") or []):
            self.unresolved(f"SELECT * inside a subquery used in {where}: list the columns it returns "
                            f"(e.g. SELECT amount FROM ...)")

    def numeric_use(self, orig, why):
        for o in sorted(orig):
            if o in self.declared:
                self.text_uses.append((f"{o[0]}.{o[1]}", why))

    def combine(self, flows):
        """quoted plain numbers flowing into a comparison or arithmetic with an undeclared column are read as numbers by
        the probe."""
        if any(self.undeclared(o) for o, _l in flows):
            for _o, lits in flows:
                self.literals |= set(lits)

    def unresolved(self, what):
        self.problems.append(what)

    def flag(self, code, what):
        """rc22 (owner ruling of 2026-12-01, 02:27-02:32 CT: split the rules into REFUSE and FLAG): an odd form that no
        realistic mistake depends on does not stop the run; it is recorded as a named flag the reviewer must clear."""
        self.flags.append(f"FLAG {code}: {what}")

    # rc16 (review recheck v15, SQL N1): total typing --------------------------------------------------------------
    @staticmethod
    def merge(kinds):
        """The type of a value that may come from any of several expressions: NULL adds nothing; all text is text, all
        numbers is a number. rc18 (review recheck v17, SQL N1a; owner ruling 1): a value that can be text or a number
        (a text branch and a number branch, or a branch already mixed) is "mixed" and is refused wherever its type
        matters; anything else (any unknown) is unknown. A result is typed only when every branch agrees."""
        ks = [k for k in kinds if k != "null"]
        if not ks:
            return "null"
        if all(k == "text" for k in ks):
            return "text"
        if all(k == "num" for k in ks):
            return "num"
        if "mixed" in ks or ("text" in ks and "num" in ks):
            return "mixed"
        return "unknown"

    def col_kind(self, c):
        if c.kind is not None:
            return c.kind
        o = c.orig
        if o and all(x in self.declared and x not in self.numeric for x in o):
            return "text"
        if o and all(x in self.numeric or x == NUMX for x in o):
            return "num"
        return "unknown"

    def _quiet(self, fn):
        keep = len(self.problems), len(self.text_uses), set(self.literals), len(self.flags)
        try:
            return fn()
        finally:
            del self.problems[keep[0]:]
            del self.text_uses[keep[1]:]
            self.literals = keep[2]
            del self.flags[keep[3]:]

    def _cols_named(self, e, sc, prefer_alias=False):
        """The columns a column reference names (no problems recorded; lookup() records them)."""
        q = e["q"].lower() if e["q"] else None
        name = e["name"].lower()
        s = sc
        while s is not None:
            if q is None and prefer_alias and name in s.akinds:
                return [_Col(name, kind=s.akinds[name], dt=s.adts.get(name), lt=name in s.alts, nt=name in s.ants)]
            if q is not None:
                hits = [src for src in s.sources if src.alias == q]
                if hits:
                    return [c for c in hits[0].cols if c.name.lower() == name]
            else:
                cols = [c for src in s.sources for c in src.cols if c.name.lower() == name]
                if cols:
                    return cols
                if name in s.akinds:
                    return [_Col(name, kind=s.akinds[name], dt=s.adts.get(name), lt=name in s.alts, nt=name in s.ants)]
            s = s.parent
        return []

    def numeric_date_text(self, e, sc, prefer_alias=False):
        """rc24: the numeric-strftime property follows values through derived columns."""
        if e is None:
            return False
        e = _unwrap(e)
        if _numeric_strftime(e):
            return True
        if e["k"] == "col":
            cols = self._cols_named(e, sc, prefer_alias)
            return bool(cols) and all(c.nt for c in cols)
        if e["k"] == "subq":
            cols = self._quiet(lambda: self.select(e["sel"], sc, sc.ctes))
            return bool(cols) and cols[0].nt
        return False

    def lit_text_value(self, e, sc):
        """rc22 (review recheck v21, N1): whether the VALUE of e comes only from literals (value positions, as in
        _value_names_a_column, following CTE / subquery / alias columns and scalar subqueries) and includes a
        non-numeric text literal ('amount'): used as a number, SQLite reads it as 0."""
        def walk(x):
            """(value from literals only, a non-numeric text literal among the values)"""
            if x is None:
                return True, False
            if not isinstance(x, dict):
                return False, False
            k = x.get("k")
            if _numeric_strftime(x):              # rc23 (F4c): digits only, whatever its date argument
                return True, False
            if k == "lit":
                return True, x.get("typ") == "str" and not NUM_TEXT.match(x.get("text", ""))
            if k == "col":
                cols = self._cols_named(x, sc)
                ok = bool(cols) and all(c.lt for c in cols)
                return ok, ok
            if k in ("origin", "exists") or _is_agg_node(x):
                return False, False
            if k == "case":
                parts = [t for _c, t in x["whens"]] + [x.get("else")]
            elif k == "func" and x.get("name") == "iif":
                parts = x["args"][1:]
            elif k == "func" and x.get("name") == "nullif":
                parts = x["args"][:1]
            elif k == "subq":
                cols = self._quiet(lambda: self.select(x["sel"], sc, sc.ctes))
                ok = bool(cols) and cols[0].lt
                return ok, ok
            else:
                parts = _children(x)
            rs = [walk(p) for p in parts]
            return all(a for a, _b in rs), any(b for _a, b in rs)
        try:
            a, b = walk(e)
            return a and b
        except (KeyError, TypeError, AttributeError):
            return False

    def kind(self, e, sc, prefer_alias=False):
        """rc16 (review recheck v15, SQL N1): the type of an expression, "text", "num", "null" or "unknown". Only what
        is provably text is text: a quoted literal, a declared text column, a CAST to a text type, ||, a text function,
        and a CASE, COALESCE-like function, CTE or subquery column or compound branch whose every value is text.
        Anything the check cannot prove (an unknown function, CAST AS BLOB, a parameter, a mix) is unknown."""
        k = e["k"]
        if k == "lit":
            if e["typ"] == "str":
                return "text"
            if e["typ"] == "num":
                return "num"
            if e["typ"] == "kw":
                return {"null": "null", "true": "num", "false": "num"}.get(e["text"], "text")
            return "unknown"                                       # blob, parameter
        if k == "col":
            cols = self._cols_named(e, sc, prefer_alias)
            if not cols and e["name"].lower() in ("rowid", "oid", "_rowid_"):
                return "num"                                       # rc19: SQLite's rowid is always an integer
            return self.merge([self.col_kind(c) for c in cols]) if cols else "unknown"
        if k == "origin":
            if e.get("kind"):
                return e["kind"]
            return self.col_kind(_Col("", e["orig"]))
        if k == "wrap":
            return self.kind(e["e"], sc, prefer_alias)
        if k in ("neg", "arith", "cmp", "between", "in", "like", "isnull", "logic", "exists"):
            return "num"
        if k == "concat":
            return "mixed" if e.get("op") == "->>" else "text"      # rc18: ->> returns the element's SQL value
        if k == "cast":
            if "CHAR" in e["typ"] or "CLOB" in e["typ"] or "TEXT" in e["typ"]:
                return "text"
            if any(x in e["typ"] for x in NUMERIC_TYPES):
                return "num"
            return "unknown"
        if k == "case":
            ks = [self.kind(th, sc) for _c, th in e["whens"]]
            ks.append(self.kind(e["else"], sc) if e["else"] is not None else "null")
            return self.merge(ks)
        if k == "subq":
            cols = self._quiet(lambda: self.select(e["sel"], sc, sc.ctes))
            return self.col_kind(cols[0]) if cols else "unknown"
        if k == "func":
            return self.func_kind(e["name"], e["args"], sc)
        return "unknown"

    def func_kind(self, name, args, sc):
        """rc17 (review recheck v16, SQL F1): a function's result type from FUNC_TYPES; not in the table: unknown."""
        t = FUNC_TYPES.get(name, "unknown")
        if t in ("text", "num", "unknown", "mixed"):
            return t
        if not args:
            return "unknown"
        if t == "all":
            return self.merge([self.kind(a, sc) for a in args])
        if t == "first":
            return self.kind(args[0], sc)
        if t == "tail":
            return self.merge([self.kind(a, sc) for a in args[1:]]) if len(args) >= 2 else "unknown"
        if t == "lag":
            return self.merge([self.kind(args[0], sc)] + ([self.kind(args[2], sc)] if len(args) >= 3 else []))
        if t == "textarg":
            return "unknown" if self.kind(args[0], sc) == "unknown" else "text"
        return "unknown"

    def col_dt(self, c):
        """rc17: the column's value is derived from a declared text column."""
        if c.dt is not None:
            return c.dt
        return any(o in self.declared and o not in self.numeric for o in c.orig)

    def taint(self, e, sc, prefer_alias=False):
        """rc17 (review recheck v16, SQL F1): True when the expression's value is derived from a declared text column
        (upper(code), code || '', CAST(code AS BLOB), a CTE or subquery column computed from one). It flows through
        CTE, subquery and compound columns (_Col.dt). A truth value (a comparison, IN, LIKE ...) is a number, not
        derived text."""
        if e is None:
            return False
        k = e["k"]
        if k == "lit":
            return False
        if k == "col":
            return any(self.col_dt(c) for c in self._cols_named(e, sc, prefer_alias))
        if k == "origin":
            if "dt" in e:
                return bool(e["dt"])
            return any(o in self.declared and o not in self.numeric for o in e["orig"])
        if k == "subq":
            cols = self._quiet(lambda: self.select(e["sel"], sc, sc.ctes))
            return bool(cols) and self.col_dt(cols[0])
        if k in ("cmp", "between", "in", "like", "isnull", "logic", "exists", "neg", "arith"):
            return False
        if k in ("wrap", "cast"):
            return self.taint(e["e"], sc, prefer_alias)
        # rc19 (review recheck v18, F5): json_extract() and ->> return the JSON element's own SQL value (text, integer,
        # real or NULL), not text derived from the column, so a CAST of it is the working repair
        if (k == "func" and e["name"] in ("json_extract",)) or (k == "concat" and e.get("op") == "->>"):
            return False
        if k in ("concat", "func"):
            return any(self.taint(a, sc) for a in e["args"])
        if k == "row":
            return any(self.taint(a, sc) for a in e["items"])
        if k == "case":
            return any(self.taint(th, sc) for _c, th in e["whens"]) or self.taint(e["else"], sc)
        return False

    def side(self, node, orig, sc, kind=None, dt=None):
        """One operand of a comparison: its origins, type, whether it is derived from a declared text column, whether
        SQLite gives it NUMERIC affinity, and whether it is a number for an ordering (numeric_side)."""
        kd = kind if kind is not None else (self.kind(node, sc) if node is not None else "unknown")
        if dt is None:
            dt = self.taint(node, sc) if node is not None else False
        dt = dt or any(o in self.declared and o not in self.numeric for o in orig)
        return {"orig": orig, "kind": kd, "dt": bool(dt), "node": node,
                "aff": self.numeric_affinity(node, orig) if node is not None else any(o in self.numeric for o in orig),
                "ns": self.numeric_side(node, orig) if node is not None else kd == "num",
                "nt": self.numeric_date_text(node, sc) if node is not None else False}

    def same_type(self, what, a, b, order=False):
        """rc17 (review recheck v16, SQL F1): the one rule for every comparison operator, BETWEEN, IN, CASE ... WHEN,
        join key (ON, USING, NATURAL) and window default: both sides are provably the same type, text with text or
        number with number; NULL goes with either. Text against a number is refused wherever it comes from (a declared
        text column, text derived from one, a quoted literal against a number column). An operand of unknown type is
        refused when either side is a declared text column or text derived from one; unknown against a plain number or
        a literal is allowed (it involves no declared text)."""
        ka, kb = a["kind"], b["kind"]
        if (a.get("nt") and kb == "num") or (b.get("nt") and ka == "num"):
            # rc24.1 (owner ruling of 2026-12-02, 03:15 CT, KL-S1): SQLite compares this text with a number by storage
            # class (text is greater than every number), so WHERE strftime('%Y', d) > 2023 keeps every row. Arithmetic
            # and CAST(strftime(...) AS INTEGER) still pass (they do not go through same_type).
            node = (a if a.get("nt") else b).get("node")
            shown = _show(node) if node is not None else what
            self.unresolved(f"{shown} is a numeric date part from strftime and is still text; text is compared "
                            f"({what}) with a number: SQLite then compares by storage class (text is greater than every "
                            f"number, so strftime('%Y', d) > 2023 keeps every row). Write CAST(strftime(...) AS INTEGER) "
                            f"before comparing with a number")
            return
        if "null" in (ka, kb) or (ka == kb and ka in ("text", "num")):
            return
        tx_of = lambda x: {o for o in x["orig"] if o in self.declared and o not in self.numeric}
        # rc18 (review recheck v17, SQL N1a; owner ruling 1): a value that can be text or a number is refused in every
        # comparison, whatever the other side is
        if "mixed" in (ka, kb):
            m = a if ka == "mixed" else b
            shown = _show(m.get("node")) if m.get("node") is not None else what
            tx = tx_of(a) | tx_of(b)
            if tx:
                self.numeric_use(tx, f"{what} with {shown}, which can be text or a number, so it is not provably "
                                     f"text; CAST({shown} AS TEXT) makes it text")
            else:
                self.unresolved(f"{shown} can be text or a number (its branches, arguments or JSON value are not all "
                                f"one type) and is compared ({what}): SQLite then compares by storage class; make every "
                                f"branch the same type (quote or unquote the fallback, or CAST the whole expression)")
            return
        if {ka, kb} == {"text", "num"}:
            t, n = (a, b) if ka == "text" else (b, a)
            desc = "a number column" if n["aff"] else "a number"
            tx = tx_of(t)
            if tx:
                if order and n["ns"]:
                    return                       # recorded already by the ordering's numeric-use rule
                self.numeric_use(tx, f"{what} with {desc}")
            elif t["dt"]:
                self.unresolved(f"a text value computed from a text column is compared ({what}) with {desc}: SQLite "
                                f"then compares by storage class, not as text; compare text with text (a quoted "
                                f"literal, a text column, or CAST(x AS TEXT) on the other side)")
            else:
                self.unresolved(f"text is compared ({what}) with {desc}: both sides must be the same type; compare "
                                f"numbers with numbers (the literal without quotes, or CAST(x AS REAL)) or text with "
                                f"text (CAST(x AS TEXT))")
            return
        # one side (or both) unknown
        # rc19 (review recheck v18; owner ruling): an unknown value is refused next to a number as well as next to text
        # (and next to another unknown); only NULL goes with it
        if not (a["dt"] or b["dt"]):
            u = a if ka == "unknown" else b
            o = b if u is a else a
            shown = _show(u.get("node")) if u.get("node") is not None else "one operand"
            to = "REAL" if o["kind"] == "num" else "TEXT"
            self.unresolved(f"{shown} has a type the check cannot prove (an unknown function, a parameter, a blob "
                            f"or CAST AS BLOB) and is compared ({what}) with "
                            f"{'a number' if o['kind'] == 'num' else 'text' if o['kind'] == 'text' else 'another value of unknown type'}: "
                            f"CAST it to the type you mean: CAST({shown} AS {to})")
            return
        tx = tx_of(a) | tx_of(b)
        # rc18 (review recheck v17, SQL N4): name the operand whose type the check cannot prove, and cast THAT operand
        u = a if ka == "unknown" else b
        shown = _show(u.get("node")) if u.get("node") is not None else "one operand"
        if tx:
            self.numeric_use(tx, f"{what} with {shown}, whose type the check cannot prove, so it is not provably "
                                 f"text; CAST({shown} AS TEXT) makes it text")
        else:
            self.unresolved(f"{shown} has a type the check cannot prove (an unknown function, a parameter, CAST AS "
                            f"BLOB or json_quote()) and is compared ({what}) with text computed from a text column: "
                            f"CAST it: CAST({shown} AS TEXT)")

    def sel_branches(self, sel):
        """rc15 (review recheck v14, SQL A1): the result expressions of EVERY branch of a subquery: each SELECT of a
        compound (UNION, INTERSECT, EXCEPT) and each VALUES row. None when a branch has * or the widths differ; the
        operand is then judged by the origins of all branches (fail closed). rc14 judged the first SELECT only."""
        out = []
        for c in sel.get("cores") or []:
            if c.get("k") == "values":
                out += [list(r) for r in c["rows"]]
            elif c.get("k") == "core":
                if any(rc["k"] == "star" for rc in c["cols"]):
                    return None
                out.append([rc["e"] for rc in c["cols"]])
            else:
                return None
        if not out or any(len(b) != len(out[0]) for b in out):
            return None
        return out

    def sub_cols(self, sel, sc):
        """rc14: one origin node per subquery column; rc15: carrying that column's expression in every branch."""
        cols = self.select(sel, sc, sc.ctes)
        br = self.sel_branches(sel)
        ok = br is not None and len(br[0]) == len(cols)
        return [{"k": "origin", "orig": c.orig, "lits": c.lits, "srcs": [b[i] for b in br] if ok else None,
                 "kind": self.col_kind(c), "dt": self.col_dt(c)} for i, c in enumerate(cols)]

    def numeric_affinity(self, e, orig):
        """rc14 (review recheck v13, SQL sweep): True when SQLite gives the operand NUMERIC affinity, so an equality
        or IN with a text operand reads that text as a number ('010' = 10): a numeric-declared column (bare, bracketed,
        COLLATE), a CAST to a numeric type, or a scalar subquery returning one. Literals, arithmetic and functions have
        no affinity (a text column then compares them as text)."""
        k = e["k"]
        if k == "wrap":
            return self.numeric_affinity(e["e"], orig)
        if k == "origin":                        # rc15: any branch with affinity counts
            if e.get("srcs"):
                return any(self.numeric_affinity(x, orig) for x in e["srcs"])
            return any(o in self.numeric for o in orig)
        if k == "subq":
            br = self.sel_branches(e["sel"])
            if br:
                return any(self.numeric_affinity(b[0], orig) for b in br)
            return any(o in self.numeric for o in orig)
        if k == "cast":
            return any(x in e["typ"] for x in NUMERIC_TYPES)
        if k == "col":
            return any(o in self.numeric for o in orig)
        return False

    def numeric_side(self, e, orig):
        """rc13 (review recheck v12, SQL): True when an operand is a number: a numeric literal, a numeric-declared column,
        arithmetic, a numeric function or a CAST to a numeric type. A declared text column ordered against anything else
        (a quoted literal, another text column) is text ordering and is allowed."""
        k = e["k"]
        if k == "wrap":
            return self.numeric_side(e["e"], orig)
        if k == "lit":
            return e["typ"] == "num"
        # rc15 (review recheck v14, SQL A1): a subquery operand is a number when ANY branch returns one (rc14 judged
        # only the first SELECT, so SELECT '' ... UNION ALL SELECT amount escaped)
        if k == "origin" and e.get("srcs"):
            return any(self.numeric_side(x, orig) for x in e["srcs"])
        if k == "subq":
            br = self.sel_branches(e["sel"])
            if br:
                return any(self.numeric_side(b[0], orig) for b in br)
        # rc14 (review recheck v13, SQL): the operand's own result type comes first: CAST(amount AS TEXT), a || b and a
        # text function are text whatever their origins (code > CAST(amount AS TEXT) is text ordering)
        if k == "cast":
            return any(x in e["typ"] for x in NUMERIC_TYPES)
        if k == "concat":
            return False
        if k == "func" and e["name"] in TEXT_RESULT_FUNCS:
            return False
        if self.is_number(orig):
            return True
        if k in ("arith", "neg"):
            return True
        if k == "func":
            return e["name"] in NUMERIC_FUNCS or e["name"] in NUMBER_RESULT_FUNCS
        if k == "cast":
            return any(x in e["typ"] for x in NUMERIC_TYPES)
        return False

    # select ---------------------------------------------------------------------------------------------------------
    def select(self, node, parent, ctes):
        """[_Col] output columns of a select statement."""
        ctes = dict(ctes)
        for cte in node["ctes"]:
            nm = cte["name"].lower()
            if node["recursive"]:
                ctes[nm] = None                                   # placeholder while the body is resolved
                body = cte["body"]
                if len(body["cores"]) > 1:
                    # rc23 (review recheck v22, F1): seed the self-reference with the anchor's columns (SQLite names a
                    # recursive CTE's columns from its first SELECT); starting from "unknown" made every column unknown,
                    # since unknown absorbs the anchor's type. A recursive step of another type still merges to mixed.
                    anchor = dict(cte, body=dict(body, cores=body["cores"][:1], ops=[], order=[], limit=[]))
                    ctes[nm] = self._quiet(lambda: self._cte_cols(anchor, parent, ctes))
                cols, prev = None, None
                settled = False
                for _i in range(6):
                    keep = len(self.problems), len(self.text_uses), set(self.literals), len(self.flags)
                    cols = self._cte_cols(cte, parent, ctes)
                    sig = [(c.name, c.orig, c.lits, self.col_kind(c), self.col_dt(c), c.nt) for c in cols]   # rc17: types too
                    if sig == prev:
                        settled = True
                        break
                    prev = sig
                    del self.problems[keep[0]:]
                    del self.text_uses[keep[1]:]
                    del self.flags[keep[3]:]
                    self.literals = keep[2]
                    ctes[nm] = cols
                if not settled:
                    # rc13 (review recheck v12, SQL): fail closed when the column origins do not settle
                    self.unresolved(f"the column origins of recursive CTE {cte['name']} do not settle: materialise its "
                                    f"result as a fixture table")
                ctes[nm] = cols
            else:
                ctes[nm] = self._cte_cols(cte, parent, ctes)
        outs = []
        for core in node["cores"]:
            outs.append(self.core(core, parent, ctes, node["order"] if len(node["cores"]) == 1 else None))
        width = len(outs[0])
        if any(len(o) != width for o in outs):
            self.unresolved("the parts of a compound SELECT return different numbers of columns: make every part "
                            "return the same columns")
            return outs[0]
        merged = [_Col(outs[0][i].name, frozenset().union(*(o[i].orig for o in outs)),
                       frozenset().union(*(o[i].lits for o in outs)),
                       self.merge([self.col_kind(o[i]) for o in outs]),
                       any(self.col_dt(o[i]) for o in outs), all(o[i].lt for o in outs), all(o[i].nt for o in outs)) for i in range(width)]
        dedup_ops = sorted({op.upper() for op in node["ops"] if op != "union all"})
        if dedup_ops:
            self.dedup_use(merged, " / ".join(dedup_ops))                 # rc19 (owner ruling)
        if len(node["cores"]) > 1:
            names = {c.name.lower(): c for c in merged}
            sc = _Scope([_Src(None, merged)], parent, ctes)
            for e in node["order"]:
                self.order_use(e, sc, "ORDER BY", merged)                   # rc18 (owner ruling 2)
                if e["k"] == "lit" and e["typ"] == "num":
                    continue
                if e["k"] == "col" and e["q"] is None and e["name"].lower() in names:
                    continue
                self.expr(e, sc)
        for e in node["limit"]:
            lsc = _Scope([], parent, ctes)
            o, _l = self.expr(e, lsc)
            self.num_use(e, lsc, "LIMIT / OFFSET", o)                      # rc18 (owner ruling 2)
        return merged

    def _cte_cols(self, cte, parent, ctes):
        cols = self.select(cte["body"], parent, ctes)
        if cte["cols"]:
            if len(cte["cols"]) != len(cols):
                self.unresolved(f"CTE {cte['name']} names {len(cte['cols'])} column(s) but returns {len(cols)}: list "
                                f"one name per column its SELECT returns")
                return [_Col(n) for n in cte["cols"]]
            return [_Col(n, c.orig, c.lits, self.col_kind(c), self.col_dt(c), c.lt, c.nt) for n, c in zip(cte["cols"], cols)]
        return cols

    def core(self, core, parent, ctes, order):
        if core["k"] == "values":
            sc = _Scope([], parent, ctes)
            cols = None
            for row in core["rows"]:
                fl = [self.expr(e, sc) for e in row]
                ks = [self.kind(e, sc) for e in row]
                ds = [self.taint(e, sc) for e in row]
                lts = [kd == "text" and self.lit_text_value(e, sc) for e, kd in zip(row, ks)]
                if cols is None:
                    cols = [_Col(f"column{i + 1}", o, l, kd, d, t)
                            for i, ((o, l), kd, d, t) in enumerate(zip(fl, ks, ds, lts))]
                elif len(fl) == len(cols):
                    cols = [_Col(c.name, c.orig | o, c.lits | l, self.merge([c.kind, kd]), self.col_dt(c) or d, c.lt and t)
                            for c, (o, l), kd, d, t in zip(cols, fl, ks, ds, lts)]
            return cols or []
        sources = []
        if core["from"]:
            self.from_(core["from"], parent, ctes, sources)
        sc = _Scope(sources, parent, ctes)
        out, aliases = [], {}
        for rc in core["cols"]:
            if rc["k"] == "star":
                srcs = sources if rc["q"] is None else [s for s in sources if s.alias == rc["q"].lower()]
                if rc["q"] is not None and not srcs:
                    self.unresolved(f"{rc['q']}.* names no table of the query: use the table's name or alias")
                for s in srcs:
                    out += [c for c in s.cols if rc["q"] is not None or c.name.lower() not in s.hide]
                continue
            o, l = self.expr(rc["e"], sc)
            kd = self.kind(rc["e"], sc)
            dt = self.taint(rc["e"], sc)                 # rc17: the derived-text flag flows to CTE / subquery columns
            nm = rc["alias"] or (rc["e"]["name"] if rc["e"]["k"] == "col" else rc["text"])
            lt = kd in ("text", "mixed") and self.lit_text_value(rc["e"], sc)
            nt = self.numeric_date_text(rc["e"], sc)
            out.append(_Col(nm, o, l, kd, dt, lt, nt))
            if rc["alias"]:
                if nt and rc["alias"].lower() not in aliases:
                    sc.ants.add(rc["alias"].lower())
                if lt and rc["alias"].lower() not in aliases:
                    sc.alts.add(rc["alias"].lower())
                aliases.setdefault(rc["alias"].lower(), (o, l))
                sc.akinds.setdefault(rc["alias"].lower(), kd)
                sc.adts.setdefault(rc["alias"].lower(), dt)
        sc.aliases = aliases
        alias_exprs = {rc["alias"].lower(): rc["e"] for rc in core["cols"] if rc["k"] != "star" and rc["alias"]}
        if core.get("distinct"):
            self.dedup_use(out, "SELECT DISTINCT")                       # rc19 (owner ruling)
        if core["where"] is not None:
            self.truth(core["where"], sc, "WHERE")
        for e in core["group"]:
            self.alias_clash(e, sc, alias_exprs, "GROUP BY")               # rc19 (owner ruling)
            self.expr(e, sc, prefer_alias=True)
            self.order_use(e, sc, "GROUP BY", out, prefer_alias=True)       # rc18 (owner ruling 2)
        if core["having"] is not None:
            self.truth(core["having"], sc, "HAVING")
        for spec in core["windows"].values():
            self.window(spec, sc)
        for e in order or []:
            self.alias_clash(e, sc, alias_exprs, "ORDER BY")               # rc19 (owner ruling)
            self.order_use(e, sc, "ORDER BY", out, prefer_alias=True)       # rc18 (owner ruling 2)
            if e["k"] == "lit" and e["typ"] == "num":
                continue
            self.expr(e, sc, prefer_alias=True)
        return out

    def from_(self, fr, parent, ctes, sources):
        # rc13 (review recheck v12, SQL): a USING or NATURAL join shows each shared column once (SQLite coalesces it):
        # the later table's column is merged into the earlier one and hidden from an unqualified *
        self.source(fr["items"][0], parent, ctes, sources)
        for item, j in zip(fr["items"][1:], fr["joins"]):
            before = list(sources)
            self.source(item, parent, ctes, sources)
            new = sources[len(before):]
            if j.get("using") or j["kind"].startswith("natural"):
                names = [n.lower() for n in j["using"]] if j.get("using") else \
                    [c.name.lower() for s in new for c in s.cols
                     if any(c.name.lower() == d.name.lower() for b in before for d in b.cols)]
                for nm in dict.fromkeys(names):
                    left = [(b, i) for b in before for i, d in enumerate(b.cols) if d.name.lower() == nm]
                    right = [c for s in new for c in s.cols if c.name.lower() == nm]
                    if not left or not right:
                        self.unresolved(f"USING column {nm} is not in both joined tables: name a column both tables hold")
                        continue
                    b, i = left[0]
                    d = b.cols[i]
                    # rc15 (review recheck v14, SQL A2): a USING/NATURAL key is an equality, typed like ON a.k = b.k
                    # rc16 (review recheck v15, SQL N1): by the keys' types, so a CTE column cast to a number counts
                    ro = frozenset().union(*(c.orig for c in right))
                    rk = self.merge([self.col_kind(c) for c in right])
                    rdt = any(self.col_dt(c) for c in right)
                    self.same_type(f"USING/NATURAL join key {nm}", self.side(None, d.orig, None, self.col_kind(d),
                                                                             self.col_dt(d)),
                                   self.side(None, ro, None, rk, rdt))
                    b.cols = b.cols[:i] + [_Col(d.name, d.orig.union(*(c.orig for c in right)),
                                                d.lits.union(*(c.lits for c in right)),
                                                self.merge([self.col_kind(d), rk]),
                                                self.col_dt(d) or rdt)] + b.cols[i + 1:]
                    for s in new:
                        s.hide.add(nm)
        sc = _Scope(sources, parent, ctes)
        for j in fr["joins"]:
            if j["on"] is not None:
                self.truth(j["on"], sc, "ON")

    def source(self, item, parent, ctes, sources):
        if item["k"] == "table":
            nm = item["name"].lower()
            if item["args"] is not None:
                for a in item["args"]:
                    self.expr(a, _Scope(list(sources), parent, ctes))
                if nm in TABLE_FUNCS:
                    sources.append(_Src(item["alias"] or item["name"], [_Col(c) for c in TABLE_FUNCS[nm]]))
                    return
                self.unresolved(f"table-valued function {item['name']}() is not supported by the type check: "
                                f"materialise its result as a fixture table")
                sources.append(_Src(item["alias"] or item["name"], []))
                return
            if nm in ctes:
                cols = ctes[nm]
                if cols is None:
                    cols = []
                sources.append(_Src(item["alias"] or item["name"], list(cols)))
                return
            if nm in self.tables:
                t = self.tables[nm]
                sources.append(_Src(item["alias"] or t, [_Col(c, {(t, c)}) for c in self.header[t]]))
                return
            # rc13 (review recheck v12, SQL): views and system tables (sqlite_master) cannot be fixture-verified
            self.unresolved(f"{item['name']} is not a fixture table or CTE of the query (a view or system table "
                            f"cannot be checked on fixtures): materialise it as a fixture table in the run's tables "
                            f"and declare its columns")
            sources.append(_Src(item["alias"] or item["name"], []))
        elif item["k"] == "subsrc":
            cols = self.select(item["sel"], parent, ctes)
            sources.append(_Src(item["alias"], cols))
        elif item["k"] == "nested":
            inner = []
            self.from_(item["src"], parent, ctes, inner)
            if item["alias"]:
                # rc14 (review recheck v13, SQL): the aliased join shows each USING/NATURAL column once, as SQLite does
                sources.append(_Src(item["alias"], [c for s in inner for c in s.cols if c.name.lower() not in s.hide]))
            else:
                sources.extend(inner)

    def window(self, spec, sc):
        for e in spec.get("part", []) + spec.get("order", []):
            self.expr(e, sc)
            self.order_use(e, sc, "a window's PARTITION BY / ORDER BY")      # rc18 (owner ruling 2)
        for e in spec.get("frame", []):
            self.expr(e, sc)

    # names ----------------------------------------------------------------------------------------------------------
    def lookup(self, e, sc, prefer_alias=False):
        q = e["q"].lower() if e["q"] else None
        name = e["name"].lower()
        s = sc
        while s is not None:
            if q is None and prefer_alias and name in s.aliases:
                return s.aliases[name]
            if q is not None:
                hits = [src for src in s.sources if src.alias == q]
                if hits:
                    cols = [c for c in hits[0].cols if c.name.lower() == name]
                    if cols:
                        return cols[0].orig, cols[0].lits
                    if name in ("rowid", "oid", "_rowid_"):
                        return frozenset(), frozenset()
                    self.unresolved(f"{e['q']}.{e['name']}: no such column of {e['q']}: name a column it holds")
                    return frozenset(), frozenset()
            else:
                cols = [c for src in s.sources for c in src.cols if c.name.lower() == name]
                if cols:
                    return (frozenset().union(*(c.orig for c in cols)), frozenset().union(*(c.lits for c in cols)))
                if name in s.aliases:
                    return s.aliases[name]
            s = s.parent
        if name in ("rowid", "oid", "_rowid_") and q is None:
            return frozenset(), frozenset()
        full = f"{e['q']}.{e['name']}" if e["q"] else e["name"]
        self.unresolved(f"the origin of column {full} cannot be resolved" +
                        (" (a double-quoted name that is no column; write text in single quotes)" if e["quoted"] else
                         ": name a column of the query's fixture tables or CTEs (qualify it with its table)"))
        return frozenset(), frozenset()

    # expressions ----------------------------------------------------------------------------------------------------
    def truth(self, e, sc, where):
        o, _l = self.expr(e, sc)
        self.num_use(e, sc, f"used as a truth value in {where}", o)

    def derived_number(self, e, sc, why, orig=frozenset(), explicit=False):
        """rc17 (review recheck v16, SQL F1): text computed from a declared text column (upper(code), a CTE column built
        from one) used as a number (arithmetic, a numeric function, a CAST to a number, a truth value) is refused, as
        the declared column itself is (numeric_use); a value already typed as a number is not. When a declared text
        column flows into the value directly (orig), numeric_use has already refused it with its own repair."""
        if any(o in self.declared and o not in self.numeric for o in orig):
            return
        if self.numeric_date_text(e, sc):
            return                                  # rc23 (B1): strftime('%Y', d) is digits: the year as a number
        if e is not None and self.taint(e, sc) and self.kind(e, sc) not in ("num", "null"):
            msg = (f"a text value computed from a text column is used as a number ({why}): SQLite then reads "
                   f"the text as a number (non-numeric text is 0); for a date part use strftime with numeric fields "
                   f"(CAST(strftime('%Y', d) AS INTEGER)); declare the column numeric if it is a quantity, or keep text "
                   f"operations on text")
            # rc23 (review recheck v22, B1): an explicit CAST of text derived from a text column (CAST(substr(d, 1, 4)
            # AS INTEGER)) is the analyst's own conversion: flagged (non-numeric text would give 0, which the
            # expected-result comparison shows on fixtures with such values); implicit use stays refused
            if explicit:
                self.flag("explicit-text-cast", msg)
            else:
                self.unresolved(msg)

    def mixed_use(self, e, sc, why, orig=frozenset(), prefer_alias=False):
        """rc18 (review recheck v17, SQL N1a/N1b; owner rulings 1, 2): a value that can be text or a number (COALESCE,
        IFNULL, CASE, IIF, a compound branch or VALUES column mixing them, json_extract, ->>) used where its type
        matters (arithmetic, a numeric function or aggregate, a printf number conversion, MIN/MAX, ORDER BY, GROUP BY,
        PARTITION BY, LIMIT) is refused. When a declared text column flows in directly (orig), numeric_use has
        refused it already with its own repair."""
        if e is None or any(o in self.declared and o not in self.numeric for o in orig):
            return
        if self.kind(e, sc, prefer_alias) == "mixed":
            self.unresolved(f"{_show(e)} can be text or a number (its branches, arguments or JSON value are not all "
                            f"one type) and is used where the type matters ({why}): make every branch the same type "
                            f"(quote or unquote the fallback, or CAST the whole expression)")

    def num_use(self, e, sc, why, orig):
        """rc18 (owner ruling 2): one call for every place SQLite reads a value as a number: the declared text column
        (numeric_use), text derived from one (derived_number) and a value that can be text or a number (mixed_use)."""
        self.numeric_use(orig, why)
        self.derived_number(e, sc, why, orig)
        self.mixed_use(e, sc, why, orig)
        self.unknown_use(e, sc, why, orig)
        if e is not None and _unwrap(e)["k"] == "lit" and _unwrap(e)["typ"] == "str":
            # rc19 (owner ruling: shrink the language): a quoted literal is never read as a number
            # rc22: a quoted name ('amount') read as 0 is a realistic quoting mistake: refused; numeric text ('5')
            # gives the number SQLite reads: flagged
            (self.flag if NUM_TEXT.match(_unwrap(e)["text"]) else (lambda _c, m: self.unresolved(m)))(
                "quoted-number", f"the quoted literal {_show(e)} is used as a number ({why}): SQLite reads text as a number "
                            f"(non-numeric text is 0); write the number without quotes, or name the column without "
                            f"quotes")
        elif e is not None and self.kind(e, sc) in ("text", "mixed") and not _value_names_a_column(e) \
                and not _has_nonnum_text(e):
            # rc22 (owner ruling: REFUSE and FLAG): text built from numeric-looking literals only (upper('2'),
            # '1' || '0') reads as the number it shows: flagged
            self.flag("literal-text-number", f"{_show(e)} names no column in its value and is text, used as a number "
                                             f"({why}): write the number without quotes")
        elif e is not None and self.kind(e, sc) in ("text", "mixed") and (not _value_names_a_column(e)
                                                                           or self.lit_text_value(e, sc)):
            # rc22 (review recheck v21, N1): also through a CTE / subquery column or a scalar subquery whose value is
            # literal text only (WITH w AS (SELECT CASE WHEN code = 'x' THEN 'amount' END AS v ...) SELECT sum(v))
            # rc21 (review recheck v20, A1): the VALUE must come from a column: sum(CASE WHEN code = 'x' THEN 'amount'
            # END) reads a column only in its condition and sums the text 'amount' as 0
            # rc20 (review recheck v19, N4; owner ruling: refuse the whole family): text computed from literals only
            # (trim('amount'), upper('2'), '1' || '0') used as a number is a quoting mistake or a hidden constant
            self.unresolved(f"{_show(e)} names no column in its value and is text, used as a number ({why}): SQLite "
                            f"reads text as a number (non-numeric text is 0); write the number without quotes, or name "
                            f"the column without quotes (in a CASE, in every THEN / ELSE branch: THEN amount, not "
                            f"THEN 'amount')")

    def unknown_use(self, e, sc, why, orig=frozenset(), prefer_alias=False):
        """rc19 (review recheck v18; owner ruling): a value whose type the check cannot prove, used where the type
        matters (a number site or an order site), is refused with its CAST repair."""
        if e is None or any(o in self.declared and o not in self.numeric for o in orig):
            return
        u = _unwrap(e)
        if u["k"] == "lit" and u["typ"] in ("str", "num", "kw"):
            return
        if self.kind(e, sc, prefer_alias) == "unknown":
            self.flag("unknown-type", f"{_show(e)} has a type the check cannot prove (an unknown function, a parameter, a blob "
                            f"or CAST AS BLOB) and is used where the type matters ({why}): CAST it to the type "
                            f"you mean: CAST({_show(e)} AS REAL) or CAST({_show(e)} AS TEXT)")

    @staticmethod
    def collate_message(e):
        """rc21 (review recheck v20, A6): the refusal names the repair that keeps the collation's meaning. NOCASE folds
        ASCII case (lower()), RTRIM ignores trailing spaces (rtrim()), BINARY is the default (delete it)."""
        x = _show(e["e"])
        coll = e.get("coll", "")
        head = f"COLLATE is not accepted ({x} COLLATE {coll.upper()}): "
        fn = {"nocase": "lower", "rtrim": "rtrim"}.get(coll)
        if _exact_expr(e["e"]) is None:
            head = f"COLLATE is not accepted (COLLATE {coll.upper()} after an expression starting {x[:40]!r}): "
        if fn and _exact_expr(e["e"]) is None:
            # rc22 (review recheck v21, N3): no executable text is written for an operand the message cannot reproduce
            # exactly (a window call, a CASE, a long expression); the repair is named in words
            what = "ASCII case" if coll == "nocase" else "trailing spaces"
            return head + (f"COLLATE {coll.upper()} ignores {what} when values are compared, grouped, deduplicated or "
                           f"sorted; wrap the whole expression it follows, exactly as written (window clause, CASE "
                           f"branches and all), in {fn}( ... ) there instead, and apply {fn}() to every value it is "
                           f"compared with; to output the key give that {fn}( ... ) expression an alias and group or "
                           f"order by the alias; where the value is only output, delete COLLATE {coll.upper()}")
        x = _exact_expr(e["e"]) or x
        if fn:
            what = "ASCII case" if coll == "nocase" else "trailing spaces"
            # rc21: the alias is a valid name for any operand (a column's own name + _k, else key_k)
            al = (x.split(".")[-1] + "_k") if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?", x) else "key_k"
            return head + (f"COLLATE {coll.upper()} ignores {what} when values are compared, grouped, deduplicated or "
                           f"sorted; write {fn}({x}) there instead and apply {fn}() to every value it is compared with "
                           f"({fn}({x}) = {fn}('...'), {fn}({x}) IN ({fn}('...'))); to output the key write {fn}({x}) "
                           f"AS {al} and group or order by that alias; where {x} is only output, delete "
                           f"COLLATE {coll.upper()} (it does not change the value)")
        if coll == "binary":
            return head + "BINARY is SQLite's default comparison: delete COLLATE BINARY"
        return head + (f"SQLite has no built-in collation {coll.upper()} (only NOCASE, RTRIM and BINARY): delete it, "
                       f"or use lower() (NOCASE) or rtrim() (RTRIM) as their messages say")

    @staticmethod
    def date_repair(e, name, mod, text):
        """rc20 (review recheck v19, N5): the refusal of a time-value modifier names the exact call to write instead:
        the same function, the format kept (strftime), the time value converted, every other modifier kept in order.
        'unixepoch': seconds become the Julian day 2440587.5 + seconds / 86400.0; 'julianday': a number is already read
        as a Julian day, so the modifier is dropped; 'auto' has no single meaning and gets both forms."""
        args = e["args"]
        ti = DATE_FUNCS[name] - 1
        if ti >= len(args):
            return f"{name}() uses the time-value modifier '{text}': keep times as ISO text (YYYY-MM-DD HH:MM:SS)"
        # rc21 (review recheck v20, A4): a repair is written only from exact operand text (_exact); a time value that
        # is an expression (a window or aggregate call, a CASE, a subquery, a quoted name) is first named in a CTE
        head = [_exact(x) for x in args[:ti]]
        rest = [_exact(x) for x in args[ti + 1:] if x is not mod]
        tv = _exact(args[ti])
        t = text.strip().lower()
        base = (f"{name}() uses the time-value modifier '{text}', which reinterprets the time value as a number "
                f"(keep times as ISO text YYYY-MM-DD HH:MM:SS where you can): ")
        if any(h is None for h in head + rest):
            return base + ("write the other arguments as literals or plain columns, then follow this message again")
        cte = tv is None
        if cte:
            tv = "t"
        def call(v):
            return f"{name}({', '.join(head + [v] + rest)})"
        if cte:
            pre = ("the time value is an expression: first name it in a CTE, copied exactly as you wrote it (OVER, "
                   "FILTER and DISTINCT included): WITH w AS (SELECT ..., <the time value> AS t FROM ...) SELECT ... "
                   "FROM w; then ")
            base = base + pre
        if t == "unixepoch":
            return base + f"for epoch seconds write {call(f'2440587.5 + ({tv}) / 86400.0')}"
        if t == "julianday":
            return base + f"a number is already read as a Julian day: write {call(tv)}"
        return base + (f"'auto' guesses the unit; say which: for epoch seconds write "
                       f"{call(f'2440587.5 + ({tv}) / 86400.0')}, for a Julian day write {call(tv)}")

    def order_use(self, e, sc, why, cols=None, prefer_alias=False):
        """rc18 (owner ruling 2): an ORDER BY, GROUP BY or PARTITION BY term that can be text or a number sorts or
        groups by storage class: refused. A number literal names an output column (cols)."""
        u = _unwrap(e)
        if cols is not None and not (u["k"] == "lit" and u["typ"] == "num") and not _row_dependent(e):
            # rc20 (review recheck v19, N1; owner ruling: refuse the whole family): a term that names no column (+1, -1,
            # 1 + 0, CAST(1 AS INTEGER), 'x', NULL, random()) is a position or a constant, never a sort or group key
            # rc22 (owner ruling: REFUSE and FLAG): a term holding a quoted name (GROUP BY 'code', ORDER BY
            # 'amount') is the realistic quoting mistake (one group, scan order): refused; other constants are flagged
            (self.unresolved if _has_nonnum_text(e) else (lambda m: self.flag("constant-term", m)))(
                            f"{why} {_show(e)} names no column (SQLite reads an integer term, signed or not, as an output "
                            f"position, and any other constant, an uncorrelated subquery included, is the same for "
                            f"every row, so LIMIT then picks rows by scan order): write the column (its name or "
                            f"expression) instead; for a correlated subquery name the outer column with its table "
                            f"(o.id, not id)")
            return
        if u["k"] == "lit" and u["typ"] == "num":
            if cols is not None:
                # rc19 (review recheck v18, F1; owner ruling: shrink the language): a positional term ((1) included)
                self.flag("positional-term", f"{why} {_show(e)} names an output column by its position: write the column (its name "
                                f"or expression) instead of its number")
            return
        self.mixed_use(e, sc, why, prefer_alias=prefer_alias)
        self.unknown_use(e, sc, why, prefer_alias=prefer_alias)

    def dedup_use(self, cols, why):
        """rc19 (owner ruling): DISTINCT, UNION / INTERSECT / EXCEPT and count(DISTINCT ...) compare values the way
        ORDER BY does: a column that can be text or a number (or whose type the check cannot prove) is refused."""
        for i, c in enumerate(cols):
            kd = self.col_kind(c)
            if kd in ("mixed", "unknown"):
                (self.unresolved if kd == "mixed" else (lambda m: self.flag("unknown-type", m)))(f"column {i + 1} ({c.name}) "
                                f"{'can be text or a number' if kd == 'mixed' else 'has a type the check cannot prove'} "
                                f"and is deduplicated by {why}: 0 and '0' stay apart; make every branch the same type "
                                f"(quote or unquote the fallback, or CAST it)")

    def alias_clash(self, e, sc, aliases_exprs, why):
        """rc19 (owner ruling: shrink the language): a GROUP BY / ORDER BY name that is both an output alias and an
        input column is ambiguous (SQLite resolves GROUP BY to the input column, ORDER BY to the alias): refused."""
        stack = [e]
        while stack:
            x = stack.pop()
            if not isinstance(x, dict):
                continue
            if x.get("k") == "col" and x.get("q") is None:
                nm = x["name"].lower()
                if nm in aliases_exprs:
                    ae = _strip_brackets(aliases_exprs[nm])       # rc20: a COLLATE wrapper is not the same column
                    same = ae.get("k") == "col" and ae["name"].lower() == nm
                    inputs = [c for src in sc.sources for c in src.cols if c.name.lower() == nm]
                    if inputs and not same:
                        # rc22 (review recheck v21, N2): renaming the alias alone keeps the input column; the message
                        # names both meanings
                        ex = _exact_expr(aliases_exprs[nm])
                        # rc23 (review recheck v22, F4a): in ORDER BY SQLite reads the alias, as the author usually
                        # means; the input-column twin shows on mixed-case fixtures: flagged. GROUP BY stays refused.
                        (self.unresolved if why != "ORDER BY" else (lambda m: self.flag("alias-order", m)))(f"{why} names {x['name']}, which is both an output alias and an input column "
                                        f"(SQLite reads it as the {'input column' if why == 'GROUP BY' else 'alias'} "
                                        f"here): rename the alias (e.g. AS {x['name']}_out), then write the term for "
                                        f"the value you mean: to {why.split()[0].lower()} by the input column keep "
                                        f"{x['name']} in it; to {why.split()[0].lower()} by the output value replace "
                                        f"{x['name']} in the term with the alias's expression "
                                        + (f"({ex})" if ex else "(exactly as written in the select list)"))
                continue
            if x.get("k") in ("subq", "exists"):
                continue
            stack.extend(_children(x))           # rc21 (review recheck v20, A5): CASE arms (pairs) included

    def expr(self, e, sc, prefer_alias=False):
        """(origins, literal spans) flowing out of the expression; records numeric uses and probe literals."""
        k = e["k"]
        E = frozenset()
        N = frozenset({NUMX})                    # rc15: a computed number keeps its kind through CTEs and subqueries
        if k == "lit":
            if e["typ"] == "str" and NUM_TEXT.match(e["text"]):
                return E, frozenset({e["span"]})
            return (N, E) if e["typ"] == "num" else (E, E)
        if k == "col":
            return self.lookup(e, sc, prefer_alias)
        if k == "origin":                        # rc14: one column of a subquery opposite a row value
            return e["orig"], e["lits"]
        if k == "wrap":
            if e.get("why") == "collate":
                # rc20 (review recheck v19, N1; owner ruling: refuse the whole construct family): a collation changes how
                # values compare, group and sort, and an alias or GROUP BY can silently drop it
                self.flag("collate", self.collate_message(e))
            return self.expr(e["e"], sc, prefer_alias)
        if k == "neg":
            o, l = self.expr(e["e"], sc)
            self.num_use(e["e"], sc, f"unary '{e['op']}'", o)
            self.combine([(o, l)])
            return N, E
        if k == "arith":
            fl = [self.expr(e["l"], sc), self.expr(e["r"], sc)]
            for x, (o, _l) in zip((e["l"], e["r"]), fl):
                self.num_use(x, sc, f"'{e['op']}'", o)
            self.combine(fl)
            return N, E
        if k == "cmp":
            # rc16 (review recheck v15, SQL N2): redundant brackets are stripped on both sides first
            if _unwrap(e["l"])["k"] == "row" or _unwrap(e["r"])["k"] == "row":
                # rc14 (review recheck v13, SQL): a scalar subquery opposite a row value supplies one value per column
                def side(x):
                    x = _unwrap(x)               # rc15 (review recheck v14, SQL A3): ((SELECT a, b ...)) is the same subquery
                    if x["k"] == "row":
                        return x["items"]
                    if x["k"] == "subq":
                        self.no_star(x, "a row comparison")
                        return self.sub_cols(x["sel"], sc)
                    return [x]
                ls, rs = side(e["l"]), side(e["r"])
                if len(ls) != len(rs):
                    self.unresolved("row values of different sizes are compared: give both the same number of values")
                for a, b in zip(ls, rs):
                    self.expr({"k": "cmp", "op": e["op"], "l": a, "r": b}, sc)
                return E, E
            self.no_star(e["l"], "a comparison")
            self.no_star(e["r"], "a comparison")
            fl = [self.expr(e["l"], sc), self.expr(e["r"], sc)]
            if e["op"] in ORDER_OPS:
                ns = [self.numeric_side(e["l"], fl[0][0]), self.numeric_side(e["r"], fl[1][0])]
                for (x, (o, _l)), other in zip(zip((e["l"], e["r"]), fl), reversed(ns)):
                    if other and not self.numeric_date_text(x, sc):
                        self.numeric_use(o, f"'{e['op']}' with a number")
            # rc14: equality with a NUMERIC-affinity operand reads the text as a number; rc16 (review recheck v15, SQL
            # N1): any comparison of text with an operand that is not provably text is refused (rc17: same_type)
            # rc17 (review recheck v16, SQL F1): one same-type rule for every operator (same_type)
            self.same_type(f"'{e['op']}'", self.side(e["l"], fl[0][0], sc), self.side(e["r"], fl[1][0], sc),
                           order=e["op"] in ORDER_OPS)
            self.combine(fl)
            return E, E
        if k == "between":
            parts = [e["e"], e["lo"], e["hi"]]
            for x in parts:
                self.no_star(x, "BETWEEN")
            fl = [self.expr(x, sc) for x in parts]
            if any(self.numeric_side(x, f[0]) for x, f in zip(parts, fl)):
                for x, (o, _l) in zip(parts, fl):
                    if not self.numeric_date_text(x, sc):
                        self.numeric_use(o, "BETWEEN with a number")
            sides = [self.side(x, f[0], sc) for x, f in zip(parts, fl)]       # rc16: typed like an ordering
            # rc17 (review recheck v16, SQL F1): the same-type rule, whatever the bounds are (upper(code) BETWEEN 1 AND 9)
            self.same_type("BETWEEN", sides[0], sides[1], order=True)
            self.same_type("BETWEEN", sides[0], sides[2], order=True)
            self.combine(fl)
            return E, E
        if k == "in":
            # rc13 (review recheck v12, SQL): a row value on the left is resolved column by column and matched by
            # position with each list row, the subquery's columns or the table's columns
            # rc14 (review recheck v13, SQL sweep): each pair keeps its expression, so an IN between a text column and a
            # NUMERIC-affinity operand (a number column or a subquery returning one) is a numeric read
            self.no_star(e["e"], "IN")
            if e["sel"] is not None:
                self.no_star({"k": "subq", "sel": e["sel"]}, "IN")
            le = _unwrap(e["e"])                 # rc16 (review recheck v15, SQL N2): ((a, b)) IN ... is (a, b) IN ...
            lnodes = le["items"] if le["k"] == "row" else [e["e"]]
            lefts = [(x, self.expr(x, sc)) for x in lnodes]
            rights = []
            if e["items"] is not None:
                for it in e["items"]:
                    self.no_star(it, "IN")
                    iu = _unwrap(it)
                    rights.append([(x, self.expr(x, sc)) for x in (iu["items"] if iu["k"] == "row" else [it])])
            elif e["sel"] is not None:
                rights.append([(n, (n["orig"], n["lits"])) for n in self.sub_cols(e["sel"], sc)])
            else:
                fake = {"k": "table", "name": e["table"], "args": None, "alias": None}
                tmp = []
                self.source(fake, sc, sc.ctes, tmp)
                if tmp:
                    rights.append([({"k": "origin", "orig": c.orig, "lits": c.lits, "srcs": None,
                                     "kind": self.col_kind(c), "dt": self.col_dt(c)}, (c.orig, c.lits))
                                   for c in tmp[0].cols])
            for r in rights:
                if len(r) != len(lefts):
                    self.unresolved(f"IN compares {len(lefts)} value(s) with {len(r)}: give both sides the same number "
                                    f"of columns")
                    continue
                for (an, a), (bn, b) in zip(lefts, r):
                    # rc16 (review recheck v15, SQL N1): typed like '=' (rc17: same_type)
                    self.same_type("IN", self.side(an, a[0], sc), self.side(bn, b[0], sc))
                    self.combine([a, b])
            return E, E
        if k == "like":
            self.expr(e["l"], sc)
            self.expr(e["r"], sc)
            if e["esc"] is not None:
                self.expr(e["esc"], sc)
            return E, E
        if k == "isnull":
            self.expr(e["e"], sc)
            return E, E
        if k == "logic":
            for a in e["args"]:
                o, _l = self.expr(a, sc)
                self.num_use(a, sc, f"used as a truth value with {e['op'].upper()}", o)
            return E, E
        if k == "concat":
            for a in e["args"]:
                self.expr(a, sc)
            return E, E
        if k == "row":
            fl = [self.expr(it, sc) for it in e["items"]]
            return frozenset().union(*(o for o, _l in fl)), frozenset().union(*(l for _o, l in fl))
        if k == "case":
            base = self.expr(e["base"], sc) if e["base"] is not None else None
            outs = []
            for c, t in e["whens"]:
                if base is not None:
                    # rc15 (review recheck v14, SQL A2 sibling): CASE x WHEN y compares x = y, typed like '='
                    self.no_star(e["base"], "CASE")
                    self.no_star(c, "CASE")
                    cw = self.expr(c, sc)
                    # rc16 (review recheck v15, SQL N1): typed like '=' (rc17: same_type)
                    self.same_type("CASE ... WHEN", self.side(e["base"], base[0], sc), self.side(c, cw[0], sc))
                    self.combine([base, cw])
                else:
                    self.truth(c, sc, "CASE WHEN")
                outs.append(self.expr(t, sc))
            if e["else"] is not None:
                outs.append(self.expr(e["else"], sc))
            return frozenset().union(*(o for o, _l in outs)), frozenset().union(*(l for _o, l in outs))
        if k == "cast":
            o, l = self.expr(e["e"], sc)
            if not _value_names_a_column(e["e"]) and not _is_null(e["e"]):
                # rc20 (review recheck v19, N4; owner ruling: refuse the whole family): a CAST of a value that names no
                # column (CAST('amount' AS REAL) is 0) is a quoting mistake or a constant written the long way
                # rc22: a quoted name cast to a number (CAST('amount' AS REAL) is 0) is refused; any other column-free
                # CAST is flagged (N6: for a conditional value, drop the CAST and write the branch literals as numbers)
                _txt = any(x in e["typ"] for x in NUMERIC_TYPES) and self.kind(e["e"], sc) in ("text", "mixed") \
                    and not _numeric_text_only(e["e"])
                # rc22 (review recheck v21, N6): a CAST of numbers only (CAST(CASE WHEN amount > 1 THEN 1 END AS REAL))
                # gives exactly those numbers: it passes
                _numv = self.kind(e["e"], sc) in ("num", "null") or _numeric_strftime(e["e"])     # rc23 (F4c)
                (self.unresolved if _txt else (lambda m: None) if _numv else (lambda m: self.flag("column-free-cast", m)))(
                    f"{_show(e)} casts a value that names no column: write the value as a literal of the "
                    f"type you mean (5, not CAST('5' AS REAL)); for a conditional value drop the CAST and write each "
                    f"THEN / ELSE literal as the type you mean (CASE WHEN amount > 1 THEN 1.0 END); a quoted name is "
                    f"text, not a column: name the column without quotes")
            if any(x in e["typ"] for x in NUMERIC_TYPES):
                # rc18: a CAST is the explicit conversion the mixed-type repair asks for, so a mixed value may be cast;
                # a declared text column or text derived from one is still refused (a code is not a quantity)
                self.numeric_use(o, f"CAST to {e['typ']}")
                self.derived_number(e["e"], sc, f"CAST to {e['typ']}", o, explicit=True)
                if _value_names_a_column(e["e"]) and self.lit_text_value(e["e"], sc):
                    # rc23 (review recheck v22, F2): the N1 marker holds under a CAST too: WITH w AS (SELECT CASE WHEN
                    # code = 'x' THEN 'amount' END AS v ...) SELECT sum(CAST(v AS REAL)) sums 'amount' as 0
                    self.unresolved(f"{_show(e)} casts {_show(e['e'])}, whose value is literal text only, to a number: "
                                    f"SQLite reads non-numeric text as 0; name the column without quotes where the value "
                                    f"is built")
                self.combine([(o, l)])
                return frozenset({NUMX}), E
            if "CHAR" in e["typ"] or "CLOB" in e["typ"] or "TEXT" in e["typ"]:
                return o, E
            return o, l
        if k == "subq":
            cols = self.select(e["sel"], sc, sc.ctes)
            return (cols[0].orig, cols[0].lits) if cols else (E, E)
        if k == "exists":
            self.select(e["sel"], sc, sc.ctes)
            return E, E
        if k == "func":
            return self.func(e, sc)
        self.unresolved(f"unsupported expression {k}: rewrite it with ordinary SQLite expressions")
        return E, E

    def func(self, e, sc):
        E = frozenset()
        name = e["name"]
        fl = [self.expr(a, sc) for a in e["args"]]
        for t in e.get("aorder", []):
            self.expr(t, sc)
        if e["filter"] is not None:
            self.truth(e["filter"], sc, "FILTER")
        if e["over"] is not None:
            self.window(e["over"], sc)
        for t in e.get("aorder", []):
            self.order_use(t, sc, f"ORDER BY inside {name.upper()}()")
        is_agg = name in AGG_FUNCS and not (name in ("min", "max") and len(e["args"]) != 1)
        if is_agg and e["args"] and _unwrap(e["args"][0])["k"] == "lit":
            # rc19 (owner ruling: shrink the language): an aggregate over a literal (count(1), sum(1), sum('amount'))
            # rc22: an aggregate over a quoted name (sum('amount')) is refused; count(1), sum(1) are flagged
            _u0 = _unwrap(e["args"][0])
            # rc23 (review recheck v22): count('amount') counts NULL amounts too: a quoting mistake, refused like sum()
            (self.unresolved if (_u0["typ"] == "str" and not NUM_TEXT.match(_u0["text"]))
             else (lambda m: self.flag("literal-aggregate", m)))(
                f"{name.upper()}() is applied to the literal {_show(e['args'][0])}: write count(*) to count "
                f"rows, or name the column without quotes")
        elif is_agg and e["args"] and not _names_a_column(e["args"][0]):
            # rc20 (review recheck v19, N4; owner ruling: refuse the whole family): an aggregate over any value that
            # names no column (sum(trim('amount')), sum(CAST('amount' AS REAL)), count(1 + 0))
            _tx = self.kind(e["args"][0], sc) in ("text", "mixed") and not _numeric_text_only(e["args"][0]) \
                and (name != "count" or _has_nonnum_text(e["args"][0]))     # rc23: count(NULLIF('code', ''))
            (self.unresolved if _tx else (lambda m: self.flag("column-free-aggregate", m)))(
                f"{name.upper()}() is applied to {_show(e['args'][0])}, which names no column: write "
                f"count(*) to count rows, or name the column without quotes")
        if is_agg and e.get("distinct") and e["args"]:
            self.dedup_use([_Col(_show(e["args"][0]), fl[0][0], fl[0][1], self.kind(e["args"][0], sc),
                                 self.taint(e["args"][0], sc))], f"{name.upper()}(DISTINCT ...)")   # rc19 (owner ruling)
        if name in DATE_FUNCS:
            # rc19 (review recheck v18, F2; owner ruling: shrink the language): date modifiers are literals, and the
            # time-value modifiers that reinterpret the time value as a number are refused
            for a in e["args"][DATE_FUNCS[name]:]:
                u = _unwrap(a)
                if not (u["k"] == "lit" and u["typ"] == "str"):
                    self.flag("date-modifier", f"{name}() has a modifier that is not a literal ({_show(a)}): write each "
                              f"modifier as a quoted literal, e.g. '+1 day'; for a per-row number of days write the "
                              f"arithmetic on the Julian day instead: date(julianday(start_date) + duration) (the same date for a "
                              f"whole number of days of 0 or more; for a negative number it gives the earlier date, where "
                              f"'+' || duration || ' days' gives NULL)")
                elif u["text"].strip().lower() in TIME_VALUE_MODIFIERS:
                    self.flag("time-value-modifier", self.date_repair(e, name, a, u["text"]))
        # rc18 (owner ruling 2): arguments SQLite reads as numbers outside NUMERIC_FUNCS (substr start/length, ntile,
        # char, nth_value / lag / lead offsets, likelihood)
        pos = NUM_ARG_POS.get(name)
        if pos is not None:
            for i, (a, (o, _l)) in enumerate(zip(e["args"], fl)):
                if pos == "*" or i in pos:
                    self.num_use(a, sc, f"{name.upper()}() argument {i + 1}", o)
        if name in NUMERIC_FUNCS:
            for a, (o, _l) in zip(e["args"], fl):
                self.num_use(a, sc, f"{name.upper()}()", o)
            self.combine(fl)
            return frozenset({NUMX}), E
        if name in FORMAT_FUNCS:
            fmt = e["args"][0] if e["args"] else None
            if not (fmt and fmt["k"] == "lit" and fmt["typ"] == "str"):
                for a, (o, _l) in zip(e["args"][1:], fl[1:]):
                    self.num_use(a, sc, f"{name}() with a computed format", o)
                return E, E
            i = 1
            for conv, stars in _fmt_convs(fmt["text"]):
                for _s in range(stars):
                    if i < len(fl):
                        self.num_use(e["args"][i], sc, f"{name}() width or precision '*'", fl[i][0])
                    i += 1
                if conv == "%":
                    continue
                if i < len(fl) and conv not in TEXT_CONVERSIONS:
                    # rc18 (review recheck v17, SQL N1b): derived text and mixed values too, not only declared columns
                    self.num_use(e["args"][i], sc, f"{name}() conversion %{conv}", fl[i][0])
                    self.combine([fl[i]])
                i += 1
            return E, E
        if name in ("min", "max") and len(e["args"]) >= 2:
            # rc18 (owner ruling 1): the multi-argument MIN/MAX compares its arguments
            for a, f in zip(e["args"][1:], fl[1:]):
                self.same_type(f"{name.upper()}() arguments", self.side(e["args"][0], fl[0][0], sc), self.side(a, f[0], sc))
        elif name in ("min", "max") and len(e["args"]) == 1:
            self.mixed_use(e["args"][0], sc, f"{name.upper()}()")          # rc18: the aggregate orders its values
            self.unknown_use(e["args"][0], sc, f"{name.upper()}()", fl[0][0] if fl and fl[0] else frozenset())  # rc19
        if name == "nullif" and len(e["args"]) == 2:
            # rc18 (owner ruling 1): NULLIF(a, b) compares a = b
            self.same_type("NULLIF()", self.side(e["args"][0], fl[0][0], sc), self.side(e["args"][1], fl[1][0], sc))
        if name in FLOW_ALL and not (name in ("min", "max") and e["over"] is None and len(fl) == 0):
            return frozenset().union(*(o for o, _l in fl)) if fl else E, frozenset().union(*(l for _o, l in fl)) if fl else E
        if name in ("lag", "lead") and len(fl) >= 3:
            # rc17 (review recheck v16, SQL F1): the default is a value of the result too, and must be the value's type
            self.same_type(f"{name}() default", self.side(e["args"][0], fl[0][0], sc),
                           self.side(e["args"][2], fl[2][0], sc))
            return fl[0][0] | fl[2][0], fl[0][1] | fl[2][1]
        if name in FLOW_FIRST and fl:
            return fl[0]
        if name in FLOW_IIF_TAIL and len(fl) >= 2:
            self.num_use(e["args"][0], sc, f"used as a truth value in {name.upper()}()", fl[0][0])
            rest = fl[1:]
            return frozenset().union(*(o for o, _l in rest)), frozenset().union(*(l for _o, l in rest))
        if name in NUMBER_RESULT_FUNCS:           # rc15: count(), length(), row_number() ... return a number
            return frozenset({NUMX}), E
        return E, E


def analyze(sql, tables, declared=None, typing=None):
    a = Analyzer(sql, tables, declared, typing)
    try:
        tree = parse(sql)
    except Unreadable as ex:
        return {"problems": [f"the type check cannot read the query ({ex}): rewrite that part with the SQLite SELECT "
                             f"syntax listed in docs/gates.md (SQL type check), e.g. move it into a CTE"],
                "text_uses": [], "literals": [], "flags": []}
    except RecursionError:
        return {"problems": ["the type check cannot read the query (nested too deeply): split it into CTEs"],
                "text_uses": [], "literals": [], "flags": []}
    a.select(tree, None, {})
    return {"problems": list(dict.fromkeys(a.problems)), "text_uses": list(dict.fromkeys(a.text_uses)),
            "literals": sorted(a.literals), "flags": list(dict.fromkeys(a.flags))}
