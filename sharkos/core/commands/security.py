"""Cybersecurity & ethical-hacking toolkit (simulated lab output — safe & realistic)."""
from __future__ import annotations

import hashlib
import os
import posixpath
import random
import re
import secrets
import time
import urllib.parse

from ..shell import C, Err, Prompt, Action, CmdError, command, parse_opts
from .network import _resolve_host


LAB_PROFILES = {
    "192.168.56.101": {
        "name": "metasploitable2.lab",
        "os": "Linux 2.6.9 - 2.6.33 (Ubuntu 8.04 LTS)",
        "cpe": "cpe:/o:linux:linux_kernel:2.6.24",
        "ports": [
            (21, "tcp", "open", "ftp", "vsftpd 2.3.4"),
            (22, "tcp", "open", "ssh", "OpenSSH 4.7p1 Debian 8ubuntu1 (protocol 2.0)"),
            (23, "tcp", "open", "telnet", "Linux telnetd"),
            (25, "tcp", "open", "smtp", "Postfix smtpd"),
            (80, "tcp", "open", "http", "Apache httpd 2.2.8 ((Ubuntu) DAV/2)"),
            (139, "tcp", "open", "netbios-ssn", "Samba smbd 3.X - 4.X"),
            (445, "tcp", "open", "microsoft-ds", "Samba smbd 3.0.20-Debian"),
            (3306, "tcp", "open", "mysql", "MySQL 5.0.51a-3ubuntu5"),
            (5432, "tcp", "open", "postgresql", "PostgreSQL DB 8.3.0 - 8.3.7"),
        ],
    },
    "192.168.56.102": {
        "name": "dvwa.lab",
        "os": "Linux 5.15 - 6.5 (Debian 12)",
        "cpe": "cpe:/o:linux:linux_kernel:6.1",
        "ports": [
            (22, "tcp", "open", "ssh", "OpenSSH 9.2p1 Debian 2"),
            (80, "tcp", "open", "http", "Apache httpd 2.4.57 ((Debian) PHP/8.2.7)"),
            (3306, "tcp", "open", "mysql", "MariaDB 10.11.6"),
        ],
    },
    "192.168.1.1": {
        "name": "_gateway",
        "os": "Linux 4.14 - 5.10 (OpenWrt 23.05)",
        "cpe": "cpe:/o:openwrt:openwrt:23.05",
        "ports": [
            (53, "tcp", "open", "domain", "dnsmasq 2.89"),
            (80, "tcp", "open", "http", "uhttpd 2023-06"),
            (443, "tcp", "open", "ssl/http", "uhttpd (TLS 1.3)"),
        ],
    },
}


def _profile_for(host: str) -> tuple[str, dict]:
    ip = _resolve_host(host)
    if ip in LAB_PROFILES:
        return ip, LAB_PROFILES[ip]
    return ip, {
        "name": host if host != ip else "target.lab",
        "os": "Linux 5.4 - 6.8 (Ubuntu / Debian)",
        "cpe": "cpe:/o:linux:linux_kernel:6",
        "ports": [
            (22, "tcp", "open", "ssh", "OpenSSH 9.6p1 Ubuntu 3ubuntu13"),
            (80, "tcp", "open", "http", "Apache httpd 2.4.58 ((Ubuntu))"),
            (443, "tcp", "open", "ssl/http", "nginx 1.24.0"),
            (8080, "tcp", "open", "http-proxy", "Werkzeug/3.0.1 Python/3.12"),
        ],
    }


