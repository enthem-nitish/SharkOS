"""
SharkOS shell engine.

Every command line is turned into a *generator*.  The terminal widget drives
that generator and receives:

    str            -> text for stdout (may contain ANSI colour escapes)
    Err(str)       -> text for stderr
    int            -> "sleep this many milliseconds before asking again"
    Prompt(...)    -> ask the user for a line; the answer is .send() back
    Action(...)    -> ask the GUI to do something (clear, open editor, ...)

That simple protocol gives us streaming output (nmap, ping, apt progress
bars), interactive programs (passwd, msfconsole, read), Ctrl+C (generator
.close()) and Ctrl+Z / bg / fg job control for free.
"""
from __future__ import annotations

import inspect
import posixpath
import re
import time

from .vfs import get_vfs, VFSError
from .system import get_system, CMD_PACKAGE, REPO


# =============================================================== protocol
class Err(str):
    """A chunk of text destined for stderr."""


class Prompt:
    def __init__(self, text: str, hidden: bool = False):
        self.text = text
        self.hidden = hidden


class Action:
    def __init__(self, kind: str, data=None):
        self.kind = kind
        self.data = data


class CmdError(Exception):
    def __init__(self, msg: str = "", code: int = 1):
        super().__init__(msg)
        self.msg = msg
        self.code = code


class ExitScript(Exception):
    def __init__(self, code=0):
        self.code = code


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s)


# ANSI helpers used by all command modules
class C:
    R = "\x1b[0m"
    B = "\x1b[1m"
    DIM = "\x1b[2m"
    U = "\x1b[4m"
    RED = "\x1b[31m"
    GREEN = "\x1b[32m"
    YELLOW = "\x1b[33m"
    BLUE = "\x1b[34m"
    MAGENTA = "\x1b[35m"
    CYAN = "\x1b[36m"
    WHITE = "\x1b[37m"
    GRAY = "\x1b[90m"
    BRED = "\x1b[1;31m"
    BGREEN = "\x1b[1;32m"
    BYELLOW = "\x1b[1;33m"
    BBLUE = "\x1b[1;34m"
    BMAGENTA = "\x1b[1;35m"
    BCYAN = "\x1b[1;36m"
    BWHITE = "\x1b[1;37m"


# =============================================================== registry
COMMANDS: dict[str, callable] = {}
BUILTINS = {"cd", "pwd", "export", "unset", "alias", "unalias", "history", "jobs", "fg", "bg", "exit",
            "logout", "source", ".", "type", "command", "read", "test", "[", "true", "false", "echo",
            "printf", "help", "set", "eval", "wait", "kill", "umask", "exec", "shift", "let", ":", "builtin",
            "hash", "times", "ulimit", "disown", "suspend", "declare", "local", "return", "break", "continue"}


def command(*names):
    def deco(fn):
        for n in names:
            COMMANDS[n] = fn
        return fn
    return deco


def parse_opts(cmd: str, args: list[str], flags: str = "", withval: str = "", longmap: dict | None = None,
               allow_unknown: bool = False, stop_at_positional: bool = False):
    """Tiny getopt.  Returns (opts, positional).  opts maps flag -> True or value.
    longmap maps '--long' -> short flag (or '--long' itself) ."""
    opts: dict[str, object] = {}
    pos: list[str] = []
    longmap = longmap or {}
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            pos.extend(args[i + 1:])
            break
        if a.startswith("--") and len(a) > 2:
            key, eq, val = a.partition("=")
            if key in longmap:
                k = longmap[key]
                if k.endswith("=") or (len(k) == 1 and k in withval):
                    k = k.rstrip("=")
                    if not eq:
                        i += 1
                        if i >= len(args):
                            raise CmdError(f"{cmd}: option '{key}' requires an argument", 2)
                        val = args[i]
                    opts[k] = val
                else:
                    opts[k] = val if eq else True
            elif allow_unknown:
                opts[key] = val if eq else True
            else:
                raise CmdError(f"{cmd}: unrecognized option '{a}'\nTry '{cmd} --help' for more information.", 2)
        elif a.startswith("-") and len(a) > 1 and not (a[1:].isdigit() and "n" in withval):
            j = 1
            while j < len(a):
                c = a[j]
                if c in withval:
                    val = a[j + 1:]
                    if not val:
                        i += 1
                        if i >= len(args):
                            raise CmdError(f"{cmd}: option requires an argument -- '{c}'\nTry '{cmd} --help' for more information.", 2)
                        val = args[i]
                    opts[c] = val
                    break
                elif c in flags:
                    prev = opts.get(c, 0)
                    opts[c] = (prev if isinstance(prev, int) else 0) + 1
                elif allow_unknown:
                    opts[c] = True
                else:
                    raise CmdError(f"{cmd}: invalid option -- '{c}'\nTry '{cmd} --help' for more information.", 2)
                j += 1
        else:
            pos.append(a)
            if stop_at_positional:
                pos.extend(args[i + 1:])
                break
        i += 1
    return opts, pos


def human(n: float, si: bool = False) -> str:
    base = 1000.0 if si else 1024.0
    units = ["", "K", "M", "G", "T", "P"]
    for u in units:
        if abs(n) < base or u == units[-1]:
            if u == "":
                return f"{int(n)}"
            return f"{n:.1f}{u}" if n < 10 else f"{n:.0f}{u}"
        n /= base
    return str(n)


# =============================================================== lexer
class Word:
    """A shell word made of segments: (kind, text) where kind is
    'u' unquoted, 's' single quoted, 'd' double quoted."""
    __slots__ = ("segs",)

    def __init__(self):
        self.segs: list[tuple[str, str]] = []

    def add(self, kind, ch):
        if self.segs and self.segs[-1][0] == kind:
            self.segs[-1] = (kind, self.segs[-1][1] + ch)
        else:
            self.segs.append((kind, ch))

    def raw(self) -> str:
        return "".join(t for _, t in self.segs)

    def is_plain(self, s: str) -> bool:
        return len(self.segs) == 1 and self.segs[0][0] == "u" and self.segs[0][1] == s

    def __repr__(self):
        return f"W({self.segs})"


