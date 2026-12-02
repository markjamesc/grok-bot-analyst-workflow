"""rc15 (review recheck v14, M6 A4/A5): literal file paths in producer code, found by parsing, not by text matching.

literal_paths(filename, text) -> [(path, context)], context "read" or "write".

Python is parsed with the standard `ast` module. R is parsed by a small call parser (tokens: strings, names, numbers,
operators, brackets; calls with positional and named arguments, nested to any depth); Rscript is not needed for it.

A path is either any string constant, or an expression built only from string constants with a path function, in any
formatting (line breaks, trailing commas, keyword arguments, nesting):
  Python: os.path.join / posixpath.join / path.join (from os import path), pathlib Path / PurePath / PosixPath with
          literal parts, the / operator on a Path, .joinpath(), str() / os.fspath() / os.path.abspath / normpath /
          expanduser / realpath of a literal path, 'a' + 'b', and f-strings without placeholders;
  R:      file.path, paste0, paste (with a literal sep), here::here / here, fs::path, normalizePath / path.expand.
Context: "write" only where the call is known to write that argument (Python open()/io.open()/Path.open() with a
literal write-only mode such as "w", "a" or "x", Path.write_text / write_bytes, DataFrame.to_csv / to_json / to_parquet /
to_excel / to_feather / to_pickle, savefig, numpy save / savetxt, the destination of shutil.copy / os.rename /
os.replace, os.makedirs / os.mkdir; R write.csv / write.table / readr write_* / saveRDS / save(file=) / writeLines /
write / cat(file=) / sink / png / pdf / jpeg / svg / ggsave / arrow write_* / fwrite / write.xlsx / write_xlsx /
file(open = "w"/"a") / dir.create). Everything else, including an unknown call or a computed mode, is "read" (fail
closed): a file named in a read context that the traced runs never read is refused by the gate.

rc16 (review recheck v15, M6):
- N3: only the exact write destination is a write. A literal is "write" only when every expression between it and the
  destination is part of the path itself (a join, Path(), /, a wrapper); a literal inside any other call nested in the
  destination (open(Path('a').read_text(), 'w'), to_csv(open('a')), writeLines(con = readLines('a'))) is a read.
- N4: unresolved_paths(filename, text) lists every path-building expression the scanner cannot resolve to a literal:
  a join or Path() call (Python os.path.join / pathlib Path / joinpath / the / operator; R file.path / here / fs::path /
  normalizePath / path.expand) with any part that is not a literal (a variable, an unknown function, a named argument
  other than fsep / sep, collapse), and string building (Python +, f-strings, %, .format; R paste / paste0 / sprintf /
  glue / str_c) when a literal part looks like a path (a slash between non-blank characters, or a file extension).
  The run's own paths (os.environ['GATE_...'], os.getenv('GATE_...'), Sys.getenv('GATE_...')) count as resolved.
  The gate refuses each, on any branch.
- N6: the R parser is strict: an unclosed or mismatched bracket or an unterminated string makes the file unparseable
  (None), and the gate refuses it, as Python's ast does.

rc17 (review recheck v16, M6 F2-F5): allow-lists. unresolved_paths (N4) is removed: it judged every path-like string
building, so ordinary messages (f'{n} rows/sec', sprintf('%.1f kg/day', n)) were refused (F5). read_args() judges only
the path argument of a known read call (PY_READ_CALLS, R_READ_CALLS, pandas / polars read_*, Path.read_text /
read_bytes / open, and code loads by path: runpy.run_path, source, sys.source): it is the exact GATE_TABLE_<name> or
GATE_OUTPUT value, or resolves to one literal path (names bound exactly once in the file are followed), else it is
refused. r_parse_problem() runs R's own parser (Rscript, parse(file =)) on an R file (F4). fs::path_abs and the other
one-argument wrappers resolve only with exactly one positional argument (F2: start =)."""
from __future__ import annotations
import ast
import os
import re

WRITE_MODES = set("wax")


def _write_mode(m):
    return isinstance(m, str) and bool(set(m) & WRITE_MODES) and "+" not in m and "r" not in m


# ---------------------------------------------------------------------------------------------------------- Python
_PY_JOIN = {"os.path.join", "posixpath.join", "path.join", "ntpath.join"}
_PY_PATH = {"Path", "pathlib.Path", "PurePath", "pathlib.PurePath", "PosixPath", "pathlib.PosixPath",
            "PurePosixPath", "pathlib.PurePosixPath"}
_PY_IDENT = {"str", "os.fspath", "os.path.abspath", "os.path.normpath", "os.path.expanduser", "os.path.realpath",
             "path.abspath", "path.normpath", "path.expanduser", "path.realpath"}
_PY_WRITE_ARG0 = {"to_csv", "to_json", "to_parquet", "to_excel", "to_feather", "to_pickle", "to_stata", "to_hdf",
                  "to_html", "to_latex", "to_xml", "savefig", "np.save", "numpy.save", "np.savetxt", "numpy.savetxt",
                  "np.savez", "numpy.savez", "os.makedirs", "os.mkdir"}
_PY_WRITE_KW = {"path_or_buf", "path", "excel_writer", "fname", "file", "name"}


def _dotted(f):
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        b = _dotted(f.value)
        return f"{b}.{f.attr}" if b else f.attr
    return ""


def _py_eval(n):
    """The path an all-literal expression names, else None."""
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.JoinedStr):
        if all(isinstance(v, ast.Constant) and isinstance(v.value, str) for v in n.values):
            return "".join(v.value for v in n.values)
        return None
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        a, b = _py_eval(n.left), _py_eval(n.right)
        return a + b if a is not None and b is not None else None
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
        if _py_is_path(n.left):
            a, b = _py_eval(n.left), _py_eval(n.right)
            return a.rstrip("/") + "/" + b if a is not None and b is not None else None
        return None
    if isinstance(n, ast.Call):
        name = _dotted(n.func)
        if n.keywords:
            return None
        parts = [_py_eval(a) for a in n.args]
        if any(p is None for p in parts):
            return None
        if name in _PY_JOIN or name in _PY_PATH:
            return os.path.join(*parts) if parts else None
        if name in _PY_IDENT and len(parts) == 1:
            return parts[0]
        if isinstance(n.func, ast.Attribute) and n.func.attr == "joinpath":
            base = _py_eval(n.func.value)
            return os.path.join(base, *parts) if base is not None else None
        if isinstance(n.func, ast.Attribute) and n.func.attr in ("resolve", "absolute", "expanduser") and not parts:
            return _py_eval(n.func.value) if _py_is_path(n.func.value) else None
    return None


def _py_is_path(n):
    if isinstance(n, ast.Call):
        name = _dotted(n.func)
        if name in _PY_PATH:
            return True
        if isinstance(n.func, ast.Attribute) and n.func.attr in ("joinpath", "resolve", "absolute", "expanduser"):
            return _py_is_path(n.func.value)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
        return _py_is_path(n.left)
    return False


def _py_write_targets(tree):
    out = set()
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        name = _dotted(n.func)
        attr = n.func.attr if isinstance(n.func, ast.Attribute) else name
        kw = {k.arg: k.value for k in n.keywords if k.arg}
        mode = kw.get("mode")
        if name in ("open", "io.open", "codecs.open", "builtins.open"):
            m = n.args[1] if len(n.args) > 1 else mode
            tgt = n.args[0] if n.args else kw.get("file")
            if tgt is not None and isinstance(m, ast.Constant) and _write_mode(m.value):
                out.add(id(tgt))
        elif isinstance(n.func, ast.Attribute) and attr == "open" and _py_is_path(n.func.value):
            m = n.args[0] if n.args else mode
            if isinstance(m, ast.Constant) and _write_mode(m.value):
                out.add(id(n.func.value))
        elif isinstance(n.func, ast.Attribute) and attr in ("write_text", "write_bytes", "mkdir", "touch"):
            out.add(id(n.func.value))
        elif name in _PY_WRITE_ARG0 or attr in _PY_WRITE_ARG0:
            if n.args:
                out.add(id(n.args[0]))
            for k, v in kw.items():
                if k in _PY_WRITE_KW:
                    out.add(id(v))
        elif name in ("shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.move", "os.rename", "os.replace"):
            if len(n.args) > 1:
                out.add(id(n.args[1]))
            if "dst" in kw:
                out.add(id(kw["dst"]))
    return out


def _py_paths(text_):
    try:
        tree = ast.parse(text_)
    except SyntaxError:
        return None
    parent = {}
    for n in ast.walk(tree):
        for c in ast.iter_child_nodes(n):
            parent[id(c)] = n
    writes = _py_write_targets(tree)

    def ctx(n):
        # rc16 (review recheck v15, M6 N3): "write" only if every node from the literal up to the write destination is
        # part of the path itself (evaluates to a literal path); any other call in between makes it a read
        while n is not None:
            if id(n) in writes:
                # the destination itself must be a path: to_csv(open('a')) names a read handle, so 'a' is a read
                return "write" if _py_eval(n) is not None else "read"
            n = parent.get(id(n))
            if n is not None and id(n) not in writes and _py_eval(n) is None:
                return "read"
        return "read"

    out = []
    for n in ast.walk(tree):
        v = _py_eval(n)
        if v is None:
            continue
        p = parent.get(id(n))
        if isinstance(n, ast.Constant) or p is None or _py_eval(p) is None:   # maximal composite, or any constant
            out.append((v, ctx(n)))
    return out


