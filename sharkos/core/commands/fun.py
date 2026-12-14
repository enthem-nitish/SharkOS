"""Neofetch, practice/roadmap guides, and classic Linux Easter-egg utilities."""
from __future__ import annotations

import platform
import random
import time

import psutil

from ..shell import C, command, parse_opts, human, strip_ansi
from ..system import KERNEL, OS_NAME, OS_VERSION


SHARK_LOGO = [
    "              .               ",
    "             \":\"              ",
    "           ___:____     |\"\\/\"|",
    "         ,'        `.    \\  / ",
    "         |  O        \\___/  | ",
    "       ~^~^~^~^~^~^~^~^~^~^~^~",
    "        S H A R K   O S  2.0  ",
    "         powered by Undoing   ",
]


@command("neofetch", "screenfetch")
def cmd_neofetch(ctx, args):
    vm = psutil.virtual_memory()
    try:
        du = psutil.disk_usage(str(ctx.vfs.root))
        disk_s = f"{human(du.used)}B / {human(du.total)}B ({int(du.percent)}%)"
    except Exception:
        disk_s = "68G / 250G (27%)"
    up_s = max(1, int(time.time() - ctx.sys.boot_time))
    up_str = f"{up_s // 3600} hours, {(up_s % 3600) // 60} mins" if up_s >= 3600 else f"{max(1, up_s // 60)} mins"
    cpu_name = platform.processor() or "Intel i7-12700H (16) @ 4.60GHz"
    swatches = "".join(f"\x1b[4{i}m   \x1b[0m" for i in range(8))

    info = [
        f"{C.BCYAN}{ctx.sh.user}{C.R}@{C.BGREEN}{ctx.sys.hostname}{C.R}",
        "─" * (len(ctx.sh.user) + len(ctx.sys.hostname) + 1),
        f"{C.BCYAN}OS{C.R}: {OS_NAME} x86_64",
        f"{C.BCYAN}Host{C.R}: SharkBook Pro X1 (Undoing Edition)",
        f"{C.BCYAN}Kernel{C.R}: {KERNEL}",
        f"{C.BCYAN}Uptime{C.R}: {up_str}",
        f"{C.BCYAN}Packages{C.R}: {len(ctx.sys.installed)} (dpkg)",
        f"{C.BCYAN}Shell{C.R}: bash 5.2.21",
        f"{C.BCYAN}WM{C.R}: SharkWM (Neon Compositor)",
        f"{C.BCYAN}Theme{C.R}: SharkOS-Abyss [Qt6]",
        f"{C.BCYAN}Terminal{C.R}: shark-term (JetBrains Mono)",
        f"{C.BCYAN}CPU{C.R}: {cpu_name[:44]}",
        f"{C.BCYAN}Memory{C.R}: {vm.used // 1048576}MiB / {vm.total // 1048576}MiB ({int(vm.percent)}%)",
        f"{C.BCYAN}Disk (/){C.R}: {disk_s}",
        "",
        swatches,
    ]
    rows = max(len(SHARK_LOGO), len(info))
    lines = []
    for i in range(rows):
        art = f"{C.BCYAN}{SHARK_LOGO[i]:<32}{C.R}" if i < len(SHARK_LOGO) else " " * 32
        inf = info[i] if i < len(info) else ""
        lines.append(f"  {art}  {inf}")
    return "\n" + "\n".join(lines) + "\n\n"


@command("practice")
def cmd_practice(ctx, args):
    cmds = [
        ("whoami", "Current username"),
        ("pwd", "Working directory path"),
        ("uname -a", "Kernel & OS details"),
        ("ip addr", "Network interfaces & IPv4/IPv6"),
        ("ip route", "Routing table"),
        ("ls -lah", "Detailed file listing with hidden files"),
        ("df -h", "Mounted disk space"),
        ("free -h", "RAM & Swap usage"),
        ("ps aux", "All running processes"),
        ("ss -tulnp", "Listening TCP/UDP sockets"),
    ]
    hist_set = set(ctx.sh.history)
    done = sum(1 for c, _ in cmds if any(h.strip() == c for h in hist_set))
    out = [
        f"{C.BGREEN}⚡ SharkOS Starter Practice — 10 Essential Kali Commands ({done}/10 completed){C.R}\n"
    ]
    for idx, (c, desc) in enumerate(cmds, 1):
        chk = f"{C.BGREEN}[✓]{C.R}" if any(h.strip() == c for h in hist_set) else f"{C.GRAY}[ ]{C.R}"
        out.append(f"  {chk} {idx:2d}. {C.BCYAN}{c:<14}{C.R} — {desc}")
    out.append(f"\nRun each command above in the terminal, then run {C.BYELLOW}roadmap{C.R} to track overall mastery!\n")
    return "\n".join(out)


