"""
Kali-style Auto-Expanding Left Vertical Dock (60px -> 200px on hover).

- Icons: Terminal, Browser, Files, Monitor, Settings, Tools, About
- Smooth 60fps QPropertyAnimation width expansion + label slide/fade-in
- Icons glow neon-green (#00ff9c) on hover
- Active/focused app has accent-colored left border; running apps show subtle neon indicator
"""
from __future__ import annotations

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, pyqtProperty, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QVBoxLayout, QWidget

from .icons import draw_vector_icon
from .theme import get_theme


DOCK_ITEMS = [
    ("terminal", "Terminal", "terminal"),
    ("browser", "Browser", "browser"),
    ("files", "Files", "files"),
    ("monitor", "Monitor", "monitor"),
    ("settings", "Settings", "settings"),
    ("tools", "Tools Hub", "tools"),
    ("about", "About OS", "about"),
]


class DockItemButton(QWidget):
    clicked = pyqtSignal(str)

    def __init__(self, app_id: str, label: str, icon_name: str, parent=None):
        super().__init__(parent)
        self.app_id = app_id
        self.label = label
        self.icon_name = icon_name
        self.is_active = False
        self.is_running = False
        self._hover = 0.0
        self._expand = 0.0  # 0.0 collapsed (60px) -> 1.0 expanded (200px)

        self.setFixedHeight(48)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        self._anim = QPropertyAnimation(self, b"hoverVal", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def getHoverVal(self) -> float:
        return self._hover

    def setHoverVal(self, v: float):
        self._hover = v
        self.update()

    hoverVal = pyqtProperty(float, fget=getHoverVal, fset=setHoverVal)

    def set_expand_ratio(self, r: float):
        self._expand = r
        self.update()

    def enterEvent(self, e):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.pos()):
            self.clicked.emit(self.app_id)
        super().mouseReleaseEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme().palette()
        neon_green = "#00ff9c"
        acc = QColor(pal["accent"])

        # Hover background pill with 1.02x feel
        if self._hover > 0.01 or self.is_active:
            fill = QColor(0, 255, 156, int(26 * self._hover + (18 if self.is_active else 0)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(6, 4, self.width() - 12, self.height() - 8), 8, 8)

        # Active app accent-colored left border
        if self.is_active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(acc)
            p.drawRoundedRect(QRectF(0, 9, 3.5, self.height() - 18), 1.8, 1.8)
        elif self.is_running:
            p.setPen(Qt.PenStyle.NoPen)
            c_run = QColor(pal["cyan"])
            p.setBrush(c_run)
            p.drawEllipse(QRectF(2.0, self.height() / 2 - 2.5, 5.0, 5.0))

        # Vector icon (glows neon-green on hover!)
        if self._hover > 0.25:
            px = draw_vector_icon(self.icon_name, 24, neon_green, glow=neon_green)
        elif self.is_active:
            px = draw_vector_icon(self.icon_name, 24, pal["accent"], glow=pal["accent"])
        else:
            px = draw_vector_icon(self.icon_name, 24, pal["text"])

        icon_x = 18 - int(self._hover * 1)
        icon_y = (self.height() - 24) // 2
        p.drawPixmap(icon_x, icon_y, px)

        # Slide-in label when dock expands
        if self._expand > 0.08:
            p.save()
            alpha = max(0.0, min(1.0, (self._expand - 0.08) / 0.75))
            p.setOpacity(alpha)
            slide_x = 54 + int((1.0 - alpha) * 14)
            tcol = QColor(neon_green) if self._hover > 0.35 else QColor(pal["text"] if self.is_active else pal["muted"])
            p.setPen(tcol)
            p.setFont(get_theme().ui_font(13, QFont.Weight.DemiBold if (self.is_active or self._hover > 0.3) else QFont.Weight.Medium))
            p.drawText(QRectF(slide_x, 0, self.width() - slide_x - 10, self.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.label)
            p.restore()

        p.end()


class LeftDock(QFrame):
    app_clicked = pyqtSignal(str)

    COLLAPSED_W = 60
    EXPANDED_W = 200

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cur_w = float(self.COLLAPSED_W)
        self.setFixedWidth(self.COLLAPSED_W)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 12)
        lay.setSpacing(4)

        self.buttons: dict[str, DockItemButton] = {}
        for idx, (aid, lbl, icn) in enumerate(DOCK_ITEMS):
            if aid == "about":
                lay.addStretch(1)
            btn = DockItemButton(aid, lbl, icn, self)
            btn.clicked.connect(self.app_clicked.emit)
            self.buttons[aid] = btn
            lay.addWidget(btn)

        self._anim = QPropertyAnimation(self, b"dockWidth", self)
        self._anim.setDuration(190)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        get_theme().changed.connect(self.update)

    def getDockWidth(self) -> float:
        return self._cur_w

    def setDockWidth(self, w: float):
        self._cur_w = w
        self.setFixedWidth(int(round(w)))
        ratio = (w - self.COLLAPSED_W) / float(self.EXPANDED_W - self.COLLAPSED_W)
        for b in self.buttons.values():
            b.set_expand_ratio(ratio)
        self.raise_()
        self.update()

    dockWidth = pyqtProperty(float, fget=getDockWidth, fset=setDockWidth)

    def enterEvent(self, e):
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(self._cur_w)
        self._anim.setEndValue(float(self.EXPANDED_W))
        self._anim.start()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._anim.stop()
        self._anim.setStartValue(self._cur_w)
        self._anim.setEndValue(float(self.COLLAPSED_W))
        self._anim.start()
        super().leaveEvent(e)

    def update_running_state(self, running_ids: set[str], focused_id: str | None):
        for aid, btn in self.buttons.items():
            btn.is_running = aid in running_ids
            btn.is_active = (aid == focused_id)
            btn.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme().palette()
        if get_theme().dark_mode:
            bg = QColor(14, 15, 23, 224)
        else:
            bg = QColor(244, 246, 252, 236)
        p.fillRect(self.rect(), bg)
        p.setPen(QPen(QColor(pal["border"]), 1))
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.end()
