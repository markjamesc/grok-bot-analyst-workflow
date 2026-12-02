"""rc23: flags reach records and edits invalidate clearance; accounting invariants."""
import copy
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from gates import check_contract as CC
from gates import close as CLOSE
from gates import sql_preflight as SP
from gates.common import Gate, sha256_file
from gates.tests import rc22_outcome as OUT

DATA = Path(__file__).parent / 'data'


def validate_counts(entries, counts):
    actual = Counter(e['kind'] for e in entries)
    if counts != {'total': len(entries), **dict(actual)}:
        raise AssertionError('listed case counts differ from the recorded counts')


class FlagRecords(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='rc23-close-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write('artifacts/gates/G0.json', {'result': 'PASS', 'captured': [], 'checks': []})
        self.write('artifacts/packets/index.json', {'packets': []})
        # Match the earlier close tests: isolate flag clearance from unrelated packet freshness.
        patch = mock.patch.object(CLOSE, 'gate_record_current', return_value=(True, 'current', None))
        patch.start()
        self.addCleanup(patch.stop)
        self.write(SP.FEASIBILITY, {'questions': [{'structure': [
            {'table': 'o', 'column': 'code'}, {'table': 'o', 'column': 'start_date'}]}]})
        self.write('fixtures/full.csv', 'code,start_date\nA,2024-01-30\na,2024-02-01\nB,2024-02-02\n')
        self.write('fixtures/empty.csv', 'code,start_date\n')
        self.query = 'SELECT code COLLATE NOCASE AS label FROM o'
        self.expected = 'label\nA\na\nB\n'
        self.empty_expected = 'label\n'
        self.text_outputs = ['label']
        self.numeric_outputs = []
        self.clearance_version = 0

    def write(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) if isinstance(value, (dict, list)) else value)

    def ref(self, rel):
        return {'path': rel, 'sha256': sha256_file(str(self.root / rel))}

    def record(self):
        self.write('producers/q.sql', self.query)
        self.write('fixtures/expected.csv', self.expected)
        self.write('fixtures/expected_empty.csv', self.empty_expected)
        x = {'id': 'C7', 'rule': 'Check the intended result', 'producer': {'path': 'producers/q.sql'},
             'columns': self.text_outputs + self.numeric_outputs, 'consumer': 'reviewer', 'stage': '3',
             'scope': 'fixtures', 'failing_example': 'wrong grouping or conversion', 'kind': 'check',
             'text_columns': ['o.code', 'o.start_date'], 'numeric_columns': [],
             'text_output_columns': self.text_outputs, 'numeric_output_columns': self.numeric_outputs,
             'fixture_runs': [
                 {'tables': {'o': self.ref('fixtures/full.csv')}, 'expected': self.ref('fixtures/expected.csv')},
                 {'tables': {'o': self.ref('fixtures/empty.csv')}, 'expected': self.ref('fixtures/expected_empty.csv')}]}
        self.write(CC.CONTRACT, {'checks': [x]})
        gate = Gate('G3', str(self.root))
        CC.contract_checks(gate, {})
        producer = next(c for c in gate.checks if c['check'] == 'Check contract: every producer exists')
        self.assertEqual(producer['result'], 'PASS', producer['detail'])
        flags = [c for c in gate.checks if c['check'].startswith(CC.FLAG_PREFIX)]
        self.assertTrue(flags)
        self.assertTrue(all(c['result'] == 'PASS' for c in flags))
        self.write('artifacts/gates/G3.json', {'result': 'PASS', 'checks': flags})
        return flags

    def clear(self, flags):
        self.clearance_version += 1
        self.write(f'artifacts/flags/flag_clearance_v{self.clearance_version:02d}.json', {'role': 'risk-reviewer', 'flags': [
            {'id': c['check'].removeprefix(CC.FLAG_PREFIX), 'decision': 'cleared',
             'reason': 'The fixture comparison and intended meaning have been reviewed.'} for c in flags]})

    def assert_close(self, wanted):
        rec = CLOSE.close_check(str(self.root), 'G3')
        check = next(c for c in rec['checks'] if c['check'] == 'Every gate flag cleared by the Risk Reviewer')
        self.assertEqual(check['result'], wanted, check['detail'])
        self.assertEqual(rec['result'], wanted)

    def test_gap8_producer_edit_requires_fresh_clearance(self):  # rc22-fail
        old = self.record()
        self.clear(old)
        self.assert_close('PASS')
        self.query += ' GROUP BY code COLLATE NOCASE'
        self.expected = 'label\nA\nB\n'
        new = self.record()
        # The diagnostic is unchanged; content alone must distinguish the review.
        self.assertEqual([c['detail'] for c in old], [c['detail'] for c in new])
        self.assertNotEqual([c['check'] for c in old], [c['check'] for c in new])
        self.assert_close('FAIL')
        self.clear(new)
        self.assert_close('PASS')

    def test_gap8_fixture_edit_requires_fresh_clearance(self):  # rc22-fail
        for rel, value in (
            ('fixtures/full.csv', 'code,start_date\nA,2025-01-30\na,2024-02-01\nB,2024-02-02\n'),
            ('fixtures/full.csv', 'code,start_date\nA,2025-01-30\na,2024-02-01\nC,2024-02-02\n'),
        ):
            with self.subTest(value_changed=rel):
                old = self.record()
                self.clear(old)
                self.assert_close('PASS')
                self.write(rel, value)
                if 'C,' in value:
                    self.expected = 'label\nA\na\nC\n'
                new = self.record()
                self.assertEqual([c['detail'] for c in old], [c['detail'] for c in new])
                self.assertNotEqual([c['check'] for c in old], [c['check'] for c in new])
                self.assert_close('FAIL')
                self.clear(new)
                self.assert_close('PASS')

    def test_gap8_unchanged_review_control(self):
        old = self.record()
        self.clear(old)
        self.assertEqual(old, self.record())
        self.assert_close('PASS')

    def test_gap8_expected_file_and_run_declaration_basis(self):  # rc22-fail
        self.record()
        x = json.loads((self.root / CC.CONTRACT).read_text())['checks'][0]
        def fid(check):
            return CC.flag_id('C7', 'FLAG collate: unchanged', CC.flag_basis(str(self.root), check, 'producers/q.sql', []))
        old = fid(x)
        self.write('fixtures/expected.csv', 'code\nB\na\nA\n')
        self.assertNotEqual(old, fid(x))
        current = fid(x)
        changed = copy.deepcopy(x)
        changed['fixture_runs'].reverse()
        self.assertNotEqual(current, fid(changed))
        self.assertEqual(current, fid(copy.deepcopy(x)))

    def test_gap8_code_helper_closure_basis(self):  # rc22-fail
        self.write('producers/p.py', 'from helper import transform\n')
        self.write('producers/helper.py', 'def transform(value):\n    return value\n')
        x = {'producer': {'path': 'producers/p.py'}}
        def fid():
            return CC.flag_id('C7', 'FLAG rebound-path-variable: unchanged',
                              CC.flag_basis(str(self.root), x, 'producers/p.py', []))
        old = fid()
        self.assertEqual(old, fid())
        self.write('producers/helper.py', 'def transform(value):\n    return str(value)\n')
        self.assertNotEqual(old, fid())

    def test_gap2_explicit_cast_flag_recorded_and_comparison_catches_twin(self):  # rc22-fail
        self.query = "SELECT CAST(strftime('%Y-%m', start_date) AS INTEGER) AS ym FROM o"
        self.expected = 'ym\n2024\n2024\n2024\n'
        self.empty_expected = 'ym\n'
        self.text_outputs, self.numeric_outputs = [], ['ym']
        flags = self.record()
        self.assertTrue(any('FLAG explicit-text-cast:' in c['detail'] for c in flags))
        self.assert_close('FAIL')
        x = json.loads((self.root / CC.CONTRACT).read_text())['checks'][0]
        self.write('fixtures/intended.csv', 'ym\n202401\n202402\n202402\n')
        x['fixture_runs'][0]['expected'] = self.ref('fixtures/intended.csv')
        problem = CC.sql_result_problem(str(self.root), x, self.query, 'producers/q.sql', [])
        self.assertIn('differs from the expected result', problem)
        correct = self.query.replace('%Y-%m', '%Y%m')
        flags = []
        self.assertIsNone(CC.sql_result_problem(str(self.root), x, correct, 'producers/q.sql', flags))
        self.assertEqual(flags, [])

    def test_gap4_alias_flag_recorded_and_comparison_catches_twin(self):  # rc22-fail
        self.query = 'SELECT lower(code) AS code FROM o ORDER BY code LIMIT 2'
        self.expected = 'code\na\na\n'
        self.empty_expected = 'code\n'
        self.text_outputs = ['code']
        flags = self.record()
        self.assertTrue(any('FLAG alias-order:' in c['detail'] for c in flags))
        self.assert_close('FAIL')
        x = json.loads((self.root / CC.CONTRACT).read_text())['checks'][0]
        self.write('fixtures/intended.csv', 'code\na\nb\n')
        x['fixture_runs'][0]['expected'] = self.ref('fixtures/intended.csv')
        self.assertIn('differs from the expected result',
                      CC.sql_result_problem(str(self.root), x, self.query, 'producers/q.sql', []))
        correct = 'SELECT lower(code) AS code FROM o ORDER BY o.code LIMIT 2'
        self.assertIsNone(CC.sql_result_problem(str(self.root), x, correct, 'producers/q.sql', []))
        self.clear(flags)
        self.assert_close('PASS')

    def test_cosmetic_exponent_flag_recorded_and_cleared(self):  # rc22-fail
        self.query = "SELECT CAST('1e3' AS REAL) AS scale FROM o"
        self.expected = 'scale\n1000\n1000\n1000\n'
        self.empty_expected = 'scale\n'
        self.text_outputs, self.numeric_outputs = [], ['scale']
        flags = self.record()
        self.assertTrue(any('FLAG column-free-cast:' in c['detail'] for c in flags))
        self.assert_close('FAIL')
        self.clear(flags)
        self.assert_close('PASS')


