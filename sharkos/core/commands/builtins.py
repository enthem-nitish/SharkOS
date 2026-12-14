"""Shell builtins, navigation, scripting helpers, job control, and man/help."""
from __future__ import annotations

import os
import posixpath
import re
import time

from ..shell import (
    COMMANDS, BUILTINS, C, Err, Prompt, Action, CmdError, ExitScript,
    _Break, _Continue, _Return, command, parse_opts, parse, ParseError, strip_ansi,
)
from ..system import CMD_PACKAGE
from ..vfs import VFSError


@command("pwd")
def cmd_pwd(ctx, args):
    parse_opts("pwd", args, flags="LP")
    return ctx.sh.cwd + "\n"


@command("cd")
def cmd_cd(ctx, args):
    _, pos = parse_opts("cd", args, flags="LP")
    if len(pos) > 1:
        ctx.err("too many arguments")
    target = pos[0] if pos else "~"
    print_new = False
    if target == "-":
        target = ctx.sh.oldpwd
        print_new = True
    elif target == "~":
        target = ctx.sh.home
    dest = ctx.abspath(target)
    if not ctx.vfs.exists(dest):
        ctx.err(f"{pos[0]}: No such file or directory")
    if not ctx.vfs.isdir(dest):
        ctx.err(f"{pos[0]}: Not a directory")
    if not ctx.vfs.can_traverse(dest, ctx.sh.user, ctx.sh.groups()) or \
            not ctx.vfs.can(dest, ctx.sh.user, ctx.sh.groups(), "x"):
        ctx.err(f"{pos[0]}: Permission denied")
    ctx.sh.oldpwd = ctx.sh.cwd
    ctx.sh.cwd = dest
    ctx.sh.env["OLDPWD"] = ctx.sh.oldpwd
    ctx.sh.env["PWD"] = ctx.sh.cwd
    return (dest + "\n") if print_new else ""


@command("clear", "reset")
def cmd_clear(ctx, args):
    yield Action("clear")
    return 0


@command("history")
def cmd_history(ctx, args):
    opts, pos = parse_opts("history", args, flags="c", withval="d")
    if opts.get("c"):
        ctx.sh.history.clear()
        ctx.sh.save_history()
        return 0
    if "d" in opts:
        try:
            idx = int(opts["d"]) - 1
            if 0 <= idx < len(ctx.sh.history):
                ctx.sh.history.pop(idx)
                ctx.sh.save_history()
                return 0
        except ValueError:
            pass
        ctx.err(f"{opts['d']}: history position out of range")
    hist = ctx.sh.history
    count = len(hist)
    if pos:
        if not pos[0].isdigit():
            ctx.err(f"{pos[0]}: numeric argument required")
        count = min(count, int(pos[0]))
    start = len(hist) - count
    lines = [f"{i + 1:5d}  {hist[i]}" for i in range(start, len(hist))]
    return ("\n".join(lines) + "\n") if lines else ""


def _unescape_echo(s: str) -> tuple[str, bool]:
    out = []
    i = 0
    stop = False
    escapes = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "v": "\v", "f": "\f", "\\": "\\", "e": "\x1b"}
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            nx = s[i + 1]
            if nx == "c":
                stop = True
                break
            if nx in escapes:
                out.append(escapes[nx])
                i += 2
                continue
            if nx == "0" and i + 2 < len(s):
                m = re.match(r"[0-7]{1,3}", s[i + 2:])
                if m:
                    out.append(chr(int(m.group(0), 8)))
                    i += 2 + len(m.group(0))
                    continue
            if nx == "x" and i + 2 < len(s):
                m = re.match(r"[0-9a-fA-F]{1,2}", s[i + 2:])
                if m:
                    out.append(chr(int(m.group(0), 16)))
                    i += 2 + len(m.group(0))
                    continue
        out.append(s[i])
        i += 1
    return "".join(out), stop


@command("echo")
def cmd_echo(ctx, args):
    newline = True
    interp = False
    i = 0
    while i < len(args) and args[i].startswith("-") and len(args[i]) > 1 and set(args[i][1:]) <= {"n", "e", "E"}:
        for ch in args[i][1:]:
            if ch == "n":
                newline = False
            elif ch == "e":
                interp = True
            elif ch == "E":
                interp = False
        i += 1
    text = " ".join(args[i:])
    if interp:
        text, stop = _unescape_echo(text)
        if stop:
            newline = False
    return text + ("\n" if newline else "")


