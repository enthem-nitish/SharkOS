"""Fullscreen 60fps SharkOS Boot Screen with matrix rain, color-shifting Shark ASCII, and systemd log."""
from __future__ import annotations

import math
import random

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, QTimer, pyqtProperty, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from .theme import get_theme

SHARK_ASCII = [
    r"                              .                               ",
    r"                             /:\                              ",
    r"                            /:::\                             ",
    r"               _..--~~~~~~--/:::::\--~~~~~~--.._              ",
    r"          .-~~              \:::::/              ~~-.         ",
    r"       .-~        O          \:::/     _.-~          ~-.      ",
    r"     .~    ____               \:/  _.-~                 ~.    ",
    r"    /   .-~    ~-._            |.-~    S H A R K  O S     \   ",
    r"   |   /           ~-._   _..--~     K E R N E L  6.8.11   |  ",
    r"    \   ~-.___         ~~~          P O W E R E D   B Y    /  ",
    r"     ~-._     ~~~~--..____            U N D O I N G   _.-~    ",
    r"         ~~--..____       ~~~~----....____....----~~~~        ",
]

BOOT_LOGS = [
    ("OK", "Loading Linux 6.8.11-shark-amd64 (SMP PREEMPT_DYNAMIC) ..."),
    ("OK", "Mounting virtual rootfs ./sharkfs [ext4sandbox rw] ..."),
    ("OK", "Initialized Undoing Kernel Guard (--preserve-root & raw-disk shield)"),
    ("OK", "Reached target Local Encrypted Volumes."),
    ("OK", "Started systemd-journald.service — Journal Service."),
    ("OK", "Started NetworkManager.service — SharkLab Virtual Switch (eth0/wlan0)."),
    ("OK", "Loaded 255 GNU/Linux & Offensive Security CLI binaries into /usr/bin."),
    ("OK", "Compiled SharkWM OpenGL/QPainter Neon Glassmorphism Pipeline."),
    ("OK", "Initializing PyQt6 Chromium WebEngine & psutil telemetry probes ..."),
    ("OK", "Reached target Graphical Interface — Welcome to SharkOS."),
]

MATRIX_CHARS = "01アイウエオカキクケコサシスセソタチツテトSHARKOS#$%&*"