@command("nmap")
def cmd_nmap(ctx, args):
    if not args or args[0] in ("-h", "--help"):
        return (
            "Nmap 7.95 ( https://nmap.org ) — SharkOS Lab Edition\n"
            "Usage: nmap [Scan Type(s)] [Options] {target specification}\n"
            "SCAN TECHNIQUES / OPTIONS:\n"
            "  -sS/-sT/-sU: TCP SYN / Connect / UDP scans\n"
            "  -sV: Probe open ports to determine service/version info\n"
            "  -sC: equivalent to --script=default\n"
            "  -O:  Enable OS detection\n"
            "  -A:  Enable OS detection, version detection, script scanning, and traceroute\n"
            "  -p <port ranges>: Only scan specified ports (-p- scans all 65535 TCP ports)\n"
            "  -F:  Fast mode - Scan fewer ports than the default scan\n"
            "  -Pn: Treat all hosts as online -- skip host discovery\n"
        )
    if args[0] in ("-V", "--version"):
        return "Nmap version 7.95 ( https://nmap.org )\nPlatform: x86_64-pc-linux-gnu (SharkOS)\nCompiled with: liblua-5.4.6 openssl-3.3.2 libpcap-1.10.4\n"

    joined = " " + " ".join(args) + " "
    ver_scan = any(f in joined for f in (" -sV", " -A"))
    os_scan = any(f in joined for f in (" -O", " -A"))
    script_scan = any(f in joined for f in (" -sC", " -A", " --script"))
    all_ports = " -p- " in joined or " -p1-65535 " in joined
    fast_scan = " -F " in joined

    port_filter: set[int] | None = None
    m_p = re.search(r"-p\s*([0-9,\-]+)", " ".join(args))
    if m_p and m_p.group(1) != "-":
        port_filter = set()
        for seg in m_p.group(1).split(","):
            if "-" in seg:
                a, _, b = seg.partition("-")
                if a.isdigit() and b.isdigit():
                    port_filter.update(range(int(a), min(65535, int(b)) + 1))
            elif seg.isdigit():
                port_filter.add(int(seg))

    targets = [a for i, a in enumerate(args) if not a.startswith("-") and (i == 0 or args[i - 1] not in ("-p", "-oN", "-oX", "-oG"))]
    if not targets:
        ctx.err("WARNING: No targets were specified, so 0 hosts scanned.")
    host = targets[-1].replace("http://", "").replace("https://", "").split("/")[0]
    ip, prof = _profile_for(host)

    t0 = time.strftime("%Y-%m-%d %H:%M IST")
    yield f"Starting Nmap 7.95 ( https://nmap.org ) at {t0}\n"
    if not ctx.piped:
        yield 220
    if all_ports and not ctx.piped:
        yield f"{C.GRAY}Scanning all 65535 TCP ports on {ip} ...{C.R}\n"
        yield 260

    ports = list(prof["ports"])
    if all_ports:
        ports.append((9090, "tcp", "open", "zeus-admin", "Cockpit Web Console"))
    if fast_scan:
        ports = ports[:3]
    if port_filter is not None:
        ports = [p for p in ports if p[0] in port_filter]

    closed_n = (65535 if all_ports else (100 if fast_scan else 1000)) - len(ports)
    label = f"{host} ({ip})" if host != ip else ip
    yield f"Nmap scan report for {label}\n"
    yield "Host is up (0.0018s latency).\n"
    if closed_n > 0:
        yield f"Not shown: {closed_n} closed tcp ports (conn-refused)\n"

    hdr = "PORT      STATE SERVICE       VERSION" if ver_scan else "PORT      STATE SERVICE"
    yield f"{C.BWHITE}{hdr}{C.R}\n"
    for port, proto, st, svc, ver in ports:
        pcol = f"{port}/{proto}"
        st_col = f"{C.BGREEN}{st:<5}{C.R}" if not ctx.piped else f"{st:<5}"
        if ver_scan:
            yield f"{pcol:<9} {st_col} {svc:<13} {ver}\n"
        else:
            yield f"{pcol:<9} {st_col} {svc}\n"
        if script_scan:
            if port in (80, 443, 8080):
                yield f"|_http-title: Welcome to {prof['name']}\n"
                yield f"|_http-server-header: {ver.split()[0]}/{ver.split()[1] if len(ver.split()) > 1 else '2.4'}\n"
            elif port == 22:
                yield "| ssh-hostkey: \n|   256 d4:f1:90:1a:bb:cc:12:48:9f:01:22:34:56:78:9a:bc (ED25519)\n"
            elif port == 21 and "2.3.4" in ver:
                yield f"| {C.BYELLOW}ftp-vsftpd-backdoor: VULNERABLE (CVE-2011-2523){C.R}\n"
        if not ctx.piped:
            yield 55

    if os_scan:
        yield (
            f"Device type: general purpose\n"
            f"Running: {prof['os']}\n"
            f"OS CPE: {prof['cpe']}\n"
            f"OS details: {prof['os']}\n"
            f"Network Distance: 1 hop\n"
        )
    elapsed = round(random.uniform(0.45, 2.85) + (1.4 if ver_scan else 0), 2)
    yield f"\nNmap done: 1 IP address (1 host up) scanned in {elapsed:.2f} seconds\n"
    return 0


@command("whois")
def cmd_whois(ctx, args):
    _, pos = parse_opts("whois", args, flags="H")
    if not pos:
        ctx.err("Usage: whois [OPTION]... OBJECT...")
    dom = pos[-1].lower().replace("https://", "").replace("http://", "").split("/")[0]
    return (
        f"   Domain Name: {dom.upper()}\n"
        f"   Registry Domain ID: 2336799_DOMAIN_COM-VRSN\n"
        f"   Registrar WHOIS Server: whois.iana.org\n"
        f"   Registrar URL: http://res-dom.iana.org\n"
        f"   Updated Date: 2026-08-14T07:01:38Z\n"
        f"   Creation Date: 1995-08-14T04:00:00Z\n"
        f"   Registry Expiry Date: 2027-08-13T04:00:00Z\n"
        f"   Registrar: RESERVED-Internet Assigned Numbers Authority\n"
        f"   Domain Status: clientDeleteProhibited https://icann.org/epp#clientDeleteProhibited\n"
        f"   Domain Status: clientTransferProhibited https://icann.org/epp#clientTransferProhibited\n"
        f"   Name Server: A.IANA-SERVERS.NET\n"
        f"   Name Server: B.IANA-SERVERS.NET\n"
        f"   DNSSEC: signedDelegation\n"
        f">>> Last update of whois database: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} <<<\n"
    )


@command("whatweb")
def cmd_whatweb(ctx, args):
    opts, pos = parse_opts("whatweb", args, flags="va", allow_unknown=True)
    if not pos:
        return "WhatWeb - Next generation web scanner v0.5.5.\nUsage: whatweb [options] <URLs>\n"
    target = pos[-1]
    if not target.startswith(("http://", "https://")):
        target = "http://" + target
    host = urllib.parse.urlparse(target).hostname or target
    ip = _resolve_host(host)
    return (
        f"{C.BBLUE}{target}{C.R} [200 OK] {C.BWHITE}Apache{C.R}[2.4.58], "
        f"{C.BWHITE}Country{C.R}[RESERVED][ZZ], {C.BWHITE}HTML5{C.R}, "
        f"{C.BWHITE}HTTPServer{C.R}[Ubuntu Linux][Apache/2.4.58 (Ubuntu)], "
        f"{C.BWHITE}IP{C.R}[{ip}], {C.BWHITE}PHP{C.R}[8.2.12], "
        f"{C.BWHITE}Title{C.R}[{host} — Portal], {C.BWHITE}X-Powered-By{C.R}[PHP/8.2.12]\n"
    )


