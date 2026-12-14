"""Custom animated PyQt6 widgets: Neon buttons, dark iOS-style toggles, sliders, and glow cards."""
from __future__ import annotations

from PyQt6.QtCore import (
    QEasingCurve, QPropertyAnimation, QRectF, Qt, pyqtProperty, pyqtSignal,
)
from PyQt6.QtGui import QColor, QCursor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QFrame, QPushButton, QSlider, QWidget

from .theme import get_theme


class NeonButton(QPushButton):
    """Custom painted button with smooth 60fps QPropertyAnimation hover glow + micro-scale."""

    def __init__(self, text: str = "", accent: str | None = None, subtle: bool = False, parent=None):
        super().__init__(text, parent)
        self._hover = 0.0
        self._press = 0.0
        self._accent = accent
        self._subtle = subtle
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMinimumHeight(32)
        self._anim = QPropertyAnimation(self, b"hoverLevel", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def getHoverLevel(self) -> float:
        return self._hover

    def setHoverLevel(self, v: float):
        self._hover = v
        self.update()

    hoverLevel = pyqtProperty(float, fget=getHoverLevel, fset=setHoverLevel)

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

    def mousePressEvent(self, e):
        self._press = 1.0
        self.update()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._press = 0.0
        self.update()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme().palette()
        acc = QColor(self._accent or pal["accent"])

        # subtle 1.02x scale feel on hover by expanding rect inside 2px margin
        inset = 2.0 - self._hover * 1.2 + self._press * 1.0
        r = QRectF(inset, inset, self.width() - inset * 2, self.height() - inset * 2)

        bg = QColor(pal["bg2"] if not self._subtle else pal["bg1"])
        if self._hover > 0.01:
            tint = QColor(acc)
            tint.setAlpha(int(36 * self._hover))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, 7, 7)
            p.setBrush(tint)
            p.drawRoundedRect(r, 7, 7)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, 7, 7)

        bcol = QColor(pal["border"])
        if self._hover > 0.01:
            bcol = QColor(
                int(bcol.red() + (acc.red() - bcol.red()) * self._hover),
                int(bcol.green() + (acc.green() - bcol.green()) * self._hover),
                int(bcol.blue() + (acc.blue() - bcol.blue()) * self._hover),
            )
        p.setPen(QPen(bcol, 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 7, 7)

        tcol = QColor(pal["text"])
        if self._hover > 0.35 and not self._subtle:
            tcol = acc
        p.setPen(tcol)
        f = get_theme().ui_font(12, QFont.Weight.DemiBold)
        p.setFont(f)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class ToggleSwitch(QWidget):
    """Dark iOS-style animated toggle switch with neon active track & glowing thumb."""
    toggled = pyqtSignal(bool)

    def __init__(self, checked: bool = False, accent: str | None = None, parent=None):
        super().__init__(parent)
        self._checked = checked
        self._pos = 1.0 if checked else 0.0
        self._hover = 0.0
        self._accent = accent
        self.setFixedSize(46, 24)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool, emit: bool = False):
        if self._checked == val:
            return
        self._checked = val
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if val else 0.0)
        self._anim.start()
        if emit:
            self.toggled.emit(val)

    def getKnobPos(self) -> float:
        return self._pos

    def setKnobPos(self, v: float):
        self._pos = v
        self.update()

    knobPos = pyqtProperty(float, fget=getKnobPos, fset=setKnobPos)

    def enterEvent(self, e):
        self._hover = 1.0
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = 0.0
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked, emit=True)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme().palette()
        acc = QColor(self._accent or pal["accent"])
        off_bg = QColor(pal["bg3"])

        track = QColor(
            int(off_bg.red() + (acc.red() * 0.32 - off_bg.red()) * self._pos),
            int(off_bg.green() + (acc.green() * 0.32 - off_bg.green()) * self._pos),
            int(off_bg.blue() + (acc.blue() * 0.32 - off_bg.blue()) * self._pos),
        )
        r = QRectF(1.5, 1.5, self.width() - 3, self.height() - 3)
        p.setBrush(track)
        border_c = acc if self._pos > 0.5 else QColor(pal["border_hi"] if self._hover else pal["border"])
        p.setPen(QPen(border_c, 1.2))
        p.drawRoundedRect(r, 10.5, 10.5)

        knob_d = 16.0
        x = 4.0 + self._pos * (self.width() - knob_d - 8.0)
        y = (self.height() - knob_d) / 2.0
        if self._pos > 0.3:
            glow = QColor(acc)
            glow.setAlpha(int(95 * self._pos))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QRectF(x - 2.5, y - 2.5, knob_d + 5, knob_d + 5))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(acc if self._pos > 0.5 else QColor("#aab4c8"))
        p.drawEllipse(QRectF(x, y, knob_d, knob_d))
        p.end()


