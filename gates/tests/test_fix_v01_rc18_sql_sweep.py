"""rc18 (review recheck v17, SQL N1a / N1b; owner rulings 1 and 2): generated sweeps of the mixed-type rule and the
derived-text number rule.

Operand classes (each written directly on the fixture table and again as a CTE column):
  MIXED   - a value that can be text or a number: COALESCE / IFNULL / CASE / IIF with a text and a number branch,
            json_extract(), ->>, and coalesce(code, 0) (from the declared text column);
  DERIVED - text computed from the declared text column code: upper(), lower(), trim(), replace(), substr(), ||;
  NUMBER  - controls: a number column, coalesce(amount, 0), length(code), abs(amount);
  TEXT    - controls for the order sites: code, upper(code), coalesce(code, '').
Sites:
  NUMBER_SITES - every place SQLite reads a value as a number: arithmetic, unary minus, numeric functions and
                 aggregates, printf / format number conversions (%d %i %u %f %e %E %g %G %x %X %o %c-free), the
                 printf '*' width, substr start, char(), ntile(), truth values (WHERE, iif, AND), LIMIT;
  ORDER_SITES  - ORDER BY, GROUP BY, PARTITION BY, a window ORDER BY, MIN/MAX of one argument;
  COMPARE_SITES - the 13 comparison sites of the rc17 sweep against a number and a text operand.
Expected (computed here from the class, not from the gate): MIXED is refused at every site; DERIVED is refused at
every number site (not at order sites: text order is correct for text); NUMBER passes number and order sites; TEXT
passes order sites. An allowed query must run on the fixture. Tests marked rc17-fail fail on rc17 (901f702) and pass
on rc18."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


T = {"o": _t(["id", "code", "amount"], [["a", "5", "10"], ["b", "Z", "3"], ["c", "010", "10"], ["d", "10", "1"],
                                         ["e", "7", ""]])}
NUM, TXT = ["o.amount"], ["o.id", "o.code"]
TYPE_MSG = ("computed from a text column", "declared as text but used as a number", "text is compared",
            "can be text or a number", "type the check cannot prove", "not provably text",
            # rc20 (review recheck v19, N1 / N4): a column-free value (literal JSON) at an order or number site is
            # refused as a constant term or column-free value
            "names no column")

MIXED = ["coalesce(amount, '0')", "ifnull(amount, '-')", "CASE WHEN amount > 1 THEN amount ELSE 'n' END",
         "iif(amount > 1, amount, 'n')", "json_extract('{\"a\": 1}', '$.a')", "('{\"a\": 1}' ->> '$.a')",
         "coalesce(code, 0)", "CASE amount WHEN 1 THEN 'one' ELSE 2 END"]
DERIVED = ["upper(code)", "lower(code)", "trim(code)", "replace(code, 'a', 'b')", "substr(code, 1)", "(code || '')"]
NUMBER = ["amount", "coalesce(amount, 0)", "length(code)", "abs(amount)"]
TEXT = ["code", "upper(code)", "coalesce(code, '')"]

NUMBER_SITES = {
    "plus": "SELECT {x} + 1 FROM {src}", "times": "SELECT 2 * {x} FROM {src}", "minus": "SELECT -{x} FROM {src}",
    "abs": "SELECT abs({x}) FROM {src}", "round": "SELECT round({x}, 1) FROM {src}",
    "sum": "SELECT sum({x}) FROM {src}", "avg": "SELECT avg({x}) FROM {src}", "total": "SELECT total({x}) FROM {src}",
    "printf %d": "SELECT printf('%d', {x}) FROM {src}", "printf %i": "SELECT printf('%i', {x}) FROM {src}",
    "printf %u": "SELECT printf('%u', {x}) FROM {src}", "printf %f": "SELECT printf('%.2f', {x}) FROM {src}",
    "printf %e": "SELECT printf('%e', {x}) FROM {src}", "printf %E": "SELECT printf('%E', {x}) FROM {src}",
    "printf %g": "SELECT printf('%g', {x}) FROM {src}", "printf %G": "SELECT printf('%G', {x}) FROM {src}",
    "printf %x": "SELECT printf('%x', {x}) FROM {src}", "printf %X": "SELECT printf('%X', {x}) FROM {src}",
    "printf %o": "SELECT printf('%o', {x}) FROM {src}", "format %d": "SELECT format('%d', {x}) FROM {src}",
    "printf width *": "SELECT printf('%*d', {x}, 1) FROM {src}", "substr start": "SELECT substr('abcdef', {x}) FROM {src}",
    "char": "SELECT char({x}) FROM {src}", "ntile": "SELECT ntile({x}) OVER (ORDER BY id) FROM {src}",
    "where truth": "SELECT id FROM {src} WHERE {x}", "iif truth": "SELECT iif({x}, 1, 0) FROM {src}",
    "and truth": "SELECT id FROM {src} WHERE {x} AND 1",
}
ORDER_SITES = {
    "order by": "SELECT id FROM {src} ORDER BY {x}", "group by": "SELECT count(*) FROM {src} GROUP BY {x}",
    "partition by": "SELECT row_number() OVER (PARTITION BY {x}) FROM {src}",
    "window order by": "SELECT row_number() OVER (ORDER BY {x}) FROM {src}",
    "min": "SELECT min({x}) FROM {src}", "max": "SELECT max({x}) FROM {src}",
}
COMPARE_SITES = ("=", "==", "!=", "<>", "<", "<=", ">", ">=", "IS", "IS NOT", "BETWEEN", "IN", "CASE")


def forms(x, tmpl):
    """the query with the operand written directly, and again through a CTE column v"""
    direct = tmpl.format(x=x, src="o")
    cte = "WITH w AS (SELECT id, code, amount, " + x + " AS v FROM o) " + tmpl.format(x="v", src="w")
    return [direct, cte]


def compare(x, opnd, site):
    if site == "BETWEEN":
        e = f"{x} BETWEEN {opnd} AND {opnd}"
    elif site == "IN":
        e = f"{x} IN ({opnd})"
    elif site == "CASE":
        e = f"CASE {x} WHEN {opnd} THEN 1 ELSE 0 END"
    else:
        e = f"{x} {site} {opnd}"
    return f"SELECT ({e}) AS r FROM o"


class Sweep(unittest.TestCase):
    def judge(self, cases):
        bad, n = [], 0
        for q, refuse in cases:
            n += 1
            h, p = R22.sql_run(q, T, NUM, TXT)
            typed = h is None and any(m in (p or "") for m in TYPE_MSG)
            if refuse and not typed:
                bad.append(("should be refused", q, (p or "")[:120]))
            if not refuse and h is None:
                bad.append(("should pass and run", q, (p or "")[:160]))
        return bad, n

    def test_mixed_is_refused_at_every_number_and_order_site(self):                      # rc17-fail
        cases = [(q, True) for x in MIXED for s in list(NUMBER_SITES.values()) + list(ORDER_SITES.values())
                 for q in forms(x, s)]
        bad, n = self.judge(cases)
        self.assertGreaterEqual(n, len(MIXED) * (len(NUMBER_SITES) + len(ORDER_SITES)) * 2)
        self.assertEqual(bad, [])

    def test_mixed_is_refused_at_every_comparison_site(self):                             # rc17-fail
        cases = [(compare(x, o, s), True) for x in MIXED for o in ("5", "'x'") for s in COMPARE_SITES]
        bad, n = self.judge(cases)
        self.assertEqual(n, len(MIXED) * 2 * len(COMPARE_SITES))
        self.assertEqual(bad, [])

    def test_derived_text_is_refused_at_every_number_site(self):                          # rc17-fail
        cases = [(q, True) for x in DERIVED for s in NUMBER_SITES.values() for q in forms(x, s)]
        bad, _n = self.judge(cases)
        self.assertEqual(bad, [])

    def test_numbers_pass_every_number_and_order_site(self):
        cases = [(q, False) for x in NUMBER for s in list(NUMBER_SITES.values()) + list(ORDER_SITES.values())
                 for q in forms(x, s)]
        bad, _n = self.judge(cases)
        self.assertEqual(bad, [])

    def test_text_and_derived_text_pass_every_order_site(self):
        cases = [(q, False) for x in TEXT + DERIVED for s in ORDER_SITES.values() for q in forms(x, s)]
        bad, _n = self.judge(cases)
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