@command("roadmap")
def cmd_roadmap(ctx, args):
    tracks = [
        ("Basic navigation", ["pwd", "ls", "cd", "tree", "uname", "history"]),
        ("File management", ["touch", "mkdir", "cp", "mv", "rm", "find", "stat", "file"]),
        ("Permissions & users", ["chmod", "chown", "sudo", "whoami", "id", "groups"]),
        ("Process management", ["ps", "top", "htop", "kill", "jobs", "free"]),
        ("Networking", ["ip", "ping", "ss", "curl", "wget", "dig", "arp"]),
        ("Text & archives", ["cat", "grep", "awk", "sed", "cut", "tar", "zip"]),
        ("Cybersecurity tools", ["nmap", "whois", "whatweb", "nikto", "gobuster", "ffuf", "sqlmap", "searchsploit"]),
    ]
    used_heads = {h.strip().split()[0] for h in ctx.sh.history if h.strip()}
    total_cmds = sum(len(t[1]) for t in tracks)
    hit_cmds = sum(sum(1 for c in cs if c in used_heads) for _, cs in tracks)
    pct = int(round(100 * hit_cmds / max(1, total_cmds)))
    bar_w = 34
    filled = int(bar_w * pct / 100)
    bar = f"{C.BGREEN}{'█' * filled}{C.GRAY}{'░' * (bar_w - filled)}{C.R}"
    lines = [
        f"\n{C.BCYAN}╔════════════════════════════════════════════════════════════════╗{C.R}",
        f"{C.BCYAN}║{C.R}  {C.BWHITE}LINUX COMMAND MASTERY ROADMAP{C.R}          Progress: {C.BGREEN}{pct:3d}%{C.R}         {C.BCYAN}║{C.R}",
        f"{C.BCYAN}╚════════════════════════════════════════════════════════════════╝{C.R}",
        f"  [{bar}]  ({hit_cmds}/{total_cmds} core tools practiced)\n",
    ]
    for title, cs in tracks:
        done = sum(1 for c in cs if c in used_heads)
        tag = f"{C.BGREEN}{done}/{len(cs)}{C.R}" if done == len(cs) else f"{C.BYELLOW}{done}/{len(cs)}{C.R}"
        formatted = "  ".join(f"{C.BGREEN}{c}{C.R}" if c in used_heads else f"{C.GRAY}{c}{C.R}" for c in cs)
        lines.append(f"  • {C.BWHITE}{title:<21}{C.R} [{tag}]  {formatted}")
    lines.append(f"\n  Tip: Use {C.BCYAN}man <cmd>{C.R} or {C.BCYAN}<cmd> --help{C.R} anytime.\n")
    return "\n".join(lines)


@command("cowsay")
def cmd_cowsay(ctx, args):
    msg = " ".join(args) if args else (ctx.stdin.strip() if ctx.stdin else "Moo from SharkOS!")
    border = "─" * (len(msg) + 2)
    return (
        f" ┌{border}┐\n"
        f" │ {msg} │\n"
        f" └{border}┘\n"
        "        \\   ^__^\n"
        "         \\  (oo)\\_______\n"
        "            (__)\\       )\\/\\\n"
        "                ||----w |\n"
        "                ||     ||\n"
    )


FORTUNES = [
    "Talk is cheap. Show me the packet capture.",
    "Enumeration is 80% of every successful penetration test.",
    "There is no cloud — it is just someone else's Linux box.",
    "Always verify scope and written authorization before scanning.",
    "In SharkOS, curiosity never breaks your host OS. Powered by Undoing.",
]


@command("fortune")
def cmd_fortune(ctx, args):
    return random.choice(FORTUNES) + "\n"


