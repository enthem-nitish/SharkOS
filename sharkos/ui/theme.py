"""Theme manager, bundled font loader, terminal palettes, and global QSS."""
from __future__ import annotations

from pathlib import Path
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QFont, QFontDatabase

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"

# 7 terminal color schemes required by specification
TERMINAL_THEMES: dict[str, dict[str, str]] = {
    "kali": {
        "name": "Kali Undercover",
        "bg": "#0a0a0f",
        "panel": "#111119",
        "fg": "#e5e9f0",
        "user": "#3b9dff",
        "root": "#ff3860",
        "path": "#00d9ff",
        "sym": "#8892a8",
        "accent": "#00ff9c",
        "selection": "#1c3f36",
        "cursor": "#00ff9c",
    },
    "dracula": {
        "name": "Dracula Pro",
        "bg": "#191a24",
        "panel": "#21222c",
        "fg": "#f8f8f2",
        "user": "#bd93f9",
        "root": "#ff5555",
        "path": "#8be9fd",
        "sym": "#6272a4",
        "accent": "#50fa7b",
        "selection": "#44475a",
        "cursor": "#ff79c6",
    },
    "nord": {
        "name": "Nord Polar",
        "bg": "#1e222a",
        "panel": "#262b36",
        "fg": "#d8dee9",
        "user": "#81a1c1",
        "root": "#bf616a",
        "path": "#88c0d0",
        "sym": "#616e88",
        "accent": "#a3be8c",
        "selection": "#3b4252",
        "cursor": "#88c0d0",
    },
    "gruvbox": {
        "name": "Gruvbox Dark",
        "bg": "#1d2021",
        "panel": "#282828",
        "fg": "#ebdbb2",
        "user": "#83a598",
        "root": "#fb4934",
        "path": "#8ec07c",
        "sym": "#928374",
        "accent": "#b8bb26",
        "selection": "#3c3836",
        "cursor": "#fe8019",
    },
    "matrix": {
        "name": "Matrix Construct",
        "bg": "#040805",
        "panel": "#09120b",
        "fg": "#00ff66",
        "user": "#00ff9c",
        "root": "#ff3860",
        "path": "#55ffaa",
        "sym": "#1e824c",
        "accent": "#00ff9c",
        "selection": "#0e3b22",
        "cursor": "#00ff9c",
    },
    "solarized": {
        "name": "Solarized Abyss",
        "bg": "#001e26",
        "panel": "#072c36",
        "fg": "#93a1a1",
        "user": "#268bd2",
        "root": "#dc322f",
        "path": "#2aa198",
        "sym": "#586e75",
        "accent": "#859900",
        "selection": "#093946",
        "cursor": "#b58900",
    },
    "light": {
        "name": "Tactical Light",
        "bg": "#f4f6fa",
        "panel": "#e7ebf3",
        "fg": "#171923",
        "user": "#0b6bcb",
        "root": "#d92648",
        "path": "#00798c",
        "sym": "#64748b",
        "accent": "#059669",
        "selection": "#cce4ff",
        "cursor": "#059669",
    },
}

ACCENT_PRESETS = {
    "Neon Green": "#00ff9c",
    "Cyber Cyan": "#00d9ff",
    "Phantom Purple": "#7c5cff",
    "Red Team Crimson": "#ff3860",
}


