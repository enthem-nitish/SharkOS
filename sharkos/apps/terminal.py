"""
Kali-grade Terminal Emulator for SharkOS.

Features:
- Colored Kali prompt (shark@shark in #3b9dff, root@shark in #ff3860, path in #00d9ff)
- Full ANSI SGR color & bold/underline/reverse rendering
- Custom painted blinking neon cursor + accent selection highlight
- Multi-tab bar (Ctrl+Shift+T / Ctrl+W) with neon-green active underline
- Recursive horizontal & vertical split panes (QSplitter with #2a2a38 1px divider)
- Right-click context menu: Copy, Paste, Split H, Split V, New Tab, Clear, Theme
- Interactive Prompt (sudo, su, passwd, msfconsole, read), Ctrl+C, Ctrl+Z, bg/fg
- Integrated terminal modal for nano / vim / less
"""
from __future__ import annotations

import re
import time

from PyQt6.QtCore import QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QAction, QColor, QFont, QKeySequence, QPainter, QShortcut, QTextCharFormat,
    QTextCursor,
)
from PyQt6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QPlainTextEdit,
    QPushButton, QSplitter, QStackedLayout, QVBoxLayout, QWidget,
)

from ..core.shell import Action, Err, Job, Prompt, Shell
from ..ui.theme import TERMINAL_THEMES, get_theme


ANSI_SPLIT_RE = re.compile(r"(\x1b\[[0-9;]*m)")

ANSI_FG = {
    30: "#1e222d", 31: "#ff4d6d", 32: "#00ff9c", 33: "#ffb84d",
    34: "#4da3ff", 35: "#c77dff", 36: "#00d9ff", 37: "#dce3f0",
    90: "#636e85", 91: "#ff6b86", 92: "#4dffb8", 93: "#ffd166",
    94: "#6eb5ff", 95: "#d896ff", 96: "#5ce6ff", 97: "#ffffff",
}
ANSI_BG = {
    40: "#151821", 41: "#8c1d35", 42: "#0d7a4f", 43: "#8a5a10",
    44: "#1b4d8c", 45: "#5e2d89", 46: "#0e6f82", 47: "#cfd6e6",
}