def _py_gate_env(n):
    """os.environ['GATE_X'], os.environ.get('GATE_X'), os.getenv('GATE_X'): a path the gate gives the run."""
    key = None
    if isinstance(n, ast.Subscript) and _dotted(n.value) == "os.environ":
        key = n.slice
    elif isinstance(n, ast.Call) and _dotted(n.func) in ("os.environ.get", "os.getenv") and n.args:
        key = n.args[0]
    return isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value.startswith("GATE_")


# --------------------------------------------------------------------------------------------------------------- R
_R_TOKEN = re.compile(r"""
    (?P<comment>\#[^\n]*)
  | (?P<raw>[rR](?P<rq>['"])(?P<rd>-*)[(\[{](?P<rbody>.*?)[)\]}](?P=rd)(?P=rq))
  | (?P<str>(?P<q>['"])(?:\\.|(?!(?P=q)).)*(?P=q))
  | (?P<bq>`[^`]*`)
  | (?P<num>(?:0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)[iL]?)
  | (?P<name>[A-Za-z.][A-Za-z0-9._]*)
  | (?P<op>:::|::|<<-|->>|<-|->|==|!=|<=|>=|&&|\|\||%[^%\n]*%|\|>|[-+*/^~!&|$@:?=<>,;(){}\[\]\\])
  | (?P<nl>\n)
  | (?P<ws>[ \t\r\f]+)
  | (?P<other>.)
""", re.S | re.X)

_R_UNESC = {"n": "\n", "t": "\t", "\\": "\\", "'": "'", '"': '"'}


def _r_tokens(text_):
    toks = []
    for m in _R_TOKEN.finditer(text_):
        k = m.lastgroup
        if k in ("comment", "ws", "nl"):
            continue
        v = m.group(0)
        if k == "raw":
            k, v = "str", m.group("rbody")
        elif k == "str":
            body = v[1:-1]
            v = re.sub(r"\\(.)", lambda x: _R_UNESC.get(x.group(1), x.group(1)), body)
        elif k == "bq":
            k, v = "name", v[1:-1]
        toks.append((k, v))
    return toks


class RSyntax(Exception):
    """rc16 (review recheck v15, M6 N6): the R text is not well formed."""


class _RParse:
    """Calls with their arguments: {"call": name, "args": [(argname or None, node)]}; strings {"str": v}; any other
    expression {"expr": [child nodes]}."""
    OPEN = {"(": ")", "[": "]", "{": "}"}

    def __init__(self, toks):
        self.t, self.k = toks, 0

    def block(self, stop):
        """nodes up to the closing token `stop` (consumed), at this depth."""
        nodes = []
        while self.k < len(self.t):
            kind, v = self.t[self.k]
            if kind == "op" and v == stop:
                self.k += 1
                return nodes
            nodes.append(self.atom())
        if stop is not None:                                   # rc16: an unclosed bracket
            raise RSyntax(f"'{stop}' expected before the end of the file")
        return nodes

    def atom(self):
        kind, v = self.t[self.k]
        if kind == "name":
            name = v
            self.k += 1
            while self.k + 1 < len(self.t) and self.t[self.k] in (("op", "::"), ("op", ":::"), ("op", "$"), ("op", "@")) \
                    and self.t[self.k + 1][0] == "name":
                name += self.t[self.k][1] + self.t[self.k + 1][1]
                self.k += 2
            if self.k < len(self.t) and self.t[self.k] == ("op", "("):
                self.k += 1
                return {"call": name, "args": self.args()}
            return {"name": name}
        if kind == "str":
            self.k += 1
            return {"str": v}
        if kind == "op" and v in (")", "]", "}"):               # rc16: a closing bracket nothing opened
            raise RSyntax(f"unexpected '{v}'")
        if kind == "other" and v in ("'", '"', "`"):            # rc16: an unterminated string or name
            raise RSyntax(f"unterminated {v}")
        if kind == "op" and v in self.OPEN:
            self.k += 1
            inner = self.block(self.OPEN[v])
            if v == "(" and self.k < len(self.t) and self.t[self.k] == ("op", "("):   # (f)(x)
                self.k += 1
                return {"expr": inner + [{"call": "", "args": self.args()}]}
            return {"expr": inner, "bracket": v} if v == "[" else {"expr": inner}
        self.k += 1
        return {"tok": (kind, v)}

    def args(self):
        """arguments up to the matching ')': split on top-level commas; `name = value` is a named argument."""
        out, cur, closed = [], [], False
        while self.k < len(self.t):
            kind, v = self.t[self.k]
            if kind == "op" and v == ")":
                self.k += 1
                closed = True
                break
            if kind == "op" and v == ",":
                self.k += 1
                out.append(cur)
                cur = []
                continue
            cur.append(self.atom())
        if not closed:                                          # rc16: a call left open at the end of the file
            raise RSyntax("')' expected before the end of the file")
        out.append(cur)
        res = []
        for a in out:
            if not a:
                continue                                   # empty argument (trailing comma, f(x, ))
            nm = None
            if len(a) >= 2 and ("name" in a[0] or "str" in a[0]) and a[1] == {"tok": ("op", "=")}:
                nm, a = a[0].get("name", a[0].get("str")), a[2:]
            res.append((nm, a[0] if len(a) == 1 else {"expr": a}))
        return res


_R_JOIN = {"file.path", "base::file.path", "here", "here::here", "fs::path", "paste0", "base::paste0"}
_R_IDENT = {"normalizePath", "base::normalizePath", "path.expand", "base::path.expand", "fs::path_abs"}
# R write calls: positional index of the path argument (None: named only) and the names it may have
_R_WRITE = {"write.csv": (1, ("file",)), "write.csv2": (1, ("file",)), "write.table": (1, ("file",)),
            "utils::write.csv": (1, ("file",)), "utils::write.table": (1, ("file",)),
            "readr::write_csv": (1, ("file", "path")), "write_csv": (1, ("file", "path")),
            "write_tsv": (1, ("file", "path")), "readr::write_tsv": (1, ("file", "path")),
            "write_rds": (1, ("file", "path")), "readr::write_rds": (1, ("file", "path")),
            "saveRDS": (1, ("file",)), "save": (None, ("file",)), "writeLines": (1, ("con",)),
            "write": (1, ("file",)), "cat": (None, ("file",)), "sink": (0, ("file",)), "png": (0, ("filename", "file")),
            "pdf": (0, ("file",)), "jpeg": (0, ("filename", "file")), "svg": (0, ("filename", "file")),
            "ggsave": (0, ("filename",)), "ggplot2::ggsave": (0, ("filename",)),
            "arrow::write_parquet": (1, ("sink",)), "write_parquet": (1, ("sink",)),
            "arrow::write_feather": (1, ("sink",)), "write_feather": (1, ("sink",)),
            "data.table::fwrite": (1, ("file",)), "fwrite": (1, ("file",)),
            "openxlsx::write.xlsx": (1, ("file",)), "write.xlsx": (1, ("file",)),
            "writexl::write_xlsx": (1, ("path",)), "write_xlsx": (1, ("path",)),
            "dir.create": (0, ("path",))}


def _r_eval(n):
    if "str" in n:
        return n["str"]
    if "expr" in n and len(n["expr"]) == 1:
        return _r_eval(n["expr"][0])
    if "call" in n:
        name, args = n["call"], n["args"]
        if name in _R_JOIN or name in ("paste", "base::paste"):
            sep = "/" if name in ("file.path", "base::file.path", "here", "here::here", "fs::path") else ""
            if name in ("paste", "base::paste"):
                sep = " "
            parts = []
            for an, a in args:
                v = _r_eval(a)
                if v is None:
                    return None
                if an in ("fsep", "sep"):
                    sep = v
                elif an == "collapse":
                    return None
                elif an is None:
                    parts.append(v)
                else:
                    return None
            return sep.join(parts) if parts else None
        # rc17 (review recheck v16, M6 F2): one positional argument only (fs::path_abs('x', start = base) is not 'x');
        # normalizePath may add mustWork / winslash
        if name in _R_IDENT and args and args[0][0] is None and (
                len(args) == 1 or (name.endswith("normalizePath") and all(an in ("mustWork", "winslash")
                                                                          for an, _a in args[1:]))):
            return _r_eval(args[0][1])
    return None


def _r_walk(n, ctx, out):
    v = _r_eval(n)
    if v is not None:
        out.append((v, ctx))
    if "call" in n:
        w = _R_WRITE.get(n["call"])
        tgt = None
        if w is not None:
            pos = [a for an, a in n["args"] if an is None]
            named = {an: a for an, a in n["args"] if an}
            tgt = next((named[k] for k in w[1] if k in named), None)
            if tgt is None and w[0] is not None and len(pos) > w[0]:
                tgt = pos[w[0]]
        if n["call"] in ("file", "base::file", "gzfile", "bzfile", "xzfile"):
            named = {an: a for an, a in n["args"] if an}
            pos = [a for an, a in n["args"] if an is None]
            mode = named.get("open", pos[1] if len(pos) > 1 else None)
            if mode is not None and "str" in mode and _write_mode(mode["str"]):
                tgt = named.get("description", pos[0] if pos else None)
        # rc16 (review recheck v15, M6 N3): only the destination itself, and the parts of a path built there, are written
        inner = "write" if (ctx == "write" and v is not None) else "read"
        for _an, a in n["args"]:
            _r_walk(a, "write" if a is tgt else inner, out)
    elif "expr" in n:
        inner = "write" if (ctx == "write" and v is not None) else "read"
        for c in n["expr"]:
            _r_walk(c, inner, out)


