"""Users, permissions, processes, storage, hardware, systemd, and logs."""
from __future__ import annotations

import calendar
import datetime
import platform
import posixpath
import random
import re
import time

import psutil

from ..shell import C, Err, Prompt, Action, CmdError, command, parse_opts, human
from ..system import KERNEL, KERNEL_FULL, OS_NAME, OS_VERSION, _hash_pw
from ..vfs import VFSError


# ============================================================ user & auth
@command("whoami")
def cmd_whoami(ctx, args):
    return ctx.sh.user + "\n"


@command("id")
def cmd_id(ctx, args):
    opts, pos = parse_opts("id", args, flags="ugnG")
    target = pos[0] if pos else ctx.sh.user
    users = ctx.sys.users()
    if target not in users:
        ctx.err(f"'{target}': no such user")
    info = users[target]
    uid, gid = info["uid"], info["gid"]
    grps = ctx.sys.user_groups(target)
    gdb = ctx.sys.groups_db()
    if opts.get("u"):
        return (target if opts.get("n") else str(uid)) + "\n"
    if opts.get("g"):
        return (grps[0] if opts.get("n") else str(gid)) + "\n"
    if opts.get("G"):
        if opts.get("n"):
            return " ".join(grps) + "\n"
        return " ".join(str(gdb.get(g, {}).get("gid", gid)) for g in grps) + "\n"
    g_str = ",".join(f"{gdb.get(g, {}).get('gid', gid)}({g})" for g in grps)
    return f"uid={uid}({target}) gid={gid}({grps[0]}) groups={g_str}\n"


@command("groups")
def cmd_groups(ctx, args):
    target = args[0] if args else ctx.sh.user
    if target not in ctx.sys.users():
        ctx.err(f"'{target}': no such user")
    grps = " ".join(ctx.sys.user_groups(target))
    return (f"{target} : {grps}\n" if args else f"{grps}\n")


@command("users")
def cmd_users(ctx, args):
    return f"{ctx.sh.user}\n"


@command("who")
def cmd_who(ctx, args):
    opts, _ = parse_opts("who", args, flags="abHqu")
    bt = time.strftime("%Y-%m-%d %H:%M", time.localtime(ctx.sys.boot_time))
    lines = []
    if opts.get("H"):
        lines.append("NAME     LINE         TIME             COMMENT")
    if opts.get("b") or opts.get("a"):
        lines.append(f"         system boot  {bt}")
    lines.append(f"shark    :0           {bt} (:0)")
    lines.append(f"{ctx.sh.user:<8} {ctx.sh.tty:<12} {bt} (:0)")
    if opts.get("q"):
        return f"shark {ctx.sh.user}\n# users=2\n"
    return "\n".join(lines) + "\n"