class InlineEditorOverlay(QFrame):
    """Terminal-native modal editor/pager for `nano`, `vim`, and `less`."""
    closed = pyqtSignal(bool, str)  # (saved, message)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mode = "nano"  # nano | vim | pager
        self._vpath = ""
        self._readonly = False
        self._vfs = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.header = QLabel()
        self.header.setFixedHeight(26)
        self.header.setStyleSheet(
            "background:#1a1a26; color:#00ff9c; padding:0 12px; font-weight:bold; border-bottom:1px solid #2a2a38;"
        )
        lay.addWidget(self.header)

        self.editor = QPlainTextEdit()
        self.editor.setFrameShape(QFrame.Shape.NoFrame)
        self.editor.setFont(get_theme().mono_font(13))
        self.editor.setStyleSheet("background:#0a0a0f; color:#e5e9f0; padding:8px;")
        lay.addWidget(self.editor, 1)

        self.footer = QLabel()
        self.footer.setFixedHeight(28)
        self.footer.setStyleSheet(
            "background:#12121c; color:#9aa4b8; padding:0 12px; border-top:1px solid #2a2a38;"
        )
        self.footer.setFont(get_theme().mono_font(12))
        lay.addWidget(self.footer)

    def open_session(self, vfs, kind: str, vpath: str, display: str, content: str, readonly: bool):
        self._vfs = vfs
        self._mode = kind
        self._vpath = vpath
        self._readonly = readonly or (kind == "pager")
        self.header.setFont(get_theme().mono_font(12, bold=True))
        if kind == "pager":
            self.header.setText(f"  LESS PAGER — {display}   (Read-Only)")
            self.footer.setText("  [Q / Esc] Quit pager    [↑/↓/PgUp/PgDn] Scroll")
        elif kind == "vim":
            ro = " [RO]" if self._readonly else ""
            self.header.setText(f"  VIM - Vi IMproved 9.1 — {display}{ro}")
            self.footer.setText("  [Ctrl+S] Write (:w)    [Ctrl+Q / Esc] Save & Quit (:wq)    [Ctrl+X] Quit (:q!)")
        else:
            ro = " (Read-Only)" if self._readonly else ""
            self.header.setText(f"  GNU nano 8.2 — {display}{ro}")
            self.footer.setText("  ^S Save (Write Out)     ^X Exit     ^K Cut Line")
        self.editor.setPlainText(content)
        self.editor.setReadOnly(self._readonly)
        self.show()
        self.editor.setFocus()

    def _save(self) -> bool:
        if self._readonly or not self._vfs or not self._vpath:
            return False
        self._vfs.write_text(self._vpath, self.editor.toPlainText())
        self.footer.setText(f"  [ Wrote {len(self.editor.toPlainText().splitlines())} lines to {self._vpath} ]")
        return True

    def keyPressEvent(self, e):
        mods = e.modifiers()
        key = e.key()
        if self._mode == "pager" and key in (Qt.Key.Key_Q, Qt.Key.Key_Escape):
            self.hide()
            self.closed.emit(False, "")
            return
        if (mods & Qt.KeyboardModifier.ControlModifier) and key in (Qt.Key.Key_S, Qt.Key.Key_O):
            self._save()
            return
        if (mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_Q:
            saved = self._save()
            self.hide()
            self.closed.emit(saved, "")
            return
        if ((mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_X) or (
            self._mode == "vim" and key == Qt.Key.Key_Escape
        ):
            saved = self._save() if not self._readonly else False
            self.hide()
            self.closed.emit(saved, "")
            return
        super().keyPressEvent(e)


class TerminalDisplay(QPlainTextEdit):
    """Interactive terminal surface with locked history region and blinking neon cursor."""
    split_requested = pyqtSignal(Qt.Orientation)
    new_tab_requested = pyqtSignal()
    focused_in = pyqtSignal(object)
    title_updated = pyqtSignal(str)
    app_open_requested = pyqtSignal(str)
    system_power_requested = pyqtSignal(str)
    close_pane_requested = pyqtSignal(object)

    _pty_counter = 0

    def __init__(self, theme_name: str = "kali", parent=None):
        super().__init__(parent)
        self._pty_idx = TerminalDisplay._pty_counter
        TerminalDisplay._pty_counter += 1

        self.shell = Shell(tty=f"pts/{self._pty_idx}")
        self.theme_name = theme_name
        self.input_start: int = 0
        self.hist_index: int = len(self.shell.history)
        self.draft_line: str = ""

        # Running generator state
        self._active_gen = None
        self._active_cmd: str = ""
        self._awaiting_prompt: Prompt | None = None
        self._hidden_buffer: str = ""
        self._cursor_on: bool = True

        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setUndoRedoEnabled(False)
        self.setWordWrapMode(self.wordWrapMode())
        self.setCursorWidth(0)  # We draw our own glowing block cursor

        # Blinking cursor timer
        self._blink_timer = QTimer(self)
        self._blink_timer.timeout.connect(self._toggle_cursor)
        self._blink_timer.start(520)

        # Async command runner timer
        self._step_timer = QTimer(self)
        self._step_timer.setSingleShot(True)
        self._step_timer.timeout.connect(self._drive_generator)

        # Background jobs ticker
        self._bg_timer = QTimer(self)
        self._bg_timer.timeout.connect(self._tick_background_jobs)
        self._bg_timer.start(180)

        self.apply_terminal_theme(theme_name)
        get_theme().terminal_theme_changed.connect(self.apply_terminal_theme)

        self._print_banner()
        self.render_prompt()

    # ------------------------------------------------------------ appearance
    def palette_cfg(self) -> dict[str, str]:
        return TERMINAL_THEMES.get(self.theme_name, TERMINAL_THEMES["kali"])

    def apply_terminal_theme(self, name: str):
        if name not in TERMINAL_THEMES:
            return
        self.theme_name = name
        cfg = self.palette_cfg()
        self.setFont(get_theme().mono_font(13))
        self.setStyleSheet(
            f"""
            QPlainTextEdit {{
                background-color: {cfg['bg']};
                color: {cfg['fg']};
                selection-background-color: {cfg['accent']};
                selection-color: #06080b;
                padding: 8px 10px;
                border: none;
            }}
            """
        )
        self.viewport().update()

    def _toggle_cursor(self):
        self._cursor_on = not self._cursor_on
        self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._cursor_on:
            return
        cfg = self.palette_cfg()
        cur = self.textCursor()
        cr = self.cursorRect(cur)
        fm = self.fontMetrics()
        cw = max(8, fm.horizontalAdvance("M"))
        rect = QRect(cr.left(), cr.top() + 1, cw, max(14, cr.height() - 2))

        p = QPainter(self.viewport())
        col = QColor(cfg["cursor"])
        if self.hasFocus():
            glow = QColor(col)
            glow.setAlpha(55)
            p.fillRect(rect.adjusted(-2, -1, 2, 1), glow)
            fill = QColor(col)
            fill.setAlpha(195)
            p.fillRect(rect, fill)
        else:
            p.setPen(col)
            p.drawRect(rect.adjusted(0, 0, -1, -1))
        p.end()

    def focusInEvent(self, e):
        self._cursor_on = True
        self.focused_in.emit(self)
        super().focusInEvent(e)

    # ------------------------------------------------------------ output
    def _print_banner(self):
        cfg = self.palette_cfg()
        self._append_styled(f"┌──( ", cfg["sym"])
        self._append_styled("SharkOS 2026.4 Rolling", cfg["accent"], bold=True)
        self._append_styled(" — Powered by Undoing )──[ ", cfg["sym"])
        self._append_styled(f"tty:{self.shell.tty}", cfg["path"])
        self._append_styled(" ]\n", cfg["sym"])
        self._append_styled("└─ Type ", cfg["sym"])
        self._append_styled("help", cfg["accent"], bold=True)
        self._append_styled(", ", cfg["sym"])
        self._append_styled("practice", cfg["path"], bold=True)
        self._append_styled(", ", cfg["sym"])
        self._append_styled("roadmap", cfg["path"], bold=True)
        self._append_styled(", or ", cfg["sym"])
        self._append_styled("neofetch", cfg["accent"], bold=True)
        self._append_styled(" to begin.\n\n", cfg["sym"])

    def _append_styled(self, text: str, fg: str | None = None, bg: str | None = None,
                       bold: bool = False, underline: bool = False):
        if not text:
            return
        cfg = self.palette_cfg()
        cur = self.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(fg or cfg["fg"]))
        if bg:
            fmt.setBackground(QColor(bg))
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        if underline:
            fmt.setFontUnderline(True)
        cur.insertText(text, fmt)
        self.setTextCursor(cur)
        self.ensureCursorVisible()

    def append_ansi(self, text: str, is_err: bool = False):
        if not text:
            return
        cfg = self.palette_cfg()
        default_fg = "#ff5c7c" if is_err else cfg["fg"]
        fg = default_fg
        bg = None
        bold = False
        underline = False
        reverse = False

        cur = self.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)

        for part in ANSI_SPLIT_RE.split(text):
            if not part:
                continue
            if part.startswith("\x1b[") and part.endswith("m"):
                codes_s = part[2:-1]
                codes = [int(x) if x.isdigit() else 0 for x in codes_s.split(";")] if codes_s else [0]
                for c in codes:
                    if c == 0:
                        fg, bg, bold, underline, reverse = default_fg, None, False, False, False
                    elif c == 1:
                        bold = True
                    elif c == 4:
                        underline = True
                    elif c == 7:
                        reverse = True
                    elif c == 22:
                        bold = False
                    elif c == 24:
                        underline = False
                    elif c == 27:
                        reverse = False
                    elif c in ANSI_FG:
                        fg = ANSI_FG[c]
                    elif c in ANSI_BG:
                        bg = ANSI_BG[c]
                continue
            fmt = QTextCharFormat()
            use_fg = (bg or cfg["bg"]) if reverse else fg
            use_bg = fg if reverse else bg
            fmt.setForeground(QColor(use_fg))
            if use_bg:
                fmt.setBackground(QColor(use_bg))
            if bold:
                fmt.setFontWeight(QFont.Weight.Bold)
            if underline:
                fmt.setFontUnderline(True)
            cur.insertText(part, fmt)

        self.setTextCursor(cur)
        self.input_start = self.document().characterCount() - 1
        self.ensureCursorVisible()

    def render_prompt(self):
        # Notify finished background jobs first
        for j in list(self.shell.jobs):
            if j.state == "Done" and not j.notified:
                j.notified = True
                self.append_ansi(f"[{j.id}]+  Done                    {j.cmd}\n")
                self.shell.jobs.remove(j)

        cfg = self.palette_cfg()
        who, path, sym = self.shell.prompt_parts()
        who_col = cfg["root"] if self.shell.is_root else cfg["user"]

        self._append_styled(who, who_col, bold=True)
        self._append_styled(":", cfg["sym"])
        self._append_styled(path, cfg["path"], bold=True)
        self._append_styled(f"{sym} ", cfg["sym"], bold=self.shell.is_root)

        self.input_start = self.document().characterCount() - 1
        self.hist_index = len(self.shell.history)
        self.title_updated.emit(f"{who}:{path}")
        self.ensureCursorVisible()

    # ------------------------------------------------------------ input line
    def current_input(self) -> str:
        txt = self.toPlainText()
        return txt[self.input_start:]

    def replace_input(self, new_text: str):
        cfg = self.palette_cfg()
        cur = self.textCursor()
        cur.setPosition(self.input_start)
        cur.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(cfg["fg"]))
        cur.insertText(new_text, fmt)
        self.setTextCursor(cur)
        self.ensureCursorVisible()

    def prefill_command(self, cmd: str, run: bool = False):
        if self._active_gen is not None:
            return
        self.replace_input(cmd)
        self.setFocus()
        if run:
            self._submit_line()

    # ------------------------------------------------------------ execution
    def _submit_line(self):
        if self._awaiting_prompt is not None:
            ans = self._hidden_buffer if self._awaiting_prompt.hidden else self.current_input()
            self._hidden_buffer = ""
            self._awaiting_prompt = None
            self._append_styled("\n")
            self.input_start = self.document().characterCount() - 1
            self._drive_generator(send_val=ans)
            return

        line = self.current_input()
        self._append_styled("\n")
        self.input_start = self.document().characterCount() - 1
        if not line.strip():
            self.render_prompt()
            return

        self._active_cmd = line
        self._active_gen = self.shell.run(line, record=True)
        self._drive_generator()

    def _drive_generator(self, send_val=None):
        gen = self._active_gen
        if gen is None:
            return
        budget = 0
        try:
            while budget < 80:
                item = gen.send(send_val)
                send_val = None
                budget += 1
                if isinstance(item, Err):
                    self.append_ansi(str(item), is_err=True)
                elif isinstance(item, str):
                    self.append_ansi(item, is_err=False)
                elif isinstance(item, int):
                    if item <= 0:
                        self._step_timer.start(1)
                    else:
                        self._step_timer.start(item)
                    return
                elif isinstance(item, Prompt):
                    self._awaiting_prompt = item
                    self._hidden_buffer = ""
                    self.append_ansi(item.text)
                    self.input_start = self.document().characterCount() - 1
                    return
                elif isinstance(item, Action):
                    if self._handle_action(item):
                        return
            self._step_timer.start(1)
        except StopIteration:
            self._active_gen = None
            self._awaiting_prompt = None
            self.render_prompt()
        except Exception as e:
            self.append_ansi(f"bash: {e}\n", is_err=True)
            self._active_gen = None
            self.render_prompt()

    def _handle_action(self, act: Action) -> bool:
        """Returns True if generator execution should pause until callback."""
        if act.kind == "clear":
            self.clear()
            self.input_start = 0
            return False
        if act.kind == "theme":
            get_theme().set_terminal_theme(str(act.data))
            return False
        if act.kind == "bg":
            data = act.data
            Job._ids += 1
            pid = self.shell.sys.spawn(self.shell.user, data["cmd"], self.shell.tty)
            job = Job(data["gen"], data["cmd"], pid, "Running")
            job.id = Job._ids
            self.shell.jobs.append(job)
            self.append_ansi(f"[{job.id}] {job.pid}\n")
            return False
        if act.kind == "fg":
            job: Job = act.data
            if job in self.shell.jobs:
                self.shell.jobs.remove(job)
            self.append_ansi(f"{job.cmd}\n")
            self._active_gen = job.gen
            self._active_cmd = job.cmd
            self._step_timer.start(5)
            return True
        if act.kind in ("editor", "pager"):
            pane = self.parentWidget()
            while pane and not isinstance(pane, TerminalSessionPane):
                pane = pane.parentWidget()
            if pane:
                if act.kind == "pager":
                    pane.open_overlay("pager", "", act.data["title"], act.data["content"], True)
                else:
                    d = act.data
                    pane.open_overlay(d["editor"], d["path"], d["display"], d["content"], d["readonly"])
                return True
            return False
        if act.kind == "open_app":
            self.app_open_requested.emit(str(act.data))
            return False
        if act.kind in ("reboot", "shutdown", "poweroff"):
            self.system_power_requested.emit(act.kind)
            return False
        if act.kind == "exit":
            self._active_gen = None
            self.close_pane_requested.emit(self)
            return True
        return False

    def _tick_background_jobs(self):
        now = time.time()
        for job in list(self.shell.jobs):
            if job.state != "Running" or now < job.wake:
                continue
            try:
                item = next(job.gen)
                if isinstance(item, int) and item > 0:
                    job.wake = now + item / 1000.0
                elif isinstance(item, Prompt):
                    job.state = "Stopped"
            except StopIteration:
                job.state = "Done"
                self.shell.sys.reap(job.pid)

    # ------------------------------------------------------------ key handling
    def keyPressEvent(self, e):
        self._cursor_on = True
        mods = e.modifiers()
        key = e.key()

        # Copy / Paste / Tab shortcuts
        if mods == (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            if key == Qt.Key.Key_C:
                self.copy()
                return
            if key == Qt.Key.Key_V:
                self._paste_clipboard()
                return
            if key == Qt.Key.Key_T:
                self.new_tab_requested.emit()
                return

        if mods == Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_C:
                if self.textCursor().hasSelection():
                    self.copy()
                    return
                self._interrupt_current()
                return
            if key == Qt.Key.Key_Z:
                self._suspend_current()
                return
            if key == Qt.Key.Key_L:
                if self._active_gen is None:
                    self.clear()
                    self.render_prompt()
                return
            if key == Qt.Key.Key_V:
                self._paste_clipboard()
                return
            if key == Qt.Key.Key_A:
                cur = self.textCursor()
                cur.setPosition(self.input_start)
                self.setTextCursor(cur)
                return
            if key == Qt.Key.Key_E:
                self.moveCursor(QTextCursor.MoveOperation.End)
                return
            if key == Qt.Key.Key_U:
                if self._active_gen is None or self._awaiting_prompt is not None:
                    self._hidden_buffer = ""
                    self.replace_input("")
                return
            if key == Qt.Key.Key_D:
                if self._active_gen is None and self.current_input() == "":
                    self.replace_input("exit")
                    self._submit_line()
                return

        # While a non-prompt command is running, ignore typing
        if self._active_gen is not None and self._awaiting_prompt is None:
            return

        # Hidden password prompt mode
        if self._awaiting_prompt is not None and self._awaiting_prompt.hidden:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._submit_line()
            elif key == Qt.Key.Key_Backspace:
                self._hidden_buffer = self._hidden_buffer[:-1]
            elif e.text() and e.text().isprintable():
                self._hidden_buffer += e.text()
            return

        # Keep cursor inside editable region
        cur = self.textCursor()
        if cur.position() < self.input_start or cur.anchor() < self.input_start:
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
                pass
            else:
                cur.movePosition(QTextCursor.MoveOperation.End)
                self.setTextCursor(cur)

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.moveCursor(QTextCursor.MoveOperation.End)
            self._submit_line()
            return

        if key == Qt.Key.Key_Backspace:
            cur = self.textCursor()
            if cur.hasSelection():
                if cur.selectionStart() < self.input_start:
                    cur.setPosition(self.input_start)
                    cur.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
                    cur.removeSelectedText()
                    return
            elif cur.position() <= self.input_start:
                return
            super().keyPressEvent(e)
            return

        if key == Qt.Key.Key_Left:
            if self.textCursor().position() <= self.input_start:
                return
            super().keyPressEvent(e)
            return

        if key == Qt.Key.Key_Home:
            cur = self.textCursor()
            mode = QTextCursor.MoveMode.KeepAnchor if (mods & Qt.KeyboardModifier.ShiftModifier) else QTextCursor.MoveMode.MoveAnchor
            cur.setPosition(self.input_start, mode)
            self.setTextCursor(cur)
            return

        if key == Qt.Key.Key_Up and self._awaiting_prompt is None:
            hist = self.shell.history
            if not hist:
                return
            if self.hist_index == len(hist):
                self.draft_line = self.current_input()
            if self.hist_index > 0:
                self.hist_index -= 1
                self.replace_input(hist[self.hist_index])
            return

        if key == Qt.Key.Key_Down and self._awaiting_prompt is None:
            hist = self.shell.history
            if self.hist_index < len(hist):
                self.hist_index += 1
                self.replace_input(self.draft_line if self.hist_index == len(hist) else hist[self.hist_index])
            return

        if key == Qt.Key.Key_Tab and self._awaiting_prompt is None:
            self._handle_tab_completion()
            return

        super().keyPressEvent(e)

    def _handle_tab_completion(self):
        cur = self.textCursor()
        rel = max(0, cur.position() - self.input_start)
        full = self.current_input()
        before, after = full[:rel], full[rel:]
        completed, cands = self.shell.complete(before)
        if len(cands) == 1 or completed != before:
            self.replace_input(completed + after)
            c2 = self.textCursor()
            c2.setPosition(self.input_start + len(completed))
            self.setTextCursor(c2)
        elif len(cands) > 1:
            self._append_styled("\n")
            disp = "  ".join(c.strip() for c in cands[:40])
            if len(cands) > 40:
                disp += f"  … (+{len(cands) - 40} more)"
            self.append_ansi(disp + "\n")
            self.render_prompt()
            self.replace_input(full)

    def _interrupt_current(self):
        self._step_timer.stop()
        if self._active_gen is not None:
            self._active_gen.close()
            self._active_gen = None
        self._awaiting_prompt = None
        self._hidden_buffer = ""
        self.moveCursor(QTextCursor.MoveOperation.End)
        self.append_ansi("^C\n", is_err=True)
        self.shell.last_code = 130
        self.render_prompt()

    def _suspend_current(self):
        if self._active_gen is None or self._awaiting_prompt is not None:
            return
        self._step_timer.stop()
        Job._ids += 1
        pid = self.shell.sys.spawn(self.shell.user, self._active_cmd, self.shell.tty, stat="T")
        job = Job(self._active_gen, self._active_cmd, pid, "Stopped")
        job.id = Job._ids
        self.shell.jobs.append(job)
        self._active_gen = None
        self.append_ansi(f"\n[{job.id}]+  Stopped                 {job.cmd}\n")
        self.render_prompt()

    def _paste_clipboard(self):
        text = QApplication.clipboard().text()
        if not text:
            return
        clean = text.replace("\r\n", "\n").split("\n")[0]
        if self._awaiting_prompt and self._awaiting_prompt.hidden:
            self._hidden_buffer += clean
            return
        cur = self.textCursor()
        if cur.position() < self.input_start:
            cur.movePosition(QTextCursor.MoveOperation.End)
        cfg = self.palette_cfg()
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(cfg["fg"]))
        cur.insertText(clean, fmt)
        self.setTextCursor(cur)

    # ------------------------------------------------------------ context menu
    def contextMenuEvent(self, e):
        menu = QMenu(self)
        act_copy = QAction("Copy               Ctrl+Shift+C", self)
        act_copy.setEnabled(self.textCursor().hasSelection())
        act_copy.triggered.connect(self.copy)
        menu.addAction(act_copy)

        act_paste = QAction("Paste              Ctrl+Shift+V", self)
        act_paste.triggered.connect(self._paste_clipboard)
        menu.addAction(act_paste)

        menu.addSeparator()
        act_sh = QAction("Split Horizontally", self)
        act_sh.triggered.connect(lambda: self.split_requested.emit(Qt.Orientation.Vertical))
        menu.addAction(act_sh)

        act_sv = QAction("Split Vertically", self)
        act_sv.triggered.connect(lambda: self.split_requested.emit(Qt.Orientation.Horizontal))
        menu.addAction(act_sv)

        act_tab = QAction("New Tab            Ctrl+Shift+T", self)
        act_tab.triggered.connect(self.new_tab_requested.emit)
        menu.addAction(act_tab)

        menu.addSeparator()
        act_clr = QAction("Clear Terminal     Ctrl+L", self)
        act_clr.triggered.connect(lambda: (self.clear(), self.render_prompt()) if not self._active_gen else None)
        menu.addAction(act_clr)

        theme_menu = menu.addMenu("Theme")
        for key, info in TERMINAL_THEMES.items():
            mark = "● " if key == self.theme_name else "   "
            a = QAction(f"{mark}{info['name']} ({key})", self)
            a.triggered.connect(lambda _, k=key: get_theme().set_terminal_theme(k))
            theme_menu.addAction(a)

        menu.exec(e.globalPos())


