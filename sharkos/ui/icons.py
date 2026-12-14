"""Crisp vector QPainter icons with neon glow for SharkOS dock, top bar, and apps."""
from __future__ import annotations

import math
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def draw_vector_icon(name: str, size: int = 24, color: str = "#c8d1e0", glow: str | None = None) -> QPixmap:
    dpr = 2
    px = QPixmap(size * dpr, size * dpr)
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)

    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = float(size)

    def paint_shape(pen_col: QColor, width: float):
        pen = QPen(pen_col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if name == "shark":
            path = QPainterPath()
            path.moveTo(s * 0.14, s * 0.68)
            path.cubicTo(s * 0.28, s * 0.45, s * 0.46, s * 0.44, s * 0.52, s * 0.18)
            path.cubicTo(s * 0.57, s * 0.36, s * 0.66, s * 0.46, s * 0.86, s * 0.56)
            path.cubicTo(s * 0.67, s * 0.62, s * 0.55, s * 0.72, s * 0.38, s * 0.78)
            path.closeSubpath()
            p.drawPath(path)
            p.drawLine(QPointF(s * 0.12, s * 0.82), QPointF(s * 0.88, s * 0.82))

        elif name == "terminal":
            p.drawRoundedRect(QRectF(s * 0.12, s * 0.16, s * 0.76, s * 0.68), 3.5, 3.5)
            path = QPainterPath()
            path.moveTo(s * 0.26, s * 0.37)
            path.lineTo(s * 0.42, s * 0.50)
            path.lineTo(s * 0.26, s * 0.63)
            p.drawPath(path)
            p.drawLine(QPointF(s * 0.48, s * 0.63), QPointF(s * 0.70, s * 0.63))

        elif name == "browser":
            r = s * 0.37
            cx, cy = s * 0.5, s * 0.5
            p.drawEllipse(QPointF(cx, cy), r, r)
            p.drawEllipse(QPointF(cx, cy), r * 0.48, r)
            p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
            p.drawLine(QPointF(cx - r * 0.85, cy - r * 0.48), QPointF(cx + r * 0.85, cy - r * 0.48))
            p.drawLine(QPointF(cx - r * 0.85, cy + r * 0.48), QPointF(cx + r * 0.85, cy + r * 0.48))

        elif name == "files":
            path = QPainterPath()
            path.moveTo(s * 0.12, s * 0.28)
            path.lineTo(s * 0.38, s * 0.28)
            path.lineTo(s * 0.46, s * 0.37)
            path.lineTo(s * 0.88, s * 0.37)
            path.lineTo(s * 0.88, s * 0.80)
            path.lineTo(s * 0.12, s * 0.80)
            path.closeSubpath()
            p.drawPath(path)

        elif name == "monitor":
            p.drawRoundedRect(QRectF(s * 0.12, s * 0.16, s * 0.76, s * 0.68), 3.5, 3.5)
            path = QPainterPath()
            path.moveTo(s * 0.20, s * 0.56)
            path.lineTo(s * 0.35, s * 0.56)
            path.lineTo(s * 0.44, s * 0.33)
            path.lineTo(s * 0.55, s * 0.70)
            path.lineTo(s * 0.65, s * 0.47)
            path.lineTo(s * 0.80, s * 0.47)
            p.drawPath(path)

        elif name == "settings":
            cx, cy = s * 0.5, s * 0.5
            p.drawEllipse(QPointF(cx, cy), s * 0.14, s * 0.14)
            p.drawEllipse(QPointF(cx, cy), s * 0.29, s * 0.29)
            for i in range(8):
                ang = i * math.pi / 4.0
                p.drawLine(
                    QPointF(cx + math.cos(ang) * s * 0.29, cy + math.sin(ang) * s * 0.29),
                    QPointF(cx + math.cos(ang) * s * 0.39, cy + math.sin(ang) * s * 0.39),
                )

        elif name == "tools":
            cx, cy = s * 0.5, s * 0.5
            path = QPainterPath()
            path.moveTo(cx, s * 0.13)
            path.lineTo(s * 0.83, s * 0.27)
            path.lineTo(s * 0.83, s * 0.53)
            path.cubicTo(s * 0.83, s * 0.72, s * 0.67, s * 0.84, cx, s * 0.90)
            path.cubicTo(s * 0.33, s * 0.84, s * 0.17, s * 0.72, s * 0.17, s * 0.53)
            path.lineTo(s * 0.17, s * 0.27)
            path.closeSubpath()
            p.drawPath(path)
            bolt = QPainterPath()
            bolt.moveTo(s * 0.54, s * 0.31)
            bolt.lineTo(s * 0.40, s * 0.53)
            bolt.lineTo(s * 0.53, s * 0.53)
            bolt.lineTo(s * 0.45, s * 0.73)
            p.drawPath(bolt)

        elif name == "about":
            cx, cy = s * 0.5, s * 0.5
            p.drawEllipse(QPointF(cx, cy), s * 0.37, s * 0.37)
            p.drawLine(QPointF(cx, s * 0.46), QPointF(cx, s * 0.70))
            p.drawPoint(QPointF(cx, s * 0.33))

        elif name == "wifi":
            cx, cy = s * 0.5, s * 0.74
            for rad in (s * 0.18, s * 0.34, s * 0.50):
                p.drawArc(QRectF(cx - rad, cy - rad, rad * 2, rad * 2), 42 * 16, 96 * 16)
            p.drawEllipse(QPointF(cx, cy), 1.4, 1.4)

        elif name == "volume":
            path = QPainterPath()
            path.moveTo(s * 0.16, s * 0.40)
            path.lineTo(s * 0.32, s * 0.40)
            path.lineTo(s * 0.50, s * 0.24)
            path.lineTo(s * 0.50, s * 0.76)
            path.lineTo(s * 0.32, s * 0.60)
            path.lineTo(s * 0.16, s * 0.60)
            path.closeSubpath()
            p.drawPath(path)
            p.drawArc(QRectF(s * 0.42, s * 0.32, s * 0.28, s * 0.36), -55 * 16, 110 * 16)
            p.drawArc(QRectF(s * 0.36, s * 0.20, s * 0.46, s * 0.60), -55 * 16, 110 * 16)

        elif name == "battery":
            p.drawRoundedRect(QRectF(s * 0.12, s * 0.30, s * 0.68, s * 0.40), 2.5, 2.5)
            p.drawLine(QPointF(s * 0.85, s * 0.42), QPointF(s * 0.85, s * 0.58))
            p.fillRect(QRectF(s * 0.18, s * 0.36, s * 0.48, s * 0.28), pen_col)

        elif name == "sun":
            cx, cy = s * 0.5, s * 0.5
            p.drawEllipse(QPointF(cx, cy), s * 0.20, s * 0.20)
            for i in range(8):
                a = i * math.pi / 4
                p.drawLine(QPointF(cx + math.cos(a) * s * 0.28, cy + math.sin(a) * s * 0.28),
                           QPointF(cx + math.cos(a) * s * 0.39, cy + math.sin(a) * s * 0.39))

        elif name == "moon":
            path = QPainterPath()
            path.moveTo(s * 0.62, s * 0.18)
            path.cubicTo(s * 0.34, s * 0.22, s * 0.20, s * 0.52, s * 0.36, s * 0.74)
            path.cubicTo(s * 0.50, s * 0.88, s * 0.74, s * 0.84, s * 0.82, s * 0.66)
            path.cubicTo(s * 0.60, s * 0.70, s * 0.46, s * 0.50, s * 0.62, s * 0.18)
            p.drawPath(path)

        elif name == "back":
            p.drawLine(QPointF(s * 0.76, s * 0.50), QPointF(s * 0.24, s * 0.50))
            p.drawLine(QPointF(s * 0.46, s * 0.28), QPointF(s * 0.24, s * 0.50))
            p.drawLine(QPointF(s * 0.46, s * 0.72), QPointF(s * 0.24, s * 0.50))

        elif name == "forward":
            p.drawLine(QPointF(s * 0.24, s * 0.50), QPointF(s * 0.76, s * 0.50))
            p.drawLine(QPointF(s * 0.54, s * 0.28), QPointF(s * 0.76, s * 0.50))
            p.drawLine(QPointF(s * 0.54, s * 0.72), QPointF(s * 0.76, s * 0.50))

        elif name == "reload":
            p.drawArc(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60), 35 * 16, 290 * 16)
            p.drawLine(QPointF(s * 0.76, s * 0.20), QPointF(s * 0.76, s * 0.40))
            p.drawLine(QPointF(s * 0.58, s * 0.38), QPointF(s * 0.76, s * 0.40))

        elif name == "star":
            cx, cy = s * 0.5, s * 0.5
            pts = []
            for i in range(10):
                ang = -math.pi / 2 + i * math.pi / 5
                rad = s * 0.38 if i % 2 == 0 else s * 0.17
                pts.append(QPointF(cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
            path = QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            path.closeSubpath()
            p.drawPath(path)

        elif name == "file":
            path = QPainterPath()
            path.moveTo(s * 0.22, s * 0.14)
            path.lineTo(s * 0.60, s * 0.14)
            path.lineTo(s * 0.78, s * 0.32)
            path.lineTo(s * 0.78, s * 0.86)
            path.lineTo(s * 0.22, s * 0.86)
            path.closeSubpath()
            p.drawPath(path)
            p.drawLine(QPointF(s * 0.60, s * 0.14), QPointF(s * 0.60, s * 0.32))
            p.drawLine(QPointF(s * 0.60, s * 0.32), QPointF(s * 0.78, s * 0.32))

        elif name == "code":
            p.drawLine(QPointF(s * 0.34, s * 0.30), QPointF(s * 0.16, s * 0.50))
            p.drawLine(QPointF(s * 0.16, s * 0.50), QPointF(s * 0.34, s * 0.70))
            p.drawLine(QPointF(s * 0.66, s * 0.30), QPointF(s * 0.84, s * 0.50))
            p.drawLine(QPointF(s * 0.84, s * 0.50), QPointF(s * 0.66, s * 0.70))
            p.drawLine(QPointF(s * 0.56, s * 0.24), QPointF(s * 0.44, s * 0.76))

    if glow:
        gc = QColor(glow)
        gc.setAlpha(95)
        paint_shape(gc, 4.4)
    paint_shape(QColor(color), 1.85)
    p.end()
    return px


def make_icon(name: str, size: int = 24, color: str = "#c8d1e0", glow: str | None = None) -> QIcon:
    return QIcon(draw_vector_icon(name, size, color, glow))
