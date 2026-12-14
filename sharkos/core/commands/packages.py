"""Debian / Kali package management: apt, apt-get, apt-cache, dpkg."""
from __future__ import annotations

import time

from ..shell import C, Err, CmdError, command, parse_opts, human
from ..system import REPO
from ..vfs import VFSError


@command("apt", "apt-get", "apt-cache")
def cmd_apt(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="yqf", allow_unknown=True)
    if not pos:
        return (
            "apt 2.9.8 (amd64)\n"
            "Usage: apt [options] command\n\n"
            "Most used commands:\n"
            "  list - list packages based on package names\n"
            "  search - search in package descriptions\n"
            "  show - show package details\n"
            "  install - install packages\n"
            "  remove - remove packages\n"
            "  purge - remove packages and config files\n"
            "  autoremove - Remove automatically all unused packages\n"
            "  update - update list of available packages\n"
            "  upgrade - upgrade the system by installing/upgrading packages\n"
            "  full-upgrade - upgrade the system by removing/installing/upgrading packages\n"
        )

    sub = pos[0]
    pkgs = pos[1:]
    need_root = {"update", "upgrade", "full-upgrade", "dist-upgrade", "install", "remove", "purge", "autoremove"}
    if sub in need_root and not ctx.sh.is_root:
        yield Err(
            "E: Could not open lock file /var/lib/dpkg/lock-frontend - open (13: Permission denied)\n"
            "E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), are you root?\n"
        )
        return 100

    if sub == "update":
        mirrors = [
            "Get:1 http://http.sharkos.org/sharkos sharkos-rolling InRelease [41.5 kB]",
            "Get:2 http://http.sharkos.org/sharkos sharkos-rolling/main amd64 Packages [19.8 MB]",
            "Get:3 http://http.sharkos.org/sharkos sharkos-rolling/contrib amd64 Packages [118 kB]",
            "Get:4 http://http.sharkos.org/sharkos sharkos-rolling/non-free amd64 Packages [224 kB]",
        ]
        for ln in mirrors:
            yield ln + "\n"
            if not ctx.piped:
                yield 120
        ctx.sys.last_apt_update = time.time()
        yield (
            "Fetched 20.2 MB in 1s (34.1 MB/s)\n"
            "Reading package lists... Done\n"
            f"Building dependency tree... Done\n"
            f"Reading state information... Done\n"
            f"{C.BGREEN}All packages are up to date.{C.R}\n"
        )
        return 0

    if sub in ("upgrade", "full-upgrade", "dist-upgrade"):
        yield "Reading package lists... Done\nBuilding dependency tree... Done\nReading state information... Done\nCalculating upgrade... Done\n"
        yield "0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.\n"
        return 0

    if sub == "autoremove":
        yield "Reading package lists... Done\nBuilding dependency tree... Done\nReading state information... Done\n"
        yield "0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.\n"
        return 0

    if sub == "install":
        if not pkgs:
            ctx.err("You must specify at least one package to install", 100)
        yield "Reading package lists... Done\nBuilding dependency tree... Done\nReading state information... Done\n"
        to_install = []
        for p in pkgs:
            if p not in REPO:
                yield Err(f"E: Unable to locate package {p}\n")
                return 100
            if ctx.sys.is_installed(p):
                yield f"{p} is already the newest version ({ctx.sys.installed[p]}).\n"
            else:
                to_install.append(p)
        if not to_install:
            yield "0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.\n"
            return 0
        total_kb = sum(REPO[p][1] for p in to_install)
        yield f"The following NEW packages will be installed:\n  {' '.join(to_install)}\n"
        yield f"0 upgraded, {len(to_install)} newly installed, 0 to remove and 0 not upgraded.\n"
        yield f"Need to get {human(total_kb * 1024)}B of archives.\n"
        for idx, p in enumerate(to_install, 1):
            ver, kb, *_ = REPO[p]
            yield f"Get:{idx} http://http.sharkos.org/sharkos sharkos-rolling/main amd64 {p} amd64 {ver} [{human(kb * 1024)}B]\n"
            if not ctx.piped:
                yield 110
        for p in to_install:
            ver, _, _, _, cmds = REPO[p]
            yield f"Selecting previously unselected package {p}.\nUnpacking {p} ({ver}) ...\nSetting up {p} ({ver}) ...\n"
            ctx.sys.installed[p] = ver
            for c in cmds:
                try:
                    ctx.vfs.write_text(f"/usr/bin/{c}", f"\x7fELF\x02\x01\x01\x00SharkOS binary {c}\n")
                except VFSError:
                    pass
            if not ctx.piped:
                yield 90
        ctx.sys.save_packages()
        yield "Processing triggers for man-db (2.13.0-1) ...\n"
        return 0

    if sub in ("remove", "purge"):
        if not pkgs:
            ctx.err(f"You must specify at least one package to {sub}", 100)
        essential = {"bash", "coreutils", "sudo", "util-linux"}
        removed = []
        for p in pkgs:
            if p in essential:
                yield Err(f"E: Refusing to remove essential system package '{p}'!\n")
                return 100
            if not ctx.sys.is_installed(p):
                yield f"Package '{p}' is not installed, so not removed\n"
            else:
                removed.append(p)
        for p in removed:
            ver = ctx.sys.installed.pop(p)
            verb = "Purging configuration files for" if sub == "purge" else "Removing"
            yield f"Removing {p} ({ver}) ...\n"
            if sub == "purge":
                yield f"{verb} {p} ({ver}) ...\n"
        if removed:
            ctx.sys.save_packages()
        yield f"0 upgraded, 0 newly installed, {len(removed)} to remove and 0 not upgraded.\n"
        return 0

    if sub == "search":
        term = (pkgs[0] if pkgs else "").lower()
        yield "Sorting... Done\nFull Text Search... Done\n"
        out = []
        for name, (ver, _, _, desc, _) in sorted(REPO.items()):
            if not term or term in name.lower() or term in desc.lower():
                inst = " [installed]" if name in ctx.sys.installed else ""
                out.append(f"{C.BGREEN}{name}{C.R}/sharkos-rolling {ver} amd64{inst}\n  {desc}\n")
        return "".join(out)

    if sub == "show":
        if not pkgs:
            ctx.err("No packages found", 100)
        blocks = []
        for p in pkgs:
            if p not in REPO:
                yield Err(f"N: Unable to locate package {p}\nE: No packages found\n")
                return 100
            ver, kb, sec, desc, _ = REPO[p]
            blocks.append(
                f"Package: {p}\n"
                f"Version: {ver}\n"
                f"Priority: optional\n"
                f"Section: {sec}\n"
                f"Maintainer: SharkOS Developers <devel@sharkos.org>\n"
                f"Installed-Size: {kb} kB\n"
                f"APT-Manual-Installed: {'yes' if p in ctx.sys.installed else 'no'}\n"
                f"APT-Sources: http://http.sharkos.org/sharkos sharkos-rolling/main amd64 Packages\n"
                f"Description: {desc}\n"
            )
        return "\n".join(blocks)

    if sub == "list":
        only_inst = "--installed" in args
        yield "Listing... Done\n"
        lines = []
        for name in sorted(ctx.sys.installed if only_inst else REPO):
            ver = REPO[name][0]
            tag = ",now" if name in ctx.sys.installed else ""
            st = " [installed]" if name in ctx.sys.installed else ""
            lines.append(f"{C.BGREEN}{name}{C.R}/sharkos-rolling{tag} {ver} amd64{st}")
        return "\n".join(lines) + "\n"

    ctx.err(f"Invalid operation {sub}", 100)


