"""Group the counted files into chapters, for the plot."""
from __future__ import annotations

from pathlib import Path

from .config import Config
from .count import collect_files, first_chapter


def _title(path: Path) -> str:
    """The first \\chapter{...} title in the file as plain text (as texcount names it), or else its file name."""
    return first_chapter(path) or path.stem


def chapters(cfg: Config) -> tuple[list[str], dict[str, str]]:
    """Chapter names in reading order, and the chapter of each counted file (keyed by path relative to the project).

    A file's chapter is the one `[chapters]` gives it, or else its top-level file's: a file the main file
    includes directly, or the main file itself."""
    try:
        files, _, tops = collect_files(cfg)
    except OSError:
        return [], {}
    titles, of = {}, {}
    for path in files:
        rel = cfg.rel(path)
        name = cfg.chapter_of(rel)
        if name is None:
            top = tops[path]
            if top not in titles:
                titles[top] = _title(top)
            name = titles[top]
        of[rel] = name
    return list(dict.fromkeys(of.values())), of
