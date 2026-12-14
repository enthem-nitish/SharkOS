"""
SharkOS Main Frameless Fullscreen Desktop & Window Compositor.

Integrates:
- 30px Glassmorphic TopBar
- 60px -> 200px Auto-Expanding Kali LeftDock
- Custom QPainter DesktopCanvas (gradients, dot-matrix/grid pattern, subtle matrix rain, right-click menu)
- FloatingWindow z-order, focus glow, workspaces (1-4), minimize/restore, and PID linkage
- 60fps BootScreen transition + brightness dimmer overlay
"""
from __future__ import annotations

import random

from PyQt6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QAction, QColor, QKeySequence, QLinearGradient, QPainter, QPen,
    QRadialGradient, QShortcut,
)
from PyQt6.QtWidgets import QApplication, QMainWindow, QMenu, QVBoxLayout, QWidget

from ..apps.about import AboutApp
from ..apps.browser import BrowserApp
from ..apps.files import FilesApp
from ..apps.monitor import MonitorApp
from ..apps.settings import SettingsApp
from ..apps.terminal import TerminalApp
from ..apps.tools_hub import ToolsHubApp
from ..core.system import get_system
from .boot import BootScreen
from .dock import LeftDock
from .theme import get_theme
from .topbar import TopBar
from .window import FloatingWindow


MATRIX_GLYPHS = "01アイウエオカキクケコSHARKOS"