@command("w")
def cmd_w(ctx, args):
    now = time.strftime("%H:%M:%S")
    up_sec = int(time.time() - ctx.sys.boot_time)
    up_m = max(1, up_sec // 60)
    up_str = f"{up_m // 60}:{up_m % 60:02d}" if up_m >= 60 else f"{up_m} min"
    load = psutil.cpu_percent() / 100.0 * 2.0
    bt = time.strftime("%H:%M", time.localtime(ctx.sys.boot_time))
    return (
        f" {now} up {up_str},  2 users,  load average: {load:.2f}, {load*0.85:.2f}, {load*0.7:.2f}\n"
        f"USER     TTY      FROM             LOGIN@   IDLE   JCPU   PCPU WHAT\n"
        f"shark    :0       :0               {bt}    ?xdm?   1.42s  0.04s sharkwm --replace\n"
        f"{ctx.sh.user:<8} {ctx.sh.tty:<8} :0               {bt}    0.00s   0.18s  0.01s w\n"
    )


@command("last")
def cmd_last(ctx, args):
    bt = time.strftime("%a %b %e %H:%M", time.localtime(ctx.sys.boot_time))
    return (
        f"{ctx.sh.user:<8} {ctx.sh.tty:<12} :0               {bt}   still logged in\n"
        f"shark    :0           :0               {bt}   still logged in\n"
        f"reboot   system boot  {KERNEL:<16} {bt}   still running\n\n"
        f"wtmp begins Mon Nov  2 09:15:00 2026\n"
    )


def _switch_shell_user(ctx, target: str, login: bool = True):
    info = ctx.sys.users().get(target)
    ctx.sh.user_stack.append({
        "user": ctx.sh.user,
        "cwd": ctx.sh.cwd,
        "env": dict(ctx.sh.env),
        "aliases": dict(ctx.sh.aliases),
    })
    ctx.sh.user = target
    if login and info:
        ctx.sh.cwd = info["home"]
    ctx.sh._init_env()
    ctx.sh._load_rc()
    ctx.sh._load_history()


@command("sudo")
def cmd_sudo(ctx, args):
    opts, pos = parse_opts("sudo", args, flags="isSlkvn", withval="u", stop_at_positional=True)
    if opts.get("k"):
        ctx.sh.sudo_until = 0.0
        return 0
    target_user = str(opts.get("u", "root"))
    if target_user not in ctx.sys.users():
        ctx.err(f"unknown user: {target_user}")
    if not ctx.sh.is_root and "sudo" not in ctx.sh.groups():
        yield Err(f"{ctx.sh.user} is not in the sudoers file. This incident will be reported.\n")
        return 1

    # authenticate unless cached or root (accepts shark OR blank convenience if non-interactive)
    need_auth = not ctx.sh.is_root and time.time() > ctx.sh.sudo_until
    if need_auth and not opts.get("n"):
        ok = False
        for attempt in range(3):
            pw = yield Prompt(f"[sudo] password for {ctx.sh.user}: ", hidden=True)
            if pw is None:
                return 1
            if ctx.sys.check_password(ctx.sh.user, pw):
                ok = True
                ctx.sh.sudo_until = time.time() + 900
                break
            yield 250
            if attempt < 2:
                yield Err("Sorry, try again.\n")
        if not ok:
            yield Err("sudo: 3 incorrect password attempts\n")
            return 1

    if opts.get("l"):
        return (
            f"Matching Defaults entries for {ctx.sh.user} on {ctx.sys.hostname}:\n"
            f"    env_reset, mail_badpass, secure_path=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n\n"
            f"User {ctx.sh.user} may run the following commands on {ctx.sys.hostname}:\n"
            f"    (ALL : ALL) ALL\n"
        )
    if opts.get("v"):
        return 0
    if opts.get("i") or opts.get("s") or pos[:1] == ["su"] and len(pos) <= 2:
        if pos[:1] == ["su"]:
            target_user = pos[1] if len(pos) == 2 and pos[1] != "-" else "root"
        _switch_shell_user(ctx, target_user, login=bool(opts.get("i") or pos[:1] == ["su"]))
        return 0
    if not pos:
        ctx.err("usage: sudo [-i | -s | -l] [-u user] [command]", 1)

    # Execute command temporarily elevated
    saved_user = ctx.sh.user
    saved_env = dict(ctx.sh.env)
    ctx.sh.user = target_user
    ctx.sh.env["USER"] = target_user
    ctx.sh.env["HOME"] = ctx.sys.users()[target_user]["home"]
    try:
        return (yield from ctx.sh.dispatch(pos, ctx.stdin, ctx.piped))
    finally:
        # keep user if the inner command explicitly switched user (e.g. su)
        if ctx.sh.user == target_user and not ctx.sh.user_stack:
            ctx.sh.user = saved_user
            ctx.sh.env = saved_env
        elif ctx.sh.user == target_user and len(ctx.sh.user_stack) == 0:
            ctx.sh.user = saved_user
            ctx.sh.env = saved_env


@command("su")
def cmd_su(ctx, args):
    login = False
    pos = []
    cmd_str = None
    i = 0
    while i < len(args):
        if args[i] in ("-", "-l", "--login"):
            login = True
        elif args[i] == "-c" and i + 1 < len(args):
            cmd_str = args[i + 1]
            i += 1
        else:
            pos.append(args[i])
        i += 1
    target = pos[0] if pos else "root"
    if target not in ctx.sys.users():
        ctx.err(f"user {target} does not exist or the user entry does not contain all the required fields")
    if not ctx.sh.is_root:
        pw = yield Prompt("Password: ", hidden=True)
        if not ctx.sys.check_password(target, pw or ""):
            yield 350
            yield Err("su: Authentication failure\n")
            return 1
    if cmd_str:
        saved = ctx.sh.user
        ctx.sh.user = target
        try:
            return (yield from ctx.sh.dispatch(["bash", "-c", cmd_str], ctx.stdin, ctx.piped))
        finally:
            ctx.sh.user = saved
    _switch_shell_user(ctx, target, login=login)
    return 0


@command("passwd")
def cmd_passwd(ctx, args):
    _, pos = parse_opts("passwd", args, flags="dlSu")
    target = pos[0] if pos else ctx.sh.user
    if target not in ctx.sys.users():
        ctx.err(f"user '{target}' does not exist")
    if target != ctx.sh.user and not ctx.sh.is_root:
        ctx.err("You may not view or modify password information for " + target + ".")
    if not ctx.sh.is_root:
        cur = yield Prompt(f"Current password: ", hidden=True)
        if not ctx.sys.check_password(target, cur or ""):
            yield Err("passwd: Authentication token manipulation error\npasswd: password unchanged\n")
            return 1
    p1 = yield Prompt("New password: ", hidden=True)
    p2 = yield Prompt("Retype new password: ", hidden=True)
    if not p1 or p1 != p2:
        yield Err("Sorry, passwords do not match.\npasswd: password unchanged\n")
        return 1
    ctx.sys.set_password(target, p1)
    return "passwd: password updated successfully\n"


@command("useradd", "adduser")
def cmd_useradd(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="mrU", withval="sGdcu")
    if not ctx.sh.is_root:
        ctx.err("Permission denied.")
    if not pos:
        ctx.err(f"Usage: {ctx.name} [-m] [-s shell] [-G groups] username", 2)
    uname = pos[-1]
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,30}", uname):
        ctx.err(f"invalid user name '{uname}'")
    users = ctx.sys.users()
    if uname in users:
        ctx.err(f"user '{uname}' already exists", 9)
    uid = int(opts["u"]) if "u" in opts else max(u["uid"] for u in users.values() if u["uid"] < 60000) + 1
    home = str(opts.get("d", f"/home/{uname}"))
    shell = str(opts.get("s", "/usr/bin/bash"))
    pw_txt = ctx.vfs.read_text("/etc/passwd")
    ctx.vfs.write_text("/etc/passwd", pw_txt.rstrip("\n") + f"\n{uname}:x:{uid}:{uid}:{opts.get('c', uname)}:{home}:{shell}\n")
    grp_txt = ctx.vfs.read_text("/etc/group")
    ctx.vfs.write_text("/etc/group", grp_txt.rstrip("\n") + f"\n{uname}:x:{uid}:\n")
    ctx.sys.set_password(uname, uname)
    if opts.get("m") or ctx.name == "adduser":
        ctx.vfs.mkdir(home, parents=True)
        ctx.vfs.set_owner(home, uname, uname)
        if ctx.name == "adduser":
            yield f"Adding user `{uname}' ...\nAdding new group `{uname}' ({uid}) ...\nCreating home directory `{home}' ...\n"
    if "G" in opts:
        _append_user_to_groups(ctx, uname, str(opts["G"]).split(","))
    return 0


def _append_user_to_groups(ctx, uname: str, groups_list: list[str]):
    lines = ctx.vfs.read_text("/etc/group").splitlines()
    for i, ln in enumerate(lines):
        p = ln.split(":")
        if len(p) >= 4 and p[0] in groups_list:
            members = [m for m in p[3].split(",") if m]
            if uname not in members:
                members.append(uname)
            p[3] = ",".join(members)
            lines[i] = ":".join(p)
    ctx.vfs.write_text("/etc/group", "\n".join(lines) + "\n")


@command("usermod")
def cmd_usermod(ctx, args):
    opts, pos = parse_opts("usermod", args, flags="aL", withval="Gsdlu")
    if not ctx.sh.is_root:
        ctx.err("Permission denied.")
    if not pos:
        ctx.err("Usage: usermod [-aG group] [-s shell] username", 2)
    uname = pos[-1]
    if uname not in ctx.sys.users():
        ctx.err(f"user '{uname}' does not exist", 6)
    if "G" in opts:
        _append_user_to_groups(ctx, uname, str(opts["G"]).split(","))
    if "s" in opts or "d" in opts:
        lines = ctx.vfs.read_text("/etc/passwd").splitlines()
        for i, ln in enumerate(lines):
            p = ln.split(":")
            if p[0] == uname:
                if "d" in opts:
                    p[5] = str(opts["d"])
                if "s" in opts:
                    p[6] = str(opts["s"])
                lines[i] = ":".join(p)
        ctx.vfs.write_text("/etc/passwd", "\n".join(lines) + "\n")
    return 0


@command("userdel", "deluser")
def cmd_userdel(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="rf")
    if not ctx.sh.is_root:
        ctx.err("Permission denied.")
    if not pos:
        ctx.err(f"Usage: {ctx.name} [-r] username", 2)
    uname = pos[-1]
    if uname in ("root", "shark"):
        ctx.err(f"user '{uname}' is currently logged in / protected", 8)
    users = ctx.sys.users()
    if uname not in users:
        ctx.err(f"user '{uname}' does not exist", 6)
    home = users[uname]["home"]
    for path in ("/etc/passwd", "/etc/shadow", "/etc/group"):
        lines = [l for l in ctx.vfs.read_text(path).splitlines() if not l.startswith(uname + ":")]
        ctx.vfs.write_text(path, "\n".join(lines) + "\n")
    if opts.get("r") and home.startswith("/home/") and ctx.vfs.exists(home):
        ctx.vfs.rmtree(home)
    return 0