@command("printf")
def cmd_printf(ctx, args):
    if not args:
        ctx.err("usage: printf [-v var] format [arguments]", 2)
    var = None
    if args[0] == "-v" and len(args) >= 2:
        var = args[1]
        args = args[2:]
    if not args:
        return 0
    fmt, _ = _unescape_echo(args[0])
    vals = list(args[1:])
    vi = 0

    def repl(m):
        nonlocal vi
        spec = m.group(0)
        if spec == "%%":
            return "%"
        v = vals[vi] if vi < len(vals) else ""
        vi += 1
        kind = spec[-1]
        width_part = spec[1:-1]
        try:
            if kind in ("d", "i"):
                val = int(v, 0) if v else 0
                return format(val, width_part + "d")
            if kind in ("x", "X", "o"):
                val = int(v, 0) if v else 0
                return format(val, width_part + kind)
            if kind in ("f", "e", "g"):
                val = float(v) if v else 0.0
                return format(val, width_part + kind)
            if kind == "b":
                s, _ = _unescape_echo(str(v))
                return s
            if width_part:
                w = int(width_part.lstrip("-").split(".")[0] or "0")
                return f"{str(v):<{w}}" if width_part.startswith("-") else f"{str(v):>{w}}"
            return str(v)
        except Exception:
            return str(v)

    res = re.sub(r"%%|%-?\d*(?:\.\d+)?[sdixXofegb]", repl, fmt)
    if var:
        ctx.sh.env[var] = res
        return 0
    return res


@command("env", "printenv")
def cmd_env(ctx, args):
    if ctx.name == "printenv" and args:
        out = []
        code = 0
        for k in args:
            if k in ctx.sh.env:
                out.append(ctx.sh.env[k])
            else:
                code = 1
        if out:
            yield "\n".join(out) + "\n"
        return code
    if args:
        i = 0
        extra = {}
        while i < len(args) and "=" in args[i] and not args[i].startswith("-"):
            k, _, v = args[i].partition("=")
            extra[k] = v
            i += 1
        if i < len(args):
            saved = dict(ctx.sh.env)
            ctx.sh.env.update(extra)
            try:
                return (yield from ctx.sh.dispatch(args[i:], ctx.stdin, ctx.piped))
            finally:
                ctx.sh.env = saved
    lines = [f"{k}={v}" for k, v in sorted(ctx.sh.env.items())]
    return "\n".join(lines) + "\n"


@command("export", "declare", "local")
def cmd_export(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="pfnrxiaA", allow_unknown=True)
    if not pos or opts.get("p"):
        return "".join(f"declare -x {k}=\"{v}\"\n" for k, v in sorted(ctx.sh.env.items()))
    if opts.get("n"):
        for k in pos:
            ctx.sh.env.pop(k.split("=")[0], None)
        return 0
    for item in pos:
        if "=" in item:
            k, _, v = item.partition("=")
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
                ctx.err(f"`{item}': not a valid identifier")
            ctx.sh.env[k] = v
        else:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", item):
                ctx.err(f"`{item}': not a valid identifier")
            ctx.sh.env.setdefault(item, "")
    return 0


@command("unset")
def cmd_unset(ctx, args):
    _, pos = parse_opts("unset", args, flags="fv")
    for k in pos:
        ctx.sh.env.pop(k, None)
    return 0


@command("set")
def cmd_set(ctx, args):
    if not args:
        return "".join(f"{k}={v}\n" for k, v in sorted(ctx.sh.env.items()))
    if args[0] == "--":
        ctx.sh.positional = list(args[1:])
    return 0


@command("alias")
def cmd_alias(ctx, args):
    _, pos = parse_opts("alias", args, flags="p")
    if not pos:
        return "".join(f"alias {k}='{v}'\n" for k, v in sorted(ctx.sh.aliases.items()))
    out = []
    code = 0
    for item in pos:
        if "=" in item:
            k, _, v = item.partition("=")
            ctx.sh.aliases[k.strip()] = v
        elif item in ctx.sh.aliases:
            out.append(f"alias {item}='{ctx.sh.aliases[item]}'\n")
        else:
            yield Err(f"bash: alias: {item}: not found\n")
            code = 1
    if out:
        yield "".join(out)
    return code


