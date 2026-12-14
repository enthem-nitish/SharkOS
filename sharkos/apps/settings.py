"""
SharkOS System Settings App.

- Clean sectioned cards
- Dark/Light iOS-style ToggleSwitch
- Neon Accent & Terminal Theme visual color swatches
- NeonSlider for screen brightness + Wallpaper presets
- Live Network & Stealth toggles (Wi-Fi, Ethernet, WireGuard VPN, UFW Firewall)
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QCursor, QFont
from PyQt6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from ..core.system import get_system
from ..ui.theme import ACCENT_PRESETS, TERMINAL_THEMES, get_theme
from ..ui.widgets import GlowCard, NeonButton, NeonSlider, ToggleSwitch


WALLPAPERS = [
    ("matrix_abyss", "Matrix Abyss"),
    ("cyber_grid", "Cyber Grid"),
    ("parrot_nebula", "Parrot Nebula"),
    ("red_ops", "Red Team Ops"),
]


class SettingsApp(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.sys = get_system()
        tm = get_theme()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(self.scroll)

        self.body = QWidget()
        self.scroll.setWidget(self.body)
        lay = QVBoxLayout(self.body)
        lay.setContentsMargins(20, 18, 20, 22)
        lay.setSpacing(16)

        # ---------------- Section 1: Appearance & Accent ----------------
        sec1, s1 = self._section("APPEARANCE & NEON ACCENT")
        row_dark = QHBoxLayout()
        lbl_dark = QLabel("Dark Hacker Theme (Kali / Garuda Abyss)")
        lbl_dark.setFont(tm.ui_font(13, QFont.Weight.Medium))
        self.sw_dark = ToggleSwitch(checked=tm.dark_mode)
        self.sw_dark.toggled.connect(tm.set_dark_mode)
        row_dark.addWidget(lbl_dark)
        row_dark.addStretch(1)
        row_dark.addWidget(self.sw_dark)
        s1.addLayout(row_dark)

        acc_lbl = QLabel("System Neon Accent Swatch")
        acc_lbl.setFont(tm.ui_font(12, QFont.Weight.Medium))
        s1.addWidget(acc_lbl)

        acc_row = QHBoxLayout()
        acc_row.setSpacing(10)
        self.accent_btns: list[tuple[str, QPushButton]] = []
        for name, hex_c in ACCENT_PRESETS.items():
            b = QPushButton(f"  ●  {name}")
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setFixedHeight(34)
            b.clicked.connect(lambda _, c=hex_c: tm.set_accent(c))
            self.accent_btns.append((hex_c, b))
            acc_row.addWidget(b)
        s1.addLayout(acc_row)
        lay.addWidget(sec1)

        # ---------------- Section 2: Terminal Theme Swatches ----------------
        sec2, s2 = self._section("TERMINAL COLOR SCHEMES (7 PRESETS)")
        tgrid = QGridLayout()
        tgrid.setSpacing(10)
        self.term_cards: dict[str, QPushButton] = {}
        for idx, (key, cfg) in enumerate(TERMINAL_THEMES.items()):
            btn = QPushButton(f"{cfg['name']}\n({key})")
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setFixedHeight(54)
            btn.setFont(tm.mono_font(11, bold=True))
            btn.clicked.connect(lambda _, k=key: tm.set_terminal_theme(k))
            self.term_cards[key] = btn
            tgrid.addWidget(btn, idx // 4, idx % 4)
        s2.addLayout(tgrid)
        lay.addWidget(sec2)

        # ---------------- Section 3: Display, Brightness & Wallpaper ----------------
        sec3, s3 = self._section("DISPLAY & DESKTOP COMPOSITOR")
        br_row = QHBoxLayout()
        br_lbl = QLabel("Display Brightness")
        br_lbl.setFont(tm.ui_font(13, QFont.Weight.Medium))
        self.br_val = QLabel(f"{tm.brightness}%")
        self.br_val.setFont(tm.mono_font(12, bold=True))
        self.br_slider = NeonSlider(40, 100, tm.brightness)
        self.br_slider.valueChanged.connect(self._on_brightness)
        br_row.addWidget(br_lbl)
        br_row.addSpacing(14)
        br_row.addWidget(self.br_slider, 1)
        br_row.addSpacing(10)
        br_row.addWidget(self.br_val)
        s3.addLayout(br_row)

        rain_row = QHBoxLayout()
        rain_lbl = QLabel("Animated Desktop Matrix Overlay")
        rain_lbl.setFont(tm.ui_font(13, QFont.Weight.Medium))
        self.sw_rain = ToggleSwitch(checked=tm.matrix_rain)
        self.sw_rain.toggled.connect(self._on_rain_toggled)
        rain_row.addWidget(rain_lbl)
        rain_row.addStretch(1)
        rain_row.addWidget(self.sw_rain)
        s3.addLayout(rain_row)

        wp_row = QHBoxLayout()
        wp_row.setSpacing(8)
        for wp_id, wp_title in WALLPAPERS:
            wb = NeonButton(wp_title, subtle=True)
            wb.clicked.connect(lambda _, wid=wp_id: tm.set_wallpaper(wid))
            wp_row.addWidget(wb)
        s3.addLayout(wp_row)
        lay.addWidget(sec3)

        # ---------------- Section 4: Network & Stealth ----------------
        sec4, s4 = self._section("NETWORK INTERFACES & STEALTH")
        for key, label, desc in [
            ("ethernet", "Wired Ethernet (eth0)", "Primary gigabit bridge used by ip addr / curl / nmap"),
            ("wifi", "Wireless 6E Adapter (wlan0)", "Secondary wireless interface (SHARKLAB-5G)"),
            ("vpn", "WireGuard Lab Tunnel (tun0)", "Adds encrypted 10.8.0.6/24 tunnel interface"),
            ("firewall", "UFW Stateful Packet Filter", "Blocks unsolicited inbound traffic on SharkOS"),
        ]:
            r = QHBoxLayout()
            vtxt = QVBoxLayout()
            vtxt.setSpacing(1)
            t = QLabel(label)
            t.setFont(tm.ui_font(13, QFont.Weight.DemiBold))
            sub = QLabel(desc)
            sub.setFont(tm.ui_font(11))
            sub.setStyleSheet("color: #7d879c;")
            vtxt.addWidget(t)
            vtxt.addWidget(sub)
            sw = ToggleSwitch(checked=bool(self.sys.net.get(key, False)))
            sw.toggled.connect(lambda val, k=key: self._set_net(k, val))
            r.addLayout(vtxt, 1)
            r.addWidget(sw)
            s4.addLayout(r)
        lay.addWidget(sec4)
        lay.addStretch(1)

        tm.changed.connect(self.refresh_style)
        tm.terminal_theme_changed.connect(lambda _: self._style_swatches())
        self.refresh_style()

    def _section(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        card = GlowCard(clickable=False)
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 16)
        v.setSpacing(12)
        hdr = QLabel(title)
        hdr.setFont(get_theme().mono_font(11, bold=True))
        hdr.setProperty("secHdr", True)
        v.addWidget(hdr)
        return card, v

    def _on_brightness(self, v: int):
        self.br_val.setText(f"{v}%")
        get_theme().set_brightness(v)

    def _on_rain_toggled(self, v: bool):
        tm = get_theme()
        tm.matrix_rain = v
        tm.wallpaper_changed.emit(tm.wallpaper)

    def _set_net(self, key: str, val: bool):
        self.sys.net[key] = val

    def refresh_style(self):
        tm = get_theme()
        pal = tm.palette()
        self.sw_dark.setChecked(tm.dark_mode)
        self.body.setStyleSheet(f"background: {pal['bg1']};")
        for lbl in self.body.findChildren(QLabel):
            if lbl.property("secHdr"):
                lbl.setStyleSheet(f"color: {pal['accent']}; background: transparent;")
        self._style_swatches()

    def _style_swatches(self):
        tm = get_theme()
        pal = tm.palette()
        for hex_c, btn in self.accent_btns:
            sel = tm.accent.lower() == hex_c.lower()
            bw = "2px" if sel else "1px"
            bc = hex_c if sel else pal["border"]
            btn.setStyleSheet(
                f"QPushButton {{ background: {pal['bg0']}; color: {hex_c}; border: {bw} solid {bc}; "
                f"border-radius: 8px; font-weight: 700; padding: 0 10px; }}"
                f"QPushButton:hover {{ border-color: {hex_c}; }}"
            )
        for key, btn in self.term_cards.items():
            cfg = TERMINAL_THEMES[key]
            sel = tm.term_theme == key
            bc = cfg["accent"] if sel else "#2a2a38"
            bw = "2px" if sel else "1px"
            btn.setStyleSheet(
                f"QPushButton {{ background: {cfg['bg']}; color: {cfg['fg']}; "
                f"border: {bw} solid {bc}; border-radius: 8px; }}"
                f"QPushButton:hover {{ border-color: {cfg['accent']}; }}"
            )