class Accounting(unittest.TestCase):
    def test_cosmetic_count_control(self):
        entries = json.loads((DATA / 'rc22_moved_to_flag.json').read_text())['moved']
        validate_counts(entries, {'total': 1428, 'sql': 568, 'path': 835, 'gate': 25})

    def test_cosmetic_wrong_count_twin_detected_and_correction_documented(self):  # rc22-fail
        entries = json.loads((DATA / 'rc22_moved_to_flag.json').read_text())['moved']
        with self.assertRaisesRegex(AssertionError, 'counts differ'):
            validate_counts(entries, {'total': 1430, 'sql': 568, 'path': 837, 'gate': 25})
        note = (DATA / 'rc23_test_changes.md').read_text()
        self.assertIn('1428 total, 568 sql, 835 path, 25 gate', note)

    def test_overlay_entries_are_unique_and_apply_exactly(self):  # rc22-fail
        original = {(e['kind'], e['case']) for e in json.loads((DATA / 'rc22_moved_to_flag.json').read_text())['moved']}
        overlay = json.loads((DATA / 'rc23_moved.json').read_text())
        groups = []
        for label in ('refused_again', 'moved_to_flag'):
            entries = overlay[label]
            keys = {(e['kind'], e['case']) for e in entries}
            self.assertEqual(len(entries), len(keys))
            groups.append(keys)
        refused, flagged = groups
        self.assertTrue(refused <= original)
        self.assertFalse(flagged & original)
        self.assertFalse(flagged & refused)
        self.assertEqual(OUT._load(), (original - refused) | flagged)
