"""Reading, editing, text-processing, searching, and hashing commands."""
from __future__ import annotations

import base64 as pyb64
import difflib
import hashlib
import posixpath
import re
import zlib

from ..shell import C, Err, Action, CmdError, command, parse_opts, strip_ansi
from ..vfs import VFSError


@command("cat")
def cmd_cat(ctx, args):
    opts, pos = parse_opts(
        "cat", args, flags="nbEsvA",
        longmap={"--number": "n", "--number-nonblank": "b", "--show-ends": "E", "--squeeze-blank": "s", "--show-all": "A"},
    )
    if opts.get("A"):
        opts["E"] = 1
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    out = []
    lineno = 1
    prev_blank = False
    for _, text in chunks:
        if not text:
            continue
        lines = text.splitlines(keepends=True)
        for ln in lines:
            has_nl = ln.endswith("\n")
            body = ln[:-1] if has_nl else ln
            if opts.get("s") and body == "":
                if prev_blank:
                    continue
                prev_blank = True
            else:
                prev_blank = False
            prefix = ""
            if opts.get("b"):
                if body != "":
                    prefix = f"{lineno:6d}\t"
                    lineno += 1
            elif opts.get("n"):
                prefix = f"{lineno:6d}\t"
                lineno += 1
            end = ("$\n" if opts.get("E") else "\n") if has_nl else ("$" if opts.get("E") else "")
            out.append(prefix + body + end)
    if out:
        yield "".join(out)
    return 1 if errs else 0


@command("tac")
def cmd_tac(ctx, args):
    _, pos = parse_opts("tac", args)
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    out = []
    for _, text in chunks:
        lines = text.splitlines()
        lines.reverse()
        if lines:
            out.append("\n".join(lines) + "\n")
    if out:
        yield "".join(out)
    return 1 if errs else 0


@command("nl")
def cmd_nl(ctx, args):
    _, pos = parse_opts("nl", args, flags="ba")
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    n = 1
    out = []
    for _, text in chunks:
        for ln in text.splitlines():
            if ln.strip():
                out.append(f"{n:6d}\t{ln}\n")
                n += 1
            else:
                out.append("\n")
    if out:
        yield "".join(out)
    return 1 if errs else 0


@command("rev")
def cmd_rev(ctx, args):
    chunks, errs = ctx.read_input(args)
    for e in errs:
        yield Err(e)
    out = []
    for _, text in chunks:
        for ln in text.splitlines():
            out.append(ln[::-1] + "\n")
    if out:
        yield "".join(out)
    return 1 if errs else 0


@command("less", "more")
def cmd_less(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="NRFSX", allow_unknown=True)
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    text = "".join(t for _, t in chunks)
    if ctx.piped or not pos and ctx.stdin is not None:
        if opts.get("N"):
            text = "".join(f"{i + 1:6d}  {ln}\n" for i, ln in enumerate(text.splitlines()))
        yield text
        return 1 if errs else 0
    if text:
        title = pos[0] if pos else "stdin"
        if opts.get("N"):
            text = "".join(f"{i + 1:6d}  {ln}\n" for i, ln in enumerate(text.splitlines()))
        yield Action("pager", {"title": title, "content": text})
    return 1 if errs else 0


def _split_num_flag(args: list[str]) -> list[str]:
    res = []
    for a in args:
        if len(a) > 1 and a[0] == "-" and a[1:].isdigit():
            res.extend(["-n", a[1:]])
        else:
            res.append(a)
    return res


@command("head")
def cmd_head(ctx, args):
    args = _split_num_flag(args)
    opts, pos = parse_opts("head", args, flags="qv", withval="nc", longmap={"--lines": "n=", "--bytes": "c="})
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    multi = (len(chunks) > 1 and not opts.get("q")) or bool(opts.get("v"))
    out = []
    for idx, (name, text) in enumerate(chunks):
        if multi:
            out.append(("\n" if idx else "") + f"==> {name} <==\n")
        if "c" in opts:
            out.append(text[:int(opts["c"])])
        else:
            n = int(opts.get("n", 10))
            lines = text.splitlines(keepends=True)
            out.append("".join(lines[:n] if n >= 0 else lines[:len(lines) + n]))
    if out:
        yield "".join(out)
    return 1 if errs else 0


@command("tail")
def cmd_tail(ctx, args):
    args = _split_num_flag(args)
    opts, pos = parse_opts("tail", args, flags="fqvF", withval="nc", longmap={"--lines": "n=", "--bytes": "c=", "--follow": "f"})
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    multi = (len(chunks) > 1 and not opts.get("q")) or bool(opts.get("v"))
    for idx, (name, text) in enumerate(chunks):
        if multi:
            yield ("\n" if idx else "") + f"==> {name} <==\n"
        if "c" in opts:
            yield text[-int(opts["c"]):]
        else:
            s = str(opts.get("n", "10"))
            lines = text.splitlines(keepends=True)
            if s.startswith("+"):
                yield "".join(lines[max(0, int(s[1:]) - 1):])
            else:
                n = int(s)
                yield "".join(lines[-n:] if n > 0 else [])
    if (opts.get("f") or opts.get("F")) and pos and not ctx.piped:
        vp = ctx.abspath(pos[0])
        if ctx.vfs.exists(vp) and ctx.vfs.isfile(vp):
            last_len = len(ctx.vfs.read_text(vp))
            yield f"{C.GRAY}[tail -f {pos[0]} — press Ctrl+C to stop]{C.R}\n"
            ticks = 0
            while ticks < 600:
                yield 250
                ticks += 1
                try:
                    cur = ctx.vfs.read_text(vp)
                    if len(cur) > last_len:
                        yield cur[last_len:]
                        last_len = len(cur)
                except VFSError:
                    break
    return 1 if errs else 0


