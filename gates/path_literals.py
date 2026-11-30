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
closed): a file named in a read context that the traced runs never read is refused by the gate."""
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
        while n is not None:
            if id(n) in writes:
                return "write"
            n = parent.get(id(n))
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
        out, cur = [], []
        while self.k < len(self.t):
            kind, v = self.t[self.k]
            if kind == "op" and v == ")":
                self.k += 1
                break
            if kind == "op" and v == ",":
                self.k += 1
                out.append(cur)
                cur = []
                continue
            cur.append(self.atom())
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
        for _an, a in n["args"]:
            _r_walk(a, "write" if (a is tgt or ctx == "write") else ctx, out)
    elif "expr" in n:
        for c in n["expr"]:
            _r_walk(c, ctx, out)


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
    except (IndexError, RecursionError):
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
