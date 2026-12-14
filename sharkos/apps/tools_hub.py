"""
SharkOS Offensive Tools Hub.

- 3-column responsive grid of interactive GlowCards
- Large emoji badge, tool name in JetBrains Mono, description, and pre-typed command chip
- Clicking any card opens Terminal with the command pre-typed for immediate inspection/execution
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QScrollArea,
    QVBoxLayout, QWidget,
)

from ..ui.theme import get_theme
from ..ui.widgets import GlowCard, NeonButton


TOOLS_CATALOG = [
    ("🛰️", "nmap", "Recon", "#00ff9c",
     "Network Mapper — discover open ports, service versions, and OS fingerprints.",
     "nmap -sV -O 192.168.56.101"),
    ("🕸️", "gobuster", "Web", "#00d9ff",
     "High-speed Go directory, file, and DNS subdomain brute-forcing scanner.",
     "gobuster dir -u http://192.168.56.102 -w /usr/share/wordlists/dirb/common.txt"),
    ("⚡", "ffuf", "Web", "#00ff9c",
     "Fuzz Faster U Fool — blazing-fast web endpoint and parameter fuzzer.",
     "ffuf -u http://192.168.56.102/FUZZ -w /usr/share/wordlists/dirb/common.txt"),
    ("💉", "sqlmap", "Web", "#ff3860",
     "Automated SQL injection detection and database enumeration engine.",
     "sqlmap -u \"http://192.168.56.102/vuln.php?id=1\" --dbs"),
    ("🔍", "nikto", "Web", "#7c5cff",
     "Web server vulnerability scanner checking dangerous files & headers.",
     "nikto -h http://192.168.56.102"),
    ("🧬", "whatweb", "Recon", "#00d9ff",
     "Next-gen web technology fingerprinter (server, CMS, PHP, headers).",
     "whatweb http://192.168.56.102"),
    ("💥", "msfconsole", "Exploit", "#ff3860",
     "Metasploit Framework interactive console with search, use, and exploit.",
     "msfconsole"),
    ("📚", "searchsploit", "Exploit", "#00ff9c",
     "Offline Exploit-DB archive search for CVEs, webapps, and kernel exploits.",
     "searchsploit apache"),
    ("🐉", "hydra", "Exploit", "#ff3860",
     "Parallelized network login auditor supporting SSH, FTP, HTTP, and SMB.",
     "hydra -l admin -P /usr/share/wordlists/rockyou.txt 192.168.56.101 ssh"),
    ("📡", "tcpdump", "Recon", "#00d9ff",
     "Command-line packet sniffer inspecting live Ethernet/IP/DNS traffic.",
     "tcpdump -i eth0 -c 6"),
    ("🔌", "netcat", "Exploit", "#00ff9c",
     "TCP/UDP Swiss-army knife for port listening, banner grabbing, and shells.",
     "nc -lvnp 4444"),
    ("🔐", "openssl", "Recon", "#7c5cff",
     "TLS handshake & X.509 certificate inspector, digest tool, and key toolkit.",
     "openssl s_client -connect example.com:443"),
    ("🌐", "whois + dig", "Recon", "#00d9ff",
     "Domain registration & authoritative DNS record reconnaissance.",
     "whois example.com && dig example.com"),
    ("📂", "dirb", "Web", "#7c5cff",
     "Classic dictionary-based web content scanner using common wordlists.",
     "dirb http://192.168.56.102"),
    ("🧭", "Linux Mastery", "Mastery", "#00ff9c",
     "Interactive 150+ Linux command practice checklist & progress roadmap.",
     "practice && roadmap"),
]


class ToolsHubApp(QWidget):
    launch_tool_cmd = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._category = "All"

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Header + Search + Category Filter
        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter security tools (nmap, ffuf, sqlmap, metasploit, tcpdump) ...")
        self.search.textChanged.connect(lambda _: self._populate())
        top.addWidget(self.search, 1)

        for cat in ("All", "Recon", "Web", "Exploit", "Mastery"):
            b = NeonButton(cat, subtle=(cat != "All"))
            b.setFixedHeight(30)
            b.clicked.connect(lambda _, c=cat: self._set_cat(c))
            top.addWidget(b)
        root.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(4, 4, 4, 10)
        self.grid.setSpacing(12)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.grid_host)
        root.addWidget(self.scroll, 1)

        get_theme().changed.connect(self.refresh_style)
        self.refresh_style()
        self._populate()

    def _set_cat(self, cat: str):
        self._category = cat
        self._populate()

    def _populate(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        q = self.search.text().strip().lower()
        tm = get_theme()
        pal = tm.palette()

        filtered = [
            t for t in TOOLS_CATALOG
            if (self._category == "All" or t[2] == self._category)
            and (not q or q in t[1].lower() or q in t[4].lower() or q in t[5].lower())
        ]

        cols = 3
        for idx, (emoji, name, cat, accent, desc, cmd) in enumerate(filtered):
            card = GlowCard(accent=accent, clickable=True)
            card.setMinimumHeight(152)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(15, 13, 15, 13)
            cl.setSpacing(6)

            hdr = QHBoxLayout()
            em = QLabel(emoji)
            em.setStyleSheet("font-size: 24px; background: transparent; border: none;")
            nm = QLabel(name)
            nm.setFont(tm.mono_font(15, bold=True))
            nm.setStyleSheet(f"color: {accent}; background: transparent; border: none;")
            badge = QLabel(cat.upper())
            badge.setFont(tm.mono_font(10, bold=True))
            badge.setStyleSheet(
                f"color: {pal['muted']}; background: {pal['bg2']}; border: 1px solid {pal['border']}; "
                "border-radius: 4px; padding: 2px 6px;"
            )
            hdr.addWidget(em)
            hdr.addSpacing(4)
            hdr.addWidget(nm)
            hdr.addStretch(1)
            hdr.addWidget(badge)
            cl.addLayout(hdr)

            dl = QLabel(desc)
            dl.setWordWrap(True)
            dl.setFont(tm.ui_font(12))
            dl.setStyleSheet(f"color: {pal['text']}; background: transparent; border: none;")
            cl.addWidget(dl, 1)

            chip = QLabel(f"$ {cmd}")
            chip.setFont(tm.mono_font(10))
            chip.setStyleSheet(
                f"color: {pal['cyan']}; background: {pal['bg0']}; border: 1px solid {pal['border']}; "
                "border-radius: 5px; padding: 4px 8px;"
            )
            cl.addWidget(chip)

            card.clicked.connect(lambda c=cmd: self.launch_tool_cmd.emit(c))
            self.grid.addWidget(card, idx // cols, idx % cols)

    def refresh_style(self):
        pal = get_theme().palette()
        self.setStyleSheet(f"background: {pal['bg1']};")
        self.grid_host.setStyleSheet(f"background: {pal['bg1']};")
        self._populate()
