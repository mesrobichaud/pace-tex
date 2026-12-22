"""Command line interface: pacetex init | log | status | plot | backfill."""
from __future__ import annotations

import argparse
import datetime as dt
import math
import re
import sys
from datetime import datetime
from pathlib import Path

from . import __version__, backfill, history
from .config import CONFIG_NAME, TEMPLATE, Config, ConfigError, load
from .count import COMMENT_RE, CountError, collect_files, count_chapters, count_pages, git_commit


def warn(message):
    print(f"pacetex: warning: {message}", file=sys.stderr)


def die(message):
    print(f"pacetex: error: {message}", file=sys.stderr)
    sys.exit(1)


def measure(cfg: Config, pdf: Path | None) -> tuple[dict[str, list[tuple[str, int]]], int | None]:
    """Words per file and chapter (see count.count_chapters), and the page count (None, with a warning, if the PDF
    can't be read)."""
    files, warnings, _ = collect_files(cfg)
    for w in warnings:
        warn(w)
    chapters = count_chapters(cfg, files)
    try:
        pages = count_pages(cfg, pdf or cfg.pdf)
    except CountError as e:
        warn(e)
        pages = None
    return chapters, pages


def total(chapters: dict[str, list[tuple[str, int]]]) -> int:
    return sum(n for file in chapters.values() for _, n in file)


def progress_lines(cfg: Config, words: int, pages: int | None) -> list[str]:
    """Counts with their change since the last build before today, and the pace needed to reach the goals."""
    today = dt.date.today().isoformat()
    before = [row for day, row in history.daily(history.read(cfg.csv)).items() if day < today]
    lines = []
    for name, now, goal in (("words", words, cfg.goal_words), ("pages", pages, cfg.goal_pages)):
        if now is None:
            continue
        line = f"{now:,} {name}"
        if before and before[-1][name]:
            line += f" ({now - int(before[-1][name]):+,} today)"
        if goal:
            left = goal - now
            line += f", goal {goal:,}: " + (f"{left:,} to go" if left > 0 else "reached")
            if cfg.goal_date and left > 0:
                days = (cfg.goal_date - dt.date.today()).days
                line += (f", {math.ceil(left / days):,}/day for {days} days" if days > 0
                         else f", goal date {cfg.goal_date} has passed")
        lines.append(line)
    return lines


def cmd_log(args):
    try:
        cfg = load(args.project)
        chapters, pages = measure(cfg, args.pdf)
        words = total(chapters)
        timestamp = datetime.now().isoformat(timespec="seconds")
        history.append(cfg.csv, {"timestamp": timestamp, "commit": git_commit(cfg.root), "words": words,
                                 "pages": "" if pages is None else pages})
        history.append_files(cfg.files_csv, timestamp, chapters)
        print(f"pacetex: {'; '.join(progress_lines(cfg, words, pages))}")
        if args.plot:
            history.plot(cfg)
    except (ConfigError, CountError, history.LogError, OSError) as e:
        # A failed tool fails the LaTeX Workshop recipe (and the PDF refresh), so only warn unless --strict.
        die(e) if args.strict else warn(e)
    except Exception as e:
        if args.strict:
            raise
        warn(f"{type(e).__name__}: {e} (run with --strict for the traceback)")


def cmd_status(args):
    try:
        cfg = load(args.project)
        chapters, pages = measure(cfg, args.pdf)
        lines = progress_lines(cfg, total(chapters), pages)
    except (ConfigError, CountError, history.LogError) as e:
        die(e)
    rows = []                                   # a file, then its chapters if it holds more than one
    for name, parts in chapters.items():
        rows.append((name, sum(n for _, n in parts)))
        if sum(1 for title, _ in parts if title) > 1:
            rows += [(f"  {title or '(before the first chapter)'}", n) for title, n in parts]
    width = max([len(name) for name, _ in rows] + [5])
    for name, n in rows:
        print(f"  {name:<{width}}  {n:>8,}")
    print(f"  {'':<{width}}  {'-' * 8}")
    for line in lines:
        print(f"  {line}")


def cmd_plot(args):
    try:
        cfg = load(args.project)
    except ConfigError as e:
        die(e)
    if not history.read(cfg.csv):
        die(f"nothing logged yet in {cfg.rel(cfg.csv)} (run `pacetex log` or build with the recipe)")
    try:
        history.plot(cfg)
    except history.LogError as e:
        die(f"{cfg.rel(cfg.csv)}: {e}")
    print(f"pacetex: wrote {cfg.rel(cfg.plot)}")


def days_of(days: list[str]) -> str:
    """E.g. "1 day (2026-01-05)", "3 days (2026-01-05 to 2026-01-20)"."""
    span = days[0] if len(days) == 1 else f"{days[0]} to {days[-1]}"
    return f"{len(days)} day{'s' * (len(days) != 1)} ({span})"


