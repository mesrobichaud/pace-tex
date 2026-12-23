"""The progress log (one CSV row per build) and its plot."""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import Config

FIELDS = ("timestamp", "commit", "words", "pages")
FILE_FIELDS = ("timestamp", "file", "chapter", "words")


def read(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def add_rows(path: Path, fields: tuple[str, ...], rows: list[dict]):
    """Append `rows` to the CSV at `path`, writing the header first if the file is new or empty. A file written with
    other columns (an older format) is first rewritten with `fields`, its rows keeping the values they have."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = None
    if path.is_file():
        with open(path, newline="") as f:
            header = next(csv.reader(f), None)
    if header and tuple(header) != fields:
        old = read(path)
        with open(path, "w", newline="") as f:
            writer = csv.DictWriter(f, fields, extrasaction="ignore", restval="")
            writer.writeheader()
            writer.writerows(old)
    with open(path, "a", newline="") as f:
        writer = csv.DictWriter(f, fields, extrasaction="ignore", restval="")
        if not header:
            writer.writeheader()
        writer.writerows(rows)


def prepend_rows(path: Path, fields: tuple[str, ...], rows: list[dict]):
    """Write `rows` before the rows already in the CSV at `path` (rewritten with `fields`, e.g. to add a column). The
    new file is written beside it, then moved over it, so an error leaves the log as it was."""
    old = read(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", newline="") as f:
        writer = csv.DictWriter(f, fields, extrasaction="ignore", restval="")
        writer.writeheader()
        writer.writerows(rows)
        writer.writerows(old)
    tmp.replace(path)


def file_rows(timestamp: str, counts: dict[str, list[tuple[str, int]]]) -> list[dict]:
    """Rows of the per-file log for one build: one per file and chapter (see count.count_chapters)."""
    return [{"timestamp": timestamp, "file": name, "chapter": title, "words": n}
            for name, chapters in counts.items() for title, n in chapters]


def append_files(path: Path, timestamp: str, counts: dict[str, list[tuple[str, int]]]) -> bool:
    """Add a row per file and chapter for this build, unless the last build of the same day had the same counts.
    True if added. After a gap of more than a day, the latest counts are first repeated on the day before, as in
    `append`."""
    new = file_rows(timestamp, counts)
    if not new:
        return False
    rows = read(path)
    if rows:
        try:
            latest_time = max(r["timestamp"] for r in rows)
            latest = [r for r in rows if r["timestamp"] == latest_time]
            if latest_time[:10] == timestamp[:10] and (
                    {(r["file"], r.get("chapter") or ""): r["words"] for r in latest}
                    == {(r["file"], r["chapter"]): str(r["words"]) for r in new}):
                return False
            day_before = date.fromisoformat(timestamp[:10]) - timedelta(days=1)
            if date.fromisoformat(latest_time[:10]) < day_before:
                new[:0] = [{**r, "timestamp": day_before.isoformat()} for r in latest]
        except (KeyError, TypeError, ValueError):
            pass                                # a malformed row: log this build as it is
    add_rows(path, FILE_FIELDS, new)
    return True


def append(path: Path, row: dict) -> bool:
    """Add `row` unless it repeats the counts and commit of the last row of the same day. True if added.

    After a gap of more than a day, the latest counts are first repeated on the day before `row`, so the plot
    stays flat over the days without work instead of rising steadily across them."""
    rows = read(path)
    new = []
    if rows:
        last = rows[-1]
        if last["timestamp"][:10] == row["timestamp"][:10] and all(
                last[k] == str(row[k]) for k in ("commit", "words", "pages")):
            return False
        latest = max(rows, key=lambda r: r["timestamp"])
        try:
            day_before = date.fromisoformat(row["timestamp"][:10]) - timedelta(days=1)
            if date.fromisoformat(latest["timestamp"][:10]) < day_before:
                new.append({**{k: latest[k] for k in FIELDS}, "timestamp": day_before.isoformat()})
        except (KeyError, TypeError, ValueError):
            pass                                # a malformed row; `daily` reports it
    new.append(row)
    add_rows(path, FIELDS, new)
    return True


class LogError(Exception):
    pass


def daily(rows: list[dict]) -> dict[str, dict]:
    """The last row of each day, keyed by date (YYYY-MM-DD), in date order (rows may be added out of order)."""
    for line, row in enumerate(rows, start=2):
        try:
            datetime.fromisoformat(row["timestamp"])
            int(row["words"]), int(row["pages"] or 0)
        except (KeyError, TypeError, ValueError):
            raise LogError(f"can't read line {line}: {','.join(map(str, row.values()))!r} (expected e.g. "
                           f"2026-10-20,,12500,41 or 2026-10-20T14:30:00,,12500,)") from None
    return {row["timestamp"][:10]: row for row in sorted(rows, key=lambda row: row["timestamp"])}


def daily_files(rows: list[dict]) -> dict[str, dict[tuple[str, str], int]]:
    """Words per (file, chapter title) in the last build of each day, keyed by date (YYYY-MM-DD), in date order.
    Rows from before the chapter column existed have the title ""."""
    builds: dict[str, dict[tuple[str, str], int]] = {}
    for line, row in enumerate(rows, start=2):
        try:
            datetime.fromisoformat(row["timestamp"])
            builds.setdefault(row["timestamp"], {})[(row["file"], row.get("chapter") or "")] = int(row["words"])
        except (KeyError, TypeError, ValueError):
            raise LogError(f"can't read line {line} of the per-file log: {','.join(map(str, row.values()))!r} "
                           f"(expected e.g. 2026-10-20T14:30:00,chapters/intro.tex,Introduction,3412)") from None
    return {time[:10]: words for time, words in sorted(builds.items())}


def counted(cfg: Config) -> tuple[dict[str, dict], dict[str, dict[tuple[str, str], int]]]:
    """`daily` and `daily_files` of the logs, less the files the current `exclude` matches: their words are taken
    out of the per-file counts and the total of every day that has per-file counts. So a file excluded today doesn't
    show as words removed today. Days logged before per-file counts were kept stay as logged."""
    days = daily(read(cfg.csv))
    file_days = daily_files(read(cfg.files_csv))
    excluded = {f for words in file_days.values() for f, _ in words if cfg.is_excluded(cfg.root / f)}
    if not excluded:
        return days, file_days
    for day, words in file_days.items():
        cut = sum(n for (f, _), n in words.items() if f in excluded)
        file_days[day] = {key: n for key, n in words.items() if key[0] not in excluded}
        if cut and day in days:
            days[day] = {**days[day], "words": str(int(days[day]["words"]) - cut)}
    return days, file_days


# The plot's style: a blue total line and strips, pastel chapter fills, warm text and hairlines, monospace numbers
# and uppercase labels.
INK, MUTED = "#1c1b19", "#686359"
BLUE = "#257de0"
GRID = "#e5e4e3"
LANE = "#f1f0ef"                # an empty chapter strip
WASH = "#e9f2fc"                # under the total where there are no per-chapter counts (the blue at 10%)
CHAPTER_COLORS = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")
OTHER, OTHER_COLOR = "Other", "#a8a196"
PASTEL = 0.38                   # share of the chapter color in its fill (the rest is white)
BINS = (1, 150, 350, 600, 900)  # words changed in a day, for the strip shades
SHADES = ("#b6d5f8", "#84b9f3", "#519ced", "#2370cd", "#0f4a96")   # words added: light to dark blue, one per bin
CUT_SHADES = ("#f9cccc", "#f3a1a1", "#ec6f70", "#d23a3b", "#9e2425")   # words removed: the same steps in red


def _pastel(color: str) -> str:
    return "#" + "".join(f"{round(255 - PASTEL * (255 - int(color[i:i + 2], 16))):02x}" for i in (1, 3, 5))


def _fonts() -> tuple[list[str], list[str]]:
    """Installed sans and monospace fonts, best first (matplotlib warns on every missing one)."""
    from matplotlib import font_manager

    have = {f.name for f in font_manager.fontManager.ttflist}

    def pick(names):
        return [n for n in names[:-1] if n in have] + names[-1:]

    return (pick(["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]),
            pick(["SF Mono", "Menlo", "Consolas", "DejaVu Sans Mono"]))


def chapter_series(cfg: Config, file_days: dict[str, dict[tuple[str, str], int]]
                   ) -> list[tuple[str, str, list[int]]]:
    """For each chapter in reading order: (name, color, words on each day of `file_days`). At most 8 chapters: past
    that, the last ones are shown as "Other", as are files no longer counted. Empty if there is only one chapter.

    A row of the per-file log is assigned to a chapter by, in order:
    1. `[chapters]`, matching its file path, or else its \\chapter title;
    2. its file, if the file holds at most one chapter today: the file's chapter in the include tree, named by its
       current title (so a chapter renamed in its own file keeps its history);
    3. its \\chapter title (chapters written in one file; a chapter file moved or renamed keeps its title);
    4. text outside any \\chapter in a file of several chapters: a group named after the file;
    5. "Other"."""
    from .chapters import chapters

    if not file_days:
        return []
    _, of = chapters(cfg)
    latest = file_days[list(file_days)[-1]]
    titles_now: dict[str, list[str]] = {}
    for f, title in latest:                     # in document order, as texcount listed them
        titles_now.setdefault(f, []).append(title)
    several = {f for f, titles in titles_now.items() if sum(1 for t in titles if t) > 1}

    def name(f, title):
        return (cfg.chapter_of(f) or (title and cfg.chapter_titled(title))
                or (of[f] if f in of and f not in several else None)
                or title or (Path(f).stem if f in of else None) or OTHER)

    keys = {key for words in file_days.values() for key in words}
    group = {key: name(*key) for key in keys}
    has_words = {group[key] for words in file_days.values() for key, n in words.items() if n}
    in_order = [group.get((f, t)) or name(f, t) for f in of for t in titles_now.get(f, [""])]
    names = [n for n in dict.fromkeys(in_order) if n in has_words]
    names += sorted(has_words - set(names) - {OTHER})       # no longer in the document
    if OTHER in has_words:
        names.append(OTHER)
    if len(names) < 2:
        return []
    if len(names) > len(CHAPTER_COLORS):
        names = names[:len(CHAPTER_COLORS) - 1] + [OTHER]
    group = {key: (g if g in names else OTHER) for key, g in group.items()}
    series = []
    for i, chapter in enumerate(names):
        words = [sum(n for key, n in file_days[day].items() if group[key] == chapter) for day in file_days]
        series.append((chapter, OTHER_COLOR if chapter == OTHER else CHAPTER_COLORS[i], words))
    return series


def _tiles(cfg: Config, days: dict[str, dict]) -> list[tuple[str, str, str]]:
    """(label, value, note) for the latest counts and the goal, shown above the chart."""
    import math

    dates = list(days)
    words = int(days[dates[-1]]["words"])
    goal, goal_date = cfg.goal_words, cfg.goal_date
    tiles = [("WORDS", f"{words:,}", f"of {goal:,}" if goal else "")]
    if len(dates) > 1:
        last = date.fromisoformat(dates[-1])
        label = "TODAY" if last == date.today() else f"{last:%b} {last.day}".upper()
        tiles.append((label, f"{words - int(days[dates[-2]]['words']):+,}", "words"))
    pages = [r["pages"] for r in days.values() if r["pages"]]
    if pages:
        tiles.append(("PAGES", f"{int(pages[-1]):,}", f"of {cfg.goal_pages:,}" if cfg.goal_pages else ""))
    if goal and words >= goal:
        tiles.append(("GOAL", "reached", ""))
    elif goal:
        left = goal - words
        n = (goal_date - date.today()).days if goal_date else 0
        if n > 0:
            tiles.append(("TO GOAL", f"{math.ceil(left / n):,}/day", f"until {goal_date:%b} {goal_date.day}, {goal_date.year}"))
        else:
            tiles.append(("TO GOAL", f"{left:,}", f"words; {goal_date} has passed" if goal_date else "words"))
    return tiles


def since(days: dict[str, dict], start: date | None) -> dict[str, dict]:
    """The days from `start` on (all if None). If there are days before it, the last of them is moved to `start`,
    so the plot starts at the counts it had then."""
    if start is None:
        return days
    first = start.isoformat()
    before = [day for day in days if day < first]
    kept = {day: counts for day, counts in days.items() if day >= first}
    if before and first not in kept:
        kept = {first: days[before[-1]], **kept}
    return kept


def plot(cfg: Config):
    """The latest counts, total words over time split into chapters, and a strip per chapter shaded on the days
    it changed."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    from matplotlib.transforms import blended_transform_factory

    days, file_days = counted(cfg)
    if not days:
        return
    tiles = _tiles(cfg, days)
    start = cfg.window_start(date.fromisoformat(list(days)[-1]))
    days = since(days, start)
    file_days = since(file_days, start)
    series = chapter_series(cfg, file_days)
    sans, mono = _fonts()

    def num(day):
        return mdates.date2num(datetime.fromisoformat(day))

    dates = list(days)
    xs, ys = [num(d) for d in dates], [int(days[d]["words"]) for d in dates]

    # Layout, in inches from the top: the title (if any), tiles, chart, then the chapter strips.
    W, L, R, PAD, ROW = 6.2, 1.3, 0.62, 0.15, 0.26
    tiles_top = 0.42 if cfg.title else 0
    chart_top, chart_h = tiles_top + 0.95, 1.45
    strips_top = chart_top + chart_h + 0.45
    H = (strips_top + ROW * len(series) if series else chart_top + chart_h) + 0.38

    with plt.rc_context({"font.family": "sans-serif", "font.sans-serif": sans, "font.monospace": mono,
                         "font.size": 8, "axes.linewidth": 0.6}):
        fig = plt.figure(figsize=(W, H), dpi=150, facecolor="white")

        def axes(top, h):
            ax = fig.add_axes((L / W, (H - top - h) / H, (W - L - R) / W, h / H))
            for side in ax.spines.values():
                side.set_visible(False)
            ax.tick_params(length=0, labelsize=7, labelcolor=MUTED)
            return ax

        def fig_text(x, top, text, **kw):
            fig.text(x / W, 1 - top / H, text, **{"color": MUTED, "va": "baseline", **kw})

        if cfg.title:
            fig_text(PAD, 0.33, cfg.title, fontsize=12, weight="bold", color=INK)
        for i, (label, value, note) in enumerate(tiles):
            x = PAD + i * 1.4
            fig_text(x, tiles_top + 0.27, label, family="monospace", fontsize=6.5)
            fig_text(x, tiles_top + 0.56, value, family="monospace", fontsize=15, color=INK)
            fig_text(x, tiles_top + 0.74, note, fontsize=7)

        # Total words: the ink line over chapter layers (or a plain wash before per-file counts were logged).
        ax = axes(chart_top, chart_h)
        ax.fill_between(xs, ys, color=WASH, linewidth=0, zorder=1)
        if series:
            fx = [num(d) for d in file_days]
            base = [0] * len(fx)
            for i, (_, color, words) in enumerate(series):
                top = [b + n for b, n in zip(base, words)]
                ax.fill_between(fx, base, top, color=_pastel(color), linewidth=0, zorder=2)
                if i < len(series) - 1:
                    ax.plot(fx, top, color="white", linewidth=0.7, zorder=2.5)
                base = top
        ax.plot(xs, ys, color=BLUE, linewidth=1.8, solid_capstyle="round", solid_joinstyle="round", zorder=3)
        ax.plot(xs[-1], ys[-1], "o", color=BLUE, markersize=5.5, markeredgecolor="white", markeredgewidth=1.4,
                clip_on=False, zorder=4)
        peak = max(max(ys), 1)
        step = next(s * 10 ** e for e in range(9) for s in (1, 2, 5) if s * 10 ** e >= peak / 5)
        ax.set_ylim(0, -(-peak * 1.08 // step) * step)
        ticks = [step * k for k in range(1, int(ax.get_ylim()[1] // step) + 1)]
        ax.set_yticks(ticks)
        ax.yaxis.tick_right()
        ax.yaxis.set_major_formatter(lambda v, _: f"{v / 1000:g}K" if step >= 1000 else f"{v:,.0f}")
        for t in ticks:
            ax.axhline(t, color=GRID, linewidth=0.6, zorder=0)
        ax.axhline(0, color=GRID, linewidth=0.6, zorder=0)
        left = blended_transform_factory(fig.transFigure, ax.transAxes)
        ax.text(PAD / W, 1, "TOTAL", transform=left, family="monospace", fontsize=6.5, color=MUTED, va="top")
        if series:
            ax.text(PAD / W, 0.88, "by chapter", transform=left, fontsize=7, color=MUTED, va="top")
        charts = [ax]

        # One strip per chapter, shaded by the words it changed each day.
        if series:
            ax = axes(strips_top, ROW * len(series))
            ax.set_ylim(len(series), 0)
            ax.set_yticks([])
            fx = [num(d) for d in file_days]
            rows = blended_transform_factory(fig.transFigure, ax.transData)
            for r, (chapter, color, words) in enumerate(series):
                ax.add_patch(Rectangle((xs[0] - 0.5, r + 0.18), xs[-1] - xs[0] + 1, 0.64, color=LANE, linewidth=0))
                for j in range(1, len(words)):
                    change = words[j] - words[j - 1]
                    if abs(change) >= BINS[0]:
                        shade = (SHADES if change > 0 else CUT_SHADES)[sum(abs(change) >= b for b in BINS) - 1]
                        ax.add_patch(Rectangle((fx[j] - 0.42, r + 0.18), 0.84, 0.64, facecolor=shade, linewidth=0))
                ax.add_patch(Rectangle((PAD / W, r + 0.3), 0.1 / W, 0.4, transform=rows, color=_pastel(color),
                                       clip_on=False))
                short = chapter if len(chapter) <= 16 else chapter[:14].rstrip() + "…"
                ax.text((PAD + 0.17) / W, r + 0.5, short, transform=rows, color=INK, va="center")
                ax.text(1 - PAD / W, r + 0.5, f"{words[-1]:,}", transform=rows, family="monospace", fontsize=7,
                        color=MUTED, va="center", ha="right")
            y = strips_top - 0.16
            fig_text(PAD, y, "BY CHAPTER", family="monospace", fontsize=6.5)
            key = W - R - len(SHADES) * 0.12 - 0.3
            fig_text(key - 0.05, y, "LESS", family="monospace", fontsize=6, ha="right")
            for i, shade in enumerate(SHADES):
                fig.patches.append(Rectangle(((key + i * 0.12) / W, 1 - (y + 0.01) / H), 0.1 / W, 0.1 / H,
                                             transform=fig.transFigure, facecolor=shade, linewidth=0))
            fig_text(key + len(SHADES) * 0.12 + 0.03, y, "MORE", family="monospace", fontsize=6)
            charts.append(ax)

        # A shared date axis: month gridlines, labelled at the bottom.
        first, last = datetime.fromisoformat(dates[0]), datetime.fromisoformat(dates[-1])
        months = [datetime(y, m, 1) for y in range(first.year, last.year + 1) for m in range(1, 13)
                  if first < datetime(y, m, 1) <= last]
        if len(months) >= 2:
            ticks = [mdates.date2num(m) for m in months[::1 if len(months) <= 12 else 3]]
            label = "{:%b}"
        else:
            ticks = [xs[0], xs[-1]] if xs[-1] > xs[0] else [xs[0]]
            label = "{0:%b} {0.day}"
        for ax in charts:
            ax.set_xlim(xs[0] - 0.5, xs[-1] + 0.5)
            ax.set_xticks(ticks)
            ax.xaxis.set_major_formatter(lambda v, _: label.format(mdates.num2date(v)).upper())
            ax.tick_params(axis="x", labelbottom=ax is charts[-1], pad=6)
            for t in ticks if len(months) >= 2 else []:
                ax.axvline(t, color=GRID, linewidth=0.6, zorder=0)
            for t in ax.get_xticklabels() + ax.get_yticklabels():
                t.set_family("monospace")
        if len(months) < 2 and len(ticks) == 2:
            charts[-1].get_xticklabels()[0].set_ha("left")
            charts[-1].get_xticklabels()[-1].set_ha("right")

        cfg.plot.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(cfg.plot, facecolor="white")
        plt.close(fig)
