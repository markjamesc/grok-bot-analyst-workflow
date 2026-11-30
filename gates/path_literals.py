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
  (None), and the gate refuses it, as Python's ast does."""
from __future__ import annotations
import re as _re
PATHY = _re.compile(r"(?:\\|[^\s]/|/[^\s])|\.[A-Za-z][A-Za-z0-9]{0,7}$")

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


def _py_ok(n):
    """True when an expression is a resolved path part: a literal path, a run path from the gate, or a path built
    only from such parts."""
    if _py_eval(n) is not None or _py_gate_env(n):
        return True
    if isinstance(n, ast.Call) and not n.keywords:
        name = _dotted(n.func)
        if name in _PY_JOIN or name in _PY_PATH or (name in _PY_IDENT and len(n.args) == 1):
            return bool(n.args) and all(_py_ok(a) for a in n.args)
        if isinstance(n.func, ast.Attribute) and n.func.attr == "joinpath":
            return _py_ok(n.func.value) and all(_py_ok(a) for a in n.args)
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Div, ast.Add)):
        return _py_ok(n.left) and _py_ok(n.right)
    return False


def _py_pathy_str(n):
    return isinstance(n, ast.Constant) and isinstance(n.value, str) and bool(PATHY.search(n.value))


def _py_unresolved(tree, text_):
    out = []
    for n in ast.walk(tree):
        build = False
        if isinstance(n, ast.Call):
            name = _dotted(n.func)
            if name in _PY_JOIN or name in _PY_PATH:
                build = True
            elif isinstance(n.func, ast.Attribute) and n.func.attr == "joinpath":
                build = True
            elif isinstance(n.func, ast.Attribute) and n.func.attr == "format" and _py_pathy_str(n.func.value):
                build = True
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div) and _py_is_path(n.left):
            build = True
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            build = any(_py_pathy_str(x) for x in ast.walk(n) if isinstance(x, ast.Constant))
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) and _py_pathy_str(n.left):
            build = True
        elif isinstance(n, ast.JoinedStr) and any(isinstance(v, ast.FormattedValue) for v in n.values):
            build = any(_py_pathy_str(v) for v in n.values)
        if build and not _py_ok(n):
            seg = (ast.get_source_segment(text_, n) or type(n).__name__).replace("\n", " ")
            out.append(f"line {getattr(n, 'lineno', '?')}: {seg[:100]}")
    return out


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
            return {"expr": inner}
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
        if name in _R_IDENT and args:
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


_R_PATH_BUILD = {"file.path", "base::file.path", "here", "here::here", "fs::path", "normalizePath",
                 "base::normalizePath", "path.expand", "base::path.expand", "fs::path_abs"}
_R_STR_BUILD = {"paste", "base::paste", "paste0", "base::paste0", "sprintf", "base::sprintf", "glue", "glue::glue",
                "str_c", "stringr::str_c", "str_glue", "stringr::str_glue"}


def _r_gate_env(n):
    return ("call" in n and n["call"] in ("Sys.getenv", "base::Sys.getenv") and n["args"]
            and "str" in n["args"][0][1] and n["args"][0][1]["str"].startswith("GATE_"))


def _r_ok(n):
    if _r_eval(n) is not None or _r_gate_env(n):
        return True
    if "expr" in n and len(n["expr"]) == 1:
        return _r_ok(n["expr"][0])
    if "call" in n and n["call"] in _R_PATH_BUILD | {"paste", "base::paste", "paste0", "base::paste0"}:
        return bool(n["args"]) and all(an in (None, "fsep", "sep") and _r_ok(a) for an, a in n["args"])
    return False


def _r_show(n):
    if "str" in n:
        return repr(n["str"])
    if "name" in n:
        return n["name"]
    if "call" in n:
        return f"{n['call']}(" + ", ".join((f"{an} = " if an else "") + _r_show(a) for an, a in n["args"]) + ")"
    if "expr" in n:
        return " ".join(_r_show(c) for c in n["expr"][:4])
    return str(n.get("tok", ("", "?"))[1])


def _r_unresolved(n, out):
    if "call" in n:
        build = n["call"] in _R_PATH_BUILD or (
            n["call"] in _R_STR_BUILD and any("str" in a and PATHY.search(a["str"]) for _an, a in n["args"]))
        if build and not _r_ok(n):
            out.append(_r_show(n)[:100])
        for _an, a in n["args"]:
            _r_unresolved(a, out)
    elif "expr" in n:
        for c in n["expr"]:
            _r_unresolved(c, out)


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


def unresolved_paths(filename, text_):
    """rc16 (review recheck v15, M6 N4): descriptions of the path-building expressions in a .py, .R or .Rmd file that
    do not resolve to a literal path ([] if none; None if the file cannot be parsed)."""
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".py":
        try:
            tree = ast.parse(text_)
        except SyntaxError:
            return None
        return _py_unresolved(tree, text_)
    if ext in (".r", ".rmd"):
        src = _r_strip_rmd(text_) if ext == ".rmd" else text_
        try:
            nodes = _RParse(_r_tokens(src)).block(None)
        except (IndexError, RecursionError, RSyntax):
            return None
        out = []
        for n in nodes:
            _r_unresolved(n, out)
        return out
    return []


def literal_paths(filename, text_):
    """[(path, "read"|"write")] for a .py, .R or .Rmd file; None if the file cannot be parsed (the caller refuses)."""
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".py":
        return _py_paths(text_)
    if ext in (".r", ".rmd"):
        return _r_paths(text_, rmd=ext == ".rmd")
    return []
