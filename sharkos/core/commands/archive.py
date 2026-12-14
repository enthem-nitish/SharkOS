"""Real archive & compression commands inside sharkfs: tar, gzip, gunzip, zip, unzip, bzip2, xz."""
from __future__ import annotations

import bz2
import gzip as pygzip
import io
import lzma
import posixpath
import tarfile
import zipfile

from ..shell import Err, CmdError, command, parse_opts
from ..vfs import VFSError


@command("tar")
def cmd_tar(ctx, args):
    # GNU tar supports bundled letters without leading '-', e.g. `tar czvf a.tar.gz dir`
    if args and not args[0].startswith("-") and set(args[0]) <= set("cxtzjvfpC"):
        args = ["-" + args[0]] + args[1:]
    opts, pos = parse_opts(
        "tar", args, flags="cxtzjvp", withval="fC",
        longmap={"--create": "c", "--extract": "x", "--list": "t", "--gzip": "z", "--bzip2": "j", "--xz": "J", "--verbose": "v", "--file": "f="},
        allow_unknown=True,
    )
    arch = opts.get("f")
    if not arch and pos:
        arch, pos = pos[0], pos[1:]
    if not arch:
        ctx.err("Refusing to read/write archive contents from terminal (missing -f option?)", 2)
    arch_vp = ctx.abspath(str(arch))
    verbose = bool(opts.get("v"))
    chdir_vp = ctx.abspath(str(opts["C"])) if "C" in opts else ctx.sh.cwd

    comp = ""
    if opts.get("z") or str(arch).endswith((".tar.gz", ".tgz")):
        comp = "gz"
    elif opts.get("j") or str(arch).endswith((".tar.bz2", ".tbz2")):
        comp = "bz2"
    elif opts.get("J") or str(arch).endswith((".tar.xz", ".txz")):
        comp = "xz"

    if opts.get("c"):
        if not pos:
            ctx.err("Cowardly refusing to create an empty archive", 2)
        ctx.sh.need_write_file("tar", arch_vp, str(arch))
        buf = io.BytesIO()
        listed = []
        with tarfile.open(fileobj=buf, mode=f"w:{comp}" if comp else "w") as tf:
            for item in pos:
                ivp = ctx.vfs.normpath(item, chdir_vp, ctx.sh.home)
                if not ctx.vfs.exists(ivp):
                    ctx.err(f"{item}: Cannot stat: No such file or directory", 2)
                arc_root = item.lstrip("/") or posixpath.basename(ivp)

                def add_entry(vp_e: str, arc_e: str):
                    st = ctx.vfs.stat(vp_e)
                    ti = tarfile.TarInfo(name=arc_e + ("/" if st["isdir"] and not arc_e.endswith("/") else ""))
                    ti.mtime = int(st["mtime"])
                    ti.mode = st["mode"] & 0o777
                    ti.uname = st["owner"]
                    ti.gname = st["group"]
                    if st["isdir"]:
                        ti.type = tarfile.DIRTYPE
                        ti.size = 0
                        tf.addfile(ti)
                        listed.append(ti.name)
                        for child in ctx.vfs.listdir(vp_e):
                            add_entry(posixpath.join(vp_e, child), posixpath.join(arc_e, child))
                    else:
                        raw = ctx.vfs.read_bytes(vp_e)
                        ti.size = len(raw)
                        tf.addfile(ti, io.BytesIO(raw))
                        listed.append(arc_e)

                add_entry(ivp, arc_root.rstrip("/"))
        ctx.vfs.write_bytes(arch_vp, buf.getvalue())
        return ("\n".join(listed) + "\n") if verbose and listed else 0

    if not ctx.vfs.exists(arch_vp):
        ctx.err(f"{arch}: Cannot open: No such file or directory", 2)
    raw_arch = ctx.vfs.read_bytes(arch_vp)

    if opts.get("t"):
        with tarfile.open(fileobj=io.BytesIO(raw_arch), mode="r:*") as tf:
            names = [m.name + ("/" if m.isdir() and not m.name.endswith("/") else "") for m in tf.getmembers()]
        return ("\n".join(names) + "\n") if names else ""

    if opts.get("x"):
        out = []
        with tarfile.open(fileobj=io.BytesIO(raw_arch), mode="r:*") as tf:
            for m in tf.getmembers():
                rel = posixpath.normpath(m.name).lstrip("/")
                if not rel or rel.startswith(".."):
                    continue
                dest = posixpath.join(chdir_vp, rel)
                if m.isdir():
                    ctx.vfs.mkdir(dest, parents=True)
                elif m.isfile():
                    ctx.vfs.mkdir(posixpath.dirname(dest), parents=True)
                    fobj = tf.extractfile(m)
                    ctx.vfs.write_bytes(dest, fobj.read() if fobj else b"")
                    ctx.vfs.set_mode(dest, m.mode or 0o644)
                if verbose:
                    out.append(m.name)
        return ("\n".join(out) + "\n") if out else 0

    ctx.err("You must specify one of the '-Acdtrux' options", 2)