class ThemeManager(QObject):
    changed = pyqtSignal()
    terminal_theme_changed = pyqtSignal(str)
    brightness_changed = pyqtSignal(int)
    wallpaper_changed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.dark_mode: bool = True
        self.accent: str = "#00ff9c"
        self.secondary: str = "#00d9ff"
        self.purple: str = "#7c5cff"
        self.danger: str = "#ff3860"
        self.term_theme: str = "kali"
        self.brightness: int = 100  # 40 - 100
        self.wallpaper: str = "matrix_abyss"  # matrix_abyss | cyber_grid | parrot_nebula | red_ops
        self.matrix_rain: bool = True
        self.mono_family: str = "Consolas"
        self.sans_family: str = "Segoe UI"

    def load_fonts(self):
        loaded_mono = None
        loaded_sans = None
        if FONTS_DIR.exists():
            for ttf in sorted(FONTS_DIR.glob("*.ttf")):
                fid = QFontDatabase.addApplicationFont(str(ttf))
                if fid >= 0:
                    fams = QFontDatabase.applicationFontFamilies(fid)
                    for fam in fams:
                        if "JetBrains" in fam:
                            loaded_mono = fam
                        elif fam == "Inter":
                            loaded_sans = fam
        avail = set(QFontDatabase.families())
        if loaded_mono:
            self.mono_family = loaded_mono
        else:
            for cand in ("JetBrains Mono", "Fira Code", "Cascadia Mono", "Consolas", "Courier New"):
                if cand in avail:
                    self.mono_family = cand
                    break
        if loaded_sans:
            self.sans_family = loaded_sans
        else:
            for cand in ("Inter", "Segoe UI", "Ubuntu", "Cantarell", "Arial"):
                if cand in avail:
                    self.sans_family = cand
                    break

    def mono_font(self, px: int = 13, bold: bool = False) -> QFont:
        f = QFont(self.mono_family)
        f.setPixelSize(px)
        f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
        f.setStyleHint(QFont.StyleHint.Monospace)
        return f

    def ui_font(self, px: int = 13, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
        f = QFont(self.sans_family)
        f.setPixelSize(px)
        f.setWeight(weight)
        return f

    def palette(self) -> dict[str, str]:
        if self.dark_mode:
            return {
                "bg0": "#0a0a0f",
                "bg1": "#12121a",
                "bg2": "#1a1a24",
                "bg3": "#222230",
                "border": "#2a2a38",
                "border_hi": "#3b3b52",
                "text": "#e8ecf4",
                "muted": "#8a93a6",
                "dim": "#586074",
                "accent": self.accent,
                "cyan": self.secondary,
                "purple": self.purple,
                "danger": self.danger,
            }
        return {
            "bg0": "#eef1f7",
            "bg1": "#f8f9fc",
            "bg2": "#ffffff",
            "bg3": "#e3e8f2",
            "border": "#cbd3e1",
            "border_hi": "#9aa6bc",
            "text": "#121621",
            "muted": "#4b5568",
            "dim": "#7b869c",
            "accent": "#00a86b" if self.accent == "#00ff9c" else self.accent,
            "cyan": "#0088b8",
            "purple": "#6544e8",
            "danger": "#e0244e",
        }

    def set_dark_mode(self, dark: bool):
        if self.dark_mode != dark:
            self.dark_mode = dark
            self.changed.emit()

    def set_accent(self, color: str):
        if self.accent != color:
            self.accent = color
            self.changed.emit()

    def set_terminal_theme(self, name: str):
        if name in TERMINAL_THEMES:
            self.term_theme = name
            self.terminal_theme_changed.emit(name)

    def set_brightness(self, val: int):
        self.brightness = max(35, min(100, val))
        self.brightness_changed.emit(self.brightness)

    def set_wallpaper(self, wp: str):
        self.wallpaper = wp
        self.wallpaper_changed.emit(wp)

    def global_qss(self) -> str:
        p = self.palette()
        return f"""
        QWidget {{
            font-family: "{self.sans_family}", "Segoe UI", sans-serif;
            color: {p['text']};
            selection-background-color: {p['accent']};
            selection-color: #050807;
            outline: none;
        }}
        QToolTip {{
            background-color: {p['bg1']};
            color: {p['text']};
            border: 1px solid {p['accent']};
            border-radius: 6px;
            padding: 5px 9px;
            font-size: 12px;
        }}
        QMenu {{
            background-color: rgba(18, 18, 26, 242);
            color: #e8ecf4;
            border: 1px solid {p['border_hi']};
            border-radius: 8px;
            padding: 6px;
        }}
        QMenu::item {{
            padding: 7px 26px 7px 14px;
            border-radius: 5px;
            font-size: 12px;
        }}
        QMenu::item:selected {{
            background-color: rgba(0, 255, 156, 36);
            color: {p['accent']};
        }}
        QMenu::separator {{
            height: 1px;
            background: {p['border']};
            margin: 5px 8px;
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 8px;
            margin: 2px 1px 2px 1px;
        }}
        QScrollBar::handle:vertical {{
            background: {p['border_hi']};
            min-height: 28px;
            border-radius: 3px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {p['accent']};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: none;
            height: 0px;
        }}
        QScrollBar:horizontal {{
            background: transparent;
            height: 8px;
            margin: 1px 2px 1px 2px;
        }}
        QScrollBar::handle:horizontal {{
            background: {p['border_hi']};
            min-width: 28px;
            border-radius: 3px;
        }}
        QScrollBar::handle:horizontal:hover {{
            background: {p['accent']};
        }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
            background: none;
            width: 0px;
        }}
        QLineEdit {{
            background-color: {p['bg0']};
            color: {p['text']};
            border: 1px solid {p['border']};
            border-radius: 8px;
            padding: 6px 11px;
            font-size: 13px;
        }}
        QLineEdit:focus {{
            border: 1px solid {p['accent']};
        }}
        QSplitter::handle {{
            background-color: {p['border']};
        }}
        QSplitter::handle:horizontal {{
            width: 2px;
        }}
        QSplitter::handle:vertical {{
            height: 2px;
        }}
        QSplitter::handle:hover {{
            background-color: {p['accent']};
        }}
        """


_theme: ThemeManager | None = None


def get_theme() -> ThemeManager:
    global _theme
    if _theme is None:
        _theme = ThemeManager()
    return _theme
