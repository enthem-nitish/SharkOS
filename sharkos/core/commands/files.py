"""File & directory management commands (with destructive-command protection)."""
from __future__ import annotations

import fnmatch
import posixpath
import re
import time

from ..shell import C, Err, CmdError, command, parse_opts, human
from ..vfs import VFSError, ALIASES


def _mode_str(st: dict) -> str:
    prefix = "l" if st.get("islink") else ("d" if st["isdir"] else ("c" if st.get("char") else "-"))
    m = st["mode"]
    out = [prefix]
    for shift, sbit, schar in ((6, 0o4000, "s"), (3, 0o2000, "s"), (0, 0o1000, "t")):
        bits = (m >> shift) & 7
        out.append("r" if bits & 4 else "-")
        out.append("w" if bits & 2 else "-")
        if m & sbit:
            out.append(schar if bits & 1 else schar.upper())
        else:
            out.append("x" if bits & 1 else "-")
    return "".join(out)


def _color_entry(name: str, st: dict, classify: bool = False, color: bool = True) -> str:
    suffix = ""
    if classify:
        if st.get("islink"):
            suffix = "@"
        elif st["isdir"]:
            suffix = "/"
        elif st["mode"] & 0o111:
            suffix = "*"
    if not color:
        return name + suffix
    if st.get("islink"):
        col = C.BCYAN
    elif st["isdir"]:
        col = C.BBLUE
    elif st["mode"] & 0o111:
        col = C.BGREEN
    elif name.endswith((".tar", ".gz", ".tgz", ".zip", ".bz2", ".xz", ".deb")):
        col = C.BRED
    elif name.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".mp4", ".mp3")):
        col = C.BMAGENTA
    else:
        col = ""
    return f"{col}{name}{C.R if col else ''}{suffix}"