def _stream_codec(ctx, args, ext: str, compress_fn, decompress_fn, force_decompress: bool = False):
    opts, pos = parse_opts(ctx.name, args, flags="dkcfv19", longmap={"--decompress": "d", "--keep": "k", "--stdout": "c", "--force": "f"})
    decomp = force_decompress or bool(opts.get("d"))
    keep = bool(opts.get("k") or opts.get("c"))
    if not pos:
        raw = (ctx.stdin or "").encode("latin-1")
        res = decompress_fn(raw) if decomp else compress_fn(raw)
        return res.decode("latin-1")
    code = 0
    for f in pos:
        vp = ctx.abspath(f)
        if not ctx.vfs.exists(vp):
            yield Err(f"{ctx.name}: {f}: No such file or directory\n")
            code = 1
            continue
        if ctx.vfs.isdir(vp):
            yield Err(f"{ctx.name}: {f}: Is a directory -- ignored\n")
            code = 1
            continue
        raw = ctx.vfs.read_bytes(vp)
        try:
            if decomp:
                if not vp.endswith(ext) and not opts.get("c"):
                    yield Err(f"{ctx.name}: {f}: unknown suffix -- ignored\n")
                    code = 1
                    continue
                out_data = decompress_fn(raw)
                out_vp = vp[:-len(ext)] if vp.endswith(ext) else vp + ".out"
            else:
                out_data = compress_fn(raw)
                out_vp = vp + ext
        except Exception as e:
            yield Err(f"{ctx.name}: {f}: not in valid compressed format ({e})\n")
            code = 1
            continue
        if opts.get("c"):
            yield out_data.decode("utf-8", errors="replace")
        else:
            ctx.sh.need_write_file(ctx.name, out_vp, out_vp)
            ctx.vfs.write_bytes(out_vp, out_data)
            if not keep:
                ctx.vfs.remove(vp)
    return code


@command("gzip")
def cmd_gzip(ctx, args):
    return (yield from _stream_codec(ctx, args, ".gz", pygzip.compress, pygzip.decompress))


@command("gunzip")
def cmd_gunzip(ctx, args):
    return (yield from _stream_codec(ctx, args, ".gz", pygzip.compress, pygzip.decompress, force_decompress=True))


@command("zcat")
def cmd_zcat(ctx, args):
    return (yield from _stream_codec(ctx, ["-c"] + list(args), ".gz", pygzip.compress, pygzip.decompress, force_decompress=True))


@command("bzip2")
def cmd_bzip2(ctx, args):
    return (yield from _stream_codec(ctx, args, ".bz2", bz2.compress, bz2.decompress))


@command("bunzip2")
def cmd_bunzip2(ctx, args):
    return (yield from _stream_codec(ctx, args, ".bz2", bz2.compress, bz2.decompress, force_decompress=True))


@command("xz")
def cmd_xz(ctx, args):
    return (yield from _stream_codec(ctx, args, ".xz", lzma.compress, lzma.decompress))


