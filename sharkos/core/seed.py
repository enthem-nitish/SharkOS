"""Populates the sandboxed ./sharkfs directory with a realistic Linux tree."""
from __future__ import annotations

import random
import time

from .vfs import get_vfs, VFSError
from .system import KERNEL, REPO, _hash_pw

SEED_VERSION = "sharkos-seed-4"

PASSWD = """root:x:0:0:root:/root:/usr/bin/bash
daemon:x:1:1:daemon:/usr/sbin:/usr/sbin/nologin
bin:x:2:2:bin:/bin:/usr/sbin/nologin
sys:x:3:3:sys:/dev:/usr/sbin/nologin
sync:x:4:65534:sync:/bin:/bin/sync
games:x:5:60:games:/usr/games:/usr/sbin/nologin
man:x:6:12:man:/var/cache/man:/usr/sbin/nologin
mail:x:8:8:mail:/var/mail:/usr/sbin/nologin
www-data:x:33:33:www-data:/var/www:/usr/sbin/nologin
nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin
systemd-network:x:998:998:systemd Network Management:/:/usr/sbin/nologin
messagebus:x:100:107::/nonexistent:/usr/sbin/nologin
sshd:x:105:65534::/run/sshd:/usr/sbin/nologin
postgres:x:118:126:PostgreSQL administrator,,,:/var/lib/postgresql:/bin/bash
shark:x:1000:1000:Shark,,,:/home/shark:/usr/bin/bash
"""

GROUP = """root:x:0:
daemon:x:1:
bin:x:2:
sys:x:3:
adm:x:4:shark
tty:x:5:
disk:x:6:
lp:x:7:
mail:x:8:
www-data:x:33:
sudo:x:27:shark
audio:x:29:shark
dip:x:30:shark
video:x:44:shark
plugdev:x:46:shark
users:x:100:shark
netdev:x:106:shark
wireshark:x:121:shark
bluetooth:x:113:shark
scanner:x:115:shark
kaboxer:x:131:shark
shadow:x:42:
nogroup:x:65534:
shark:x:1000:
"""

OS_RELEASE = """PRETTY_NAME="SharkOS GNU/Linux Rolling"
NAME="SharkOS GNU/Linux"
VERSION_ID="2026.4"
VERSION="2026.4"
VERSION_CODENAME=hammerhead
ID=sharkos
ID_LIKE=debian
HOME_URL="https://www.sharkos.org/"
SUPPORT_URL="https://forums.sharkos.org/"
BUG_REPORT_URL="https://bugs.sharkos.org/"
ANSI_COLOR="1;34"
BUILD_ID="undoing"
"""

MOTD = """
The programs included with the SharkOS GNU/Linux system are free software;
the exact distribution terms for each program are described in the
individual files in /usr/share/doc/*/copyright.

SharkOS GNU/Linux comes with ABSOLUTELY NO WARRANTY, to the extent
permitted by applicable law.  Powered by Undoing.
"""

BASHRC = r"""# ~/.bashrc: executed by bash(1) for non-login shells.
# SharkOS default configuration - powered by Undoing

# don't put duplicate lines or lines starting with space in the history.
HISTCONTROL=ignoreboth
HISTSIZE=1000
HISTFILESIZE=2000

# colored GCC warnings and errors
export GCC_COLORS='error=01;31:warning=01;35:note=01;36:caret=01;32:locus=01:quote=01'
export EDITOR=nano

# some more ls aliases
alias ll='ls -l'
alias la='ls -A'
alias l='ls -CF'
alias grep='grep --color=auto'
alias ..='cd ..'
alias update='sudo apt update && sudo apt upgrade'
"""

PROFILE = """# ~/.profile: executed by the command interpreter for login shells.
if [ -n "$BASH_VERSION" ]; then
    if [ -f "$HOME/.bashrc" ]; then
        . "$HOME/.bashrc"
    fi
fi
if [ -d "$HOME/.local/bin" ] ; then
    PATH="$HOME/.local/bin:$PATH"
fi
"""

