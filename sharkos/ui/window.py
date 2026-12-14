"""
Floating custom frameless Window for SharkOS desktop apps.

- 36px custom title bar with 3 macOS-style dots on the LEFT (close/min/max)
- Centered title with live pulsing green status dot
- Neon accent border + QGraphicsDropShadowEffect glow when focused
- Draggable title bar, double-click to maximize/restore, corner QSizeGrips + edge resize
- Smooth 60fps open (0.92 -> 1.0 scale + fade-in, 200ms) and close (1.0 -> 0.92 + fade-out, 150ms)
"""
from __future__ import annotations

import math

from PyQt6.QtCore import (
    QEasingCurve, QEvent, QParallelAnimationGroup, QPoint, QPropertyAnimation,
    QRect, QRectF, Qt, QTimer, pyqtSignal,
)
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QHBoxLayout,
    QLabel, QPushButton, QSizeGrip, QVBoxLayout, QWidget,
)

from .theme import get_theme


class TrafficDot(QPushButton):
    """macOS-style traffic light window control button with hover glyph."""

    def __init__(self, fill: str, glyph: str, tooltip: str, parent=None):
        super().__init__(parent)
        self._fill = fill
        self._glyph = glyph
        self._hover = False
        self.setFixedSize(13, 13)
        self.setToolTip(tooltip)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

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
        col = QColor(self._fill)
        if self._hover:
            col = col.lighter(115)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawEllipse(QRectF(1, 1, 11, 11))
        if self._hover:
            p.setPen(QPen(QColor("#141418"), 1.5))
            p.setFont(get_theme().ui_font(9, QFont.Weight.Bold))
            p.drawText(QRectF(0, -0.5, 13, 13), Qt.AlignmentFlag.AlignCenter, self._glyph)
        p.end()