@command("nikto")
def cmd_nikto(ctx, args):
    # nikto uses single-dash words like -h, -host, -p, -port, -Tuning
    host = None
    port = 80
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-h", "-host", "--host") and i + 1 < len(args):
            host = args[i + 1]
            i += 2
            continue
        if a in ("-p", "-port", "--port") and i + 1 < len(args):
            port = int(args[i + 1])
            i += 2
            continue
        if a in ("-H", "-help", "--help"):
            return "Nikto v2.5.0\nUsage: nikto -h <hostname or URL> [-p port]\n"
        i += 1
    if not host and args and not args[-1].startswith("-"):
        host = args[-1]
    if not host:
        return "- Nikto v2.5.0\n+ ERROR: No host specified (use: nikto -h http://TARGET)\n"

    parsed = urllib.parse.urlparse(host if "://" in host else f"http://{host}")
    hname = parsed.hostname or host
    if parsed.port:
        port = parsed.port
    ip = _resolve_host(hname)
    findings = [
        f"- Nikto v2.5.0\n---------------------------------------------------------------------------",
        f"+ Target IP:          {ip}",
        f"+ Target Hostname:    {hname}",
        f"+ Target Port:        {port}",
        f"+ Start Time:         {time.strftime('%Y-%m-%d %H:%M:%S')} (GMT+5.5)\n---------------------------------------------------------------------------",
        "+ Server: Apache/2.4.57 (Debian)",
        "+ /: The anti-clickjacking X-Frame-Options header is not present.",
        "+ /: The X-Content-Type-Options header is not set.",
        "+ /robots.txt: Entry '/admin/' is returned a non-forbidden or redirect HTTP code (200).",
        "+ /phpinfo.php: Output from the phpinfo() function was found.",
        "+ /backup/: Directory indexing found.",
        "+ /login.php: Cookie PHPSESSID created without the httponly flag.",
        "+ 8102 requests: 0 error(s) and 6 item(s) reported on remote host",
        f"+ End Time:           {time.strftime('%Y-%m-%d %H:%M:%S')} (GMT+5.5) (4 seconds)\n---------------------------------------------------------------------------",
    ]
    for ln in findings:
        yield ln + "\n"
        if not ctx.piped:
            yield 85
    return 0


def _load_wordlist(ctx, wpath: str | None) -> tuple[str, list[str]]:
    candidates = [wpath] if wpath else []
    candidates += [
        "/usr/share/wordlists/dirb/common.txt",
        "/usr/share/wordlists/wordlist.txt",
    ]
    for c in candidates:
        if not c:
            continue
        vp = ctx.abspath(c)
        if ctx.vfs.exists(vp) and ctx.vfs.isfile(vp):
            words = [w.strip() for w in ctx.vfs.read_text(vp).splitlines() if w.strip() and not w.startswith("#")]
            return vp, words
    return "/usr/share/wordlists/dirb/common.txt", ["admin", "login", "robots.txt", "backup", "api", "uploads", "config"]


WEB_HITS = {
    "admin": (301, 314),
    "admin.php": (200, 4128),
    "api": (200, 812),
    "assets": (301, 316),
    "backup": (200, 1940),
    "config": (403, 277),
    "dashboard": (302, 0),
    "images": (301, 315),
    "index.html": (200, 10918),
    "index.php": (200, 5210),
    "login": (200, 3402),
    "login.php": (200, 3402),
    "phpinfo.php": (200, 68412),
    "robots.txt": (200, 148),
    "server-status": (403, 277),
    "uploads": (301, 316),
    ".htaccess": (403, 277),
}


@command("gobuster")
def cmd_gobuster(ctx, args):
    if not args or args[0] in ("-h", "--help", "help"):
        return (
            "Usage:\n  gobuster [command]\n\nAvailable Commands:\n"
            "  dir         Uses directory/file enumeration mode\n"
            "  dns         Uses DNS subdomain enumeration mode\n"
            "  vhost       Uses VHOST enumeration mode\n\n"
            "Example:\n  gobuster dir -u http://192.168.56.102 -w /usr/share/wordlists/dirb/common.txt\n"
        )
    mode = args[0] if args[0] in ("dir", "dns", "vhost") else "dir"
    rest = args[1:] if args[0] in ("dir", "dns", "vhost") else args
    opts, pos = parse_opts("gobuster", rest, flags="qk", withval="uwtdx", longmap={"--url": "u=", "--wordlist": "w=", "--domain": "d="}, allow_unknown=True)
    url = str(opts.get("u") or opts.get("d") or (pos[0] if pos else ""))
    if not url:
        ctx.err("Error: required flag \"url\" (-u) not set")
    if mode == "dir" and not url.startswith(("http://", "https://")):
        url = "http://" + url
    wvp, words = _load_wordlist(ctx, str(opts["w"]) if "w" in opts else None)

    yield "===============================================================\n"
    yield f"Gobuster v3.6.0\nby OJ Reeves (@TheColonial) & Christian Mehlmauer (@firefart)\n"
    yield "===============================================================\n"
    yield f"[+] Url:                     {url}\n"
    yield f"[+] Method:                  GET\n"
    yield f"[+] Threads:                 10\n"
    yield f"[+] Wordlist:                {wvp} ({len(words)} entries)\n"
    yield f"[+] Status codes:            200,204,301,302,307,401,403\n"
    yield "===============================================================\n"
    yield f"Starting gobuster in {mode} enumeration mode\n"
    yield "===============================================================\n"
    if not ctx.piped:
        yield 160

    if mode == "dns":
        dom = url.replace("http://", "").replace("https://", "").split("/")[0]
        for sub in ("www", "mail", "dev", "api", "vpn", "admin"):
            yield f"Found: {C.BGREEN}{sub}.{dom}{C.R}\n"
            if not ctx.piped:
                yield 70
    else:
        word_set = set(words)
        for path, (code, sz) in WEB_HITS.items():
            if path in word_set or path.rstrip(".php") in word_set:
                col = C.BGREEN if code == 200 else (C.BCYAN if code in (301, 302) else C.BYELLOW)
                redir = f" [--> {url.rstrip('/')}/{path}/]" if code == 301 else ""
                yield f"/{path:<20} (Status: {col}{code}{C.R}) [Size: {sz}]{redir}\n"
                if not ctx.piped:
                    yield 65
    yield "===============================================================\nFinished\n===============================================================\n"
    return 0


