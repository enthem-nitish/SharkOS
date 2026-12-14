"""
SharkOS Live System Monitor (psutil telemetry + custom QPainter neon charts).

- Updates every 1000ms using psutil
- Custom anti-aliased QPainter line charts with grid background, neon stroke, and gradient fill
- Live CPU %, RAM usage, Network RX/TX throughput, Disk gauge, and live Process Table
"""
from __future__ import annotations

from collections import deque
import psutil

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..core.shell import human
from ..core.system import get_system
from ..ui.theme import get_theme


class NeonLineChart(QFrame):
    """Custom QPainter live telemetry chart with grid lines, neon glow stroke, and area fill."""

    def __init__(self, title: str, color_hex: str, secondary_hex: str | None = None,
                 max_val: float = 100.0, unit: str = "%", parent=None):
        super().__init__(parent)
        self.title = title
        self.color_hex = color_hex
        self.secondary_hex = secondary_hex
        self.max_val = max_val
        self.auto_scale = max_val <= 0
        self.unit = unit
        self.subtitle = ""
        self.series1: deque[float] = deque([0.0] * 60, maxlen=60)
        self.series2: deque[float] = deque([0.0] * 60, maxlen=60)
        self.setMinimumHeight(165)

    def push(self, v1: float, v2: float = 0.0, subtitle: str = ""):
        self.series1.append(v1)
        self.series2.append(v2)
        self.subtitle = subtitle
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme().palette()

        outer = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setBrush(QColor(pal["bg0"]))
        p.setPen(QPen(QColor(pal["border"]), 1.2))
        p.drawRoundedRect(outer, 8, 8)

        # Header text
        p.setFont(get_theme().ui_font(12, QFont.Weight.Bold))
        p.setPen(QColor(pal["text"]))
        p.drawText(QRectF(14, 10, 220, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.title)

        p.setFont(get_theme().mono_font(12, bold=True))
        p.setPen(QColor(self.color_hex))
        p.drawText(
            QRectF(self.width() - 260, 10, 246, 20),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            self.subtitle,
        )

        plot = QRectF(14, 38, self.width() - 28, self.height() - 50)
        if plot.width() < 20 or plot.height() < 20:
            p.end()
            return

        # Subtle dot/line grid
        grid_pen = QPen(QColor(pal["border"]), 0.8, Qt.PenStyle.DotLine)
        p.setPen(grid_pen)
        for row in range(1, 4):
            gy = plot.top() + plot.height() * row / 4.0
            p.drawLine(QPointF(plot.left(), gy), QPointF(plot.right(), gy))
        for col in range(1, 6):
            gx = plot.left() + plot.width() * col / 6.0
            p.drawLine(QPointF(gx, plot.top()), QPointF(gx, plot.bottom()))

        ceil_v = self.max_val
        if self.auto_scale:
            ceil_v = max(10.0, max(max(self.series1), max(self.series2)) * 1.25)

        def draw_curve(vals: deque[float], hex_c: str):
            pts = []
            n = len(vals)
            for i, v in enumerate(vals):
                x = plot.left() + plot.width() * (i / max(1, n - 1))
                clamped = max(0.0, min(1.0, v / ceil_v))
                y = plot.bottom() - plot.height() * clamped
                pts.append(QPointF(x, y))
            if len(pts) < 2:
                return

            line_path = QPainterPath(pts[0])
            for pt in pts[1:]:
                line_path.lineTo(pt)

            area_path = QPainterPath(line_path)
            area_path.lineTo(QPointF(plot.right(), plot.bottom()))
            area_path.lineTo(QPointF(plot.left(), plot.bottom()))
            area_path.closeSubpath()

            base_c = QColor(hex_c)
            grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
            c_top = QColor(base_c); c_top.setAlpha(72)
            c_bot = QColor(base_c); c_bot.setAlpha(4)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bot)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawPath(area_path)

            glow = QColor(base_c); glow.setAlpha(65)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(glow, 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(line_path)

            p.setPen(QPen(base_c, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(line_path)

        if self.secondary_hex:
            draw_curve(self.series2, self.secondary_hex)
        draw_curve(self.series1, self.color_hex)
        p.end()


class MonitorApp(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        net0 = psutil.net_io_counters()
        self._last_rx = net0.bytes_recv if net0 else 0
        self._last_tx = net0.bytes_sent if net0 else 0

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)

        # Top KPI summary strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_cpu = self._mk_kpi("CPU LOAD", "#00ff9c")
        self.kpi_ram = self._mk_kpi("MEMORY", "#00d9ff")
        self.kpi_disk = self._mk_kpi("ROOT DISK (/)", "#7c5cff")
        self.kpi_net = self._mk_kpi("NET TRAFFIC", "#ff3860")
        for frame, _ in (self.kpi_cpu, self.kpi_ram, self.kpi_disk, self.kpi_net):
            kpi_row.addWidget(frame, 1)
        root.addLayout(kpi_row)

        # Charts Grid (CPU, RAM, Network)
        charts_grid = QGridLayout()
        charts_grid.setSpacing(10)
        self.chart_cpu = NeonLineChart("CPU Utilization (60s)", "#00ff9c", max_val=100.0)
        self.chart_ram = NeonLineChart("Memory Pressure (60s)", "#00d9ff", max_val=100.0)
        self.chart_net = NeonLineChart("Network Throughput — RX (Purple) / TX (Red)", "#7c5cff", secondary_hex="#ff3860", max_val=0.0)
        charts_grid.addWidget(self.chart_cpu, 0, 0)
        charts_grid.addWidget(self.chart_ram, 0, 1)
        charts_grid.addWidget(self.chart_net, 1, 0, 1, 2)
        root.addLayout(charts_grid, 3)

        # Live Process Table
        proc_hdr = QLabel("ACTIVE SYSTEM & SANDBOX PROCESSES")
        proc_hdr.setFont(get_theme().mono_font(11, bold=True))
        root.addWidget(proc_hdr)
        self.proc_hdr = proc_hdr

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["PID", "USER", "CPU %", "MEM %", "COMMAND"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 2)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._sample)
        self._timer.start(1000)

        get_theme().changed.connect(self.refresh_style)
        self.refresh_style()
        self._sample()

    def _mk_kpi(self, title: str, color: str) -> tuple[QFrame, QLabel]:
        f = QFrame()
        f.setProperty("kpiAccent", color)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(2)
        t = QLabel(title)
        t.setFont(get_theme().mono_font(10, bold=True))
        t.setStyleSheet("color: #8490a6; border:none; background:transparent;")
        v = QLabel("--")
        v.setFont(get_theme().mono_font(16, bold=True))
        v.setStyleSheet(f"color: {color}; border:none; background:transparent;")
        lay.addWidget(t)
        lay.addWidget(v)
        return f, v

    def _sample(self):
        cpu = psutil.cpu_percent()
        vm = psutil.virtual_memory()
        try:
            du = psutil.disk_usage("/")
            disk_pct = du.percent
        except Exception:
            disk_pct = 27.0

        net = psutil.net_io_counters()
        rx_rate = max(0, (net.bytes_recv - self._last_rx)) if net else 0
        tx_rate = max(0, (net.bytes_sent - self._last_tx)) if net else 0
        if net:
            self._last_rx, self._last_tx = net.bytes_recv, net.bytes_sent

        self.kpi_cpu[1].setText(f"{cpu:5.1f}%")
        self.kpi_ram[1].setText(f"{human(vm.used)}B / {human(vm.total)}B")
        self.kpi_disk[1].setText(f"{disk_pct:.1f}% used")
        self.kpi_net[1].setText(f"↓ {human(rx_rate)}B/s  ↑ {human(tx_rate)}B/s")

        self.chart_cpu.push(cpu, subtitle=f"{cpu:.1f}%  ({psutil.cpu_count()} threads)")
        self.chart_ram.push(vm.percent, subtitle=f"{vm.percent:.1f}%  ({human(vm.used)}B)")
        self.chart_net.push(
            rx_rate / 1024.0,
            tx_rate / 1024.0,
            subtitle=f"RX {human(rx_rate)}B/s  •  TX {human(tx_rate)}B/s",
        )

        procs = sorted(get_system().live_procs(), key=lambda x: x["cpu"], reverse=True)[:16]
        self.table.setRowCount(len(procs))
        for r, p in enumerate(procs):
            vals = [str(p["pid"]), p["user"], f"{p['cpu']:.1f}", f"{p['mem']:.1f}", p["cmd"]]
            for c, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                it.setFont(get_theme().mono_font(11))
                self.table.setItem(r, c, it)

    def refresh_style(self):
        pal = get_theme().palette()
        self.setStyleSheet(f"background: {pal['bg1']};")
        for frame, _ in (self.kpi_cpu, self.kpi_ram, self.kpi_disk, self.kpi_net):
            frame.setStyleSheet(
                f"QFrame {{ background: {pal['bg0']}; border: 1px solid {pal['border']}; border-radius: 8px; }}"
            )
        self.proc_hdr.setStyleSheet(f"color: {pal['muted']};")
        self.table.setStyleSheet(
            f"""
            QTableWidget {{
                background: {pal['bg0']}; color: {pal['text']};
                border: 1px solid {pal['border']}; border-radius: 8px; gridline-color: {pal['border']};
            }}
            QHeaderView::section {{
                background: {pal['bg2']}; color: {pal['accent']}; border: none;
                border-bottom: 1px solid {pal['border']}; padding: 5px 8px; font-weight: bold;
            }}
            QTableWidget::item:selected {{ background: rgba(0, 255, 156, 35); color: {pal['accent']}; }}
            """
        )