@command("nano", "vim", "vi")
def cmd_editor(ctx, args):
    _, pos = parse_opts(ctx.name, args, allow_unknown=True)
    if not pos:
        filename = "untitled.txt"
    else:
        filename = pos[0]
    vp = ctx.abspath(filename)
    if ctx.vfs.isdir(vp):
        ctx.err(f"'{filename}' is a directory")
    content = ""
    readonly = False
    if ctx.vfs.exists(vp):
        ctx.sh.need_read(ctx.name, vp, filename)
        content = ctx.vfs.read_text(vp)
        readonly = not ctx.vfs.can(vp, ctx.sh.user, ctx.sh.groups(), "w")
    else:
        parent = posixpath.dirname(vp)
        if not ctx.vfs.exists(parent):
            ctx.err(f"directory '{parent}' does not exist")
        readonly = not ctx.vfs.can_create_in(parent, ctx.sh.user, ctx.sh.groups())
    yield Action("editor", {
        "editor": "vim" if ctx.name in ("vim", "vi") else "nano",
        "path": vp,
        "display": filename,
        "content": content,
        "readonly": readonly,
    })
    return 0


@command("wc")
def cmd_wc(ctx, args):
    opts, pos = parse_opts("wc", args, flags="lwcmL", longmap={"--lines": "l", "--words": "w", "--bytes": "c", "--chars": "m"})
    show_l = bool(opts.get("l"))
    show_w = bool(opts.get("w"))
    show_c = bool(opts.get("c"))
    show_m = bool(opts.get("m"))
    if not (show_l or show_w or show_c or show_m):
        show_l = show_w = show_c = True
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    rows = []
    tot = [0, 0, 0, 0]
    for name, text in chunks:
        lc = text.count("\n")
        wc = len(text.split())
        bc = len(text.encode("utf-8"))
        mc = len(text)
        rows.append((name, lc, wc, bc, mc))
        tot = [tot[0] + lc, tot[1] + wc, tot[2] + bc, tot[3] + mc]
    if len(rows) > 1:
        rows.append(("total", *tot))
    single_metric = sum([show_l, show_w, show_c, show_m]) == 1 and not pos
    lines = []
    for name, lc, wc, bc, mc in rows:
        cols = []
        if show_l:
            cols.append(str(lc) if single_metric else f"{lc:7d}")
        if show_w:
            cols.append(str(wc) if single_metric else f"{wc:7d}")
        if show_m:
            cols.append(str(mc) if single_metric else f"{mc:7d}")
        if show_c:
            cols.append(str(bc) if single_metric else f"{bc:7d}")
        suffix = f" {name}" if pos or name == "total" else ""
        lines.append(" ".join(cols) + suffix)
    return "\n".join(lines) + "\n" if lines else ""


def _parse_human_num(s: str) -> float:
    m = re.match(r"\s*([+-]?\d+(?:\.\d+)?)([KMGTPE]?)", s, re.I)
    if not m:
        return 0.0
    val = float(m.group(1))
    mult = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4, "P": 1024**5}.get(m.group(2).upper(), 1)
    return val * mult


@command("sort")
def cmd_sort(ctx, args):
    opts, pos = parse_opts(
        "sort", args, flags="rnhufbM", withval="ktmo",
        longmap={"--reverse": "r", "--numeric-sort": "n", "--human-numeric-sort": "h", "--unique": "u", "--ignore-case": "f"},
    )
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    lines = []
    for _, t in chunks:
        lines.extend(t.splitlines())
    sep = opts.get("t")
    col = 0
    if "k" in opts:
        m = re.match(r"(\d+)", str(opts["k"]))
        if m:
            col = max(0, int(m.group(1)) - 1)

    def key_part(ln: str) -> str:
        parts = ln.split(str(sep)) if sep else ln.split()
        return parts[col] if col < len(parts) else ""

    if opts.get("h"):
        key_fn = lambda ln: _parse_human_num(key_part(ln))
    elif opts.get("n"):
        def num_k(ln):
            m = re.match(r"\s*([+-]?\d+(?:\.\d+)?)", key_part(ln))
            return float(m.group(1)) if m else 0.0
        key_fn = num_k
    elif opts.get("f"):
        key_fn = lambda ln: key_part(ln).lower() if col else ln.lower()
    else:
        key_fn = lambda ln: key_part(ln) if col else ln

    lines.sort(key=key_fn, reverse=bool(opts.get("r")))
    if opts.get("u"):
        dedup = []
        seen = set()
        for ln in lines:
            k = key_fn(ln)
            if k not in seen:
                seen.add(k)
                dedup.append(ln)
        lines = dedup
    res = ("\n".join(lines) + "\n") if lines else ""
    if "o" in opts:
        ovp = ctx.abspath(str(opts["o"]))
        ctx.sh.need_write_file("sort", ovp, str(opts["o"]))
        ctx.vfs.write_text(ovp, res)
        return 0
    return res