class PulseDot(QWidget):
    """Live pulsing neon green status indicator in the window title bar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._t = 0.0
        self.setFixedSize(14, 14)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._step)
        self._timer.start(60)

    def _step(self):
        self._t += 0.16
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pulse = (math.sin(self._t) + 1.0) * 0.5
        acc = QColor(get_theme().palette()["accent"])
        halo = QColor(acc)
        halo.setAlpha(int(35 + 80 * pulse))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        r_outer = 4.2 + 2.2 * pulse
        p.drawEllipse(QRectF(7 - r_outer, 7 - r_outer, r_outer * 2, r_outer * 2))
        p.setBrush(acc)
        p.drawEllipse(QRectF(4.2, 4.2, 5.6, 5.6))
        p.end()


class TitleBar(QFrame):
    close_clicked = pyqtSignal()
    min_clicked = pyqtSignal()
    max_clicked = pyqtSignal()

    def __init__(self, title: str, win: "FloatingWindow"):
        super().__init__(win)
        self._win = win
        self._drag_offset: QPoint | None = None
        self.setFixedHeight(36)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(8)

        # Left macOS-style dots
        dots_box = QHBoxLayout()
        dots_box.setSpacing(7)
        self.btn_close = TrafficDot("#ff3860", "×", "Close")
        self.btn_min = TrafficDot("#ffb84d", "–", "Minimize")
        self.btn_max = TrafficDot("#00ff9c", "+", "Maximize / Restore")
        self.btn_close.clicked.connect(self.close_clicked.emit)
        self.btn_min.clicked.connect(self.min_clicked.emit)
        self.btn_max.clicked.connect(self.max_clicked.emit)
        dots_box.addWidget(self.btn_close)
        dots_box.addWidget(self.btn_min)
        dots_box.addWidget(self.btn_max)
        lay.addLayout(dots_box)

        lay.addStretch(1)

        # Centered live status dot + title
        center_box = QHBoxLayout()
        center_box.setSpacing(6)
        self.pulse = PulseDot(self)
        self.title_lbl = QLabel(title)
        self.title_lbl.setFont(get_theme().ui_font(12, QFont.Weight.DemiBold))
        center_box.addWidget(self.pulse)
        center_box.addWidget(self.title_lbl)
        lay.addLayout(center_box)

        lay.addStretch(1)
        # Right balance spacer matching left dots width (53px)
        spacer = QWidget()
        spacer.setFixedWidth(53)
        lay.addWidget(spacer)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._win.focus_self()
            if not self._win.is_maximized:
                self._drag_offset = e.globalPosition().toPoint() - self._win.pos()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag_offset is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            if self._win.is_maximized:
                return
            parent = self._win.parentWidget()
            new_pos = e.globalPosition().toPoint() - self._drag_offset
            if parent:
                nx = max(-self._win.width() + 120, min(parent.width() - 80, new_pos.x()))
                ny = max(0, min(parent.height() - 42, new_pos.y()))
                self._win.move(nx, ny)
            else:
                self._win.move(new_pos)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag_offset = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.max_clicked.emit()


class FloatingWindow(QFrame):
    """Custom floating desktop window inside the SharkOS workspace."""
    focused = pyqtSignal(object)
    closed = pyqtSignal(object)
    minimized = pyqtSignal(object)

    def __init__(self, app_id: str, title: str, content: QWidget, workspace: int = 1, parent=None):
        super().__init__(parent)
        self.app_id = app_id
        self.title = title
        self.content = content
        self.workspace = workspace
        self.is_focused = False
        self.is_maximized = False
        self.is_minimized = False
        self._normal_geom = QRect(120, 60, 880, 560)
        self._closing = False
        self.pid: int = 0

        self.setMinimumSize(420, 280)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        # Neon shadow glow effect (skipped for Chromium WebEngine so hardware video renders directly)
        self._uses_webengine = (app_id == "browser")
        self._shadow = None
        if not self._uses_webengine:
            self._shadow = QGraphicsDropShadowEffect(self)
            self._shadow.setOffset(0, 6)
            self._shadow.setBlurRadius(28)
            self.setGraphicsEffect(self._shadow)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)

        self.title_bar = TitleBar(title, self)
        self.title_bar.close_clicked.connect(self.animate_close)
        self.title_bar.min_clicked.connect(self.minimize_window)
        self.title_bar.max_clicked.connect(self.toggle_maximize)
        outer.addWidget(self.title_bar)

        body_wrap = QWidget(self)
        body_lay = QVBoxLayout(body_wrap)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(0)
        body_lay.addWidget(content, 1)

        # Bottom resize grip bar (clean, invisible until hovered)
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(2, 0, 2, 2)
        grip_row.setSpacing(0)
        self.grip_bl = QSizeGrip(self)
        self.grip_bl.setFixedSize(12, 10)
        self.grip_bl.setStyleSheet("background: transparent;")
        self.grip_br = QSizeGrip(self)
        self.grip_br.setFixedSize(12, 10)
        self.grip_br.setStyleSheet("background: transparent;")
        grip_row.addWidget(self.grip_bl, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        grip_row.addStretch(1)
        grip_row.addWidget(self.grip_br, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        body_lay.addLayout(grip_row)
        outer.addWidget(body_wrap, 1)

        self._install_focus_filter(self)
        get_theme().changed.connect(self.refresh_style)
        self.refresh_style()

    def _install_focus_filter(self, w: QWidget):
        w.installEventFilter(self)
        for child in w.findChildren(QWidget):
            child.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.MouseButtonPress:
            if not self.is_focused:
                self.focus_self()
        elif ev.type() == QEvent.Type.ChildAdded and isinstance(ev.child(), QWidget):
            ev.child().installEventFilter(self)
        return super().eventFilter(obj, ev)

    def set_window_title(self, text: str):
        self.title = text
        self.title_bar.title_lbl.setText(text)

    def focus_self(self):
        self.raise_()
        self.focused.emit(self)

    def set_focused_state(self, active: bool):
        self.is_focused = active
        self.refresh_style()

    def refresh_style(self):
        pal = get_theme().palette()
        acc = pal["accent"]
        border_col = acc if self.is_focused else pal["border"]
        self.setStyleSheet(
            f"""
            FloatingWindow {{
                background-color: {pal['bg1']};
                border: 1.5px solid {border_col};
                border-radius: {'0px' if self.is_maximized else '9px'};
            }}
            """
        )
        self.title_bar.setStyleSheet(
            f"""
            TitleBar {{
                background-color: {pal['bg0']};
                border-bottom: 1px solid {pal['border']};
                border-top-left-radius: {'0px' if self.is_maximized else '8px'};
                border-top-right-radius: {'0px' if self.is_maximized else '8px'};
            }}
            """
        )
        self.title_bar.title_lbl.setStyleSheet(
            f"color: {pal['text'] if self.is_focused else pal['muted']}; background: transparent; border: none;"
        )
        if self._shadow is not None:
            if self.is_focused:
                c = QColor(acc)
                c.setAlpha(95)
                self._shadow.setColor(c)
                self._shadow.setBlurRadius(30)
            else:
                self._shadow.setColor(QColor(0, 0, 0, 175))
                self._shadow.setBlurRadius(22)

    # -------------------------------------------------------- animations
    @staticmethod
    def _scaled_rect(rect: QRect, factor: float) -> QRect:
        nw = int(rect.width() * factor)
        nh = int(rect.height() * factor)
        nx = rect.x() + (rect.width() - nw) // 2
        ny = rect.y() + (rect.height() - nh) // 2
        return QRect(nx, ny, nw, nh)

    def animate_open(self, target_geom: QRect):
        self._normal_geom = QRect(target_geom)
        start_geom = self._scaled_rect(target_geom, 0.92)
        self.setGeometry(start_geom)
        self.show()
        self.focus_self()

        grp = QParallelAnimationGroup(self)
        a_geom = QPropertyAnimation(self, b"geometry", grp)
        a_geom.setDuration(200)
        a_geom.setStartValue(start_geom)
        a_geom.setEndValue(target_geom)
        a_geom.setEasingCurve(QEasingCurve.Type.OutCubic)
        grp.addAnimation(a_geom)

        if not self._uses_webengine:
            op = QGraphicsOpacityEffect(self.content)
            self.content.setGraphicsEffect(op)
            a_fade = QPropertyAnimation(op, b"opacity", grp)
            a_fade.setDuration(200)
            a_fade.setStartValue(0.0)
            a_fade.setEndValue(1.0)
            a_fade.setEasingCurve(QEasingCurve.Type.OutCubic)
            grp.addAnimation(a_fade)
            grp.finished.connect(lambda: self.content.setGraphicsEffect(None))

        self._open_anim = grp
        grp.start()

    def animate_close(self):
        if self._closing:
            return
        self._closing = True
        cur = self.geometry()
        end_geom = self._scaled_rect(cur, 0.92)

        grp = QParallelAnimationGroup(self)
        a_geom = QPropertyAnimation(self, b"geometry", grp)
        a_geom.setDuration(150)
        a_geom.setStartValue(cur)
        a_geom.setEndValue(end_geom)
        a_geom.setEasingCurve(QEasingCurve.Type.InCubic)
        grp.addAnimation(a_geom)

        if not self._uses_webengine:
            op = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(op)
            a_fade = QPropertyAnimation(op, b"opacity", grp)
            a_fade.setDuration(150)
            a_fade.setStartValue(1.0)
            a_fade.setEndValue(0.0)
            a_fade.setEasingCurve(QEasingCurve.Type.InCubic)
            grp.addAnimation(a_fade)

        grp.finished.connect(self._finalize_close)
        self._close_anim = grp
        grp.start()

    def _finalize_close(self):
        self.hide()
        self.closed.emit(self)
        self.deleteLater()

    def minimize_window(self):
        self.is_minimized = True
        self.hide()
        self.minimized.emit(self)

    def restore_from_minimize(self):
        self.is_minimized = False
        self.show()
        self.focus_self()

    def toggle_maximize(self):
        parent = self.parentWidget()
        if not parent:
            return
        if not self.is_maximized:
            self._normal_geom = self.geometry()
            self.is_maximized = True
            avail = QRect(60, 0, parent.width() - 60, parent.height())
            self._animate_to_rect(avail)
        else:
            self.is_maximized = False
            self._animate_to_rect(self._normal_geom)
        self.refresh_style()

    def _animate_to_rect(self, target: QRect):
        anim = QPropertyAnimation(self, b"geometry", self)
        anim.setDuration(160)
        anim.setStartValue(self.geometry())
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._max_anim = anim
        anim.start()