@command("unalias")
def cmd_unalias(ctx, args):
    opts, pos = parse_opts("unalias", args, flags="a")
    if opts.get("a"):
        ctx.sh.aliases.clear()
        return 0
    if not pos:
        ctx.err("usage: unalias [-a] name [name ...]", 2)
    code = 0
    for name in pos:
        if name in ctx.sh.aliases:
            del ctx.sh.aliases[name]
        else:
            yield Err(f"bash: unalias: {name}: not found\n")
            code = 1
    return code


def _locate_bin(ctx, name: str) -> str | None:
    if "/" in name:
        p = ctx.abspath(name)
        return p if ctx.vfs.isfile(p) else None
    if not ctx.sys.command_available(name) and name not in BUILTINS:
        return None
    for d in ctx.sh.env.get("PATH", "/usr/bin:/bin").split(":"):
        if not d:
            continue
        cand = posixpath.join(d, name)
        if ctx.vfs.isfile(cand):
            return cand
    if name in COMMANDS and name not in BUILTINS:
        return f"/usr/bin/{name}"
    return None


@command("which")
def cmd_which(ctx, args):
    opts, pos = parse_opts("which", args, flags="as")
    if not pos:
        return 1
    code = 0
    out = []
    for name in pos:
        p = _locate_bin(ctx, name)
        if p:
            if not opts.get("s"):
                out.append(p + "\n")
        else:
            code = 1
    if out:
        yield "".join(out)
    return code


@command("whereis")
def cmd_whereis(ctx, args):
    _, pos = parse_opts("whereis", args, flags="bms")
    if not pos:
        ctx.err("not enough arguments")
    lines = []
    for name in pos:
        locs = []
        p = _locate_bin(ctx, name)
        if p:
            locs.append(p)
            if p.startswith("/usr/bin/"):
                locs.append(f"/bin/{name}")
        if name in COMMANDS:
            locs.append(f"/usr/share/man/man1/{name}.1.gz")
        lines.append(f"{name}: {' '.join(locs)}".rstrip())
    return "\n".join(lines) + "\n"


@command("type")
def cmd_type(ctx, args):
    opts, pos = parse_opts("type", args, flags="atpP")
    if not pos:
        return 0
    code = 0
    out = []
    for name in pos:
        if name in ctx.sh.aliases and not opts.get("P"):
            out.append("alias\n" if opts.get("t") else f"{name} is aliased to `{ctx.sh.aliases[name]}'\n")
        elif name in BUILTINS and not opts.get("P"):
            out.append("builtin\n" if opts.get("t") else f"{name} is a shell builtin\n")
        else:
            p = _locate_bin(ctx, name)
            if p:
                out.append("file\n" if opts.get("t") else (p + "\n" if opts.get("p") or opts.get("P") else f"{name} is {p}\n"))
            else:
                if not opts.get("t"):
                    yield Err(f"bash: type: {name}: not found\n")
                code = 1
    if out:
        yield "".join(out)
    return code


@command("command")
def cmd_command(ctx, args):
    opts, pos = parse_opts("command", args, flags="pvV", stop_at_positional=True)
    if not pos:
        return 0
    if opts.get("v") or opts.get("V"):
        code = 0
        for name in pos:
            if name in ctx.sh.aliases:
                yield (f"alias {name}='{ctx.sh.aliases[name]}'\n" if not opts.get("V")
                       else f"{name} is aliased to `{ctx.sh.aliases[name]}'\n")
            elif name in BUILTINS:
                yield (f"{name}\n" if not opts.get("V") else f"{name} is a shell builtin\n")
            else:
                p = _locate_bin(ctx, name)
                if p:
                    yield (f"{p}\n" if not opts.get("V") else f"{name} is {p}\n")
                else:
                    code = 1
        return code
    return (yield from ctx.sh.dispatch(pos, ctx.stdin, ctx.piped))