@command("unxz")
def cmd_unxz(ctx, args):
    return (yield from _stream_codec(ctx, args, ".xz", lzma.compress, lzma.decompress, force_decompress=True))


@command("zip")
def cmd_zip(ctx, args):
    opts, pos = parse_opts("zip", args, flags="rq9")
    if len(pos) < 2:
        ctx.err("zip error: Nothing to do! (usage: zip [-r] archive.zip file ...)", 12)
    zname = pos[0] if pos[0].endswith(".zip") else pos[0] + ".zip"
    zvp = ctx.abspath(zname)
    ctx.sh.need_write_file("zip", zvp, zname)
    buf = io.BytesIO(ctx.vfs.read_bytes(zvp)) if ctx.vfs.exists(zvp) else io.BytesIO()
    lines = []
    with zipfile.ZipFile(buf, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in pos[1:]:
            ivp = ctx.abspath(item)
            if not ctx.vfs.exists(ivp):
                lines.append(f"\tzip warning: name not matched: {item}")
                continue
            if ctx.vfs.isdir(ivp):
                if opts.get("r"):
                    for d, _, fls in ctx.vfs.walk(ivp):
                        rel_d = item.rstrip("/") + d[len(ivp):]
                        for fn in fls:
                            fvp = posixpath.join(d, fn)
                            arc = posixpath.join(rel_d, fn).lstrip("/")
                            zf.writestr(arc, ctx.vfs.read_bytes(fvp))
                            lines.append(f"  adding: {arc} (deflated)")
                else:
                    zf.writestr(item.rstrip("/") + "/", b"")
                    lines.append(f"  adding: {item.rstrip('/')}/ (stored 0%)")
            else:
                arc = item.lstrip("/")
                zf.writestr(arc, ctx.vfs.read_bytes(ivp))
                lines.append(f"  adding: {arc} (deflated)")
    ctx.vfs.write_bytes(zvp, buf.getvalue())
    return ("" if opts.get("q") else "\n".join(lines) + "\n")


@command("unzip")
def cmd_unzip(ctx, args):
    opts, pos = parse_opts("unzip", args, flags="lqo", withval="d")
    if not pos:
        ctx.err("Usage: unzip [-l] [-d dir] file.zip", 10)
    zname = pos[0] if ctx.vfs.exists(ctx.abspath(pos[0])) else pos[0] + ".zip"
    zvp = ctx.abspath(zname)
    if not ctx.vfs.exists(zvp):
        ctx.err(f"cannot find or open {pos[0]}", 9)
    raw = ctx.vfs.read_bytes(zvp)
    dest_dir = ctx.abspath(str(opts["d"])) if "d" in opts else ctx.sh.cwd
    ctx.vfs.mkdir(dest_dir, parents=True)
    lines = [f"Archive:  {zname}"]
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        if opts.get("l"):
            lines.append("  Length      Date    Time    Name\n---------  ---------- -----   ----")
            tot = 0
            for info in zf.infolist():
                dt = f"{info.date_time[0]:04d}-{info.date_time[1]:02d}-{info.date_time[2]:02d} {info.date_time[3]:02d}:{info.date_time[4]:02d}"
                lines.append(f"{info.file_size:9d}  {dt}   {info.filename}")
                tot += info.file_size
            lines.append(f"---------                     -------\n{tot:9d}                     {len(zf.infolist())} files")
            return "\n".join(lines) + "\n"
        for info in zf.infolist():
            rel = posixpath.normpath(info.filename).lstrip("/")
            if not rel or rel.startswith(".."):
                continue
            target = posixpath.join(dest_dir, rel)
            if info.is_dir() or info.filename.endswith("/"):
                ctx.vfs.mkdir(target, parents=True)
                lines.append(f"   creating: {rel}/")
            else:
                ctx.vfs.mkdir(posixpath.dirname(target), parents=True)
                ctx.vfs.write_bytes(target, zf.read(info.filename))
                lines.append(f"  inflating: {rel}")
    return ("" if opts.get("q") else "\n".join(lines) + "\n")
