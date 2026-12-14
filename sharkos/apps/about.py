"""About SharkOS — Powered by Undoing system card & quick-action launcher."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..core.shell import COMMANDS
from ..core.system import KERNEL, OS_NAME, OS_VERSION, get_system
from ..ui.icons import draw_vector_icon
from ..ui.theme import get_theme
from ..ui.widgets import GlowCard, NeonButton


class AboutApp(QWidget):
    run_in_terminal = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        tm = get_theme()
        sys_st = get_system()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(14)

        hero = GlowCard(clickable=False)
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(20, 18, 20, 18)
        hl.setSpacing(18)

        logo = QLabel()
        logo.setPixmap(draw_vector_icon("shark", 64, "#00ff9c", glow="#00ff9c"))
        hl.addWidget(logo)

        txt_col = QVBoxLayout()
        title = QLabel("SHARKOS 2026.4  •  HAMMERHEAD")
        title.setFont(tm.mono_font(18, bold=True))
        title.setStyleSheet("color: #00ff9c; background: transparent;")
        sub = QLabel("Native Offensive Security Workstation Simulator  —  Powered by Undoing")
        sub.setFont(tm.ui_font(13, QFont.Weight.Medium))
        sub.setStyleSheet("color: #9aa4b8; background: transparent;")
        txt_col.addWidget(title)
        txt_col.addWidget(sub)
        hl.addLayout(txt_col, 1)
        lay.addWidget(hero)

        specs = GlowCard(clickable=False)
        sl = QVBoxLayout(specs)
        sl.setContentsMargins(20, 16, 20, 16)
        sl.setSpacing(8)
        rows = [
            ("Operating System", f"{OS_NAME} ({OS_VERSION})"),
            ("Kernel Release", f"Linux {KERNEL} x86_64 SMP PREEMPT_DYNAMIC"),
            ("Window Compositor", "SharkWM 2.0 (Native PyQt6 Glassmorphism & Neon Engine)"),
            ("Shell & Commands", f"bash 5.2.21 — {len(COMMANDS)} working Linux & Security commands"),
            ("Installed Packages", f"{len(sys_st.installed)} dpkg packages (sandboxed in ./sharkfs)"),
            ("Browser Engine", "Chromium QWebEngineView (Full Web & Media)"),
            ("Security Guard", "Undoing Kernel Sandbox (--preserve-root & block-device protection)"),
        ]
        for k, v in rows:
            r = QHBoxLayout()
            kl = QLabel(k)
            kl.setFont(tm.mono_font(12, bold=True))
            kl.setStyleSheet("color: #00d9ff; background: transparent;")
            vl = QLabel(v)
            vl.setFont(tm.ui_font(12))
            vl.setStyleSheet("color: #e5e9f0; background: transparent;")
            r.addWidget(kl)
            r.addStretch(1)
            r.addWidget(vl)
            sl.addLayout(r)
        lay.addWidget(specs)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        for label, cmd in [
            ("Run neofetch", "neofetch"),
            ("10-Command Practice", "practice"),
            ("Linux Mastery Roadmap", "roadmap"),
        ]:
            b = NeonButton(label)
            b.clicked.connect(lambda _, c=cmd: self.run_in_terminal.emit(c))
            btns.addWidget(b)
        lay.addLayout(btns)
        lay.addStretch(1)

        get_theme().changed.connect(self._restyle)
        self._restyle()

    def _restyle(self):
        pal = get_theme().palette()
        self.setStyleSheet(f"background: {pal['bg1']};")