OPS = ["2>&1", "1>&2", ">&2", "&>>", "2>>", "&>", "2>", "1>>", "1>", ">>", "||", "&&", "|&", ";;", "|", ";", "&", ">", "<<<", "<", "\n"]


class ParseError(Exception):
    pass


def _scan_paren(s: str, i: int) -> int:
    """s[i] is just after '$(' - return index of the matching ')'."""
    depth = 1
    q = None
    while i < len(s):
        ch = s[i]
        if q:
            if ch == q:
                q = None
            elif ch == "\\" and q == '"':
                i += 1
        elif ch in "'\"":
            q = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ParseError("unexpected EOF while looking for matching `)'")


def tokenize(line: str) -> list:
    toks: list = []
    i = 0
    n = len(line)
    cur: Word | None = None

    def flush():
        nonlocal cur
        if cur is not None:
            toks.append(cur)
            cur = None

    while i < n:
        ch = line[i]
        if ch in " \t":
            flush()
            i += 1
            continue
        if ch == "#" and cur is None:
            while i < n and line[i] != "\n":
                i += 1
            continue
        op = None
        if not (ch.isdigit() and cur is not None):
            for o in OPS:
                if line.startswith(o, i):
                    if o[0].isdigit() and cur is not None:
                        continue
                    op = o
                    break
        if op:
            flush()
            toks.append(op)
            i += len(op)
            continue
        if cur is None:
            cur = Word()
        if ch == "\\":
            if i + 1 < n:
                if line[i + 1] == "\n":
                    i += 2
                    continue
                cur.add("s", line[i + 1])
                i += 2
            else:
                i += 1
            continue
        if ch == "'":
            j = line.find("'", i + 1)
            if j < 0:
                raise ParseError("unexpected EOF while looking for matching `''")
            cur.add("s", line[i + 1:j])
            if i + 1 == j:
                cur.segs.append(("s", ""))
            i = j + 1
            continue
        if ch == '"':
            j = i + 1
            buf = ""
            while j < n and line[j] != '"':
                if line[j] == "\\" and j + 1 < n and line[j + 1] in '"\\$`':
                    buf += "\\" + line[j + 1] if line[j + 1] == "$" else line[j + 1]
                    j += 2
                    continue
                if line.startswith("$(", j):
                    k = _scan_paren(line, j + 2)
                    buf += line[j:k + 1]
                    j = k + 1
                    continue
                buf += line[j]
                j += 1
            if j >= n:
                raise ParseError("unexpected EOF while looking for matching `\"'")
            cur.segs.append(("d", buf))
            i = j + 1
            continue
        if line.startswith("$((", i):
            k = line.find("))", i)
            if k < 0:
                raise ParseError("unexpected EOF while looking for matching `))'")
            cur.add("u", line[i:k + 2])
            i = k + 2
            continue
        if line.startswith("$(", i):
            k = _scan_paren(line, i + 2)
            cur.segs.append(("u", line[i:k + 1]))
            i = k + 1
            continue
        if ch == "`":
            j = line.find("`", i + 1)
            if j < 0:
                raise ParseError("unexpected EOF while looking for matching ``'")
            cur.segs.append(("u", "$(" + line[i + 1:j] + ")"))
            i = j + 1
            continue
        cur.add("u", ch)
        i += 1
    flush()
    return toks


# =============================================================== AST
class Simple:
    def __init__(self):
        self.words: list[Word] = []
        self.redirs: list[tuple[str, Word | None]] = []
        self.assigns: list[tuple[str, Word]] = []


class ForNode:
    def __init__(self, var, items, body):
        self.var, self.items, self.body = var, items, body
        self.redirs = []


class IfNode:
    def __init__(self, branches, else_body):
        self.branches, self.else_body = branches, else_body
        self.redirs = []


class WhileNode:
    def __init__(self, cond, body, until=False):
        self.cond, self.body, self.until = cond, body, until
        self.redirs = []


class Group:
    def __init__(self, body):
        self.body = body
        self.redirs = []


RESERVED_END = {"do", "done", "then", "else", "elif", "fi", "esac", "}"}
REDIR_OPS = {">", ">>", "<", "2>", "2>>", "&>", "&>>", "1>", "1>>", "<<<"}
ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


