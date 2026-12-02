"""rc24: ordered comparisons and code-fixture clearance lifecycle.

Rows are synthetic. Code integration replaces only the process-tracing boundary;
SQL execution, fixture validation, flag records, hashing, and close checks are real.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gates import check_contract as CC, close as CLOSE, sql_preflight as SP
from gates.common import Gate, sha256_file


class Contract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='rc24-contract-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.version = 0

    def write(self, path, value):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value) if isinstance(value, (dict, list)) else value)
        return {'path': path, 'sha256': sha256_file(str(p))}

    def sql_check(self, query, expected, ordered=True, inputs='amount,code\n2,b\n10,A\n'):
        inp = self.write('fixtures/in.csv', inputs)
        empty = self.write('fixtures/empty.csv', 'amount,code\n')
        exp = self.write('fixtures/expected.csv', expected)
        exp0 = self.write('fixtures/expected_empty.csv', expected.splitlines()[0] + '\n')
        cols = expected.splitlines()[0].split(',')
        x = {'columns': cols, 'kind': 'check', 'numeric_columns': ['o.amount'], 'text_columns': ['o.code'],
             'numeric_output_columns': [], 'text_output_columns': cols,
             'fixture_runs': [{'tables': {'o': inp}, 'expected': exp}, {'tables': {'o': empty}, 'expected': exp0}]}
        if ordered is not None:
            x['ordered_output'] = ordered
        flags = []
        problem = CC.sql_result_problem(str(self.root), x, query, 'producers/report.sql', flags)
        return problem, flags

    def test_ordered_alias_order_twin(self):  # rc23-fail
        problem, flags = self.sql_check('SELECT CAST(amount AS TEXT) AS amount FROM o ORDER BY amount', 'amount\n2\n10\n')
        self.assertIn('differs from the expected result', problem)
        self.assertTrue(any('alias-order' in f for f in flags))

    def test_ordered_position_twin(self):  # rc23-fail
        problem, flags = self.sql_check('SELECT code, CAST(amount AS TEXT) AS amount FROM o ORDER BY 1', 'code,amount\nb,2\nA,10\n')
        self.assertIn('differs from the expected result', problem)
        self.assertTrue(any('positional-term' in f for f in flags))

    def test_ordered_collation_twin(self):  # rc23-fail
        problem, flags = self.sql_check('SELECT code FROM o ORDER BY code COLLATE NOCASE', 'code\nB\na\n', inputs='amount,code\n2,a\n10,B\n')
        self.assertIn('differs from the expected result', problem)
        self.assertTrue(any('collate' in f for f in flags))

    def test_ordered_correct_controls(self):
        for query, expected in (
            ('SELECT CAST(amount AS TEXT) AS amount FROM o ORDER BY o.amount', 'amount\n2\n10\n'),
            ('SELECT code, CAST(amount AS TEXT) AS amount FROM o ORDER BY o.amount', 'code,amount\nb,2\nA,10\n'),
            ('SELECT code FROM o ORDER BY code', 'code\nA\nb\n'),
        ):
            self.assertIsNone(self.sql_check(query, expected)[0])

    def test_unordered_controls(self):
        for ordered in (None, False):
            self.assertIsNone(self.sql_check('SELECT code FROM o ORDER BY code DESC', 'code\nA\nb\n', ordered)[0])

    def test_ordered_output_boolean_validation(self):  # rc23-fail
        for value in ('true', 1, 0, None, [], {}):
            for fn, args in ((CC.sql_result_problem, ('SELECT 1', 'q.sql')), (CC.code_result_problem, ('', 'p.py'))):
                self.assertEqual(fn(str(self.root), {'ordered_output': value}, *args), 'ordered_output must be a boolean')

    def code_project(self, ordered=True):
        body = ("import csv, os\np=os.environ['GATE_TABLE_o']\np=os.path.abspath(p)\n"
                "with open(p) as f:\n rows=sorted(row['code'] for row in csv.DictReader(f))\n"
                "with open(os.environ['GATE_OUTPUT'], 'w') as f:\n"
                " writer=csv.writer(f)\n writer.writerow(['code'])\n writer.writerows([v] for v in rows)\n")
        self.write('producers/report.py', body)
        self.write(SP.FEASIBILITY, {'questions': [{'structure': [{'table': 'o', 'column': 'code'}]}]})
        runs = []
        for suffix, content in (('full', 'code\nB\na\n'), ('empty', 'code\n')):
            runs.append({'tables': {'o': self.write(f'fixtures/in_{suffix}.csv', content)},
                         'output': self.write(f'fixtures/out_{suffix}.csv', content),
                         'expected': self.write(f'fixtures/exp_{suffix}.csv', content), 'producer_sha256': 'trace-sha'})
        x = {'id': 'C1', 'rule': 'Report codes in the required order', 'kind': 'check', 'stage': '3',
             'scope': 'fixtures', 'consumer': 'reviewer', 'failing_example': 'wrong order', 'columns': ['code'],
             'producer': {'path': 'producers/report.py'}, 'numeric_columns': [], 'text_columns': ['o.code'],
             'numeric_output_columns': [], 'text_output_columns': ['code'], 'ordered_output': ordered, 'fixture_outputs': runs}
        self.executed_output = 'code\nB\na\n'
        def trace(root, p, tables, *args):
            output = 'code\n' if 'empty' in tables['o'] else self.executed_output
            return {'problem': None, 'outside': [], 'reads': [p, tables['o']], 'sha': 'trace-sha',
                    'files': [p], 'failed': None, 'output': output}
        patch = mock.patch.object(CC, 'traced_closure', side_effect=trace)
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(CLOSE, 'gate_record_current', return_value=(True, 'current', None))
        patch.start()
        self.addCleanup(patch.stop)
        self.write('artifacts/gates/G0.json', {'result': 'PASS', 'captured': [], 'checks': []})
        self.write('artifacts/packets/index.json', {'packets': []})
        return x

    def code_problem(self, x):
        return CC.code_result_problem(str(self.root), x, str(self.root / 'producers/report.py'), 'producers/report.py', flags=[])

    def record(self, x):
        self.write(CC.CONTRACT, {'checks': [x]})
        g = Gate('G3', str(self.root))
        CC.contract_checks(g, {})
        producer = next(c for c in g.checks if c['check'] == 'Check contract: every producer exists')
        self.assertEqual(producer['result'], 'PASS', producer['detail'])
        flags = [c for c in g.checks if c['check'].startswith(CC.FLAG_PREFIX)]
        self.assertTrue(flags)
        self.write('artifacts/gates/G3.json', {'result': 'PASS', 'checks': flags})
        return flags

    def clear(self, flags):
        self.version += 1
        self.write(f'artifacts/flags/flag_clearance_v{self.version:02d}.json', {'role': 'risk-reviewer', 'flags': [
            {'id': f['check'].removeprefix(CC.FLAG_PREFIX), 'decision': 'cleared',
             'reason': 'Reviewed the synthetic fixtures and intended report.'} for f in flags]})

    def closes(self, result):
        record = CLOSE.close_check(str(self.root), 'G3')
        self.assertEqual(record['result'], result, record)

    def test_code_ordered_expected_twin(self):  # rc23-fail
        x = self.code_project()
        x['fixture_outputs'][0]['expected'] = self.write('fixtures/exp_full.csv', 'code\na\nB\n')
        self.assertIn('differs from the expected result', self.code_problem(x))

    def test_code_ordered_recorded_output_twin(self):  # rc23-fail
        x = self.code_project()
        self.executed_output = 'code\na\nB\n'
        self.assertIn('differs from the recorded output', self.code_problem(x))

    def test_code_order_controls(self):
        x = self.code_project()
        self.assertIsNone(self.code_problem(x))
        x['ordered_output'] = False
        self.executed_output = 'code\na\nB\n'
        x['fixture_outputs'][0]['expected'] = self.write('fixtures/exp_full.csv', 'code\na\nB\n')
        self.assertIsNone(self.code_problem(x))

    def test_code_fixture_edits_require_clearance(self):  # rc23-fail
        x = self.code_project(ordered=False)
        for field in ('expected', 'input'):
            with self.subTest(field=field):
                old = self.record(x)
                self.clear(old)
                self.closes('PASS')
                # Permuting a set-valued fixture preserves results but still requires review.
                run = x['fixture_outputs'][0]
                if field == 'expected':
                    run['expected'] = self.write('fixtures/exp_full.csv', 'code\na\nB\n')
                else:
                    run['tables']['o'] = self.write('fixtures/in_full.csv', 'code\na\nB\n')
                new = self.record(x)
                self.assertEqual([f['detail'] for f in old], [f['detail'] for f in new])
                self.assertNotEqual([f['check'] for f in old], [f['check'] for f in new])
                self.closes('FAIL')
                self.clear(new)
                self.closes('PASS')

    def test_code_unchanged_clearance_control(self):
        x = self.code_project()
        old = self.record(x)
        self.clear(old)
        self.assertEqual(old, self.record(copy.deepcopy(x)))
        self.closes('PASS')

    def test_code_fixture_content_and_declaration_basis(self):  # rc23-fail
        x = self.code_project()
        basis = lambda: CC.flag_basis(str(self.root), x, 'producers/report.py', [])
        for field in ('expected', 'output', 'input'):
            old = basis()
            ref = x['fixture_outputs'][0]['tables']['o'] if field == 'input' else x['fixture_outputs'][0][field]
            # Deliberately leave the declaration hash stale: actual file content is also in the basis.
            self.write(ref['path'], 'code\na\nB\n')
            self.assertNotEqual(old, basis())
        old = basis()
        x['fixture_outputs'].reverse()
        self.assertNotEqual(old, basis())
        self.assertEqual(basis(), basis())