def _r_show(n):
    if "str" in n:
        return repr(n["str"])
    if "name" in n:
        return n["name"]
    if "call" in n:
        return f"{n['call']}(" + ", ".join((f"{an} = " if an else "") + _r_show(a) for an, a in n["args"]) + ")"
    if "expr" in n:
        value = " ".join(_r_show(c) for c in n["expr"][:4])
        return "[" + value + "]" if n.get("bracket") == "[" else value
    return str(n.get("tok", ("", "?"))[1])


def _r_strip_rmd(text_):
    """an .Rmd file: only the R code chunks are R."""
    chunks = re.findall(r"^```\s*\{[rR][^}]*\}[^\n]*\n(.*?)^```", text_, re.S | re.M)
    return "\n".join(chunks)


def _r_paths(text_, rmd=False):
    if rmd:
        text_ = _r_strip_rmd(text_)
    p = _RParse(_r_tokens(text_))
    out = []
    try:
        nodes = p.block(None)
    except (IndexError, RecursionError, RSyntax):
        return None
    for n in nodes:
        _r_walk(n, "read", out)
    # every string token counts as well (a bare literal in an unknown position is a read)
    seen = {v for v, _c in out}
    out += [(v, "read") for k, v in _r_tokens(text_) if k == "str" and v not in seen]
    return out


def literal_paths(filename, text_):
    """[(path, "read"|"write")] for a .py, .R or .Rmd file; None if the file cannot be parsed (the caller refuses)."""
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".py":
        return _py_paths(text_)
    if ext in (".r", ".rmd"):
        return _r_paths(text_, rmd=ext == ".rmd")
    return []


# ----------------------------------------------------------------------------------------- rc17: read-call allow-list
# rc17 (review recheck v16, M6 F2/F3/F5): only the path argument of a known read call is judged. A read's path argument
# is allowed when it is exactly the run's table or output path from the gate (os.environ['GATE_TABLE_<name>'],
# os.environ['GATE_OUTPUT'], os.environ.get / os.getenv with no default, R Sys.getenv('GATE_TABLE_<name>') with no
# unset =), or an expression that resolves to one literal path (read_args gives kind "path" and the caller checks that
# it names a declared run table or a declared settings file). Anything else is kind "bad": another GATE_ variable, a
# join on a GATE_ variable, a default, start =, a variable that is bound more than once or not to a resolvable value,
# a function parameter, or any expression the scanner cannot resolve. A variable is followed when the file binds its
# name exactly once, to a value that resolves (scope-insensitive: the same name bound in two functions is ambiguous and
# refused). String building that never reaches a read call's path argument is not judged (F5). An unknown call that
# opens a file is found by tracing, as before.
GATE_RUN_KEY = re.compile(r"^(GATE_TABLE_[A-Za-z0-9_]+|GATE_OUTPUT)$")

# Python read calls: dotted name (or method name for a receiver call) -> positional index of the path, keyword names
PY_READ_CALLS = {
    "open": (0, ("file",)), "io.open": (0, ("file",)), "builtins.open": (0, ("file",)), "codecs.open": (0, ("filename",)),
    "gzip.open": (0, ("filename",)), "bz2.open": (0, ("filename",)), "lzma.open": (0, ("filename",)),
    "tarfile.open": (0, ("name",)), "zipfile.ZipFile": (0, ("file",)),
    # rc21 (review recheck v20, A3): the TarFile constructor and class-method openers read the archive they name
    "tarfile.TarFile": (0, ("name",)), "tarfile.TarFile.open": (0, ("name",)), "tarfile.TarFile.taropen": (0, ("name",)),
    "tarfile.TarFile.gzopen": (0, ("name",)), "tarfile.TarFile.bz2open": (0, ("name",)),
    "tarfile.TarFile.xzopen": (0, ("name",)), "shelve.open": (0, ("filename",)),
    "sqlite3.connect": (0, ("database",)), "shutil.copy": (0, ("src",)), "shutil.copy2": (0, ("src",)),
    "shutil.copyfile": (0, ("src",)), "linecache.getline": (0, ("filename",)), "fileinput.input": (0, ("files",)),
    "np.load": (0, ("file",)), "numpy.load": (0, ("file",)), "np.loadtxt": (0, ("fname",)),
    "numpy.loadtxt": (0, ("fname",)), "np.genfromtxt": (0, ("fname",)), "numpy.genfromtxt": (0, ("fname",)),
    "np.fromfile": (0, ("file",)), "numpy.fromfile": (0, ("file",)), "Image.open": (0, ("fp",)),
    "PIL.Image.open": (0, ("fp",)), "h5py.File": (0, ("name",)), "os.open": (0, ("path",)),
    # code loads by path: the path must resolve to a literal code file (hashed as code, or declared in producer.helpers)
    "runpy.run_path": (0, ("path_name",)), "importlib.util.spec_from_file_location": (1, ("location",)),
    "importlib.machinery.SourceFileLoader": (1, ("path",)), "SourceFileLoader": (1, ("path",)),
    "spec_from_file_location": (1, ("location",)),
}
_PY_READ_MODULES = ("pd", "pandas", "pl", "polars", "pyarrow.parquet", "pq", "pyarrow.csv", "pv", "pyarrow.feather",
                    "pandas.io.parsers", "pyarrow.json")
_PY_READ_PREFIX = ("read_", "scan_")
_PY_READ_KW = ("filepath_or_buffer", "path", "io", "source", "path_or_buf", "file", "fname", "filename")
_PY_PATH_METHODS = {"read_text", "read_bytes"}
_PY_HANDLES = {"io.StringIO", "io.BytesIO", "StringIO", "BytesIO", "sys.stdin", "sys.stdin.buffer"}
# rc18 (review recheck v17, M6 N2; owner ruling 3): read calls that return a file handle (their own path is judged
# where they stand); any other read call returns the file's content, which is never a path
_PY_HANDLE_CTORS = {"open", "io.open", "builtins.open", "codecs.open", "gzip.open", "bz2.open", "lzma.open",
                    "tarfile.open", "zipfile.ZipFile", "os.open"}
# rc18 (review recheck v17, M6 N3; owner ruling 4): methods that change the object a name holds (a binding)
_PY_MUTATORS = {"append", "extend", "insert", "update", "setdefault", "pop", "popitem", "clear", "remove", "sort",
                "reverse", "__setitem__", "add", "discard"}


def _py_bindings(tree):
    """name -> list of binding nodes (the assigned value for a plain `name = value`, `name: T = value` or
    `(name := value)`, ("with", expr) for `with expr as name`, None for any other binding).
    rc19 (review recheck v18, M6 F4; owner ruling: counted from the parse tree): every Name stored or deleted anywhere
    in the file (assignment and augmented-assignment targets, for / comprehension / with targets, walrus, del,
    unpacking), every match capture (case p, case [*p], case {**p}, case {'k': p}), parameters, function and class
    names, imports, except names, global / nonlocal declarations, item and attribute assignment and mutating method
    calls on a name. The key "*" is present when the file changes names indirectly (globals() / locals() / vars()
    item assignment or update, exec()): every name is then unresolved."""
    b = {}
    add = lambda nm, v: b.setdefault(nm, []).append(v)
    values = {}

    def base(t):
        while isinstance(t, (ast.Subscript, ast.Attribute, ast.Starred)):
            t = t.value
        return t

    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            values[id(n.targets[0])] = n.value
        elif isinstance(n, (ast.AnnAssign, ast.NamedExpr)) and isinstance(n.target, ast.Name):
            values[id(n.target)] = n.value
        elif isinstance(n, ast.withitem) and isinstance(n.optional_vars, ast.Name):
            values[id(n.optional_vars)] = ("with", n.context_expr)
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            add(n.id, values.get(id(n)))
        elif isinstance(n, (ast.Subscript, ast.Attribute)) and isinstance(n.ctx, (ast.Store, ast.Del)):
            r = base(n)
            if isinstance(r, ast.Name):
                add(r.id, None)                        # p[0] = ..., p.x = ..., del p[0] rebind p
            elif isinstance(r, ast.Call) and _dotted(r.func) in ("globals", "locals", "vars"):
                b["*"] = [None]
        elif isinstance(n, ast.MatchAs) and n.name:
            add(n.name, None)
        elif isinstance(n, ast.MatchStar) and n.name:
            add(n.name, None)
        elif isinstance(n, ast.MatchMapping) and n.rest:
            add(n.rest, None)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            a = n.args
            for x in a.posonlyargs + a.args + a.kwonlyargs + [y for y in (a.vararg, a.kwarg) if y]:
                add(x.arg, None)
            if not isinstance(n, ast.Lambda):
                add(n.name, None)
        elif isinstance(n, ast.ClassDef):
            add(n.name, None)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for al in n.names:
                add((al.asname or al.name).split(".")[0], None)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            add(n.name, None)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            for nm in n.names:
                add(nm, None)
        elif isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Attribute) and f.attr in _PY_MUTATORS:
                r = base(f.value)
                if isinstance(r, ast.Name):
                    add(r.id, None)                    # p.append(...) changes p
                elif isinstance(r, ast.Call) and _dotted(r.func) in ("globals", "locals", "vars"):
                    b["*"] = [None]
            if _dotted(f) in ("exec", "builtins.exec"):
                b["*"] = [None]
    return b