@command("uniq")
def cmd_uniq(ctx, args):
    opts, pos = parse_opts("uniq", args, flags="cdui", longmap={"--count": "c", "--repeated": "d", "--unique": "u", "--ignore-case": "i"})
    inp = pos[:1]
    chunks, errs = ctx.read_input(inp)
    for e in errs:
        yield Err(e)
    lines = chunks[0][1].splitlines() if chunks else []
    groups: list[tuple[str, int]] = []
    for ln in lines:
        cmp_k = ln.lower() if opts.get("i") else ln
        if groups and ((groups[-1][0].lower() if opts.get("i") else groups[-1][0]) == cmp_k):
            groups[-1] = (groups[-1][0], groups[-1][1] + 1)
        else:
            groups.append((ln, 1))
    out = []
    for ln, cnt in groups:
        if opts.get("d") and cnt < 2:
            continue
        if opts.get("u") and cnt != 1:
            continue
        out.append(f"{cnt:7d} {ln}" if opts.get("c") else ln)
    res = ("\n".join(out) + "\n") if out else ""
    if len(pos) >= 2:
        ovp = ctx.abspath(pos[1])
        ctx.sh.need_write_file("uniq", ovp, pos[1])
        ctx.vfs.write_text(ovp, res)
        return 0
    return res


@command("diff")
def cmd_diff(ctx, args):
    opts, pos = parse_opts("diff", args, flags="uqrwiB", longmap={"--unified": "u", "--brief": "q", "--ignore-case": "i"})
    if len(pos) < 2:
        ctx.err("missing operand after 'diff'", 2)
    a_vp, b_vp = ctx.abspath(pos[0]), ctx.abspath(pos[1])
    for raw, vp in ((pos[0], a_vp), (pos[1], b_vp)):
        if not ctx.vfs.exists(vp):
            ctx.err(f"{raw}: No such file or directory", 2)
        ctx.sh.need_read("diff", vp, raw)
    a_lines = ctx.vfs.read_text(a_vp).splitlines(keepends=True)
    b_lines = ctx.vfs.read_text(b_vp).splitlines(keepends=True)
    if a_lines == b_lines:
        return 0
    if opts.get("q"):
        yield f"Files {pos[0]} and {pos[1]} differ\n"
        return 1
    if opts.get("u"):
        ud = list(difflib.unified_diff(a_lines, b_lines, fromfile=pos[0], tofile=pos[1]))
        if not ctx.piped:
            colored = []
            for ln in ud:
                if ln.startswith("+") and not ln.startswith("+++"):
                    colored.append(f"{C.GREEN}{ln}{C.R}")
                elif ln.startswith("-") and not ln.startswith("---"):
                    colored.append(f"{C.RED}{ln}{C.R}")
                elif ln.startswith("@@"):
                    colored.append(f"{C.CYAN}{ln}{C.R}")
                else:
                    colored.append(ln)
            ud = colored
        yield "".join(ud)
        return 1
    sm = difflib.SequenceMatcher(None, [l.rstrip("\n") for l in a_lines], [l.rstrip("\n") for l in b_lines])
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        ar = f"{i1 + 1}" if i2 - i1 <= 1 else f"{i1 + 1},{i2}"
        br = f"{j1 + 1}" if j2 - j1 <= 1 else f"{j1 + 1},{j2}"
        op = {"replace": "c", "delete": "d", "insert": "a"}[tag]
        out.append(f"{ar}{op}{br}\n")
        if tag in ("replace", "delete"):
            for l in a_lines[i1:i2]:
                s = "< " + l.rstrip("\n") + "\n"
                out.append(f"{C.RED}{s}{C.R}" if not ctx.piped else s)
        if tag == "replace":
            out.append("---\n")
        if tag in ("replace", "insert"):
            for l in b_lines[j1:j2]:
                s = "> " + l.rstrip("\n") + "\n"
                out.append(f"{C.GREEN}{s}{C.R}" if not ctx.piped else s)
    yield "".join(out)
    return 1


@command("cmp")
def cmd_cmp(ctx, args):
    opts, pos = parse_opts("cmp", args, flags="ls")
    if len(pos) < 2:
        ctx.err("missing operand", 2)
    b1 = ctx.vfs.read_bytes(ctx.abspath(pos[0]))
    b2 = ctx.vfs.read_bytes(ctx.abspath(pos[1]))
    if b1 == b2:
        return 0
    if not opts.get("s"):
        for idx, (x, y) in enumerate(zip(b1, b2)):
            if x != y:
                ln = b1[:idx].count(b"\n") + 1
                yield f"{pos[0]} {pos[1]} differ: byte {idx + 1}, line {ln}\n"
                return 1
        yield f"cmp: EOF on {pos[0] if len(b1) < len(b2) else pos[1]}\n"
    return 1


@command("comm")
def cmd_comm(ctx, args):
    opts, pos = parse_opts("comm", args, flags="123")
    if len(pos) < 2:
        ctx.err("missing operand")
    s1 = ctx.vfs.read_text(ctx.abspath(pos[0])).splitlines()
    s2 = ctx.vfs.read_text(ctx.abspath(pos[1])).splitlines()
    i = j = 0
    out = []
    while i < len(s1) or j < len(s2):
        if i < len(s1) and (j >= len(s2) or s1[i] < s2[j]):
            if not opts.get("1"):
                out.append(s1[i])
            i += 1
        elif j < len(s2) and (i >= len(s1) or s2[j] < s1[i]):
            if not opts.get("2"):
                out.append(("\t" if not opts.get("1") else "") + s2[j])
            j += 1
        else:
            if not opts.get("3"):
                tabs = ("" if opts.get("1") else "\t") + ("" if opts.get("2") else "\t")
                out.append(tabs + s1[i])
            i += 1
            j += 1
    return ("\n".join(out) + "\n") if out else ""


