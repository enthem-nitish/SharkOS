"""Sandboxed Python3 interpreter inside SharkOS terminal (`python3 -c`, scripts, `-V`)."""
from __future__ import annotations

import io
import contextlib
import math
import json
import hashlib
import base64
import re
import time

from ..shell import Err, command, parse_opts


SAFE_MODULES = {
    "math": math,
    "json": json,
    "hashlib": hashlib,
    "base64": base64,
    "re": re,
    "time": time,
}


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".")[0]
    if root in SAFE_MODULES:
        return SAFE_MODULES[root]
    raise ImportError(f"module '{name}' is restricted inside SharkOS sandbox")


@command("python3", "python")
def cmd_python(ctx, args):
    if args[:1] in (["-V"], ["--version"]):
        return "Python 3.12.7\n"
    opts, pos = parse_opts(ctx.name, args, flags="iB", withval="cm", stop_at_positional=True, allow_unknown=True)
    if "m" in opts and str(opts["m"]) == "http.server":
        port = pos[0] if pos else "8000"
        yield f"Serving HTTP on 0.0.0.0 port {port} (http://0.0.0.0:{port}/) ...\n"
        if not ctx.piped:
            for _ in range(6):
                yield 250
        return 0

    code_src = None
    argv_sim = ["python3"]
    if "c" in opts:
        code_src = str(opts["c"])
        argv_sim = ["-c"] + pos
    elif pos:
        vp = ctx.abspath(pos[0])
        if not ctx.vfs.exists(vp):
            ctx.err(f"can't open file '{pos[0]}': [Errno 2] No such file or directory", 2)
        ctx.sh.need_read(ctx.name, vp, pos[0])
        code_src = ctx.vfs.read_text(vp)
        argv_sim = pos
    elif ctx.stdin:
        code_src = ctx.stdin
    else:
        return "Python 3.12.7 (SharkOS Sandbox) — run `python3 -c \"print(2+2)\"` or `python3 script.py`\n"

    def vfs_open(file, mode="r", *a, **kw):
        vp = ctx.abspath(str(file))
        if "w" in mode or "a" in mode:
            ctx.sh.need_write_file("python3", vp, str(file))
            if "w" in mode:
                ctx.vfs.write_bytes(vp, b"")
            return open(ctx.vfs.real(vp), mode, *a, **kw)
        ctx.sh.need_read("python3", vp, str(file))
        return open(ctx.vfs.real(vp), mode, *a, **kw)

    safe_builtins = {
        k: __builtins__[k] if isinstance(__builtins__, dict) else getattr(__builtins__, k)
        for k in (
            "abs", "all", "any", "ascii", "bin", "bool", "bytearray", "bytes", "callable", "chr",
            "complex", "dict", "divmod", "enumerate", "filter", "float", "format", "frozenset",
            "getattr", "hasattr", "hash", "hex", "int", "isinstance", "issubclass", "iter", "len",
            "list", "map", "max", "min", "next", "object", "oct", "ord", "pow", "print", "range",
            "repr", "reversed", "round", "set", "slice", "sorted", "str", "sum", "tuple", "type",
            "zip", "Exception", "ValueError", "TypeError", "KeyError", "IndexError", "RuntimeError",
            "StopIteration", "ZeroDivisionError",
        )
    }
    safe_builtins["__import__"] = _safe_import
    safe_builtins["open"] = vfs_open

    class SysStub:
        argv = argv_sim
        version = "3.12.7 (SharkOS)"
        platform = "linux"

    SAFE_MODULES["sys"] = SysStub
    stdout_buf = io.StringIO()
    env_ns = {"__builtins__": safe_builtins, "__name__": "__main__"}
    try:
        with contextlib.redirect_stdout(stdout_buf):
            exec(compile(code_src, argv_sim[0], "exec"), env_ns, env_ns)
    except Exception as e:
        out_s = stdout_buf.getvalue()
        if out_s:
            yield out_s
        yield Err(f"Traceback (most recent call last):\n  File \"{argv_sim[0]}\", line 1, in <module>\n{type(e).__name__}: {e}\n")
        return 1
    return stdout_buf.getvalue()


@command("pip", "pip3")
def cmd_pip(ctx, args):
    if not args or args[0] == "list":
        return (
            "Package         Version\n"
            "--------------- --------\n"
            "pip             24.3.1\n"
            "requests        2.32.3\n"
            "beautifulsoup4  4.12.3\n"
            "impacket        0.12.0\n"
            "pwntools        4.13.0\n"
            "scapy           2.6.1\n"
        )
    if args[0] == "--version":
        return "pip 24.3.1 from /usr/lib/python3/dist-packages/pip (python 3.12)\n"
    if args[0] == "install" and len(args) > 1:
        pkg = args[1]
        return f"Collecting {pkg}\n  Downloading {pkg}-1.0.0-py3-none-any.whl (42 kB)\nInstalling collected packages: {pkg}\nSuccessfully installed {pkg}-1.0.0\n"
    return "Usage: pip [list | install <pkg> | --version]\n"