ROCKYOU = """123456 12345 123456789 password iloveyou princess 1234567 rockyou 12345678 abc123 nicole daniel babygirl
monkey lovely jessica 654321 michael ashley qwerty 111111 iloveu 000000 michelle tigger sunshine chocolate
password1 soccer anthony friends butterfly purple angel jordan liverpool justin loveme fuckyou 123123
football secret andrea carlos jennifer joshua bubbles 1234567890 superman hannah amanda loveyou pretty
basketball andrew angels tweety flower playboy hello elizabeth hottie tinkerbell charlie samantha barbie
chelsea lovers teamo jasmine brandon 666666 shadow melissa eminem matthew robert danielle forever family
jonathan 987654321 computer whatever dragon vanessa cookie naruto summer sweety spongebob joseph junior
softball taylor yellow daniela lauren mickey princesa alexandra alexis jesus estrella miguel william
thomas beautiful mylove angela poohbear patrick iloveme sakura adrian alexander destiny christian 121212
sayang america dancer monica richard 112233 princess1 555555 diamond carolina steven rangers louise orange
789456 999999 shorty 11111 nathan snoopy gabriel hunter cherry killer sandra alejandro buster george
brittany alejandra patricia rachel tequiero 7777777 cheese 159753 arsenal dolphin antonio heather david
ginger stephanie peanut blink182 sweetie 222222 beauty 987654 victoria honey 00000 fernando pokemon maggie
corazon chicken pepper cristina rainbow kisses manuel myspace rebelde angel1 ricardo babygurl heaven
55555 baseball martin greenday november alyssa madison mother 123321 123abc mahalkita batman september
december morgan mariposa maria gabriela iloveyou2 bailey jeremy pamela kimberly gemini shannon pictures
asshole sophie jessie hellokitty claudia babygirl1 angelica austin mahalko victor horses tiffany mariana
eduardo andres courtney booboo kissme harley ronaldo iloveyou1 precious october inuyasha peaches veronica
chris 888888 adriana cutie james banana prince friend jesus1 crystal celtic zxcvbnm edward oliver diana
samsung freedom angelo kenneth master scooby carmen 456789 sebastian rebecca jackie spiderman christopher
karina johnny hotmail 0123456789 school barcelona august orlando samuel cameron slipknot cutiepie monkey1
50cent bonita kevin bitch maganda babyboy casper brenda adidas kitten karen mustang isabel natalie cuteako
javier 789456123 123654 sarah bowwow portugal laura 777777 marvin denise tigers volleyball jasper rockstar
january fuckoff alicia nicholas flowers cristian tintin bianca chrisbrown chester 101010 smokey silver
internet sweet strawberry garfield dennis panget francis cassie benfica love123 696969 asdfgh lollipop
olivia cancer camila qwertyuiop superstar harrypotter ihateyou charles monique midnight vincent christine
apples scorpio jordan23 lorena andreea mercedes katherine charmed abigail rafael icecream mexico brianna
nirvana aaliyah pookie johncena lovelove fucker abcdef benjamin 131313 gangsta brooke 333333 hiphop aaaaaa
mybaby sergio welcome metallica julian travis myspace1 babyblue sabrina michael1 jeffrey stephen love
dakota catherine badboy fernanda westlife blondie sasuke smiley jackson simple melanie steaua dolphins
roberto fluffy teresa piglet ronald slideshow asdfghjkl minnie newyork jason raymond santiago jayson
88888888 5201314 jerome gandako muffin gatita babyko 246810 sweetheart chivas ladybug kitty popcorn alberto
valeria cookies leslie jenny nicole1 12345678910 leonardo jayjay liliana dexter sexygirl 232323 amores
rockon christ babydoll anthony1 marcus bitch1 fatima miamor lover chris1 single eeyore lalala 252525
scorpion snickers kayla toor admin letmein shark sharkos undoing hacker kali
"""