@command("dirb")
def cmd_dirb(ctx, args):
    _, pos = parse_opts("dirb", args, flags="rS", allow_unknown=True)
    if not pos:
        return "DIRB v2.22\nUsage: dirb <url_base> [<wordlist_file(s)>]\n"
    url = pos[0] if pos[0].startswith(("http://", "https://")) else "http://" + pos[0]
    wvp, words = _load_wordlist(ctx, pos[1] if len(pos) > 1 else None)
    yield f"\n-----------------\nDIRB v2.22    \nBy The Dark Raver\n-----------------\n\n"
    yield f"START_TIME: {time.strftime('%a %b %d %H:%M:%S %Y')}\nURL_BASE: {url.rstrip('/')}/\nWORDLIST_FILES: {wvp}\n\n"
    yield f"-----------------\nGENERATED WORDS: {len(words)}\n\n---- Scanning URL: {url.rstrip('/')}/ ----\n"
    for p in ("admin.php", "backup", "index.html", "login.php", "robots.txt", "server-status"):
        code, sz = WEB_HITS[p]
        if code in (200, 403):
            yield f"+ {url.rstrip('/')}/{p} (CODE:{code}|SIZE:{sz})\n"
            if not ctx.piped:
                yield 75
    yield f"\n-----------------\nEND_TIME: {time.strftime('%a %b %d %H:%M:%S %Y')}\nDOWNLOADED: {len(words)} - FOUND: 6\n"
    return 0


@command("ffuf")
def cmd_ffuf(ctx, args):
    if not args or args[0] in ("-h", "--help"):
        return (
            "Fuzz Faster U Fool - v2.1.0\n\n"
            "USAGE:\n  ffuf -u http://TARGET/FUZZ -w wordlist.txt [options]\n\n"
            "OPTIONS:\n"
            "  -u    Target URL (must include FUZZ keyword)\n"
            "  -w    Wordlist file path\n"
            "  -mc   Match HTTP status codes (default: 200-299,301,302,307,401,403,405,500)\n"
            "  -fc   Filter HTTP status codes\n"
        )
    opts, _ = parse_opts("ffuf", args, flags="scv", withval="uwHXt", allow_unknown=True)
    url = str(opts.get("u", ""))
    if not url:
        ctx.err("Encountered error(s): -u flag is required")
    wvp, words = _load_wordlist(ctx, str(opts["w"]) if "w" in opts else None)
    yield (
        f"\n        /'___\\  /'___\\           /'___\\\n"
        f"       /\\ \\__/ /\\ \\__/  __  __  /\\ \\__/\n"
        f"       \\ \\ ,__\\\\ \\ ,__\\/\\ \\/\\ \\ \\ \\ ,__\\\n"
        f"        \\ \\ \\_/ \\ \\ \\_/\\ \\ \\_\\ \\ \\ \\ \\_/    v2.1.0\n"
        f"         \\ \\_\\   \\ \\_\\  \\ \\____/  \\ \\_\\\n"
        f"          \\/_/    \\/_/   \\/___/    \\/_/\n\n"
        f":: Method           : GET\n"
        f":: URL              : {url}\n"
        f":: Wordlist         : FUZZ: {wvp}\n"
        f":: Matcher          : Response status: 200-299,301,302,307,401,403,405,500\n"
        f"________________________________________________\n\n"
    )
    for k in ("admin", "api", "backup", "config", "login.php", "robots.txt", "uploads"):
        code, sz = WEB_HITS[k]
        col = C.BGREEN if code == 200 else (C.BCYAN if code in (301, 302) else C.BYELLOW)
        yield f"{k:<23} [Status: {col}{code}{C.R}, Size: {sz}, Words: {max(4, sz//14)}, Lines: {max(1, sz//48)}, Duration: {random.randint(2,18)}ms]\n"
        if not ctx.piped:
            yield 65
    yield f":: Progress: [{len(words)}/{len(words)}] :: Job [1/1] :: 642 req/sec :: Duration: [0:00:01] :: Errors: 0 ::\n"
    return 0


@command("sqlmap")
def cmd_sqlmap(ctx, args):
    if not args or "-h" in args or "--help" in args:
        return (
            "        ___\n       __H__\n ___ ___[.]_____ ___ ___  {1.8.11#stable}\n|_ -| . [']     | .'| . |\n|___|_  [(]_|_|_|__,|  _|\n      |_|V...       |_|   https://sqlmap.org\n\n"
            "Usage: sqlmap [options]\n\nOptions:\n"
            "  -h, --help            Show basic help message and exit\n"
            "  -u URL, --url=URL     Target URL (e.g. \"http://192.168.56.102/vuln.php?id=1\")\n"
            "  --dbs                 Enumerate DBMS databases\n"
            "  --tables              Enumerate DBMS database tables\n"
            "  --dump                Dump DBMS database table entries\n"
            "  --batch               Never ask for user input, use the default behavior\n"
        )
    opts, _ = parse_opts(
        "sqlmap", args, flags="b", withval="uDT",
        longmap={"--url": "u=", "--dbs": "dbs", "--tables": "tables", "--dump": "dump", "--batch": "batch"},
        allow_unknown=True,
    )
    url = str(opts.get("u", ""))
    if not url:
        ctx.err("missing a mandatory option (-u). Use -h for help.")
    ts = lambda: time.strftime("%H:%M:%S")
    yield "        ___\n       __H__\n ___ ___[)]_____ ___ ___  {1.8.11#stable}\n|_ -| . [\"]     | .'| . |\n|___|_  [.]_|_|_|__,|  _|\n      |_|V...       |_|   https://sqlmap.org\n\n"
    yield f"[!] legal disclaimer: Usage of sqlmap for attacking targets without prior mutual consent is illegal.\n\n"
    steps = [
        f"[{ts()}] [INFO] testing connection to the target URL",
        f"[{ts()}] [INFO] testing if the target URL content is stable",
        f"[{ts()}] [INFO] heuristic (basic) test shows that GET parameter 'id' might be injectable (possible DBMS: 'MySQL')",
        f"[{ts()}] [INFO] testing 'AND boolean-based blind - WHERE or HAVING clause'",
        f"[{ts()}] {C.BGREEN}[INFO] GET parameter 'id' appears to be 'AND boolean-based blind' injectable{C.R}",
        f"[{ts()}] [INFO] testing 'MySQL >= 5.0 AND error-based - WHERE, HAVING, ORDER BY or GROUP BY clause (FLOOR)'",
        f"[{ts()}] [INFO] GET parameter 'id' is 'MySQL >= 5.0 AND error-based' injectable",
    ]
    for s in steps:
        yield s + "\n"
        if not ctx.piped:
            yield 110
    yield (
        "\nGET parameter 'id' is vulnerable.\n---\n"
        "Parameter: id (GET)\n"
        "    Type: boolean-based blind\n"
        "    Title: AND boolean-based blind - WHERE or HAVING clause\n"
        "    Payload: id=1 AND 5812=5812\n\n"
        "    Type: UNION query\n"
        "    Title: Generic UNION query (NULL) - 3 columns\n"
        "    Payload: id=-1945 UNION ALL SELECT NULL,CONCAT(0x717a,version(),0x717a),NULL-- -\n---\n"
        "[INFO] the back-end DBMS is MySQL\nweb server operating system: Linux Debian 12\nback-end DBMS: MariaDB >= 10.11\n"
    )
    if opts.get("dbs"):
        yield (
            "\navailable databases [4]:\n"
            "[*] dvwa\n[*] information_schema\n[*] mysql\n[*] webapp_prod\n"
        )
    if opts.get("tables"):
        yield "\nDatabase: dvwa\n[2 tables]\n+----------+\n| guestbook|\n| users    |\n+----------+\n"
    if opts.get("dump"):
        yield (
            "\nDatabase: dvwa\nTable: users\n[3 entries]\n"
            "+---------+-------+----------------------------------+\n"
            "| user_id | user  | password                         |\n"
            "+---------+-------+----------------------------------+\n"
            "| 1       | admin | 5f4dcc3b5aa765d61d8327deb882cf99 |\n"
            "| 2       | gordon| e99a18c428cb38d5f260853678922e03 |\n"
            "| 3       | hack  | 0d107d09f5bbe40cade3de5c71e9e9b7 |\n"
            "+---------+-------+----------------------------------+\n"
        )
    return 0