@command("bash", "sh")
def cmd_bash(ctx, args):
    if args[:1] == ["--version"]:
        return "GNU bash, version 5.2.21(1)-release (x86_64-pc-linux-gnu)\nCopyright (C) 2022 Free Software Foundation, Inc.\n"
    opts, pos = parse_opts(ctx.name, args, flags="lixev", withval="c", stop_at_positional=True)
    if "c" in opts:
        saved = list(ctx.sh.positional)
        ctx.sh.positional = pos[1:] if len(pos) > 1 else []
        try:
            lst = parse(str(opts["c"]))
            return (yield from ctx.sh.exec_list(lst, ctx.stdin, None))
        except ParseError as e:
            yield Err(f"{ctx.name}: {e}\n")
            return 2
        finally:
            ctx.sh.positional = saved
    if pos:
        p = ctx.abspath(pos[0])
        if not ctx.vfs.exists(p):
            ctx.err(f"{pos[0]}: No such file or directory", 127)
        ctx.sh.need_read(ctx.name, p, pos[0])
        return (yield from ctx.sh.run_script(p, pos[1:], subshell=True, stdin=ctx.stdin))
    if ctx.stdin:
        try:
            lst = parse(ctx.stdin)
            return (yield from ctx.sh.exec_list(lst, None, None))
        except ParseError as e:
            yield Err(f"{ctx.name}: {e}\n")
            return 2
    return 0


@command("source", ".")
def cmd_source(ctx, args):
    if not args:
        ctx.err("filename argument required", 2)
    p = ctx.abspath(args[0])
    if not ctx.vfs.exists(p):
        ctx.err(f"{args[0]}: No such file or directory")
    ctx.sh.need_read(ctx.name, p, args[0])
    return (yield from ctx.sh.run_script(p, args[1:], subshell=False))


@command("exit", "logout")
def cmd_exit(ctx, args):
    code = int(args[0]) if args and args[0].lstrip("-").isdigit() else ctx.sh.last_code
    if ctx.sh.script_depth > 0:
        raise ExitScript(code)
    if ctx.sh.user_stack:
        prev = ctx.sh.user_stack.pop()
        ctx.sh.user = prev["user"]
        ctx.sh.cwd = prev["cwd"]
        ctx.sh.env = prev["env"]
        ctx.sh.aliases = prev["aliases"]
        ctx.sh._load_history()
        yield "logout\n"
        return 0
    yield Action("exit", code)
    return code


@command("return")
def cmd_return(ctx, args):
    code = int(args[0]) if args and args[0].lstrip("-").isdigit() else 0
    raise _Return(code)


@command("break")
def cmd_break(ctx, args):
    raise _Break()


@command("continue")
def cmd_continue(ctx, args):
    raise _Continue()


@command("shift")
def cmd_shift(ctx, args):
    n = int(args[0]) if args and args[0].isdigit() else 1
    if n > len(ctx.sh.positional):
        return 1
    ctx.sh.positional = ctx.sh.positional[n:]
    return 0


@command("true", ":")
def cmd_true(ctx, args):
    return 0


@command("false")
def cmd_false(ctx, args):
    return 1


@command("test", "[")
def cmd_test(ctx, args):
    a = list(args)
    if ctx.name == "[":
        if not a or a[-1] != "]":
            ctx.err("missing `]'", 2)
        a = a[:-1]
    if not a:
        return 1
    neg = False
    while a and a[0] == "!":
        neg = not neg
        a = a[1:]

    def eval_one(toks) -> bool:
        if not toks:
            return False
        if len(toks) == 1:
            return bool(toks[0])
        if len(toks) == 2:
            op, val = toks
            if op == "-z":
                return len(val) == 0
            if op == "-n":
                return len(val) > 0
            p = ctx.abspath(val)
            if op in ("-e", "-a"):
                return ctx.vfs.exists(p)
            if op == "-f":
                return ctx.vfs.isfile(p)
            if op == "-d":
                return ctx.vfs.isdir(p)
            if op in ("-L", "-h"):
                return ctx.vfs.islink(p)
            if op == "-s":
                return ctx.vfs.exists(p) and ctx.vfs.stat(p)["size"] > 0
            if op == "-r":
                return ctx.vfs.exists(p) and ctx.vfs.can(p, ctx.sh.user, ctx.sh.groups(), "r")
            if op == "-w":
                return ctx.vfs.exists(p) and ctx.vfs.can(p, ctx.sh.user, ctx.sh.groups(), "w")
            if op == "-x":
                return ctx.vfs.exists(p) and ctx.vfs.can(p, ctx.sh.user, ctx.sh.groups(), "x")
        if len(toks) == 3:
            lhs, op, rhs = toks
            if op in ("=", "=="):
                return lhs == rhs
            if op == "!=":
                return lhs != rhs
            try:
                li, ri = int(lhs), int(rhs)
            except ValueError:
                li = ri = 0
            if op == "-eq":
                return li == ri
            if op == "-ne":
                return li != ri
            if op == "-lt":
                return li < ri
            if op == "-le":
                return li <= ri
            if op == "-gt":
                return li > ri
            if op == "-ge":
                return li >= ri
        return False

    ok = eval_one(a)
    if neg:
        ok = not ok
    return 0 if ok else 1


