"""
SharkOS Native Chromium Browser (PyQt6-WebEngine).

- Tab bar on top with active tab highlighted + '+' button
- Clean toolbar with Back, Forward, Reload, Star icons & pill-shaped monospace URL bar
- Real QWebEngineView — Google, YouTube, GitHub, any URL works unrestricted
"""
from __future__ import annotations

import re
import urllib.parse

from PyQt6.QtCore import QUrl, Qt
from PyQt6.QtGui import QCursor, QIcon
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
    QStackedLayout, QVBoxLayout, QWidget,
)
from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings, QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView

from ..ui.icons import draw_vector_icon
from ..ui.theme import get_theme


BOOKMARKS = [
    ("Google", "https://www.google.com"),
    ("YouTube", "https://www.youtube.com"),
    ("GitHub", "https://github.com"),
    ("Exploit-DB", "https://www.exploit-db.com"),
    ("Kali Tools", "https://www.kali.org/tools/"),
    ("GTFOBins", "https://gtfobins.github.io"),
]


class SharkWebPage(QWebEnginePage):
    """Forwards target=_blank / window.open links into a new browser tab."""

    def __init__(self, profile: QWebEngineProfile, browser: "BrowserApp", parent=None):
        super().__init__(profile, parent)
        self._browser = browser

    def createWindow(self, _type):
        return self._browser.add_tab(url=None, switch=True).page()