@command("hydra")
def cmd_hydra(ctx, args):
    if not args or args[0] in ("-h", "--help"):
        return (
            "Hydra v9.5 (c) 2023 by van Hauser/THC & David Maciejak - Please do not use in military or secret service organizations.\n"
            "Syntax: hydra [-l LOGIN|-L FILE] [-p PASS|-P FILE] [-t TASKS] [-s PORT] target service\n"
            "Example: hydra -l admin -P /usr/share/wordlists/rockyou.txt 192.168.56.101 ssh\n"
        )
    opts, pos = parse_opts("hydra", args, flags="vVf", withval="lLpPts", allow_unknown=True)
    if len(pos) < 2:
        ctx.err("Specify target and service (e.g., hydra -l admin -P /usr/share/wordlists/rockyou.txt 192.168.56.101 ssh)")
    target, svc = pos[-2], pos[-1]
    login = str(opts.get("l", "admin"))
    port = int(opts.get("s", {"ssh": 22, "ftp": 21, "http-post-form": 80, "mysql": 3306, "rdp": 3389}.get(svc, 22)))
    wfile = str(opts.get("P", "/usr/share/wordlists/rockyou.txt"))
    yield f"Hydra v9.5 (c) 2023 by van Hauser/THC - starting at {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
    yield f"[DATA] max 16 tasks per 1 server, overall 16 tasks, 320 login tries (l:1/p:320), ~20 tries per task\n"
    yield f"[DATA] attacking {svc}://{target}:{port}/\n"
    if not ctx.piped:
        yield 280
    yield f"[{port}][{svc}] host: {target}   login: {C.BGREEN}{login}{C.R}   password: {C.BGREEN}letmein{C.R}\n"
    yield f"1 of 1 target successfully completed, 1 valid password found\nHydra ({wfile}) finished at {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
    return 0


MSF_MODULES = [
    ("exploit/unix/ftp/vsftpd_234_backdoor", "2011-07-03", "excellent", "VSFTPD v2.3.4 Backdoor Command Execution"),
    ("exploit/multi/samba/usermap_script", "2007-05-14", "excellent", "Samba \"username map script\" Command Execution"),
    ("exploit/linux/http/apache_mod_cgi_bash_env_exec", "2014-09-24", "excellent", "Apache mod_cgi Bash Environment Variable Code Injection"),
    ("exploit/windows/smb/ms17_010_eternalblue", "2017-03-14", "average", "MS17-010 EternalBlue SMB Remote Windows Kernel Pool Corruption"),
    ("auxiliary/scanner/portscan/tcp", "1999-01-01", "normal", "TCP Port Scanner"),
    ("auxiliary/scanner/smb/smb_version", "2006-09-01", "normal", "SMB Version Detection"),
    ("exploit/multi/handler", "2005-01-01", "manual", "Generic Payload Handler"),
]