def cmd_backfill(args):
    try:
        cfg = load(args.project)
        result = backfill.run(cfg, since=args.since, totals_only=args.totals_only, dry_run=args.dry_run,
                              progress=lambda n: n and print(f"pacetex: counting {n} day{'s' * (n != 1)} of git "
                                                             f"history", file=sys.stderr))
    except (ConfigError, backfill.BackfillError, history.LogError, OSError) as e:
        die(e)
    reasons: dict[str, list[str]] = {}
    for commit, reason in result.skipped:
        reasons.setdefault(reason, []).append(commit.day)
    for reason, days in reasons.items():
        warn(f"skipped {days_of(days)}: {reason}")
    if not result.counted:
        print("pacetex: nothing added" if result.skipped else
              "pacetex: nothing to backfill: no commit changes a .tex file before the first day logged"
              + (f" (and on or after {args.since})" if args.since else ""))
        return
    if args.dry_run:
        for commit, words, total_row, file_rows in result.counted:
            logs = " + ".join(name for name, added in (("totals", total_row), ("per file", file_rows)) if added)
            print(f"  {commit.day}  {commit.short:<9}  {words:>8,}  {logs}")
    added = [f"{n} rows to {cfg.rel(path)}" for n, path in ((result.total_rows, cfg.csv),
                                                             (result.file_rows, cfg.files_csv)) if n]
    print(f"pacetex: {'would add' if args.dry_run else 'added'} {' and '.join(added)}, from the commits of "
          f"{days_of([commit.day for commit, *_ in result.counted])}")
    if args.plot and not args.dry_run:
        history.plot(cfg)
        print(f"pacetex: wrote {cfg.rel(cfg.plot)}")


def find_main(root: Path) -> str | None:
    """The .tex file in `root` with a \\documentclass (other than subfiles), preferring main.tex."""
    mains = []
    for path in sorted(root.glob("*.tex")):
        text = COMMENT_RE.sub("", path.read_text(encoding="utf-8", errors="replace"))
        if re.search(r"\\documentclass\s*(\[[^\]]*\])?\s*\{(?!subfiles\})", text):
            mains.append(path.name)
    for preferred in ("main.tex", "thesis.tex"):
        if preferred in mains:
            return preferred
    return mains[0] if mains else None


def cmd_init(args):
    root = Path(args.project).resolve()
    path = root / CONFIG_NAME
    if path.exists() and not args.force:
        die(f"{path} already exists (use --force to overwrite it)")
    main = args.main or find_main(root)
    if main is None:
        warn(f"no .tex file with a \\documentclass in {root}; edit `include` in {CONFIG_NAME}")
        main = "main.tex"
    goal_date = dt.date.today().replace(year=dt.date.today().year + 1, day=1).isoformat()
    path.write_text(TEMPLATE.format(include=f'include = ["{main}"]',
                                    pdf=f'pdf = "{Path(main).with_suffix(".pdf").as_posix()}"', goal_date=goal_date))
    print(f"pacetex: wrote {path} (counting {main} and the files it includes)")
    print("Next: check the include/exclude lists, then run `pacetex status`. To log every build, add the LaTeX")
    print("Workshop recipe from examples/latex-workshop-settings.json in the PaceTex repository (see its README).")
    scripts = Path(sys.executable).parent       # where pip put the pacetex command
    for script in (scripts / "pacetex", scripts / "pacetex.exe"):
        if script.is_file():
            print(f"In it, replace /path/to/pacetex with {script}")


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-C", "--project", type=Path, default=Path("."), metavar="DIR",
                        help=f"project folder; {CONFIG_NAME} is looked for here and in its parents (default: .)")
    pdf = argparse.ArgumentParser(add_help=False)
    pdf.add_argument("--pdf", type=lambda p: Path(p).resolve(), help="compiled PDF (default: `pdf` in the config)")

    parser = argparse.ArgumentParser(prog="pacetex", description="Log LaTeX word and page counts on every build, and plot them over time.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", parents=[common], help=f"create {CONFIG_NAME} for a LaTeX project")
    p.add_argument("--main", help="main .tex file, relative to the project (default: detected)")
    p.add_argument("--force", action="store_true", help=f"overwrite an existing {CONFIG_NAME}")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("log", parents=[common, pdf], help="count words and pages and add them to the log")
    p.add_argument("--plot", action="store_true", help="also update the plot")
    p.add_argument("--strict", action="store_true", help="exit with an error if counting fails (default: warn)")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("status", parents=[common, pdf], help="show the counts per file, without logging")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("plot", parents=[common], help="plot the logged counts over time")
    p.set_defaults(func=cmd_plot)

    p = sub.add_parser("backfill", parents=[common],
                       help="add the word counts of past days from the git history, before the first day logged")
    p.add_argument("--totals-only", action="store_true",
                   help="add only total words to the log, not words per file and chapter")
    p.add_argument("--since", type=dt.date.fromisoformat, metavar="YYYY-MM-DD", help="skip commits before this day")
    p.add_argument("--dry-run", action="store_true", help="list the days and counts, without writing the logs")
    p.add_argument("--plot", action="store_true", help="also update the plot")
    p.set_defaults(func=cmd_backfill)

    args = parser.parse_args(argv)
    args.func(args)