class Parser:
    def __init__(self, toks):
        self.t = toks
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def next(self):
        tok = self.peek()
        self.i += 1
        return tok

    def at_word(self, *words):
        tok = self.peek()
        return isinstance(tok, Word) and any(tok.is_plain(w) for w in words)

    def skip_newlines(self):
        while self.peek() in ("\n", ";"):
            self.i += 1

    def expect_word(self, w):
        self.skip_newlines()
        if not self.at_word(w):
            tok = self.peek()
            near = tok.raw() if isinstance(tok, Word) else (tok or "newline")
            raise ParseError(f"syntax error near unexpected token `{near}'")
        self.i += 1

    def parse_list(self, stop=()):
        """returns list of (andor, connector)"""
        items = []
        while True:
            self.skip_newlines()
            tok = self.peek()
            if tok is None:
                break
            if isinstance(tok, Word) and tok.segs and tok.segs[0][0] == "u" and len(tok.segs) == 1 \
                    and tok.segs[0][1] in stop:
                break
            if isinstance(tok, str) and tok not in ("\n", ";"):
                if tok in ("&&", "||", "|", "&"):
                    raise ParseError(f"syntax error near unexpected token `{tok}'")
            andor = self.parse_andor(stop)
            conn = ";"
            tok = self.peek()
            if tok in (";", "\n", "&"):
                conn = tok if tok == "&" else ";"
                self.i += 1
            items.append((andor, conn))
        return items

    def parse_andor(self, stop):
        parts = [(None, self.parse_pipeline(stop))]
        while self.peek() in ("&&", "||"):
            op = self.next()
            while self.peek() == "\n":
                self.i += 1
            parts.append((op, self.parse_pipeline(stop)))
        return parts

    def parse_pipeline(self, stop):
        negate = False
        if self.at_word("!"):
            negate = True
            self.i += 1
        cmds = [self.parse_command(stop)]
        while self.peek() in ("|", "|&"):
            self.i += 1
            while self.peek() == "\n":
                self.i += 1
            cmds.append(self.parse_command(stop))
        return (negate, cmds)

    def parse_command(self, stop):
        if self.at_word("for"):
            self.i += 1
            var = self.next()
            if not isinstance(var, Word):
                raise ParseError("syntax error near `for'")
            items = []
            if self.at_word("in"):
                self.i += 1
                while isinstance(self.peek(), Word) and not self.at_word("do"):
                    items.append(self.next())
            self.expect_word("do")
            body = self.parse_list(stop=("done",))
            self.expect_word("done")
            node = ForNode(var.raw(), items, body)
            self._redirs(node)
            return node
        if self.at_word("while", "until"):
            until = self.at_word("until")
            self.i += 1
            cond = self.parse_list(stop=("do",))
            self.expect_word("do")
            body = self.parse_list(stop=("done",))
            self.expect_word("done")
            node = WhileNode(cond, body, until)
            self._redirs(node)
            return node
        if self.at_word("if"):
            self.i += 1
            branches = []
            cond = self.parse_list(stop=("then",))
            self.expect_word("then")
            body = self.parse_list(stop=("elif", "else", "fi"))
            branches.append((cond, body))
            else_body = None
            while True:
                if self.at_word("elif"):
                    self.i += 1
                    c = self.parse_list(stop=("then",))
                    self.expect_word("then")
                    b = self.parse_list(stop=("elif", "else", "fi"))
                    branches.append((c, b))
                elif self.at_word("else"):
                    self.i += 1
                    else_body = self.parse_list(stop=("fi",))
                else:
                    break
            self.expect_word("fi")
            node = IfNode(branches, else_body)
            self._redirs(node)
            return node
        if self.at_word("{"):
            self.i += 1
            body = self.parse_list(stop=("}",))
            self.expect_word("}")
            node = Group(body)
            self._redirs(node)
            return node
        node = Simple()
        while True:
            tok = self.peek()
            if tok is None:
                break
            if isinstance(tok, str):
                if tok in REDIR_OPS:
                    self.i += 1
                    target = self.next()
                    if not isinstance(target, Word):
                        raise ParseError(f"syntax error near unexpected token `{target or 'newline'}'")
                    node.redirs.append((tok, target))
                    continue
                if tok in ("2>&1", ">&2", "1>&2"):
                    self.i += 1
                    node.redirs.append((tok, None))
                    continue
                break
            if not node.words and tok.segs and tok.segs[0][0] == "u" and ASSIGN_RE.match(tok.segs[0][1]):
                name, _, rest = tok.segs[0][1].partition("=")
                w = Word()
                if rest:
                    w.segs.append(("u", rest))
                w.segs.extend(tok.segs[1:])
                node.assigns.append((name, w))
                self.i += 1
                continue
            if not node.words and len(tok.segs) == 1 and tok.segs[0][0] == "u" and tok.segs[0][1] in RESERVED_END \
                    and tok.segs[0][1] in stop:
                break
            node.words.append(tok)
            self.i += 1
        if not node.words and not node.assigns and not node.redirs:
            tok = self.peek()
            near = tok.raw() if isinstance(tok, Word) else (tok if tok and tok != "\n" else "newline")
            raise ParseError(f"syntax error near unexpected token `{near}'")
        return node

    def _redirs(self, node):
        while isinstance(self.peek(), str) and (self.peek() in REDIR_OPS or self.peek() in ("2>&1",)):
            op = self.next()
            if op == "2>&1":
                node.redirs.append((op, None))
            else:
                node.redirs.append((op, self.next()))


def parse(line: str):
    toks = tokenize(line)
    p = Parser(toks)
    lst = p.parse_list()
    if p.peek() is not None:
        tok = p.peek()
        raise ParseError(f"syntax error near unexpected token `{tok.raw() if isinstance(tok, Word) else tok}'")
    return lst


# =============================================================== jobs
class Job:
    _ids = 0

    def __init__(self, gen, cmd, pid, state="Running"):
        self.gen = gen
        self.cmd = cmd
        self.pid = pid
        self.state = state
        self.wake = 0.0
        self.id = 0
        self.code = 0
        self.notified = False


