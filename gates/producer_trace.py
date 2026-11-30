"""rc11 (review recheck v10, M6): run a code producer under OS-level file tracing and report every project file it opened
for reading.

The producer is run with the project root as working directory and these environment variables:
  GATE_TABLES      JSON {table name: project-relative path of the fixture CSV}
  GATE_TABLE_<n>   the same path for table <n> (one variable per table, for R scripts)
  GATE_OUTPUT      absolute path of the CSV the producer must write (a temporary file outside the project)
  GATE_ROOT        absolute path of the project root
Python producers (.py) run with this interpreter; R producers (.R) with Rscript. Tracing is strace -f on open, openat and
openat2 with descriptor decoding (-y), so the opened file is reported by the kernel as an absolute path however the code
built it (Path / operators, aliases, keyword arguments, do.call, eval, a subprocess). An open for writing only
(O_WRONLY) is not a read; a directory or an O_PATH open is not a read; a failed open is not a read. Paths outside the
project root (system, library and interpreter files, temporary files) are ignored, and so are dot folders,
__pycache__, .pyc files and package libraries inside the project. If tracing is unavailable the caller refuses.
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

TIMEOUT = 300
_LINE = re.compile(r'^(open|openat|openat2)\((.*)\)\s+=\s+(\d+)<(.*)>\s*$')
_QSTR = re.compile(r'"(?:[^"\\]|\\.)*"')
IGNORED_PARTS = {"__pycache__", "site-packages", "dist-packages", "node_modules"}


def strace_path():
    return shutil.which("strace")


def rscript_path():
    return os.environ.get("GATE_RSCRIPT") or shutil.which("Rscript")


def tracing_available():
    """(True, None) when strace runs and can trace a child here; else (False, reason)."""
    st = strace_path()
    if not st:
        return False, "strace is not installed"
    try:
        r = subprocess.run([st, "-f", "-qq", "-e", "trace=openat", "-o", os.devnull, "--", sys.executable, "-c", "pass"],
                           capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"strace could not run ({type(e).__name__})"
    if r.returncode != 0:
        return False, f"strace cannot trace here (exit {r.returncode}: {r.stderr.decode('utf-8', 'replace').strip()[:200]})"
    return True, None


def _unescape(s):
    try:
        return s.encode("latin-1", "backslashreplace").decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return s


def _is_read(call, args):
    rest = _QSTR.sub("", args, count=1)          # the flags after the quoted path
    if call == "openat2":
        m = re.search(r"flags=([A-Z_|0-9x]+)", rest)
        rest = m.group(1) if m else rest
    if "O_DIRECTORY" in rest or "O_PATH" in rest:
        return False
    return "O_WRONLY" not in rest                 # O_RDONLY (or no access flag) and O_RDWR are reads


def ignored(rel):
    """Paths inside the project that tracing does not hash: the .git folder, interpreter bytecode caches (__pycache__,
    .pyc/.pyo, compiled from traced sources) and installed package libraries.
    rc12 (review recheck v11, M6): dot folders and dot files (.settings/, .Rprofile, .env ...) are traced and hashed like any other file;
    only .git is skipped."""
    parts = rel.replace(os.sep, "/").split("/")
    if ".git" in parts or IGNORED_PARTS & set(parts):
        return True
    if rel.endswith((".pyc", ".pyo")) or rel.replace(os.sep, "/").startswith("renv/library/"):
        return True
    return False


def parse_writes(files, root):
    """rc14 (review recheck v13, M6 sweep): sorted project-relative paths of the regular project files opened write-only
    (O_WRONLY) in the strace -ff output files: outputs and logs the producer wrote, which are not reads."""
    rroot = os.path.realpath(root)
    out = set()
    for f in files:
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = _LINE.match(line.rstrip("\n"))
                if not m or _is_read(m.group(1), m.group(2)) or "O_DIRECTORY" in m.group(2) or "O_PATH" in m.group(2):
                    continue
                path = os.path.realpath(_unescape(m.group(4)))
                if (path == rroot or path.startswith(rroot + os.sep)) and os.path.isfile(path):
                    out.add(os.path.relpath(path, rroot).replace(os.sep, "/"))
    return sorted(out)


def parse_traces(files, root):
    """Sorted project-relative paths of the regular project files opened for reading in the strace -ff output files."""
    rroot = os.path.realpath(root)
    out = set()
    for f in files:
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = _LINE.match(line.rstrip("\n"))
                if not m or not _is_read(m.group(1), m.group(2)):
                    continue
                path = os.path.realpath(_unescape(m.group(4)))
                if not (path == rroot or path.startswith(rroot + os.sep)) or not os.path.isfile(path):
                    continue
                rel = os.path.relpath(path, rroot)
                if not ignored(rel):
                    out.add(rel.replace(os.sep, "/"))
    return sorted(out)


def run_traced(root, producer, tables, timeout=TIMEOUT):
    """Run the producer on the fixture tables under strace. Returns a dict: reads (sorted project-relative paths opened
    for reading), output (CSV text written to GATE_OUTPUT, or None), exit (process exit code), problem (None or why the
    run could not be traced or did not finish), stderr (last lines)."""
    res = {"reads": [], "output": None, "exit": None, "problem": None, "stderr": ""}
    ok, why = tracing_available()
    if not ok:
        res["problem"] = f"file tracing is unavailable at gate time ({why}); the producer's reads cannot be verified"
        return res
    ext = os.path.splitext(producer)[1].lower()
    if ext == ".py":
        cmd = [sys.executable, producer]
    elif ext == ".r":
        rs = rscript_path()
        if not rs:
            res["problem"] = "Rscript is not available at gate time; the R producer cannot be run"
            return res
        cmd = [rs, producer]
    else:
        res["problem"] = f"the gate runs .py and .R producers only (not {ext or 'no extension'}); put the code in a script"
        return res
    tmp = tempfile.mkdtemp(prefix="gate-trace-")
    try:
        outp = os.path.join(tmp, "output.csv")
        env = dict(os.environ)
        env.update({"GATE_TABLES": json.dumps(tables, sort_keys=True), "GATE_OUTPUT": outp,
                    "GATE_ROOT": os.path.realpath(root), "PYTHONDONTWRITEBYTECODE": "1"})
        for name, path in tables.items():
            env[f"GATE_TABLE_{name}"] = path
        full = [strace_path(), "-ff", "-qq", "-y", "-s", "65535", "-e", "trace=open,openat,openat2",
                "-o", os.path.join(tmp, "trace")] + ["--"] + cmd
        try:
            r = subprocess.run(full, cwd=root, env=env, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            res["problem"] = f"the producer did not finish within {timeout} s when the gate ran it"
            return res
        res["exit"] = r.returncode
        res["stderr"] = "\n".join(r.stderr.decode("utf-8", "replace").strip().splitlines()[-5:])
        res["reads"] = parse_traces(glob.glob(os.path.join(tmp, "trace*")), root)
        res["writes"] = parse_writes(glob.glob(os.path.join(tmp, "trace*")), root)      # rc14: writes are not reads
        if os.path.isfile(outp):
            with open(outp, encoding="utf-8", newline="") as fh:
                res["output"] = fh.read()
        return res
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