@command("grep", "egrep", "fgrep")
def cmd_grep(ctx, args):
    opts, pos = parse_opts(
        ctx.name, args, flags="ivnrRclowEFqhH", withval="eABCm",
        longmap={
            "--ignore-case": "i", "--invert-match": "v", "--line-number": "n", "--recursive": "r",
            "--count": "c", "--files-with-matches": "l", "--only-matching": "o", "--word-regexp": "w",
            "--extended-regexp": "E", "--fixed-strings": "F", "--quiet": "q", "--color": "color",
        },
        allow_unknown=True,
    )
    if ctx.name == "egrep":
        opts["E"] = 1
    if ctx.name == "fgrep":
        opts["F"] = 1

    if "e" in opts:
        pattern = str(opts["e"])
        targets = pos
    else:
        if not pos:
            ctx.err("Usage: grep [OPTION]... PATTERNS [FILE]...", 2)
        pattern, targets = pos[0], pos[1:]

    if opts.get("F"):
        rx_str = re.escape(pattern)
    else:
        rx_str = pattern
    if opts.get("w"):
        rx_str = rf"\b(?:{rx_str})\b"
    flags = re.IGNORECASE if opts.get("i") else 0
    try:
        rx = re.compile(rx_str, flags)
    except re.error as e:
        ctx.err(f"invalid regular expression: {e}", 2)

    rec = bool(opts.get("r") or opts.get("R"))
    files_to_scan: list[tuple[str, str]] = []
    errs: list[str] = []

    if not targets:
        if rec:
            targets = ["."]
        else:
            files_to_scan.append(("(standard input)", ctx.stdin or ""))
    for t in targets:
        if t == "-":
            files_to_scan.append(("(standard input)", ctx.stdin or ""))
            continue
        vp = ctx.abspath(t)
        if not ctx.vfs.exists(vp):
            errs.append(f"{ctx.name}: {t}: No such file or directory\n")
            continue
        if ctx.vfs.isdir(vp):
            if not rec:
                errs.append(f"{ctx.name}: {t}: Is a directory\n")
                continue
            for d, _, fls in ctx.vfs.walk(vp):
                for fn in fls:
                    fvp = posixpath.join(d, fn)
                    rel = t.rstrip("/") + fvp[len(vp):] if t != "/" else fvp
                    try:
                        raw_b = ctx.vfs.read_bytes(fvp)
                        if b"\x00" in raw_b[:512]:
                            continue
                        files_to_scan.append((rel, raw_b.decode("utf-8", errors="replace")))
                    except VFSError:
                        pass
        else:
            try:
                ctx.sh.need_read(ctx.name, vp, t)
                files_to_scan.append((t, ctx.vfs.read_text(vp)))
            except (VFSError, CmdError) as e:
                errs.append((e.msg if isinstance(e, CmdError) else f"{ctx.name}: {t}: {e}") + "\n")

    for e in errs:
        if not opts.get("q"):
            yield Err(e)

    show_fname = (len(files_to_scan) > 1 or rec or bool(opts.get("H"))) and not opts.get("h")
    use_color = not ctx.piped and opts.get("color") != "never"
    matched_any = False
    max_count = int(opts["m"]) if "m" in opts else 10**9
    out: list[str] = []

    for label, content in files_to_scan:
        lines = content.splitlines()
        hit_count = 0
        file_lines = []
        for idx, ln in enumerate(lines, 1):
            m = rx.search(ln)
            ok = (m is None) if opts.get("v") else (m is not None)
            if not ok:
                continue
            matched_any = True
            hit_count += 1
            if opts.get("q"):
                return 0
            if opts.get("l") or opts.get("c"):
                continue
            prefix = ""
            if show_fname:
                prefix += (f"{C.BMAGENTA}{label}{C.R}{C.CYAN}:{C.R}" if use_color else f"{label}:")
            if opts.get("n"):
                prefix += (f"{C.GREEN}{idx}{C.R}{C.CYAN}:{C.R}" if use_color else f"{idx}:")
            if opts.get("o") and not opts.get("v"):
                for om in rx.finditer(ln):
                    tok = f"{C.BRED}{om.group(0)}{C.R}" if use_color else om.group(0)
                    file_lines.append(f"{prefix}{tok}\n")
            else:
                body = rx.sub(lambda mm: f"{C.BRED}{mm.group(0)}{C.R}", ln) if (use_color and not opts.get("v")) else ln
                file_lines.append(f"{prefix}{body}\n")
            if hit_count >= max_count:
                break
        if opts.get("l") and hit_count:
            out.append((f"{C.BMAGENTA}{label}{C.R}\n" if use_color else f"{label}\n"))
        elif opts.get("c"):
            p = f"{label}:" if show_fname else ""
            out.append(f"{p}{hit_count}\n")
        else:
            out.extend(file_lines)

    if out:
        yield "".join(out)
    if errs:
        return 2
    return 0 if matched_any else 1


