"""rc24: selected path provenance and self-transformations, with refusal twins."""
import unittest

from gates import path_literals as PL


class Paths(unittest.TestCase):
    def check(self, ext, body, refused=False, code=None):
        reads = PL.read_args('producer.' + ext, body)
        self.assertTrue(reads)
        self.assertEqual(any(r['kind'] == 'bad' for r in reads), refused, reads)
        if code:
            self.assertIn(code, [r.get('code') for r in reads])

    def test_selected_parameter_controls(self):  # rc23-fail
        for call in ("load(os.environ['GATE_TABLE_o'], verbose)",
                     "load(verbose=verbose, path=os.environ['GATE_TABLE_o'])"):
            self.check('py', "import os\ndef load(path, verbose):\n return open(path).read()\n"
                       "verbose = os.getenv('VERBOSE','0')\nx = " + call)
        self.check('py', "import os\ndef load(verbose, path):\n return open(path).read()\n"
                   "verbose=os.getenv('VERBOSE')\nx=load(verbose, os.environ['GATE_TABLE_o'])")
        self.check('R', "load <- function(path, verbose) readLines(path)\n"
                   "verbose <- Sys.getenv('VERBOSE')\nx <- load(verbose=verbose, path=Sys.getenv('GATE_TABLE_o'))")

    def test_selected_parameter_environment_twins(self):
        for call in ("load(os.getenv('DATA_FILE', 'cfg/base.txt'), False)",
                     "load(verbose=False, path=os.getenv('DATA_FILE', 'cfg/base.txt'))"):
            self.check('py', "import os\ndef load(path, verbose):\n return open(path).read()\nx=" + call, True)
        self.check('R', "load <- function(path, verbose) readLines(path)\n"
                   "x <- load(verbose=FALSE, path=Sys.getenv('DATA_FILE', 'cfg/base.txt'))", True)

    def test_unrelated_container_literal_controls(self):  # rc23-fail
        self.check('py', "import os\ncfg={'path':'cfg/base.txt', 'n':os.getenv('N','1')}\nx=open(cfg['path']).read()")
        self.check('py', "import os\ncfg=['cfg/base.txt', os.getenv('N','1')]\nx=open(cfg[0]).read()")
        self.check('R', "cfg <- list(path='cfg/base.txt', n=Sys.getenv('N'))\nx <- readLines(cfg$path)")
        self.check('R', "cfg <- list(path='cfg/base.txt', n=Sys.getenv('N'))\nx <- readLines(cfg[['path']])")

    def test_unrelated_container_write_controls(self):  # rc23-fail
        self.check('py', "import os\ncfg={'path':'cfg/base.txt'}\ncfg['n']=os.getenv('N')\nx=open(cfg['path']).read()")
        for select in ('cfg$path', "cfg[['path']]"):
            self.check('R', "cfg <- list(path='cfg/base.txt')\ncfg$n <- Sys.getenv('N')\nx <- readLines("+select+")")

    def test_selected_container_environment_twins(self):
        for key in ("'path'", '0'):
            initial = "{'path': 'cfg/base.txt'}" if key == "'path'" else "['cfg/base.txt']"
            self.check('py', f"import os\ncfg={initial}\ncfg[{key}]=os.getenv('DATA_FILE','cfg/base.txt')\nx=open(cfg[{key}]).read()", True)
        self.check('py', "import os\ncfg={'path':os.getenv('DATA_FILE','cfg/base.txt'), 'n':1}\nx=open(cfg['path']).read()", True)
        for select in ('cfg$path', "cfg[['path']]"):
            self.check('R', "cfg <- list(path='cfg/base.txt')\n"+select+" <- Sys.getenv('DATA_FILE', 'cfg/base.txt')\nx <- readLines("+select+")", True)

    def test_quoted_self_transform_controls(self):  # rc23-fail
        for expr in ("p.strip(' \\t')", "str(p).strip(' \\t')", 'os.path.abspath(p)'):
            self.check('py', "import os\np=os.environ['GATE_TABLE_o']\np="+expr+"\nx=open(p).read()", code='rebound-path-variable')
        for expr in ("trimws(p, whitespace='[ \\t]')", 'trimws(p)', 'normalizePath(p)'):
            self.check('R', "p <- Sys.getenv('GATE_TABLE_o')\np <- "+expr+"\nx <- readLines(p)", code='rebound-path-variable')

    def test_literal_fallback_twins(self):
        for assignment in ("p='cfg/base.csv'", "p=p or 'cfg/base.csv'", "if not p:\n p='x'", "p='cfg/' + name"):
            self.check('py', "import os\np=os.environ['GATE_TABLE_o']\n"+assignment+"\nx=open(p).read()", True)
        for assignment in ("p <- 'cfg/base.csv'", "if (p == '') p <- 'cfg/base.csv'"):
            self.check('R', "p <- Sys.getenv('GATE_TABLE_o')\n"+assignment+"\nx <- readLines(p)", True)

    def test_independent_expression_fallback_twins(self):  # rc23-fail
        for expression in ('name', 'os.path.abspath(name)', 'p or name'):
            self.check('py', "import os\np=os.environ['GATE_TABLE_o']\np="+expression+"\nx=open(p).read()", True)
        self.check('R', "p <- Sys.getenv('GATE_TABLE_o')\np <- normalizePath(name)\nx <- readLines(p)", True)

    def test_path_dependent_expression_control(self):  # rc23-fail
        self.check('py', "import os\np=os.environ['GATE_TABLE_o']\np=p + '.txt'\nx=open(p).read()", code='rebound-path-variable')

    def test_path_provider_remains_flagged(self):
        self.check('py', "import os\ndef settings_path():\n return os.getenv('DATA_PATH', 'cfg/base.txt')\nx=open(settings_path()).read()", code='unresolved-read-path')