@command("read")
def cmd_read(ctx, args):
    opts, pos = parse_opts("read", args, flags="rs", withval="pn")
    names = pos or ["REPLY"]
    if ctx.stdin is not None:
        if ctx.stdin == "":
            return 1
        line, _, _ = ctx.stdin.partition("\n")
    else:
        prompt_str = str(opts.get("p", ""))
        line = yield Prompt(prompt_str, hidden=bool(opts.get("s")))
        if line is None:
            return 1
    parts = line.split(None, len(names) - 1) if len(names) > 1 else [line]
    for idx, nm in enumerate(names):
        ctx.sh.env[nm] = parts[idx] if idx < len(parts) else ""
    return 0


@command("sleep")
def cmd_sleep(ctx, args):
    if not args:
        ctx.err("missing operand")
    total = 0.0
    for a in args:
        mult = 1.0
        if a.endswith(("s", "m", "h", "d")):
            mult = {"s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}[a[-1]]
            a = a[:-1]
        try:
            total += float(a) * mult
        except ValueError:
            ctx.err(f"invalid time interval '{a}'")
    ms_left = int(total * 1000)
    while ms_left > 0:
        step = min(100, ms_left)
        yield step
        ms_left -= step
    return 0


@command("seq")
def cmd_seq(ctx, args):
    opts, pos = parse_opts("seq", args, flags="w", withval="s")
    if not pos or len(pos) > 3:
        ctx.err("missing or extra operand")
    try:
        nums = [int(x) for x in pos]
    except ValueError:
        ctx.err("invalid floating point argument")
    if len(nums) == 1:
        start, step, end = 1, 1, nums[0]
    elif len(nums) == 2:
        start, step, end = nums[0], 1, nums[1]
    else:
        start, step, end = nums
    if step == 0:
        ctx.err("invalid Zero increment value")
    sep = str(opts.get("s", "\n"))
    vals = list(range(start, end + (1 if step > 0 else -1), step))
    if not vals:
        return ""
    w = max(len(str(start)), len(str(end))) if opts.get("w") else 0
    return sep.join(f"{v:0{w}d}" if w else str(v) for v in vals) + "\n"


@command("yes")
def cmd_yes(ctx, args):
    word = " ".join(args) if args else "y"
    limit = 200 if ctx.piped else 5000
    for i in range(limit):
        yield word + "\n"
        if not ctx.piped and i % 15 == 14:
            yield 30
    return 0


@command("expr")
def cmd_expr(ctx, args):
    if not args:
        ctx.err("missing operand", 2)
    expr = " ".join(args)
    res = ctx.sh.arith(expr)
    yield f"{res}\n"
    return 0 if res != 0 else 1


@command("let")
def cmd_let(ctx, args):
    if not args:
        ctx.err("expression expected")
    val = 0
    for a in args:
        if "=" in a and not any(op in a for op in ("==", "!=", "<=", ">=")):
            k, _, rhs = a.partition("=")
            val = ctx.sh.arith(rhs)
            ctx.sh.env[k.strip()] = str(val)
        else:
            val = ctx.sh.arith(a)
    return 0 if val != 0 else 1


@command("eval")
def cmd_eval(ctx, args):
    if not args:
        return 0
    line = " ".join(args)
    try:
        lst = parse(line)
    except ParseError as e:
        yield Err(f"bash: eval: {e}\n")
        return 2
    return (yield from ctx.sh.exec_list(lst, ctx.stdin, None))


@command("xargs")
def cmd_xargs(ctx, args):
    opts, pos = parse_opts("xargs", args, flags="0rt", withval="nI")
    raw = ctx.stdin or ""
    items = [x for x in raw.split("\0") if x] if opts.get("0") else raw.split()
    if not items and opts.get("r"):
        return 0
    base_cmd = pos if pos else ["echo"]
    repl = opts.get("I")
    batch = int(opts["n"]) if "n" in opts else (1 if repl else max(1, len(items)))
    if not items:
        return (yield from ctx.sh.dispatch(base_cmd, None, ctx.piped))
    code = 0
    for i in range(0, len(items), batch):
        chunk = items[i:i + batch]
        if repl:
            argv = [part.replace(str(repl), chunk[0]) for part in base_cmd]
        else:
            argv = base_cmd + chunk
        if opts.get("t"):
            yield Err(" ".join(argv) + "\n")
        c = yield from ctx.sh.dispatch(argv, None, ctx.piped)
        if c:
            code = c
    return code


@command("nohup")
def cmd_nohup(ctx, args):
    if not args:
        ctx.err("missing operand", 125)
    out_file = ctx.abspath("nohup.out")
    if not ctx.piped:
        yield Err("nohup: ignoring input and appending output to 'nohup.out'\n")
    buf: list[str] = []
    try:
        lst = parse(" ".join(args))
        code = yield from ctx.sh.exec_list(lst, None, buf)
    except ParseError as e:
        yield Err(f"nohup: {e}\n")
        return 125
    try:
        ctx.vfs.write_text(out_file, strip_ansi("".join(buf)), append=True)
    except VFSError:
        pass
    return code


@command("jobs")
def cmd_jobs(ctx, args):
    opts, _ = parse_opts("jobs", args, flags="lp")
    if not ctx.sh.jobs:
        return ""
    lines = []
    for idx, job in enumerate(ctx.sh.jobs):
        mark = "+" if idx == len(ctx.sh.jobs) - 1 else ("-" if idx == len(ctx.sh.jobs) - 2 else " ")
        if opts.get("p"):
            lines.append(f"{job.pid}")
        elif opts.get("l"):
            lines.append(f"[{job.id}]{mark}  {job.pid:<6} {job.state:<22} {job.cmd}")
        else:
            lines.append(f"[{job.id}]{mark}  {job.state:<24} {job.cmd}")
    return "\n".join(lines) + "\n"


def _pick_job(ctx, spec: str | None):
    if not ctx.sh.jobs:
        return None
    if not spec or spec in ("%", "%%", "%+"):
        return ctx.sh.jobs[-1]
    s = spec.lstrip("%")
    if s.isdigit():
        jid = int(s)
        for j in ctx.sh.jobs:
            if j.id == jid or j.pid == jid:
                return j
    for j in reversed(ctx.sh.jobs):
        if j.cmd.startswith(s):
            return j
    return None


@command("fg")
def cmd_fg(ctx, args):
    job = _pick_job(ctx, args[0] if args else None)
    if not job:
        ctx.err(f"{args[0] if args else 'current'}: no such job")
    yield Action("fg", job)
    return 0


@command("bg")
def cmd_bg(ctx, args):
    job = _pick_job(ctx, args[0] if args else None)
    if not job:
        ctx.err(f"{args[0] if args else 'current'}: no such job")
    job.state = "Running"
    yield f"[{job.id}]+ {job.cmd} &\n"
    return 0


@command("disown")
def cmd_disown(ctx, args):
    if ctx.sh.jobs:
        ctx.sh.jobs.pop()
    return 0


@command("wait")
def cmd_wait(ctx, args):
    while any(j.state == "Running" for j in ctx.sh.jobs):
        yield 60
    return 0


@command("umask")
def cmd_umask(ctx, args):
    opts, pos = parse_opts("umask", args, flags="S")
    if not pos:
        if opts.get("S"):
            m = 0o777 & ~ctx.sh.umask
            s = lambda b: ("r" if b & 4 else "-") + ("w" if b & 2 else "-") + ("x" if b & 1 else "-")
            return f"u={s((m >> 6) & 7)},g={s((m >> 3) & 7)},o={s(m & 7)}\n"
        return f"{ctx.sh.umask:04o}\n"
    try:
        val = int(pos[0], 8)
        if not 0 <= val <= 0o777:
            raise ValueError
        ctx.sh.umask = val
    except ValueError:
        ctx.err(f"{pos[0]}: octal number out of range")
    return 0


@command("man")
def cmd_man(ctx, args):
    _, pos = parse_opts("man", args, flags="kfw")
    if not pos:
        return "What manual page do you want?\nFor example, try 'man nmap' or 'man ls'.\n"
    if pos[0].isdigit() and len(pos) > 1:
        pos = pos[1:]
    topic = pos[0]
    if topic not in COMMANDS and topic not in ("apt-get", "sharkos"):
        ctx.err(f"No manual entry for {topic}", 16)
    from ..docs import format_man
    page = format_man(topic)
    if ctx.piped:
        return strip_ansi(page)
    return page


@command("whatis", "apropos")
def cmd_whatis(ctx, args):
    if not args:
        return f"{ctx.name} what?\n"
    from ..docs import MAN_DB
    lines = []
    code = 0
    for term in args:
        if ctx.name == "whatis":
            if term in MAN_DB:
                sec, summary, *_ = MAN_DB[term]
                lines.append(f"{term} ({sec})             - {summary}")
            elif term in COMMANDS:
                lines.append(f"{term} (1)             - SharkOS command utility")
            else:
                lines.append(f"{term}: nothing appropriate.")
                code = 1
        else:
            t = term.lower()
            hits = [f"{k} ({v[0]}) - {v[1]}" for k, v in sorted(MAN_DB.items()) if t in k or t in v[1].lower()]
            if hits:
                lines.extend(hits)
            else:
                lines.append(f"{term}: nothing appropriate.")
                code = 1
    return "\n".join(lines) + "\n"


@command("help")
def cmd_help(ctx, args):
    if args:
        from ..docs import help_text
        return help_text(args[0])
    return (
        f"{C.BCYAN}╔══════════════════════════════════════════════════════════════════════════╗{C.R}\n"
        f"{C.BCYAN}║{C.R}  {C.BGREEN}SHARKOS SHELL{C.R} — 180+ Linux & Pentesting Commands  {C.GRAY}(Powered by Undoing){C.R} {C.BCYAN}║{C.R}\n"
        f"{C.BCYAN}╚══════════════════════════════════════════════════════════════════════════╝{C.R}\n"
        f"  {C.BYELLOW}Navigation    {C.R} pwd  ls  cd  tree  clear  history  date  cal  uname\n"
        f"  {C.BYELLOW}File Mgmt     {C.R} touch  mkdir  rmdir  rm  cp  mv  ln  file  stat  find\n"
        f"  {C.BYELLOW}Read & Edit   {C.R} cat  tac  less  more  head  tail  nano  vim  wc  sort  uniq  diff\n"
        f"  {C.BYELLOW}Users & Perms {C.R} whoami  id  who  w  users  groups  sudo  su  passwd  chmod  chown\n"
        f"  {C.BYELLOW}Processes     {C.R} ps  top  htop  kill  pkill  pgrep  jobs  bg  fg  nohup  free\n"
        f"  {C.BYELLOW}System & Disk {C.R} df  du  lsblk  blkid  mount  fdisk  lscpu  lsmem  lspci  lsusb  dmesg\n"
        f"  {C.BYELLOW}Networking    {C.R} ip  ping  traceroute  tracepath  ss  netstat  curl  wget  dig  arp\n"
        f"  {C.BYELLOW}Packages      {C.R} apt  apt-get  dpkg  which  whereis  command  systemctl  journalctl\n"
        f"  {C.BYELLOW}Text & Pipes  {C.R} grep  awk  sed  cut  tr  tee  xargs  sha256sum  strings  base64\n"
        f"  {C.BYELLOW}Archives & Git{C.R} tar  gzip  gunzip  zip  unzip  bzip2  xz  git  python3\n"
        f"  {C.BRED}Cybersecurity {C.R} nmap  whois  whatweb  nikto  gobuster  dirb  ffuf  sqlmap  hydra\n"
        f"                msfconsole  searchsploit  tcpdump  wireshark  nc  openssl  john\n"
        f"  {C.BMAGENTA}SharkOS Extras{C.R} neofetch  theme <name>  practice  roadmap  man <cmd>\n"
    )


@command("theme")
def cmd_theme(ctx, args):
    themes = ["kali", "dracula", "nord", "gruvbox", "matrix", "solarized", "light"]
    if not args or args[0] == "list":
        return f"Available terminal themes: {', '.join(themes)}\nUsage: theme <name>\n"
    t = args[0].lower()
    if t not in themes:
        ctx.err(f"unknown theme '{t}'. Choose one of: {', '.join(themes)}")
    yield Action("theme", t)
    return f"{C.BGREEN}✓{C.R} Terminal theme switched to {C.BCYAN}{t}{C.R}\n"