class TerminalSessionPane(QWidget):
    """Wraps a TerminalDisplay plus an InlineEditorOverlay so `nano`/`vim`/`less` stay per-pane."""

    def __init__(self, theme_name: str, parent=None):
        super().__init__(parent)
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.display = TerminalDisplay(theme_name, self)
        self.overlay = InlineEditorOverlay(self)
        self.stack.addWidget(self.display)
        self.stack.addWidget(self.overlay)
        self.overlay.closed.connect(self._on_overlay_closed)

    def open_overlay(self, kind: str, vpath: str, display: str, content: str, readonly: bool):
        self.overlay.open_session(self.display.shell.vfs, kind, vpath, display, content, readonly)
        self.stack.setCurrentWidget(self.overlay)

    def _on_overlay_closed(self, _saved: bool, _msg: str):
        self.stack.setCurrentWidget(self.display)
        self.display.setFocus()
        self.display._drive_generator()


class TerminalTabContent(QWidget):
    """Holds one or more split `TerminalSessionPane` widgets inside a tab."""
    title_changed = pyqtSignal(str)
    new_tab_requested = pyqtSignal()
    empty_tab = pyqtSignal()
    app_open_requested = pyqtSignal(str)
    system_power_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout_root = QVBoxLayout(self)
        self.layout_root.setContentsMargins(0, 0, 0, 0)
        self.layout_root.setSpacing(0)

        first = self._make_pane()
        self.active_display: TerminalDisplay = first.display
        self.layout_root.addWidget(first)

    def _make_pane(self) -> TerminalSessionPane:
        pane = TerminalSessionPane(get_theme().term_theme, self)
        d = pane.display
        d.focused_in.connect(self._set_active)
        d.split_requested.connect(lambda orient, src=pane: self.split_pane(src, orient))
        d.new_tab_requested.connect(self.new_tab_requested.emit)
        d.title_updated.connect(self.title_changed.emit)
        d.app_open_requested.connect(self.app_open_requested.emit)
        d.system_power_requested.connect(self.system_power_requested.emit)
        d.close_pane_requested.connect(lambda _, src=pane: self.close_pane(src))
        return pane

    def _set_active(self, disp: TerminalDisplay):
        self.active_display = disp
        who, path, _ = disp.shell.prompt_parts()
        self.title_changed.emit(f"{who}:{path}")

    def split_pane(self, target_pane: TerminalSessionPane, orientation: Qt.Orientation):
        new_pane = self._make_pane()
        new_pane.display.shell.cwd = target_pane.display.shell.cwd
        new_pane.display.clear()
        new_pane.display.render_prompt()

        parent = target_pane.parentWidget()
        splitter = QSplitter(orientation, self)
        splitter.setHandleWidth(2)
        splitter.setStyleSheet("QSplitter::handle { background-color: #2a2a38; } QSplitter::handle:hover { background-color: #00ff9c; }")

        if isinstance(parent, QSplitter):
            idx = parent.indexOf(target_pane)
            sizes = parent.sizes()
            parent.insertWidget(idx, splitter)
            splitter.addWidget(target_pane)
            splitter.addWidget(new_pane)
            parent.setSizes(sizes)
        else:
            self.layout_root.removeWidget(target_pane)
            splitter.addWidget(target_pane)
            splitter.addWidget(new_pane)
            self.layout_root.addWidget(splitter)

        splitter.setSizes([500, 500])
        new_pane.display.setFocus()

    def close_pane(self, pane: TerminalSessionPane):
        all_panes = self.findChildren(TerminalSessionPane)
        self.active_display.shell.sys.reap(pane.display.shell.pid)
        if len(all_panes) <= 1:
            self.empty_tab.emit()
            return
        pane.setParent(None)
        pane.deleteLater()
        rem = [p for p in self.findChildren(TerminalSessionPane) if p is not pane]
        if rem:
            rem[0].display.setFocus()