DIRB_COMMON = """.bash_history .git .git/HEAD .htaccess .htpasswd .svn .env admin admin.php administrator api assets
backup backups bin blog cache cgi-bin config console css dashboard data db debug default demo dev docs download
downloads error files forum ftp help home images img include includes index index.html index.php info install js
lib login logout logs mail manager media members old panel phpinfo.php phpmyadmin portal private robots.txt
search secret server-status shop sitemap.xml sql static stats status system temp test tmp upload uploads user
users vendor web webadmin wp-admin wp-content wp-includes wp-login.php xmlrpc.php"""

SUBDOMAINS = "www mail ftp localhost webmail smtp pop ns1 webdisk ns2 cpanel whm autodiscover autoconfig m imap test ns blog pop3 dev www2 admin forum news vpn ns3 mail2 new mysql old lists support mobile mx static docs beta shop sql secure demo cp calendar wiki web media email images img www1 intranet portal video sip dns2 api cdn stats dns1 ns4 www3 dns search staging server mx1 chat"

HELLO_SH = """#!/bin/bash
# hello.sh - your first SharkOS script
NAME="Shark"
echo "Hello, $NAME! Welcome to SharkOS."
echo "Today is $(date +%A)."
echo "You are logged in as: $(whoami)"
for i in 1 2 3; do
    echo "  counting... $i"
done
echo "Done."
"""

RECON_SH = """#!/bin/bash
# recon.sh - quick lab reconnaissance (authorized targets only!)
TARGET=${1:-192.168.1.1}
echo "[*] Starting recon on $TARGET"
whois example.com | head -n 5
nmap -F $TARGET
echo "[+] Recon finished"
"""

BACKUP_SH = """#!/bin/bash
# backup.sh - archive the Documents folder
STAMP=$(date +%Y%m%d)
tar -czf ~/backup-$STAMP.tar.gz ~/Documents
echo "Backup written to ~/backup-$STAMP.tar.gz"
"""

SYSINFO_SH = """#!/bin/bash
echo "==== System info ===="
echo "Host:   $(hostname)"
echo "Kernel: $(uname -r)"
echo "Uptime: $(uptime -p)"
if [ -d /home/shark ]; then
    echo "Home directory exists"
fi
"""

EXPLOIT_PY = '''#!/usr/bin/env python3
"""Proof-of-concept skeleton for lab use only."""
import socket
import sys

TARGET = sys.argv[1] if len(sys.argv) > 1 else "10.10.10.5"
PORT = 9999

def main():
    payload = b"A" * 2003 + b"\\xaf\\x11\\x50\\x62" + b"\\x90" * 16
    print(f"[*] Sending {len(payload)} bytes to {TARGET}:{PORT}")
    with socket.create_connection((TARGET, PORT), timeout=5) as s:
        s.send(b"TRUN /.:/" + payload)
    print("[+] Done")

if __name__ == "__main__":
    main()
'''

REPORT_MD = """# Penetration Test Report - ACME Lab

**Tester:** shark
**Scope:** 192.168.56.0/24 (lab network, written authorization on file)

## Executive Summary
Three high severity issues were identified on the lab web server.

## Findings
| ID | Title                          | Severity |
|----|--------------------------------|----------|
| 1  | SQL injection in /login.php    | High     |
| 2  | Directory listing on /backup   | Medium   |
| 3  | Outdated Apache 2.4.49         | High     |

## Recommendations
- Use prepared statements.
- Disable `Options Indexes`.
- Patch Apache to the latest release.
"""

