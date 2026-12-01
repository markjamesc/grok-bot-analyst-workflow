"""rc23: bounded path provenance, realistic fallbacks, and false-refusal controls."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gates import check_contract as CC
from gates import path_literals as PL
from gates.tests import rc22_outcome as OUT


class PathTwins(unittest.TestCase):
    def verdict(self, ext, body, codes=(), refused=False):
        reads = PL.read_args('p.' + ext, body)
        self.assertTrue(reads)
        bad = [r for r in reads if r['kind'] == 'bad']
        self.assertEqual(bool(bad), refused, reads)
        if not refused:
            self.assertEqual({r['code'] for r in reads if r['kind'] == 'flag'}, set(codes))
        return reads

    def test_gap3_normalized_run_path_controls(self):  # rc22-fail
        for ext, body in (
            ('py', "import os\np = os.environ['GATE_TABLE_o']\np = os.path.abspath(p)\nx = open(p).read()\n"),
            ('R', "p <- Sys.getenv('GATE_TABLE_o')\np <- normalizePath(p)\nx <- read.csv(p)\n"),
        ):
            with self.subTest(ext=ext):
                self.verdict(ext, body, ['rebound-path-variable'])
                with tempfile.TemporaryDirectory(prefix='rc23-path-') as root:
                    producer = Path(root, 'producers/p.' + ext)
                    producer.parent.mkdir()
                    producer.write_text(body)
                    flags = []
                    problems = CC.unseen_literal_paths(root, 'producers/p.' + ext, None,
                                                      ['producers/p.' + ext], set(), None,
                                                      run_table_names={'o'}, flags=flags)
                    self.assertEqual(problems, [])
                    self.assertTrue(any(f.startswith('FLAG rebound-path-variable:') for f in flags))

    def test_gap3_single_binding_controls(self):
        self.verdict('py', "import os\np = os.environ['GATE_TABLE_o']\nx = open(p).read()\n")
        self.verdict('R', "p <- Sys.getenv('GATE_TABLE_o')\nx <- read.csv(p)\n")

    def test_gap3_literal_or_environment_fallback_twins_refused(self):
        for ext, body in (
            ('py', "import os\np = os.environ['GATE_TABLE_o']\nif not os.path.exists(p):\n    p = 'cfg/base.csv'\nx = open(p).read()\n"),
            ('R', "p <- Sys.getenv('GATE_TABLE_o')\nif (p == '') p <- 'cfg/base.csv'\nx <- read.csv(p)\n"),
            ('py', "import os\np = os.environ['GATE_TABLE_o']\np = os.environ['GATE_OUTPUT']\nx = open(p).read()\n"),
            ('R', "p <- Sys.getenv('GATE_TABLE_o')\np <- Sys.getenv('GATE_OUTPUT')\nx <- read.csv(p)\n"),
        ):
            with self.subTest(ext=ext, body=body):
                self.verdict(ext, body, refused=True)

    def test_gap7_name_chain_twins_refused(self):  # rc22-fail
        for body in (
            "import os\noverride = os.getenv('DATA_PATH')\np = override\nif not p:\n    p = 'cfg/base.txt'\nx = open(p).read()\n",
            "import os\na = os.getenv('ALT_DIR')\nb = a\nc = b\np = c\nx = open(p).read()\n",
        ):
            self.verdict('py', body, refused=True)

    def test_gap7_local_parameter_twins_refused(self):  # rc22-fail
        self.verdict('py', "import os\ndef load(path):\n    return open(path).read()\nx = load(os.environ.get('DATA_FILE', 'data/x.csv'))\n", refused=True)
        self.verdict('py', "import os\ndef load(path):\n    return open(path).read()\nf = os.environ.get('DATA_FILE', 'data/x.csv')\nx = load(f)\n", refused=True)
        self.verdict('R', "load <- function(path) read.csv(path)\nf <- Sys.getenv('DATA_FILE', 'data/x.csv')\nx <- load(f)\n", refused=True)

    def test_gap7_container_twins_refused(self):  # rc22-fail
        for ext, body in (
            ('R', "cfg <- list(path = 'cfg/base.txt')\ncfg$path <- Sys.getenv('DATA_PATH', unset = cfg$path)\nx <- readLines(cfg$path)\n"),
            ('R', "cfg <- list(path = 'cfg/base.txt')\ncfg[['path']] <- Sys.getenv('DATA_PATH', 'cfg/base.txt')\nx <- readLines(cfg[['path']])\n"),
            ('R', "cfg <- list(path = Sys.getenv('DATA_PATH', 'cfg/base.txt'))\nx <- readLines(cfg$path)\n"),
            ('py', "import os\ncfg = {'path': os.environ.get('DATA_PATH', 'cfg/base.txt'), 'n': 1}\ncfg['n'] = 2\nx = open(cfg['path']).read()\n"),
            ('py', "import os\ncfg = {'path': 'cfg/base.txt'}\ncfg['path'] = os.environ.get('DATA_PATH', 'cfg/base.txt')\nx = open(cfg['path']).read()\n"),
        ):
            with self.subTest(ext=ext, body=body):
                self.verdict(ext, body, refused=True)

    def test_gap7_any_gate_default_twins_refused(self):  # rc22-fail
        for name in ('GATE_TABLE_o', 'GATE_OUTPUT', 'GATE_ROOT', 'GATE_DATA'):
            with self.subTest(name=name):
                self.verdict('py', f"import os\nd = os.environ.get('{name}', 'shared')\nx = open(os.path.join(d, 'limits.txt')).read()\n", refused=True)
                self.verdict('R', f"d <- Sys.getenv('{name}', 'shared')\nx <- readLines(file.path(d, 'limits.txt'))\n", refused=True)

    def test_gap7_chain_parameter_container_controls(self):
        for ext, body, codes in (
            ('py', "a = 'cfg/base.txt'\nb = a\nc = b\nx = open(c).read()\n", []),
            ('py', "def load(path):\n    return open(path).read()\nx = load('cfg/base.txt')\n", ['unfollowed-path-variable']),
            ('R', "load <- function(path) read.csv(path)\nx <- load(Sys.getenv('GATE_TABLE_o'))\n", ['unfollowed-path-variable']),
            ('py', "cfg = {'path': 'cfg/base.txt', 'n': 1}\nx = open(cfg['path']).read()\n", ['unresolved-read-path']),
            ('R', "cfg <- list(path = 'cfg/base.txt')\nx <- readLines(cfg$path)\n", []),
        ):
            with self.subTest(ext=ext, body=body):
                self.verdict(ext, body, codes)

    def test_gap7_unrelated_environment_control(self):
        body = ("import os, pandas as pd\nn = int(os.environ.get('N_THREADS', '4'))\n"
                "root = os.environ['GATE_ROOT']\nx = pd.read_csv(os.path.join(root, 'lim.csv'), nrows=n)\n")
        self.verdict('py', body, ['changed-run-path'])
        self.verdict('R', "root <- Sys.getenv('GATE_ROOT')\nx <- readLines(file.path(root, 'lim.txt'))\n", ['changed-run-path'])

    def test_cosmetic_listed_refusal_twin_fails_helper(self):  # rc22-fail
        body = "import os\np = os.getenv('DATA_PATH')\nx = open(p).read()\n"
        key = ('path', '.py\n' + body)
        with mock.patch.object(OUT, 'MOVED', {key}):
            with self.assertRaisesRegex(AssertionError, 'listed as moved to FLAG'):
                OUT.read_args('p.py', body)

    def test_cosmetic_listed_mixed_flag_and_refusal_fails_helper(self):  # rc22-fail
        body = "import os\nx = open(os.getenv('DATA_PATH')).read()\ndef load(path):\n    return open(path).read()\n"
        reads = PL.read_args('p.py', body)
        self.assertEqual({r['kind'] for r in reads}, {'flag', 'bad'})
        with mock.patch.object(OUT, 'MOVED', {('path', '.py\n' + body)}):
            with self.assertRaisesRegex(AssertionError, 'listed as moved to FLAG'):
                OUT.read_args('p.py', body)

        body = "def load(path):\n    return open(path).read()\n"
        with mock.patch.object(OUT, 'MOVED', {('path', '.py\n' + body)}):
            self.assertEqual([r['kind'] for r in OUT.read_args('p.py', body)], ['bad'])
        with mock.patch.object(OUT, 'MOVED', set()):
            r = OUT.read_args('p.py', "import os\nx = open(os.getenv('DATA_PATH')).read()\n")
            self.assertTrue(any(x['kind'] == 'bad' for x in r))