class BootScreen(QWidget):
    """60fps animated boot splash widget that fades out into the desktop."""
    boot_completed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._progress = 0.0
        self._phase = 0.0
        self._fade = 1.0
        self._finishing = False
        self._cols: list[list[float]] = []

        self._fps_timer = QTimer(self)
        self._fps_timer.timeout.connect(self._tick)

        self._fade_anim = QPropertyAnimation(self, b"fadeAlpha", self)
        self._fade_anim.setDuration(420)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._fade_anim.finished.connect(self._on_fade_done)

    def start_boot(self):
        self._progress = 0.0
        self._phase = 0.0
        self._fade = 1.0
        self._finishing = False
        self._init_rain()
        self.show()
        self.raise_()
        self._fps_timer.start(16)  # ~60fps

    def resizeEvent(self, e):
        self._init_rain()
        super().resizeEvent(e)

    def _init_rain(self):
        w = max(800, self.width())
        h = max(600, self.height())
        ncols = max(24, w // 22)
        self._cols = [
            [i * 22.0, random.uniform(-h, h), random.uniform(2.8, 6.8)]
            for i in range(ncols)
        ]

    def getFadeAlpha(self) -> float:
        return self._fade

    def setFadeAlpha(self, v: float):
        self._fade = v
        self.update()

    fadeAlpha = pyqtProperty(float, fget=getFadeAlpha, fset=setFadeAlpha)

    def mousePressEvent(self, _):
        # Allow clicking to fast-forward boot if desired
        if not self._finishing and self._progress > 0.15:
            self._progress = 0.99

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Space, Qt.Key.Key_Escape) and not self._finishing:
            self._progress = 1.0

    def _tick(self):
        self._phase += 0.055
        if not self._finishing:
            self._progress = min(1.0, self._progress + 0.0072)  # ~2.2 seconds smooth boot
            if self._progress >= 1.0:
                self._finishing = True
                self._fade_anim.setStartValue(1.0)
                self._fade_anim.setEndValue(0.0)
                self._fade_anim.start()
        h = max(600, self.height())
        for c in self._cols:
            c[1] += c[2]
            if c[1] > h + 140:
                c[1] = random.uniform(-220, -20)
                c[2] = random.uniform(2.8, 6.8)
        self.update()

    def _on_fade_done(self):
        self._fps_timer.stop()
        self.hide()
        self.boot_completed.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setOpacity(self._fade)

        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#05060a"))

        # 1. Subtle 60fps Matrix Rain background
        rain_font = get_theme().mono_font(12)
        p.setFont(rain_font)
        rng = random.Random(42)
        for idx, (cx, cy, _) in enumerate(self._cols):
            for tail in range(9):
                yy = cy - tail * 16
                if 0 <= yy <= h:
                    alpha = max(8, 72 - tail * 8)
                    col = QColor(0, 255, 156, alpha) if tail > 0 else QColor(140, 255, 220, 115)
                    p.setPen(col)
                    ch = MATRIX_CHARS[(idx * 7 + tail + int(self._phase * 4) + rng.randint(0, 5)) % len(MATRIX_CHARS)]
                    p.drawText(int(cx), int(yy), ch)

        # 2. Color-shifting Shark ASCII centerpiece
        ascii_font = get_theme().mono_font(13, bold=True)
        p.setFont(ascii_font)
        ascii_top = int(h * 0.14)
        for li, line in enumerate(SHARK_ASCII):
            t = (math.sin(self._phase + li * 0.28) + 1.0) * 0.5
            r = int(0 + 124 * (1 - t) * 0.35)
            g = int(217 + (255 - 217) * t)
            b = int(255 - (255 - 156) * t)
            col = QColor(r, g, b)
            p.setPen(col)
            p.drawText(QRectF(0, ascii_top + li * 19, w, 22), Qt.AlignmentFlag.AlignHCenter, line)

        # Subtitle
        p.setFont(get_theme().ui_font(13, QFont.Weight.DemiBold))
        p.setPen(QColor("#8a95ab"))
        p.drawText(
            QRectF(0, ascii_top + len(SHARK_ASCII) * 19 + 10, w, 24),
            Qt.AlignmentFlag.AlignHCenter,
            "SHARKOS 2026.4 ROLLING  •  OFFENSIVE SECURITY WORKSTATION  •  POWERED BY UNDOING",
        )

        # 3. Gradient Neon Progress Bar
        bar_w = min(560, int(w * 0.52))
        bar_x = (w - bar_w) // 2
        bar_y = ascii_top + len(SHARK_ASCII) * 19 + 52
        p.setPen(QPen(QColor("#232838"), 1.2))
        p.setBrush(QColor("#0d1018"))
        p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, 10), 5, 5)

        fill_w = max(8.0, bar_w * self._progress)
        grad = QLinearGradient(bar_x, bar_y, bar_x + bar_w, bar_y)
        grad.setColorAt(0.0, QColor("#00d9ff"))
        grad.setColorAt(0.55, QColor("#00ff9c"))
        grad.setColorAt(1.0, QColor("#7c5cff"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, 10), 5, 5)

        pct_txt = f"INITIALIZING SYSTEM  {int(self._progress * 100):3d}%"
        p.setFont(get_theme().mono_font(11))
        p.setPen(QColor("#00ff9c"))
        p.drawText(QRectF(bar_x, bar_y + 16, bar_w, 20), Qt.AlignmentFlag.AlignRight, pct_txt)

        # 4. Systemd-style scrolling boot log lines
        shown_count = min(len(BOOT_LOGS), int(self._progress * (len(BOOT_LOGS) + 1)))
        log_y = bar_y + 44
        log_font = get_theme().mono_font(12)
        p.setFont(log_font)
        visible_logs = BOOT_LOGS[:shown_count][-8:]
        for idx, (status, msg) in enumerate(visible_logs):
            yy = log_y + idx * 21
            p.setPen(QColor("#5f6b82"))
            p.drawText(bar_x, yy + 14, "[")
            p.setPen(QColor("#00ff9c"))
            p.drawText(bar_x + 12, yy + 14, f"  {status}  ")
            p.setPen(QColor("#5f6b82"))
            p.drawText(bar_x + 62, yy + 14, "]")
            p.setPen(QColor("#cfd7e6"))
            p.drawText(bar_x + 78, yy + 14, msg)

        p.end()
