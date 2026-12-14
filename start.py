#!/usr/bin/env python3
"""
SharkOS 2.0 — Native PyQt6 Linux-Style Offensive Security Desktop Simulator
Powered by Undoing.

Run:
    python start.py              (fullscreen native desktop + 60fps boot splash)
    python start.py --skip-boot  (jump straight to desktop)
    python start.py --windowed   (open in resizable borderless window)
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _ensure_venv_if_needed():
    """If launched with system python lacking PyQt6, transparently hand off to local .venv."""
    try:
        import PyQt6  # noqa: F401
        return
    except ImportError:
        pass

    candidates = [
        ROOT / ".venv" / "Scripts" / "python.exe",
        ROOT / ".venv" / "bin" / "python",
    ]
    for venv_py in candidates:
        if venv_py.exists() and Path(sys.executable).resolve() != venv_py.resolve():
            rc = subprocess.call([str(venv_py), str(Path(__file__).resolve()), *sys.argv[1:]])
            sys.exit(rc)

    sys.stderr.write(
        "SharkOS requires PyQt6, PyQt6-WebEngine, and psutil.\n"
        "Install with:  pip install -r requirements.txt\n"
    )
    sys.exit(1)


def main():
    _ensure_venv_if_needed()

    # QtWebEngine must be imported / OpenGL shared before QApplication is constructed
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication
    import PyQt6.QtWebEngineWidgets  # noqa: F401

    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

    app = QApplication(sys.argv)
    app.setApplicationName("SharkOS")
    app.setOrganizationName("Undoing")

    from sharkos.core.shell import load_all_commands
    from sharkos.core.seed import seed_filesystem
    from sharkos.ui.icons import draw_vector_icon
    from sharkos.ui.theme import get_theme
    from sharkos.ui.desktop import SharkDesktop

    cmds = load_all_commands()
    seed_filesystem(list(cmds.keys()))

    theme = get_theme()
    theme.load_fonts()
    app.setWindowIcon(QIcon(draw_vector_icon("shark", 64, "#00ff9c", glow="#00ff9c")))

    skip_boot = "--skip-boot" in sys.argv
    windowed = "--windowed" in sys.argv
    self_test = "--self-test" in sys.argv

    desktop = SharkDesktop(skip_boot=skip_boot or self_test)
    if windowed:
        desktop.resize(1360, 820)
        desktop.show()
    else:
        desktop.showFullScreen()

    if self_test:
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(350, app.quit)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