@command("dpkg")
def cmd_dpkg(ctx, args):
    opts, pos = parse_opts("dpkg", args, flags="liLrsP", allow_unknown=True)
    if opts.get("l") or not args:
        filt = pos[0] if pos else None
        lines = [
            "Desired=Unknown/Install/Remove/Purge/Hold",
            "| Status=Not/Inst/Conf-files/Unpacked/halF-conf/Half-inst/trig-aWait/Trig-pend",
            "|/ Err?=(none)/Reinst-required (Status,Err: uppercase=bad)",
            "||/ Name                    Version                        Architecture Description",
            "+++-=======================-==============================-============-=========================================================",
        ]
        for name in sorted(ctx.sys.installed):
            if filt and filt not in name:
                continue
            ver, _, _, desc, _ = REPO[name]
            lines.append(f"ii  {name:<23} {ver:<30} amd64        {desc}")
        return "\n".join(lines) + "\n"

    if opts.get("i"):
        if not ctx.sh.is_root:
            ctx.err("requested operation requires superuser privilege", 2)
        if not pos:
            ctx.err("--install needs at least one package archive file argument", 2)
        deb = pos[0]
        vp = ctx.abspath(deb)
        if not ctx.vfs.exists(vp):
            ctx.err(f"error processing archive {deb} (--install):\n cannot access archive: No such file or directory", 2)
        pkg_name = deb.rsplit("/", 1)[-1].split("_")[0].removesuffix(".deb")
        ver = REPO.get(pkg_name, ("1.0.0-1",))[0]
        ctx.sys.installed[pkg_name] = ver
        ctx.sys.save_packages()
        return (
            f"Selecting previously unselected package {pkg_name}.\n"
            f"(Reading database ... {len(ctx.sys.installed) * 412} files and directories currently installed.)\n"
            f"Preparing to unpack {deb} ...\n"
            f"Unpacking {pkg_name} ({ver}) ...\n"
            f"Setting up {pkg_name} ({ver}) ...\n"
        )
    ctx.err("need an action option (-l, -i)", 2)