@command("awk")
def cmd_awk(ctx, args):
    opts, pos = parse_opts("awk", args, withval="Fv")
    if not pos:
        ctx.err("Usage: awk [-F fs] 'program' [file ...]", 2)
    prog, files = pos[0], pos[1:]
    fs = str(opts["F"]) if "F" in opts else None
    vars_ns: dict[str, object] = {"OFS": " "}
    if "v" in opts:
        k, _, v = str(opts["v"]).partition("=")
        vars_ns[k] = v

    chunks, errs = ctx.read_input(files)
    for e in errs:
        yield Err(e)
    all_lines = []
    for fn, t in chunks:
        for fnr, ln in enumerate(t.splitlines(), 1):
            all_lines.append((fn, fnr, ln))

    # parse simple BEGIN / pattern { action } / END rules
    begin_act = None
    end_act = None
    rules: list[tuple[str | None, str]] = []

    rem = prog.strip()
    bm = re.search(r"BEGIN\s*\{([^{}]*)\}", rem)
    if bm:
        begin_act = bm.group(1)
        rem = rem[:bm.start()] + rem[bm.end():]
    em = re.search(r"END\s*\{([^{}]*)\}", rem)
    if em:
        end_act = em.group(1)
        rem = rem[:em.start()] + rem[em.end():]
    rem = rem.strip()
    if rem:
        for m in re.finditer(r"([^{};]*?)\{([^{}]*)\}", rem):
            rules.append((m.group(1).strip() or None, m.group(2).strip()))
        if not rules:
            rules.append((rem, "print $0"))

    out: list[str] = []

    def eval_expr(expr: str, fields: list[str], nr: int, fnr: int) -> str:
        expr = expr.strip()
        if len(expr) >= 2 and expr[0] == expr[-1] == '"':
            s = expr[1:-1].replace(r"\t", "\t").replace(r"\n", "\n")
            return s
        if expr == "NF":
            return str(max(0, len(fields) - 1))
        if expr == "NR":
            return str(nr)
        if expr == "FNR":
            return str(fnr)
        if expr.startswith("$"):
            ref = expr[1:].strip()
            if ref == "NF":
                idx = len(fields) - 1
            elif ref.isdigit():
                idx = int(ref)
            else:
                idx = int(vars_ns.get(ref, 0) or 0)
            return fields[idx] if 0 <= idx < len(fields) else ""
        if expr in vars_ns:
            v = vars_ns[expr]
            return f"{v:g}" if isinstance(v, float) else str(v)
        # simple arithmetic on $N / variables
        def sub_tok(m):
            tk = m.group(0)
            v = eval_expr(tk, fields, nr, fnr)
            try:
                float(v)
                return v
            except ValueError:
                return "0"
        if any(op in expr for op in "+-*/"):
            ce = re.sub(r"\$[A-Za-z0-9_]+|[A-Za-z_][A-Za-z0-9_]*", sub_tok, expr)
            try:
                val = eval(ce, {"__builtins__": {}}, {})
                return f"{val:g}" if isinstance(val, float) else str(val)
            except Exception:
                pass
        return expr

    def split_args_top(s: str) -> list[str]:
        parts, cur, in_q = [], [], False
        for ch in s:
            if ch == '"':
                in_q = not in_q
                cur.append(ch)
            elif ch == "," and not in_q:
                parts.append("".join(cur).strip())
                cur = []
            else:
                cur.append(ch)
        if cur:
            parts.append("".join(cur).strip())
        return parts

    def run_action(act: str, fields: list[str], nr: int, fnr: int):
        for stmt in [x.strip() for x in act.split(";") if x.strip()]:
            if stmt == "print":
                out.append(fields[0] + "\n")
            elif stmt.startswith("print ") or stmt.startswith("print("):
                body = stmt[5:].strip().strip("()")
                args_l = split_args_top(body)
                ofs = str(vars_ns.get("OFS", " "))
                # concatenate adjacent items without comma (e.g. $1 ":" $3)
                rendered = []
                for item in args_l:
                    tokens = re.findall(r'"[^"]*"|\$[A-Za-z0-9_]+|[A-Za-z_][A-Za-z0-9_]*|[0-9.]+', item)
                    if len(tokens) > 1 and not any(op in item for op in "+-*/"):
                        rendered.append("".join(eval_expr(t, fields, nr, fnr) for t in tokens))
                    else:
                        rendered.append(eval_expr(item, fields, nr, fnr))
                out.append(ofs.join(rendered) + "\n")
            elif stmt.startswith("printf"):
                body = stmt[6:].strip().strip("()")
                pargs = split_args_top(body)
                fmt = eval_expr(pargs[0], fields, nr, fnr)
                vals = [eval_expr(x, fields, nr, fnr) for x in pargs[1:]]
                vi = 0
                def rpl(mm):
                    nonlocal vi
                    sp = mm.group(0)
                    v = vals[vi] if vi < len(vals) else ""
                    vi += 1
                    try:
                        if sp.endswith("d"):
                            return format(int(float(v or 0)), sp[1:-1] + "d")
                        if sp.endswith("f"):
                            return format(float(v or 0), sp[1:-1] + "f")
                        w = sp[1:-1]
                        if w:
                            wi = int(w.lstrip("-"))
                            return f"{v:<{wi}}" if w.startswith("-") else f"{v:>{wi}}"
                    except Exception:
                        pass
                    return v
                out.append(re.sub(r"%-?\d*(?:\.\d+)?[sdf]", rpl, fmt))
            elif "+=" in stmt:
                k, _, rhs = stmt.partition("+=")
                cur_v = float(vars_ns.get(k.strip(), 0) or 0)
                add_v = float(eval_expr(rhs, fields, nr, fnr) or 0)
                vars_ns[k.strip()] = cur_v + add_v
            elif stmt.endswith("++"):
                k = stmt[:-2].strip()
                vars_ns[k] = int(vars_ns.get(k, 0) or 0) + 1
            elif "=" in stmt:
                k, _, rhs = stmt.partition("=")
                vars_ns[k.strip()] = eval_expr(rhs, fields, nr, fnr)

    def match_cond(cond: str | None, fields: list[str], nr: int, fnr: int) -> bool:
        if not cond:
            return True
        if cond.startswith("/") and cond.endswith("/") and len(cond) >= 2:
            return re.search(cond[1:-1], fields[0]) is not None
        for op in ("==", "!=", ">=", "<=", ">", "<", "~"):
            if op in cond:
                l, _, r = cond.partition(op)
                lv = eval_expr(l, fields, nr, fnr)
                rv = r.strip().strip("/") if op == "~" else eval_expr(r, fields, nr, fnr)
                if op == "~":
                    return re.search(rv, lv) is not None
                try:
                    lf, rf = float(lv), float(rv)
                    return {"==": lf == rf, "!=": lf != rf, ">=": lf >= rf, "<=": lf <= rf, ">": lf > rf, "<": lf < rf}[op]
                except ValueError:
                    return {"==": lv == rv, "!=": lv != rv}.get(op, False)
        return bool(eval_expr(cond, fields, nr, fnr))

    if begin_act:
        run_action(begin_act, [""], 0, 0)
    for nr, (_, fnr, ln) in enumerate(all_lines, 1):
        cols = ln.split(fs) if fs else ln.split()
        fields = [ln] + cols
        for cond, act in rules:
            if match_cond(cond, fields, nr, fnr):
                run_action(act, fields, nr, fnr)
    if end_act:
        run_action(end_act, [""], len(all_lines), len(all_lines))
    return "".join(out)