class BrowserApp(QWidget):
    def __init__(self, start_url: str = "https://www.google.com", parent=None):
        super().__init__(parent)
        self.tabs: list[dict] = []
        self.current_idx: int = -1
        self.starred_urls: set[str] = set()

        self.profile = QWebEngineProfile("SharkOSBrowser", self)
        self.profile.setHttpUserAgent(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Top Tab Strip
        self.tab_strip = QFrame()
        self.tab_strip.setFixedHeight(34)
        ts_lay = QHBoxLayout(self.tab_strip)
        ts_lay.setContentsMargins(8, 4, 8, 0)
        ts_lay.setSpacing(4)

        self.tabs_row = QHBoxLayout()
        self.tabs_row.setSpacing(4)
        ts_lay.addLayout(self.tabs_row)

        self.btn_new_tab = QPushButton("+")
        self.btn_new_tab.setFixedSize(26, 24)
        self.btn_new_tab.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_new_tab.clicked.connect(lambda: self.add_tab("https://www.google.com"))
        ts_lay.addWidget(self.btn_new_tab)
        ts_lay.addStretch(1)
        root.addWidget(self.tab_strip)

        # 2. Navigation Toolbar with pill URL bar
        self.nav_bar = QFrame()
        self.nav_bar.setFixedHeight(44)
        nv_lay = QHBoxLayout(self.nav_bar)
        nv_lay.setContentsMargins(10, 6, 10, 6)
        nv_lay.setSpacing(6)

        self.btn_back = self._mk_nav_btn("back", "Back")
        self.btn_fwd = self._mk_nav_btn("forward", "Forward")
        self.btn_reload = self._mk_nav_btn("reload", "Reload")
        self.btn_star = self._mk_nav_btn("star", "Bookmark this page")

        self.btn_back.clicked.connect(lambda: self._cur_view() and self._cur_view().back())
        self.btn_fwd.clicked.connect(lambda: self._cur_view() and self._cur_view().forward())
        self.btn_reload.clicked.connect(lambda: self._cur_view() and self._cur_view().reload())
        self.btn_star.clicked.connect(self._toggle_star)

        nv_lay.addWidget(self.btn_back)
        nv_lay.addWidget(self.btn_fwd)
        nv_lay.addWidget(self.btn_reload)

        self.url_bar = QLineEdit()
        self.url_bar.setPlaceholderText("Search Google or enter URL (e.g. youtube.com, github.com) ...")
        self.url_bar.setFont(get_theme().mono_font(12))
        self.url_bar.setFixedHeight(30)
        self.url_bar.returnPressed.connect(self._navigate_from_bar)
        nv_lay.addWidget(self.url_bar, 1)
        nv_lay.addWidget(self.btn_star)
        root.addWidget(self.nav_bar)

        # 3. Bookmarks Strip
        self.bm_bar = QFrame()
        self.bm_bar.setFixedHeight(28)
        bm_lay = QHBoxLayout(self.bm_bar)
        bm_lay.setContentsMargins(12, 2, 12, 2)
        bm_lay.setSpacing(6)
        for title, u in BOOKMARKS:
            b = QPushButton(title)
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setFixedHeight(22)
            b.clicked.connect(lambda _, url=u: self.load_url(url))
            bm_lay.addWidget(b)
        bm_lay.addStretch(1)
        root.addWidget(self.bm_bar)

        # Thin neon load progress bar
        self.progress = QProgressBar()
        self.progress.setFixedHeight(2)
        self.progress.setTextVisible(False)
        self.progress.hide()
        root.addWidget(self.progress)

        # 4. WebEngine stack
        self.stack = QStackedLayout()
        self.stack.setContentsMargins(0, 0, 0, 0)
        host = QWidget()
        host.setLayout(self.stack)
        root.addWidget(host, 1)

        get_theme().changed.connect(self.refresh_style)
        self.refresh_style()
        self.add_tab(start_url)

    def _mk_nav_btn(self, icon_name: str, tip: str) -> QPushButton:
        b = QPushButton()
        b.setFixedSize(30, 30)
        b.setToolTip(tip)
        b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        b.setProperty("iconName", icon_name)
        return b

    def _cur_view(self) -> QWebEngineView | None:
        if 0 <= self.current_idx < len(self.tabs):
            return self.tabs[self.current_idx]["view"]
        return None

    def add_tab(self, url: str | None = "https://www.google.com", switch: bool = True) -> QWebEngineView:
        view = QWebEngineView(self)
        page = SharkWebPage(self.profile, self, view)
        view.setPage(page)

        s = view.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)

        pill = QFrame()
        pill.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        ph = QHBoxLayout(pill)
        ph.setContentsMargins(10, 0, 6, 0)
        ph.setSpacing(6)
        lbl = QLabel("New Tab")
        lbl.setFixedWidth(125)
        btn_x = QPushButton("×")
        btn_x.setFixedSize(16, 16)
        btn_x.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_x.setStyleSheet(
            "QPushButton { background:transparent; color:#8490a6; border:none; border-radius:3px; }"
            "QPushButton:hover { background:#ff3860; color:#ffffff; }"
        )
        ph.addWidget(lbl)
        ph.addWidget(btn_x)

        entry = {"view": view, "pill": pill, "label": lbl}
        self.tabs.append(entry)
        self.tabs_row.addWidget(pill)
        self.stack.addWidget(view)

        pill.mousePressEvent = lambda e, ent=entry: self.select_tab(self.tabs.index(ent)) if e.button() == Qt.MouseButton.LeftButton else None
        btn_x.clicked.connect(lambda _, ent=entry: self.close_tab(self.tabs.index(ent)))

        view.titleChanged.connect(lambda t, ent=entry: ent["label"].setText((t or "New Tab")[:20]))
        view.urlChanged.connect(lambda qurl, ent=entry: self._on_url_changed(ent, qurl))
        view.loadStarted.connect(lambda: (self.progress.setValue(10), self.progress.show()))
        view.loadProgress.connect(self.progress.setValue)
        view.loadFinished.connect(lambda _: self.progress.hide())

        if switch:
            self.select_tab(len(self.tabs) - 1)
        if url:
            view.setUrl(QUrl(url))
        return view

    def select_tab(self, idx: int):
        if not (0 <= idx < len(self.tabs)):
            return
        self.current_idx = idx
        view = self.tabs[idx]["view"]
        self.stack.setCurrentWidget(view)
        u = view.url().toString()
        self.url_bar.setText(u)
        self._update_star_icon(u)
        self._style_tabs()

    def close_tab(self, idx: int):
        if len(self.tabs) <= 1:
            self.tabs[0]["view"].setUrl(QUrl("https://www.google.com"))
            return
        ent = self.tabs.pop(idx)
        self.tabs_row.removeWidget(ent["pill"])
        self.stack.removeWidget(ent["view"])
        ent["pill"].deleteLater()
        ent["view"].deleteLater()
        self.select_tab(min(idx, len(self.tabs) - 1))

    def _on_url_changed(self, ent: dict, qurl: QUrl):
        if ent in self.tabs and self.tabs.index(ent) == self.current_idx:
            s = qurl.toString()
            self.url_bar.setText(s)
            self._update_star_icon(s)

    def _navigate_from_bar(self):
        raw = self.url_bar.text().strip()
        if not raw:
            return
        if re.match(r"^[a-zA-Z]+://", raw):
            url = raw
        elif " " not in raw and ("." in raw or raw.startswith("localhost")):
            url = "http://" + raw if raw.startswith("localhost") else "https://" + raw
        else:
            url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(raw)
        self.load_url(url)

    def load_url(self, url: str):
        v = self._cur_view()
        if v:
            v.setUrl(QUrl(url))

    def _toggle_star(self):
        u = self.url_bar.text().strip()
        if not u:
            return
        if u in self.starred_urls:
            self.starred_urls.remove(u)
        else:
            self.starred_urls.add(u)
        self._update_star_icon(u)

    def _update_star_icon(self, url: str):
        pal = get_theme().palette()
        col = "#ffd166" if url in self.starred_urls else pal["muted"]
        self.btn_star.setIcon(QIcon(draw_vector_icon("star", 17, col, glow="#ffd166" if url in self.starred_urls else None)))

    def refresh_style(self):
        pal = get_theme().palette()
        acc = pal["accent"]
        self.tab_strip.setStyleSheet(f"background: {pal['bg0']}; border-bottom: 1px solid {pal['border']};")
        self.nav_bar.setStyleSheet(f"background: {pal['bg1']}; border-bottom: 1px solid {pal['border']};")
        self.bm_bar.setStyleSheet(
            f"""
            QFrame {{ background: {pal['bg1']}; border-bottom: 1px solid {pal['border']}; }}
            QPushButton {{
                background: transparent; color: {pal['muted']}; border: 1px solid transparent;
                border-radius: 5px; padding: 0 8px; font-size: 11px;
            }}
            QPushButton:hover {{ background: {pal['bg2']}; color: {acc}; border-color: {pal['border']}; }}
            """
        )
        nav_qss = f"""
            QPushButton {{
                background: {pal['bg2']}; border: 1px solid {pal['border']}; border-radius: 7px;
            }}
            QPushButton:hover {{ border-color: {acc}; background: {pal['bg3']}; }}
        """
        for b in (self.btn_back, self.btn_fwd, self.btn_reload, self.btn_star):
            b.setStyleSheet(nav_qss)
            iname = b.property("iconName")
            if iname != "star":
                b.setIcon(QIcon(draw_vector_icon(iname, 16, pal["text"])))

        self.btn_new_tab.setStyleSheet(
            f"QPushButton {{ background: {pal['bg2']}; color: {acc}; border: 1px solid {pal['border']}; border-radius: 5px; font-weight:bold; }}"
            f"QPushButton:hover {{ border-color: {acc}; }}"
        )
        # Pill-shaped monospace URL bar
        self.url_bar.setStyleSheet(
            f"""
            QLineEdit {{
                background: {pal['bg0']};
                color: {pal['text']};
                border: 1px solid {pal['border_hi']};
                border-radius: 15px;
                padding: 0 14px;
            }}
            QLineEdit:focus {{
                border: 1.5px solid {acc};
            }}
            """
        )
        self.progress.setStyleSheet(
            f"QProgressBar {{ background: transparent; border: none; }}"
            f"QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {pal['cyan']}, stop:1 {acc}); }}"
        )
        self._update_star_icon(self.url_bar.text())
        self._style_tabs()

    def _style_tabs(self):
        pal = get_theme().palette()
        acc = pal["accent"]
        for i, ent in enumerate(self.tabs):
            if i == self.current_idx:
                ent["pill"].setStyleSheet(
                    f"QFrame {{ background: {pal['bg1']}; border-top: 2px solid {acc}; "
                    f"border-left: 1px solid {pal['border']}; border-right: 1px solid {pal['border']}; "
                    f"border-top-left-radius: 7px; border-top-right-radius: 7px; }}"
                )
                ent["label"].setStyleSheet(f"color: {pal['text']}; font-size: 11px; font-weight: 600; border:none; background:transparent;")
            else:
                ent["pill"].setStyleSheet(
                    f"QFrame {{ background: {pal['bg0']}; border: 1px solid transparent; border-radius: 6px; }}"
                    f"QFrame:hover {{ background: {pal['bg2']}; }}"
                )
                ent["label"].setStyleSheet(f"color: {pal['muted']}; font-size: 11px; border:none; background:transparent;")
