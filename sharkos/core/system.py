"""
Global (cross-terminal) system state of SharkOS: users, packages, services,
processes and network.  Pure Python - no Qt - so it can be unit-tested.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import secrets
import socket
import time

from .vfs import get_vfs, VFSError

KERNEL = "6.8.11-shark-amd64"
KERNEL_FULL = f"Linux shark {KERNEL} #1 SMP PREEMPT_DYNAMIC SharkOS 6.8.11-1shark1 (2026-11-02) x86_64 GNU/Linux"
OS_NAME = "SharkOS GNU/Linux Rolling"
OS_VERSION = "2026.4"

# --------------------------------------------------------------------------
# package repository:  name -> (version, size_kB, section, description, commands)
# --------------------------------------------------------------------------
REPO: dict[str, tuple] = {
    "bash": ("5.2.21-2shark1", 1864, "shells", "GNU Bourne Again SHell", ["bash", "sh"]),
    "coreutils": ("9.4-3.1", 18062, "utils", "GNU core utilities", []),
    "util-linux": ("2.40.1-8", 4512, "utils", "miscellaneous system utilities", []),
    "procps": ("2:4.0.4-5", 2311, "admin", "/proc file system utilities (ps, top, free, kill...)", []),
    "iproute2": ("6.10.0-2", 3922, "net", "networking and traffic control tools (ip, ss)", ["ip", "ss"]),
    "net-tools": ("2.10-1.1", 812, "net", "NET-3 networking toolkit (netstat, arp, ifconfig)", ["netstat", "arp", "ifconfig", "route"]),
    "iputils-ping": ("3:20240117-1", 112, "net", "Tools to test the reachability of network hosts", ["ping"]),
    "iputils-tracepath": ("3:20240117-1", 64, "net", "Tools to trace the network path to a remote host", ["tracepath"]),
    "traceroute": ("1:2.1.5-1", 162, "net", "Traces the route taken by packets over an IPv4/IPv6 network", ["traceroute"]),
    "dnsutils": ("1:9.20.2-1", 512, "net", "Clients provided with BIND 9 (dig, nslookup, host)", ["dig", "nslookup", "host"]),
    "curl": ("8.10.1-2", 512, "web", "command line tool for transferring data with URL syntax", ["curl"]),
    "wget": ("1.24.5-2", 3814, "web", "retrieves files from the web", ["wget"]),
    "git": ("1:2.45.2-1.2", 46128, "vcs", "fast, scalable, distributed revision control system", ["git"]),
    "nano": ("8.2-1", 2880, "editors", "small, friendly text editor inspired by Pico", ["nano"]),
    "vim": ("2:9.1.0777-1", 4184, "editors", "Vi IMproved - enhanced vi editor", ["vim", "vi"]),
    "python3": ("3.12.7-1", 412, "python", "interactive high-level object-oriented language", ["python3", "python"]),
    "openssh-server": ("1:9.9p1-3", 1904, "net", "secure shell (SSH) server", ["sshd"]),
    "openssh-client": ("1:9.9p1-3", 4120, "net", "secure shell (SSH) client", ["ssh", "scp"]),
    "openssl": ("3.3.2-2", 2412, "utils", "Secure Sockets Layer toolkit - cryptographic utility", ["openssl"]),
    "tar": ("1.35+dfsg-3", 3152, "utils", "GNU version of the tar archiving utility", ["tar"]),
    "gzip": ("1.12-1.1", 248, "utils", "GNU compression utilities", ["gzip", "gunzip", "zcat"]),
    "zip": ("3.0-14", 640, "utils", "Archiver for .zip files", ["zip"]),
    "unzip": ("6.0-28", 548, "utils", "De-archiver for .zip files", ["unzip"]),
    "bzip2": ("1.0.8-6", 120, "utils", "high-quality block-sorting file compressor", ["bzip2", "bunzip2"]),
    "xz-utils": ("5.6.2-2", 708, "utils", "XZ-format compression utilities", ["xz", "unxz"]),
    "tree": ("2.1.3-1", 128, "utils", "displays an indented directory tree, in color", ["tree"]),
    "htop": ("3.3.0-4", 440, "utils", "interactive processes viewer", ["htop"]),
    "neofetch": ("7.1.0-4", 392, "utils", "Shows Linux System Information with Distribution Logo", ["neofetch"]),
    "cron": ("3.0pl1-189", 236, "admin", "process scheduling daemon", ["crontab"]),
    "sudo": ("1.9.15p5-3", 6244, "admin", "Provide limited super user privileges", ["sudo"]),
    "whois": ("5.5.23", 392, "net", "intelligent WHOIS client", ["whois"]),
    "tcpdump": ("4.99.5-1", 1340, "net", "command-line network traffic analyzer", ["tcpdump"]),
    "netcat-traditional": ("1.10-48", 132, "net", "TCP/IP swiss army knife", ["nc", "netcat"]),
    "binutils": ("2.43.1-5", 12544, "devel", "GNU assembler, linker and binary utilities", ["strings"]),
    "nmap": ("7.95+dfsg-1shark1", 4720, "net", "The Network Mapper", ["nmap"]),
    "sqlmap": ("1.8.11-1", 11232, "net", "automatic SQL injection tool", ["sqlmap"]),
    "dirb": ("2.22+dfsg-5", 640, "net", "URL bruteforcing tool", ["dirb"]),
    "gobuster": ("3.6.0-1", 7536, "net", "Directory/file & DNS busting tool written in Go", ["gobuster"]),
    "hydra": ("9.5-3", 1024, "net", "very fast network logon cracker", ["hydra"]),
    "nikto": ("1:2.5.0+git20230114-1", 2604, "net", "web server security scanner", ["nikto"]),
    "metasploit-framework": ("6.4.34-0shark1", 498432, "net", "A framework to create and use exploits", ["msfconsole", "msfvenom"]),
    "whatweb": ("0.5.5-1", 4120, "net", "Next generation web scanner", ["whatweb"]),
    "ffuf": ("2.1.0-1", 7212, "net", "Fast web fuzzer written in Go", ["ffuf"]),
    "exploitdb": ("20241104-0shark1", 172032, "net", "Searchable Exploit Database archive", ["searchsploit"]),
    "wireshark": ("4.4.1-1", 10244, "net", "network traffic analyzer - graphical interface", ["wireshark", "tshark"]),
    "john": ("1.9.0-Jumbo-1+git20211102-0shark4", 37128, "admin", "active password cracking tool", ["john"]),
    "hashcat": ("6.2.6+ds2-1", 18240, "utils", "World's fastest and most advanced password recovery utility", ["hashcat"]),
    "aircrack-ng": ("1:1.7+git20230807-4", 3240, "net", "wireless WEP/WPA cracking utilities", ["aircrack-ng", "airmon-ng"]),
    "wordlists": ("2023.2.0", 53448, "misc", "Contains the rockyou wordlist", []),
    "apache2": ("2.4.62-3", 4120, "httpd", "Apache HTTP Server", []),
    "postgresql": ("17+266", 112, "database", "object-relational SQL database (supported version)", []),
    "mariadb-server": ("1:11.4.3-1", 88, "database", "MariaDB database server", []),
    "bluez": ("5.78-1", 4512, "admin", "Bluetooth tools and daemons", []),
    # installable extras (not installed by default)
    "cowsay": ("3.03+dfsg2-8", 92, "games", "configurable talking cow", ["cowsay"]),
    "fortune-mod": ("1:1.99.1-7.3", 128, "games", "provides fortune cookies on demand", ["fortune"]),
    "cmatrix": ("2.0-6", 52, "misc", "simulates the display from 'The Matrix'", ["cmatrix"]),
    "sl": ("5.02-1+b1", 44, "games", "Correct you if you type 'sl' by mistake", ["sl"]),
    "lolcat": ("100.0.1-3", 32, "games", "colorful `cat`", ["lolcat"]),
    "figlet": ("2.2.5-3", 412, "text", "Make large character ASCII banners out of ordinary text", ["figlet"]),
    "tor": ("0.4.8.13-1", 6624, "net", "anonymizing overlay network for TCP", ["tor"]),
    "proxychains4": ("4.17-1", 98, "net", "redirect connections through socks/http proxies", ["proxychains4", "proxychains"]),
    "bettercap": ("2.32.0-1+b14", 21840, "net", "complete, modular, portable MITM framework", []),
    "seclists": ("2024.4-0shark1", 1928704, "misc", "Collection of multiple types of security lists", []),
    "python3-pip": ("24.3.1+dfsg-1", 8240, "python", "Python package installer", []),
    "docker.io": ("26.1.5+dfsg1-4", 115632, "admin", "Linux container runtime", []),
    "libssl3t64": ("3.3.2-2", 6704, "libs", "Secure Sockets Layer toolkit - shared libraries", []),
    "libc6": ("2.40-3", 12988, "libs", "GNU C Library: Shared libraries", []),
    "zsh": ("5.9-6+b2", 2520, "shells", "shell with lots of features", []),
    "tmux": ("3.5a-1", 1152, "admin", "terminal multiplexer", []),
    "responder": ("3.1.5.0-0shark1", 2340, "net", "LLMNR/NBT-NS/mDNS Poisoner", []),
    "crackmapexec": ("5.4.0-0shark3", 9812, "net", "Swiss army knife for pentesting networks", []),
    "masscan": ("2:1.3.2+ds1-1", 660, "net", "TCP port scanner", []),
    "enum4linux": ("0.9.1-0shark2", 104, "net", "Enumerates info from Windows and Samba systems", []),
    "burpsuite": ("2024.9.4-0shark1", 612404, "net", "platform for security testing of web applications", []),
}

DEFAULT_INSTALLED = [p for p in REPO if p not in (
    "cowsay", "fortune-mod", "cmatrix", "sl", "lolcat", "figlet", "tor", "proxychains4", "bettercap",
    "seclists", "python3-pip", "docker.io", "zsh", "tmux", "responder", "crackmapexec", "masscan",
    "enum4linux", "burpsuite", "mariadb-server")]

# commands that require a package (everything else is a shell builtin / coreutils)
CMD_PACKAGE = {c: pkg for pkg, info in REPO.items() for c in info[4]}

SERVICES_DEFAULT = {
    "ssh": {"desc": "OpenBSD Secure Shell server", "active": False, "enabled": False, "pkg": "openssh-server", "port": 22, "bin": "/usr/sbin/sshd -D"},
    "apache2": {"desc": "The Apache HTTP Server", "active": False, "enabled": False, "pkg": "apache2", "port": 80, "bin": "/usr/sbin/apache2 -k start"},
    "postgresql": {"desc": "PostgreSQL RDBMS", "active": False, "enabled": False, "pkg": "postgresql", "port": 5432, "bin": "/usr/lib/postgresql/17/bin/postgres"},
    "mariadb": {"desc": "MariaDB 11.4.3 database server", "active": False, "enabled": False, "pkg": "mariadb-server", "port": 3306, "bin": "/usr/sbin/mariadbd"},
    "cron": {"desc": "Regular background program processing daemon", "active": True, "enabled": True, "pkg": "cron", "port": None, "bin": "/usr/sbin/cron -f"},
    "NetworkManager": {"desc": "Network Manager", "active": True, "enabled": True, "pkg": None, "port": None, "bin": "/usr/sbin/NetworkManager --no-daemon"},
    "networking": {"desc": "Raise network interfaces", "active": True, "enabled": True, "pkg": None, "port": None, "bin": "/sbin/ifup -a"},
    "bluetooth": {"desc": "Bluetooth service", "active": False, "enabled": False, "pkg": "bluez", "port": None, "bin": "/usr/libexec/bluetooth/bluetoothd"},
    "tor": {"desc": "Anonymizing overlay network for TCP", "active": False, "enabled": False, "pkg": "tor", "port": 9050, "bin": "/usr/bin/tor --defaults-torrc /usr/share/tor/tor-service-defaults-torrc"},
    "docker": {"desc": "Docker Application Container Engine", "active": False, "enabled": False, "pkg": "docker.io", "port": None, "bin": "/usr/sbin/dockerd -H fd://"},
    "systemd-journald": {"desc": "Journal Service", "active": True, "enabled": True, "pkg": None, "port": None, "bin": "/usr/lib/systemd/systemd-journald"},
    "lightdm": {"desc": "Light Display Manager", "active": True, "enabled": True, "pkg": None, "port": None, "bin": "/usr/sbin/lightdm"},
}

BASE_PROCS = [
    ("root", "/sbin/init splash"), ("root", "[kthreadd]"), ("root", "[rcu_gp]"), ("root", "[kworker/0:0H-events_highpri]"),
    ("root", "[ksoftirqd/0]"), ("root", "/usr/lib/systemd/systemd-journald"), ("root", "/usr/lib/systemd/systemd-udevd"),
    ("systemd+", "/usr/lib/systemd/systemd-timesyncd"), ("root", "/usr/sbin/NetworkManager --no-daemon"),
    ("message+", "/usr/bin/dbus-daemon --system --address=systemd: --nofork"), ("root", "/usr/libexec/polkitd --no-debug"),
    ("root", "/usr/sbin/cron -f"), ("root", "/usr/sbin/lightdm"), ("root", "/usr/lib/xorg/Xorg :0 -seat seat0 -auth /var/run/lightdm/root/:0"),
    ("shark", "/usr/lib/systemd/systemd --user"), ("shark", "/usr/bin/pipewire"), ("shark", "/usr/bin/wireplumber"),
    ("shark", "sharkwm --replace"), ("shark", "shark-panel"), ("shark", "/usr/libexec/gvfsd"),
    ("shark", "/usr/bin/shark-notifyd"), ("shark", "undoing-agent --daemon"),
]


def _hash_pw(pw: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(8)
    return f"$6${salt}${hashlib.sha512((salt + pw).encode()).hexdigest()[:86]}"


class System:
    def __init__(self):
        self.vfs = get_vfs()
        self.boot_time = time.time()
        self.hostname = "shark"
        self.net = {"wifi": True, "ethernet": True, "vpn": False, "tor": False, "firewall": True, "macrand": False}
        self.services = {k: dict(v) for k, v in SERVICES_DEFAULT.items()}
        self.listeners: list = []          # callables(event:str, data)
        self.next_pid = 1338
        self.procs: list[dict] = []
        self.history_global = []
        self._init_procs()
        self._load_packages()
        self.mac = "08:00:27:5a:1e:c0"
        self.crontabs: dict[str, str] = {}
        self.last_apt_update = 0.0

    # ---------------------------------------------------------- listeners
    def emit(self, event: str, data=None):
        for cb in list(self.listeners):
            try:
                cb(event, data)
            except Exception:
                pass

    # ------------------------------------------------------------- network
    def online(self) -> bool:
        return self.net.get("wifi") or self.net.get("ethernet")

    def local_ip(self) -> str:
        if not self.online():
            return "127.0.0.1"
        return "192.168.1.37" if self.net.get("ethernet") else "192.168.1.52"

    def real_local_ip(self) -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.2)
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return self.local_ip()

    # ------------------------------------------------------------ packages
    def _pkg_file(self) -> str:
        return "/var/lib/dpkg/shark-status.json"

    def _load_packages(self):
        try:
            data = json.loads(self.vfs.read_text(self._pkg_file()))
            self.installed = {k: v for k, v in data.items() if k in REPO}
        except Exception:
            self.installed = {p: REPO[p][0] for p in DEFAULT_INSTALLED}
            self.save_packages()

    def save_packages(self):
        try:
            self.vfs.mkdir("/var/lib/dpkg", parents=True)
            self.vfs.write_text(self._pkg_file(), json.dumps(self.installed, indent=1))
        except VFSError:
            pass

    def is_installed(self, pkg: str) -> bool:
        return pkg in self.installed

    def command_available(self, cmd: str) -> bool:
        pkg = CMD_PACKAGE.get(cmd)
        return pkg is None or pkg in self.installed

    # --------------------------------------------------------------- users
    def users(self) -> dict[str, dict]:
        out = {}
        try:
            text = self.vfs.read_text("/etc/passwd")
        except VFSError:
            text = "root:x:0:0:root:/root:/bin/bash\nshark:x:1000:1000:Shark,,,:/home/shark:/bin/bash\n"
        for line in text.splitlines():
            p = line.split(":")
            if len(p) >= 7:
                out[p[0]] = {"uid": int(p[2]) if p[2].isdigit() else 0, "gid": int(p[3]) if p[3].isdigit() else 0,
                             "gecos": p[4], "home": p[5], "shell": p[6]}
        return out

    def groups_db(self) -> dict[str, dict]:
        out = {}
        try:
            text = self.vfs.read_text("/etc/group")
        except VFSError:
            text = ""
        for line in text.splitlines():
            p = line.split(":")
            if len(p) >= 4:
                out[p[0]] = {"gid": int(p[2]) if p[2].isdigit() else 0,
                             "members": [m for m in p[3].split(",") if m]}
        return out

    def user_groups(self, user: str) -> list[str]:
        info = self.users().get(user)
        gdb = self.groups_db()
        res = []
        if info:
            for g, d in gdb.items():
                if d["gid"] == info["gid"]:
                    res.append(g)
        for g, d in gdb.items():
            if user in d["members"] and g not in res:
                res.append(g)
        if not res:
            res = [user]
        return res

    def gid_of(self, group: str) -> int:
        return self.groups_db().get(group, {}).get("gid", 1000)

    def check_password(self, user: str, pw: str) -> bool:
        try:
            for line in self.vfs.read_text("/etc/shadow").splitlines():
                p = line.split(":")
                if p[0] == user:
                    h = p[1]
                    if h in ("", "*", "!"):
                        return False
                    parts = h.split("$")
                    if len(parts) >= 4:
                        return _hash_pw(pw, parts[2]) == h
        except VFSError:
            pass
        return pw == {"root": "toor", "shark": "shark"}.get(user, "")

    def set_password(self, user: str, pw: str):
        lines = []
        found = False
        try:
            lines = self.vfs.read_text("/etc/shadow").splitlines()
        except VFSError:
            pass
        days = int(time.time() // 86400)
        for i, line in enumerate(lines):
            p = line.split(":")
            if p[0] == user:
                p[1] = _hash_pw(pw)
                if len(p) > 2:
                    p[2] = str(days)
                lines[i] = ":".join(p)
                found = True
        if not found:
            lines.append(f"{user}:{_hash_pw(pw)}:{days}:0:99999:7:::")
        self.vfs.write_text("/etc/shadow", "\n".join(lines) + "\n")

    # ------------------------------------------------------------ processes
    def _init_procs(self):
        pid = 1
        for user, cmd in BASE_PROCS:
            self.procs.append(self._mkproc(pid, user, cmd, tty="?"))
            pid += random.randint(1, 40) if pid > 1 else 1
        self.next_pid = max(p["pid"] for p in self.procs) + 300

    def _mkproc(self, pid, user, cmd, tty="?", stat="S"):
        t = time.localtime(self.boot_time)
        return {"pid": pid, "user": user, "cmd": cmd, "tty": tty, "stat": stat,
                "start": time.strftime("%H:%M", t), "started": time.time(),
                "vsz": random.randint(2000, 900000), "rss": random.randint(900, 180000),
                "cpu": round(random.uniform(0, 1.2), 1), "mem": round(random.uniform(0, 2.5), 1),
                "nice": 0, "gui": None}

    def spawn(self, user: str, cmd: str, tty: str = "pts/0", gui=None, stat="S") -> int:
        pid = self.next_pid
        self.next_pid += random.randint(1, 9)
        p = self._mkproc(pid, user, cmd, tty, stat)
        p["start"] = time.strftime("%H:%M")
        p["gui"] = gui
        self.procs.append(p)
        return pid

    def reap(self, pid: int):
        self.procs = [p for p in self.procs if p["pid"] != pid]

    def find_proc(self, pid: int):
        for p in self.procs:
            if p["pid"] == pid:
                return p
        return None

    def kill(self, pid: int, sig: int = 15) -> str | None:
        """Returns None on success or an error string."""
        p = self.find_proc(pid)
        if not p:
            return "No such process"
        if pid == 1 or p["cmd"].startswith("["):
            return "Operation not permitted"
        self.reap(pid)
        self.emit("kill", {"pid": pid, "gui": p.get("gui"), "sig": sig})
        return None

    def live_procs(self) -> list[dict]:
        for p in self.procs:
            p["cpu"] = round(max(0.0, p["cpu"] + random.uniform(-0.4, 0.4)), 1) if not p["cmd"].startswith("[") else 0.0
            if p["gui"]:
                p["cpu"] = round(random.uniform(0.5, 6.0), 1)
        return self.procs

    # ------------------------------------------------------------- services
    def listening(self) -> list[tuple]:
        """(proto, port, process, pid)"""
        res = [("udp", 68, "dhclient", 612), ("tcp", 631, "cupsd", 701)]
        for name, s in self.services.items():
            if s["active"] and s["port"]:
                res.append(("tcp", s["port"], name if name != "ssh" else "sshd", 900 + s["port"] % 97))
        return res


_sys: System | None = None


def get_system() -> System:
    global _sys
    if _sys is None:
        _sys = System()
    return _sys
