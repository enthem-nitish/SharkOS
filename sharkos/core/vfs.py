"""
Virtual filesystem for SharkOS.

Every virtual path ("/home/shark/notes.txt") maps to a real file inside the
sandbox directory ``sharkfs/``.  Nothing outside that directory can ever be
touched: every path is normalised and verified to stay inside the sandbox.

Unix metadata (mode / owner / group) cannot be stored on NTFS, so it is kept
in ``sharkfs/.sharkmeta.json`` as overrides on top of sensible defaults.
"""
from __future__ import annotations

import fnmatch
import json
import os
import platform
import posixpath
import shutil
import stat as pystat
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
FS_ROOT = PROJECT_ROOT / "sharkfs"

META_FILE = ".sharkmeta.json"

# /bin -> /usr/bin style symlinks found on every modern distro
ALIASES = {"bin": "usr/bin", "sbin": "usr/sbin", "lib": "usr/lib", "lib64": "usr/lib64"}

VIRTUAL_DEV = ["null", "zero", "random", "urandom", "tty", "sda", "sda1", "sda2",
               "sda5", "loop0", "nvme0n1", "console", "stdin", "stdout", "stderr"]
VIRTUAL_PROC = ["cpuinfo", "meminfo", "version", "uptime", "loadavg", "mounts",
                "partitions", "filesystems", "swaps", "cmdline", "stat"]


class VFSError(Exception):
    """Raised with a Linux style error message, e.g. 'No such file or directory'."""


ENOENT = "No such file or directory"
EISDIR = "Is a directory"
ENOTDIR = "Not a directory"
EACCES = "Permission denied"
EEXIST = "File exists"
ENOTEMPTY = "Directory not empty"