@command("sed")
def cmd_sed(ctx, args):
    opts, pos = parse_opts("sed", args, flags="niE", withval="e")
    scripts = [str(opts["e"])] if "e" in opts else []
    if not scripts:
        if not pos:
            ctx.err("Usage: sed [OPTION]... {script} [input-file]...", 4)
        scripts = [pos[0]]
        files = pos[1:]
    else:
        files = pos

    def apply_sed(text: str) -> str:
        lines = text.splitlines()
        quiet = bool(opts.get("n"))
        res_lines = []
        for idx, ln in enumerate(lines, 1):
            deleted = False
            printed = False
            for sc in scripts:
                for cmd in [x.strip() for x in sc.split(";") if x.strip()]:
                    # line delete: Nd or /pat/d
                    m_del = re.fullmatch(r"(?:(\d+)|/([^/]*)/)?d", cmd)
                    if m_del:
                        lnum, pat = m_del.groups()
                        if (lnum and idx == int(lnum)) or (pat and re.search(pat, ln)) or (not lnum and pat is None):
                            deleted = True
                            break
                        continue
                    m_prt = re.fullmatch(r"(?:(\d+)|(\d+),(\d+)|/([^/]*)/)?p", cmd)
                    if m_prt:
                        l1, r1, r2, pat = m_prt.groups()
                        if (l1 and idx == int(l1)) or (r1 and int(r1) <= idx <= int(r2)) or (pat and re.search(pat, ln)) or (not any((l1, r1, pat))):
                            res_lines.append(ln)
                            printed = True
                        continue
                    if cmd.startswith("s") and len(cmd) >= 4:
                        delim = cmd[1]
                        parts = cmd[2:].split(delim)
                        if len(parts) >= 3:
                            pat, rep, fl = parts[0], parts[1], parts[2]
                            rep_py = re.sub(r"\\(\d)", r"\\\1", rep).replace("&", r"\g<0>")
                            fl_re = re.IGNORECASE if "i" in fl.lower() else 0
                            cnt = 0 if "g" in fl else 1
                            ln = re.sub(pat, rep_py, ln, count=cnt, flags=fl_re)
                            if "p" in fl and quiet and not printed:
                                res_lines.append(ln)
                                printed = True
            if not deleted and not quiet:
                res_lines.append(ln)
        return ("\n".join(res_lines) + "\n") if res_lines else ""

    if opts.get("i") and files:
        for f in files:
            vp = ctx.abspath(f)
            ctx.sh.need_read("sed", vp, f)
            ctx.sh.need_write_file("sed", vp, f)
            ctx.vfs.write_text(vp, apply_sed(ctx.vfs.read_text(vp)))
        return 0
    chunks, errs = ctx.read_input(files)
    for e in errs:
        yield Err(e)
    out = [apply_sed(t) for _, t in chunks]
    return "".join(out)


def _parse_range_spec(spec: str, max_idx: int) -> list[int]:
    indices = []
    for part in spec.split(","):
        if "-" in part:
            a, _, b = part.partition("-")
            s = int(a) if a else 1
            e = int(b) if b else max_idx
            indices.extend(range(s - 1, min(e, max_idx)))
        elif part.isdigit():
            idx = int(part) - 1
            if 0 <= idx < max_idx:
                indices.append(idx)
    return indices


