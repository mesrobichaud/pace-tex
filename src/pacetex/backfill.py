"""`pacetex backfill`: past word counts, rebuilt from the project's git history."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path, PurePosixPath

from . import history
from .config import Config
from .count import CountError, collect_files, count_chapters

DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class BackfillError(Exception):
    pass


@dataclass
class Commit:
    hash: str
    short: str
    time: str                       # the author's local time, YYYY-MM-DDTHH:MM:SS

    @property
    def day(self) -> str:
        return self.time[:10]


@dataclass
class Result:
    counted: list[tuple[Commit, int, bool, bool]] = field(default_factory=list)  # commit, words, totals?, files?
    skipped: list[tuple[Commit, str]] = field(default_factory=list)             # commit, reason
    total_rows: int = 0
    file_rows: int = 0


def _git(cwd: Path, *args: str, stdin: bytes | None = None) -> bytes:
    try:
        run = subprocess.run(["git", *args], cwd=cwd, input=stdin, capture_output=True)
    except FileNotFoundError:
        raise BackfillError("`git` not found") from None
    if run.returncode != 0:
        raise BackfillError(f"git {args[0]}: {run.stderr.decode(errors='replace').strip()}")
    return run.stdout


def daily_commits(root: Path) -> list[Commit]:
    """The last commit of each day (by author date) that changed a .tex file under `root`, oldest day first. Only
    the first parent of a merge is followed, so a merged branch counts as one commit, on the day of the merge."""
    out = _git(root, "log", "--first-parent", "--diff-merges=first-parent", "--name-only", "-z",
               "--format=%x01%H %h %aI", "--", ".").decode(errors="replace")
    blocks: list[list] = []                    # [commit, changes a .tex file], newest first
    for item in out.split("\0"):
        for line in item.split("\n"):
            if line.startswith("\x01"):
                full, short, time = line[1:].split()
                blocks.append([Commit(full, short, time[:19]), False])
            elif line.endswith(".tex") and blocks:
                blocks[-1][1] = True
    days: dict[str, Commit] = {}
    for commit, tex in blocks:
        if tex:
            days.setdefault(commit.day, commit)        # the first one listed is the day's last
    return [days[day] for day in sorted(days)]


def checkout(top: Path, commit: Commit, prefix: str, dest: Path):
    """Write the .tex files under `prefix` (a folder of the repository, "" for all of it) as they were at `commit`
    into `dest`, at their paths in the repository."""
    listing = _git(top, "ls-tree", "-r", "-z", commit.hash, "--", prefix or ".").decode(errors="replace")
    blobs = []
    for entry in filter(None, listing.split("\0")):
        meta, path = entry.split("\t", 1)
        mode, kind, oid = meta.split()
        parts = PurePosixPath(path).parts
        if kind == "blob" and mode != "120000" and path.endswith(".tex") and ".." not in parts and parts[0] != "/":
            blobs.append((oid, parts))
    if not blobs:
        return
    data = _git(top, "cat-file", "--batch", stdin="".join(f"{oid}\n" for oid, _ in blobs).encode())
    pos = 0
    for oid, parts in blobs:                    # each: "<oid> blob <size>\n<content>\n", or "<oid> missing\n"
        end = data.index(b"\n", pos)
        header = data[pos:end].split()
        if len(header) < 3:
            pos = end + 1
            continue
        size = int(header[2])
        target = dest.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data[end + 1:end + 1 + size])
        pos = end + 1 + size + 1


def _first_day(rows: list[dict]) -> str | None:
    days = [r["timestamp"][:10] for r in rows if DAY_RE.match(r.get("timestamp") or "")]
    return min(days) if days else None


def _fill(days: list[tuple[str, list[dict]]], until: str | None) -> list[dict]:
    """The rows of each day in `days` (oldest first). Where the next day (or `until`, the first day already logged)
    is more than a day later, the rows are repeated on the day before it, as `history.append` does for builds."""
    out = []
    for i, (day, rows) in enumerate(days):
        out += rows
        following = days[i + 1][0] if i + 1 < len(days) else until
        if following:
            before = (date.fromisoformat(following) - timedelta(days=1)).isoformat()
            if day < before:
                out += [{**row, "timestamp": before} for row in rows]
    return out


def run(cfg: Config, since: date | None = None, totals_only: bool = False, dry_run: bool = False,
        progress=None) -> Result:
    """Count the words at the last commit of each day in the project's git history, and add them to the logs:
    totals to `progress.csv` for the days before its first day, and (unless `totals_only`) words per file and
    chapter to `files.csv` for the days before its first day. Days already logged are never changed.
    `progress(n)` is called with the number of days to count, before counting them."""
    if not shutil.which(cfg.texcount):
        raise BackfillError(f"`{cfg.texcount}` not found: install it (`tlmgr install texcount`), or set "
                            f"words.texcount in {cfg.path.name} to its full path")
    top = Path(_git(cfg.root, "rev-parse", "--show-toplevel").decode().strip())
    prefix = _git(cfg.root, "rev-parse", "--show-prefix").decode().strip()
    first_total = _first_day(history.read(cfg.csv))
    first_files = _first_day(history.read(cfg.files_csv))

    def wants_total(day):
        return first_total is None or day < first_total

    def wants_files(day):
        return not totals_only and (first_files is None or day < first_files)

    commits = [c for c in daily_commits(cfg.root)
               if (since is None or c.day >= since.isoformat()) and (wants_total(c.day) or wants_files(c.day))]
    if progress:
        progress(len(commits))
    result = Result()
    totals, files = [], []
    with tempfile.TemporaryDirectory(prefix="pacetex-") as tmp:
        for commit in commits:
            dest = Path(tmp).resolve() / commit.short
            try:
                checkout(top, commit, prefix, dest)
                old = replace(cfg, path=dest.joinpath(*PurePosixPath(prefix).parts) / cfg.path.name)
                found, _, _ = collect_files(old)
                if not found:
                    result.skipped.append((commit, f"no file matches `include` ({', '.join(cfg.include)})"))
                    continue
                counts = count_chapters(old, found)
            except (BackfillError, CountError, OSError, ValueError) as e:
                result.skipped.append((commit, str(e)))
                continue
            finally:
                shutil.rmtree(dest, ignore_errors=True)
            words = sum(n for chapters in counts.values() for _, n in chapters)
            add_total, add_files = wants_total(commit.day), wants_files(commit.day)
            if add_total:
                totals.append((commit.day, [{"timestamp": commit.time, "commit": commit.short, "words": words,
                                             "pages": ""}]))
            if add_files:
                files.append((commit.day, history.file_rows(commit.time, counts)))
            result.counted.append((commit, words, add_total, add_files))

    total_rows, file_rows = _fill(totals, first_total), _fill(files, first_files)
    result.total_rows, result.file_rows = len(total_rows), len(file_rows)
    if not dry_run:
        if total_rows:
            history.prepend_rows(cfg.csv, history.FIELDS, total_rows)
        if file_rows:
            history.prepend_rows(cfg.files_csv, history.FILE_FIELDS, file_rows)
    return result