class BrightnessOverlay(QWidget):
    """Click-through dimmer layer controlled by the Settings brightness slider."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._brightness = 100

    def set_brightness(self, val: int):
        self._brightness = val
        self.setVisible(val < 99)
        self.update()

    def paintEvent(self, _):
        if self._brightness >= 99:
            return
        p = QPainter(self)
        alpha = int((100 - self._brightness) * 2.1)
        p.fillRect(self.rect(), QColor(0, 0, 0, max(0, min(170, alpha))))
        p.end()


class DesktopCanvas(QWidget):
    """Wallpaper renderer (gradient + dot-matrix / grid + subtle matrix rain) + window host."""

    def __init__(self, desktop: "SharkDesktop", parent=None):
        super().__init__(parent)
        self._desktop = desktop
        self._drops: list[list[float]] = []
        self._tick_n = 0

        self._rain_timer = QTimer(self)
        self._rain_timer.timeout.connect(self._step_rain)
        self._rain_timer.start(45)

        get_theme().wallpaper_changed.connect(lambda _: self.update())
        get_theme().changed.connect(self.update)

    def resizeEvent(self, e):
        w = max(600, self.width())
        h = max(400, self.height())
        cols = max(18, w // 44)
        self._drops = [[i * 44.0 + 18, random.uniform(-h, h), random.uniform(1.4, 3.2)] for i in range(cols)]
        super().resizeEvent(e)

    def _step_rain(self):
        if not get_theme().matrix_rain or not get_theme().dark_mode:
            return
        self._tick_n += 1
        h = max(400, self.height())
        for d in self._drops:
            d[1] += d[2]
            if d[1] > h + 90:
                d[1] = random.uniform(-180, -20)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tm = get_theme()
        pal = tm.palette()
        w, h = self.width(), self.height()

        if not tm.dark_mode:
            grad = QLinearGradient(0, 0, w, h)
            grad.setColorAt(0.0, QColor("#e6ebf5"))
            grad.setColorAt(1.0, QColor("#d5deed"))
            p.fillRect(0, 0, w, h, grad)
        else:
            wp = tm.wallpaper
            grad = QLinearGradient(0, 0, w, h)
            if wp == "parrot_nebula":
                grad.setColorAt(0.0, QColor("#070d14"))
                grad.setColorAt(0.5, QColor("#0b1826"))
                grad.setColorAt(1.0, QColor("#130d24"))
                aura_c = QColor(0, 217, 255, 36)
            elif wp == "red_ops":
                grad.setColorAt(0.0, QColor("#0d080c"))
                grad.setColorAt(0.55, QColor("#170b12"))
                grad.setColorAt(1.0, QColor("#0a0a10"))
                aura_c = QColor(255, 56, 96, 36)
            elif wp == "cyber_grid":
                grad.setColorAt(0.0, QColor("#090912"))
                grad.setColorAt(0.6, QColor("#111024"))
                grad.setColorAt(1.0, QColor("#09131a"))
                aura_c = QColor(124, 92, 255, 38)
            else:  # matrix_abyss
                grad.setColorAt(0.0, QColor("#08090e"))
                grad.setColorAt(0.55, QColor("#0d1118"))
                grad.setColorAt(1.0, QColor("#090d12"))
                aura_c = QColor(0, 255, 156, 30)
            p.fillRect(0, 0, w, h, grad)

            # Radial neon cyber glow
            rad = QRadialGradient(w * 0.54, h * 0.46, max(w, h) * 0.46)
            rad.setColorAt(0.0, aura_c)
            rad.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.fillRect(0, 0, w, h, rad)

        # Subtle dot-matrix / tactical grid pattern
        step = 32
        if tm.wallpaper == "cyber_grid" and tm.dark_mode:
            p.setPen(QPen(QColor(124, 92, 255, 20), 1))
            for x in range(60, w, step):
                p.drawLine(x, 0, x, h)
            for y in range(0, h, step):
                p.drawLine(60, y, w, y)
        else:
            dot_col = QColor(255, 255, 255, 18) if tm.dark_mode else QColor(20, 30, 55, 25)
            p.setPen(QPen(dot_col, 1.4))
            for x in range(76, w, step):
                for y in range(20, h, step):
                    p.drawPoint(x, y)

        # Subtle animated Matrix Rain overlay
        if tm.dark_mode and tm.matrix_rain:
            p.setFont(tm.mono_font(11))
            acc = QColor(pal["accent"])
            for idx, (dx, dy, _) in enumerate(self._drops):
                if dx < 64:
                    continue
                for tail in range(6):
                    yy = dy - tail * 15
                    if 0 <= yy <= h:
                        c = QColor(acc)
                        c.setAlpha(max(6, 38 - tail * 6))
                        p.setPen(c)
                        ch = MATRIX_GLYPHS[(idx * 5 + tail + self._tick_n // 2) % len(MATRIX_GLYPHS)]
                        p.drawText(int(dx), int(yy), ch)

        # Subtle centered desktop watermark emblem
        p.setFont(tm.mono_font(22, bold=True))
        wm_col = QColor(pal["accent"])
        wm_col.setAlpha(22 if tm.dark_mode else 35)
        p.setPen(wm_col)
        p.drawText(QRectF(60, h * 0.42, w - 60, 36), Qt.AlignmentFlag.AlignCenter, "S H A R K O S   2 . 0")
        p.setFont(tm.mono_font(11))
        wm_sub = QColor(pal["text"])
        wm_sub.setAlpha(24 if tm.dark_mode else 45)
        p.setPen(wm_sub)
        p.drawText(
            QRectF(60, h * 0.42 + 32, w - 60, 22),
            Qt.AlignmentFlag.AlignCenter,
            "OFFENSIVE SECURITY ENVIRONMENT  •  POWERED BY UNDOING",
        )
        p.end()

    def contextMenuEvent(self, e):
        # Only trigger when right-clicking directly on the desktop canvas
        if self.childAt(e.pos()) is not None:
            return
        m = QMenu(self)
        m.addAction(">_  Open Terminal", lambda: self._desktop.open_app("terminal"))
        m.addAction("#   Open Root Terminal", lambda: self._desktop.open_app("terminal", cmd="sudo su"))
        m.addAction("📁  Open File Manager", lambda: self._desktop.open_app("files"))
        m.addAction("🛡️  Offensive Tools Hub", lambda: self._desktop.open_app("tools"))
        m.addSeparator()

        wp_menu = m.addMenu("Change Wallpaper")
        for wid, wname in [
            ("matrix_abyss", "Matrix Abyss"),
            ("cyber_grid", "Cyber Grid"),
            ("parrot_nebula", "Parrot Nebula"),
            ("red_ops", "Red Team Ops"),
        ]:
            mark = "● " if get_theme().wallpaper == wid else "   "
            wp_menu.addAction(f"{mark}{wname}", lambda _, w=wid: get_theme().set_wallpaper(w))

        rain_act = QAction("Toggle Matrix Rain Overlay", self)
        rain_act.triggered.connect(self._toggle_rain)
        m.addAction(rain_act)

        m.addAction("⚙   Display & Theme Settings", lambda: self._desktop.open_app("settings"))
        m.addSeparator()
        m.addAction("⛶   Toggle Fullscreen / Windowed (F11)", self._desktop.toggle_fullscreen_mode)
        m.addAction("⏻   Power Off SharkOS", self._desktop.close)
        m.exec(e.globalPos())

    @staticmethod
    def _toggle_rain():
        tm = get_theme()
        tm.matrix_rain = not tm.matrix_rain
        tm.wallpaper_changed.emit(tm.wallpaper)


class SharkDesktop(QMainWindow):
    """Main native SharkOS desktop shell window."""

    APP_META = {
        "terminal": ("shark@shark:~ — Terminal", (860, 530)),
        "browser": ("SharkOS Web Browser (Chromium)", (980, 620)),
        "files": ("Files — /home/shark", (860, 540)),
        "monitor": ("System Monitor — Live Telemetry", (880, 580)),
        "settings": ("System Settings", (780, 560)),
        "tools": ("Offensive Security Tools Hub", (920, 570)),
        "about": ("About SharkOS", (640, 440)),
    }

    def __init__(self, skip_boot: bool = False):
        super().__init__()
        self.setWindowTitle("SharkOS — Powered by Undoing")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setMinimumSize(1024, 660)

        self.sys = get_system()
        self.sys.listeners.append(self._on_system_event)

        self.windows: list[FloatingWindow] = []
        self.current_workspace: int = 1
        self._cascade_step: int = 0

        central = QWidget(self)
        self.setCentralWidget(central)
        vlay = QVBoxLayout(central)
        vlay.setContentsMargins(0, 0, 0, 0)
        vlay.setSpacing(0)

        # Top glassmorphic bar (30px)
        self.topbar = TopBar(central)
        self.topbar.app_triggered.connect(lambda aid, cmd: self.open_app(aid, cmd=cmd or None))
        self.topbar.workspace_selected.connect(self.switch_workspace)
        self.topbar.power_requested.connect(self._handle_power)
        vlay.addWidget(self.topbar)

        # Main Desktop Canvas
        self.canvas = DesktopCanvas(self, central)
        vlay.addWidget(self.canvas, 1)

        # Left Auto-Expanding Kali Dock (overlays left 60px -> 200px of canvas)
        self.dock = LeftDock(self.canvas)
        self.dock.move(0, 0)
        self.dock.app_clicked.connect(self._on_dock_clicked)

        # Brightness dimmer overlay
        self.dimmer = BrightnessOverlay(central)
        self.dimmer.hide()
        get_theme().brightness_changed.connect(self.dimmer.set_brightness)

        # Fullscreen 60fps Boot Screen overlay
        self.boot_screen = BootScreen(central)
        self.boot_screen.boot_completed.connect(self._on_boot_finished)
        if skip_boot:
            self.boot_screen.hide()
            QTimer.singleShot(80, self._on_boot_finished)
        else:
            QTimer.singleShot(20, self.boot_screen.start_boot)

        # Global desktop shortcuts
        QShortcut(QKeySequence("Ctrl+Alt+T"), self, activated=lambda: self.open_app("terminal", force_new=True))
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_fullscreen_mode)

        get_theme().changed.connect(self._apply_global_theme)
        self._apply_global_theme()

    def _apply_global_theme(self):
        app = QApplication.instance()
        if app:
            app.setStyleSheet(get_theme().global_qss())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cw = self.centralWidget()
        if cw:
            self.boot_screen.setGeometry(cw.rect())
            self.dimmer.setGeometry(cw.rect())
            self.dimmer.raise_()
            if self.boot_screen.isVisible():
                self.boot_screen.raise_()
        self.dock.setFixedHeight(self.canvas.height())

    def _on_boot_finished(self):
        if not self.windows:
            self.open_app("terminal")

    # -------------------------------------------------------- power & display
    def toggle_fullscreen_mode(self):
        if self.isFullScreen():
            self.showNormal()
            scr = self.screen().availableGeometry()
            w, h = int(scr.width() * 0.88), int(scr.height() * 0.88)
            self.setGeometry(scr.x() + (scr.width() - w) // 2, scr.y() + (scr.height() - h) // 2, w, h)
        else:
            self.showFullScreen()

    def _handle_power(self, action: str):
        if action == "window_toggle":
            self.toggle_fullscreen_mode()
        elif action == "reboot":
            for w in list(self.windows):
                w.close()
            self.windows.clear()
            self._sync_dock()
            self.boot_screen.setGeometry(self.centralWidget().rect())
            self.boot_screen.start_boot()
        elif action in ("shutdown", "poweroff"):
            self.close()

    def _on_system_event(self, event: str, data):
        if event == "kill" and isinstance(data, dict):
            pid = data.get("pid")
            for w in list(self.windows):
                if w.pid == pid:
                    w.animate_close()

    # -------------------------------------------------------- window manager
    def _on_dock_clicked(self, app_id: str):
        same_ws = [w for w in self.windows if w.app_id == app_id and w.workspace == self.current_workspace]
        if same_ws:
            top = same_ws[-1]
            if top.is_minimized:
                top.restore_from_minimize()
                return
            if not top.is_focused:
                top.focus_self()
                return
            if app_id != "terminal":
                top.minimize_window()
                return
        self.open_app(app_id)

    def _build_app_widget(self, app_id: str, cmd: str | None) -> QWidget:
        if app_id == "terminal":
            w = TerminalApp(initial_cmd=cmd, run_initial=False)
            w.app_open_requested.connect(lambda aid: self.open_app(aid))
            w.system_power_requested.connect(self._handle_power)
            return w
        if app_id == "browser":
            return BrowserApp()
        if app_id == "files":
            w = FilesApp()
            w.open_terminal_at.connect(lambda c: self.open_app("terminal", cmd=c, run_cmd=True))
            return w
        if app_id == "monitor":
            return MonitorApp()
        if app_id == "settings":
            return SettingsApp()
        if app_id == "tools":
            w = ToolsHubApp()
            w.launch_tool_cmd.connect(lambda c: self.open_app("terminal", cmd=c))
            return w
        w = AboutApp()
        w.run_in_terminal.connect(lambda c: self.open_app("terminal", cmd=c, run_cmd=True))
        return w

    def open_app(self, app_id: str, cmd: str | None = None, force_new: bool = False, run_cmd: bool = False):
        if app_id not in self.APP_META:
            return
        # Reuse existing single-instance window (or terminal when sending a tool command)
        existing = [w for w in self.windows if w.app_id == app_id and w.workspace == self.current_workspace]
        if existing and not force_new and (app_id != "terminal" or cmd is not None):
            win = existing[-1]
            if win.is_minimized:
                win.restore_from_minimize()
            else:
                win.focus_self()
            if app_id == "terminal" and cmd and isinstance(win.content, TerminalApp):
                win.content.send_command(cmd, run=run_cmd)
            return

        title, (def_w, def_h) = self.APP_META[app_id]
        content = self._build_app_widget(app_id, cmd)
        if app_id == "terminal" and cmd and run_cmd and isinstance(content, TerminalApp):
            content.send_command(cmd, run=True)

        win = FloatingWindow(app_id, title, content, workspace=self.current_workspace, parent=self.canvas)
        if isinstance(content, TerminalApp):
            content.close_window_requested.connect(win.animate_close)
        win.pid = self.sys.spawn("shark", f"shark-{app_id}", tty="?", gui=app_id)
        win.focused.connect(self._on_window_focused)
        win.closed.connect(self._on_window_closed)
        win.minimized.connect(lambda _: self._sync_dock())

        cw = max(800, self.canvas.width() - 60)
        ch = max(500, self.canvas.height())
        ww = min(def_w, cw - 40)
        wh = min(def_h, ch - 40)
        off = (self._cascade_step % 6) * 28
        self._cascade_step += 1
        x = 60 + max(24, (cw - ww) // 2 - 60 + off)
        y = max(18, (ch - wh) // 2 - 40 + off)

        self.windows.append(win)
        win.animate_open(QRect(x, y, ww, wh))
        self.dock.raise_()
        self.dimmer.raise_()
        self._sync_dock()

    def _on_window_focused(self, target: FloatingWindow):
        if target in self.windows:
            self.windows.remove(target)
            self.windows.append(target)
        for w in self.windows:
            w.set_focused_state(w is target and not w.is_minimized and w.workspace == self.current_workspace)
        self.dock.raise_()
        self.dimmer.raise_()
        self._sync_dock()

    def _on_window_closed(self, win: FloatingWindow):
        if win in self.windows:
            self.windows.remove(win)
        if win.pid:
            self.sys.reap(win.pid)
        vis = [w for w in self.windows if w.workspace == self.current_workspace and not w.is_minimized]
        if vis:
            self._on_window_focused(vis[-1])
        else:
            self._sync_dock()

    def switch_workspace(self, ws: int):
        self.current_workspace = ws
        vis = []
        for w in self.windows:
            if w.workspace == ws and not w.is_minimized:
                w.show()
                vis.append(w)
            else:
                w.hide()
        if vis:
            self._on_window_focused(vis[-1])
        else:
            self._sync_dock()

    def _sync_dock(self):
        running = {w.app_id for w in self.windows if w.workspace == self.current_workspace}
        vis = [w for w in self.windows if w.workspace == self.current_workspace and not w.is_minimized and w.is_focused]
        focused_id = vis[-1].app_id if vis else None
        self.dock.update_running_state(running, focused_id)
