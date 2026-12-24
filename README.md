# PaceTex

#### PREAMBLE

If you're reading this you likely want real ownership and control over your creative work rather than having some "website" make LaTex "easy" for you. 

Writing locally with VSCodium/VSCode/The [LaTex Workshop Extension](https://github.com/James-Yu/LaTeX-Workshop) is preferable to having some website host your writing projects, offering the flexibility of working offline while still being able to sync with (git-enabled) cloud-based LaTeX editors. This latter point is often necessary for shared projects. 

#### OVERVIEW

This project aims to help you track writing progress. You will have to do the writing. If you've already outsourced your writing to a machine, this may not help you. 

While PaceTex is not a VSCode plugin, it can be integrated with LaTeX Workshop. If you are already far into the writing process that might be OK; it is designed to populate a progress log retroactively given some form of git tracking was present on your LaTex files. In line with the overall goal of keeping your writing yours, the package runs entirely on your computer. 

Operationally, each time LaTeX Workshop (VSCodium/VSCode) builds your PDF, PaceTex is run and the number of words and pages are added locally to a log file. 

<p align="center">
  <img src="examples/progress.png" width="450" alt="The PaceTex plot: latest counts and goal pace, total words split by chapter, and a strip per chapter for the days it changed">
</p>

- **Words**: body text counted by [TeXcount](https://app.uio.no/ifi/texcount/), in the files you choose (and the
  files they `\input` / `\include`). Headings, captions, maths and the bibliography are not counted by default.
- **Pages**: the whole PDF by default, or just part of it, e.g. from Chapter 1 to the bibliography
  (see [Page counts](#page-counts)).
- **Goals** (optional): a target word or page count, and a date, give the words per day still needed.

```
$ pacetex status
  main.tex                       312
  chapters/introduction.tex    3,412
  chapters/methods.tex         5,208
  chapters/results.tex         4,180
    Results                    2,940
    Discussion                 1,240
                            --------
  13,112 words (+412 today), goal 80,000: 66,888 to go, 194/day for 346 days
  41 pages (+2 today)
```

## Install

You need Python 3.9 or newer, and `texcount`. 
With TinyTeX or other minimal installs: it needs to be added with `tlmgr install texcount`. `texcount` comes with the full TeX Live, MacTeX and MiKTeX distributions.


```sh
pip install git+https://github.com/mesrobichaud/pace-tex
```

The LaTeX Workshop recipe calls it by its full path, so if it's installed in an environment, that env doesn't need to be active in VSCodium.

## Set up with an existing LaTeX project

### 1. Initialize 

In the project folder (where the main `.tex` file is):

```sh
pacetex init      # writes pacetex.toml, counting the main .tex file and everything it includes
pacetex status    # check which files are counted
```

### 2. Configure

Next, modify `pacetex.toml` as needed. After `pacetex init` it will be in located in the project folder, and the paths it specifies are relative.

```toml
title = "PhD thesis"            # optional: shown at the top of the plot
include = ["main.tex"]          # files to count (globs allowed); their \input/\include/\subfile/\import are followed
exclude = ["frontmatter/*", "appendix*.tex"]   # not counted, and not followed
follow_inputs = true            # false: count only the files matched by `include`
pdf = "main.pdf"                # for the page count when --pdf isn't given

[words]
headers = false                 # also count words in \section{...} etc.
captions = false                # also count words in figure and table captions
texcount = "texcount"           # path to texcount, if it isn't on PATH
texcount_args = []              # extra texcount arguments, e.g. ["-incbib"]

[pages]
start_label = ""                # start at the page numbered this, e.g. "1" ("" = first page of the PDF)
end_bookmarks = []              # stop before the bookmark with this title, e.g. ["References"] ([] = end of PDF)

[plot]
window = "6 months"             # the time the plot shows, up to the last build: e.g. "8 weeks", "1 year" or "all"

# ...
```

An `exclude` pattern without a `/` matches a file name in any folder (`appendix*` matches `chapters/appendix-a.tex`),
and `.tex` may be left off. A pattern with a `/` matches the whole path from the project folder.

A file added to `exclude` later is also taken out of the days already logged, so it doesn't show as words removed
on the day you excluded it. This uses the per-file log (`progress/files.csv`); days logged before it existed keep
their totals as logged. The log files themselves aren't changed.

### More on page counting

By default every page of the PDF is counted. To count only part of it, set where counting starts and stops in
`[pages]`:

| To count | `[pages]` settings |
| --- | --- |
| The whole PDF (default) | `start_label = ""`<br>`end_bookmarks = []` |
| From Chapter 1, skipping the title page, abstract and contents | `start_label = "1"` |
| Up to the bibliography (leaving out it and anything after it) | `end_bookmarks = ["References", "Bibliography"]` |
| Only the main text: Chapter 1 up to the bibliography | `start_label = "1"`<br>`end_bookmarks = ["References", "Bibliography"]` |
| Up to the appendices, when they come before the bibliography | `end_bookmarks = ["Title of the first appendix"]` |

**`start_label`** is a printed page number, as shown in your PDF viewer's page box, not the page's position in the
file. For `"1"` to skip the front matter, number the front matter
with roman numerals and restart at 1 for Chapter 1, and load `hyperref`, which writes the page numbers into the PDF:

**`end_bookmarks`** are titles of PDF bookmarks, the outline in your PDF viewer's sidebar, which `hyperref` makes
from the table of contents. If no bookmarks match counting runs to
the end of the PDF.

The bibliography only gets a bookmark if it is in the table of contents:

```latex
\printbibliography[heading=bibintoc]   % biblatex

\usepackage[nottoc]{tocbibind}         % BibTeX/natbib (\bibliography{...}): in the preamble
```

Its title is "Bibliography" in the `book` and `report` classes and "References" in `article`, unless you change it.

### 3. Add LaTeX Workshop recipe
LaTeX Workshop needs a modified recipe to run `pacetex` with each build: 
- [`examples/latex-workshop-settings.json`](examples/latex-workshop-settings.json) has a recipe that runs latexmk and then `pacetex log`
- Copy its contents to `settings.json` in VSCodium
- Replace `/path/to/pacetex` with the full path of your installed `pacetex`, which `pacetex init` prints
  - Use `which pacetex` (`where pacetex` on Windows) (`pacetex init` prints it as well)

Put it in one of these places:

- **One project**: `.vscode/settings.json` in the folder you open in VSCodium. That is the top folder of the
  window, which may be a parent of the LaTeX project; a `.vscode` folder further down is ignored. 
- **A `.code-workspace` file**: inside its `"settings": { ... }` section.
- **Every project**: your user settings (*Preferences: Open User Settings (JSON)*). These belong to the current
  VSCodium profile. In a project without a `pacetex.toml`, `pacetex log` only prints a warning, so this is harmless.

If the file already has `latex-workshop.latex.tools` or `latex-workshop.latex.recipes`, merge the entries into those
lists. These settings replace LaTeX Workshop's built-in tools and recipes, and the first recipe is the one used when
you save. Change the latexmk arguments if you build differently (e.g. `-xelatex` or `-lualatex` instead of `-pdf`).

To also redraw the plot after every build, add `"--plot"` to the end of the pacetex `args`, and open
`progress/progress.png` in a VSCodium tab: it refreshes when the image changes. Or run `pacetex plot`
whenever you want to see it.

## Commands

| Command | |
| --- | --- |
| `pacetex init` | create `pacetex.toml` (`--main FILE` to choose the main file, `--force` to overwrite) |
| `pacetex status` | words per file, pages, and progress towards the goals, without logging |
| `pacetex log` | count and add a row to the log (`--plot` to redraw the plot, `--pdf FILE`) |
| `pacetex plot` | redraw the plot from the log |
| `pacetex backfill` | add the counts of earlier days from the git history (see [Earlier progress](#earlier-progress)) |

Every command takes `-C DIR` to run on the project in `DIR`; `pacetex.toml` is looked for there and in its parent
folders. (A `tex-pace.toml`, the name before the project was renamed PaceTex, is still read.)

`pacetex log` never fails the build: if counting goes wrong it prints a warning (shown in LaTeX Workshop's output)
and exits successfully, so the PDF viewer still refreshes. Use `--strict` to make errors fail instead.

The log has one row per build (`timestamp, commit, words, pages`). `commit` is the short git hash, with `+` if there
are uncommitted changes. A rebuild that changes nothing isn't logged again. The plot shows the last build of
each day. 

A second log, `progress/files.csv` (`files_csv` in `[output]`), has the words in each counted file and chapter:
one row per `\chapter` per file per build (`timestamp, file, chapter, words`), with the same timestamp as the
build's row in `progress.csv`. `chapter` is the `\chapter{...}` title, or empty for the text before a file's first
`\chapter`. The files are those `pacetex status` lists: those matched by `include` and the files they `\input` /
`\include`, less `exclude`. A `files.csv` from an earlier version, without the `chapter` column, is converted on the
next build.

### Earlier progress

If the project is in a git repository, `pacetex backfill` counts the words as they were at the last commit of each
day, from the first commit on, and adds them to the logs:

```
pacetex backfill --dry-run    # list the days and counts it would add
pacetex backfill --plot       # add them, and redraw the plot
```

- Only days before the first day already in a log are added, so a build is never replaced and running it again adds
  nothing. If `files.csv` starts later than `progress.csv` (it was added in a later version), the words per file and
  chapter are added for the days before it.
- Only commits that change a `.tex` file in the project folder count. A merged branch counts on the day of the merge.
- The current `pacetex.toml` is used for every commit. A day where no file matches `include` (e.g. the main file
  had another name) is skipped with a warning.
- Pages are left empty: old commits aren't compiled.
- `--totals-only` adds only total words to `progress.csv`; `--since YYYY-MM-DD` skips earlier commits.
- Work that was never committed can't be counted, and a day's count is from that day's last commit: with
  Overleaf's git sync, for example, a week of work pulled at once shows on the day it was pulled.

Without git, add rows to `progress.csv` by hand, in any order, with the date as `YYYY-MM-DD` (a time is optional)
and the commit and pages left empty if you don't know them:

```
2026-09-01,,1200,8
2026-09-15,,6900,
```

Then run `pacetex plot` (or build with `--plot`) to redraw the plot.

## The plot

`progress/progress.png` shows, from the last build of each day:

- **The latest counts**: words, the change since the previous day logged, pages, and with a goal and date set, the
  words per day still needed.
- **Total words over time**, the area under the line split by chapter.
- **One strip per chapter**, shaded on each day the chapter changed: blue where it gained words, red where it lost
  them (e.g. text moved to another chapter), darker for more words.

The charts show the last 6 months up to the last build, starting from the counts on the first day shown. Set
`window` in `[plot]` to show a different length of time (`"8 weeks"`, `"1 year"`), or `"all"` for everything logged.
The latest counts above the charts don't depend on it.

The chapter split comes from `progress/files.csv`, so it starts on the first day with per-file counts (logged by a
build or by `pacetex backfill`); before that the area is plain light blue. By default:

- Each file the main file includes is a chapter, together with the files it includes, named by its first
  `\chapter{...}` title (or else its file name). The main file's own text is a chapter of its own.
- A file with several `\chapter`s (or a thesis written in one file) is split at each `\chapter`, and each part is
  named by its title. Text before the file's first `\chapter` is named after the file.
- A chapter renamed in its own file keeps its history, and so does a chapter file moved or renamed if its
  `\chapter` title is unchanged. A chapter renamed inside a file of several chapters starts a new chapter; to join
  the two, list both titles under one name in `[chapters]`.

To group differently, name the chapters in `pacetex.toml`, each with the files or `\chapter` titles that belong to it
(patterns as in `exclude`; a title is matched in full, with `*` and `?` as wildcards):

```toml
[chapters]
"Introduction" = ["chapters/intro*"]
"Methods" = ["chapters/methods/*", "appendix-b", "Experimental Setup", "Method*"]
```

Anything not listed keeps its default chapter. Chapters are grouped when the plot is drawn, so a change here
regroups every day already logged. Up to 8 chapters are shown; past that, the last ones are shown together as
"Other", as are files that are no longer counted.

## License

[MIT](LICENSE)