LOG_TXT = """2026-12-04 09:00:01 INFO  service started
2026-12-04 09:00:03 INFO  listening on 0.0.0.0:8080
2026-12-04 09:12:44 WARN  slow query took 2.3s
2026-12-04 09:13:02 ERROR database connection refused
2026-12-04 09:13:05 INFO  retrying connection
2026-12-04 09:13:07 INFO  database connected
2026-12-04 10:01:19 ERROR failed login for user admin from 10.0.0.66
2026-12-04 10:01:21 ERROR failed login for user admin from 10.0.0.66
2026-12-04 10:01:23 WARN  account admin temporarily locked
2026-12-04 11:30:00 INFO  backup completed
2026-12-04 12:45:10 error disk usage at 91%
2026-12-04 13:00:00 INFO  health check ok
"""

FRUITS = "apple\napple\nbanana\ncherry\ncherry\ncherry\napple\nmango\nbanana\nkiwi\n"
NUMBERS = "42\n7\n1000\n3\n89\n15\n256\n7\n64\n1\n"
DATA_CSV = """id,name,role,city
1,shark,pentester,Mumbai
2,alice,admin,Delhi
3,bob,developer,Pune
4,eve,analyst,Bengaluru
5,mallory,redteam,Hyderabad
"""

A_TXT = "line one\nline two\nline three\nshared line\n"
B_TXT = "line one\nline 2\nline three\nshared line\nnew line\n"

NOTES = """SharkOS notes
=============
- Practice the basics: pwd, ls -la, cd, cat, mkdir -p a/b/c
- Try: nmap -sV 192.168.1.1   (lab targets only)
- Pipes:  ps aux | grep python    history | tail -20
- Archive: tar -czvf docs.tar.gz Documents/
- Become root: sudo su   (password: shark)
- Read manuals: man nmap   /   nmap --help
"""

README = """# Welcome to SharkOS
Powered by **Undoing**.

SharkOS is a Linux-style security playground. Everything you do in the terminal
happens inside the sandboxed virtual filesystem, so experiment freely.

Default credentials
-------------------
  user: shark   password: shark
  root:         password: toor

Useful commands: help, neofetch, man <cmd>, ls -la, tree, apt list --installed
"""

TODO = "[x] install SharkOS\n[ ] learn 150 linux commands\n[ ] finish lab report\n[ ] practice nmap scans\n[ ] root the CTF box\n"
TARGETS = "# authorized lab targets\n192.168.56.101  metasploitable2\n192.168.56.102  dvwa.lab\n10.10.10.5      vulnserver\nscanme.nmap.org  (public test host, allowed by nmap.org)\n"
PAYLOAD = "<script>alert(document.domain)</script>\n' OR '1'='1' -- -\n{{7*7}}\n../../../../etc/passwd\n"

SYSLOG_LINES = [
    "systemd[1]: Started Session 2 of User shark.",
    "NetworkManager[733]: <info>  [1733300000.1234] device (eth0): state change: ip-config -> activated",
    "kernel: [    1.337000] e1000: eth0 NIC Link is Up 1000 Mbps Full Duplex, Flow Control: RX",
    "systemd[1]: Starting Daily apt download activities...",
    "CRON[1402]: (root) CMD (command -v debian-sa1 > /dev/null && debian-sa1 1 1)",
    "systemd[1]: Finished Daily apt download activities.",
    "dbus-daemon[612]: [system] Successfully activated service 'org.freedesktop.nm_dispatcher'",
    "sharkwm[1119]: compositor: glow shaders compiled (neon pipeline ready)",
    "undoing-agent[1203]: heartbeat ok",
    "kernel: [  842.112003] audit: type=1400 apparmor=\"STATUS\" operation=\"profile_load\"",
]

AUTH_LINES = [
    "sshd[2211]: Failed password for invalid user admin from 10.0.0.66 port 51234 ssh2",
    "sshd[2211]: Failed password for invalid user admin from 10.0.0.66 port 51236 ssh2",
    "sudo:    shark : TTY=pts/0 ; PWD=/home/shark ; USER=root ; COMMAND=/usr/bin/apt update",
    "sudo: pam_unix(sudo:session): session opened for user root(uid=0) by shark(uid=1000)",
    "lightdm: pam_unix(lightdm-greeter:session): session opened for user lightdm",
    "sshd[2301]: Accepted publickey for shark from 192.168.1.20 port 40112 ssh2",
]