@command("cut")
def cmd_cut(ctx, args):
    opts, pos = parse_opts("cut", args, flags="s", withval="dfc", longmap={"--delimiter": "d=", "--fields": "f=", "--characters": "c="})
    if "f" not in opts and "c" not in opts:
        ctx.err("you must specify a list of bytes, characters, or fields")
    delim = str(opts.get("d", "\t"))
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    out = []
    for _, text in chunks:
        for ln in text.splitlines():
            if "c" in opts:
                idxs = _parse_range_spec(str(opts["c"]), len(ln))
                out.append("".join(ln[i] for i in idxs))
            else:
                if delim not in ln:
                    if not opts.get("s"):
                        out.append(ln)
                    continue
                parts = ln.split(delim)
                idxs = _parse_range_spec(str(opts["f"]), len(parts))
                out.append(delim.join(parts[i] for i in idxs))
    return ("\n".join(out) + "\n") if out else ""


@command("paste")
def cmd_paste(ctx, args):
    opts, pos = parse_opts("paste", args, flags="s", withval="d")
    delim = str(opts.get("d", "\t"))
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    cols = [t.splitlines() for _, t in chunks]
    if opts.get("s"):
        return "\n".join(delim.join(c) for c in cols) + "\n"
    h = max((len(c) for c in cols), default=0)
    lines = [delim.join(c[i] if i < len(c) else "" for c in cols) for i in range(h)]
    return ("\n".join(lines) + "\n") if lines else ""


def _expand_tr_set(s: str) -> str:
    classes = {
        "[:lower:]": "abcdefghijklmnopqrstuvwxyz",
        "[:upper:]": "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
        "[:digit:]": "0123456789",
        "[:alnum:]": "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
        "[:alpha:]": "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
        "[:space:]": " \t\n\r\v\f",
    }
    for k, v in classes.items():
        s = s.replace(k, v)
    s = s.replace(r"\n", "\n").replace(r"\t", "\t").replace(r"\r", "\r")
    out = []
    i = 0
    while i < len(s):
        if i + 2 < len(s) and s[i + 1] == "-":
            a, b = ord(s[i]), ord(s[i + 2])
            if a <= b:
                out.extend(chr(x) for x in range(a, b + 1))
                i += 3
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


@command("tr")
def cmd_tr(ctx, args):
    opts, pos = parse_opts("tr", args, flags="dscC", longmap={"--delete": "d", "--squeeze-repeats": "s"})
    if not pos:
        ctx.err("missing operand")
    data = ctx.stdin or ""
    set1 = _expand_tr_set(pos[0])
    comp = bool(opts.get("c") or opts.get("C"))
    if opts.get("d"):
        if comp:
            keep = set(set1)
            data = "".join(ch for ch in data if ch in keep)
        else:
            drop = set(set1)
            data = "".join(ch for ch in data if ch not in drop)
        if opts.get("s") and len(pos) > 1:
            sq = set(_expand_tr_set(pos[1]))
            data = _squeeze_chars(data, sq)
        return data
    if len(pos) < 2 and opts.get("s"):
        return _squeeze_chars(data, set(set1))
    if len(pos) < 2:
        ctx.err("missing operand after '" + pos[0] + "'")
    set2 = _expand_tr_set(pos[1])
    if not set2:
        return data
    if len(set2) < len(set1):
        set2 = set2 + set2[-1] * (len(set1) - len(set2))
    table = str.maketrans(set1, set2[:len(set1)])
    data = data.translate(table)
    if opts.get("s"):
        data = _squeeze_chars(data, set(set2))
    return data


def _squeeze_chars(s: str, chars: set[str]) -> str:
    out = []
    for ch in s:
        if out and ch == out[-1] and ch in chars:
            continue
        out.append(ch)
    return "".join(out)


@command("tee")
def cmd_tee(ctx, args):
    opts, pos = parse_opts("tee", args, flags="ai", longmap={"--append": "a"})
    data = ctx.stdin or ""
    plain = strip_ansi(data)
    code = 0
    for f in pos:
        vp = ctx.abspath(f)
        try:
            ctx.sh.need_write_file("tee", vp, f)
            ctx.vfs.write_text(vp, plain, append=bool(opts.get("a")))
        except (VFSError, CmdError) as e:
            yield Err((e.msg if isinstance(e, CmdError) else f"tee: {f}: {e}") + "\n")
            code = 1
    yield data
    return code


@command("column")
def cmd_column(ctx, args):
    opts, pos = parse_opts("column", args, flags="t", withval="s")
    sep = str(opts["s"]) if "s" in opts else None
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    rows = []
    for _, t in chunks:
        for ln in t.splitlines():
            if ln.strip():
                rows.append(ln.split(sep) if sep else ln.split())
    if not rows:
        return ""
    ncols = max(len(r) for r in rows)
    widths = [max((len(r[c]) if c < len(r) else 0) for r in rows) for c in range(ncols)]
    return "\n".join("  ".join((r[c] if c < len(r) else "").ljust(widths[c]) for c in range(len(r))).rstrip() for r in rows) + "\n"


@command("fold", "fmt")
def cmd_fold(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="s", withval="w")
    w = int(opts.get("w", 80))
    import textwrap
    chunks, errs = ctx.read_input(pos)
    for e in errs:
        yield Err(e)
    out = []
    for _, t in chunks:
        for ln in t.splitlines():
            out.extend(textwrap.wrap(ln, width=w) or [""])
    return ("\n".join(out) + "\n") if out else ""