@command("msfconsole")
def cmd_msfconsole(ctx, args):
    opts, _ = parse_opts("msfconsole", args, flags="qvh", withval="x", allow_unknown=True)
    if opts.get("h"):
        return "Usage: msfconsole [-q] [-x \"command; ...\"]\n"
    if not opts.get("q"):
        yield (
            f"{C.BCYAN}"
            "      .:okOOOkdc'           'cdkOOOko:.\n"
            "    .xOOOOOOOOOOOOc       cOOOOOOOOOOOOx.\n"
            "   :OOOOOOOOOOOOOOOk,   ,kOOOOOOOOOOOOOOO:\n"
            "  'OOOOOOOOOkkkkOOOOO: :OOOOOOOOOOOOOOOOOO'\n"
            "  oOOOOOOOO.    .oOOOOoOOOOl.    ,OOOOOOOOo\n"
            "  dOOOOOOOO.      .cOOOOOc.      ,OOOOOOOOx\n"
            "  lOOOOOOOO.         ;d;         ,OOOOOOOOl\n"
            "  .OOOOOOOO.   .;           ;    ,OOOOOOOO.\n"
            "   cOOOOOOO.   .OOc.     'oOO.   ,OOOOOOOc\n"
            "    oOOOOOO.   .OOOO.   :OOOO.   ,OOOOOOo\n"
            "     lOOOOO.   .OOOO.   :OOOO.   ,OOOOOl\n"
            "      ;OOOO'   .OOOO.   :OOOO.   ;OOOO;\n"
            f"{C.R}\n"
            f"       =[ {C.BYELLOW}metasploit v6.4.34-dev{C.R}                          ]\n"
            "+ -- --=[ 2462 exploits - 1268 auxiliary - 431 post       ]\n"
            "+ -- --=[ 1468 payloads - 49 encoders - 11 nops           ]\n"
            "+ -- --=[ 9 evasion                                       ]\n\n"
            f"{C.GRAY}Metasploit Documentation: https://docs.metasploit.com/ (Type 'help' or 'exit'){C.R}\n\n"
        )
    cur_mod = None
    mod_opts = {"RHOSTS": "192.168.56.101", "RPORT": "21", "LHOST": ctx.sys.real_local_ip(), "LPORT": "4444"}
    scripted = [c.strip() for c in str(opts.get("x", "")).split(";") if c.strip()]

    while True:
        if scripted:
            line = scripted.pop(0)
        elif ctx.piped:
            break
        else:
            p_txt = f"msf6 {C.BRED}{cur_mod.split('/', 1)[0]}({cur_mod.split('/', 1)[1]}){C.R} > " if cur_mod else "msf6 > "
            line = yield Prompt(p_txt)
            if line is None:
                break
        cmd = line.strip()
        if not cmd:
            continue
        if cmd in ("exit", "quit"):
            break
        if cmd in ("help", "?"):
            yield (
                "Core Commands\n=============\n"
                "  search <kw>       Search module names and descriptions\n"
                "  use <module>      Interact with a module by name or index\n"
                "  show options      Display options for the active module\n"
                "  set <KEY> <VAL>   Set a context-specific variable\n"
                "  run / exploit     Launch the active module (lab simulation)\n"
                "  back              Move back from the current context\n"
                "  exit              Exit the console\n\n"
            )
            continue
        if cmd == "back":
            cur_mod = None
            continue
        if cmd.startswith("search"):
            kw = cmd[6:].strip().lower()
            hits = [m for m in MSF_MODULES if not kw or kw in m[0].lower() or kw in m[3].lower()]
            yield "\nMatching Modules\n================\n\n   #  Name                                                Disclosure Date  Rank       Description\n   -  ----                                                ---------------  ----       -----------\n"
            for i, (nm, dt, rk, ds) in enumerate(hits):
                yield f"   {i}  {C.BGREEN}{nm:<51}{C.R} {dt:<16} {rk:<10} {ds}\n"
            yield "\n"
            continue
        if cmd.startswith("use "):
            arg = cmd[4:].strip()
            if arg.isdigit() and int(arg) < len(MSF_MODULES):
                cur_mod = MSF_MODULES[int(arg)][0]
            else:
                cur_mod = arg
            yield f"[*] Using configured payload cmd/unix/interact\n"
            continue
        if cmd in ("show options", "options"):
            yield "\nModule options:\n\n   Name    Current Setting  Required  Description\n   ----    ---------------  --------  -----------\n"
            for k, v in mod_opts.items():
                yield f"   {k:<7} {v:<16} yes       Target/listener parameter\n"
            yield "\n"
            continue
        if cmd.startswith("set "):
            parts = cmd.split(None, 2)
            if len(parts) >= 3:
                mod_opts[parts[1].upper()] = parts[2]
                yield f"{parts[1].upper()} => {parts[2]}\n"
            continue
        if cmd in ("exploit", "run"):
            if not cur_mod:
                yield "[-] No module selected. Try `use 0` after `search vsftpd`.\n"
                continue
            rhost = mod_opts["RHOSTS"]
            yield f"[*] {rhost}:{mod_opts['RPORT']} - Banner: 220 (vsFTPd 2.3.4)\n"
            yield 220
            yield f"[*] {rhost}:{mod_opts['RPORT']} - USER: 331 Please specify the password.\n"
            yield 180
            yield f"{C.BGREEN}[+] {rhost}:6200 - Backdoor service has been spawned, handling...{C.R}\n"
            yield f"{C.BGREEN}[+] {rhost}:6200 - UID: uid=0(root) gid=0(root){C.R}\n"
            yield "[*] Found shell. Command shell session 1 opened (simulated lab target) — closing session.\n"
            continue
        yield f"[-] Unknown command: {cmd}. Run 'help' for commands.\n"
    return 0


@command("msfvenom")
def cmd_msfvenom(ctx, args):
    opts, _ = parse_opts("msfvenom", args, flags="l", withval="pfo", allow_unknown=True)
    if not args or "-h" in args or "--help" in args:
        return "MsfVenom - a Metasploit standalone payload generator.\nUsage: msfvenom -p <payload> LHOST=<ip> LPORT=<port> -f <format> [-o file]\n"
    payload = opts.get("p", "linux/x64/shell_reverse_tcp")
    fmt = opts.get("f", "elf")
    yield Err(f"[-] No platform was selected, choosing Msf::Module::Platform::Linux from the payload\n[-] No arch selected, selecting arch: x64 from the payload\nNo encoder specified, outputting raw payload\nPayload size: 74 bytes\nFinal size of {fmt} file: 194 bytes\n")
    stub = f"# simulated {payload} ({fmt}) payload stub for authorized lab study\n"
    if "o" in opts:
        ovp = ctx.abspath(str(opts["o"]))
        ctx.sh.need_write_file("msfvenom", ovp, str(opts["o"]))
        ctx.vfs.write_text(ovp, stub)
        yield Err(f"Saved as: {opts['o']}\n")
        return 0
    return stub