STUB_BIN = "\x7fELF\x02\x01\x01\x00" + "\x00" * 8 + "SharkOS binary stub: {name}\nGLIBC_2.34\n/lib64/ld-linux-x86-64.so.2\n"


def _write(vfs, path, content, overwrite=False):
    try:
        if overwrite or not vfs.exists(path):
            parent = path.rsplit("/", 1)[0] or "/"
            vfs.mkdir(parent, parents=True)
            vfs.write_text(path, content)
    except VFSError:
        pass


def seed_filesystem(command_names: list[str] | None = None, force: bool = False):
    vfs = get_vfs()
    first = force or not vfs.exists("/etc/sharkos-seed") or vfs.read_text("/etc/sharkos-seed").strip() != SEED_VERSION
    for d in ["/boot/grub", "/dev", "/proc", "/sys", "/run", "/etc/apt", "/etc/ssh", "/etc/network", "/etc/apache2",
              "/etc/cron.d", "/home/shark", "/root", "/tmp", "/mnt", "/media", "/opt", "/srv",
              "/usr/bin", "/usr/sbin", "/usr/lib", "/usr/local/bin", "/usr/share/wordlists/dirb", "/usr/share/doc",
              "/var/log/apache2", "/var/www/html", "/var/lib/dpkg", "/var/spool/cron/crontabs", "/var/tmp", "/var/cache/apt"]:
        try:
            vfs.mkdir(d, parents=True)
        except VFSError:
            pass
    home_dirs = ["Desktop", "Documents", "Downloads", "Music", "Pictures", "Videos", "Public", "Templates",
                 "tools", "scripts", ".config", ".local/bin", ".ssh"]
    for d in home_dirs:
        try:
            vfs.mkdir(f"/home/shark/{d}", parents=True)
        except VFSError:
            pass

    ow = first
    # ---------------------------------------------------------------- /etc
    _write(vfs, "/etc/passwd", PASSWD, ow)
    _write(vfs, "/etc/group", GROUP, ow)
    if ow or not vfs.exists("/etc/shadow"):
        days = int(time.time() // 86400)
        sh = [f"root:{_hash_pw('toor')}:{days}:0:99999:7:::"]
        for u in ["daemon", "bin", "sys", "sync", "games", "man", "mail", "www-data", "nobody",
                  "systemd-network", "messagebus", "sshd", "postgres"]:
            sh.append(f"{u}:*:{days}:0:99999:7:::")
        sh.append(f"shark:{_hash_pw('shark')}:{days}:0:99999:7:::")
        _write(vfs, "/etc/shadow", "\n".join(sh) + "\n", True)
    _write(vfs, "/etc/hostname", "shark\n", ow)
    _write(vfs, "/etc/hosts", "127.0.0.1\tlocalhost\n127.0.1.1\tshark\n\n::1\t\tlocalhost ip6-localhost ip6-loopback\nff02::1\t\tip6-allnodes\nff02::2\t\tip6-allrouters\n\n192.168.56.101\tmetasploitable2\n192.168.56.102\tdvwa.lab\n", ow)
    _write(vfs, "/etc/os-release", OS_RELEASE, ow)
    _write(vfs, "/etc/issue", "SharkOS GNU/Linux Rolling \\n \\l\n\n", ow)
    _write(vfs, "/etc/motd", MOTD, ow)
    _write(vfs, "/etc/resolv.conf", "# Generated by NetworkManager\nsearch lan\nnameserver 192.168.1.1\nnameserver 1.1.1.1\n", ow)
    _write(vfs, "/etc/fstab", "# <file system>                           <mount point> <type> <options>          <dump> <pass>\nUUID=7b1c4f0e-5a2d-4e1d-9a6f-1c0de5ec0ded  /             ext4   errors=remount-ro  0      1\nUUID=4E2A-1F3C                             /boot/efi     vfat   umask=0077         0      1\nUUID=c0ffee00-beef-4bad-a55e-5ca1ab1e0000  none          swap   sw                 0      0\n", ow)
    _write(vfs, "/etc/crontab", "SHELL=/bin/sh\nPATH=/usr/local/sbin:/usr/local/bin:/sbin:/bin:/usr/sbin:/usr/bin\n\n# m h dom mon dow user\tcommand\n17 *\t* * *\troot\tcd / && run-parts --report /etc/cron.hourly\n25 6\t* * *\troot\ttest -x /usr/sbin/anacron || run-parts --report /etc/cron.daily\n", ow)
    _write(vfs, "/etc/shells", "# /etc/shells: valid login shells\n/bin/sh\n/usr/bin/sh\n/bin/bash\n/usr/bin/bash\n/bin/rbash\n/usr/bin/zsh\n", ow)
    _write(vfs, "/etc/apt/sources.list", "# See https://www.sharkos.org/docs/general-use/sharkos-linux-sources-list/\ndeb http://http.sharkos.org/sharkos sharkos-rolling main contrib non-free non-free-firmware\n# deb-src http://http.sharkos.org/sharkos sharkos-rolling main contrib non-free non-free-firmware\n", ow)
    _write(vfs, "/etc/ssh/sshd_config", "Include /etc/ssh/sshd_config.d/*.conf\n#Port 22\n#ListenAddress 0.0.0.0\nPermitRootLogin prohibit-password\nPubkeyAuthentication yes\nPasswordAuthentication yes\nKbdInteractiveAuthentication no\nUsePAM yes\nX11Forwarding yes\nPrintMotd no\nAcceptEnv LANG LC_*\nSubsystem\tsftp\t/usr/lib/openssh/sftp-server\n", ow)
    _write(vfs, "/etc/network/interfaces", "# interfaces(5) file used by ifup(8) and ifdown(8)\nsource /etc/network/interfaces.d/*\n\nauto lo\niface lo inet loopback\n", ow)
    _write(vfs, "/etc/sudoers", "Defaults\tenv_reset\nDefaults\tsecure_path=\"/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\"\nroot\tALL=(ALL:ALL) ALL\n%sudo\tALL=(ALL:ALL) ALL\n@includedir /etc/sudoers.d\n", ow)
    _write(vfs, "/etc/profile", "# /etc/profile: system-wide .profile file for the Bourne shell\nif [ \"$(id -u)\" -eq 0 ]; then\n  PATH=\"/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\"\nelse\n  PATH=\"/usr/local/bin:/usr/bin:/bin:/usr/local/games:/usr/games\"\nfi\nexport PATH\n", ow)
    _write(vfs, "/etc/timezone", "Asia/Kolkata\n", ow)
    _write(vfs, "/etc/machine-id", "5ba7c0de0f1e4b8c9a2d7e6f00dfeed5\n", ow)
    _write(vfs, "/etc/apache2/apache2.conf", "ServerRoot \"/etc/apache2\"\nMutex file:${APACHE_LOCK_DIR} default\nTimeout 300\nKeepAlive On\nUser ${APACHE_RUN_USER}\nGroup ${APACHE_RUN_GROUP}\nErrorLog ${APACHE_LOG_DIR}/error.log\nLogLevel warn\nIncludeOptional sites-enabled/*.conf\n", ow)
    _write(vfs, "/etc/sharkos-seed", SEED_VERSION + "\n", True)

    # ---------------------------------------------------------------- /boot
    _write(vfs, "/boot/vmlinuz-" + KERNEL, STUB_BIN.format(name="vmlinuz"), ow)
    _write(vfs, "/boot/initrd.img-" + KERNEL, STUB_BIN.format(name="initrd"), ow)
    _write(vfs, "/boot/grub/grub.cfg", f"set default=\"0\"\nset timeout=5\nmenuentry 'SharkOS GNU/Linux' {{\n\tlinux /boot/vmlinuz-{KERNEL} root=UUID=7b1c4f0e ro quiet splash\n\tinitrd /boot/initrd.img-{KERNEL}\n}}\n", ow)

    # ---------------------------------------------------------------- /usr
    _write(vfs, "/usr/share/wordlists/rockyou.txt", "\n".join(ROCKYOU.split()) + "\n", ow)
    _write(vfs, "/usr/share/wordlists/dirb/common.txt", "\n".join(DIRB_COMMON.split()) + "\n", ow)
    _write(vfs, "/usr/share/wordlists/subdomains.txt", "\n".join(SUBDOMAINS.split()) + "\n", ow)
    _write(vfs, "/usr/share/wordlists/wordlist.txt", "\n".join(DIRB_COMMON.split()) + "\n", ow)
    for name in sorted(set(command_names or [])):
        if name and name.isidentifier() or (name and all(c.isalnum() or c in "-_.+" for c in name)):
            target = "/usr/sbin/" + name if name in ("useradd", "userdel", "usermod", "fdisk", "blkid", "mkfs",
                                                     "iptables", "reboot", "shutdown", "sshd", "tcpdump") else "/usr/bin/" + name
            _write(vfs, target, STUB_BIN.format(name=name), False)

    # ---------------------------------------------------------------- /var
    rnd = random.Random(1337)
    stamp = time.strftime("%b %d")
    sys_lines = [f"{stamp} {8 + i // 6:02d}:{rnd.randint(0, 59):02d}:{rnd.randint(0, 59):02d} shark {l}"
                 for i, l in enumerate(SYSLOG_LINES * 3)]
    _write(vfs, "/var/log/syslog", "\n".join(sys_lines) + "\n", ow)
    _write(vfs, "/var/log/auth.log", "\n".join(f"{stamp} 10:{i * 7:02d}:1{i} shark {l}" for i, l in enumerate(AUTH_LINES)) + "\n", ow)
    _write(vfs, "/var/log/kern.log", "\n".join(l for l in sys_lines if "kernel" in l) + "\n", ow)
    _write(vfs, "/var/log/dpkg.log", "\n".join(f"2026-11-28 14:{i:02d}:00 status installed {p}:amd64 {REPO[p][0]}" for i, p in enumerate(list(REPO)[:30])) + "\n", ow)
    acc = []
    for i in range(40):
        ip = f"10.0.0.{rnd.randint(2, 254)}"
        path = rnd.choice(["/", "/index.html", "/login.php", "/admin", "/robots.txt", "/wp-login.php", "/backup/", "/api/v1/users"])
        code = rnd.choice([200, 200, 200, 301, 403, 404, 404, 500])
        acc.append(f'{ip} - - [04/Dec/2026:09:{i:02d}:{rnd.randint(0, 59):02d} +0530] "GET {path} HTTP/1.1" {code} {rnd.randint(200, 9000)} "-" "Mozilla/5.0 (X11; Linux x86_64)"')
    _write(vfs, "/var/log/apache2/access.log", "\n".join(acc) + "\n", ow)
    _write(vfs, "/var/log/apache2/error.log", "[Wed Dec 04 09:12:01.123 2026] [mpm_event:notice] [pid 1203:tid 1203] AH00489: Apache/2.4.62 (Debian) configured -- resuming normal operations\n[Wed Dec 04 10:01:19.441 2026] [php:error] [pid 1311] [client 10.0.0.66:51234] PHP Warning: mysqli_connect(): (HY000/2002)\n", ow)
    _write(vfs, "/var/www/html/index.html", "<!DOCTYPE html>\n<html><head><title>Apache2 SharkOS Default Page</title></head>\n<body><h1>It works!</h1><p>Served by Apache/2.4.62 on SharkOS.</p></body></html>\n", ow)

    # ---------------------------------------------------------------- /root
    _write(vfs, "/root/.bashrc", BASHRC.replace("alias update='sudo apt update && sudo apt upgrade'", "alias update='apt update && apt upgrade'"), ow)
    _write(vfs, "/root/flag.txt", "SHARK{r00t_acc3ss_gr4nt3d_by_und01ng}\n", ow)
    _write(vfs, "/root/.ssh/authorized_keys", "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIK7shArKoS0undoingL4bK3y shark@shark\n", ow)

    # ---------------------------------------------------------------- /home/shark
    H = "/home/shark"
    _write(vfs, f"{H}/.bashrc", BASHRC, ow)
    _write(vfs, f"{H}/.profile", PROFILE, ow)
    _write(vfs, f"{H}/notes.txt", NOTES, ow)
    _write(vfs, f"{H}/readme.md", README, ow)
    _write(vfs, f"{H}/log.txt", LOG_TXT)
    _write(vfs, f"{H}/fruits.txt", FRUITS)
    _write(vfs, f"{H}/numbers.txt", NUMBERS)
    _write(vfs, f"{H}/data.csv", DATA_CSV)
    _write(vfs, f"{H}/a.txt", A_TXT)
    _write(vfs, f"{H}/b.txt", B_TXT)
    _write(vfs, f"{H}/Documents/report.md", REPORT_MD)
    _write(vfs, f"{H}/Documents/todo.txt", TODO)
    _write(vfs, f"{H}/Documents/targets.txt", TARGETS)
    _write(vfs, f"{H}/scripts/hello.sh", HELLO_SH)
    _write(vfs, f"{H}/scripts/recon.sh", RECON_SH)
    _write(vfs, f"{H}/scripts/backup.sh", BACKUP_SH)
    _write(vfs, f"{H}/scripts/sysinfo.sh", SYSINFO_SH)
    _write(vfs, f"{H}/tools/exploit.py", EXPLOIT_PY)
    _write(vfs, f"{H}/tools/payloads.txt", PAYLOAD)
    _write(vfs, f"{H}/tools/README.md", "# tools\nPersonal tooling. Run only against systems you own or are authorized to test.\n")
    _write(vfs, f"{H}/Desktop/welcome.txt", "Welcome to SharkOS, powered by Undoing.\nOpen a terminal (Ctrl+Alt+T) and type `help`.\n")
    _write(vfs, f"{H}/.ssh/known_hosts", "|1|Zm9vYmFy|c2hhcmtvcw== ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGitHubKeyPlaceholderForLab\n")
    if not vfs.exists(f"{H}/firmware.bin"):
        try:
            blob = bytes(rnd.randint(0, 255) for _ in range(600))
            blob += b"\x00\x00U-Boot 2023.04 (SharkOS build)\x00\x00admin\x00Sup3rS3cr3t!\x00\x00"
            blob += bytes(rnd.randint(0, 255) for _ in range(300)) + b"/etc/init.d/rcS\x00httpd -p 8080\x00BusyBox v1.36.1\x00"
            blob += bytes(rnd.randint(0, 255) for _ in range(200))
            vfs.write_bytes(f"{H}/firmware.bin", blob)
        except VFSError:
            pass
    if first:
        vfs.set_mode(f"{H}/scripts/hello.sh", 0o755)
        vfs.set_mode(f"{H}/scripts/recon.sh", 0o755)
        vfs.set_mode(f"{H}/scripts/sysinfo.sh", 0o755)
        vfs.set_mode(f"{H}/tools/exploit.py", 0o755)
        vfs.set_mode(f"{H}/.ssh", 0o700)
    return first