def _py_gate_key(n):
    """(key, has_default) for os.environ['K'] / os.environ.get('K'[, d]) / os.getenv('K'[, d]); else None."""
    if isinstance(n, ast.Subscript) and _dotted(n.value) == "os.environ":
        k = n.slice
        if isinstance(k, ast.Constant) and isinstance(k.value, str):
            return k.value, False
        return "?", False
    if isinstance(n, ast.Call) and _dotted(n.func) in ("os.environ.get", "os.getenv", "environ.get", "getenv") and n.args:
        k = n.args[0]
        key = k.value if isinstance(k, ast.Constant) and isinstance(k.value, str) else "?"
        return key, len(n.args) > 1 or bool(n.keywords)
    return None


def _py_aliases(tree):
    """rc17: imported names -> their full dotted names (import pandas as pd: pd -> pandas; from pandas import read_csv
    as rc: rc -> pandas.read_csv)."""
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for al in n.names:
                if al.asname:
                    out[al.asname] = al.name
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            for al in n.names:
                out[al.asname or al.name] = f"{n.module}.{al.name}"
    return out


def _py_canon_tree(tree, aliases):
    """rc18 (review recheck v17, M6 N2; owner ruling 3): every loaded name that is an imported alias is replaced by its
    full dotted name everywhere (from pathlib import Path as P: P(...) is pathlib.Path(...)), so receivers, wrappers
    and path builders are recognised whatever they were imported as."""
    if not aliases:
        return tree

    class _C(ast.NodeTransformer):
        def visit_Name(self, x):
            full = aliases.get(x.id)
            if isinstance(x.ctx, ast.Load) and full and full != x.id:
                try:
                    new = ast.parse(full, mode="eval").body
                except SyntaxError:
                    return x
                return ast.copy_location(new, x)
            return x
    return ast.fix_missing_locations(_C().visit(tree))


def _canon(name, aliases):
    if not aliases or not name:
        return name
    head, dot, rest = name.partition(".")
    return aliases[head] + dot + rest if head in aliases else name


# names whose .open is a module function (judged by the read-call list), not a method on a value
_PY_MODULE_NAMES = {"gzip", "bz2", "lzma", "tarfile", "zipfile", "shelve", "io", "codecs", "os", "builtins", "Image",
                    "PIL", "h5py", "webbrowser", "dbm", "wave", "sunau", "aifc"}


def _py_archive_handle(v, aliases=None):
    """rc20: whether a name's single binding is an archive handle (zipfile.ZipFile(...), tarfile.open(...)), directly or
    as `with ... as name`"""
    if isinstance(v, tuple) and len(v) == 2 and v[0] == "with":
        v = v[1]
    if not isinstance(v, ast.Call):
        return False
    nm = _dotted(v.func)
    return nm in ("zipfile.ZipFile", "tarfile.open", "tarfile.TarFile") or \
        _canon(nm, aliases) in ("zipfile.ZipFile", "tarfile.open", "tarfile.TarFile")


_PY_TAR_OPENERS = ("tarfile.open", "tarfile.TarFile", "tarfile.TarFile.open", "tarfile.TarFile.taropen", "tarfile.TarFile.gzopen", "tarfile.TarFile.bz2open", "tarfile.TarFile.xzopen")


def _py_handle_kind(v, aliases=None):
    """rc21 (review recheck v20, A3): "zip" or "tar" for a binding that is an archive handle, else None"""
    if isinstance(v, tuple) and len(v) == 2 and v[0] == "with":
        v = v[1]
    if not isinstance(v, ast.Call):
        return None
    nm = _dotted(v.func)
    for c in (nm, _canon(nm, aliases)):
        if c == "zipfile.ZipFile":
            return "zip"
        if c in _PY_TAR_OPENERS:
            return "tar"
    return None


def _py_read_target(n, aliases=None, binds=None):
    """the path argument node of a known Python read call (and whether its mode makes it a write); None otherwise.
    rc17: an imported alias is read as its full name; Path.open() on a name bound once to a Path is a read."""
    if not isinstance(n, ast.Call):
        return None
    raw = _dotted(n.func)
    canon = _canon(raw, aliases)
    name = canon if canon in PY_READ_CALLS else raw
    kw = {k.arg: k.value for k in n.keywords if k.arg}
    # rc21 (review recheck v20, A3): TarFile.open is a class method that opens ANOTHER archive (tf.open(x) reads x),
    # not a member of tf: it is judged like tarfile.open on its name argument
    if binds is not None and isinstance(n.func, ast.Attribute) and n.func.attr in ("open", "taropen", "gzopen",
                                                                                    "bz2open", "xzopen") \
            and isinstance(n.func.value, ast.Name) and len(binds.get(n.func.value.id, [])) == 1 and "*" not in binds \
            and _py_handle_kind(binds[n.func.value.id][0], aliases) == "tar":
        m = n.args[1] if len(n.args) > 1 else kw.get("mode")
        if isinstance(m, ast.Constant) and isinstance(m.value, str) and m.value[:1] in ("w", "a", "x"):
            return None
        tgt = kw.get("name", n.args[0] if n.args else kw.get("fileobj"))
        return tgt if tgt is not None else n.func.value
    if isinstance(n.func, ast.Attribute) and n.func.attr in _PY_PATH_METHODS:
        return n.func.value
    recv_path = isinstance(n.func, ast.Attribute) and (_py_is_path(n.func.value) or (
        binds is not None and isinstance(n.func.value, ast.Name) and len(binds.get(n.func.value.id, [])) == 1
        and isinstance(binds[n.func.value.id][0], ast.AST) and _py_is_path(binds[n.func.value.id][0])))
    # rc19 (review recheck v18, M6 F3): name.open() on a name that is not bound exactly once (or that the file changes
    # indirectly) is judged as a read, so it is refused there instead of disappearing
    if not recv_path and binds is not None and isinstance(n.func, ast.Attribute) and n.func.attr == "open" \
            and isinstance(n.func.value, ast.Name) and n.func.value.id not in _PY_MODULE_NAMES \
            and (len(binds.get(n.func.value.id, [])) != 1 or "*" in binds):
        recv_path = True
    # rc20 (review recheck v19, M6 N2; owner ruling: refuse the whole family): x.open() on any receiver other than a
    # module or a name bound once to an archive handle (zipfile.ZipFile, tarfile.open: .open() reads a member of an
    # archive the gate already judged) is judged as a read of its receiver, so a receiver whose path does not resolve
    # (a directory variable joined with a computed name, an attribute, a call result) is refused at the read
    if not recv_path and binds is not None and isinstance(n.func, ast.Attribute) and n.func.attr == "open":
        r = n.func.value
        if isinstance(r, ast.Name) and r.id in _PY_MODULE_NAMES:
            pass
        elif isinstance(r, ast.Name) and len(binds.get(r.id, [])) == 1 and "*" not in binds \
                and _py_handle_kind(binds[r.id][0], aliases) == "zip":
            pass                         # rc21 (A3): only ZipFile.open(member) reads a member of the judged archive
        elif _dotted(r) in _PY_MODULE_NAMES or _canon(_dotted(r), aliases) in _PY_MODULE_NAMES:
            pass
        elif "tarfile.TarFile" in (_dotted(r), _canon(_dotted(r), aliases)):
            pass                         # rc22 (review recheck v21, N5): the class opener, judged on its name argument
        else:
            recv_path = True
    if isinstance(n.func, ast.Attribute) and n.func.attr == "open" and recv_path:
        m = n.args[0] if n.args else kw.get("mode")
        if isinstance(m, ast.Constant) and _write_mode(m.value):
            return None
        return n.func.value
    spec = PY_READ_CALLS.get(name)
    if spec is None:
        for cand in (raw, canon):
            mod, _d, attr = cand.rpartition(".")
            if attr.startswith(_PY_READ_PREFIX) and mod in _PY_READ_MODULES:
                spec = (0, _PY_READ_KW)
                break
    if spec is None:
        return None
    if name in ("open", "io.open", "builtins.open", "codecs.open", "gzip.open", "bz2.open", "lzma.open", "os.open"):
        m = n.args[1] if len(n.args) > 1 else kw.get("mode", kw.get("flags"))
        if isinstance(m, ast.Constant) and isinstance(m.value, str) and _write_mode(m.value):
            return None
    if name in ("tarfile.open", "tarfile.TarFile", "tarfile.TarFile.open", "tarfile.TarFile.taropen", "tarfile.TarFile.gzopen", "tarfile.TarFile.bz2open", "tarfile.TarFile.xzopen", "zipfile.ZipFile", "shelve.open"):
        m = n.args[1] if len(n.args) > 1 else kw.get("mode", kw.get("flag"))
        if isinstance(m, ast.Constant) and isinstance(m.value, str) and m.value[:1] in ("w", "a", "x", "n"):
            return None
    tgt = next((kw[k] for k in spec[1] if k in kw), None)
    if tgt is None and len(n.args) > spec[0]:
        tgt = n.args[spec[0]]
    return tgt