@command("groupadd", "groupdel")
def cmd_groupadd(ctx, args):
    if not ctx.sh.is_root:
        ctx.err("Permission denied.")
    if not args:
        ctx.err("missing group name")
    gname = args[-1]
    gdb = ctx.sys.groups_db()
    if ctx.name == "groupadd":
        if gname in gdb:
            ctx.err(f"group '{gname}' already exists")
        gid = max(d["gid"] for d in gdb.values() if d["gid"] < 60000) + 1
        ctx.vfs.write_text("/etc/group", ctx.vfs.read_text("/etc/group").rstrip("\n") + f"\n{gname}:x:{gid}:\n")
    else:
        if gname not in gdb:
            ctx.err(f"group '{gname}' does not exist")
        lines = [l for l in ctx.vfs.read_text("/etc/group").splitlines() if not l.startswith(gname + ":")]
        ctx.vfs.write_text("/etc/group", "\n".join(lines) + "\n")
    return 0


# ============================================================ processes
@command("ps")
def cmd_ps(ctx, args):
    joined = " ".join(args)
    full = any(k in joined for k in ("aux", "-ef", "-e", "-A", "ax"))
    procs = ctx.sys.live_procs()
    if full:
        if "-ef" in joined:
            lines = ["UID          PID    PPID  C STIME TTY          TIME CMD"]
            for p in procs:
                lines.append(f"{p['user']:<10} {p['pid']:>5}       1  0 {p['start']} {p['tty']:<12} 00:00:00 {p['cmd']}")
            return "\n".join(lines) + "\n"
        lines = ["USER         PID %CPU %MEM    VSZ   RSS TTY      STAT START   TIME COMMAND"]
        for p in procs:
            lines.append(
                f"{p['user']:<10} {p['pid']:>5} {p['cpu']:>4.1f} {p['mem']:>4.1f} "
                f"{p['vsz']:>6} {p['rss']:>5} {p['tty']:<8} {p['stat']:<4} {p['start']:<6}  0:00 {p['cmd']}"
            )
        return "\n".join(lines) + "\n"
    lines = ["    PID TTY          TIME CMD"]
    for p in procs:
        if p["tty"] == ctx.sh.tty:
            lines.append(f"{p['pid']:>7} {p['tty']:<12} 00:00:00 {p['cmd'].lstrip('-')}")
    lines.append(f"{ctx.sys.next_pid:>7} {ctx.sh.tty:<12} 00:00:00 ps")
    return "\n".join(lines) + "\n"