# =============================================================== shell
class Shell:
    def __init__(self, tty: str = "pts/0", user: str = "shark"):
        self.sys = get_system()
        self.vfs = get_vfs()
        self.tty = tty
        self.user = user
        self.user_stack: list[dict] = []
        self.env: dict[str, str] = {}
        self.aliases: dict[str, str] = {}
        self.history: list[str] = []
        self.last_code = 0
        self.jobs: list[Job] = []
        self.sudo_until = 0.0
        self.positional: list[str] = []
        self.umask = 0o022
        self.cwd = self.home
        self.oldpwd = self.cwd
        self.pid = self.sys.spawn(user, "-bash", tty)
        self._init_env()
        self._load_rc()
        self._load_history()
        self.interactive = True
        self.script_depth = 0

    # ---------------------------------------------------------------- env
    @property
    def home(self) -> str:
        info = self.sys.users().get(self.user)
        return info["home"] if info else ("/root" if self.user == "root" else f"/home/{self.user}")

    @property
    def is_root(self) -> bool:
        return self.user == "root"

    def groups(self) -> list[str]:
        return self.sys.user_groups(self.user)

    def _init_env(self):
        root = self.is_root
        self.env.update({
            "HOME": self.home, "USER": self.user, "LOGNAME": self.user, "SHELL": "/usr/bin/bash",
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" if root else
                    "/usr/local/bin:/usr/bin:/bin:/usr/local/games:/usr/games:/home/shark/.local/bin",
            "PWD": self.cwd, "OLDPWD": self.oldpwd, "HOSTNAME": self.sys.hostname, "TERM": "xterm-256color",
            "COLORTERM": "truecolor", "LANG": "en_US.UTF-8", "EDITOR": "nano", "SHLVL": "1",
            "DISPLAY": ":0.0", "XDG_SESSION_TYPE": "x11", "DESKTOP_SESSION": "sharkwm",
            "XDG_CURRENT_DESKTOP": "SharkWM", "PS1": r"\u@\h:\w\$ ", "HISTSIZE": "1000",
            "MAIL": f"/var/mail/{self.user}", "SHARKOS_POWERED_BY": "Undoing",
        })

    def _load_rc(self, path=None):
        path = path or posixpath.join(self.home, ".bashrc")
        try:
            text = self.vfs.read_text(path)
        except VFSError:
            return
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("alias "):
                body = s[6:]
                name, _, val = body.partition("=")
                self.aliases[name.strip()] = val.strip().strip("'\"")
            elif s.startswith("export "):
                name, _, val = s[7:].partition("=")
                if name.strip() and val:
                    self.env[name.strip()] = val.strip().strip("'\"")

    def _hist_path(self):
        return posixpath.join(self.home, ".bash_history")

    def _load_history(self):
        try:
            self.history = [l for l in self.vfs.read_text(self._hist_path()).splitlines() if l.strip()][-1000:]
        except VFSError:
            self.history = []

    def save_history(self):
        try:
            self.vfs.write_text(self._hist_path(), "\n".join(self.history[-1000:]) + "\n")
        except VFSError:
            pass

    def display_path(self) -> str:
        h = self.home
        if self.cwd == h:
            return "~"
        if self.cwd.startswith(h.rstrip("/") + "/"):
            return "~" + self.cwd[len(h):]
        return self.cwd

    def prompt_parts(self):
        return (f"{self.user}@{self.sys.hostname}", self.display_path(), "#" if self.is_root else "$")

    # -------------------------------------------------------------- paths
    def abspath(self, p: str) -> str:
        return self.vfs.normpath(p, self.cwd, self.home)

    def need_read(self, cmd, vpath, shown=None):
        shown = shown or vpath
        if not self.vfs.can_traverse(vpath, self.user, self.groups()) or \
                not self.vfs.can(vpath, self.user, self.groups(), "r"):
            raise CmdError(f"{cmd}: {shown}: Permission denied" if cmd else f"{shown}: Permission denied")

    def need_write_file(self, cmd, vpath, shown=None):
        """file itself (if exists) writable, else parent dir writable"""
        shown = shown or vpath
        g = self.groups()
        if not self.vfs.can_traverse(vpath, self.user, g):
            raise CmdError(f"{cmd}: {shown}: Permission denied")
        if self.vfs.exists(vpath):
            if not self.vfs.can(vpath, self.user, g, "w"):
                raise CmdError(f"{cmd}: {shown}: Permission denied")
        else:
            parent = posixpath.dirname(vpath)
            if not self.vfs.exists(parent):
                raise CmdError(f"{cmd}: {shown}: No such file or directory")
            if not self.vfs.can_create_in(parent, self.user, g):
                raise CmdError(f"{cmd}: {shown}: Permission denied")

    def need_parent_write(self, cmd, vpath, shown=None, verb="cannot remove"):
        shown = shown or vpath
        parent = posixpath.dirname(vpath)
        if not self.vfs.can_create_in(parent, self.user, self.groups()):
            raise CmdError(f"{cmd}: {verb} '{shown}': Permission denied")

    def apply_umask(self, vpath: str, isdir: bool):
        if self.umask != 0o022:
            base = 0o777 if isdir else 0o666
            self.vfs.set_mode(vpath, base & ~self.umask)
        if self.user not in ("shark",) and not vpath.startswith("/home/" + self.user):
            o, g = self.vfs.get_owner(vpath)
            if o != self.user:
                self.vfs.set_owner(vpath, self.user, self.user if self.user != "root" else "root")

    # ---------------------------------------------------------- expansion
    def expand_vars(self, s: str, in_dquote: bool = False) -> str:
        out = []
        i = 0
        n = len(s)
        while i < n:
            ch = s[i]
            if ch == "\\" and in_dquote and i + 1 < n and s[i + 1] == "$":
                out.append("$")
                i += 2
                continue
            if ch == "$" and i + 1 < n:
                if s.startswith("$((", i):
                    k = s.find("))", i)
                    if k > 0:
                        out.append(str(self.arith(s[i + 3:k])))
                        i = k + 2
                        continue
                if s.startswith("$(", i):
                    try:
                        k = _scan_paren(s, i + 2)
                    except ParseError:
                        out.append(s[i:])
                        break
                    sub = s[i + 2:k]
                    res = self.capture(sub)
                    out.append(res.rstrip("\n"))
                    i = k + 1
                    continue
                nx = s[i + 1]
                if nx == "{":
                    k = s.find("}", i)
                    if k > 0:
                        inner = s[i + 2:k]
                        out.append(self._brace_var(inner))
                        i = k + 1
                        continue
                if nx == "?":
                    out.append(str(self.last_code)); i += 2; continue
                if nx == "$":
                    out.append(str(self.pid)); i += 2; continue
                if nx == "#":
                    out.append(str(len(self.positional))); i += 2; continue
                if nx in "@*":
                    out.append(" ".join(self.positional)); i += 2; continue
                if nx == "!":
                    out.append(str(self.jobs[-1].pid if self.jobs else "")); i += 2; continue
                if nx.isdigit():
                    idx = int(nx)
                    out.append("bash" if idx == 0 else (self.positional[idx - 1] if idx - 1 < len(self.positional) else ""))
                    i += 2
                    continue
                m = re.match(r"[A-Za-z_][A-Za-z0-9_]*", s[i + 1:])
                if m:
                    out.append(self.getvar(m.group(0)))
                    i += 1 + len(m.group(0))
                    continue
            out.append(ch)
            i += 1
        return "".join(out)

    def getvar(self, name: str) -> str:
        if name == "PWD":
            return self.cwd
        if name == "RANDOM":
            import random
            return str(random.randint(0, 32767))
        if name == "UID":
            return str(self.sys.users().get(self.user, {}).get("uid", 0))
        if name == "SECONDS":
            return str(int(time.time() - self.sys.boot_time))
        if name == "HOSTNAME":
            return self.sys.hostname
        return self.env.get(name, "")

    def _brace_var(self, inner: str) -> str:
        if inner.startswith("#"):
            return str(len(self.getvar(inner[1:])))
        for op in (":-", ":=", ":+", "-"):
            if op in inner:
                name, _, default = inner.partition(op)
                val = self.getvar(name) if not name.isdigit() else (
                    self.positional[int(name) - 1] if 0 < int(name) <= len(self.positional) else "")
                if op == ":+":
                    return self.expand_vars(default) if val else ""
                if not val:
                    if op == ":=":
                        self.env[name] = default
                    return self.expand_vars(default)
                return val
        if inner.isdigit():
            idx = int(inner)
            return self.positional[idx - 1] if 0 < idx <= len(self.positional) else ""
        return self.getvar(inner)

    def arith(self, expr: str) -> int:
        expr = self.expand_vars(expr)
        expr = re.sub(r"[A-Za-z_][A-Za-z0-9_]*", lambda m: self.getvar(m.group(0)) or "0", expr)
        if not re.fullmatch(r"[0-9+\-*/%()<>=!&|^~ \t]*", expr):
            raise CmdError(f"bash: {expr}: syntax error: operand expected", 1)
        expr = expr.replace("/", "//").replace("////", "//").replace("&&", " and ").replace("||", " or ")
        expr = re.sub(r"!(?!=)", " not ", expr)
        try:
            return int(eval(expr, {"__builtins__": {}}, {}))
        except ZeroDivisionError:
            raise CmdError("bash: division by 0 (error token is \"0\")", 1)
        except Exception:
            raise CmdError(f"bash: {expr.strip()}: syntax error in expression", 1)

    def expand_word(self, w: Word, glob: bool = True) -> list[str]:
        text = ""
        globbable = False
        has_quotes = False
        first = True
        for kind, seg in w.segs:
            if kind == "s":
                text += seg.replace("*", "\0S").replace("?", "\0Q").replace("[", "\0B")
                has_quotes = True
            elif kind == "d":
                val = self.expand_vars(seg, in_dquote=True)
                text += val.replace("*", "\0S").replace("?", "\0Q").replace("[", "\0B")
                has_quotes = True
            else:
                s = seg
                if first and (s == "~" or s.startswith("~/")):
                    s = self.home + s[1:]
                elif first and re.match(r"^~[a-z_][a-z0-9_-]*(/|$)", s):
                    uname = re.match(r"^~([a-z_][a-z0-9_-]*)", s).group(1)
                    info = self.sys.users().get(uname)
                    if info:
                        s = info["home"] + s[1 + len(uname):]
                if any(c in s for c in "*?["):
                    globbable = True
                text += self.expand_vars(s)
            first = False
        if globbable and glob:
            pattern = text.replace("\0S", "[*]").replace("\0Q", "[?]").replace("\0B", "[[]")
            matches = self.vfs.glob(pattern, self.cwd, self.home)
            if matches:
                return matches
        final = text.replace("\0S", "*").replace("\0Q", "?").replace("\0B", "[")
        if final == "" and not has_quotes:
            return []
        # brace expansion for {a,b,c} and {1..5}
        if not has_quotes and "{" in final and "}" in final:
            return self.brace_expand(final)
        return [final]

    def brace_expand(self, s: str) -> list[str]:
        m = re.search(r"\{([^{}]*)\}", s)
        if not m:
            return [s]
        inner = m.group(1)
        pre, post = s[:m.start()], s[m.end():]
        r = re.fullmatch(r"(-?\d+)\.\.(-?\d+)", inner)
        if r:
            a, b = int(r.group(1)), int(r.group(2))
            step = 1 if b >= a else -1
            items = [str(x) for x in range(a, b + step, step)]
        elif re.fullmatch(r"[a-zA-Z]\.\.[a-zA-Z]", inner):
            a, b = ord(inner[0]), ord(inner[-1])
            step = 1 if b >= a else -1
            items = [chr(x) for x in range(a, b + step, step)]
        elif "," in inner:
            items = inner.split(",")
        else:
            return [s]
        res = []
        for it in items:
            res.extend(self.brace_expand(pre + it + post))
        return res

    def expand_words(self, words: list[Word]) -> list[str]:
        out = []
        for w in words:
            out.extend(self.expand_word(w))
        return out

    # --------------------------------------------------------- capture
    def capture(self, line: str, stdin: str | None = None) -> str:
        """Run a line synchronously (used for $(...)) and return its stdout."""
        buf: list[str] = []
        try:
            lst = parse(line)
        except ParseError as e:
            return ""
        gen = self.exec_list(lst, stdin, buf)
        steps = 0
        resp = None
        try:
            while steps < 20000:
                item = gen.send(resp)
                resp = None
                steps += 1
                if isinstance(item, Prompt):
                    resp = ""
        except StopIteration:
            pass
        except Exception:
            pass
        finally:
            gen.close()
        return strip_ansi("".join(buf))

    # ------------------------------------------------------------- run
    def history_expand(self, line: str) -> tuple[str, bool]:
        if "!" not in line or line.strip().startswith("'"):
            return line, False
        changed = False

        def rep(m):
            nonlocal changed
            tok = m.group(0)
            if tok == "!!":
                if not self.history:
                    raise CmdError("bash: !!: event not found")
                changed = True
                return self.history[-1]
            body = tok[1:]
            if body.lstrip("-").isdigit():
                n = int(body)
                idx = n - 1 if n > 0 else len(self.history) + n
                if 0 <= idx < len(self.history):
                    changed = True
                    return self.history[idx]
                raise CmdError(f"bash: {tok}: event not found")
            for h in reversed(self.history):
                if h.startswith(body):
                    changed = True
                    return h
            raise CmdError(f"bash: {tok}: event not found")
        new = re.sub(r"!!|!-?\d+|![A-Za-z][\w.-]*", rep, line)
        return new, changed

    def run(self, line: str, record: bool = True):
        """Entry point used by the terminal.  Returns a generator."""
        return self._run(line, record)

    def _run(self, line, record):
        if not line.strip():
            return 0
        try:
            line, changed = self.history_expand(line)
        except CmdError as e:
            yield Err(e.msg + "\n")
            self.last_code = 1
            return 1
        if changed:
            yield line + "\n"
        if record and not line.startswith(" "):
            if not self.history or self.history[-1] != line:
                self.history.append(line)
                self.save_history()
        try:
            lst = parse(line)
        except ParseError as e:
            yield Err(f"bash: {e}\n")
            self.last_code = 2
            return 2
        code = yield from self.exec_list(lst, None, None)
        self.last_code = code
        return code

    # ---------------------------------------------------------- executor
    def exec_list(self, lst, stdin, out_buf):
        code = 0
        for andor, conn in lst:
            if conn == "&":
                gen = self.exec_andor(andor, None, None)
                cmdtxt = self._describe(andor)
                yield Action("bg", {"gen": gen, "cmd": cmdtxt})
                code = 0
                continue
            code = yield from self.exec_andor(andor, stdin, out_buf)
            self.last_code = code
        return code

    def _describe(self, andor) -> str:
        parts = []
        for op, (neg, cmds) in andor:
            if op:
                parts.append(op)
            seg = []
            for c in cmds:
                if isinstance(c, Simple):
                    seg.append(" ".join(w.raw() for w in c.words))
                else:
                    seg.append(type(c).__name__.replace("Node", "").lower() + " ...")
            parts.append(" | ".join(seg))
        return " ".join(parts)

    def exec_andor(self, andor, stdin, out_buf):
        code = 0
        for op, pipeline in andor:
            if op == "&&" and code != 0:
                continue
            if op == "||" and code == 0:
                continue
            code = yield from self.exec_pipeline(pipeline, stdin, out_buf)
            self.last_code = code
        return code

    def exec_pipeline(self, pipeline, stdin, out_buf):
        negate, cmds = pipeline
        data = stdin
        code = 0
        for idx, node in enumerate(cmds):
            last = idx == len(cmds) - 1
            if last:
                code = yield from self.exec_node(node, data, out_buf, piped_out=False)
            else:
                buf: list[str] = []
                code = yield from self.exec_node(node, data, buf, piped_out=True)
                data = strip_ansi("".join(buf))
        if negate:
            code = 0 if code else 1
        return code

    def exec_node(self, node, stdin, out_buf, piped_out):
        if isinstance(node, Simple):
            return (yield from self.exec_simple(node, stdin, out_buf, piped_out))
        # compound: apply redirections around the body
        redir_out, err_mode, stdin = self._prepare_redirs(node.redirs, stdin, "bash")
        buf = [] if redir_out else out_buf
        try:
            if isinstance(node, ForNode):
                code = yield from self._exec_for(node, stdin, buf)
            elif isinstance(node, IfNode):
                code = yield from self._exec_if(node, stdin, buf)
            elif isinstance(node, WhileNode):
                code = yield from self._exec_while(node, stdin, buf)
            else:
                code = yield from self.exec_list(node.body, stdin, buf)
        finally:
            if redir_out:
                self._write_redir(redir_out, "".join(buf))
        return code

    def _exec_for(self, node, stdin, out_buf):
        items = self.expand_words(node.items) if node.items else list(self.positional)
        code = 0
        for it in items:
            self.env[node.var] = it
            try:
                code = yield from self.exec_list(node.body, stdin, out_buf)
            except _Break:
                break
            except _Continue:
                continue
            yield 0
        return code

    def _exec_if(self, node, stdin, out_buf):
        for cond, body in node.branches:
            c = yield from self.exec_list(cond, stdin, None if out_buf is None else out_buf)
            if c == 0:
                return (yield from self.exec_list(body, stdin, out_buf))
        if node.else_body is not None:
            return (yield from self.exec_list(node.else_body, stdin, out_buf))
        return 0

    def _exec_while(self, node, stdin, out_buf):
        code = 0
        guard = 0
        while True:
            c = yield from self.exec_list(node.cond, stdin, out_buf)
            ok = (c == 0) != node.until
            if not ok:
                break
            try:
                code = yield from self.exec_list(node.body, stdin, out_buf)
            except _Break:
                break
            except _Continue:
                pass
            guard += 1
            yield 0 if guard % 50 else 1
        return code

    # redirections ------------------------------------------------------
    def _prepare_redirs(self, redirs, stdin, cmdname):
        redir_out = None   # (path, append)
        err_mode = None    # None | 'null' | 'stdout' | ('file', path, append)
        for op, target in redirs:
            if op in ("2>&1",):
                err_mode = "stdout"
                continue
            if op in (">&2", "1>&2"):
                redir_out = ("&2", False)
                continue
            words = self.expand_word(target)
            if len(words) != 1:
                raise CmdError(f"bash: {target.raw()}: ambiguous redirect")
            t = words[0]
            if op == "<<<":
                stdin = t + "\n"
                continue
            path = self.abspath(t)
            if op == "<":
                if not self.vfs.exists(path):
                    raise CmdError(f"bash: {t}: No such file or directory")
                self.need_read("bash", path, t)
                stdin = self.vfs.read_text(path)
            elif op in (">", ">>", "1>", "1>>"):
                if path != "/dev/null":
                    self.need_write_file("bash", path, t)
                    if self.vfs.isdir(path):
                        raise CmdError(f"bash: {t}: Is a directory")
                    if op in (">", "1>"):
                        self.vfs.write_text(path, "")
                        self.apply_umask(path, False)
                redir_out = (path, op.endswith(">>"))
            elif op in ("2>", "2>>"):
                if path == "/dev/null":
                    err_mode = "null"
                else:
                    self.need_write_file("bash", path, t)
                    if op == "2>":
                        self.vfs.write_text(path, "")
                    err_mode = ("file", path, True)
            elif op in ("&>", "&>>"):
                if path == "/dev/null":
                    redir_out = ("/dev/null", False)
                    err_mode = "null"
                else:
                    self.need_write_file("bash", path, t)
                    if op == "&>":
                        self.vfs.write_text(path, "")
                    redir_out = (path, True)
                    err_mode = "stdout"
        return redir_out, err_mode, stdin

    def _write_redir(self, redir_out, text):
        path, append = redir_out
        if path in ("/dev/null", "&2"):
            return
        try:
            self.vfs.write_text(path, strip_ansi(text), append=True)
        except VFSError:
            pass

    # simple command ----------------------------------------------------
    def exec_simple(self, node: Simple, stdin, out_buf, piped_out):
        try:
            argv = self.expand_words(node.words)
            assigns = [(n, " ".join(self.expand_word(w, glob=False)) if w.segs else "") for n, w in node.assigns]
            redir_out, err_mode, stdin = self._prepare_redirs(node.redirs, stdin, argv[0] if argv else "bash")
        except CmdError as e:
            yield Err(e.msg + "\n")
            return e.code
        except VFSError as e:
            yield Err(f"bash: {e}\n")
            return 1
        if not argv:
            for n, v in assigns:
                self.env[n] = v
            return 0
        # alias expansion (only first word, avoid recursion)
        seen = set()
        while argv and argv[0] in self.aliases and argv[0] not in seen:
            seen.add(argv[0])
            try:
                extra = [w for w in self.expand_words(tokenize(self.aliases[argv[0]])) if isinstance(w, str)]
            except ParseError:
                break
            argv = extra + argv[1:]
        saved_env = None
        if assigns:
            saved_env = dict(self.env)
            for n, v in assigns:
                self.env[n] = v

        capture = []
        target_buf = capture if redir_out and redir_out[0] != "&2" else out_buf
        to_err = bool(redir_out and redir_out[0] == "&2")
        gen = self.dispatch(argv, stdin, piped_out or bool(redir_out) or out_buf is not None)
        code = 0
        resp = None
        try:
            item = gen.send(None)
            while True:
                resp = None
                if isinstance(item, Err) or (to_err and isinstance(item, str)):
                    if err_mode == "null":
                        pass
                    elif err_mode == "stdout":
                        if target_buf is not None:
                            target_buf.append(str(item))
                        else:
                            resp = yield str(item)
                    elif isinstance(err_mode, tuple):
                        try:
                            self.vfs.write_text(err_mode[1], strip_ansi(str(item)), append=True)
                        except VFSError:
                            pass
                    else:
                        resp = yield Err(item)
                elif isinstance(item, str):
                    if target_buf is not None:
                        target_buf.append(item)
                    else:
                        resp = yield item
                else:
                    resp = yield item
                item = gen.send(resp)
        except StopIteration as e:
            code = e.value if isinstance(e.value, int) else 0
        finally:
            gen.close()
            if redir_out and redir_out[0] != "&2":
                self._write_redir(redir_out, "".join(capture))
            if saved_env is not None:
                for n, _ in assigns:
                    if n in saved_env:
                        self.env[n] = saved_env[n]
                    else:
                        self.env.pop(n, None)
        return code

    def dispatch(self, argv: list[str], stdin, piped: bool):
        """Run one command; always a generator returning an int code."""
        name = argv[0]
        args = argv[1:]
        try:
            # path-style execution: ./script.sh  /home/shark/scripts/x.sh
            if "/" in name:
                return (yield from self._exec_path(name, args, stdin))
            fn = COMMANDS.get(name)
            if fn is None:
                yield Err(self.not_found(name))
                return 127
            if not self.sys.command_available(name) and name not in BUILTINS:
                yield Err(self.not_found(name))
                return 127
            if args[:1] == ["--help"] and name not in NO_GENERIC_HELP:
                from .docs import help_text
                h = help_text(name)
                if h:
                    yield h
                    return 0
            if args[:1] == ["--version"] and name not in NO_GENERIC_HELP:
                from .docs import version_text
                yield version_text(name)
                return 0
            ctx = Ctx(self, name, stdin, piped)
            r = fn(ctx, args)
            if inspect.isgenerator(r):
                code = yield from r
                return code if isinstance(code, int) else 0
            if isinstance(r, str):
                if r:
                    yield r
                return 0
            if isinstance(r, int):
                return r
            return 0
        except CmdError as e:
            if e.msg:
                yield Err(e.msg if e.msg.endswith("\n") else e.msg + "\n")
            return e.code
        except VFSError as e:
            yield Err(f"{name}: {e}\n")
            return 1
        except (_Break, _Continue, ExitScript, GeneratorExit):
            raise
        except RecursionError:
            yield Err(f"{name}: maximum recursion depth exceeded\n")
            return 1
        except Exception as e:  # never crash the GUI
            yield Err(f"{name}: {type(e).__name__}: {e}\n")
            return 1

    def not_found(self, name: str) -> str:
        pkg = CMD_PACKAGE.get(name)
        if pkg and pkg not in self.sys.installed:
            return (f"Command '{name}' not found, but can be installed with:\n"
                    f"sudo apt install {pkg}\n")
        # suggest close commands
        import difflib
        close = difflib.get_close_matches(name, list(COMMANDS.keys()), n=1, cutoff=0.8)
        if close and close[0] != name:
            return f"bash: {name}: command not found\n{C.GRAY}  did you mean '{close[0]}'?{C.R}\n"
        return f"bash: {name}: command not found\n"

    def _pkg_of(self, cmd):
        return CMD_PACKAGE.get(cmd, "coreutils")

    def _exec_path(self, name, args, stdin):
        path = self.abspath(name)
        if not self.vfs.exists(path):
            yield Err(f"bash: {name}: No such file or directory\n")
            return 127
        if self.vfs.isdir(path):
            yield Err(f"bash: {name}: Is a directory\n")
            return 126
        if not self.vfs.can(path, self.user, self.groups(), "x"):
            yield Err(f"bash: {name}: Permission denied\n")
            return 126
        base = posixpath.basename(path)
        if path.startswith(("/usr/bin/", "/usr/sbin/", "/bin/", "/sbin/", "/usr/local/bin/")) and base in COMMANDS:
            return (yield from self.dispatch([base] + args, stdin, False))
        try:
            head = self.vfs.read_text(path)[:200]
        except VFSError:
            head = ""
        if head.startswith("#!") and "python" in head.split("\n", 1)[0] or path.endswith(".py"):
            return (yield from self.dispatch(["python3", path] + args, stdin, False))
        if head.startswith("\x7fELF"):
            yield Err(f"bash: {name}: cannot execute binary file: Exec format error\n")
            return 126
        return (yield from self.run_script(path, args, subshell=True))

    def run_script(self, path, args, subshell=True, stdin=None):
        try:
            text = self.vfs.read_text(path)
        except VFSError as e:
            yield Err(f"bash: {path}: {e}\n")
            return 1
        if self.script_depth > 20:
            yield Err("bash: maximum script nesting level exceeded\n")
            return 1
        saved = (dict(self.env), self.cwd, list(self.positional), dict(self.aliases)) if subshell else None
        self.positional = list(args)
        self.script_depth += 1
        code = 0
        try:
            lst = parse(text)
            code = yield from self.exec_list(lst, stdin, None)
        except ParseError as e:
            yield Err(f"{path}: {e}\n")
            code = 2
        except ExitScript as e:
            code = e.code
        except _Return as e:
            code = e.code
        finally:
            self.script_depth -= 1
            if saved:
                self.env, self.cwd, self.positional, self.aliases = saved
            else:
                self.positional = []
        return code

    # ---------------------------------------------------------- completion
    def complete(self, text: str) -> tuple[str, list[str]]:
        """Given the text before the cursor, return (completed_text, candidates)."""
        m = re.search(r"(\S*)$", text)
        word = m.group(1) if m else ""
        before = text[:len(text) - len(word)]
        first = before.strip() == "" or before.rstrip().endswith(("|", "&&", ";", "||", "sudo"))
        cands: list[str] = []
        if first and "/" not in word:
            pool = set(COMMANDS) | set(self.aliases)
            cands = sorted(c for c in pool if c.startswith(word) and self.sys.command_available(c))
            cands = [c + " " for c in cands]
        else:
            if before.strip().split()[:1] in (["apt"], ["apt-get"]) and len(before.split()) >= 2 and \
                    before.split()[1] in ("install", "remove", "purge", "show"):
                cands = sorted(p + " " for p in REPO if p.startswith(word))
            elif before.strip() in ("systemctl start", "systemctl stop", "systemctl status", "systemctl restart",
                                    "systemctl enable", "systemctl disable", "service"):
                cands = sorted(s + " " for s in self.sys.services if s.startswith(word))
            elif before.strip() in ("man", "which", "whereis", "type", "sudo", "help"):
                cands = sorted(c + " " for c in COMMANDS if c.startswith(word))
            else:
                d, _, partial = word.rpartition("/")
                if word.startswith("/") and not d:
                    d = "/"
                base = self.abspath(d if d else ".")
                try:
                    names = self.vfs.listdir(base)
                except VFSError:
                    names = []
                for nm in names:
                    if nm.startswith(partial) and (partial.startswith(".") or not nm.startswith(".")):
                        prefix = (d + "/" if d and d != "/" else ("/" if d == "/" else ""))
                        full = prefix + nm
                        if self.vfs.isdir(posixpath.join(base, nm)):
                            cands.append(full + "/")
                        else:
                            cands.append(full + " ")
        if not cands:
            return text, []
        if len(cands) == 1:
            return before + cands[0], cands
        common = cands[0]
        for c in cands[1:]:
            while not c.startswith(common):
                common = common[:-1]
        return before + common.rstrip(" ") if len(common) > len(word) else text, cands


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