def _py_judge(n, binds, depth=0):
    """("gate", key) | ("path", value) | ("skip", why) | ("bad", why) for a read call's path argument."""
    if depth > 12:
        return "bad", "it is bound through too many names"
    if isinstance(n, ast.Starred):
        return "bad", "it is unpacked from a list"
    g = _py_gate_key(n)
    if g is not None:
        key, dflt = g
        if dflt:
            return "bad", f"{key} is read with a default (the gate gives no such fallback)"
        if not GATE_RUN_KEY.match(key):
            return "bad", f"{key} is not a run table or output path (only GATE_TABLE_<name> and GATE_OUTPUT are)"
        return "gate", key
    v = _py_eval(n)
    if v is None and not isinstance(n, ast.Name):
        v = _py_eval(_py_subst(n, binds))           # names bound once to a literal path part, inside a join
    if v is not None:
        return "path", v
    if isinstance(n, ast.Name):
        bl = binds.get(n.id, [])
        if "*" in binds:
            return "bad", (f"{n.id} cannot be followed: the file changes names indirectly (globals(), locals(), vars() "
                           f"or exec()), so no variable is known to hold its literal; remove the indirect change, or "
                           f"write the literal path in the read itself (open('cfg/base.txt'))")
        if len(bl) != 1:
            return "bad", (f"{n.id} is bound {len(bl)} times" if bl else f"{n.id} has no literal source in this file")
        v = bl[0]
        if isinstance(v, tuple) and v[0] == "with":
            r = _py_judge(v[1], binds, depth + 1)
            return ("skip", "a file handle") if r[0] == "skip" else r
        if v is None:
            return "bad", f"{n.id} is a parameter, loop variable or other binding with no literal source"
        return _py_judge(v, binds, depth + 1)
    if isinstance(n, ast.Call):
        name = _dotted(n.func)
        if name in _PY_HANDLES:
            return "skip", "an in-memory or standard-input handle"
        # rc18 (review recheck v17, M6 N2; owner ruling 3): a call in the path position must be a handle constructor
        # (open, gzip.open ..., Path(...).open()) or a pass-through (below); the text another read returns is refused
        # a module-level .open() on the read list that is not a handle constructor (shelve.open, Image.open) returns
        # an object, not a file handle, so it is judged as a read (below), not skipped
        is_open_method = (isinstance(n.func, ast.Attribute) and n.func.attr == "open"
                          and not (name in PY_READ_CALLS and name not in _PY_HANDLE_CTORS))
        if name in _PY_HANDLE_CTORS or (is_open_method and _py_read_target(n, None, binds) is not None):
            if _py_read_target(n, None, binds) is not None:
                return "skip", "a file handle opened by another read call (judged there)"
            return "skip", "a handle opened for writing"
        if _py_read_target(n, None, binds) is not None:
            return "bad", (f"it is the content another read call returns ({name or 'a method'}()), not a path: a file "
                           f"named inside another file is not checked; name the file itself with a literal path and "
                           f"declare it")
        # identity wrappers around one argument: str(), os.fspath(), Path(), abspath / normpath / realpath / expanduser
        if (name in _PY_IDENT or name in _PY_PATH) and len(n.args) == 1 and not n.keywords:
            return _py_judge(n.args[0], binds, depth + 1)
        if isinstance(n.func, ast.Attribute) and n.func.attr in ("resolve", "absolute", "expanduser") and not n.args:
            return _py_judge(n.func.value, binds, depth + 1)
    if _dotted(n) in _PY_HANDLES:
        return "skip", "standard input"
    scan = n if isinstance(n, ast.Subscript) else _py_subst(n, binds)
    for x in ast.walk(scan):
        g = _py_gate_key(x)
        if g is not None:
            if not g[0].startswith("GATE_"):                # rc18 (c): not one of the gate's variables
                return "bad", (f"it is built from the environment variable {g[0]}, which the gate does not supply "
                               f"(only the exact GATE_TABLE_<name> / GATE_OUTPUT value is a run path)")
            return "bad", f"it joins or changes the gate's {g[0]} (only the exact GATE_TABLE_<name> / GATE_OUTPUT value is a run path)"
    if "*" in binds:
        return "bad", ("it cannot be resolved: the file binds names indirectly (globals() / exec(), or a computed "
                       "assign() name, list2env, attach, eval or local); remove the indirect binding, or write the "
                       "literal path in the read itself")
    return "bad", "it is not a literal path and not the run's table or output path"


def _py_subst(n, binds, depth=0):
    """a copy of the expression with every name that the file binds exactly once, to an assigned value, replaced by
    that value (to any depth up to 12); other names are left as they are (and so do not evaluate)."""
    import copy

    class _S(ast.NodeTransformer):
        def visit_Name(self, x):
            bl = binds.get(x.id, [])
            if depth < 12 and len(bl) == 1 and isinstance(bl[0], ast.AST) and "*" not in binds:   # rc19
                return _py_subst(copy.deepcopy(bl[0]), binds, depth + 1)
            return x
    return _S().visit(copy.deepcopy(n))


def _py_read_args(text_):
    try:
        tree = ast.parse(text_)
    except SyntaxError:
        return None
    aliases = _py_aliases(tree)
    tree = _py_canon_tree(tree, aliases)           # rc18: aliases resolved for receivers too
    binds = _py_bindings(tree)
    out = []
    for n in ast.walk(tree):
        tgt = _py_read_target(n, aliases, binds)
        if tgt is None:
            continue
        kind, val = _py_judge(tgt, binds)
        seg = (ast.get_source_segment(text_, n) or _dotted(n.func)).replace("\n", " ")
        out.append({"line": getattr(n, "lineno", "?"), "show": seg[:100], "kind": kind, "value": val})
    return out


# R read calls: name (without a package prefix) -> positional index of the path, argument names
R_READ_CALLS = {
    "read.csv": (0, ("file",)), "read.csv2": (0, ("file",)), "read.table": (0, ("file",)), "read.delim": (0, ("file",)),
    "read.delim2": (0, ("file",)), "read.fwf": (0, ("file",)), "readLines": (0, ("con",)), "readRDS": (0, ("file",)),
    "load": (0, ("file",)), "scan": (0, ("file",)), "readChar": (0, ("con",)), "readBin": (0, ("con",)),
    "file": (0, ("description",)), "gzfile": (0, ("description",)), "bzfile": (0, ("description",)),
    "xzfile": (0, ("description",)), "file.copy": (0, ("from",)), "read.dcf": (0, ("file",)),
    "read_csv": (0, ("file",)), "read_csv2": (0, ("file",)), "read_tsv": (0, ("file",)), "read_delim": (0, ("file",)),
    "read_lines": (0, ("file",)), "read_file": (0, ("file",)), "read_rds": (0, ("file",)), "read_table": (0, ("file",)),
    "read_fwf": (0, ("file",)), "read_lines_raw": (0, ("file",)), "vroom": (0, ("file",)),
    "fread": (0, ("input", "file")), "fromJSON": (0, ("txt",)), "read_json": (0, ("path",)),
    "read_yaml": (0, ("file",)), "yaml.load_file": (0, ("input",)), "read_excel": (0, ("path",)),
    "read_xlsx": (0, ("path",)), "read_xls": (0, ("path",)), "read.xlsx": (0, ("xlsxFile", "file")),
    "read_parquet": (0, ("file",)), "read_feather": (0, ("file",)), "read_csv_arrow": (0, ("file",)),
    "read_dta": (0, ("file",)), "read_sav": (0, ("file",)), "read_sas": (0, ("data_file",)), "read_ipc_file": (0, ("file",)),
    # code loads by path: the path must resolve to a literal code file (hashed as code, or declared in producer.helpers)
    "source": (0, ("file",)), "sys.source": (0, ("file",)),
}
_R_HANDLES = {"textConnection", "stdin", "rawConnection"}


def _r_base(name):
    return name.split("::")[-1].split(":::")[-1]


def _r_read_target(n):
    if "call" not in n:
        return None
    spec = R_READ_CALLS.get(_r_base(n["call"]))
    if spec is None:
        return None
    named = {an: a for an, a in n["args"] if an}
    pos = [a for an, a in n["args"] if an is None]
    if _r_base(n["call"]) in ("file", "gzfile", "bzfile", "xzfile"):
        mode = named.get("open", pos[1] if len(pos) > 1 else None)
        if mode is not None and "str" in mode and _write_mode(mode["str"]):
            return None
        if not n["args"]:
            return None                                        # file() with no description: an anonymous temp file
    tgt = next((named[k] for k in spec[1] if k in named), None)
    if tgt is None and len(pos) > spec[0]:
        tgt = pos[spec[0]]
    if tgt is not None and _r_base(n["call"]) == "fromJSON" and "str" in tgt and tgt["str"].lstrip()[:1] in "{[":
        return None                                            # fromJSON('{"a": 1}') parses JSON text, not a file
    if tgt is not None and _r_base(n["call"]) == "fromJSON" and (_r_gate_key(tgt) or ("", 0))[0] == "GATE_TABLES":
        return None                                            # the run's table map is JSON text, not a file
    return tgt


