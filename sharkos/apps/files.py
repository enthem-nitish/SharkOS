"""
Kali-style Dual-Pane Virtual File Manager for ./sharkfs/.

- Left sidebar: Quick places + live expandable directory tree
- Right pane: Grid view of file/folder cards with vector icons, names, and human sizes
- Selected card has neon accent outline; hover triggers smooth glow
- Double-click folder -> navigate; double-click file -> open integrated SharkPad Text Viewer/Editor
"""
from __future__ import annotations

import posixpath

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QFont, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QStackedWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core.shell import human
from ..core.vfs import VFSError, get_vfs
from ..ui.icons import draw_vector_icon
from ..ui.theme import get_theme
from ..ui.widgets import NeonButton


QUICK_PLACES = [
    ("Home", "/home/shark", "files"),
    ("Desktop", "/home/shark/Desktop", "monitor"),
    ("Documents", "/home/shark/Documents", "file"),
    ("Scripts", "/home/shark/scripts", "code"),
    ("Sec Tools", "/home/shark/tools", "tools"),
    ("Wordlists", "/usr/share/wordlists", "file"),
    ("/etc Config", "/etc", "settings"),
    ("/var/log", "/var/log", "monitor"),
    ("Root (/)", "/", "files"),
]


class FileGridTile(QFrame):
    clicked = pyqtSignal(object)
    double_clicked = pyqtSignal(str, bool)  # (vpath, isdir)

    def __init__(self, name: str, vpath: str, isdir: bool, size: int, parent=None):
        super().__init__(parent)
        self.name = name
        self.vpath = vpath
        self.isdir = isdir
        self.size = size
        self.selected = False
        self._hover = False
        self.setFixedSize(126, 106)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self)
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit(self.vpath, self.isdir)
        super().mouseDoubleClickEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = get_theme().palette()
        acc = QColor(pal["accent"])
        cyan = QColor(pal["cyan"])

        r = QRectF(3, 3, self.width() - 6, self.height() - 6)
        bg = QColor(pal["bg2"] if (self._hover or self.selected) else pal["bg1"])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 8, 8)

        if self.selected:
            wash = QColor(acc)
            wash.setAlpha(28)
            p.setBrush(wash)
            p.drawRoundedRect(r, 8, 8)
            p.setPen(QPen(acc, 1.8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 8, 8)
        elif self._hover:
            p.setPen(QPen(cyan, 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 8, 8)
        else:
            p.setPen(QPen(QColor(pal["border"]), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 8, 8)

        # Icon
        if self.isdir:
            ic = draw_vector_icon("files", 34, pal["cyan"], glow=pal["cyan"] if (self._hover or self.selected) else None)
        elif self.name.endswith((".sh", ".py", ".md", ".json", ".conf")):
            ic = draw_vector_icon("code", 32, pal["accent"], glow=pal["accent"] if self.selected else None)
        else:
            ic = draw_vector_icon("file", 32, pal["text"])
        p.drawPixmap((self.width() - ic.width() // 2) // 2, 14, ic)

        # File name (elided)
        p.setPen(QColor(pal["text"]))
        p.setFont(get_theme().ui_font(11, QFont.Weight.DemiBold))
        disp = self.name if len(self.name) <= 15 else self.name[:13] + "…"
        p.drawText(QRectF(6, 56, self.width() - 12, 20), Qt.AlignmentFlag.AlignCenter, disp)

        # File size / folder badge
        sub = "Folder" if self.isdir else f"{human(self.size)}B"
        p.setPen(QColor(pal["muted"]))
        p.setFont(get_theme().mono_font(10))
        p.drawText(QRectF(6, 76, self.width() - 12, 18), Qt.AlignmentFlag.AlignCenter, sub)
        p.end()


class FilesApp(QWidget):
    open_terminal_at = pyqtSignal(str)

    def __init__(self, start_path: str = "/home/shark", parent=None):
        super().__init__(parent)
        self.vfs = get_vfs()
        self.current_path = start_path
        self.selected_tile: FileGridTile | None = None
        self.show_hidden = True
        self._viewer_vpath = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Top Toolbar
        self.toolbar = QFrame()
        self.toolbar.setFixedHeight(44)
        tb = QHBoxLayout(self.toolbar)
        tb.setContentsMargins(10, 6, 10, 6)
        tb.setSpacing(6)

        self.btn_up = NeonButton("↑ Up", subtle=True)
        self.btn_home = NeonButton("⌂ Home", subtle=True)
        self.btn_new_folder = NeonButton("+ Folder", subtle=True)
        self.btn_new_file = NeonButton("+ File", subtle=True)
        self.btn_del = NeonButton("Delete", accent="#ff3860", subtle=True)
        self.btn_term = NeonButton(">_ Terminal", subtle=False)

        for b in (self.btn_up, self.btn_home, self.btn_new_folder, self.btn_new_file, self.btn_del, self.btn_term):
            b.setFixedHeight(30)

        self.path_edit = QLineEdit(start_path)
        self.path_edit.setFont(get_theme().mono_font(12))
        self.path_edit.setFixedHeight(30)
        self.path_edit.returnPressed.connect(lambda: self.navigate(self.path_edit.text().strip()))

        self.btn_up.clicked.connect(self._go_up)
        self.btn_home.clicked.connect(lambda: self.navigate("/home/shark"))
        self.btn_new_folder.clicked.connect(self._create_folder)
        self.btn_new_file.clicked.connect(self._create_file)
        self.btn_del.clicked.connect(self._delete_selected)
        self.btn_term.clicked.connect(lambda: self.open_terminal_at.emit(f"cd {self.current_path}"))

        tb.addWidget(self.btn_up)
        tb.addWidget(self.btn_home)
        tb.addWidget(self.path_edit, 1)
        tb.addWidget(self.btn_new_folder)
        tb.addWidget(self.btn_new_file)
        tb.addWidget(self.btn_del)
        tb.addWidget(self.btn_term)
        root.addWidget(self.toolbar)

        # Stack: [0] Dual-pane browser, [1] Integrated SharkPad Text Viewer/Editor
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # Page 0: Dual-pane splitter
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(2)

        # Left sidebar
        self.sidebar = QFrame()
        self.sidebar.setMinimumWidth(190)
        self.sidebar.setMaximumWidth(250)
        sb_lay = QVBoxLayout(self.sidebar)
        sb_lay.setContentsMargins(8, 10, 8, 10)
        sb_lay.setSpacing(4)

        places_hdr = QLabel("PLACES")
        places_hdr.setFont(get_theme().mono_font(10, bold=True))
        sb_lay.addWidget(places_hdr)

        self.place_btns: list[QPushButton] = []
        for lbl, vp, ic in QUICK_PLACES:
            b = QPushButton(f"  {lbl}")
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setFixedHeight(28)
            b.setProperty("iconName", ic)
            b.clicked.connect(lambda _, p=vp: self.navigate(p))
            self.place_btns.append(b)
            sb_lay.addWidget(b)

        tree_hdr = QLabel("FILESYSTEM TREE")
        tree_hdr.setFont(get_theme().mono_font(10, bold=True))
        sb_lay.addSpacing(6)
        sb_lay.addWidget(tree_hdr)

        self.dir_tree = QTreeWidget()
        self.dir_tree.setHeaderHidden(True)
        self.dir_tree.itemClicked.connect(self._on_tree_clicked)
        sb_lay.addWidget(self.dir_tree, 1)
        splitter.addWidget(self.sidebar)

        # Right grid scroll area
        right_wrap = QWidget()
        rw_lay = QVBoxLayout(right_wrap)
        rw_lay.setContentsMargins(0, 0, 0, 0)
        rw_lay.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(14, 14, 14, 14)
        self.grid.setSpacing(10)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.scroll.setWidget(self.grid_host)
        rw_lay.addWidget(self.scroll, 1)

        self.status_lbl = QLabel()
        self.status_lbl.setFixedHeight(24)
        self.status_lbl.setFont(get_theme().mono_font(11))
        rw_lay.addWidget(self.status_lbl)

        splitter.addWidget(right_wrap)
        splitter.setSizes([210, 680])
        self.stack.addWidget(splitter)

        # Page 1: SharkPad File Viewer / Editor
        viewer_page = QWidget()
        vp_lay = QVBoxLayout(viewer_page)
        vp_lay.setContentsMargins(12, 10, 12, 12)
        vp_lay.setSpacing(8)

        vhdr = QHBoxLayout()
        self.btn_back_grid = NeonButton("← Back to Files", subtle=True)
        self.btn_back_grid.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        self.viewer_title = QLabel()
        self.viewer_title.setFont(get_theme().mono_font(12, bold=True))
        self.btn_save_file = NeonButton("Save Changes")
        self.btn_save_file.clicked.connect(self._save_viewer_file)
        vhdr.addWidget(self.btn_back_grid)
        vhdr.addSpacing(8)
        vhdr.addWidget(self.viewer_title, 1)
        vhdr.addWidget(self.btn_save_file)
        vp_lay.addLayout(vhdr)

        self.text_viewer = QPlainTextEdit()
        self.text_viewer.setFont(get_theme().mono_font(13))
        vp_lay.addWidget(self.text_viewer, 1)
        self.stack.addWidget(viewer_page)

        get_theme().changed.connect(self.refresh_style)
        self.refresh_style()
        self._populate_tree()
        self.navigate(start_path)

    def _populate_tree(self):
        self.dir_tree.clear()
        root_item = QTreeWidgetItem(["/"])
        root_item.setData(0, Qt.ItemDataRole.UserRole, "/")
        self.dir_tree.addTopLevelItem(root_item)

        def add_children(parent_item: QTreeWidgetItem, vp: str, depth: int):
            if depth > 2:
                return
            try:
                for n in self.vfs.listdir(vp):
                    if n.startswith("."):
                        continue
                    sub = posixpath.join(vp, n)
                    if self.vfs.isdir(sub) and not self.vfs.islink(sub) and sub not in ("/dev", "/proc"):
                        it = QTreeWidgetItem([n])
                        it.setData(0, Qt.ItemDataRole.UserRole, sub)
                        parent_item.addChild(it)
                        add_children(it, sub, depth + 1)
            except VFSError:
                pass

        add_children(root_item, "/", 1)
        root_item.setExpanded(True)

    def _on_tree_clicked(self, item: QTreeWidgetItem):
        vp = item.data(0, Qt.ItemDataRole.UserRole)
        if vp:
            self.navigate(vp)

    def navigate(self, vpath: str):
        vp = self.vfs.normpath(vpath, self.current_path, "/home/shark")
        if not self.vfs.exists(vp) or not self.vfs.isdir(vp):
            return
        self.stack.setCurrentIndex(0)
        self.current_path = vp
        self.path_edit.setText(vp)
        self.selected_tile = None
        self._rebuild_grid()

    def _rebuild_grid(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        try:
            names = self.vfs.listdir(self.current_path)
        except VFSError:
            names = []

        entries = []
        for n in names:
            if n.startswith(".") and not self.show_hidden:
                continue
            sub = posixpath.join(self.current_path, n)
            try:
                st = self.vfs.stat(sub)
                entries.append((n, sub, st["isdir"], st["size"]))
            except VFSError:
                pass

        # Folders first, then files
        entries.sort(key=lambda x: (not x[2], x[0].lower()))
        cols = max(3, (self.scroll.viewport().width() - 28) // 138)
        for idx, (n, sub, isdir, sz) in enumerate(entries):
            tile = FileGridTile(n, sub, isdir, sz, self.grid_host)
            tile.clicked.connect(self._select_tile)
            tile.double_clicked.connect(self._activate_item)
            self.grid.addWidget(tile, idx // cols, idx % cols)

        d_cnt = sum(1 for e in entries if e[2])
        f_cnt = len(entries) - d_cnt
        self.status_lbl.setText(f"  {self.current_path}  —  {d_cnt} folders, {f_cnt} files (sandbox: ./sharkfs)")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.stack.currentIndex() == 0:
            self._rebuild_grid()

    def _select_tile(self, tile: FileGridTile):
        if self.selected_tile and self.selected_tile is not tile:
            self.selected_tile.selected = False
            self.selected_tile.update()
        self.selected_tile = tile
        tile.selected = True
        tile.update()

    def _activate_item(self, vpath: str, isdir: bool):
        if isdir:
            self.navigate(vpath)
            return
        try:
            raw = self.vfs.read_bytes(vpath)
            if b"\x00" in raw[:512]:
                txt = "\n".join(
                    f"{off:08x}: " + " ".join(f"{b:02x}" for b in raw[off:off+16])
                    for off in range(0, min(len(raw), 4096), 16)
                )
                self.btn_save_file.setEnabled(False)
            else:
                txt = raw.decode("utf-8", errors="replace")
                self.btn_save_file.setEnabled(True)
            self._viewer_vpath = vpath
            self.viewer_title.setText(f"📄 {vpath}")
            self.text_viewer.setPlainText(txt)
            self.stack.setCurrentIndex(1)
        except VFSError:
            pass

    def _save_viewer_file(self):
        if not self._viewer_vpath:
            return
        try:
            self.vfs.write_text(self._viewer_vpath, self.text_viewer.toPlainText())
            self.viewer_title.setText(f"✓ Saved {self._viewer_vpath}")
        except VFSError:
            pass

    def _go_up(self):
        if self.current_path != "/":
            self.navigate(posixpath.dirname(self.current_path.rstrip("/")) or "/")

    def _create_folder(self):
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name:")
        if ok and name.strip():
            try:
                self.vfs.mkdir(posixpath.join(self.current_path, name.strip()), parents=True)
                self._populate_tree()
                self._rebuild_grid()
            except VFSError:
                pass

    def _create_file(self):
        name, ok = QInputDialog.getText(self, "New File", "File name:")
        if ok and name.strip():
            try:
                vp = posixpath.join(self.current_path, name.strip())
                self.vfs.touch(vp)
                self._rebuild_grid()
            except VFSError:
                pass

    def _delete_selected(self):
        if not self.selected_tile:
            return
        vp = self.selected_tile.vpath
        if vp in ("/", "/bin", "/etc", "/home", "/home/shark", "/root", "/usr", "/var"):
            return
        try:
            self.vfs.rmtree(vp)
            self.selected_tile = None
            self._populate_tree()
            self._rebuild_grid()
        except VFSError:
            pass

    def refresh_style(self):
        pal = get_theme().palette()
        acc = pal["accent"]
        self.toolbar.setStyleSheet(f"background: {pal['bg0']}; border-bottom: 1px solid {pal['border']};")
        self.sidebar.setStyleSheet(
            f"""
            QFrame {{ background: {pal['bg0']}; border-right: 1px solid {pal['border']}; }}
            QLabel {{ color: {pal['dim']}; border: none; }}
            """
        )
        for b in self.place_btns:
            b.setIcon(QIcon(draw_vector_icon(b.property("iconName"), 16, pal["cyan"])))
            b.setStyleSheet(
                f"""
                QPushButton {{
                    background: transparent; color: {pal['text']}; border: 1px solid transparent;
                    border-radius: 6px; text-align: left; padding-left: 8px; font-size: 12px;
                }}
                QPushButton:hover {{ background: {pal['bg2']}; border-color: {pal['border']}; color: {acc}; }}
                """
            )
        self.dir_tree.setStyleSheet(
            f"""
            QTreeWidget {{
                background: {pal['bg1']}; color: {pal['text']}; border: 1px solid {pal['border']};
                border-radius: 6px; font-size: 12px;
            }}
            QTreeWidget::item {{ padding: 4px; }}
            QTreeWidget::item:selected {{ background: rgba(0,255,156,35); color: {acc}; }}
            """
        )
        self.grid_host.setStyleSheet(f"background: {pal['bg1']};")
        self.status_lbl.setStyleSheet(
            f"background: {pal['bg0']}; color: {pal['muted']}; border-top: 1px solid {pal['border']};"
        )
        self.text_viewer.setStyleSheet(
            f"background: {pal['bg0']}; color: {pal['text']}; border: 1px solid {pal['border']}; border-radius: 8px; padding: 10px;"
        )
