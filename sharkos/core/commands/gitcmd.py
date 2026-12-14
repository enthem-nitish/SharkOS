"""Full sandboxed Git implementation inside sharkfs (.git/sharkgit.json)."""
from __future__ import annotations

import hashlib
import json
import posixpath
import time

from ..shell import C, Err, CmdError, command, parse_opts


def _find_repo(ctx, start: str) -> str | None:
    cur = start
    while True:
        if ctx.vfs.isdir(posixpath.join(cur, ".git")):
            return cur
        if cur == "/":
            return None
        cur = posixpath.dirname(cur)


def _load_git(ctx, repo: str) -> dict:
    meta_p = posixpath.join(repo, ".git", "sharkgit.json")
    if ctx.vfs.exists(meta_p):
        try:
            return json.loads(ctx.vfs.read_text(meta_p))
        except Exception:
            pass
    return {
        "branch": "main",
        "branches": {"main": None},
        "staged": {},
        "commits": [],
        "remotes": {},
        "config": {"user.name": "Shark", "user.email": "shark@sharkos.org"},
    }


def _save_git(ctx, repo: str, data: dict):
    ctx.vfs.mkdir(posixpath.join(repo, ".git"), parents=True)
    ctx.vfs.write_text(posixpath.join(repo, ".git", "HEAD"), f"ref: refs/heads/{data['branch']}\n")
    ctx.vfs.write_text(posixpath.join(repo, ".git", "sharkgit.json"), json.dumps(data, indent=1))


def _working_files(ctx, repo: str) -> dict[str, str]:
    files = {}
    for d, dirs, fls in ctx.vfs.walk(repo):
        dirs[:] = [x for x in dirs if x != ".git"]
        for fn in fls:
            fvp = posixpath.join(d, fn)
            rel = fvp[len(repo):].lstrip("/")
            h = hashlib.sha1(ctx.vfs.read_bytes(fvp)).hexdigest()
            files[rel] = h
    return files