_R_ASSIGN = ("<-", "=", "<<-")


def _r_bindings(nodes):
    """name -> list of value nodes (None for a binding with no single resolvable value)."""
    b = {}
    add = lambda nm, v: b.setdefault(nm, []).append(v)

    def root(x):
        """the variable a replacement target changes: p in p[1], p[[1]], p$a, names(p), substr(p, 1, 3)."""
        while True:
            if "name" in x:
                return re.split(r"[$@]", x["name"])[0]
            if "call" in x and x["args"]:
                x = x["args"][0][1]
                continue
            if "expr" in x and x["expr"]:
                x = x["expr"][0]
                continue
            return None

    def scan(seq):
        for i, x in enumerate(seq):
            # rc18 (review recheck v17, M6 N3; owner ruling 4): a replacement assignment (p[1] <- , p[[1]] = ,
            # p$a <<- , names(p) <- , substr(p, 1, 3) <- ) is a binding of p
            if x.get("tok") in [("op", o) for o in _R_ASSIGN] and i >= 1:
                k = i - 1
                if "expr" in seq[k]:
                    while k >= 0 and "expr" in seq[k]:
                        k -= 1
                    if k >= 0 and ("name" in seq[k] or "call" in seq[k]) and root(seq[k]):
                        add(root(seq[k]), None)
                elif "call" in seq[k] and _r_base(seq[k]["call"]) not in ("function", "if", "for", "while") \
                        and root(seq[k]):
                    add(root(seq[k]), None)
                elif "name" in seq[k] and re.search(r"[$@]", seq[k]["name"]):
                    add(root(seq[k]), None)
            if x.get("tok") in (("op", "->"), ("op", "->>")) and i + 1 < len(seq) and ("name" in seq[i + 1]) \
                    and re.search(r"[$@]", seq[i + 1]["name"]):
                add(root(seq[i + 1]), None)
            if "name" in x and i + 1 < len(seq) and seq[i + 1].get("tok") in [("op", o) for o in _R_ASSIGN]:
                v = seq[i + 2] if i + 2 < len(seq) else None
                nxt = seq[i + 3] if i + 3 < len(seq) else None
                if v is not None and nxt is not None and "tok" in nxt and nxt["tok"][1] not in (";",):
                    v = None                                   # a compound value (p <- a + b)
                add(x["name"], v)
            if x.get("tok") in (("op", "->"), ("op", "->>")) and i + 1 < len(seq) and "name" in seq[i + 1]:
                add(seq[i + 1]["name"], None)
            if "name" in x and x["name"] == "for" and i + 1 < len(seq) and "expr" in seq[i + 1]:
                inner = seq[i + 1]["expr"]
                if inner and "name" in inner[0]:
                    add(inner[0]["name"], None)
            # rc19 (review recheck v18, M6 F4): `for (p in x)` parses as a call to for(); its first argument starts with
            # the loop variable
            if "call" in x and _r_base(x["call"]) == "for" and x["args"]:
                a0 = x["args"][0][1]
                first = a0["expr"][0] if "expr" in a0 and a0["expr"] else a0
                if "name" in first:
                    add(re.split(r"[$@]", first["name"])[0], None)
            if "call" in x:
                if _r_base(x["call"]) == "function":
                    for an, a in x["args"]:
                        add(an if an else a.get("name", "?"), None)
                if _r_base(x["call"]) in ("assign", "delayedAssign", "makeActiveBinding") and x["args"] \
                        and "str" in x["args"][0][1]:
                    add(x["args"][0][1]["str"], None)
                elif _r_base(x["call"]) in ("assign", "delayedAssign", "makeActiveBinding", "list2env", "attach",
                                            "sys.source", "eval", "evalq", "local"):
                    # rc19 (owner ruling): a name bound indirectly (a computed assign() name, list2env, attach, eval)
                    # makes every name of the file unresolved
                    b["*"] = [None]
                for _an, a in x["args"]:
                    scan([a] if "expr" not in a else a["expr"])
                    if "call" in a and "expr" in a:
                        pass
            elif "expr" in x:
                scan(x["expr"])

    scan(nodes)
    return b


def _r_gate_key(n):
    if "call" in n and _r_base(n["call"]) == "Sys.getenv":
        if not n["args"]:
            return "?", False
        an, a = n["args"][0]
        key = a["str"] if "str" in a and an in (None, "x") else "?"
        return key, len(n["args"]) > 1
    return None


_R_CONNECTIONS = ("file", "gzfile", "bzfile", "xzfile", "url")


def _r_judge(n, binds, depth=0):
    if depth > 12:
        return "bad", "it is bound through too many names"
    if "expr" in n and len(n["expr"]) == 1:
        return _r_judge(n["expr"][0], binds, depth + 1)
    g = _r_gate_key(n)
    if g is not None:
        key, dflt = g
        if dflt:
            return "bad", f"{key} is read with unset = or other arguments (the gate gives no such fallback)"
        if not GATE_RUN_KEY.match(key):
            return "bad", f"{key} is not a run table or output path (only GATE_TABLE_<name> and GATE_OUTPUT are)"
        return "gate", key
    v = _r_eval(n)
    if v is None and "name" not in n:
        v = _r_eval(_r_subst(n, binds))             # names bound once to a literal path part, inside a join
    if v is not None:
        return "path", v
    # rc20 (review recheck v19, M6 N3): under an indirect binder every variable read path is refused. rc21 (review
    # recheck v20, A2 and (c)): this is judged first, list elements included, and the only binding that keeps its own
    # message is a content read (readLines(), read.csv() ...); a connection constructor (file(), gzfile() ...) is a
    # variable like any other, because the indirect binder can replace it
    if "name" in n and "*" in binds and not (len(binds.get(n["name"], [])) == 1 and isinstance(binds[n["name"]][0], dict)
                                             and "call" in binds[n["name"]][0]
                                             and _r_base(binds[n["name"]][0]["call"]) in R_READ_CALLS
                                             and _r_base(binds[n["name"]][0]["call"]) not in _R_CONNECTIONS):
        return "bad", (f"{n['name']} cannot be followed: the file binds names indirectly (a computed assign() name, "
                       f"list2env, attach, eval or local), so no variable is known to hold its literal; remove the "
                       f"indirect binding, or write the literal path in the read itself (readLines('cfg/base.txt'), "
                       f"or readLines(file('cfg/base.txt')) for a connection)")
    if "name" in n and re.search(r"[$@]", n["name"]):
        # rc22 (corpus v02: the 11 false refusals): the style guide's settings list (CONFIG <- list(orders_path =
        # Sys.getenv('GATE_TABLE_orders'), ...), read as cfg$orders_path) is followed to the element's value
        el = _r_config_element(n["name"], binds)
        if el is not None:
            return _r_judge(el, binds, depth + 1)
        # rc19 (review recheck v18, M6 F4; owner ruling): a read path held in a list element (cfg$path) is not a
        # variable bound once
        return "bad", (f"{n['name']} is a list element, not a variable bound once: bind the path to its own name once, "
                       f"with a literal (p <- 'shared/limits.txt'), or write the literal path in the read itself")
    if "name" in n:
        bl = binds.get(n["name"], [])
        if len(bl) != 1:
            return "bad", (f"{n['name']} is bound {len(bl)} times" if bl else
                           f"{n['name']} has no literal source in this file")
        if bl[0] is None:
            return "bad", f"{n['name']} is a parameter, loop variable or compound value with no literal source"
        return _r_judge(bl[0], binds, depth + 1)
    if "call" in n:
        base = _r_base(n["call"])
        if base in _R_HANDLES:
            return "skip", "an in-memory or standard-input connection"
        # rc18 (review recheck v17, M6 N2; owner ruling 3): a call in the path position must be a connection
        # constructor (file, gzfile, bzfile, xzfile, url) or a pass-through (below); the text another read returns
        # (readLines, read.csv ...) is refused
        if base in ("file", "gzfile", "bzfile", "xzfile", "url"):
            if _r_read_target(n) is not None:
                return "skip", "a connection opened by another call (judged there)"
            if base == "url":
                return "skip", "a network connection, not a project file (known limit 4d)"
            return "skip", "a connection opened for writing"
        if _r_read_target(n) is not None:
            return "bad", (f"it is the content another read call returns ({base}()), not a path: a file named inside "
                           f"another file is not checked; name the file itself with a literal path and declare it")
        if base in ("normalizePath", "path.expand", "path_abs", "path_norm", "path_real") and len(n["args"]) == 1 \
                and n["args"][0][0] is None:
            return _r_judge(n["args"][0][1], binds, depth + 1)
        if base == "normalizePath" and n["args"] and n["args"][0][0] is None \
                and all(an in ("mustWork", "winslash") for an, _a in n["args"][1:]):
            return _r_judge(n["args"][0][1], binds, depth + 1)

    def has_gate(x):
        if _r_gate_key(x) is not None:
            return True
        return any(has_gate(a) for _an, a in x.get("args", [])) or any(has_gate(c) for c in x.get("expr", []))
    if has_gate(_r_subst(n, binds)):
        return "bad", "it joins or changes an environment variable (Sys.getenv; only the exact GATE_TABLE_<name> / GATE_OUTPUT value is a run path)"
    if "*" in binds:
        return "bad", ("it cannot be resolved: the file binds names indirectly (globals() / exec(), or a computed "
                       "assign() name, list2env, attach, eval or local); remove the indirect binding, or write the "
                       "literal path in the read itself")
    return "bad", "it is not a literal path and not the run's table or output path"


