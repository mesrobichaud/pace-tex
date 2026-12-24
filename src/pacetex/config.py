"""Find and read a project's pacetex.toml."""
from __future__ import annotations

import calendar
import datetime as dt
import re
import sys
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

CONFIG_NAME = "pacetex.toml"
OLD_CONFIG_NAME = "tex-pace.toml"    # the name before the project was renamed PaceTex; still read
WINDOW_RE = re.compile(r"(\d+)\s*(day|week|month|year)s?")

TEMPLATE = """\
# PaceTex configuration. Paths are relative to this file. See the PaceTex README for details and examples.

title = ""                     # optional: shown at the top of the plot, e.g. "PhD thesis"
{include:<31}# files to count (globs allowed); the files they \\input or \\include are counted too
exclude = []                   # files not counted, e.g. ["frontmatter/*", "appendix*.tex"]
follow_inputs = true           # false: count only the files matched by `include`
{pdf:<31}# PDF for the page count, when --pdf isn't given

[words]
headers = false                # also count words in \\section{{...}} etc.
captions = false               # also count words in figure and table captions
texcount = "texcount"          # path to texcount, if it isn't on PATH
texcount_args = []             # extra texcount arguments, e.g. ["-incbib"]

[pages]
start_label = ""               # start at the page numbered this, e.g. "1" ("" = first page of the PDF)
end_bookmarks = []             # stop before the bookmark with this title, e.g. ["References"] ([] = end of PDF)

[output]
csv = "progress/progress.csv"
files_csv = "progress/files.csv"   # words in each counted file, per build
plot = "progress/progress.png"

[plot]
window = "6 months"            # the time the plot shows, up to the last build: e.g. "8 weeks", "1 year" or "all"

[goal]                         # optional
# words = 80000
# pages = 200
# date = {goal_date}

[chapters]                     # optional: how the plot groups files into chapters. By default each file the
                               # main file includes is a chapter (with the files it includes), named by its
                               # \\chapter{{...}} title. Names listed here take the files their patterns match:
# "Introduction" = ["chapters/intro*"]
# "Methods" = ["chapters/methods/*", "appendix-b"]
"""


class ConfigError(Exception):
    pass


@dataclass
class Config:
    path: Path
    title: str
    include: list[str]
    exclude: list[str]
    follow_inputs: bool
    pdf: Path
    headers: bool
    captions: bool
    texcount: str
    texcount_args: list[str]
    start_label: str
    end_bookmarks: list[str]
    csv: Path
    files_csv: Path
    plot: Path
    window: tuple[int, str] | None      # e.g. (6, "month"); None = all
    goal_words: int | None
    goal_pages: int | None
    goal_date: dt.date | None
    chapters: dict[str, list[str]]

    @property
    def root(self) -> Path:
        return self.path.parent

    def rel(self, path: Path) -> str:
        """`path` relative to the project root (absolute if it is outside it), with forward slashes."""
        try:
            return path.relative_to(self.root).as_posix()
        except ValueError:
            return path.as_posix()

    def is_excluded(self, path: Path) -> bool:
        return _matches(self.rel(path), self.exclude)

    def chapter_of(self, rel: str) -> str | None:
        """The chapter `[chapters]` assigns the file at `rel` (relative to the project) to, if any."""
        for name, patterns in self.chapters.items():
            if _matches(rel, patterns):
                return name
        return None

    def chapter_titled(self, title: str) -> str | None:
        """The chapter `[chapters]` assigns a \\chapter{title} to, if any (e.g. an old title of a renamed chapter)."""
        for name, patterns in self.chapters.items():
            if any(fnmatch(title, pattern) for pattern in patterns):
                return name
        return None

    def window_start(self, last: dt.date) -> dt.date | None:
        """The first day the plot shows when the last build was on `last` (None: all of them)."""
        if self.window is None:
            return None
        n, unit = self.window
        if unit in ("day", "week"):
            return last - dt.timedelta(days=n * (7 if unit == "week" else 1))
        year, month = divmod(last.year * 12 + last.month - 1 - n * (12 if unit == "year" else 1), 12)
        return dt.date(year, month + 1, min(last.day, calendar.monthrange(year, month + 1)[1]))


def _window(path: Path, text: str) -> tuple[int, str] | None:
    text = text.strip().lower()
    if text == "all":
        return None
    match = WINDOW_RE.fullmatch(text)
    if not match or int(match[1]) == 0:
        raise ConfigError(f'{path}: `plot.window` should be e.g. "6 months", "8 weeks", "1 year" or "all", '
                          f'not {text!r}')
    return int(match[1]), match[2]


def _matches(rel: str, patterns: list[str]) -> bool:
    """A pattern without a "/" matches a file name in any folder; with one, the whole path. ".tex" is optional."""
    for pattern in patterns:
        for pat in (pattern, pattern + ".tex"):
            if fnmatch(rel, pat) or ("/" not in pat and PurePosixPath(rel).match(pat)):
                return True
    return False


def find(start: Path) -> Path | None:
    """The nearest pacetex.toml (or tex-pace.toml, its old name) in `start` or one of its parents."""
    start = start.resolve()
    for folder in (start, *start.parents):
        for name in (CONFIG_NAME, OLD_CONFIG_NAME):
            if (folder / name).is_file():
                return folder / name
    return None


def load(start: Path) -> Config:
    path = find(start)
    if path is None:
        raise ConfigError(f"no {CONFIG_NAME} in {start.resolve()} or its parents (create one with `pacetex init`)")
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from None

    def get(table, key, kind, default):
        section = data if table is None else data.get(table, {})
        value = section.get(key, default)
        if value is not None and not isinstance(value, kind):
            name = key if table is None else f"{table}.{key}"
            raise ConfigError(f"{path}: `{name}` should be {getattr(kind, '__name__', kind)}, not {value!r}")
        if kind is list and value and not all(isinstance(v, str) for v in value):
            raise ConfigError(f"{path}: `{key}` should be a list of strings")
        return value

    root = path.parent
    include = get(None, "include", list, None)
    if not include:
        raise ConfigError(f"{path}: `include` should list at least one .tex file")
    chapters = data.get("chapters", {})
    if not isinstance(chapters, dict) or not all(
            isinstance(v, list) and all(isinstance(p, str) for p in v) for v in chapters.values()):
        raise ConfigError(f'{path}: `[chapters]` should give each chapter a list of file patterns, '
                          f'e.g. "Introduction" = ["chapters/intro*"]')
    return Config(
        path=path,
        title=get(None, "title", str, "").strip(),
        include=include,
        exclude=get(None, "exclude", list, []),
        follow_inputs=get(None, "follow_inputs", bool, True),
        pdf=root / get(None, "pdf", str, "main.pdf"),
        headers=get("words", "headers", bool, False),
        captions=get("words", "captions", bool, False),
        texcount=get("words", "texcount", str, "texcount"),
        texcount_args=get("words", "texcount_args", list, []),
        start_label=get("pages", "start_label", str, ""),
        end_bookmarks=get("pages", "end_bookmarks", list, []),
        csv=root / get("output", "csv", str, "progress/progress.csv"),
        files_csv=root / get("output", "files_csv", str, "progress/files.csv"),
        plot=root / get("output", "plot", str, "progress/progress.png"),
        window=_window(path, get("plot", "window", str, "6 months")),
        goal_words=get("goal", "words", int, None),
        goal_pages=get("goal", "pages", int, None),
        goal_date=get("goal", "date", dt.date, None),
        chapters=chapters,
    )