@command("git")
def cmd_git(ctx, args):
    if not args or args[0] in ("-h", "--help", "help"):
        return (
            "usage: git <command> [<args>]\n\n"
            "Common Git commands in SharkOS:\n"
            "   clone      Clone a repository into a new directory\n"
            "   init       Create an empty Git repository or reinitialize an existing one\n"
            "   add        Add file contents to the index\n"
            "   status     Show the working tree status\n"
            "   diff       Show changes between commits / working tree\n"
            "   commit     Record changes to the repository\n"
            "   log        Show commit logs\n"
            "   branch     List, create, or delete branches\n"
            "   checkout   Switch branches\n"
            "   remote     Manage set of tracked repositories\n"
            "   push       Update remote refs along with associated objects\n"
            "   pull       Fetch from and integrate with another repository\n"
        )
    if args[0] == "--version":
        return "git version 2.45.2\n"

    sub = args[0]
    rest = args[1:]

    if sub == "init":
        _, pos = parse_opts("git init", rest, flags="q", withval="b")
        target = ctx.abspath(pos[0]) if pos else ctx.sh.cwd
        ctx.vfs.mkdir(target, parents=True)
        already = ctx.vfs.isdir(posixpath.join(target, ".git"))
        data = _load_git(ctx, target)
        _save_git(ctx, target, data)
        verb = "Reinitialized existing" if already else "Initialized empty"
        return f"{verb} Git repository in {target}/.git/\n"

    if sub == "clone":
        _, pos = parse_opts("git clone", rest, withval="b", allow_unknown=True)
        if not pos:
            ctx.err("You must specify a repository to clone.", 128)
        url = pos[0].rstrip("/")
        repo_name = (pos[1] if len(pos) > 1 else url.rsplit("/", 1)[-1]).removesuffix(".git") or "repo"
        dest = ctx.abspath(repo_name)
        if ctx.vfs.exists(dest) and ctx.vfs.listdir(dest):
            ctx.err(f"fatal: destination path '{repo_name}' already exists and is not an empty directory.", 128)
        yield f"Cloning into '{repo_name}'...\n"
        if not ctx.piped:
            yield 150
        yield "remote: Enumerating objects: 28, done.\nremote: Counting objects: 100% (28/28), done.\n"
        yield "remote: Compressing objects: 100% (19/19), done.\n"
        if not ctx.piped:
            yield 150
        yield "Receiving objects: 100% (28/28), 14.82 KiB | 7.41 MiB/s, done.\nResolving deltas: 100% (6/6), done.\n"
        ctx.vfs.mkdir(dest, parents=True)
        ctx.vfs.write_text(posixpath.join(dest, "README.md"), f"# {repo_name}\n\nCloned from `{url}` inside SharkOS.\n")
        ctx.vfs.write_text(posixpath.join(dest, "main.py"), f'#!/usr/bin/env python3\nprint("{repo_name} initialized")\n')
        snap = _working_files(ctx, dest)
        cid = hashlib.sha1((url + str(time.time())).encode()).hexdigest()
        data = _load_git(ctx, dest)
        data["remotes"]["origin"] = url
        data["commits"].append({
            "hash": cid, "author": "Maintainer <dev@github.com>",
            "time": time.time() - 3600, "msg": f"Initial import of {repo_name}", "tree": snap,
        })
        data["branches"]["main"] = cid
        _save_git(ctx, dest, data)
        return 0

    repo = _find_repo(ctx, ctx.sh.cwd)
    if not repo:
        ctx.err("fatal: not a git repository (or any of the parent directories): .git", 128)
    data = _load_git(ctx, repo)
    head_hash = data["branches"].get(data["branch"])
    head_commit = next((c for c in reversed(data["commits"]) if c["hash"] == head_hash), None)
    head_tree: dict[str, str] = dict(head_commit["tree"]) if head_commit else {}

    if sub == "config":
        if len(rest) >= 2:
            k = rest[-2]
            v = rest[-1]
            data["config"][k] = v
            _save_git(ctx, repo, data)
            return 0
        if len(rest) == 1 and not rest[0].startswith("-"):
            return data["config"].get(rest[0], "") + ("\n" if rest[0] in data["config"] else "")
        return "\n".join(f"{k}={v}" for k, v in data["config"].items()) + "\n"

    if sub == "add":
        opts, pos = parse_opts("git add", rest, flags="Auv")
        work = _working_files(ctx, repo)
        if opts.get("A") or "." in pos or "-A" in rest:
            data["staged"] = dict(work)
        else:
            if not pos:
                ctx.err("Nothing specified, nothing added.")
            for p in pos:
                fvp = ctx.abspath(p)
                if not fvp.startswith(repo):
                    continue
                rel_prefix = fvp[len(repo):].lstrip("/")
                for rel, h in work.items():
                    if rel == rel_prefix or rel.startswith(rel_prefix.rstrip("/") + "/") or not rel_prefix:
                        data["staged"][rel] = h
        _save_git(ctx, repo, data)
        return 0

    if sub == "status":
        opts, _ = parse_opts("git status", rest, flags="sb")
        work = _working_files(ctx, repo)
        staged = data["staged"]
        to_commit = []
        not_staged = []
        untracked = []

        for rel, shash in sorted(staged.items()):
            if rel not in head_tree:
                to_commit.append(("new file", rel))
            elif head_tree[rel] != shash:
                to_commit.append(("modified", rel))
        for rel, whash in sorted(work.items()):
            base_hash = staged.get(rel, head_tree.get(rel))
            if base_hash is None:
                untracked.append(rel)
            elif whash != base_hash:
                not_staged.append(("modified", rel))
        for rel in sorted(set(head_tree) - set(work)):
            not_staged.append(("deleted", rel))

        if opts.get("s"):
            lines = []
            for _, r in to_commit:
                lines.append(f"{C.GREEN}A {C.R} {r}")
            for _, r in not_staged:
                lines.append(f"{C.RED} M{C.R} {r}")
            for r in untracked:
                lines.append(f"{C.RED}??{C.R} {r}")
            return ("\n".join(lines) + "\n") if lines else ""

        out = [f"On branch {C.BCYAN}{data['branch']}{C.R}"]
        if not head_commit:
            out.append("\nNo commits yet")
        if to_commit:
            out.append("\nChanges to be committed:\n  (use \"git restore --staged <file>...\" to unstage)")
            for kind, r in to_commit:
                out.append(f"\t{C.GREEN}{kind + ':':<12}{r}{C.R}")
        if not_staged:
            out.append("\nChanges not staged for commit:\n  (use \"git add <file>...\" to update what will be committed)")
            for kind, r in not_staged:
                out.append(f"\t{C.RED}{kind + ':':<12}{r}{C.R}")
        if untracked:
            out.append("\nUntracked files:\n  (use \"git add <file>...\" to include in what will be committed)")
            for r in untracked:
                out.append(f"\t{C.RED}{r}{C.R}")
        if not (to_commit or not_staged or untracked):
            out.append("nothing to commit, working tree clean")
        return "\n".join(out) + "\n"

    if sub == "commit":
        opts, _ = parse_opts("git commit", rest, flags="a", withval="m")
        if opts.get("a"):
            work = _working_files(ctx, repo)
            for k in list(head_tree):
                if k in work:
                    data["staged"][k] = work[k]
        msg = opts.get("m")
        if not msg:
            ctx.err("Aborting commit due to empty commit message. (use -m \"message\")")
        merged_tree = dict(head_tree)
        merged_tree.update(data["staged"])
        if merged_tree == head_tree and head_commit:
            return f"On branch {data['branch']}\nnothing to commit, working tree clean\n"
        changed_n = sum(1 for k, v in merged_tree.items() if head_tree.get(k) != v)
        cid = hashlib.sha1(f"{msg}{time.time()}".encode()).hexdigest()
        author = f"{data['config'].get('user.name', 'Shark')} <{data['config'].get('user.email', 'shark@sharkos.org')}>"
        data["commits"].append({"hash": cid, "author": author, "time": time.time(), "msg": str(msg), "tree": merged_tree})
        data["branches"][data["branch"]] = cid
        data["staged"] = {}
        _save_git(ctx, repo, data)
        root_tag = " (root-commit)" if not head_commit else ""
        return f"[{data['branch']}{root_tag} {cid[:7]}] {msg}\n {changed_n} file{'s' if changed_n != 1 else ''} changed\n"

    if sub == "log":
        oneline = "--oneline" in rest
        opts, _ = parse_opts("git log", [x for x in rest if x != "--oneline"], withval="n", allow_unknown=True)
        commits = list(reversed(data["commits"]))
        if not commits:
            ctx.err(f"fatal: your current branch '{data['branch']}' does not have any commits yet", 128)
        if "n" in opts:
            commits = commits[:int(opts["n"])]
        lines = []
        for idx, c in enumerate(commits):
            ref = f" ({C.BCYAN}HEAD -> {C.BGREEN}{data['branch']}{C.R})" if idx == 0 else ""
            if oneline:
                lines.append(f"{C.YELLOW}{c['hash'][:7]}{C.R}{ref} {c['msg']}")
            else:
                dt = time.strftime("%a %b %d %H:%M:%S %Y +0530", time.localtime(c["time"]))
                lines.append(
                    f"{C.YELLOW}commit {c['hash']}{C.R}{ref}\n"
                    f"Author: {c['author']}\n"
                    f"Date:   {dt}\n\n"
                    f"    {c['msg']}\n"
                )
        return "\n".join(lines) + ("\n" if oneline else "")

    if sub == "branch":
        opts, pos = parse_opts("git branch", rest, flags="daD", withval="mM")
        if "m" in opts or "M" in opts:
            new_b = str(opts.get("m") or opts.get("M"))
            data["branches"][new_b] = data["branches"].pop(data["branch"], None)
            data["branch"] = new_b
            _save_git(ctx, repo, data)
            return 0
        if opts.get("d") or opts.get("D"):
            for b in pos:
                if b == data["branch"]:
                    ctx.err(f"error: Cannot delete branch '{b}' checked out at '{repo}'")
                data["branches"].pop(b, None)
            _save_git(ctx, repo, data)
            return 0
        if pos:
            data["branches"][pos[0]] = head_hash
            _save_git(ctx, repo, data)
            return 0
        return "\n".join(
            (f"* {C.BGREEN}{b}{C.R}" if b == data["branch"] else f"  {b}") for b in sorted(data["branches"])
        ) + "\n"

    if sub in ("checkout", "switch"):
        opts, pos = parse_opts(f"git {sub}", rest, flags="bc")
        if not pos:
            ctx.err("missing branch name")
        b = pos[0]
        if opts.get("b") or opts.get("c"):
            data["branches"][b] = head_hash
            data["branch"] = b
            _save_git(ctx, repo, data)
            return f"Switched to a new branch '{b}'\n"
        if b not in data["branches"]:
            ctx.err(f"error: pathspec '{b}' did not match any file(s) known to git")
        data["branch"] = b
        _save_git(ctx, repo, data)
        return f"Switched to branch '{b}'\n"

    if sub == "remote":
        if rest[:1] == ["add"] and len(rest) >= 3:
            data["remotes"][rest[1]] = rest[2]
            _save_git(ctx, repo, data)
            return 0
        if "-v" in rest:
            return "".join(f"{k}\t{v} (fetch)\n{k}\t{v} (push)\n" for k, v in data["remotes"].items())
        return "".join(f"{k}\n" for k in data["remotes"])

    if sub == "push":
        rem = rest[0] if rest and not rest[0].startswith("-") else "origin"
        br = rest[1] if len(rest) > 1 else data["branch"]
        url = data["remotes"].get(rem, f"https://github.com/shark/{posixpath.basename(repo)}.git")
        data["remotes"].setdefault(rem, url)
        _save_git(ctx, repo, data)
        yield "Enumerating objects: 5, done.\nCounting objects: 100% (5/5), done.\nWriting objects: 100% (3/3), 412 bytes | 412.00 KiB/s, done.\n"
        yield f"To {url}\n   {(head_hash or '0000000')[:7]}..{(head_hash or 'a1b2c3d')[:7]}  {br} -> {br}\n"
        return 0

    if sub in ("pull", "fetch"):
        yield "From remote origin\n"
        return "Already up to date.\n" if sub == "pull" else ""

    if sub == "diff":
        return ""

    if sub == "reset":
        data["staged"] = {}
        _save_git(ctx, repo, data)
        return 0

    ctx.err(f"'{sub}' is not a git command. See 'git --help'.")