_R_LISTS = "\x00lists"


def _r_list_literals(nodes):
    """rc22: every list(...) call node in the parsed file."""
    out = []

    def walk(n):
        if not isinstance(n, dict):
            return
        if n.get("call") == "list":
            out.append(n)
        for _an, a in n.get("args", []):
            walk(a)
        for c in n.get("expr", []):
            walk(c)
    for n in nodes:
        walk(n)
    return out


def _r_config_element(name, binds):
    """rc22: the value node of a list element read as <base>$<elem>, or None. It is followed only when exactly one
    list(...) literal in the file has an element named <elem>; that list is bound to one name L that is never
    rebound to anything else; no binding writes an element named <elem> (L$elem <-, x[['elem']] <-); there is no
    indirect binder; and <base> is L itself or a name with no other literal binding (a function parameter such as cfg,
    or a default cfg = L)."""
    m = re.fullmatch(r"([A-Za-z.][A-Za-z0-9._]*)\$([A-Za-z.][A-Za-z0-9._]*)", name)
    if not m or "*" in binds:
        return None
    base, elem = m.groups()
    hits = []
    for nm, bl in binds.items():
        if nm == _R_LISTS:
            continue
        for v in bl:
            if isinstance(v, dict) and v.get("call") == "list":
                for an, a in v.get("args", []):
                    if an == elem:
                        hits.append((nm, a))
    # every list(...) literal anywhere in the file (an inline list passed as an argument is another source)
    if len(hits) != 1 or sum(1 for v in binds.get(_R_LISTS, []) if any(an == elem for an, _a in v.get("args", []))) != 1:
        return None
    owner, val = hits[0]
    if "$" in owner or "[" in owner:
        return None
    if [v for v in binds.get(owner, []) if v is not None and not (isinstance(v, dict) and v.get("call") == "list")]:
        return None
    if len([v for v in binds.get(owner, []) if v is not None]) != 1:
        return None
    # a write to the list that is not owner$<other element> <- (owner[['x']] <-, assign('owner', ...)) stops it
    other = sum(len(bl) for k, bl in binds.items() if k.startswith(owner + "$") and k != f"{owner}${elem}")
    if sum(1 for v in binds.get(owner, []) if v is None) > other:
        return None
    if any(re.search(r"(\$|\[\[\s*['\"])" + re.escape(elem) + r"\b", k) for k in binds):
        return None
    if base != owner:
        bb = binds.get(base, [])
        if any(v is not None and v != {"name": owner} for v in bb):
            return None
    return val


def _r_subst(n, binds, depth=0):
    """the R node with every name bound exactly once, to a single value, replaced by that value (up to depth 12)."""
    if "name" in n:
        bl = binds.get(n["name"], [])
        if depth < 12 and len(bl) == 1 and bl[0] is not None and "*" not in binds \
                and not re.search(r"[$@]", n["name"]):                       # rc19: no list elements, no indirect names
            return _r_subst(bl[0], binds, depth + 1)
        return n
    if "call" in n:
        return {"call": n["call"], "args": [(an, _r_subst(a, binds, depth)) for an, a in n["args"]]}
    if "expr" in n:
        return {"expr": [_r_subst(c, binds, depth) for c in n["expr"]]}
    return n


def _r_read_args(text_, rmd=False):
    if rmd:
        text_ = _r_strip_rmd(text_)
    try:
        nodes = _RParse(_r_tokens(text_)).block(None)
    except (IndexError, RecursionError, RSyntax):
        return None
    binds = _r_bindings(nodes)
    binds[_R_LISTS] = _r_list_literals(nodes)
    out = []

    def walk(n):
        tgt = _r_read_target(n)
        if tgt is not None:
            kind, val = _r_judge(tgt, binds)
            out.append({"line": "?", "show": _r_show(n)[:100], "kind": kind, "value": val})
        for _an, a in n.get("args", []):
            walk(a)
        for c in n.get("expr", []):
            walk(c)
    for n in nodes:
        walk(n)
    return out


# rc22 (owner ruling of 2026-12-01: REFUSE and FLAG): the read-path refusals a realistic mistake depends on (a stale
# fallback path, an environment variable the gate does not supply) stay refusals; every other form the gate cannot
# follow statically passes with a named flag for the Risk Reviewer. The traced fixture runs still refuse any file a run
# actually reads outside its declared tables and settings files, and the result is still compared with the expected one.
_PATH_REFUSE = (re.compile(r"is read with (a default|unset =)"), re.compile(r"is not a run table or output path"),
                re.compile(r"environment variable \S+, which the gate does not supply"))
_PATH_FLAG_CODES = (("cannot be followed", "indirect-binding"), ("cannot be resolved", "indirect-binding"),
                    ("is a list element", "list-element-path"), ("is bound", "rebound-path-variable"),
                    ("no literal source", "unfollowed-path-variable"), ("the content another read call returns",
                                                                         "path-read-from-file"),
                    ("joins or changes", "changed-run-path"), ("unpacked from a list", "unfollowed-path-variable"),
                    ("too many names", "unfollowed-path-variable"))


_ENV_READ = {"r": re.compile(r"""Sys\.getenv\(\s*["']([^"']+)["']\s*([),])"""),
             "py": re.compile(r"""(?:environ\.get|getenv)\(\s*["']([^"']+)["']\s*([),])|environ\[\s*["']([^"']+)["']\s*\]""")}
_RUN_KEY = re.compile(r"GATE_TABLE_\w+|GATE_OUTPUT")


def _parts(text_):
    """Split arguments/entries without crossing quotes or nested brackets."""
    out, start, depth, quote, escaped = [], 0, 0, None, False
    for i, ch in enumerate(text_):
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                out.append(text_[start:i].strip())
                return out
            depth -= 1
        elif ch == ',' and depth == 0:
            out.append(text_[start:i].strip())
            start = i + 1
    out.append(text_[start:].strip())
    return out


_ELEMENT = re.compile(r"([A-Za-z_]\w*)\s*(?:\$([\w.]+)|\[\[?\s*(['\"])(.*?)\3\s*\]\]?|\[\s*(\d+)\s*\])")


def _path_refs(line):
    """Keep a literal element selection attached to its container."""
    refs = []
    def element(m):
        refs.append(m.group(0))
        return ' '
    rest = _ELEMENT.sub(element, line)
    return refs + _names(rest)


def _selection(var):
    m = _ELEMENT.fullmatch(re.sub(r"\s+(?=\[)", "", var))
    if not m:
        return var, None
    key = m.group(2) if m.group(2) is not None else m.group(4)
    return m.group(1), key if key is not None else int(m.group(5))


def _bindings(text_, lang, var):
    """rc24: only bindings of the selected variable or literal container element."""
    base, key = _selection(var)
    if lang == 'py':
        try:
            tree = ast.parse(text_)
        except SyntaxError:
            return []
        out = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
                continue
            value = node.value
            if value is None:
                continue
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(target, ast.Name) and target.id == base:
                    if key is None:
                        out.append(ast.unparse(value))
                    elif isinstance(value, ast.Dict):
                        out += [ast.unparse(v) for k, v in zip(value.keys, value.values)
                                if isinstance(k, ast.Constant) and k.value == key]
                    elif isinstance(value, (ast.List, ast.Tuple)) and isinstance(key, int) and key < len(value.elts):
                        out.append(ast.unparse(value.elts[key]))
                    elif isinstance(value, ast.Name):
                        out.append(f'{value.id}[{key!r}]')
                elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) \
                        and target.value.id == base and isinstance(target.slice, ast.Constant) \
                        and key is not None and target.slice.value == key:
                    out.append(ast.unparse(value))
        return out
    v = re.escape(base)
    lhs = rf"(?<![\w.$@])({v}(?:\$[\w.]+|\[\[?[^\]]*\]\]?|@[\w.]+)*)\s*(?:<<?-|=(?!=))\s*(.+)"
    out = []
    for target, value in re.findall(lhs, text_):
        tb, tk = _selection(target)
        if tb == base and tk == key:
            out.append(value)
        elif target == base and key is not None:
            if value.lstrip().startswith('list('):
                for part in _parts(value[value.index('(') + 1:]):
                    m = re.match(r'([\w.]+)\s*=\s*(.*)', part, re.S)
                    if m and m.group(1) == key:
                        out.append(m.group(2))
            elif re.fullmatch(r'[A-Za-z_]\w*', value.strip()):
                out.append(f'{value.strip()}[[{key!r}]]')
    if key is None:
        out += re.findall(rf"""assign\(\s*["']{v}["']\s*,(.+)""", text_)
    return out


