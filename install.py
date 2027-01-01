#!/usr/bin/env python3
"""Install manuscript-verify as a skill of Claude Code.

    python install.py              install or update; an earlier copy is moved to a backup folder, never deleted
    python install.py --tools      also install citelink and referencecheck (needs Node 18 or newer and git)
    python install.py --check      change nothing; say what is there and what is missing
    python install.py --uninstall  move the installed copy to the backup folder; your settings stay

Only files are copied: to ~/.claude/skills/manuscript-verify. No administrator rights, no background service, no telemetry.
Exit: 0 done; 1 nothing was changed, with the reason; 3 installed, but something it cannot run without, or that you asked for with --tools, is missing.
"""
import argparse
import datetime
import importlib.util
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

VERSION = "1.2.1"   # the newest version in CHANGELOG.md, which a test compares

SRC = Path(__file__).resolve().parent
NAME, MARKER = "manuscript-verify", ".manuscript-verify-install"
FILES = ["SKILL.md", "README.md", "LICENSE", "CHANGELOG.md", "requirements.txt"]
FOLDERS = ["assets", "bin", "checks", "docs", "engine/tools", "references", "templates"]
# The very commits this version was tested with, not whatever those projects hold today: 0.7.98 and 0.13.0.
NODE = {"citelink": "github:giladfeldman/citelink#982e51684dc9f33b1685935cd8952ca50d982216",
        "referencecheck": "github:giladfeldman/referencecheck#3b9dc231a740795eab9250636729ddaa4e6d7583"}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(cmd):
    """(exit code, output) of a command, or (None, why) when it cannot be started."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=NOWIN, timeout=900)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, TypeError, ValueError, subprocess.TimeoutExpired) as e:
        return None, str(e)


def tools_folder(home):
    if os.environ.get("MV_CONFIG") and home == Path.home().resolve():   # beside the settings file, which is where the skill looks (engine/tools/connect.py)
        return Path(os.environ["MV_CONFIG"]).expanduser().resolve().parent
    base = os.environ.get("APPDATA" if os.name == "nt" else "XDG_CONFIG_HOME") if home == Path.home().resolve() else None   # this user's own, not another home's
    return Path(base or (home / "AppData" / "Roaming" if os.name == "nt" else home / ".config")) / NAME


def check(home):
    """What the skill needs, printed line by line. True when it can run at all."""
    ok = True
    def line(good, name, found, need):
        print(f"  {'ok     ' if good else 'MISSING'}  {name}: {found if good else need}")
        return good
    print("Needed:")
    ok &= line(sys.version_info >= (3, 9), "Python", sys.version.split()[0], "3.9 or newer, https://www.python.org/downloads/")
    for module, package in (("lxml", "lxml"), ("yaml", "PyYAML"), ("scipy", "scipy")):
        ok &= line(importlib.util.find_spec(module) is not None, package, "installed", f'"{sys.executable}" -m pip install -r requirements.txt')
    ok &= line(bool(shutil.which("claude")), "Claude Code", shutil.which("claude"), "https://code.claude.com/docs - the blind reads by AI models run through it")
    print("Used when present; what is missing is reported as NOT RUN in every report:")
    line(bool(shutil.which("pdftoppm")), "pdftoppm (pages as images)", shutil.which("pdftoppm"), "part of Poppler")
    line(bool(shutil.which("pandoc")), "pandoc (R Markdown to Word)", shutil.which("pandoc"), "https://pandoc.org/installing.html")
    for module, does in (("docpluck", "reads the cells of tables"), ("pymupdf", "pages of the finished copy, with Word")):
        line(importlib.util.find_spec(module) is not None, f"{module} ({does})", "installed", f"Python package {module}; see INSTALL.md")
    line(bool(shutil.which("pdftotext")), "pdftotext (reads PDF files)", shutil.which("pdftotext"), "part of Poppler; without it export PDFs to text first")
    sys.path.insert(0, str(SRC / "engine" / "tools"))
    try:
        import connect
        r = connect.rscript()
        code, said = run([r, "-e", "cat(as.character(packageVersion('effectcheck')), as.character(packageVersion('jsonlite')))"])
        line(code == 0, "effectcheck (recomputes statistics)", said.splitlines()[-1] if said else "", "in R: install.packages(c('remotes', 'jsonlite')); remotes::install_github('giladfeldman/escicheck')")
    except ImportError as e:
        line(False, "effectcheck", "", f"not looked at: {e}")
    for name, does in (("citelink", "matches citations and references"), ("referencecheck", "retractions")):
        folder = tools_folder(home) / "node_modules" / name
        try:
            found = connect.library(name)[1] if home == Path.home().resolve() else (folder / "dist" / "index.js").is_file() and "installed"
        except Exception:                                        # NotRun, a broken settings file, or connect itself missing
            found = None
        line(bool(found), f"{name} ({does})", found, "python install.py --tools")
    return ok


def aside(target, home):
    """Move an installed copy to a backup folder of its own. One rename: all of it or nothing."""
    base = home / ".claude" / f"{NAME}-backups" / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    to = next(p for p in (base, *(base.with_name(f"{base.name}-{n}") for n in range(2, 1000))) if not p.exists())
    to.mkdir(parents=True)
    try:
        os.rename(target, to / NAME)
    except OSError as e:
        to.rmdir()
        raise SystemExit(f"NOT CHANGED: {target} could not be moved aside ({e}). Close the programs that use it and try again.")
    return to / NAME


def install(home, replace):
    skills = home / ".claude" / "skills"
    target = skills / NAME
    missing = [x for x in FILES + FOLDERS if not (SRC / x).exists()]
    if missing:
        raise SystemExit(f"NOT INSTALLED: this copy of the package is incomplete, missing {', '.join(missing)}")
    links = [p for x in FILES + FOLDERS for p in (SRC / x, *(SRC / x).rglob("*")) if p.is_symlink()]
    if links:
        raise SystemExit(f"NOT INSTALLED: {links[0]} is a link to another place, which this package has none of. Download it again.")
    if target.exists() and SRC == target.resolve():
        raise SystemExit("NOT INSTALLED: run the installer from the downloaded copy, not from the installed one")
    if target.exists() and not (target / MARKER).is_file() and not replace:
        raise SystemExit(f"NOT INSTALLED: {target} was not made by this installer. Nothing was changed. --replace moves it to a backup folder first.")
    skills.mkdir(parents=True, exist_ok=True)
    stage = home / ".claude" / f".{NAME}-staging-{uuid.uuid4().hex}"   # new and ours, so it may be removed below
    stage.mkdir()   # not tempfile: on Windows its folders shut out every other account, and the installed skill would keep that
    try:
        for f in FILES:
            shutil.copy2(SRC / f, stage / f)
        for d in FOLDERS:
            shutil.copytree(SRC / d, stage / d, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        (stage / MARKER).write_text("Installed by install.py of manuscript-verify; running it again replaces this folder.\n", encoding="utf-8")
        old = aside(target, home) if target.exists() else None
        try:
            os.rename(stage, target)
        except OSError as e:
            if old and not target.exists():
                os.rename(old, target)
                old.parent.rmdir()
            raise SystemExit(f"NOT INSTALLED: the new copy could not be put in place ({e}). The earlier one is unchanged.")
    finally:
        if stage.is_dir():
            shutil.rmtree(stage)
    print(f"Installed: {target}" + (f"\nThe earlier copy is in {old}" if old else ""))


def install_tools(home):
    folder, npm = tools_folder(home), shutil.which("npm")
    if not npm:
        print("citelink and referencecheck were NOT installed: npm (part of Node, https://nodejs.org) was not found")
        return False
    folder.mkdir(parents=True, exist_ok=True)
    code, said = run([npm, "install", "--prefix", str(folder), "--no-audit", "--no-fund", *NODE.values()])
    print(f"citelink and referencecheck: installed in {folder}" if code == 0 else f"citelink and referencecheck were NOT installed: {said[-600:]}")
    return code == 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"manuscript-verify {VERSION}")
    ap.add_argument("--check", action="store_true", help="change nothing; list what is there and what is missing")
    ap.add_argument("--tools", action="store_true", help="also install citelink and referencecheck with npm")
    ap.add_argument("--uninstall", action="store_true", help="move the installed copy to the backup folder")
    ap.add_argument("--replace", action="store_true", help="also move aside a skill of this name that this installer did not make")
    ap.add_argument("--home", type=Path, default=Path.home(), help="another home folder (for tests)")
    a = ap.parse_args(argv)
    if a.uninstall and (a.check or a.tools or a.replace):
        ap.error("--uninstall goes alone; nothing was changed")
    if a.check and (a.tools or a.replace):
        ap.error("--check changes nothing, so it goes alone; nothing was changed")
    home = a.home.resolve()
    target = home / ".claude" / "skills" / NAME
    if a.uninstall:
        if not (target / MARKER).is_file():
            raise SystemExit(f"NOTHING TO DO: no copy made by this installer at {target}")
        print(f"Uninstalled. The copy is in {aside(target, home)}; delete that folder when you no longer want it.\nYour settings, if any, stay in {tools_folder(home)}")
        return 0
    tools = True
    if not a.check:
        install(home, a.replace)
        tools = install_tools(home) if a.tools else True
    ready = check(home)
    if not a.check and ready:
        print("Restart Claude Code, then ask: check this manuscript for mistakes")
    return 0 if ready and tools else 3


if __name__ == "__main__":
    sys.exit(main())