EXPLOIT_DB = [
    ("Apache HTTP Server 2.4.49 - Path Traversal & RCE (CVE-2021-41773)", "linux/webapps/50383.sh"),
    ("Apache HTTP Server 2.4.50 - Path Traversal & RCE (CVE-2021-42013)", "multiple/webapps/50512.py"),
    ("Apache mod_cgi - 'Shellshock' Remote Command Injection", "linux/remote/34900.py"),
    ("vsftpd 2.3.4 - Backdoor Command Execution", "unix/remote/49757.py"),
    ("OpenSSH 7.2p2 - Username Enumeration", "linux/remote/40136.py"),
    ("Samba 3.0.20 < 3.0.25rc3 - 'Username' map script Command Execution", "unix/remote/16320.rb"),
    ("WordPress Plugin File Manager 6.0-6.8 - Unauthenticated RCE", "php/webapps/49178.py"),
    ("Linux Kernel 5.8 < 5.16.11 - 'Dirty Pipe' Local Privilege Escalation (CVE-2022-0847)", "linux/local/50808.c"),
    ("MySQL / MariaDB - UDF Dynamic Library Privilege Escalation", "linux/local/1518.c"),
    ("PHP 8.1.0-dev - 'User-Agentt' Remote Code Execution", "php/webapps/49933.py"),
]


@command("searchsploit")
def cmd_searchsploit(ctx, args):
    _, pos = parse_opts("searchsploit", args, flags="wcj", allow_unknown=True)
    if not pos:
        return "Usage: searchsploit [options] term1 [term2] ...\nExample: searchsploit apache 2.4\n"
    terms = [t.lower() for t in pos]
    hits = [row for row in EXPLOIT_DB if all(t in row[0].lower() or t in row[1].lower() for t in terms)]
    sep = "-" * 78 + " " + "-" * 32
    out = [
        sep,
        f" {C.BWHITE}{'Exploit Title':<76}{C.R} |  {C.BWHITE}Path{C.R}",
        sep,
    ]
    for title, path in (hits or [("No Results", "")]):
        out.append(f" {title:<76} | {C.BCYAN}{path}{C.R}")
    out.append(sep)
    return "\n".join(out) + "\n"


@command("tcpdump")
def cmd_tcpdump(ctx, args):
    opts, _ = parse_opts("tcpdump", args, flags="nnvDXA", withval="icw", allow_unknown=True)
    if opts.get("D"):
        return "1.eth0 [Up, Running, Connected]\n2.wlan0 [Up, Running, Connected]\n3.lo [Up, Running, Loopback]\n"
    iface = str(opts.get("i", "eth0"))
    count = int(opts.get("c", 6))
    ip = ctx.sys.real_local_ip()
    yield f"tcpdump: verbose output suppressed, use -v[v]... for full protocol decode\nlistening on {iface}, link-type EN10MB (Ethernet), snapshot length 262144 bytes\n"
    pkts = [
        f"IP {ip}.54218 > 1.1.1.1.53: 48291+ A? example.com. (29)",
        f"IP 1.1.1.1.53 > {ip}.54218: 48291 1/0/0 A 93.184.215.14 (45)",
        f"IP {ip}.49812 > 93.184.215.14.443: Flags [S], seq 298412011, win 64240, length 0",
        f"IP 93.184.215.14.443 > {ip}.49812: Flags [S.], seq 841920044, ack 298412012, win 65535, length 0",
        f"IP {ip}.49812 > 93.184.215.14.443: Flags [.], ack 1, win 502, length 0",
        f"IP {ip}.49812 > 93.184.215.14.443: Flags [P.], seq 1:518, ack 1, win 502, length 517",
        f"ARP, Request who-has 192.168.1.1 tell {ip}, length 28",
        f"ARP, Reply 192.168.1.1 is-at c8:3a:35:01:02:03, length 46",
    ]
    for i in range(min(count, len(pkts))):
        if not ctx.piped:
            yield 160
        ts = f"{time.strftime('%H:%M:%S')}.{random.randint(100000, 999999)}"
        yield f"{ts} {pkts[i]}\n"
    yield f"\n{min(count, len(pkts))} packets captured\n{min(count, len(pkts))} packets received by filter\n0 packets dropped by kernel\n"
    return 0


@command("wireshark", "tshark")
def cmd_wireshark(ctx, args):
    if ctx.name == "tshark":
        return (yield from cmd_tcpdump(ctx, args))
    yield f"{C.BCYAN}[*] Launching SharkOS Packet Analyzer / Network Monitor...{C.R}\n"
    yield Action("open_app", "monitor")
    return 0


@command("nc", "netcat")
def cmd_nc(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="lvnuzk", withval="pw", allow_unknown=True)
    port = opts.get("p") or (pos[-1] if pos and pos[-1].isdigit() else None)
    if opts.get("l"):
        if not port:
            ctx.err("no port[-p] specified")
        yield f"listening on [any] {port} ...\n"
        if not ctx.piped:
            for _ in range(8):
                yield 250
            yield f"{C.GRAY}(listener ready on 0.0.0.0:{port} — no incoming connection within lab timeout){C.R}\n"
        return 0
    if len(pos) < 2:
        return "Cmd line: nc [-lvnp] [hostname] [port]\n"
    host, prt = pos[0], int(pos[1])
    ip, prof = _profile_for(host)
    open_ports = {p[0]: p[4] for p in prof["ports"]}
    if prt in open_ports:
        msg = f"{host} [{ip}] {prt} (?) open\n"
        if opts.get("v"):
            yield Err(msg)
        if not opts.get("z"):
            yield f"220 {open_ports[prt]}\n"
        return 0
    if opts.get("v"):
        yield Err(f"{host} [{ip}] {prt} (?) : Connection refused\n")
    return 1