def _render_top_snapshot(ctx, fancy: bool = False) -> str:
    cpu = psutil.cpu_percent()
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    procs = sorted(ctx.sys.live_procs(), key=lambda x: x["cpu"], reverse=True)
    up_m = max(1, int(time.time() - ctx.sys.boot_time) // 60)
    now = time.strftime("%H:%M:%S")
    if fancy:
        bar_w = 28
        c_fill = int(bar_w * cpu / 100)
        m_fill = int(bar_w * vm.percent / 100)
        cbar = f"{C.BGREEN}{'|' * c_fill}{C.GRAY}{' ' * (bar_w - c_fill)}{C.R}"
        mbar = f"{C.BCYAN}{'|' * m_fill}{C.GRAY}{' ' * (bar_w - m_fill)}{C.R}"
        hdr = (
            f"  {C.BCYAN}CPU{C.R} [{cbar}{cpu:5.1f}%]   {C.BYELLOW}Tasks:{C.R} {len(procs)}, 24 thr; 1 running\n"
            f"  {C.BCYAN}Mem{C.R} [{mbar}{human(vm.used)}/{human(vm.total)}]   {C.BYELLOW}Load average:{C.R} {cpu/40:.2f} {cpu/50:.2f} {cpu/65:.2f}\n"
            f"  {C.BCYAN}Swp{C.R} [{' ' * bar_w}{human(sw.used)}/{human(sw.total)}]   {C.BYELLOW}Uptime:{C.R} {up_m // 60:02d}:{up_m % 60:02d}:{int(time.time())%60:02d}\n\n"
            f"{C.BGREEN}    PID USER      PRI  NI  VIRT   RES   SHR S  CPU% MEM%   TIME+  Command{C.R}\n"
        )
        rows = [
            f"{p['pid']:>7} {p['user']:<9}  20 {p['nice']:>3} {human(p['vsz']*1024):>5} {human(p['rss']*1024):>5}  9820 {p['stat']} {p['cpu']:>5.1f} {p['mem']:>4.1f}  0:00.{p['pid']%99:02d} {p['cmd']}"
            for p in procs[:16]
        ]
        return hdr + "\n".join(rows) + "\n"
    hdr = (
        f"top - {now} up {up_m} min,  2 users,  load average: {cpu/40:.2f}, {cpu/50:.2f}, {cpu/60:.2f}\n"
        f"Tasks: {len(procs):>3} total,   1 running, {len(procs)-1:>3} sleeping,   0 stopped,   0 zombie\n"
        f"%Cpu(s): {cpu*0.65:4.1f} us, {cpu*0.35:4.1f} sy,  0.0 ni, {max(0.0, 100-cpu):4.1f} id,  0.0 wa,  0.0 hi\n"
        f"MiB Mem : {vm.total/1048576:8.1f} total, {vm.free/1048576:8.1f} free, {vm.used/1048576:8.1f} used, {(vm.total-vm.available)/1048576:8.1f} buff/cache\n"
        f"MiB Swap: {sw.total/1048576:8.1f} total, {sw.free/1048576:8.1f} free, {sw.used/1048576:8.1f} used. {vm.available/1048576:8.1f} avail Mem\n\n"
        f"{C.BWHITE}    PID USER      PR  NI    VIRT    RES    SHR S  %CPU  %MEM     TIME+ COMMAND{C.R}\n"
    )
    rows = [
        f"{p['pid']:>7} {p['user']:<9} 20 {p['nice']:>3} {p['vsz']:>7} {p['rss']:>6}   8400 {p['stat']} {p['cpu']:>5.1f} {p['mem']:>5.1f}   0:00.{p['pid']%99:02d} {p['cmd'].split()[0]}"
        for p in procs[:15]
    ]
    return hdr + "\n".join(rows) + "\n"


@command("top", "htop")
def cmd_top(ctx, args):
    opts, _ = parse_opts(ctx.name, args, flags="b", withval="nd", allow_unknown=True)
    fancy = ctx.name == "htop"
    if ctx.piped or opts.get("b"):
        return _render_top_snapshot(ctx, fancy=fancy)
    yield _render_top_snapshot(ctx, fancy=fancy)
    if fancy and not ctx.piped:
        yield f"{C.GRAY}F1Help  F2Setup  F3Search  F9Kill  F10Quit   (Tip: open System Monitor app for live graphs){C.R}\n"
    return 0


SIGNALS = {
    "HUP": 1, "INT": 2, "QUIT": 3, "ILL": 4, "TRAP": 5, "ABRT": 6, "BUS": 7, "FPE": 8,
    "KILL": 9, "USR1": 10, "SEGV": 11, "USR2": 12, "PIPE": 13, "ALRM": 14, "TERM": 15,
    "CONT": 18, "STOP": 19, "TSTP": 20,
}


@command("kill")
def cmd_kill(ctx, args):
    if not args:
        ctx.err("kill: usage: kill [-s sigspec | -n signum | -sigspec] pid | jobspec ... or kill -l [sigspec]", 2)
    if args[0] == "-l":
        return " 1) SIGHUP\t 2) SIGINT\t 3) SIGQUIT\t 9) SIGKILL\t15) SIGTERM\t18) SIGCONT\t19) SIGSTOP\n"
    sig = 15
    targets = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-s", "-n") and i + 1 < len(args):
            sp = args[i + 1].upper().removeprefix("SIG")
            sig = int(sp) if sp.isdigit() else SIGNALS.get(sp, 15)
            i += 2
            continue
        if a.startswith("-") and len(a) > 1 and not a.startswith("%"):
            sp = a[1:].upper().removeprefix("SIG")
            sig = int(sp) if sp.isdigit() else SIGNALS.get(sp, 15)
        else:
            targets.append(a)
        i += 1
    if not targets:
        ctx.err("missing pid")
    code = 0
    for t in targets:
        if t.startswith("%"):
            from .builtins import _pick_job
            j = _pick_job(ctx, t)
            if not j:
                yield Err(f"bash: kill: {t}: no such job\n")
                code = 1
                continue
            j.gen.close()
            ctx.sh.jobs.remove(j)
            ctx.sys.reap(j.pid)
            yield f"[{j.id}]+  Terminated              {j.cmd}\n"
            continue
        if not t.isdigit():
            yield Err(f"bash: kill: {t}: arguments must be process or job IDs\n")
            code = 1
            continue
        pid = int(t)
        err = ctx.sys.kill(pid, sig)
        if err:
            yield Err(f"bash: kill: ({pid}) - {err}\n")
            code = 1
    return code


@command("pkill", "killall")
def cmd_pkill(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="9fvi", allow_unknown=True)
    if not pos:
        ctx.err("no process selection criteria specified", 2)
    pat = pos[0]
    matched = [p for p in list(ctx.sys.procs) if pat in (p["cmd"] if opts.get("f") else p["cmd"].split()[0])]
    if not matched:
        if ctx.name == "killall":
            yield Err(f"{pat}: no process found\n")
        return 1
    for p in matched:
        ctx.sys.kill(p["pid"], 9 if opts.get("9") else 15)
    return 0


@command("pgrep", "pidof")
def cmd_pgrep(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="flxc", allow_unknown=True)
    if not pos:
        return 1
    pat = pos[0]
    hits = []
    for p in ctx.sys.procs:
        hay = p["cmd"] if opts.get("f") else posixpath.basename(p["cmd"].split()[0].lstrip("-"))
        ok = (hay == pat) if (opts.get("x") or ctx.name == "pidof") else (pat in hay)
        if ok:
            hits.append(p)
    if opts.get("c"):
        return f"{len(hits)}\n"
    if not hits:
        return 1
    if ctx.name == "pidof":
        return " ".join(str(p["pid"]) for p in hits) + "\n"
    if opts.get("l"):
        return "\n".join(f"{p['pid']} {posixpath.basename(p['cmd'].split()[0])}" for p in hits) + "\n"
    return "\n".join(str(p["pid"]) for p in hits) + "\n"


@command("nice")
def cmd_nice(ctx, args):
    opts, pos = parse_opts("nice", args, withval="n", stop_at_positional=True)
    if not pos:
        return "0\n"
    return (yield from ctx.sh.dispatch(pos, ctx.stdin, ctx.piped))


@command("renice")
def cmd_renice(ctx, args):
    _, pos = parse_opts("renice", args, flags="p", withval="n")
    nums = [int(x) for x in args if x.lstrip("+-").isdigit()]
    if len(nums) < 2:
        ctx.err("usage: renice [-n] priority [-p] pid...")
    prio, pid = nums[0], nums[-1]
    p = ctx.sys.find_proc(pid)
    if not p:
        ctx.err(f"failed to set priority for {pid}: No such process")
    old = p["nice"]
    p["nice"] = max(-20, min(19, prio))
    return f"{pid} (process ID) old priority {old}, new priority {p['nice']}\n"


@command("free")
def cmd_free(ctx, args):
    opts, _ = parse_opts("free", args, flags="hbkmgtw", longmap={"--human": "h", "--mebi": "m", "--gibi": "g"})
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    buff = vm.total // 8
    avail = vm.available
    used = max(0, vm.total - vm.free - buff)

    def fmt(v: int) -> str:
        if opts.get("h"):
            return f"{human(v)}i" if human(v)[-1].isalpha() else human(v)
        div = 1 if opts.get("b") else (1048576 if opts.get("m") else (1073741824 if opts.get("g") else 1024))
        return str(v // div)

    return (
        f"               total        used        free      shared  buff/cache   available\n"
        f"Mem:    {fmt(vm.total):>12}{fmt(used):>12}{fmt(vm.free):>12}{fmt(vm.total//64):>12}{fmt(buff):>12}{fmt(avail):>12}\n"
        f"Swap:   {fmt(sw.total):>12}{fmt(sw.used):>12}{fmt(sw.free):>12}\n"
    )


@command("vmstat")
def cmd_vmstat(ctx, args):
    vm = psutil.virtual_memory()
    cpu = int(psutil.cpu_percent())
    return (
        "procs -----------memory---------- ---swap-- -----io---- -system-- ------cpu-----\n"
        " r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st\n"
        f" 1  0      0 {vm.free//1024:>6}  65536 {vm.total//8192:>6}    0    0    12     8  240  510 "
        f"{int(cpu*0.65):>2} {int(cpu*0.35):>2} {max(0, 100-cpu):>2}  0  0\n"
    )


# ============================================================ storage & hw
@command("df")
def cmd_df(ctx, args):
    opts, _ = parse_opts("df", args, flags="hTi", longmap={"--human-readable": "h", "--print-type": "T", "--inodes": "i"})
    try:
        du = psutil.disk_usage(str(ctx.vfs.root))
        tot, used, free, pct = du.total, du.used, du.free, int(du.percent)
    except Exception:
        tot, used, free, pct = 260 * 1024**3, 68 * 1024**3, 192 * 1024**3, 26
    vm = psutil.virtual_memory()

    f = (lambda b: human(b)) if opts.get("h") else (lambda b: str(b // 1024))
    hdr_sz = "Size  Used Avail Use%" if opts.get("h") else "1K-blocks      Used Available Use%"
    t_col = "Type     " if opts.get("T") else ""
    rows = [
        ("udev", "devtmpfs", vm.total // 2, 0, vm.total // 2, 0, "/dev"),
        ("tmpfs", "tmpfs", vm.total // 5, 18 * 1024**2, vm.total // 5 - 18 * 1024**2, 1, "/run"),
        ("/dev/sda1", "ext4", tot, used, free, pct, "/"),
        ("tmpfs", "tmpfs", vm.total // 2, 4 * 1024**2, vm.total // 2 - 4 * 1024**2, 1, "/dev/shm"),
        ("/dev/sda2", "vfat", 512 * 1024**2, 64 * 1024**2, 448 * 1024**2, 13, "/boot/efi"),
    ]
    lines = [f"Filesystem     {t_col}{hdr_sz:>22} Mounted on" if opts.get("h")
             else f"Filesystem     {t_col}{hdr_sz} Mounted on"]
    for fs, fstype, t, u, a, p, mnt in rows:
        tp = f"{fstype:<9}" if opts.get("T") else ""
        if opts.get("h"):
            lines.append(f"{fs:<15}{tp}{f(t):>5} {f(u):>5} {f(a):>5} {p:>3}% {mnt}")
        else:
            lines.append(f"{fs:<15}{tp}{f(t):>9} {f(u):>9} {f(a):>9} {p:>3}% {mnt}")
    return "\n".join(lines) + "\n"


@command("du")
def cmd_du(ctx, args):
    opts, pos = parse_opts(
        "du", args, flags="shac", withval="d",
        longmap={"--summarize": "s", "--human-readable": "h", "--all": "a", "--total": "c", "--max-depth": "d="},
    )
    targets = pos or ["."]
    max_d = 0 if opts.get("s") else (int(opts["d"]) if "d" in opts else 99)
    fmt = (lambda b: human(b)) if opts.get("h") else (lambda b: str(max(4, (b + 1023) // 1024)))
    out = []
    grand = 0

    def walk_du(disp: str, vp: str, depth: int) -> int:
        if not ctx.vfs.isdir(vp):
            sz = ctx.vfs.stat(vp)["size"]
            if depth <= max_d and (opts.get("a") or depth == 0):
                out.append(f"{fmt(sz):<7}\t{disp}")
            return sz
        total = 4096
        try:
            names = ctx.vfs.listdir(vp)
        except VFSError:
            names = []
        for n in names:
            sub_vp = posixpath.join(vp, n)
            sub_disp = (disp.rstrip("/") + "/" + n) if disp != "." else f"./{n}"
            if ctx.vfs.isdir(sub_vp) and not ctx.vfs.islink(sub_vp) and sub_vp not in ("/dev", "/proc"):
                total += walk_du(sub_disp, sub_vp, depth + 1)
            else:
                sz = ctx.vfs.stat(sub_vp)["size"]
                total += sz
                if opts.get("a") and depth + 1 <= max_d:
                    out.append(f"{fmt(sz):<7}\t{sub_disp}")
        if depth <= max_d:
            out.append(f"{fmt(total):<7}\t{disp}")
        return total

    code = 0
    for t in targets:
        vp = ctx.abspath(t)
        if not ctx.vfs.exists(vp):
            yield Err(f"du: cannot access '{t}': No such file or directory\n")
            code = 1
            continue
        grand += walk_du(t, vp, 0)
    if opts.get("c"):
        out.append(f"{fmt(grand):<7}\ttotal")
    return ("\n".join(out) + "\n") if out else code


@command("lsblk")
def cmd_lsblk(ctx, args):
    return (
        "NAME   MAJ:MIN RM   SIZE RO TYPE MOUNTPOINTS\n"
        "sda      8:0    0   250G  0 disk \n"
        "├─sda1   8:1    0 241.5G  0 part /\n"
        "├─sda2   8:2    0   512M  0 part /boot/efi\n"
        "└─sda5   8:5    0     8G  0 part [SWAP]\n"
        "sr0     11:0    1  1024M  0 rom  \n"
    )


@command("blkid")
def cmd_blkid(ctx, args):
    return (
        '/dev/sda1: UUID="7b1c4f0e-5a2d-4e1d-9a6f-1c0de5ec0ded" BLOCK_SIZE="4096" TYPE="ext4" PARTUUID="a1b2c3d4-01"\n'
        '/dev/sda2: UUID="4E2A-1F3C" BLOCK_SIZE="512" TYPE="vfat" PARTUUID="a1b2c3d4-02"\n'
        '/dev/sda5: UUID="c0ffee00-beef-4bad-a55e-5ca1ab1e0000" TYPE="swap" PARTUUID="a1b2c3d4-05"\n'
    )


@command("mount")
def cmd_mount(ctx, args):
    if args:
        if not ctx.sh.is_root:
            ctx.err("only root can use \"--types\" / mount filesystems")
        return 0
    return (
        "sysfs on /sys type sysfs (rw,nosuid,nodev,noexec,relatime)\n"
        "proc on /proc type proc (rw,nosuid,nodev,noexec,relatime)\n"
        "udev on /dev type devtmpfs (rw,nosuid,relatime,size=4048120k,nr_inodes=1012030,mode=755)\n"
        "/dev/sda1 on / type ext4 (rw,relatime,errors=remount-ro)\n"
        "/dev/sda2 on /boot/efi type vfat (rw,relatime,fmask=0077,dmask=0077,shortname=mixed)\n"
        "tmpfs on /run type tmpfs (rw,nosuid,nodev,noexec,relatime,size=816228k,mode=755)\n"
    )


@command("umount")
def cmd_umount(ctx, args):
    if not args:
        ctx.err("bad usage")
    if not ctx.sh.is_root:
        ctx.err("must be superuser to unmount")
    ctx.err(f"{args[-1]}: target is busy.")


@command("fdisk")
def cmd_fdisk(ctx, args):
    opts, pos = parse_opts("fdisk", args, flags="l")
    if not opts.get("l") and pos:
        ctx.err(f"cannot open {pos[0]}: raw partition editing is disabled in SharkOS sandbox")
    if not ctx.sh.is_root and not opts.get("l"):
        ctx.err("Permission denied")
    return (
        "Disk /dev/sda: 250 GiB, 268435456000 bytes, 524288000 sectors\n"
        "Disk model: SHARKOS NVMe SSD\n"
        "Units: sectors of 1 * 512 = 512 bytes\n"
        "Sector size (logical/physical): 512 bytes / 4096 bytes\n"
        "Disklabel type: gpt\n"
        "Disk identifier: A1B2C3D4-SHRK-4E1D-9A6F-UND01NG00001\n\n"
        "Device         Start       End   Sectors   Size Type\n"
        "/dev/sda1       2048 506507263 506505216 241.5G Linux filesystem\n"
        "/dev/sda2  506507264 507555839   1048576   512M EFI System\n"
        "/dev/sda5  507555840 524285951  16730112     8G Linux swap\n"
    )


@command("lscpu")
def cmd_lscpu(ctx, args):
    logical = psutil.cpu_count(logical=True) or 8
    phys = psutil.cpu_count(logical=False) or max(1, logical // 2)
    freq = psutil.cpu_freq()
    mhz = f"{freq.current:.2f}" if freq else "3200.00"
    max_mhz = f"{freq.max:.2f}" if freq and freq.max else "4600.00"
    model = platform.processor() or "Intel(R) Core(TM) i7-12700H"
    return (
        f"Architecture:             x86_64\n"
        f"  CPU op-mode(s):         32-bit, 64-bit\n"
        f"  Address sizes:          39 bits physical, 48 bits virtual\n"
        f"  Byte Order:             Little Endian\n"
        f"CPU(s):                   {logical}\n"
        f"  On-line CPU(s) list:    0-{logical - 1}\n"
        f"Vendor ID:                GenuineIntel\n"
        f"  Model name:             {model}\n"
        f"    Thread(s) per core:   {max(1, logical // phys)}\n"
        f"    Core(s) per socket:   {phys}\n"
        f"    Socket(s):            1\n"
        f"    CPU(s) scaling MHz:   62%\n"
        f"    CPU max MHz:          {max_mhz}\n"
        f"    CPU current MHz:      {mhz}\n"
        f"Virtualization features:\n"
        f"  Virtualization:         VT-x\n"
        f"Caches (sum of all):\n"
        f"  L1d:                    384 KiB\n"
        f"  L2:                     6 MiB\n"
        f"  L3:                     18 MiB\n"
    )


@command("lsmem")
def cmd_lsmem(ctx, args):
    vm = psutil.virtual_memory()
    gb = max(4, round(vm.total / (1024**3)))
    return (
        f"RANGE                                 SIZE  STATE REMOVABLE BLOCK\n"
        f"0x0000000000000000-0x000000007fffffff   2G online       yes   0-15\n"
        f"0x0000000100000000-0x0000000{max(2, gb-1):x}ffffffff  {gb-2}G online       yes  32-{32 + (gb-2)*8 - 1}\n\n"
        f"Memory block size:       128M\n"
        f"Total online memory:      {gb}G\n"
        f"Total offline memory:      0B\n"
    )


@command("lspci")
def cmd_lspci(ctx, args):
    return (
        "00:00.0 Host bridge: Intel Corporation 12th Gen Core Processor Host Bridge/DRAM Registers (rev 02)\n"
        "00:02.0 VGA compatible controller: Intel Corporation Alder Lake-P Integrated Graphics Controller (rev 0c)\n"
        "00:14.0 USB controller: Intel Corporation Alder Lake PCH USB 3.2 xHCI Host Controller (rev 01)\n"
        "00:14.3 Network controller: Intel Corporation Wi-Fi 6E AX211 160MHz (rev 01)\n"
        "00:17.0 SATA controller: Intel Corporation Alder Lake-P SATA AHCI Controller (rev 01)\n"
        "00:1f.3 Multimedia audio controller: Intel Corporation Alder Lake Smart Sound Technology Audio Controller\n"
        "01:00.0 3D controller: NVIDIA Corporation GA106M [GeForce RTX 3060 Mobile / Max-Q] (rev a1)\n"
        "02:00.0 Ethernet controller: Realtek Semiconductor Co., Ltd. RTL8111/8168/8411 PCI Express Gigabit Ethernet\n"
    )


@command("lsusb")
def cmd_lsusb(ctx, args):
    return (
        "Bus 002 Device 001: ID 1d6b:0003 Linux Foundation 3.0 root hub\n"
        "Bus 001 Device 004: ID 8087:0033 Intel Corp. AX211 Bluetooth\n"
        "Bus 001 Device 003: ID 148f:5370 Ralink Technology, Corp. RT5370 Wireless Adapter (Monitor Mode)\n"
        "Bus 001 Device 002: ID 046d:c53f Logitech, Inc. USB Receiver\n"
        "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub\n"
    )


@command("lsmod")
def cmd_lsmod(ctx, args):
    return (
        "Module                  Size  Used by\n"
        "nf_tables             299008  124\n"
        "iwlwifi               495616  1 iwlmvm\n"
        "cfg80211             1146880  3 iwlmvm,iwlwifi,mac80211\n"
        "bluetooth             950272  31 btrtl,btintel,btbcm,bnep,btusb\n"
        "ext4                 1048576  1\n"
        "r8169                 110592  0\n"
    )


# ============================================================ system & time
@command("uname")
def cmd_uname(ctx, args):
    opts, _ = parse_opts("uname", args, flags="asnrvmpio", longmap={"--all": "a", "--kernel-release": "r"})
    if opts.get("a"):
        return f"Linux {ctx.sys.hostname} {KERNEL} #1 SMP PREEMPT_DYNAMIC SharkOS 6.8.11-1shark1 (2026-11-02) x86_64 GNU/Linux\n"
    if not opts:
        return "Linux\n"
    parts = []
    if opts.get("s"):
        parts.append("Linux")
    if opts.get("n"):
        parts.append(ctx.sys.hostname)
    if opts.get("r"):
        parts.append(KERNEL)
    if opts.get("v"):
        parts.append("#1 SMP PREEMPT_DYNAMIC SharkOS 6.8.11-1shark1 (2026-11-02)")
    if opts.get("m") or opts.get("p") or opts.get("i"):
        parts.append("x86_64")
    if opts.get("o"):
        parts.append("GNU/Linux")
    return " ".join(parts) + "\n"


@command("arch")
def cmd_arch(ctx, args):
    return "x86_64\n"


@command("uptime")
def cmd_uptime(ctx, args):
    opts, _ = parse_opts("uptime", args, flags="ps", longmap={"--pretty": "p", "--since": "s"})
    sec = max(1, int(time.time() - ctx.sys.boot_time))
    hrs, rem = divmod(sec, 3600)
    mins = rem // 60
    if opts.get("s"):
        return time.strftime("%Y-%m-%d %H:%M:%S\n", time.localtime(ctx.sys.boot_time))
    if opts.get("p"):
        bits = []
        if hrs:
            bits.append(f"{hrs} hour{'s' if hrs != 1 else ''}")
        bits.append(f"{mins} minute{'s' if mins != 1 else ''}")
        return "up " + ", ".join(bits) + "\n"
    load = psutil.cpu_percent() / 100.0 * 1.8
    up = f"{hrs}:{mins:02d}" if hrs else f"{mins} min"
    return f" {time.strftime('%H:%M:%S')} up {up},  2 users,  load average: {load:.2f}, {load*0.8:.2f}, {load*0.65:.2f}\n"


@command("date")
def cmd_date(ctx, args):
    opts, pos = parse_opts("date", args, flags="uR", withval="d", longmap={"--utc": "u", "--rfc-email": "R"})
    dt = datetime.datetime.now(datetime.timezone.utc) if opts.get("u") else datetime.datetime.now().astimezone()
    if pos and pos[0].startswith("+"):
        fmt = pos[0][1:].replace("%N", "000000000").replace("%s", str(int(dt.timestamp())))
        return dt.strftime(fmt) + "\n"
    if opts.get("R"):
        return dt.strftime("%a, %d %b %Y %H:%M:%S %z\n")
    return dt.strftime("%a %b %e %H:%M:%S %Z %Y\n")


@command("cal", "ncal")
def cmd_cal(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="y3m1")
    now = datetime.date.today()
    if opts.get("y") or (len(pos) == 1 and int(pos[0]) > 12):
        yr = int(pos[0]) if pos else now.year
        return calendar.TextCalendar(calendar.SUNDAY).formatyear(yr, 2, 1, 6, 3) + "\n"
    if len(pos) == 2:
        m, yr = int(pos[0]), int(pos[1])
    elif len(pos) == 1:
        m, yr = int(pos[0]), now.year
    else:
        m, yr = now.month, now.year
    cal_txt = calendar.TextCalendar(calendar.SUNDAY).formatmonth(yr, m)
    if not ctx.piped and m == now.month and yr == now.year:
        day_s = f"{now.day:2d}"
        cal_txt = re.sub(rf"(?<!\d){re.escape(day_s)}(?!\d)", f"\x1b[7m{day_s}\x1b[0m", cal_txt, count=1)
    return cal_txt


@command("timedatectl")
def cmd_timedatectl(ctx, args):
    now = datetime.datetime.now().astimezone()
    utc = datetime.datetime.now(datetime.timezone.utc)
    return (
        f"               Local time: {now.strftime('%a %Y-%m-%d %H:%M:%S %Z')}\n"
        f"           Universal time: {utc.strftime('%a %Y-%m-%d %H:%M:%S UTC')}\n"
        f"                 RTC time: {utc.strftime('%a %Y-%m-%d %H:%M:%S')}\n"
        f"                Time zone: Asia/Kolkata (IST, +0530)\n"
        f"System clock synchronized: yes\n"
        f"              NTP service: active\n"
        f"          RTC in local TZ: no\n"
    )


@command("hostname")
def cmd_hostname(ctx, args):
    opts, pos = parse_opts("hostname", args, flags="iIfs")
    if opts.get("I") or opts.get("i"):
        return f"{ctx.sys.real_local_ip()} 127.0.1.1\n" if opts.get("I") else "127.0.1.1\n"
    if pos:
        if not ctx.sh.is_root:
            ctx.err("you must be root to change the host name")
        ctx.sys.hostname = pos[0]
        ctx.vfs.write_text("/etc/hostname", pos[0] + "\n")
        return 0
    return ctx.sys.hostname + "\n"


@command("hostnamectl")
def cmd_hostnamectl(ctx, args):
    if len(args) >= 2 and args[0] == "set-hostname":
        if not ctx.sh.is_root:
            ctx.err("Access denied")
        ctx.sys.hostname = args[1]
        ctx.vfs.write_text("/etc/hostname", args[1] + "\n")
        return 0
    return (
        f" Static hostname: {ctx.sys.hostname}\n"
        f"       Icon name: computer-laptop\n"
        f"         Chassis: laptop 💻\n"
        f"      Machine ID: 5ba7c0de0f1e4b8c9a2d7e6f00dfeed5\n"
        f"         Boot ID: 9f4e2d10a8b14c019e7d3f12a45b6789\n"
        f"Operating System: {OS_NAME}\n"
        f"          Kernel: Linux {KERNEL}\n"
        f"    Architecture: x86-64\n"
        f" Hardware Vendor: Undoing Security Systems\n"
        f"  Hardware Model: SharkBook Pro X1\n"
    )


@command("dmesg")
def cmd_dmesg(ctx, args):
    opts, _ = parse_opts("dmesg", args, flags="HTtx")
    lines = [
        (0.000000, f"Linux version {KERNEL} (devel@sharkos.org) (gcc-13 13.2.0) #1 SMP PREEMPT_DYNAMIC"),
        (0.000000, "Command line: BOOT_IMAGE=/boot/vmlinuz-6.8.11-shark-amd64 root=UUID=7b1c4f0e ro quiet splash"),
        (0.041208, "BIOS-provided physical RAM map: usable 16 GiB"),
        (0.184512, "ACPI: Core revision 20240322"),
        (0.412990, "pci 0000:00:02.0: vgaarb: setting as boot VGA device"),
        (0.892104, "nvme nvme0: pci function 0000:03:00.0 — SHARKOS NVMe SSD"),
        (1.124331, "EXT4-fs (sda1): mounted filesystem 7b1c4f0e with ordered data mode. Quota mode: none."),
        (1.337000, "r8169 0000:02:00.0 eth0: Link is Up - 1Gbps/Full - flow control rx/tx"),
        (1.508221, "iwlwifi 0000:00:14.3 wlan0: Associated with AP 5GHz-SHARKLAB"),
        (1.902411, "sharkos_guard: VFS sandbox initialized (powered by Undoing)"),
        (2.140012, "systemd[1]: Reached target Graphical Interface."),
    ]
    out = []
    for ts, msg in lines:
        if opts.get("T") or opts.get("H"):
            stamp = time.strftime("%a %b %e %H:%M:%S %Y", time.localtime(ctx.sys.boot_time + ts))
            out.append(f"[{stamp}] {msg}")
        else:
            out.append(f"{C.GREEN}[{ts:12.6f}]{C.R} {msg}" if not ctx.piped else f"[{ts:12.6f}] {msg}")
    return "\n".join(out) + "\n"


# ============================================================ cron & systemd
@command("crontab")
def cmd_crontab(ctx, args):
    opts, pos = parse_opts("crontab", args, flags="ler", withval="u")
    user = str(opts.get("u", ctx.sh.user))
    cron_file = f"/var/spool/cron/crontabs/{user}"
    if opts.get("l"):
        if not ctx.vfs.exists(cron_file):
            yield Err(f"no crontab for {user}\n")
            return 1
        return ctx.vfs.read_text(cron_file)
    if opts.get("r"):
        if ctx.vfs.exists(cron_file):
            ctx.vfs.remove(cron_file)
        return 0
    if opts.get("e"):
        default = (
            "# Edit this file to introduce tasks to be run by cron.\n"
            "# m h  dom mon dow   command\n"
            "# 0 2  *   *   *     /home/shark/scripts/backup.sh\n"
        )
        cur = ctx.vfs.read_text(cron_file) if ctx.vfs.exists(cron_file) else default
        ctx.vfs.mkdir("/var/spool/cron/crontabs", parents=True)
        ctx.vfs.write_text(cron_file, cur)
        yield Action("editor", {"editor": "nano", "path": cron_file, "display": f"crontab ({user})", "content": cur, "readonly": False})
        return 0
    if pos:
        src = ctx.abspath(pos[0])
        ctx.vfs.mkdir("/var/spool/cron/crontabs", parents=True)
        ctx.vfs.write_text(cron_file, ctx.vfs.read_text(src))
        return 0
    ctx.err("usage: crontab [-u user] [-e | -l | -r]")


@command("systemctl", "service")
def cmd_systemctl(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="a", allow_unknown=True)
    if ctx.name == "service":
        if len(pos) < 2:
            return "\n".join(f" [ {'+' if s['active'] else '-'} ]  {k}" for k, s in sorted(ctx.sys.services.items())) + "\n"
        pos = [pos[1], pos[0]]

    sub = pos[0] if pos else "status"
    unit = pos[1].removesuffix(".service") if len(pos) > 1 else None
    svcs = ctx.sys.services
    if unit == "sshd":
        unit = "ssh"

    if sub in ("list-units", "status") and not unit:
        lines = [
            f"{C.BGREEN}●{C.R} {ctx.sys.hostname}",
            f"    State: {C.BGREEN}running{C.R}",
            f"    Units: {len(svcs) + 128} loaded",
            f"     Jobs: 0 queued",
            f"   Failed: 0 units",
            f"    Since: {time.strftime('%a %Y-%m-%d %H:%M:%S IST', time.localtime(ctx.sys.boot_time))}",
            "",
            "  UNIT                         LOAD   ACTIVE   SUB     DESCRIPTION",
        ]
        for name, s in sorted(svcs.items()):
            act = f"{C.BGREEN}active  {C.R}" if s["active"] else f"{C.GRAY}inactive{C.R}"
            sub_st = "running" if s["active"] else "dead   "
            lines.append(f"  {name + '.service':<28} loaded {act} {sub_st} {s['desc']}")
        return "\n".join(lines) + "\n"

    if sub in ("start", "stop", "restart", "reload", "enable", "disable"):
        if not unit or unit not in svcs:
            ctx.err(f"Failed to {sub} {unit or ''}.service: Unit {unit or ''}.service not found.", 5)
        if not ctx.sh.is_root:
            ctx.err(f"Failed to {sub} {unit}.service: Interactive authentication required (use sudo).", 1)
        s = svcs[unit]
        if s["pkg"] and not ctx.sys.is_installed(s["pkg"]):
            ctx.err(f"Failed to {sub} {unit}.service: package '{s['pkg']}' is not installed.", 5)
        if sub in ("start", "restart", "reload"):
            s["active"] = True
        elif sub == "stop":
            s["active"] = False
        elif sub == "enable":
            s["enabled"] = True
            return f"Created symlink /etc/systemd/system/multi-user.target.wants/{unit}.service → /lib/systemd/system/{unit}.service.\n"
        elif sub == "disable":
            s["enabled"] = False
            return f"Removed \"/etc/systemd/system/multi-user.target.wants/{unit}.service\".\n"
        return 0

    if sub == "is-active":
        active = bool(unit and unit in svcs and svcs[unit]["active"])
        yield ("active\n" if active else "inactive\n")
        return 0 if active else 3
    if sub == "is-enabled":
        en = bool(unit and unit in svcs and svcs[unit]["enabled"])
        yield ("enabled\n" if en else "disabled\n")
        return 0 if en else 1

    if sub == "status" and unit:
        if unit not in svcs:
            ctx.err(f"Unit {unit}.service could not be found.", 4)
        s = svcs[unit]
        dot = f"{C.BGREEN}●{C.R}" if s["active"] else "○"
        state = f"{C.BGREEN}active (running){C.R}" if s["active"] else "inactive (dead)"
        en = "enabled" if s["enabled"] else "disabled"
        ts = time.strftime("%a %Y-%m-%d %H:%M:%S IST", time.localtime(ctx.sys.boot_time))
        pid = 900 + (s["port"] or 37) % 97
        out = (
            f"{dot} {unit}.service - {s['desc']}\n"
            f"     Loaded: loaded (/usr/lib/systemd/system/{unit}.service; {en}; preset: disabled)\n"
            f"     Active: {state} since {ts}\n"
        )
        if s["active"]:
            out += (
                f"   Main PID: {pid} ({unit})\n"
                f"      Tasks: 2 (limit: 19012)\n"
                f"     Memory: 6.4M\n"
                f"        CPU: 42ms\n"
                f"     CGroup: /system.slice/{unit}.service\n"
                f"             └─{pid} {s['bin']}\n\n"
                f"{time.strftime('%b %d %H:%M:%S')} {ctx.sys.hostname} systemd[1]: Started {unit}.service - {s['desc']}.\n"
            )
        yield out
        return 0 if s["active"] else 3
    ctx.err(f"Unknown command verb '{sub}'.")


@command("journalctl")
def cmd_journalctl(ctx, args):
    opts, _ = parse_opts("journalctl", args, flags="xefb", withval="nu", allow_unknown=True)
    lines = []
    for logp in ("/var/log/syslog", "/var/log/auth.log"):
        if ctx.vfs.exists(logp):
            lines.extend(ctx.vfs.read_text(logp).splitlines())
    if "u" in opts:
        u = str(opts["u"]).removesuffix(".service")
        lines = [l for l in lines if u.lower() in l.lower()]
    n = int(opts.get("n", 25 if opts.get("e") else len(lines)))
    shown = lines[-n:]
    if opts.get("f") and not ctx.piped:
        yield "\n".join(shown[-10:]) + "\n"
        for i in range(6):
            yield 600
            yield f"{time.strftime('%b %d %H:%M:%S')} {ctx.sys.hostname} sharkos-daemon[{1200+i}]: heartbeat ok (seq={i+1})\n"
        return 0
    return "\n".join(shown) + "\n"


@command("reboot", "shutdown", "poweroff")
def cmd_reboot(ctx, args):
    if not ctx.sh.is_root:
        ctx.err("Failed to talk to init daemon: Permission denied (try with sudo)")
    yield f"Broadcast message from {ctx.sh.user}@{ctx.sys.hostname} ({ctx.sh.tty}):\nThe system will {ctx.name} now!\n"
    yield 400
    yield Action(ctx.name)
    return 0