@command("lolcat")
def cmd_lolcat(ctx, args):
    chunks, _ = ctx.read_input(args)
    text = "".join(t for _, t in chunks)
    palette = ["\x1b[91m", "\x1b[93m", "\x1b[92m", "\x1b[96m", "\x1b[94m", "\x1b[95m"]
    out = []
    for li, ln in enumerate(strip_ansi(text).splitlines(keepends=True)):
        for ci, ch in enumerate(ln):
            if ch == "\n":
                out.append("\x1b[0m\n")
            else:
                out.append(palette[(li + ci // 3) % len(palette)] + ch)
    return "".join(out) + "\x1b[0m"


FIG_FONT = {
    "A": ["  ██  ", " █  █ ", "██████", "█    █", "█    █"],
    "B": ["█████ ", "█    █", "█████ ", "█    █", "█████ "],
    "C": [" █████", "█     ", "█     ", "█     ", " █████"],
    "D": ["█████ ", "█    █", "█    █", "█    █", "█████ "],
    "E": ["██████", "█     ", "█████ ", "█     ", "██████"],
    "F": ["██████", "█     ", "█████ ", "█     ", "█     "],
    "G": [" █████", "█     ", "█  ███", "█    █", " █████"],
    "H": ["█    █", "█    █", "██████", "█    █", "█    █"],
    "I": ["██████", "  ██  ", "  ██  ", "  ██  ", "██████"],
    "K": ["█   █ ", "█  █  ", "███   ", "█  █  ", "█   █ "],
    "L": ["█     ", "█     ", "█     ", "█     ", "██████"],
    "M": ["█    █", "██  ██", "█ ██ █", "█    █", "█    █"],
    "N": ["█    █", "██   █", "█ █  █", "█  █ █", "█   ██"],
    "O": [" ████ ", "█    █", "█    █", "█    █", " ████ "],
    "P": ["█████ ", "█    █", "█████ ", "█     ", "█     "],
    "R": ["█████ ", "█    █", "█████ ", "█   █ ", "█    █"],
    "S": [" █████", "█     ", " ████ ", "     █", "█████ "],
    "T": ["██████", "  ██  ", "  ██  ", "  ██  ", "  ██  "],
    "U": ["█    █", "█    █", "█    █", "█    █", " ████ "],
    "X": ["█    █", " █  █ ", "  ██  ", " █  █ ", "█    █"],
    " ": ["   ", "   ", "   ", "   ", "   "],
}


@command("figlet", "banner")
def cmd_figlet(ctx, args):
    txt = (" ".join(args) if args else "SHARKOS").upper()[:14]
    rows = [""] * 5
    for ch in txt:
        glyph = FIG_FONT.get(ch, ["████", "█  █", "████", "█  █", "████"])
        for r in range(5):
            rows[r] += glyph[r] + " "
    return "\n".join(f"{C.BCYAN}{r}{C.R}" for r in rows) + "\n"


@command("cmatrix")
def cmd_cmatrix(ctx, args):
    alphabet = "01アイウエオカキクケコサシスセソSHARKOS#$%&*"
    for _ in range(14):
        row = "".join(random.choice(alphabet) + " " for _ in range(36))
        yield f"{C.BGREEN}{row}{C.R}\n"
        if not ctx.piped:
            yield 70
    return 0


@command("sl")
def cmd_sl(ctx, args):
    return (
        "      ====        ________                ___________\n"
        "  _D _|  |_______/        \\__I_I_____===__|_________| \n"
        "   |(_)---  |   H\\________/ |   |        =|___ ___|   \n"
        "   /     |  |   H  |  |     |   |         ||_| |_||   \n"
        "  |      |  |   H  |__--------------------| [___] |   \n"
        "  | ________|___H__/__|_____/[][]~\\_______|       |   \n"
        "  |/ |   |-----------I_____I [][] []  D   |=======|__ \n"
        "__/ =| o |=-~~\\  /~~\\  /~~\\  /~~\\ ____Y___________|__ \n"
        " |/-=|___|=    ||    ||    ||    |_____/~\\___/        \n"
        "  \\_      \\__/  \\__/  \\__/  \\__/      \\_/             \n"
    )
