"""Word counts (via TeXcount), page counts (via pypdf) and the git commit of a project."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .config import Config

COMMENT_RE = re.compile(r"(?<!\\)%.*")
INCLUDE_RE = re.compile(
    r"\\(?:(?P<cmd>input|include|subfileinclude|subfile)\s*\{(?P<file>[^}]*)\}"
    r"|(?P<imp>(?:sub)?(?:import|inputfrom|includefrom))\*?\s*\{(?P<dir>[^}]*)\}\s*\{(?P<ifile>[^}]*)\})")
CHAPTER_RE = re.compile(r"\\chapter\*?\s*(?:\[[^\]]*\])?\s*\{((?:[^{}]|\{[^{}]*\})*)\}")
SUBCOUNT_RE = re.compile(r"^\s+(\d+)\+(\d+)\+(\d+) \([^)]*\) (.*)$")
TOTAL_RE = re.compile(r"^(Words in text|Words in headers|Words outside text \(captions, etc\.\)): (\d+)$")
TOTAL_KEYS = ("Words in text", "Words in headers", "Words outside text (captions, etc.)")


class CountError(Exception):
    pass


def _resolve(name: str, folders: list[Path]) -> Path | None:
    """The .tex file LaTeX would load for \\input{name}, looked for in each of `folders`."""
    name = name.strip()
    candidate = name if name.endswith(".tex") else name + ".tex"
    for folder in folders:
        if (folder / candidate).is_file():
            return (folder / candidate).resolve()
    return None


def collect_files(cfg: Config) -> tuple[list[Path], list[str], dict[Path, Path]]:
    """The files to count, in reading order, warnings about inputs that could not be found, and the top-level
    file of each: a file matched by `include`, or a file one of those includes directly (a chapter, usually)."""
    files, seen, warnings, tops = [], set(), [], {}

    def visit(path: Path, base: Path, top: Path | None):
        if path in seen:
            return
        seen.add(path)
        if cfg.is_excluded(path):
            return
        files.append(path)
        tops[path] = top or path
        if not cfg.follow_inputs:
            return
        text = COMMENT_RE.sub("", path.read_text(encoding="utf-8", errors="replace"))
        for m in INCLUDE_RE.finditer(text):
            if m["cmd"]:
                name, folders, child_base = m["file"], [base, path.parent], base
            else:                                       # \import{dir}{file}: dir is from the project root,
                sub = m["imp"].startswith("sub")        # \subimport{dir}{file}: from the importing file
                folder = (base if sub else cfg.root) / m["dir"].strip()
                name, folders = m["ifile"], [folder] + ([path.parent / m["dir"].strip()] if sub else [])
                child_base = folder
            child = _resolve(name, folders)
            if child:
                visit(child, child_base if m["cmd"] else child.parent, top or child)
            elif Path(name.strip()).suffix in ("", ".tex"):     # \input{plot.pgf} etc. are not text
                warnings.append(f"{cfg.rel(path)}: could not find the file in {m[0]}")

    for pattern in cfg.include:
        matches = sorted(cfg.root.glob(pattern))
        if not matches:
            warnings.append(f"`include` pattern {pattern!r} matches no files in {cfg.root} (paths are relative to {cfg.path.name})")
        for match in matches:
            visit(match.resolve(), cfg.root, None)
    return files, warnings, tops


def clean_heading(title: str) -> str:
    """A chapter title as plain text: LaTeX commands and braces removed (`A \\emph{new} method` -> `A new method`)."""
    title = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?", " ", title).replace("~", " ")
    return " ".join(re.sub(r"[{}\\]", "", title).split())


def first_chapter(path: Path) -> str:
    """The title of the first \\chapter in the file, as plain text ("" if it has none or can't be read)."""
    try:
        text = COMMENT_RE.sub("", path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""
    m = CHAPTER_RE.search(text)
    return clean_heading(m[1]) if m else ""


def count_chapters(cfg: Config, files: list[Path]) -> dict[str, list[tuple[str, int]]]:
    """Words in each file, split by \\chapter: for each file (keyed by path relative to the project root), the
    chapters it contains in document order, as (title, words). Text before a file's first \\chapter, and a file
    without one, has the title ""."""
    if not files:
        return {}
    names = [cfg.rel(f) for f in files]
    try:
        run = subprocess.run([cfg.texcount, "-utf8", "-sub=chapter", *cfg.texcount_args, *names], cwd=cfg.root,
                             capture_output=True, text=True)
    except FileNotFoundError:
        raise CountError(f"`{cfg.texcount}` not found: install it (`tlmgr install texcount`, e.g. for TinyTeX), "
                         f"or set words.texcount in {cfg.path.name} to its full path") from None
    if run.returncode != 0:
        raise CountError(f"texcount failed: {run.stderr.strip() or run.stdout.strip()}")

    def words(text, headers, captions):
        return int(text) + cfg.headers * int(headers) + cfg.captions * int(captions)

    # texcount prints a block per file: "File: <name>", its totals, then (if it has chapters) "Subcounts:" with a
    # line per chapter. A last block, "Total", sums the files.
    counts, totals, name = {}, {}, None
    for line in run.stdout.splitlines():
        if line.startswith("File: "):
            name = line[6:].strip()
            counts[name], totals[name] = [], ["0", "0", "0"]
        elif line.strip() == "Total":
            break
        elif name is not None and (m := TOTAL_RE.match(line)):
            totals[name][TOTAL_KEYS.index(m[1])] = m[2]
        elif name is not None and (m := SUBCOUNT_RE.match(line)):
            label = m[4].strip()
            title = clean_heading(label[len("Chapter:"):]) if label.startswith("Chapter:") else ""
            counts[name].append((title, words(*m.group(1, 2, 3))))
    result = {}
    for path, name in zip(files, names):
        if counts.get(name):
            chapters = counts[name]
        elif name in totals:                    # no subcounts: no \chapter, or one starting the file
            chapters = [(first_chapter(path), words(*totals[name]))]
        else:                                   # texcount printed nothing for it
            chapters = [("", 0)]
        merged: dict[str, int] = {}
        for title, n in chapters:               # e.g. text before the first \chapter and a \part both have ""
            merged[title] = merged.get(title, 0) + n
        result[name] = list(merged.items())
    return result


def _bookmarks(outline):
    for item in outline:
        if isinstance(item, list):
            yield from _bookmarks(item)
        else:
            yield item


def count_pages(cfg: Config, pdf: Path) -> int:
    """Pages from the one labelled start_label to the page before the last end bookmark (or the end)."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if not pdf.is_file():
        raise CountError(f"PDF not found: {pdf}")
    try:
        reader = PdfReader(pdf)
        labels = reader.page_labels
        start = labels.index(cfg.start_label) if cfg.start_label in labels else 0
        end = len(reader.pages)
        titles = {t.strip().lower() for t in cfg.end_bookmarks}
        for item in _bookmarks(reader.outline):
            if item.title.strip().lower() in titles:
                end = reader.get_destination_page_number(item)
    except (PyPdfError, OSError) as e:
        raise CountError(f"could not read {pdf}: {e}") from None
    return max(end - start, 0)


def git_commit(root: Path) -> str:
    """Short hash of HEAD, with "+" if there are uncommitted changes ("" outside a git repository)."""
    def git(*args):
        try:
            run = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
        except FileNotFoundError:
            return None
        return run.stdout.strip() if run.returncode == 0 else None

    head = git("rev-parse", "--short", "HEAD")
    return head + ("+" if git("status", "--porcelain") else "") if head else ""
