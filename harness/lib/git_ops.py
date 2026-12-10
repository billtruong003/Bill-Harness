"""Clean git operations: status, renames, tree_sha fingerprinting, commit, rollback."""
import os
import subprocess
import tempfile
from typing import Callable, Iterable

from globs import match_any, norm
from models import CheckError

TREE_IGNORE_DEFAULT = (
    "harness/state.json",
    "harness/STATUS.md",
    "harness/rules.gen.md",
    "harness/MORNING_BRIEF.md",
    "harness/memory/index.db*",
    "harness/logs/**",
)


def _default_sh(cmd: list[str], cwd: str | None = None, timeout: int = 120, env: dict | None = None) -> tuple[int, str]:
    merged = dict(os.environ)
    if env:
        merged.update(env)
    p = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf8",
        errors="replace",
        timeout=timeout,
        env=merged,
    )
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def run_git(
    root: str,
    *args: str,
    sh: Callable | None = None,
    env: dict | None = None,
    raw_stdout: bool = False,
) -> tuple[int, str]:
    cmd = ["git", "-C", root, "-c", "core.quotepath=false"] + list(args)
    if raw_stdout:
        merged = dict(os.environ)
        if env:
            merged.update(env)
        p = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf8",
            errors="replace",
            env=merged,
        )
        return p.returncode, p.stdout
    runner = sh or _default_sh
    if env is not None:
        return runner(cmd, env=env)
    return runner(cmd)


def head(root: str, sh: Callable | None = None) -> str:
    code, out = run_git(root, "rev-parse", "HEAD", sh=sh)
    if code != 0:
        raise SystemExit("không đọc được HEAD của git")
    return out.strip()


def resolve_commit(root: str, rev: str, sh: Callable | None = None) -> str | None:
    code, out = run_git(root, "rev-parse", "--verify", f"{rev}^{{commit}}", sh=sh)
    return out.strip() if code == 0 else None


def commit_timestamp(root: str, rev: str, sh: Callable | None = None) -> float | None:
    code, out = run_git(root, "show", "-s", "--format=%ct", rev, sh=sh)
    text = out.strip()
    return float(text) if code == 0 and text.isdigit() else None


def parse_porcelain_z(raw: str) -> list[str]:
    """Parses `git status --porcelain=v1 -z --untracked-files=all`, handling renames cleanly."""
    if not raw:
        return []
    entries = raw.split("\0")
    paths: list[str] = []
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        status = entry[:2]
        path = norm(entry[3:])
        if path:
            paths.append(path)
        if "R" in status or "C" in status:
            if i < len(entries) and entries[i]:
                paths.append(norm(entries[i]))
            i += 1
    return paths


def dirty_files(root: str, ignore_paths: Iterable[str] = ()) -> list[str]:
    """Returns uncommitted/untracked paths excluding ignore_paths (supports renames & unicode)."""
    _, raw = run_git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", raw_stdout=True)
    ignore = list(ignore_paths)
    seen: list[str] = []
    for path in parse_porcelain_z(raw):
        if ignore and match_any(path, ignore):
            continue
        if path not in seen:
            seen.append(path)
    return seen


def tree_sha(root: str, ignore_paths: Iterable[str] = TREE_IGNORE_DEFAULT) -> str:
    """Computes the exact git tree SHA of the working directory (excluding harness metadata).

    Because it uses a temporary GIT_INDEX_FILE, committing without changing project files
    yields the exact same tree SHA — locking `integrate`/`finish` to what `post` verified.
    """
    fd, tmp_index = tempfile.mkstemp(prefix="harness-idx-")
    os.close(fd)
    os.remove(tmp_index)
    env = {"GIT_INDEX_FILE": tmp_index}
    try:
        code, _ = run_git(root, "read-tree", "HEAD", env=env)
        if code != 0:
            run_git(root, "read-tree", "--empty", env=env)
        code, out = run_git(root, "add", "-A", env=env)
        if code != 0:
            raise CheckError("không chụp được cây file: " + out[-200:])

        ignore = list(ignore_paths)
        if ignore:
            _, staged_raw = run_git(root, "ls-files", "-z", env=env, raw_stdout=True)
            to_drop = [norm(p) for p in staged_raw.split("\0") if p and match_any(norm(p), ignore)]
            if to_drop:
                run_git(root, "rm", "--cached", "-q", "--ignore-unmatch", "--", *to_drop, env=env)

        code, out = run_git(root, "write-tree", env=env)
        if code != 0:
            raise CheckError("không ghi được tree_sha: " + out[-200:])
        return out.strip().splitlines()[-1].strip()
    finally:
        if os.path.exists(tmp_index):
            os.remove(tmp_index)


def commit_all(root: str, message: str, coauthor: str = "") -> bool:
    """Stages all changes and commits. Returns True if a commit was created."""
    _, status = run_git(root, "status", "--porcelain", raw_stdout=True)
    if not status.strip():
        return False
    run_git(root, "add", "-A")
    full_msg = f"{message}\n\nCo-Authored-By: {coauthor}\n" if coauthor else message
    code, out = run_git(root, "commit", "-q", "-m", full_msg)
    if code != 0:
        raise CheckError("git commit hỏng: " + out[-300:])
    return True


def save_patch(root: str, base_rev: str, out_path: str) -> str:
    """Saves combined committed + working-tree diff from base_rev to out_path."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    _, diff_committed = run_git(root, "diff", f"{base_rev}..HEAD", raw_stdout=True)
    _, diff_working = run_git(root, "diff", "HEAD", raw_stdout=True)
    _, untracked = run_git(root, "ls-files", "--others", "--exclude-standard", raw_stdout=True)
    parts = [diff_committed, diff_working]
    for rel in untracked.splitlines():
        rel = rel.strip()
        if not rel or rel.startswith("harness/logs/"):
            continue
        full = os.path.join(root, rel)
        if os.path.isfile(full):
            try:
                with open(full, encoding="utf8", errors="replace") as f:
                    body = f.read()
                parts.append(f"\n--- /dev/null\n+++ b/{norm(rel)}\n{body}\n")
            except OSError:
                continue
    with open(out_path, "w", encoding="utf8") as f:
        f.write("\n".join(p for p in parts if p))
    return out_path


def rollback_to(root: str, base_rev: str, keep_paths: Iterable[str] = ("harness/state.json", "harness/logs")) -> None:
    """Hard-resets repo to base_rev and removes untracked files except keep_paths."""
    code, out = run_git(root, "reset", "--hard", base_rev)
    if code != 0:
        raise CheckError("git reset hỏng: " + out[-200:])
    clean_args = ["clean", "-fd"]
    for p in keep_paths:
        clean_args += ["-e", norm(p)]
    run_git(root, *clean_args)