class VFS:
    def __init__(self, root: Path = FS_ROOT):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._meta_path = self.root / META_FILE
        self.meta: dict[str, dict] = {}
        self._load_meta()
        self.users_home = {"root": "/root"}

    # ------------------------------------------------------------------ meta
    def _load_meta(self):
        try:
            self.meta = json.loads(self._meta_path.read_text(encoding="utf-8"))
        except Exception:
            self.meta = {}

    def save_meta(self):
        with self._lock:
            try:
                self._meta_path.write_text(json.dumps(self.meta, indent=1), encoding="utf-8")
            except OSError:
                pass

    # ----------------------------------------------------------------- paths
    @staticmethod
    def normpath(path: str, cwd: str = "/", home: str = "/root") -> str:
        """Return an absolute, normalised virtual path."""
        if path is None or path == "":
            return cwd
        if path == "~" or path.startswith("~/"):
            path = home + path[1:]
        if not path.startswith("/"):
            path = posixpath.join(cwd, path)
        p = posixpath.normpath(path)
        if p.startswith("//"):
            p = "/" + p.lstrip("/")
        return p

    def real(self, vpath: str) -> Path:
        vpath = posixpath.normpath("/" + vpath.lstrip("/"))
        parts = [x for x in vpath.split("/") if x]
        if parts and parts[0] in ALIASES:
            parts = ALIASES[parts[0]].split("/") + parts[1:]
        if any(p == ".." for p in parts):
            raise VFSError(EACCES)
        real = self.root.joinpath(*parts) if parts else self.root
        # final guard: never escape the sandbox
        try:
            rp = Path(os.path.abspath(real))
            rp.relative_to(self.root)
        except ValueError:
            raise VFSError(EACCES)
        if rp.name == META_FILE:
            raise VFSError(EACCES)
        return rp

    def to_virtual(self, real: Path | str) -> str:
        rel = Path(os.path.abspath(real)).relative_to(self.root)
        s = "/" + rel.as_posix()
        return "/" if s in ("/.", "/") else s

    @staticmethod
    def is_virtual_special(vpath: str) -> bool:
        return vpath.startswith("/dev/") or vpath.startswith("/proc/") or vpath in ("/dev", "/proc")

    # ------------------------------------------------------------ predicates
    def exists(self, vpath: str) -> bool:
        if vpath in ("/dev", "/proc"):
            return True
        if vpath.startswith("/dev/"):
            return vpath[5:] in VIRTUAL_DEV
        if vpath.startswith("/proc/"):
            return vpath[6:] in VIRTUAL_PROC
        try:
            return self.real(vpath).exists()
        except VFSError:
            return False

    def isdir(self, vpath: str) -> bool:
        if vpath in ("/dev", "/proc", "/"):
            return True
        if self.is_virtual_special(vpath):
            return False
        try:
            return self.real(vpath).is_dir()
        except VFSError:
            return False

    def isfile(self, vpath: str) -> bool:
        if self.is_virtual_special(vpath):
            return self.exists(vpath) and vpath not in ("/dev", "/proc")
        try:
            return self.real(vpath).is_file()
        except VFSError:
            return False

    def islink(self, vpath: str) -> bool:
        parts = [x for x in vpath.split("/") if x]
        return len(parts) == 1 and parts[0] in ALIASES

    # ---------------------------------------------------------------- owners
    def default_owner(self, vpath: str) -> tuple[str, str]:
        parts = [x for x in vpath.split("/") if x]
        if len(parts) >= 2 and parts[0] == "home":
            return parts[1], parts[1]
        if vpath == "/etc/shadow":
            return "root", "shadow"
        return "root", "root"

    def default_mode(self, vpath: str, isdir: bool) -> int:
        if vpath == "/tmp":
            return 0o1777
        if vpath == "/root":
            return 0o700
        if vpath == "/etc/shadow":
            return 0o640
        if isdir:
            return 0o755
        if vpath.startswith(("/usr/bin/", "/usr/sbin/", "/bin/", "/sbin/")):
            return 0o755
        if vpath.endswith(".sh") and "/home/" in vpath and "/scripts/" in vpath:
            return 0o755
        return 0o644

    def get_mode(self, vpath: str) -> int:
        m = self.meta.get(vpath, {}).get("mode")
        if m is not None:
            return int(m)
        return self.default_mode(vpath, self.isdir(vpath))

    def get_owner(self, vpath: str) -> tuple[str, str]:
        d = self.meta.get(vpath, {})
        o, g = self.default_owner(vpath)
        return d.get("owner", o), d.get("group", g)

    def set_mode(self, vpath: str, mode: int):
        with self._lock:
            self.meta.setdefault(vpath, {})["mode"] = int(mode)
            self.save_meta()

    def set_owner(self, vpath: str, owner: str | None = None, group: str | None = None):
        with self._lock:
            d = self.meta.setdefault(vpath, {})
            if owner:
                d["owner"] = owner
            if group:
                d["group"] = group
            self.save_meta()

    def _move_meta(self, src: str, dst: str):
        with self._lock:
            changed = False
            for k in list(self.meta.keys()):
                if k == src or k.startswith(src.rstrip("/") + "/"):
                    self.meta[dst + k[len(src):]] = self.meta.pop(k)
                    changed = True
            if changed:
                self.save_meta()

    def _drop_meta(self, vpath: str):
        with self._lock:
            changed = False
            for k in list(self.meta.keys()):
                if k == vpath or k.startswith(vpath.rstrip("/") + "/"):
                    self.meta.pop(k, None)
                    changed = True
            if changed:
                self.save_meta()

    # ----------------------------------------------------------- permissions
    def can(self, vpath: str, user: str, groups: list[str] | None, want: str) -> bool:
        """want in 'r', 'w', 'x'.  Root may do anything."""
        if user == "root":
            return True
        if vpath.startswith("/proc/") or vpath in ("/dev", "/proc"):
            return want != "w"
        if vpath.startswith("/dev/"):
            return vpath in ("/dev/null", "/dev/zero", "/dev/random", "/dev/urandom", "/dev/tty",
                             "/dev/stdout", "/dev/stderr", "/dev/stdin")
        if not self.exists(vpath):
            return True
        mode = self.get_mode(vpath)
        owner, group = self.get_owner(vpath)
        bit = {"r": 4, "w": 2, "x": 1}[want]
        if owner == user:
            return bool((mode >> 6) & bit)
        if group in (groups or []) or group == user:
            return bool((mode >> 3) & bit)
        return bool(mode & bit)

    def can_create_in(self, parent: str, user: str, groups=None) -> bool:
        return self.can(parent, user, groups, "w") and self.can(parent, user, groups, "x")

    def can_traverse(self, vpath: str, user: str, groups=None) -> bool:
        """Every ancestor directory must be executable (searchable) by the user."""
        if user == "root":
            return True
        cur = "/"
        for part in [x for x in vpath.split("/") if x][:-1]:
            cur = posixpath.join(cur, part)
            if self.isdir(cur) and not self.can(cur, user, groups, "x"):
                return False
        return True

    # ------------------------------------------------------------- listing
    def listdir(self, vpath: str) -> list[str]:
        if vpath == "/dev":
            return sorted(VIRTUAL_DEV)
        if vpath == "/proc":
            return sorted(VIRTUAL_PROC + [str(p) for p in (1, 2, 412, 733, 1337)])
        if not self.exists(vpath):
            raise VFSError(ENOENT)
        if not self.isdir(vpath):
            raise VFSError(ENOTDIR)
        names = [n for n in os.listdir(self.real(vpath)) if n != META_FILE]
        if vpath == "/":
            for a in ALIASES:
                if a not in names:
                    names.append(a)
            for v in ("dev", "proc"):
                if v not in names:
                    names.append(v)
        return sorted(names, key=lambda s: s.lower().lstrip("."))

    def walk(self, vpath: str):
        """os.walk equivalent over virtual paths: yields (dir, dirs, files)."""
        try:
            names = self.listdir(vpath)
        except VFSError:
            return
        dirs = [n for n in names if self.isdir(posixpath.join(vpath, n)) and not self.islink(posixpath.join(vpath, n))
                and posixpath.join(vpath, n) not in ("/dev", "/proc")]
        files = [n for n in names if n not in dirs]
        yield vpath, dirs, files
        for d in dirs:
            yield from self.walk(posixpath.join(vpath, d))

    # ------------------------------------------------------------- reading
    def read_bytes(self, vpath: str) -> bytes:
        if self.is_virtual_special(vpath):
            return self._virtual_read(vpath).encode()
        if not self.exists(vpath):
            raise VFSError(ENOENT)
        if self.isdir(vpath):
            raise VFSError(EISDIR)
        try:
            return self.real(vpath).read_bytes()
        except PermissionError:
            raise VFSError(EACCES)
        except OSError as e:
            raise VFSError(e.strerror or str(e))

    def read_text(self, vpath: str) -> str:
        data = self.read_bytes(vpath)
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data.decode("latin-1")

    def _virtual_read(self, vpath: str) -> str:
        import psutil
        name = vpath.rsplit("/", 1)[-1]
        if vpath in ("/dev", "/proc"):
            raise VFSError(EISDIR)
        if vpath.startswith("/dev/"):
            if name in ("null", "stdout", "stderr", "stdin", "tty", "console"):
                return ""
            if name == "zero":
                return "\0" * 64
            if name in ("random", "urandom"):
                import random
                return "".join(chr(random.randint(33, 126)) for _ in range(96)) + "\n"
            raise VFSError(EACCES)
        if name == "cpuinfo":
            out = []
            freq = psutil.cpu_freq()
            mhz = f"{freq.current:.3f}" if freq else "2904.000"
            model = platform.processor() or "Intel(R) Core(TM) i7-10750H CPU @ 2.60GHz"
            for i in range(psutil.cpu_count() or 4):
                out.append(f"processor\t: {i}\nvendor_id\t: GenuineIntel\ncpu family\t: 6\nmodel\t\t: 165\n"
                           f"model name\t: {model}\ncpu MHz\t\t: {mhz}\ncache size\t: 12288 KB\n"
                           f"cpu cores\t: {psutil.cpu_count(logical=False) or 4}\n"
                           "flags\t\t: fpu vme de pse tsc msr pae mce cx8 apic sep mtrr pge mca cmov pat sse sse2 ht syscall nx lm avx avx2 aes\n")
            return "\n".join(out)
        if name == "meminfo":
            vm = psutil.virtual_memory()
            sw = psutil.swap_memory()
            k = 1024
            return (f"MemTotal:       {vm.total // k:>10} kB\nMemFree:        {vm.free // k:>10} kB\n"
                    f"MemAvailable:   {vm.available // k:>10} kB\nBuffers:        {65536:>10} kB\n"
                    f"Cached:         {vm.total // k // 6:>10} kB\nSwapTotal:      {sw.total // k:>10} kB\n"
                    f"SwapFree:       {sw.free // k:>10} kB\n")
        if name == "version":
            return "Linux version 6.8.11-shark-amd64 (devel@sharkos.org) (gcc-13 (SharkOS 13.2.0-25) 13.2.0) #1 SMP PREEMPT_DYNAMIC SharkOS 6.8.11-1shark1 (2026-11-02)\n"
        if name == "uptime":
            up = time.time() - psutil.boot_time()
            return f"{up:.2f} {up * 3.4:.2f}\n"
        if name == "loadavg":
            c = psutil.cpu_percent() / 100 * (psutil.cpu_count() or 4)
            return f"{c:.2f} {c * 0.8:.2f} {c * 0.6:.2f} 2/412 1337\n"
        if name == "mounts":
            return ("/dev/sda1 / ext4 rw,relatime,errors=remount-ro 0 0\nproc /proc proc rw,nosuid,nodev,noexec,relatime 0 0\n"
                    "sysfs /sys sysfs rw,nosuid,nodev,noexec,relatime 0 0\ntmpfs /run tmpfs rw,nosuid,nodev,size=1632452k 0 0\n"
                    "/dev/sda2 /boot/efi vfat rw,relatime 0 0\n")
        if name == "partitions":
            return "major minor  #blocks  name\n\n   8        0  262144000 sda\n   8        1  253755392 sda1\n   8        2     524288 sda2\n   8        5    7862272 sda5\n"
        if name == "filesystems":
            return "nodev\tsysfs\nnodev\ttmpfs\nnodev\tproc\n\text4\n\tvfat\nnodev\tdevpts\n"
        if name == "swaps":
            return "Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n/dev/sda5\t\t\t\tpartition\t7862272\t\t0\t\t-2\n"
        if name == "cmdline":
            return "BOOT_IMAGE=/boot/vmlinuz-6.8.11-shark-amd64 root=UUID=7b1c4f0e-shark-4e1d-9a6f-undoing ro quiet splash\n"
        if name == "stat":
            t = psutil.cpu_times()
            return f"cpu  {int(t.user*100)} 0 {int(t.system*100)} {int(t.idle*100)} 0 0 0 0 0 0\n"
        return ""

    # ------------------------------------------------------------- writing
    def write_bytes(self, vpath: str, data: bytes, append: bool = False):
        if vpath.startswith("/dev/"):
            if vpath in ("/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty"):
                return
            raise VFSError(EACCES)
        if vpath.startswith("/proc"):
            raise VFSError(EACCES)
        if self.isdir(vpath):
            raise VFSError(EISDIR)
        parent = posixpath.dirname(vpath)
        if not self.isdir(parent):
            raise VFSError(ENOENT)
        try:
            with open(self.real(vpath), "ab" if append else "wb") as fh:
                fh.write(data)
        except PermissionError:
            raise VFSError(EACCES)
        except OSError as e:
            raise VFSError(e.strerror or "Invalid argument")

    def write_text(self, vpath: str, text: str, append: bool = False):
        self.write_bytes(vpath, text.encode("utf-8"), append)

    def touch(self, vpath: str):
        if self.exists(vpath):
            if not self.is_virtual_special(vpath):
                os.utime(self.real(vpath), None)
            return
        self.write_bytes(vpath, b"")

    def mkdir(self, vpath: str, parents: bool = False):
        if self.exists(vpath):
            if parents and self.isdir(vpath):
                return
            raise VFSError(EEXIST)
        parent = posixpath.dirname(vpath)
        if not parents and not self.isdir(parent):
            raise VFSError(ENOENT)
        try:
            self.real(vpath).mkdir(parents=parents, exist_ok=parents)
        except OSError as e:
            raise VFSError(e.strerror or "Invalid argument")

    def remove(self, vpath: str):
        if self.is_virtual_special(vpath):
            raise VFSError("Operation not permitted")
        if not self.exists(vpath):
            raise VFSError(ENOENT)
        if self.isdir(vpath):
            raise VFSError(EISDIR)
        try:
            self.real(vpath).unlink()
        except OSError as e:
            raise VFSError(e.strerror or EACCES)
        self._drop_meta(vpath)

    def rmdir(self, vpath: str):
        if not self.exists(vpath):
            raise VFSError(ENOENT)
        if not self.isdir(vpath):
            raise VFSError(ENOTDIR)
        if self.listdir(vpath):
            raise VFSError(ENOTEMPTY)
        self.real(vpath).rmdir()
        self._drop_meta(vpath)

    def rmtree(self, vpath: str):
        if not self.exists(vpath):
            raise VFSError(ENOENT)
        if self.islink(vpath) or vpath in ("/dev", "/proc", "/"):
            raise VFSError("Operation not permitted")
        def onerr(func, path, exc):
            try:
                os.chmod(path, pystat.S_IWRITE)
                func(path)
            except Exception:
                pass
        if self.isdir(vpath):
            shutil.rmtree(self.real(vpath), onerror=onerr)
        else:
            self.real(vpath).unlink()
        self._drop_meta(vpath)

    def copy(self, src: str, dst: str, recursive: bool = False):
        if not self.exists(src):
            raise VFSError(ENOENT)
        if self.isdir(dst):
            dst = posixpath.join(dst, posixpath.basename(src))
        if self.isdir(src):
            if not recursive:
                raise VFSError("-r not specified; omitting directory")
            if dst == src or dst.startswith(src.rstrip("/") + "/"):
                raise VFSError("cannot copy a directory into itself")
            shutil.copytree(self.real(src), self.real(dst), dirs_exist_ok=True)
        else:
            if self.is_virtual_special(src):
                self.write_bytes(dst, self.read_bytes(src))
            else:
                shutil.copy2(self.real(src), self.real(dst))
        return dst

    def move(self, src: str, dst: str):
        if not self.exists(src):
            raise VFSError(ENOENT)
        if self.islink(src) or self.is_virtual_special(src) or src == "/":
            raise VFSError("Operation not permitted")
        if self.isdir(dst):
            dst = posixpath.join(dst, posixpath.basename(src))
        if dst == src:
            return dst
        if self.isdir(src) and dst.startswith(src.rstrip("/") + "/"):
            raise VFSError("Invalid argument")
        rd = self.real(dst)
        if rd.exists() and rd.is_file():
            rd.unlink()
        shutil.move(str(self.real(src)), str(rd))
        self._move_meta(src, dst)
        return dst

    # ---------------------------------------------------------------- stat
    def stat(self, vpath: str) -> dict:
        if not self.exists(vpath):
            raise VFSError(ENOENT)
        if self.is_virtual_special(vpath):
            isdir = vpath in ("/dev", "/proc")
            return {"size": 0, "mtime": time.time(), "atime": time.time(), "ctime": time.time(),
                    "isdir": isdir, "islink": False, "mode": 0o755 if isdir else 0o666,
                    "owner": "root", "group": "root", "nlink": 1, "inode": abs(hash(vpath)) % 9_000_000 + 100_000,
                    "char": vpath.startswith("/dev/")}
        rp = self.real(vpath)
        st = rp.stat()
        isdir = rp.is_dir()
        owner, group = self.get_owner(vpath)
        nlink = 2 + sum(1 for n in os.listdir(rp) if (rp / n).is_dir()) if isdir else 1
        return {"size": 4096 if isdir else st.st_size, "mtime": st.st_mtime, "atime": st.st_atime,
                "ctime": st.st_ctime, "isdir": isdir, "islink": self.islink(vpath),
                "mode": self.get_mode(vpath), "owner": owner, "group": group, "nlink": nlink,
                "inode": (st.st_ino or abs(hash(vpath))) % 9_000_000 + 100_000, "char": False}

    def du(self, vpath: str) -> int:
        if not self.isdir(vpath):
            try:
                return self.stat(vpath)["size"]
            except VFSError:
                return 0
        total = 4096
        for d, dirs, files in self.walk(vpath):
            total += 4096 * len(dirs)
            for f in files:
                try:
                    total += self.real(posixpath.join(d, f)).stat().st_size
                except (OSError, VFSError):
                    pass
        return total

    # ---------------------------------------------------------------- glob
    def glob(self, pattern: str, cwd: str, home: str) -> list[str]:
        """Expand a shell glob.  Returns list of matches in the same (relative/absolute)
        form the user typed, or [] when nothing matches."""
        absolute = pattern.startswith("/") or pattern.startswith("~")
        full = self.normpath(pattern, cwd, home) if absolute else pattern
        parts = full.split("/")
        if absolute:
            bases = ["/"]
            parts = [p for p in parts if p]
        else:
            bases = [""]
        for i, part in enumerate(parts):
            new = []
            last = i == len(parts) - 1
            for b in bases:
                vb = self.normpath(b or ".", cwd, home)
                if any(c in part for c in "*?["):
                    try:
                        names = self.listdir(vb)
                    except VFSError:
                        continue
                    for n in names:
                        if n.startswith(".") and not part.startswith("."):
                            continue
                        if fnmatch.fnmatchcase(n, part):
                            cand = posixpath.join(b, n) if b else n
                            if last or self.isdir(self.normpath(cand, cwd, home)):
                                new.append(cand)
                else:
                    cand = posixpath.join(b, part) if b else part
                    if self.exists(self.normpath(cand, cwd, home)) or not last:
                        new.append(cand)
            bases = new
        return sorted(set(bases))


_vfs: VFS | None = None


def get_vfs() -> VFS:
    global _vfs
    if _vfs is None:
        _vfs = VFS()
    return _vfs