class _Return(Exception):
    def __init__(self, code=0):
        self.code = code


NO_GENERIC_HELP = {"nmap", "sqlmap", "gobuster", "ffuf", "hydra", "nikto", "git", "apt", "apt-get", "python3",
                   "python", "echo", "printf", "curl", "wget", "openssl", "msfconsole", "searchsploit", "dirb",
                   "whatweb", "tcpdump", "john", "hashcat", "msfvenom", "test", "[", "bash", "sh", "sudo",
                   "ssh", "tshark", "aircrack-ng", "nc", "netcat", "neofetch", "docker", "true", "false"}


class Ctx:
    """Execution context passed to every command implementation."""
    __slots__ = ("sh", "name", "stdin", "piped", "vfs", "sys")

    def __init__(self, sh: Shell, name, stdin, piped):
        self.sh = sh
        self.name = name
        self.stdin = stdin
        self.piped = piped
        self.vfs = sh.vfs
        self.sys = sh.sys

    def err(self, msg: str, code: int = 1):
        raise CmdError(f"{self.name}: {msg}", code)

    def abspath(self, p):
        return self.sh.abspath(p)

    def read_input(self, files: list[str]):
        """Generator helper semantics are awkward, so this returns
        (list_of_(name, text), errors) - used by cat-like commands."""
        res = []
        errs = []
        if not files or files == ["-"]:
            return [("-", self.stdin or "")], errs
        for f in files:
            if f == "-":
                res.append(("-", self.stdin or ""))
                continue
            p = self.abspath(f)
            if not self.vfs.exists(p):
                errs.append(f"{self.name}: {f}: No such file or directory\n")
                continue
            if self.vfs.isdir(p):
                errs.append(f"{self.name}: {f}: Is a directory\n")
                continue
            if not self.sh.vfs.can_traverse(p, self.sh.user, self.sh.groups()) or \
                    not self.vfs.can(p, self.sh.user, self.sh.groups(), "r"):
                errs.append(f"{self.name}: {f}: Permission denied\n")
                continue
            res.append((f, self.vfs.read_text(p)))
        return res, errs


def load_all_commands():
    """Import every command module so they register themselves."""
    from .commands import (builtins, files, text, sysinfo, network, packages, security,  # noqa: F401
                           gitcmd, archive, fun, pycmd)
    return COMMANDS