@command("strings")
def cmd_strings(ctx, args):
    opts, pos = parse_opts("strings", args, flags="af", withval="n")
    min_len = int(opts.get("n", 4))
    if not pos:
        raw = (ctx.stdin or "").encode("latin-1", errors="replace")
        items = [("-", raw)]
    else:
        items = []
        for f in pos:
            vp = ctx.abspath(f)
            if not ctx.vfs.exists(vp):
                yield Err(f"strings: '{f}': No such file\n")
                continue
            ctx.sh.need_read("strings", vp, f)
            items.append((f, ctx.vfs.read_bytes(vp)))
    rx = re.compile(rb"[\x20-\x7e]{" + str(min_len).encode() + rb",}")
    out = []
    for fn, data in items:
        for m in rx.finditer(data):
            s = m.group(0).decode("ascii", errors="ignore")
            out.append(f"{fn}: {s}" if opts.get("f") else s)
    return ("\n".join(out) + "\n") if out else ""


@command("xxd", "hexdump")
def cmd_xxd(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="Crp", withval="ln")
    if not pos:
        data = (ctx.stdin or "").encode("utf-8")
    else:
        vp = ctx.abspath(pos[0])
        ctx.sh.need_read(ctx.name, vp, pos[0])
        data = ctx.vfs.read_bytes(vp)
    lim = int(opts.get("l", opts.get("n", len(data))))
    data = data[:lim]
    if opts.get("p"):
        return data.hex() + "\n"
    lines = []
    for off in range(0, len(data), 16):
        chunk = data[off:off + 16]
        hex_groups = " ".join(chunk[j:j + 2].hex() for j in range(0, len(chunk), 2))
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{off:08x}: {hex_groups:<39}  {ascii_part}")
    return ("\n".join(lines) + "\n") if lines else ""


@command("base64")
def cmd_base64(ctx, args):
    opts, pos = parse_opts("base64", args, flags="di", withval="w", longmap={"--decode": "d", "--wrap": "w="})
    if not pos or pos == ["-"]:
        raw = (ctx.stdin or "").encode("utf-8")
    else:
        vp = ctx.abspath(pos[0])
        ctx.sh.need_read("base64", vp, pos[0])
        raw = ctx.vfs.read_bytes(vp)
    if opts.get("d"):
        try:
            dec = pyb64.b64decode(raw, validate=False)
            return dec.decode("utf-8", errors="replace")
        except Exception:
            ctx.err("invalid input")
    enc = pyb64.b64encode(raw).decode("ascii")
    w = int(opts.get("w", 76))
    if w > 0:
        enc = "\n".join(enc[i:i + w] for i in range(0, len(enc), w))
    return enc + "\n"


def _hash_cmd(ctx, args, algo: str):
    opts, pos = parse_opts(ctx.name, args, flags="cb", longmap={"--check": "c"})
    if opts.get("c"):
        chunks, errs = ctx.read_input(pos)
        for e in errs:
            yield Err(e)
        code = 0
        for _, txt in chunks:
            for ln in txt.splitlines():
                if not ln.strip():
                    continue
                parts = ln.split(None, 1)
                if len(parts) < 2:
                    continue
                expect, fn = parts[0], parts[1].lstrip("*")
                vp = ctx.abspath(fn)
                if not ctx.vfs.exists(vp):
                    yield f"{fn}: FAILED open or read\n"
                    code = 1
                    continue
                actual = getattr(hashlib, algo)(ctx.vfs.read_bytes(vp)).hexdigest()
                if actual.lower() == expect.lower():
                    yield f"{fn}: OK\n"
                else:
                    yield f"{fn}: FAILED\n"
                    code = 1
        return code
    if not pos or pos == ["-"]:
        h = getattr(hashlib, algo)((ctx.stdin or "").encode("utf-8")).hexdigest()
        return f"{h}  -\n"
    code = 0
    for f in pos:
        vp = ctx.abspath(f)
        if not ctx.vfs.exists(vp):
            yield Err(f"{ctx.name}: {f}: No such file or directory\n")
            code = 1
            continue
        if ctx.vfs.isdir(vp):
            yield Err(f"{ctx.name}: {f}: Is a directory\n")
            code = 1
            continue
        ctx.sh.need_read(ctx.name, vp, f)
        h = getattr(hashlib, algo)(ctx.vfs.read_bytes(vp)).hexdigest()
        yield f"{h}  {f}\n"
    return code


@command("md5sum")
def cmd_md5(ctx, args):
    return (yield from _hash_cmd(ctx, args, "md5"))


@command("sha1sum")
def cmd_sha1(ctx, args):
    return (yield from _hash_cmd(ctx, args, "sha1"))


@command("sha256sum")
def cmd_sha256(ctx, args):
    return (yield from _hash_cmd(ctx, args, "sha256"))


@command("sha512sum")
def cmd_sha512(ctx, args):
    return (yield from _hash_cmd(ctx, args, "sha512"))


@command("cksum")
def cmd_cksum(ctx, args):
    if not args:
        b = (ctx.stdin or "").encode("utf-8")
        return f"{zlib.crc32(b) & 0xffffffff} {len(b)}\n"
    out = []
    for f in args:
        vp = ctx.abspath(f)
        ctx.sh.need_read("cksum", vp, f)
        b = ctx.vfs.read_bytes(vp)
        out.append(f"{zlib.crc32(b) & 0xffffffff} {len(b)} {f}")
    return "\n".join(out) + "\n"
