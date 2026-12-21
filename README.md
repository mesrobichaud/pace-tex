# tex-pace

#### PREAMBLE

It would be almost unthinkable to write something of any importance on a website, fully online, with no real ownership or control over your own creative work.

Writing locally with _e.g._, VSCodium/VSCode & [LaTex Workshop Extension](https://github.com/James-Yu/LaTeX-Workshop) is a better option. It offers the flexibility of working offline while still being able to sync with (git-enabled) cloud-based LaTeX editors. This latter point is often necessary for shared projects. 

#### OVERVIEW

The aim of this project is only to help you track writing progress, nothing more. You will have to do the writing. If you've already outsourced your writing to a machine, I cannot help you. 

It's a Python package (not a VSCode plugin), but can be integrated with LaTeX Workshop. If you are already far into the writing process that might be OK. This is designed to populate a progress log retroactively, given that some form of git tracking was present on your LaTex files. In line with the overall goal of keeping your writing yours, the package runs entirely on your computer. 

Operationally, each time LaTeX Workshop (VSCodium/VSCode) builds your PDF, tex-pace is run and the number of words and pages are added locally to a log file. Using the log, a plot is rendered showing progress over time.

<p align="center">
  <img src="examples/progress.png" width="450" alt="The tex-pace plot: latest counts and goal pace, total words split by chapter, and a strip per chapter for the days it changed">
</p>

- **Words**: body text counted by [TeXcount](https://app.uio.no/ifi/texcount/), in the files you choose (and the
  files they `\input` / `\include`). Headings, captions, maths and the bibliography are not counted by default.
- **Pages**: the whole PDF by default, or just part of it, e.g. from Chapter 1 to the bibliography
  (see [Page counts](#page-counts)).
- **Goals** (optional): a target word or page count, and a date, give the words per day still needed.

```
$ tex-pace status
  main.tex                       312
  chapters/introduction.tex    3,412
  chapters/methods.tex         5,208
                            --------
  8,932 words (+412 today), goal 80,000: 71,068 to go, 205/day for 346 days
  41 pages (+2 today)
```

## Install

You need Python 3.9 or newer, and `texcount`. 
With TinyTeX or other minimal installs: it needs to be added it with `tlmgr install texcount`. `texcount` comes with the full TeX Live, MacTeX and MiKTeX distributions.


```sh
pip install git+https://github.com/mesrobichaud/tex-pace
```

The LaTeX Workshop recipe calls it by its full path, so if it's installed in an environment, that env doesn't need to be active in VSCodium.

## Set up with an existing LaTeX project

### 1. Initialize 

In the project folder (where the main `.tex` file is):

```sh
tex-pace init      # writes tex-pace.toml, counting the main .tex file and everything it includes
tex-pace status    # check which files are counted
```

### 2. Configure

Next, modify `tex-pace.toml` as needed. After `tex-pace init` it will be in located in the project folder, and the paths it specifies are relative.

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

# ...
```

An `exclude` pattern without a `/` matches a file name in any folder (`appendix*` matches `chapters/appendix-a.tex`),
and `.tex` may be left off. A pattern with a `/` matches the whole path from the project folder.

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
LaTeX Workshop needs a modified recipe to run `tex-pace` with each build: 
- [`examples/latex-workshop-settings.json`](examples/latex-workshop-settings.json) has a recipe that runs latexmk and then `tex-pace log`
- Copy its contents to `settings.json` in VSCodium
- Replace `/path/to/tex-pace` with the full path of your installed `tex-pace`, which `tex-pace init` prints
  - Use `which tex-pace` (`where tex-pace` on Windows) (`tex-pace init` prints it as well)

Put it in one of these places:

- **One project**: `.vscode/settings.json` in the folder you open in VSCodium. That is the top folder of the
  window, which may be a parent of the LaTeX project; a `.vscode` folder further down is ignored. 
- **A `.code-workspace` file**: inside its `"settings": { ... }` section.
- **Every project**: your user settings (*Preferences: Open User Settings (JSON)*). These belong to the current
  VSCodium profile. In a project without a `tex-pace.toml`, `tex-pace log` only prints a warning, so this is harmless.

If the file already has `latex-workshop.latex.tools` or `latex-workshop.latex.recipes`, merge the entries into those
lists. These settings replace LaTeX Workshop's built-in tools and recipes, and the first recipe is the one used when
you save. Change the latexmk arguments if you build differently (e.g. `-xelatex` or `-lualatex` instead of `-pdf`).

To also redraw the plot after every build, add `"--plot"` to the end of the tex-pace `args`, and open
`progress/progress.png` in a VSCodium tab: it refreshes when the image changes. Or run `tex-pace plot`
whenever you want to see it.

## Commands

| Command | |
| --- | --- |
| `tex-pace init` | create `tex-pace.toml` (`--main FILE` to choose the main file, `--force` to overwrite) |
| `tex-pace status` | words per file, pages, and progress towards the goals, without logging |
| `tex-pace log` | count and add a row to the log (`--plot` to redraw the plot, `--pdf FILE`) |
| `tex-pace plot` | redraw the plot from the log |

Every command takes `-C DIR` to run on the project in `DIR`; `tex-pace.toml` is looked for there and in its parent
folders.

`tex-pace log` never fails the build: if counting goes wrong it prints a warning (shown in LaTeX Workshop's output)
and exits successfully, so the PDF viewer still refreshes. Use `--strict` to make errors fail instead.

The log has one row per build (`timestamp, commit, words, pages`). `commit` is the short git hash, with `+` if there
are uncommitted changes. A rebuild that changes nothing isn't logged again. The plot shows the last build of
each day. 

A second log, `progress/files.csv` (`files_csv` in `[output]`), has the words in each counted file: one row per
file per build (`timestamp, file, words`), with the same timestamp as the build's row in `progress.csv`. These are
the files `tex-pace status` lists: those matched by `include` and the files they `\input` / `\include`, less
`exclude`. 

To backfill earlier progress, add rows to the CSV in any order, with the date as `YYYY-MM-DD` (a time is optional)
and the commit and pages left empty if you don't know them:

```
2026-09-01,,1200,8
2026-09-15,,6900,
```

Then run `tex-pace plot` (or build with `--plot`) to redraw the plot.

## The plot

`progress/progress.png` shows, from the last build of each day:

- **The latest counts**: words, the change since the previous day logged, pages, and with a goal and date set, the
  words per day still needed.
- **Total words over time**, the area under the line split by chapter.
- **One strip per chapter**, shaded on each day the chapter changed: blue where it gained words, red where it lost
  them (e.g. text moved to another chapter), darker for more words.

The chapter split comes from `progress/files.csv`, so it starts on the first build logged with per-file counts;
before that the area is plain light blue. By default each file the main file includes is a chapter, together with the
files it includes, named by its first `\chapter{...}` title (or else its file name); the main file's own text is a
chapter of its own. To group files differently, name the chapters in `tex-pace.toml`, each with the files that belong
to it (patterns as in `exclude`):

```toml
[chapters]
"Introduction" = ["chapters/intro*"]
"Methods" = ["chapters/methods/*", "appendix-b"]
```

Files not listed keep their default chapter. Chapters are grouped when the plot is drawn, so a change here
regroups every day already logged. Up to 8 chapters are shown; past that, the last ones are shown together as
"Other", as are files that are no longer counted.

## License

[MIT](LICENSE)