class NeonSlider(QSlider):
    """Horizontal slider with gradient active rail and glowing neon thumb."""

    def __init__(self, minimum: int = 0, maximum: int = 100, value: int = 80, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(minimum, maximum)
        self.setValue(value)
        self.setFixedHeight(26)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme().palette()
        acc = QColor(pal["accent"])
        cyans = QColor(pal["cyan"])

        pad = 10.0
        w = self.width() - pad * 2
        cy = self.height() / 2.0
        ratio = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        hx = pad + w * ratio

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal["bg3"]))
        p.drawRoundedRect(QRectF(pad, cy - 3, w, 6), 3, 3)

        grad = QLinearGradient(pad, cy, hx, cy)
        grad.setColorAt(0.0, cyans)
        grad.setColorAt(1.0, acc)
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(pad, cy - 3, max(4.0, hx - pad), 6), 3, 3)

        if self._hover:
            g = QColor(acc)
            g.setAlpha(95)
            p.setBrush(g)
            p.drawEllipse(QRectF(hx - 10, cy - 10, 20, 20))
        p.setBrush(acc)
        p.setPen(QPen(QColor("#0a0a0f"), 2.0))
        p.drawEllipse(QRectF(hx - 7, cy - 7, 14, 14))
        p.end()


class GlowCard(QFrame):
    """Interactive card with smooth QPropertyAnimation glow border and subtle scale on hover."""
    clicked = pyqtSignal()

    def __init__(self, accent: str | None = None, clickable: bool = True, parent=None):
        super().__init__(parent)
        self._hover = 0.0
        self._accent = accent
        self._clickable = clickable
        if clickable:
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._anim = QPropertyAnimation(self, b"glow", self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def getGlow(self) -> float:
        return self._hover

    def setGlow(self, v: float):
        self._hover = v
        self.update()

    glow = pyqtProperty(float, fget=getGlow, fset=setGlow)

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
        if self._clickable and e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme().palette()
        acc = QColor(self._accent or pal["accent"])

        inset = 3.0 - self._hover * 2.0
        r = QRectF(inset, inset, self.width() - inset * 2, self.height() - inset * 2)

        if self._hover > 0.02:
            halo = QColor(acc)
            halo.setAlpha(int(42 * self._hover))
            p.setPen(QPen(halo, 4.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 9, 9)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal["bg1"]))
        p.drawRoundedRect(r, 8, 8)

        if self._hover > 0.02:
            wash = QColor(acc)
            wash.setAlpha(int(18 * self._hover))
            p.setBrush(wash)
            p.drawRoundedRect(r, 8, 8)

        bc = QColor(pal["border"])
        if self._hover > 0.01:
            bc = QColor(
                int(bc.red() + (acc.red() - bc.red()) * self._hover),
                int(bc.green() + (acc.green() - bc.green()) * self._hover),
                int(bc.blue() + (acc.blue() - bc.blue()) * self._hover),
            )
        p.setPen(QPen(bc, 1.25))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 8, 8)
        p.end()