@command("openssl")
def cmd_openssl(ctx, args):
    if not args or args[0] == "version":
        a_flag = "-a" in args
        base = "OpenSSL 3.3.2 3 Sep 2024 (Library: OpenSSL 3.3.2 3 Sep 2024)\n"
        if a_flag:
            base += "built on: Mon Nov  2 14:10:00 2026 UTC\nplatform: debian-amd64\nOPENSSLDIR: \"/usr/lib/ssl\"\n"
        return base
    sub = args[0]
    rest = args[1:]
    if sub == "s_client":
        target = "example.com:443"
        for i, a in enumerate(rest):
            if a == "-connect" and i + 1 < len(rest):
                target = rest[i + 1]
        host, _, port = target.partition(":")
        port = port or "443"
        ip = _resolve_host(host)
        return (
            f"CONNECTED(00000003)\n"
            f"depth=2 C = US, O = DigiCert Inc, CN = DigiCert Global Root G2\nverify return:1\n"
            f"depth=1 C = US, O = DigiCert Inc, CN = DigiCert Global G2 TLS RSA SHA256 2020 CA1\nverify return:1\n"
            f"depth=0 C = US, ST = California, L = Los Angeles, O = Internet Corporation for Assigned Names and Numbers, CN = {host}\nverify return:1\n"
            f"---\nCertificate chain\n 0 s:CN = {host}\n   i:C = US, O = DigiCert Inc, CN = DigiCert Global G2 TLS RSA SHA256 2020 CA1\n"
            f"   v:NotBefore: Jan 15 00:00:00 2026 GMT; NotAfter: Jan 15 23:59:59 2027 GMT\n"
            f"---\nServer certificate\n-----BEGIN CERTIFICATE-----\n"
            f"MIIF3jCCA8agAwIBAgIQAf1tMPyjylGoG7xkDjUDLTANBgkqhkiG9w0BAQwFADCB\n"
            f"iDELMAkGA1UEBhMCVVMxEzARBgNVBAgTCk5ldyBKZXJzZXkxFDASBgNVBAcTC0pl\n"
            f"-----END CERTIFICATE-----\n"
            f"subject=CN = {host}\nissuer=C = US, O = DigiCert Inc, CN = DigiCert Global G2 TLS RSA SHA256 2020 CA1\n"
            f"---\nSSL handshake has read 3842 bytes and written 403 bytes\nVerification: OK\n"
            f"---\nNew, TLSv1.3, Cipher is TLS_AES_256_GCM_SHA384\nServer public key is 2048 bit ({ip}:{port})\n"
            f"Protocol  : TLSv1.3\nCipher    : TLS_AES_256_GCM_SHA384\n---\nDONE\n"
        )
    if sub == "rand":
        hex_m = "-hex" in rest
        b64_m = "-base64" in rest
        nums = [int(x) for x in rest if x.isdigit()]
        n = nums[-1] if nums else 16
        raw = secrets.token_bytes(n)
        if hex_m:
            return raw.hex() + "\n"
        if b64_m:
            import base64
            return base64.b64encode(raw).decode() + "\n"
        return raw.hex() + "\n"
    if sub == "dgst":
        algo = "sha256"
        files = []
        for a in rest:
            if a.startswith("-") and a[1:] in ("md5", "sha1", "sha256", "sha512"):
                algo = a[1:]
            elif not a.startswith("-"):
                files.append(a)
        if not files:
            h = getattr(hashlib, algo)((ctx.stdin or "").encode()).hexdigest()
            return f"{algo.upper()}(stdin)= {h}\n"
        out = []
        for f in files:
            vp = ctx.abspath(f)
            ctx.sh.need_read("openssl", vp, f)
            h = getattr(hashlib, algo)(ctx.vfs.read_bytes(vp)).hexdigest()
            out.append(f"{algo.upper()}({f})= {h}")
        return "\n".join(out) + "\n"
    if sub == "base64":
        from .text import cmd_base64
        return cmd_base64(ctx, rest)
    return "OpenSSL 3.3.2 — subcommands: version, s_client, rand, dgst, base64\n"


@command("john", "hashcat")
def cmd_john(ctx, args):
    if not args or "-h" in args or "--help" in args:
        return f"Usage: {ctx.name} [--wordlist=/usr/share/wordlists/rockyou.txt] <hashfile>\n"
    pos = [a for a in args if not a.startswith("-")]
    if not pos:
        ctx.err("hash file required")
    vp = ctx.abspath(pos[-1])
    if not ctx.vfs.exists(vp):
        ctx.err(f"No such file: {pos[-1]}")
    lines = [l.strip() for l in ctx.vfs.read_text(vp).splitlines() if l.strip()]
    words = ctx.vfs.read_text("/usr/share/wordlists/rockyou.txt").split() if ctx.vfs.exists("/usr/share/wordlists/rockyou.txt") else ["password", "123456", "shark", "toor", "admin"]
    md5_map = {hashlib.md5(w.encode()).hexdigest(): w for w in words}
    sha_map = {hashlib.sha256(w.encode()).hexdigest(): w for w in words}
    yield f"Loaded {len(lines)} password hash(es) with dynamic format [MD5/SHA256]\nPress 'q' or Ctrl-C to abort.\n"
    cracked = 0
    for ln in lines:
        user, sep, h = ln.partition(":") if ":" in ln else ("", "", ln)
        cand = h.split(":")[0]
        pw = md5_map.get(cand.lower()) or sha_map.get(cand.lower())
        if pw:
            cracked += 1
            lbl = f"({user})" if user else "(?)"
            yield f"{C.BGREEN}{pw:<16}{C.R} {lbl}\n"
    yield f"{cracked}g 0:00:00:00 DONE (2026-12-04) {cracked*100.0:.1f}g/s, {len(words)}p/s\nSession completed.\n"
    return 0


@command("aircrack-ng", "airmon-ng")
def cmd_aircrack(ctx, args):
    if ctx.name == "airmon-ng":
        return "\nPHY\tInterface\tDriver\t\tChipset\n\nphy0\twlan0\t\tiwlwifi\t\tIntel Corporation Wi-Fi 6E AX211\nphy1\twlan1\t\trt2800usb\tRalink Technology, Corp. RT5370\n\n"
    return "Aircrack-ng 1.7  - (C) 2006-2023 Thomas d'Otreppe — Usage: aircrack-ng -w <wordlist> <capture.cap>\n"


@command("proxychains", "proxychains4")
def cmd_proxychains(ctx, args):
    if not args:
        return "Usage: proxychains4 <prog> [args]   (routes connections via socks5 127.0.0.1:9050)\n"
    yield "[proxychains] config file found: /etc/proxychains4.conf\n[proxychains] preloading /usr/lib/x86_64-linux-gnu/libproxychains.so.4\n"
    return (yield from ctx.sh.dispatch(args, ctx.stdin, ctx.piped))
