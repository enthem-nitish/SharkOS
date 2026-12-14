"""30px Glassmorphic Kali/Parrot Top Bar: OS Logo, Applications Menu, Workspaces, and System Tray."""
from __future__ import annotations

import time
import psutil

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QCursor, QFont, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QWidget

from ..core.system import get_system
from .icons import draw_vector_icon
from .theme import get_theme


class TopBar(QFrame):
    app_triggered = pyqtSignal(str, str)  # (app_id, optional_cmd)
    workspace_selected = pyqtSignal(int)
    power_requested = pyqtSignal(str)     # reboot | shutdown | window_toggle

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(30)
        self._cur_ws = 1
        self._muted = False
        self._drag_pos: QPoint | None = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(8)

        # 1. SharkOS Logo + Applications Launcher
        self.logo_btn = QPushButton("  SharkOS")
        self.logo_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.logo_btn.setFixedHeight(24)
        self.logo_btn.clicked.connect(self._show_apps_menu)
        lay.addWidget(self.logo_btn)

        self.apps_btn = QPushButton("Applications ▾")
        self.apps_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.apps_btn.setFixedHeight(22)
        self.apps_btn.clicked.connect(self._show_apps_menu)
        lay.addWidget(self.apps_btn)

        # 2. Workspaces (1 - 4)
        ws_wrap = QWidget()
        ws_lay = QHBoxLayout(ws_wrap)
        ws_lay.setContentsMargins(6, 0, 6, 0)
        ws_lay.setSpacing(4)
        self.ws_btns: list[QPushButton] = []
        for idx in range(1, 5):
            b = QPushButton(str(idx))
            b.setFixedSize(22, 20)
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setToolTip(f"Workspace {idx}")
            b.clicked.connect(lambda _, w=idx: self.set_workspace(w))
            self.ws_btns.append(b)
            ws_lay.addWidget(b)
        lay.addWidget(ws_wrap)

        lay.addStretch(1)

        # Centered subtle Undoing telemetry pill
        self.center_status = QLabel("● SHARKWM 2.0  |  KERNEL 6.8.11")
        self.center_status.setFont(get_theme().mono_font(10))
        lay.addWidget(self.center_status)

        lay.addStretch(1)

        # 3. System Tray (Network, Volume, Battery, Clock, Theme Toggle, User Avatar)
        self.net_btn = QPushButton()
        self.net_btn.setFixedSize(24, 22)
        self.net_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.net_btn.clicked.connect(lambda: self.app_triggered.emit("settings", ""))
        lay.addWidget(self.net_btn)

        self.vol_btn = QPushButton()
        self.vol_btn.setFixedSize(24, 22)
        self.vol_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.vol_btn.clicked.connect(self._toggle_mute)
        lay.addWidget(self.vol_btn)

        self.bat_lbl = QLabel()
        self.bat_lbl.setFont(get_theme().mono_font(11))
        lay.addWidget(self.bat_lbl)

        self.clock_lbl = QLabel()
        self.clock_lbl.setFont(get_theme().mono_font(11, bold=True))
        lay.addWidget(self.clock_lbl)

        self.theme_btn = QPushButton()
        self.theme_btn.setFixedSize(24, 22)
        self.theme_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.theme_btn.setToolTip("Toggle Dark / Light Mode")
        self.theme_btn.clicked.connect(lambda: get_theme().set_dark_mode(not get_theme().dark_mode))
        lay.addWidget(self.theme_btn)

        self.avatar_btn = QPushButton(" 🦈 shark ")
        self.avatar_btn.setFixedHeight(22)
        self.avatar_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.avatar_btn.clicked.connect(self._show_user_menu)
        lay.addWidget(self.avatar_btn)

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._update_tray)
        self._clock_timer.start(1000)

        get_theme().changed.connect(self.refresh_style)
        self.refresh_style()
        self._update_tray()

    def set_workspace(self, idx: int):
        self._cur_ws = idx
        self._style_workspaces()
        self.workspace_selected.emit(idx)

    def _toggle_mute(self):
        self._muted = not self._muted
        self._update_tray()

    def _update_tray(self):
        self.clock_lbl.setText(time.strftime(" %a %b %d  %H:%M:%S "))
        sys_st = get_system()
        online = sys_st.online()
        ip = sys_st.real_local_ip() if online else "offline"
        self.net_btn.setToolTip(f"Network: {'Connected' if online else 'Offline'} ({ip})")

        bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        pct = int(bat.percent) if bat else 98
        plug = "⚡" if (bat and bat.power_plugged) or not bat else ""
        self.bat_lbl.setText(f" {plug}{pct}% ")

        pal = get_theme().palette()
        net_col = pal["accent"] if online else pal["danger"]
        self.net_btn.setIcon(self._qicon("wifi", net_col))
        self.vol_btn.setIcon(self._qicon("volume", pal["dim"] if self._muted else pal["cyan"]))
        self.vol_btn.setToolTip("Audio: Muted" if self._muted else "Audio: 85% (PipeWire)")
        self.theme_btn.setIcon(self._qicon("sun" if get_theme().dark_mode else "moon", pal["accent"]))

    @staticmethod
    def _qicon(name: str, color: str):
        from PyQt6.QtGui import QIcon
        return QIcon(draw_vector_icon(name, 16, color))

    def refresh_style(self):
        pal = get_theme().palette()
        acc = pal["accent"]
        self.logo_btn.setIcon(self._qicon("shark", acc))
        self.logo_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: rgba(0, 255, 156, 22);
                color: {acc};
                border: 1px solid {pal['border_hi']};
                border-radius: 5px;
                padding: 0 9px 0 6px;
                font-weight: 700;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background: rgba(0, 255, 156, 45);
                border-color: {acc};
            }}
            """
        )
        flat_qss = f"""
            QPushButton {{
                background: transparent;
                color: {pal['text']};
                border: 1px solid transparent;
                border-radius: 5px;
                padding: 0 6px;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background: rgba(255, 255, 255, 16);
                border-color: {pal['border_hi']};
                color: {acc};
            }}
        """
        for b in (self.apps_btn, self.net_btn, self.vol_btn, self.theme_btn):
            b.setStyleSheet(flat_qss)
        self.center_status.setStyleSheet(f"color: {pal['muted']}; background: transparent;")
        self.bat_lbl.setStyleSheet(f"color: {pal['accent']}; background: transparent;")
        self.clock_lbl.setStyleSheet(f"color: {pal['text']}; background: transparent;")
        self.avatar_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {pal['bg2']};
                color: {pal['text']};
                border: 1px solid {pal['border']};
                border-radius: 10px;
                padding: 0 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                border-color: {acc};
                color: {acc};
            }}
            """
        )
        self._style_workspaces()
        self._update_tray()
        self.update()

    def _style_workspaces(self):
        pal = get_theme().palette()
        acc = pal["accent"]
        for i, b in enumerate(self.ws_btns, 1):
            if i == self._cur_ws:
                b.setStyleSheet(
                    f"QPushButton {{ background: {acc}; color: #050807; border: none; "
                    f"border-radius: 4px; font-weight: 800; font-size: 11px; }}"
                )
            else:
                b.setStyleSheet(
                    f"QPushButton {{ background: {pal['bg2']}; color: {pal['muted']}; "
                    f"border: 1px solid {pal['border']}; border-radius: 4px; font-size: 11px; }}"
                    f"QPushButton:hover {{ border-color: {acc}; color: {pal['text']}; }}"
                )

    def paintEvent(self, _):
        # Glassmorphic translucent bar with subtle gradient sheen & micro-border
        p = QPainter(self)
        pal = get_theme().palette()
        if get_theme().dark_mode:
            bg = QColor(12, 13, 20, 218)
        else:
            bg = QColor(245, 247, 252, 232)
        p.fillRect(self.rect(), bg)

        grad = QLinearGradient(0, 0, self.width(), 0)
        c1 = QColor(pal["accent"]); c1.setAlpha(28)
        c2 = QColor(pal["cyan"]); c2.setAlpha(18)
        c3 = QColor(pal["purple"]); c3.setAlpha(24)
        grad.setColorAt(0.0, c1)
        grad.setColorAt(0.5, c2)
        grad.setColorAt(1.0, c3)
        p.fillRect(0, 0, self.width(), 1, grad)

        p.setPen(QPen(QColor(pal["border"]), 1))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        p.end()

    # ------------------------------------------------------------- menus
    def _show_apps_menu(self):
        m = QMenu(self)
        recon = m.addMenu("01 • Information Gathering")
        for label, cmd in [
            ("Nmap Service Scan", "nmap -sV 192.168.56.101"),
            ("Whois Lookup", "whois example.com"),
            ("DNS Dig Recon", "dig example.com"),
            ("WhatWeb Fingerprint", "whatweb example.com"),
        ]:
            recon.addAction(label, lambda c=cmd: self.app_triggered.emit("terminal", c))

        web = m.addMenu("02 • Web Application Analysis")
        for label, cmd in [
            ("Gobuster Directory Brute", "gobuster dir -u http://192.168.56.102 -w /usr/share/wordlists/dirb/common.txt"),
            ("FFUF Fast Web Fuzzer", "ffuf -u http://192.168.56.102/FUZZ -w /usr/share/wordlists/dirb/common.txt"),
            ("Nikto Server Scanner", "nikto -h http://192.168.56.102"),
            ("SQLMap Injection Audit", "sqlmap -u \"http://192.168.56.102/vuln.php?id=1\" --dbs"),
        ]:
            web.addAction(label, lambda c=cmd: self.app_triggered.emit("terminal", c))

        exp = m.addMenu("03 • Exploitation & Password Audit")
        for label, cmd in [
            ("Metasploit Console", "msfconsole"),
            ("SearchSploit Archive", "searchsploit apache"),
            ("Hydra SSH Brute", "hydra -l admin -P /usr/share/wordlists/rockyou.txt 192.168.56.101 ssh"),
            ("Netcat Listener (4444)", "nc -lvnp 4444"),
        ]:
            exp.addAction(label, lambda c=cmd: self.app_triggered.emit("terminal", c))

        m.addSeparator()
        for label, aid in [
            ("Terminal Emulator", "terminal"),
            ("Chromium Web Browser", "browser"),
            ("File Manager (sharkfs)", "files"),
            ("System Monitor", "monitor"),
            ("Offensive Tools Hub", "tools"),
            ("System Settings", "settings"),
            ("About SharkOS", "about"),
        ]:
            m.addAction(label, lambda a=aid: self.app_triggered.emit(a, ""))

        m.exec(self.logo_btn.mapToGlobal(QPoint(0, self.height())))

    def _show_user_menu(self):
        m = QMenu(self)
        m.addAction("🦈 Logged in as shark (uid=1000)").setEnabled(False)
        m.addSeparator()
        m.addAction("Open Root Terminal (sudo -i)", lambda: self.app_triggered.emit("terminal", "sudo su"))
        m.addAction("System Settings", lambda: self.app_triggered.emit("settings", ""))
        m.addAction("Toggle Fullscreen / Windowed (F11)", lambda: self.power_requested.emit("window_toggle"))
        m.addSeparator()
        m.addAction("↻ Reboot SharkOS", lambda: self.power_requested.emit("reboot"))
        m.addAction("⏻ Power Off / Exit", lambda: self.power_requested.emit("shutdown"))
        m.exec(self.avatar_btn.mapToGlobal(QPoint(0, self.height())))

    # Drag support when SharkOS main window is in windowed mode
    def mousePressEvent(self, e):
        win = self.window()
        if e.button() == Qt.MouseButton.LeftButton and win and not win.isFullScreen():
            self._drag_pos = e.globalPosition().toPoint() - win.frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        win = self.window()
        if self._drag_pos is not None and win and not win.isFullScreen() and (e.buttons() & Qt.MouseButton.LeftButton):
            win.move(e.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag_pos = None
        super().mouseReleaseEvent(e)