def _call_args(text_, lang, var):
    """rc24: follow only the actual argument matching the path parameter."""
    base, key = _selection(var)
    fdef = (r"([A-Za-z_.][\w.]*)\s*(?:<<?-|=)\s*function\s*\(([^)]*)\)" if lang == "r"
            else r"def\s+([A-Za-z_]\w*)\s*\(([^)]*)\)")
    out = []
    for fn, params in re.findall(fdef, text_):
        names = [re.split(r'[=:]', p.strip())[0].strip() for p in _parts(params)]
        if base not in names:
            continue
        position = names.index(base)
        calls = re.finditer(rf"(?<![\w.$]){re.escape(fn)}\s*\(", re.sub(fdef, "", text_))
        body = re.sub(fdef, "", text_)
        for call in calls:
            parts = _parts(body[call.end():])
            named, positional = {}, []
            for part in parts:
                m = re.match(r'([A-Za-z_]\w*)\s*=(?!=)\s*(.*)', part, re.S)
                if m:
                    named[m.group(1)] = m.group(2)
                else:
                    positional.append(part)
            # Named arguments reserve their parameters in R's argument matching.
            available = [n for n in names if n not in named] if lang == 'r' else names
            idx = available.index(base) if base in available else position
            value = named.get(base, positional[idx] if idx < len(positional) else '')
            if value:
                out.append(f'{value}[{key!r}]' if key is not None else value)
    return out


def _self_transform(value, lang, var):
    """A value requiring the old path is a reviewable transformation, not an independent fallback."""
    if lang == 'py':
        try:
            n = ast.parse(value, mode='eval').body
        except SyntaxError:
            return False
        def carries(n):
            if isinstance(n, ast.Name):
                return n.id == var
            if isinstance(n, ast.BinOp):
                return carries(n.left) or carries(n.right)
            if isinstance(n, ast.BoolOp):
                return all(carries(v) for v in n.values)
            if isinstance(n, ast.IfExp):
                return carries(n.body) and carries(n.orelse)
            if isinstance(n, ast.Call):
                return ((isinstance(n.func, ast.Attribute) and carries(n.func.value)) or
                        any(carries(a) for a in n.args) or any(carries(k.value) for k in n.keywords))
            return False
        return carries(n)
    return value.strip() == var or bool(re.match(r'[\w.:]+\s*\(', value.strip()) and var in _names(value))


_NOT_NAMES = {"if", "else", "not", "and", "or", "in", "is", "None", "True", "False", "NULL", "TRUE", "FALSE", "NA",
              "function", "return", "for", "while", "def", "lambda"}


def _first_arg(show):
    """The first argument of a call's text (the path argument), up to its top-level comma or closing parenthesis."""
    if "(" not in show:
        return ""
    arg = _parts(show[show.find("(") + 1:])[0]
    return re.sub(r"^[A-Za-z_]\w*\s*=(?!=)\s*", "", arg)


def _names(line):
    """The bare variable names a code fragment uses (not called functions, attributes, quoted text or keywords)."""
    return [n for n in re.findall(r"(?<![\w.$@'\"])([A-Za-z_][\w]*)(?![\w(.])", re.sub(r"(['\"]).*?\1", "", line))
            if n not in _NOT_NAMES]


def _env_source(text_, lang, r):
    """rc22: a read that would only be flagged stays refused when its path takes a value from the environment the gate
    does not give: every binding of its path variable (and the read itself) is scanned for environment reads. A
    variable that is not one of the gate's (GATE_...), a gate variable read with a default, or a run key that another
    binding of the same variable gives a literal or environment fallback is the realistic stale-fallback mistake (the
    fixture run takes the fallback and matches; a real run reads another file). None, or the refusal text.

    rc24: parameter positions and literal container keys restrict which values can reach the path.
    Quoted arguments of a self-transformation do not by themselves establish a fallback.

    rc23 (review recheck v22, provenance): the scan follows the value back a bounded way (three steps): names on a
    binding's right-hand side, a list's or dict's element writes and literal (cfg$path <-, cfg['path'] =), and the
    arguments of calls to a local function whose parameter is read. rc23 (F3): a run key rebound only through a
    function of itself (p <- normalizePath(p)) is a flag, not a fallback."""
    if not text_:
        return None
    m = re.match(r"([A-Za-z_.][\w.]*)(?:\$[\w.]+|\[[^\]]*\])* (?:is |cannot |has )", r["value"])
    var = m.group(1) if m and m.group(1) not in ("it",) else None
    show = r.get("show", "")
    path = _first_arg(show)
    starts = _path_refs(path) or ([var] if var else [])
    src, own = [path], []
    if starts:
        seen, todo = set(starts), [(n, 0) for n in starts]
        while todo:
            nm, depth = todo.pop(0)
            got = _bindings(text_, lang, nm) + _call_args(text_, lang, nm)
            if nm == var:
                own = _bindings(text_, lang, nm)
            src += got
            if depth >= 3:
                continue
            for line in got:
                for n2 in _path_refs(line):
                    if n2 not in seen:
                        seen.add(n2)
                        todo.append((n2, depth + 1))
    if re.search(r"""assign\(\s*[^"'\s]""", text_):                    # a computed assign() name can bind anything
        src += re.findall(r"assign\((.+)", text_)
    rebound = r.get("code") == "rebound-path-variable"
    for line in src:
        for g in _ENV_READ[lang].finditer(line):
            name, more = (g.group(1), g.group(2)) if g.group(1) else (g.group(3), "]")
            if not name.startswith("GATE_"):                   # not one of the gate's variables (as rc18)
                return (f"it is built from the environment variable {name}, which the gate does not supply for a run "
                        f"(only GATE_TABLE_<name> and GATE_OUTPUT are)")
            if more == ",":                                    # rc23: any gate variable read with a default
                return f"{name} is read with a default (the gate gives no such fallback)"
            if not _RUN_KEY.fullmatch(name):                   # GATE_ROOT / GATE_DIR ...: changed-run-path stays a flag
                continue
            if rebound and any(g.group(0) not in x and not _self_transform(x, lang, var) for x in own):
                return (f"{name} is the run path, but another binding of {var} gives it a fallback (the gate gives "
                        f"no such fallback; read the run path once and do not replace it)")
    return None


def _split_refuse_flag(out, text_=None, lang=None):
    for r in out or []:
        if r["kind"] == "bad" and not any(x.search(r["value"]) for x in _PATH_REFUSE):
            r["code"] = next((c for k, c in _PATH_FLAG_CODES if k in r["value"]), "unresolved-read-path")
            why = _env_source(text_, lang, r)
            if why:
                r["value"] = f"{why}; also: {r['value']}"     # rc23: the refusal keeps the read's own finding
                del r["code"]
            else:
                r["kind"] = "flag"
    return out


def read_args(filename, text_):
    """rc17: [{"line", "show", "kind", "value"}] for every known read call in a .py, .R or .Rmd file: kind "gate"
    (value: the GATE_TABLE_<name> / GATE_OUTPUT key), "path" (value: the literal path it resolves to; the caller checks
    it names a declared run table or settings file), "skip" (a handle opened by another read call, judged there) or
    "bad" (value: why it is refused). None if the file cannot be parsed."""
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".py":
        return _split_refuse_flag(_py_read_args(text_), text_, "py")
    if ext in (".r", ".rmd"):
        return _split_refuse_flag(_r_read_args(text_, rmd=ext == ".rmd"), text_, "r")
    return []


def r_parse_problem(filename, text_, rscript=None, timeout=60):
    """rc17 (review recheck v16, M6 F4): R's own parser (Rscript parse(file =)) on a .R file, or the R chunks of an .Rmd
    file: None when it parses, else the parser's message. Without Rscript the file cannot be checked: a message."""
    import shutil
    import subprocess
    import tempfile
    rs = rscript or os.environ.get("GATE_RSCRIPT") or shutil.which("Rscript")
    if not rs:
        return "Rscript is not available to parse it"
    src = _r_strip_rmd(text_) if filename.lower().endswith(".rmd") else text_
    import hashlib
    key = (rs, hashlib.sha256(src.encode("utf-8", "replace")).hexdigest())
    if key in _R_PARSE_CACHE:
        return _R_PARSE_CACHE[key]
    res = _r_parse_run(rs, filename, src, timeout)
    if res is None or not res.startswith("Rscript could not run"):
        _R_PARSE_CACHE[key] = res
    return res


_R_PARSE_CACHE = {}


def _r_parse_run(rs, filename, src, timeout):
    import subprocess
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".R", prefix="gate-rparse-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(src)
        try:
            r = subprocess.run([rs, "--vanilla", "-e",
                                "e <- tryCatch({invisible(parse(file = commandArgs(TRUE)[1], keep.source = FALSE)); ''},"
                                " error = function(e) conditionMessage(e)); cat(e); quit(status = if (nzchar(e)) 3 else 0)",
                                tmp], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            return f"Rscript could not run ({type(e).__name__})"
        if r.returncode == 0:
            return None
        msg = (r.stdout or r.stderr or "").strip().replace(tmp, os.path.basename(filename)).replace("\n", " ")
        return msg[:200] or f"Rscript exited with status {r.returncode}"
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
