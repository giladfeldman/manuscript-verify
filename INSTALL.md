# Installing, updating and removing

## What you need

| Needed | Why |
|---|---|
| [Claude Code](https://code.claude.com/docs), signed in (tested with 2.1.358) | runs the skill and the blind reads |
| git, or the ZIP file | to download the skill |
| Python 3.9 or newer, with the packages in `requirements.txt` | the programs |

| Optional | Without it |
|---|---|
| `pdftotext` and `pdftoppm` (Poppler) | PDF files must be exported to text first, and their pages cannot be looked at as images |
| docpluck (Python, see `references/mv-rubric-and-tools.md`) | the cells of tables are not read by a second program |
| pandoc | R Markdown files are not turned into Word files when an analysis is rebuilt |
| Microsoft Word on Windows, and the Python package pymupdf | the finished copy is not turned into pages to look at |
| R with the package effectcheck | statistics are not recomputed by effectcheck |
| Node 18 or newer and git | citelink and referencecheck cannot be installed. referencecheck needs citelink, which reads the reference list for it |
| Pillow (Python) | the figures are saved one by one, not also six to a sheet |

## Install

```
git clone https://github.com/giladfeldman/manuscript-verify
cd manuscript-verify
python -m pip install -r requirements.txt
python install.py --tools
```

Without git: download the ZIP file from the GitHub page, unpack it, open a terminal in that folder and run the last two lines, the last one as `python install.py`: `--tools` fetches two of the tools with git, so it needs git and [Node.js](https://nodejs.org).

effectcheck is installed from within R:

```r
install.packages(c("remotes", "jsonlite"))
remotes::install_github("giladfeldman/escicheck")
```

The blind reads always use the account that you signed in with in Claude Code. `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `ANTHROPIC_BASE_URL` are left out of their environment, so a key or a gateway set there is not used, and not billed, by them. So are other variables whose name says that they hold a token, key or password; `CLAUDE_CODE_OAUTH_TOKEN` stays, because it is a way to sign in. If you set Claude Code up for Amazon Bedrock or Google Vertex AI, the reads go there too.

`python install.py --check` changes nothing and lists what is present and what is missing (it does not look for Word).

## What the installer changes

- It copies the skill to `~/.claude/skills/manuscript-verify`.
- `--tools` installs citelink and referencecheck with npm, each at the exact version this release was tested with, in the settings folder: `%APPDATA%\manuscript-verify` on Windows, `~/.config/manuscript-verify` elsewhere.
- It changes nothing else: no administrator rights, no background program, no change to the PATH.

A skill of the same name that this installer did not make is left alone; `--replace` moves it to the backup folder first.
- When `--tools` was asked for and failed, the installer says so and ends with exit code 3; the skill itself is installed and works without them. The copy it replaced is in the backup folder.

## Update

```
git pull
python install.py --tools
```

The earlier copy is moved to `~/.claude/manuscript-verify-backups/`. Nothing is deleted.

## Remove

```
python install.py --uninstall
```

This moves the skill to the same backup folder. Delete that folder and the settings folder when you no longer want them.

`--home FOLDER` installs into another home folder; the tests use it.