@command("ls", "dir", "vdir")
def cmd_ls(ctx, args):
    opts, pos = parse_opts(
        ctx.name, args,
        flags="aAlhRrtS1dFi",
        longmap={"--all": "a", "--almost-all": "A", "--human-readable": "h", "--recursive": "R",
                 "--reverse": "r", "--directory": "d", "--classify": "F", "--color": "color"},
        allow_unknown=True,
    )
    if ctx.name == "vdir":
        opts["l"] = 1
    targets = pos or ["."]
    use_color = not ctx.piped or opts.get("color") == "always"
    if opts.get("color") == "never":
        use_color = False

    out_blocks: list[str] = []
    code = 0

    def format_items(base_vp: str, entries: list[tuple[str, str]]):
        rows = []
        for disp, vp in entries:
            try:
                st = ctx.vfs.stat(vp)
            except VFSError:
                continue
            rows.append((disp, vp, st))
        if opts.get("S"):
            rows.sort(key=lambda x: x[2]["size"], reverse=True)
        elif opts.get("t"):
            rows.sort(key=lambda x: x[2]["mtime"], reverse=True)
        else:
            rows.sort(key=lambda x: x[0].lower().lstrip("."))
        if opts.get("r"):
            rows.reverse()

        if opts.get("l"):
            total_k = sum((r[2]["size"] + 1023) // 1024 for r in rows)
            lines = []
            if base_vp:
                lines.append(f"total {total_k}")
            w_link = max((len(str(r[2]["nlink"])) for r in rows), default=1)
            w_own = max((len(r[2]["owner"]) for r in rows), default=4)
            w_grp = max((len(r[2]["group"]) for r in rows), default=4)
            sizes = [human(r[2]["size"]) if opts.get("h") else str(r[2]["size"]) for r in rows]
            w_sz = max((len(s) for s in sizes), default=1)
            now = time.time()
            for (disp, vp, st), sz in zip(rows, sizes):
                t = time.localtime(st["mtime"])
                tstr = time.strftime("%b %e %H:%M" if abs(now - st["mtime"]) < 15552000 else "%b %e  %Y", t)
                ino = f"{st['inode']:7d} " if opts.get("i") else ""
                nm = _color_entry(disp, st, bool(opts.get("F")), use_color)
                if st.get("islink"):
                    target_alias = ALIASES.get(disp.strip("/"), "")
                    if target_alias:
                        nm += f" -> {target_alias}"
                lines.append(
                    f"{ino}{_mode_str(st)} {st['nlink']:>{w_link}} {st['owner']:<{w_own}} {st['group']:<{w_grp}} {sz:>{w_sz}} {tstr} {nm}"
                )
            return "\n".join(lines) + ("\n" if lines else "")

        rendered = []
        plain_lens = []
        for disp, _, st in rows:
            ino = f"{st['inode']} " if opts.get("i") else ""
            s = ino + _color_entry(disp, st, bool(opts.get("F")), use_color)
            rendered.append(s)
            plain_lens.append(len(ino) + len(disp) + (1 if opts.get("F") and (st["isdir"] or st.get("islink") or st["mode"] & 0o111) else 0))
        if not rendered:
            return ""
        if opts.get("1") or ctx.piped:
            return "\n".join(rendered) + "\n"
        maxw = max(plain_lens) + 3
        cols = max(1, min(6, 84 // maxw))
        lines = []
        for i in range(0, len(rendered), cols):
            row_parts = []
            for j in range(i, min(i + cols, len(rendered))):
                pad = maxw - plain_lens[j] if j + 1 < min(i + cols, len(rendered)) else 0
                row_parts.append(rendered[j] + " " * pad)
            lines.append("".join(row_parts))
        return "\n".join(lines) + "\n"

    file_entries = []
    dir_targets = []
    for t in targets:
        vp = ctx.abspath(t)
        if not ctx.vfs.exists(vp):
            yield Err(f"{ctx.name}: cannot access '{t}': No such file or directory\n")
            code = 2
            continue
        if opts.get("d") or not ctx.vfs.isdir(vp):
            file_entries.append((t, vp))
        else:
            dir_targets.append((t, vp))

    if file_entries:
        out_blocks.append(format_items("", file_entries))

    def list_dir_rec(label: str, vp: str, show_header: bool):
        nonlocal code
        if not ctx.vfs.can_traverse(vp, ctx.sh.user, ctx.sh.groups()) or \
                not ctx.vfs.can(vp, ctx.sh.user, ctx.sh.groups(), "r"):
            errs.append(f"{ctx.name}: cannot open directory '{label}': Permission denied\n")
            code = 2
            return
        names = ctx.vfs.listdir(vp)
        entries: list[tuple[str, str]] = []
        if opts.get("a"):
            entries.append((".", vp))
            entries.append(("..", posixpath.dirname(vp.rstrip("/")) or "/"))
        for n in names:
            if n.startswith(".") and not (opts.get("a") or opts.get("A")):
                continue
            entries.append((n, posixpath.join(vp, n)))
        hdr = f"{label}:\n" if show_header or opts.get("R") else ""
        out_blocks.append(hdr + format_items(vp, entries))
        if opts.get("R"):
            for n in names:
                if n.startswith(".") and not (opts.get("a") or opts.get("A")):
                    continue
                sub = posixpath.join(vp, n)
                if ctx.vfs.isdir(sub) and not ctx.vfs.islink(sub) and sub not in ("/dev", "/proc"):
                    sub_lbl = posixpath.join(label, n) if label != "." else f"./{n}"
                    list_dir_rec(sub_lbl, sub, True)

    errs: list[str] = []
    show_hdr = len(dir_targets) + (1 if file_entries else 0) > 1
    for lbl, vp in dir_targets:
        list_dir_rec(lbl, vp, show_hdr)
    for e in errs:
        yield Err(e)
    if out_blocks:
        yield "\n".join(b.rstrip("\n") for b in out_blocks if b) + "\n"
    return code


@command("touch")
def cmd_touch(ctx, args):
    _, pos = parse_opts("touch", args, flags="acmr", withval="dt")
    if not pos:
        ctx.err("missing file operand")
    for f in pos:
        vp = ctx.abspath(f)
        existed = ctx.vfs.exists(vp)
        ctx.sh.need_write_file("touch", vp, f)
        if ctx.vfs.isdir(vp):
            continue
        ctx.vfs.touch(vp)
        if not existed:
            ctx.sh.apply_umask(vp, False)
    return 0


@command("mkdir")
def cmd_mkdir(ctx, args):
    opts, pos = parse_opts("mkdir", args, flags="pv", withval="m", longmap={"--parents": "p", "--verbose": "v", "--mode": "m="})
    if not pos:
        ctx.err("missing operand")
    parents = bool(opts.get("p"))
    out = []
    code = 0
    for d in pos:
        vp = ctx.abspath(d)
        if ctx.vfs.exists(vp):
            if parents and ctx.vfs.isdir(vp):
                continue
            yield Err(f"mkdir: cannot create directory '{d}': File exists\n")
            code = 1
            continue
        check_parent = vp
        while not ctx.vfs.exists(check_parent) and check_parent != "/":
            check_parent = posixpath.dirname(check_parent)
        if not parents and posixpath.dirname(vp) != check_parent:
            yield Err(f"mkdir: cannot create directory '{d}': No such file or directory\n")
            code = 1
            continue
        if not ctx.vfs.can_create_in(check_parent, ctx.sh.user, ctx.sh.groups()):
            yield Err(f"mkdir: cannot create directory '{d}': Permission denied\n")
            code = 1
            continue
        ctx.vfs.mkdir(vp, parents=parents)
        ctx.sh.apply_umask(vp, True)
        if "m" in opts:
            try:
                ctx.vfs.set_mode(vp, int(str(opts["m"]), 8))
            except ValueError:
                pass
        if opts.get("v"):
            out.append(f"mkdir: created directory '{d}'\n")
    if out:
        yield "".join(out)
    return code


@command("rmdir")
def cmd_rmdir(ctx, args):
    opts, pos = parse_opts("rmdir", args, flags="pv", longmap={"--parents": "p", "--verbose": "v"})
    if not pos:
        ctx.err("missing operand")
    code = 0
    for d in pos:
        vp = ctx.abspath(d)
        try:
            ctx.sh.need_parent_write("rmdir", vp, d, "failed to remove")
            ctx.vfs.rmdir(vp)
            if opts.get("v"):
                yield f"rmdir: removing directory, '{d}'\n"
        except (VFSError, CmdError) as e:
            msg = e.msg if isinstance(e, CmdError) else f"rmdir: failed to remove '{d}': {e}"
            yield Err(msg + "\n")
            code = 1
    return code


PROTECTED_DIRS = {"/", "/bin", "/sbin", "/usr", "/usr/bin", "/usr/sbin", "/etc", "/var", "/home", "/root", "/boot", "/dev", "/proc"}


@command("rm")
def cmd_rm(ctx, args):
    opts, pos = parse_opts(
        "rm", args, flags="frRdvI",
        longmap={"--force": "f", "--recursive": "r", "--dir": "d", "--verbose": "v", "--no-preserve-root": "npr"},
    )
    rec = bool(opts.get("r") or opts.get("R"))
    force = bool(opts.get("f"))
    if not pos:
        if force:
            return 0
        ctx.err("missing operand")
    code = 0
    for f in pos:
        vp = ctx.abspath(f)
        if vp == "/" or f.strip() in ("/", "/*") or vp in PROTECTED_DIRS:
            yield Err(
                f"{C.BRED}[SHARKOS KERNEL GUARD]{C.R} rm: refusing to destroy critical system path '{vp}' "
                "(--preserve-root active).\n"
            )
            code = 1
            continue
        if not ctx.vfs.exists(vp):
            if not force:
                yield Err(f"rm: cannot remove '{f}': No such file or directory\n")
                code = 1
            continue
        try:
            ctx.sh.need_parent_write("rm", vp, f)
            if ctx.vfs.isdir(vp):
                if rec:
                    ctx.vfs.rmtree(vp)
                elif opts.get("d"):
                    ctx.vfs.rmdir(vp)
                else:
                    yield Err(f"rm: cannot remove '{f}': Is a directory\n")
                    code = 1
                    continue
            else:
                ctx.vfs.remove(vp)
            if opts.get("v"):
                yield f"removed '{f}'\n"
        except (VFSError, CmdError) as e:
            msg = e.msg if isinstance(e, CmdError) else f"rm: cannot remove '{f}': {e}"
            yield Err(msg + "\n")
            code = 1
    return code


@command("shred")
def cmd_shred(ctx, args):
    opts, pos = parse_opts("shred", args, flags="uzvf", withval="n")
    if not pos:
        ctx.err("missing file operand")
    for f in pos:
        vp = ctx.abspath(f)
        ctx.sh.need_write_file("shred", vp, f)
        sz = ctx.vfs.stat(vp)["size"]
        ctx.vfs.write_bytes(vp, b"\x00" * min(sz, 65536))
        if opts.get("v"):
            yield f"shred: {f}: pass 1/3 (random)...\nshred: {f}: pass 3/3 (000000)...\n"
        if opts.get("u"):
            ctx.vfs.remove(vp)
    return 0


@command("cp")
def cmd_cp(ctx, args):
    opts, pos = parse_opts("cp", args, flags="rRfvpa", longmap={"--recursive": "r", "--force": "f", "--verbose": "v", "--archive": "a"})
    rec = bool(opts.get("r") or opts.get("R") or opts.get("a"))
    if len(pos) < 2:
        ctx.err("missing destination file operand")
    srcs, dst_raw = pos[:-1], pos[-1]
    dst_vp = ctx.abspath(dst_raw)
    if len(srcs) > 1 and not ctx.vfs.isdir(dst_vp):
        ctx.err(f"target '{dst_raw}' is not a directory")
    code = 0
    for s in srcs:
        svp = ctx.abspath(s)
        if not ctx.vfs.exists(svp):
            yield Err(f"cp: cannot stat '{s}': No such file or directory\n")
            code = 1
            continue
        try:
            ctx.sh.need_read("cp", svp, s)
            target_check = dst_vp if not ctx.vfs.isdir(dst_vp) else posixpath.join(dst_vp, posixpath.basename(svp))
            ctx.sh.need_write_file("cp", target_check, dst_raw)
            final = ctx.vfs.copy(svp, dst_vp, recursive=rec)
            if opts.get("v"):
                yield f"'{s}' -> '{final}'\n"
        except (VFSError, CmdError) as e:
            msg = e.msg if isinstance(e, CmdError) else f"cp: {e}: '{s}'"
            yield Err(msg + "\n")
            code = 1
    return code


@command("mv")
def cmd_mv(ctx, args):
    opts, pos = parse_opts("mv", args, flags="fvn", longmap={"--force": "f", "--verbose": "v"})
    if len(pos) < 2:
        ctx.err("missing destination file operand")
    srcs, dst_raw = pos[:-1], pos[-1]
    dst_vp = ctx.abspath(dst_raw)
    if len(srcs) > 1 and not ctx.vfs.isdir(dst_vp):
        ctx.err(f"target '{dst_raw}' is not a directory")
    code = 0
    for s in srcs:
        svp = ctx.abspath(s)
        if svp in PROTECTED_DIRS:
            yield Err(f"mv: cannot move system directory '{s}': Operation not permitted\n")
            code = 1
            continue
        if not ctx.vfs.exists(svp):
            yield Err(f"mv: cannot stat '{s}': No such file or directory\n")
            code = 1
            continue
        try:
            ctx.sh.need_parent_write("mv", svp, s, "cannot move")
            target_check = dst_vp if not ctx.vfs.isdir(dst_vp) else posixpath.join(dst_vp, posixpath.basename(svp))
            ctx.sh.need_write_file("mv", target_check, dst_raw)
            final = ctx.vfs.move(svp, dst_vp)
            if opts.get("v"):
                yield f"renamed '{s}' -> '{final}'\n"
        except (VFSError, CmdError) as e:
            msg = e.msg if isinstance(e, CmdError) else f"mv: cannot move '{s}': {e}"
            yield Err(msg + "\n")
            code = 1
    return code


@command("ln")
def cmd_ln(ctx, args):
    opts, pos = parse_opts("ln", args, flags="sfv")
    if len(pos) < 2:
        ctx.err("missing file operand")
    src = ctx.abspath(pos[0])
    dst = ctx.abspath(pos[1])
    if not ctx.vfs.exists(src):
        ctx.err(f"failed to access '{pos[0]}': No such file or directory")
    ctx.sh.need_write_file("ln", dst, pos[1])
    ctx.vfs.copy(src, dst, recursive=True)
    if opts.get("v"):
        return f"'{pos[1]}' -> '{pos[0]}'\n"
    return 0


@command("realpath", "readlink")
def cmd_realpath(ctx, args):
    _, pos = parse_opts(ctx.name, args, flags="efm")
    if not pos:
        ctx.err("missing operand")
    lines = []
    for p in pos:
        vp = ctx.abspath(p)
        parts = [x for x in vp.split("/") if x]
        if parts and parts[0] in ALIASES:
            vp = "/" + ALIASES[parts[0]] + ("/" + "/".join(parts[1:]) if len(parts) > 1 else "")
        lines.append(vp)
    return "\n".join(lines) + "\n"


@command("basename")
def cmd_basename(ctx, args):
    opts, pos = parse_opts("basename", args, flags="a", withval="s")
    if not pos:
        ctx.err("missing operand")
    suf = str(opts.get("s", ""))
    if len(pos) == 2 and not opts.get("a") and "s" not in opts:
        suf = pos[1]
        pos = [pos[0]]
    out = []
    for p in pos:
        b = posixpath.basename(p.rstrip("/")) or "/"
        if suf and b.endswith(suf) and b != suf:
            b = b[:-len(suf)]
        out.append(b)
    return "\n".join(out) + "\n"


@command("dirname")
def cmd_dirname(ctx, args):
    if not args:
        ctx.err("missing operand")
    out = []
    for p in args:
        d = posixpath.dirname(p.rstrip("/"))
        out.append(d if d else ".")
    return "\n".join(out) + "\n"


@command("file")
def cmd_file(ctx, args):
    opts, pos = parse_opts("file", args, flags="biL")
    if not pos:
        ctx.err("Usage: file [-bi] file...")
    lines = []
    for f in pos:
        vp = ctx.abspath(f)
        if not ctx.vfs.exists(vp):
            lines.append(f"{f}: cannot open `{f}' (No such file or directory)")
            continue
        if ctx.vfs.isdir(vp):
            desc = "inode/directory; charset=binary" if opts.get("i") else "directory"
        elif vp.startswith("/dev/"):
            desc = "character special"
        else:
            data = ctx.vfs.read_bytes(vp)[:512]
            if not data:
                desc = "inode/x-empty" if opts.get("i") else "empty"
            elif data.startswith(b"\x7fELF"):
                desc = "ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), dynamically linked, interpreter /lib64/ld-linux-x86-64.so.2"
            elif data.startswith(b"\x1f\x8b"):
                desc = "gzip compressed data, from Unix, original size modulo 2^32"
            elif data.startswith(b"PK\x03\x04"):
                desc = "Zip archive data, at least v2.0 to extract"
            elif data.startswith(b"BZh"):
                desc = "bzip2 compressed data, block size = 900k"
            elif data.startswith(b"\xfd7zXZ"):
                desc = "XZ compressed data"
            elif len(data) > 262 and data[257:262] == b"ustar":
                desc = "POSIX tar archive (GNU)"
            elif data.startswith(b"#!/"):
                first = data.split(b"\n", 1)[0].decode("latin-1")
                if "python" in first:
                    desc = "Python script, ASCII text executable"
                else:
                    desc = "Bourne-Again shell script, ASCII text executable"
            else:
                try:
                    txt = data.decode("utf-8")
                    if txt.lstrip().startswith("<!DOCTYPE") or "<html" in txt.lower():
                        desc = "HTML document, UTF-8 Unicode text"
                    elif txt.lstrip().startswith(("{", "[")):
                        desc = "JSON text data"
                    else:
                        desc = "UTF-8 Unicode text" if any(ord(c) > 127 for c in txt) else "ASCII text"
                except UnicodeDecodeError:
                    desc = "data"
        lines.append(desc if opts.get("b") else f"{f}: {desc}")
    return "\n".join(lines) + "\n"


@command("stat")
def cmd_stat(ctx, args):
    opts, pos = parse_opts("stat", args, flags="t", withval="c")
    if not pos:
        ctx.err("missing operand")
    uid_map = {u: d["uid"] for u, d in ctx.sys.users().items()}
    out = []
    code = 0
    for f in pos:
        vp = ctx.abspath(f)
        if not ctx.vfs.exists(vp):
            yield Err(f"stat: cannot statx '{f}': No such file or directory\n")
            code = 1
            continue
        st = ctx.vfs.stat(vp)
        if "c" in opts:
            fmt = str(opts["c"])
            fmt = (fmt.replace("%n", f).replace("%s", str(st["size"])).replace("%a", f"{st['mode'] & 0o7777:o}")
                   .replace("%A", _mode_str(st)).replace("%U", st["owner"]).replace("%G", st["group"])
                   .replace("%i", str(st["inode"])))
            out.append(fmt + "\n")
            continue
        kind = "directory" if st["isdir"] else ("symbolic link" if st["islink"] else ("character special file" if st["char"] else "regular file" if st["size"] else "regular empty file"))
        uid = uid_map.get(st["owner"], 1000)
        gid = ctx.sys.gid_of(st["group"])
        ts = lambda t: time.strftime("%Y-%m-%d %H:%M:%S.000000000 +0530", time.localtime(t))
        blocks = ((st["size"] + 511) // 512) * 8 // 8
        out.append(
            f"  File: {f}\n"
            f"  Size: {st['size']:<15} Blocks: {blocks:<10} IO Block: 4096   {kind}\n"
            f"Device: 8,1\tInode: {st['inode']:<11} Links: {st['nlink']}\n"
            f"Access: ({st['mode'] & 0o7777:04o}/{_mode_str(st)})  Uid: ({uid:>5}/{st['owner']:>8})   Gid: ({gid:>5}/{st['group']:>8})\n"
            f"Access: {ts(st['atime'])}\n"
            f"Modify: {ts(st['mtime'])}\n"
            f"Change: {ts(st['ctime'])}\n"
            f" Birth: -\n"
        )
    if out:
        yield "".join(out)
    return code


@command("tree")
def cmd_tree(ctx, args):
    opts, pos = parse_opts("tree", args, flags="adpfsh", withval="L")
    max_depth = int(opts["L"]) if "L" in opts and str(opts["L"]).isdigit() else 8
    show_all = bool(opts.get("a"))
    dirs_only = bool(opts.get("d"))
    use_color = not ctx.piped
    targets = pos or ["."]
    dir_count = 0
    file_count = 0
    lines: list[str] = []

    def walk(vp: str, prefix: str, depth: int):
        nonlocal dir_count, file_count
        if depth > max_depth:
            return
        try:
            names = ctx.vfs.listdir(vp)
        except VFSError:
            return
        items = []
        for n in names:
            if n.startswith(".") and not show_all:
                continue
            sub = posixpath.join(vp, n)
            isdir = ctx.vfs.isdir(sub)
            if dirs_only and not isdir:
                continue
            items.append((n, sub, isdir))
        for idx, (n, sub, isdir) in enumerate(items):
            last = idx == len(items) - 1
            branch = "└── " if last else "├── "
            st = ctx.vfs.stat(sub)
            label = _color_entry(n, st, False, use_color)
            if opts.get("h") or opts.get("s"):
                sz = human(st["size"]) if opts.get("h") else str(st["size"])
                label = f"[{sz:>6}]  {label}"
            lines.append(prefix + branch + label)
            if isdir and not ctx.vfs.islink(sub) and sub not in ("/dev", "/proc"):
                dir_count += 1
                walk(sub, prefix + ("    " if last else "│   "), depth + 1)
            elif isdir:
                dir_count += 1
            else:
                file_count += 1

    for t in targets:
        vp = ctx.abspath(t)
        if not ctx.vfs.exists(vp):
            lines.append(f"{t}  [error opening dir]")
            continue
        lines.append(f"{C.BBLUE}{t}{C.R}" if use_color else t)
        if ctx.vfs.isdir(vp):
            walk(vp, "", 1)
    d_word = "directory" if dir_count == 1 else "directories"
    f_word = "file" if file_count == 1 else "files"
    summary = f"\n{dir_count} {d_word}" + ("" if dirs_only else f", {file_count} {f_word}") + "\n"
    return "\n".join(lines) + "\n" + summary


@command("find")
def cmd_find(ctx, args):
    roots = []
    i = 0
    while i < len(args) and not args[i].startswith("-") and args[i] not in ("!", "("):
        roots.append(args[i])
        i += 1
    if not roots:
        roots = ["."]

    name_pat = None
    iname_pat = None
    want_type = None
    maxdepth = 999
    mindepth = 0
    size_rule = None
    want_empty = False
    delete_hits = False
    negate_next = False
    negate_name = False

    while i < len(args):
        tok = args[i]
        if tok == "!":
            negate_next = True
            i += 1
            continue
        if tok in ("-name", "-iname") and i + 1 < len(args):
            if tok == "-name":
                name_pat = args[i + 1]
            else:
                iname_pat = args[i + 1].lower()
            negate_name = negate_next
            negate_next = False
            i += 2
            continue
        if tok == "-type" and i + 1 < len(args):
            want_type = args[i + 1]
            i += 2
            continue
        if tok == "-maxdepth" and i + 1 < len(args):
            maxdepth = int(args[i + 1])
            i += 2
            continue
        if tok == "-mindepth" and i + 1 < len(args):
            mindepth = int(args[i + 1])
            i += 2
            continue
        if tok == "-size" and i + 1 < len(args):
            size_rule = args[i + 1]
            i += 2
            continue
        if tok == "-empty":
            want_empty = True
            i += 1
            continue
        if tok == "-delete":
            delete_hits = True
            i += 1
            continue
        i += 1

    def check_size(sz: int) -> bool:
        if not size_rule:
            return True
        s = size_rule
        sign = 0
        if s[0] in "+-":
            sign = 1 if s[0] == "+" else -1
            s = s[1:]
        mult = {"c": 1, "b": 512, "k": 1024, "M": 1024**2, "G": 1024**3}.get(s[-1], 512)
        num = int(s[:-1]) if not s[-1].isdigit() else int(s)
        lim = num * mult
        return sz > lim if sign > 0 else (sz < lim if sign < 0 else sz == lim)

    results = []

    def visit(disp: str, vp: str, depth: int):
        if depth > maxdepth:
            return
        try:
            st = ctx.vfs.stat(vp)
        except VFSError:
            return
        isdir = st["isdir"]
        ok = depth >= mindepth
        if ok and want_type:
            ok = (want_type == "d" and isdir) or (want_type == "f" and not isdir and not st["islink"]) or (want_type == "l" and st["islink"])
        base = posixpath.basename(vp) or "/"
        if ok and name_pat is not None:
            m = fnmatch.fnmatchcase(base, name_pat)
            ok = (not m) if negate_name else m
        if ok and iname_pat is not None:
            m = fnmatch.fnmatchcase(base.lower(), iname_pat)
            ok = (not m) if negate_name else m
        if ok and want_empty:
            ok = (len(ctx.vfs.listdir(vp)) == 0) if isdir else (st["size"] == 0)
        if ok and not check_size(st["size"]):
            ok = False
        if ok:
            results.append((disp, vp))
        if isdir and depth < maxdepth and not st["islink"] and vp not in ("/dev", "/proc"):
            try:
                if not ctx.vfs.can(vp, ctx.sh.user, ctx.sh.groups(), "r"):
                    return
                for n in ctx.vfs.listdir(vp):
                    sub_disp = (disp.rstrip("/") + "/" + n) if disp != "/" else ("/" + n)
                    visit(sub_disp, posixpath.join(vp, n), depth + 1)
            except VFSError:
                pass

    code = 0
    for r in roots:
        vp = ctx.abspath(r)
        if not ctx.vfs.exists(vp):
            yield Err(f"find: '{r}': No such file or directory\n")
            code = 1
            continue
        visit(r, vp, 0)
    if delete_hits:
        for _, vp in reversed(results):
            if vp not in PROTECTED_DIRS:
                try:
                    ctx.vfs.rmtree(vp)
                except VFSError:
                    pass
        return code
    if results:
        yield "\n".join(d for d, _ in results) + "\n"
    return code


@command("locate")
def cmd_locate(ctx, args):
    opts, pos = parse_opts("locate", args, flags="ic")
    if not pos:
        ctx.err("no pattern to search for specified")
    pat = pos[0].lower() if opts.get("i") else pos[0]
    hits = []
    for d, dirs, files in ctx.vfs.walk("/"):
        for n in dirs + files:
            full = posixpath.join(d, n)
            hay = full.lower() if opts.get("i") else full
            if pat in hay:
                hits.append(full)
    if opts.get("c"):
        return f"{len(hits)}\n"
    return ("\n".join(sorted(hits)) + "\n") if hits else (1 if not hits else 0)


def _apply_symbolic_mode(cur: int, spec: str) -> int:
    mode = cur
    for clause in spec.split(","):
        m = re.fullmatch(r"([ugoa]*)([+\-=])([rwxXst]*)", clause)
        if not m:
            raise ValueError(spec)
        who, op, perms = m.groups()
        who = who or "a"
        bits = 0
        if "r" in perms:
            bits |= 4
        if "w" in perms:
            bits |= 2
        if "x" in perms or ("X" in perms and (cur & 0o111)):
            bits |= 1
        mask = 0
        val = 0
        for w, sh in (("u", 6), ("g", 3), ("o", 0)):
            if w in who or "a" in who:
                mask |= 7 << sh
                val |= bits << sh
        if op == "+":
            mode |= val
            if "s" in perms and ("u" in who or "a" in who):
                mode |= 0o4000
            if "s" in perms and ("g" in who or "a" in who):
                mode |= 0o2000
            if "t" in perms:
                mode |= 0o1000
        elif op == "-":
            mode &= ~val
        elif op == "=":
            mode = (mode & ~mask) | val
    return mode


@command("chmod")
def cmd_chmod(ctx, args):
    # chmod accepts symbolic modes starting with '-' like -x; peel flags manually
    rec = False
    verbose = False
    rest = []
    mode_spec = None
    for a in args:
        if mode_spec is None and a in ("-R", "--recursive"):
            rec = True
        elif mode_spec is None and a in ("-v", "--verbose"):
            verbose = True
        elif mode_spec is None:
            mode_spec = a
        else:
            rest.append(a)
    if not mode_spec or not rest:
        ctx.err("missing operand")

    def targets_of(vp: str):
        yield vp
        if rec and ctx.vfs.isdir(vp):
            for d, dirs, files in ctx.vfs.walk(vp):
                for n in dirs + files:
                    yield posixpath.join(d, n)

    code = 0
    for f in rest:
        vp = ctx.abspath(f)
        if not ctx.vfs.exists(vp):
            yield Err(f"chmod: cannot access '{f}': No such file or directory\n")
            code = 1
            continue
        owner, _ = ctx.vfs.get_owner(vp)
        if not ctx.sh.is_root and owner != ctx.sh.user:
            yield Err(f"chmod: changing permissions of '{f}': Operation not permitted\n")
            code = 1
            continue
        for item in targets_of(vp):
            cur = ctx.vfs.get_mode(item)
            try:
                new_mode = int(mode_spec, 8) if re.fullmatch(r"[0-7]{3,4}", mode_spec) else _apply_symbolic_mode(cur, mode_spec)
            except ValueError:
                ctx.err(f"invalid mode: '{mode_spec}'")
            ctx.vfs.set_mode(item, new_mode)
            if verbose:
                yield f"mode of '{item}' changed from {cur:04o} to {new_mode:04o}\n"
    return code


@command("chown")
def cmd_chown(ctx, args):
    opts, pos = parse_opts("chown", args, flags="Rv", longmap={"--recursive": "R", "--verbose": "v"})
    if len(pos) < 2:
        ctx.err("missing operand")
    spec, files = pos[0], pos[1:]
    owner, sep, group = spec.partition(":")
    if not sep and "." in spec:
        owner, sep, group = spec.partition(".")
    users = ctx.sys.users()
    if owner and owner not in users:
        ctx.err(f"invalid user: '{owner}'")
    if group and group not in ctx.sys.groups_db() and group not in users:
        ctx.err(f"invalid group: '{group}'")
    if not ctx.sh.is_root:
        ctx.err(f"changing ownership of '{files[0]}': Operation not permitted")
    for f in files:
        vp = ctx.abspath(f)
        if not ctx.vfs.exists(vp):
            ctx.err(f"cannot access '{f}': No such file or directory")
        ctx.vfs.set_owner(vp, owner or None, group or (owner if sep and not group else None))
        if opts.get("R") and ctx.vfs.isdir(vp):
            for d, dirs, fls in ctx.vfs.walk(vp):
                for n in dirs + fls:
                    ctx.vfs.set_owner(posixpath.join(d, n), owner or None, group or None)
    return 0


@command("chgrp")
def cmd_chgrp(ctx, args):
    opts, pos = parse_opts("chgrp", args, flags="Rv")
    if len(pos) < 2:
        ctx.err("missing operand")
    group, files = pos[0], pos[1:]
    if group not in ctx.sys.groups_db() and group not in ctx.sys.users():
        ctx.err(f"invalid group: '{group}'")
    if not ctx.sh.is_root and group not in ctx.sh.groups():
        ctx.err(f"changing group of '{files[0]}': Operation not permitted")
    for f in files:
        vp = ctx.abspath(f)
        if not ctx.vfs.exists(vp):
            ctx.err(f"cannot access '{f}': No such file or directory")
        ctx.vfs.set_owner(vp, None, group)
    return 0


@command("mktemp")
def cmd_mktemp(ctx, args):
    opts, pos = parse_opts("mktemp", args, flags="du")
    import secrets
    name = f"/tmp/tmp.{secrets.token_urlsafe(7)[:10]}"
    if not opts.get("u"):
        if opts.get("d"):
            ctx.vfs.mkdir(name, parents=True)
        else:
            ctx.vfs.touch(name)
    return name + "\n"


@command("dd")
def cmd_dd(ctx, args):
    kv = {}
    for a in args:
        k, _, v = a.partition("=")
        kv[k] = v
    of_path = kv.get("of", "")
    if of_path.startswith("/dev/") and of_path not in ("/dev/null", "/dev/stdout", "/dev/stderr"):
        ctx.err(
            f"{C.BRED}[SHARKOS KERNEL GUARD]{C.R} raw write to block device '{of_path}' is blocked by SharkOS sandbox."
        )
    if_path = kv.get("if")
    bs = int(re.sub(r"\D.*$", "", kv.get("bs", "512")) or "512")
    count = int(kv.get("count", "1"))
    data = b"\x00" * min(bs * count, 65536)
    if if_path:
        ivp = ctx.abspath(if_path)
        if ivp == "/dev/urandom" or ivp == "/dev/random":
            import os
            data = os.urandom(min(bs * count, 65536))
        elif ivp != "/dev/zero":
            data = ctx.vfs.read_bytes(ivp)[:min(bs * count, 262144)]
    if of_path and of_path != "/dev/null":
        ovp = ctx.abspath(of_path)
        ctx.sh.need_write_file("dd", ovp, of_path)
        ctx.vfs.write_bytes(ovp, data)
    yield Err(f"{count}+0 records in\n{count}+0 records out\n{len(data)} bytes copied, 0.0021 s, {human(len(data)/0.0021)}B/s\n")
    return 0


@command("mkfs", "mkfs.ext4", "mkfs.ext3", "mkfs.vfat", "mkfs.ntfs", "mkfs.xfs")
def cmd_mkfs(ctx, args):
    ctx.err(
        f"{C.BRED}[SHARKOS KERNEL GUARD]{C.R} formatting filesystems ({ctx.name}) is blocked inside SharkOS sandbox."
    )