class TerminalApp(QWidget):
    """Complete Kali-style tabbed & split-pane terminal widget."""
    app_open_requested = pyqtSignal(str)
    system_power_requested = pyqtSignal(str)
    close_window_requested = pyqtSignal()

    def __init__(self, initial_cmd: str | None = None, run_initial: bool = False, parent=None):
        super().__init__(parent)
        self.tabs: list[dict] = []
        self.current_idx: int = -1

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Custom Kali Tab Bar
        self.tab_bar_frame = QFrame()
        self.tab_bar_frame.setFixedHeight(34)
        tb_lay = QHBoxLayout(self.tab_bar_frame)
        tb_lay.setContentsMargins(8, 0, 8, 0)
        tb_lay.setSpacing(4)

        self.tab_buttons_lay = QHBoxLayout()
        self.tab_buttons_lay.setContentsMargins(0, 0, 0, 0)
        self.tab_buttons_lay.setSpacing(4)
        tb_lay.addLayout(self.tab_buttons_lay)

        self.btn_add = QPushButton("+")
        self.btn_add.setFixedSize(26, 24)
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setToolTip("New Tab (Ctrl+Shift+T)")
        self.btn_add.clicked.connect(self.add_tab)
        tb_lay.addWidget(self.btn_add)
        tb_lay.addStretch(1)

        self.theme_badge = QPushButton()
        self.theme_badge.setFixedHeight(22)
        self.theme_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_badge.setToolTip("Click to cycle terminal color scheme")
        self.theme_badge.clicked.connect(self._cycle_theme)
        tb_lay.addWidget(self.theme_badge)

        root.addWidget(self.tab_bar_frame)

        # Stacked terminal tabs
        self.stack = QStackedLayout()
        self.stack.setContentsMargins(0, 0, 0, 0)
        stack_host = QWidget()
        stack_host.setLayout(self.stack)
        root.addWidget(stack_host, 1)

        # Shortcuts
        sc_new = QShortcut(QKeySequence("Ctrl+Shift+T"), self)
        sc_new.activated.connect(self.add_tab)
        sc_close = QShortcut(QKeySequence("Ctrl+W"), self)
        sc_close.activated.connect(lambda: self.close_tab(self.current_idx))

        get_theme().changed.connect(self._style_chrome)
        get_theme().terminal_theme_changed.connect(lambda _: self._style_chrome())
        self._style_chrome()

        self.add_tab()
        if initial_cmd:
            self.send_command(initial_cmd, run=run_initial)

    def _cycle_theme(self):
        keys = list(TERMINAL_THEMES.keys())
        cur = get_theme().term_theme
        nxt = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else "kali"
        get_theme().set_terminal_theme(nxt)

    def _style_chrome(self):
        cfg = TERMINAL_THEMES.get(get_theme().term_theme, TERMINAL_THEMES["kali"])
        self.tab_bar_frame.setStyleSheet(
            f"QFrame {{ background-color: {cfg['panel']}; border-bottom: 1px solid #2a2a38; }}"
        )
        self.btn_add.setStyleSheet(
            f"""
            QPushButton {{
                background: #1a1a26; color: {cfg['accent']}; border: 1px solid #2a2a38;
                border-radius: 5px; font-weight: bold; font-size: 14px;
            }}
            QPushButton:hover {{ background: rgba(0,255,156,35); border-color: {cfg['accent']}; }}
            """
        )
        self.theme_badge.setText(f"  🎨 {get_theme().term_theme}  ")
        self.theme_badge.setStyleSheet(
            f"""
            QPushButton {{
                background: #171722; color: #9aa4b8; border: 1px solid #2a2a38;
                border-radius: 5px; font-size: 11px; font-family: "{get_theme().mono_family}";
            }}
            QPushButton:hover {{ color: {cfg['accent']}; border-color: {cfg['accent']}; }}
            """
        )
        self._refresh_tab_styles()

    def add_tab(self):
        content = TerminalTabContent(self)
        tab_widget = QFrame()
        tab_widget.setCursor(Qt.CursorShape.PointingHandCursor)
        h = QHBoxLayout(tab_widget)
        h.setContentsMargins(10, 0, 6, 0)
        h.setSpacing(6)

        lbl = QLabel("shark@shark:~")
        lbl.setFont(get_theme().mono_font(11))
        btn_x = QPushButton("×")
        btn_x.setFixedSize(16, 16)
        btn_x.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_x.setStyleSheet(
            "QPushButton { background:transparent; color:#778195; border:none; border-radius:3px; font-size:13px; }"
            "QPushButton:hover { background:#ff3860; color:#ffffff; }"
        )
        h.addWidget(lbl)
        h.addWidget(btn_x)

        entry = {"content": content, "pill": tab_widget, "label": lbl}
        self.tabs.append(entry)
        self.tab_buttons_lay.addWidget(tab_widget)
        self.stack.addWidget(content)

        tab_widget.mousePressEvent = lambda e, ent=entry: self.select_tab(self.tabs.index(ent)) if e.button() == Qt.MouseButton.LeftButton else None
        btn_x.clicked.connect(lambda _, ent=entry: self.close_tab(self.tabs.index(ent)))

        content.title_changed.connect(lambda t, ent=entry: ent["label"].setText(t[:24]))
        content.new_tab_requested.connect(self.add_tab)
        content.empty_tab.connect(lambda ent=entry: self.close_tab(self.tabs.index(ent)))
        content.app_open_requested.connect(self.app_open_requested.emit)
        content.system_power_requested.connect(self.system_power_requested.emit)

        self.select_tab(len(self.tabs) - 1)

    def select_tab(self, idx: int):
        if not (0 <= idx < len(self.tabs)):
            return
        self.current_idx = idx
        self.stack.setCurrentWidget(self.tabs[idx]["content"])
        self._refresh_tab_styles()
        self.tabs[idx]["content"].active_display.setFocus()

    def close_tab(self, idx: int):
        if not (0 <= idx < len(self.tabs)):
            return
        ent = self.tabs.pop(idx)
        for pane in ent["content"].findChildren(TerminalSessionPane):
            pane.display.shell.sys.reap(pane.display.shell.pid)
        self.tab_buttons_lay.removeWidget(ent["pill"])
        self.stack.removeWidget(ent["content"])
        ent["pill"].deleteLater()
        ent["content"].deleteLater()
        if not self.tabs:
            self.close_window_requested.emit()
            return
        self.select_tab(min(idx, len(self.tabs) - 1))

    def _refresh_tab_styles(self):
        cfg = TERMINAL_THEMES.get(get_theme().term_theme, TERMINAL_THEMES["kali"])
        acc = cfg["accent"]
        for i, ent in enumerate(self.tabs):
            active = i == self.current_idx
            if active:
                ent["pill"].setStyleSheet(
                    f"QFrame {{ background: {cfg['bg']}; border-top: 1px solid #2a2a38; "
                    f"border-left: 1px solid #2a2a38; border-right: 1px solid #2a2a38; "
                    f"border-bottom: 2px solid {acc}; border-top-left-radius: 6px; border-top-right-radius: 6px; }}"
                )
                ent["label"].setStyleSheet(f"color: #ffffff; border:none; background:transparent; font-weight:bold;")
            else:
                ent["pill"].setStyleSheet(
                    "QFrame { background: rgba(255,255,255,6); border: 1px solid transparent; "
                    "border-top-left-radius: 6px; border-top-right-radius: 6px; }"
                    "QFrame:hover { background: rgba(255,255,255,14); }"
                )
                ent["label"].setStyleSheet("color: #8490a6; border:none; background:transparent;")

    def send_command(self, cmd: str, run: bool = False):
        if 0 <= self.current_idx < len(self.tabs):
            disp = self.tabs[self.current_idx]["content"].active_display
            disp.prefill_command(cmd, run=run)
