"""The installer, in a throwaway home folder: nothing is ever deleted, and a failure changes nothing."""
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("mv_install", ROOT / "install.py")
I = importlib.util.module_from_spec(spec)
spec.loader.exec_module(I)


@pytest.fixture
def package(tmp_path, monkeypatch):
    """A small stand-in for the package: the installer's own lists decide what is in it."""
    src = tmp_path / "src"
    for d in I.FOLDERS:
        (src / d / "__pycache__").mkdir(parents=True)
        (src / d / "a.txt").write_text("1", encoding="utf-8")
    for f in I.FILES:
        (src / f).write_text("one", encoding="utf-8")
    monkeypatch.setattr(I, "SRC", src)
    monkeypatch.setattr(I, "check", lambda home: True)
    return src


def files(d):
    return sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())


def test_install_update_and_uninstall_keep_every_earlier_copy(package, tmp_path):
    home = tmp_path / "home"
    target = home / ".claude" / "skills" / I.NAME
    assert I.main(["--home", str(home)]) == 0
    assert files(target) == sorted([*I.FILES, I.MARKER, *(f"{d}/a.txt" for d in I.FOLDERS)])
    (package / "SKILL.md").write_text("two", encoding="utf-8")
    assert I.main(["--home", str(home)]) == 0
    assert (target / "SKILL.md").read_text(encoding="utf-8") == "two"
    assert I.main(["--home", str(home), "--uninstall"]) == 0
    assert not target.exists()
    kept = sorted((home / ".claude" / f"{I.NAME}-backups").rglob("SKILL.md"))
    assert sorted(p.read_text(encoding="utf-8") for p in kept) == ["one", "two"]
    assert not list((home / ".claude").glob(".*staging*"))


def test_a_skill_somebody_else_made_is_left_alone(package, tmp_path):
    target = tmp_path / "home" / ".claude" / "skills" / I.NAME
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("mine", encoding="utf-8")
    with pytest.raises(SystemExit, match="NOT INSTALLED"):
        I.main(["--home", str(tmp_path / "home")])
    with pytest.raises(SystemExit, match="NOTHING TO DO"):
        I.main(["--home", str(tmp_path / "home"), "--uninstall"])
    assert files(target) == ["SKILL.md"]
    assert I.main(["--home", str(tmp_path / "home"), "--replace"]) == 0
    assert "mine" in [p.read_text(encoding="utf-8") for p in (tmp_path / "home").rglob("SKILL.md")]


def test_when_the_new_copy_cannot_land_the_old_one_is_put_back(package, tmp_path, monkeypatch):
    home = tmp_path / "home"
    target = home / ".claude" / "skills" / I.NAME
    I.main(["--home", str(home)])
    (package / "SKILL.md").write_text("two", encoding="utf-8")
    real = os.rename
    monkeypatch.setattr(I.os, "rename", lambda a, b: (_ for _ in ()).throw(OSError("in use")) if "staging" in str(a) else real(a, b))
    with pytest.raises(SystemExit, match="earlier one is unchanged"):
        I.main(["--home", str(home)])
    assert (target / "SKILL.md").read_text(encoding="utf-8") == "one"
    assert not list((home / ".claude").glob(".*staging*"))


def test_an_incomplete_package_changes_nothing(package, tmp_path):
    (package / "SKILL.md").unlink()
    with pytest.raises(SystemExit, match="incomplete, missing SKILL.md"):
        I.main(["--home", str(tmp_path / "home")])
    assert not (tmp_path / "home").exists()


def test_check_changes_nothing(package, tmp_path):
    assert I.main(["--home", str(tmp_path / "home"), "--check"]) == 0
    assert not (tmp_path / "home").exists()


def test_the_real_package_has_every_listed_file():
    assert [x for x in I.FILES + I.FOLDERS if not (ROOT / x).exists()] == []


def test_the_version_is_the_newest_in_the_changelog():
    import re
    assert re.search(r"(?m)^## (\S+)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))[1] == I.VERSION


@pytest.mark.parametrize("both", [("--uninstall", "--check"), ("--uninstall", "--tools"), ("--uninstall", "--replace"), ("--check", "--replace"), ("--check", "--tools")])
def test_contradicting_options_change_nothing(package, tmp_path, both):
    home = tmp_path / "home"
    I.main(["--home", str(home)])
    before = files(home)
    with pytest.raises(SystemExit) as e:
        I.main(["--home", str(home), *both])
    assert e.value.code == 2 and files(home) == before


# ------------------------------------------------------------------ audit of version 1.0.0
def test_the_two_tools_are_named_by_their_exact_commit():
    import re
    assert all(re.search(r"#[0-9a-f]{40}$", x) for x in I.NODE.values())


@pytest.mark.parametrize("npm,code,want", [(None, 0, 3), ("npm", 1, 3), ("npm", 0, 0)])
def test_tools_that_were_asked_for_and_failed_are_not_a_success(package, tmp_path, monkeypatch, npm, code, want):
    monkeypatch.setattr(I.shutil, "which", lambda name: npm)
    monkeypatch.setattr(I, "run", lambda cmd: (code, "said"))
    assert I.main(["--home", str(tmp_path / "home"), "--tools"]) == want


def test_another_home_never_uses_this_users_settings_folder(tmp_path, monkeypatch):
    for k in ("XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.setenv(k, str(tmp_path / "real"))
    assert tmp_path / "home" in I.tools_folder(tmp_path / "home").parents


def test_a_folder_that_was_there_before_is_never_deleted(package, tmp_path):
    old = tmp_path / "home" / ".claude" / f".{I.NAME}-staging-{os.getpid()}"
    old.mkdir(parents=True)
    (old / "mine.txt").write_text("mine", encoding="utf-8")
    assert I.main(["--home", str(tmp_path / "home")]) == 0
    assert (old / "mine.txt").read_text(encoding="utf-8") == "mine"


def test_a_link_inside_the_package_is_refused(package, tmp_path, monkeypatch):   # making one needs rights Windows does not give everybody
    real = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda p: p.name == "a.txt" or real(p))
    with pytest.raises(SystemExit, match="is a link"):
        I.main(["--home", str(tmp_path / "home")])
    assert not (tmp_path / "home").exists()


def test_check_survives_a_program_it_cannot_start():
    assert I.run([None, "-e"])[0] is None


@pytest.mark.skipif(os.name != "nt", reason="Windows permissions")
def test_the_installed_folder_has_the_permissions_of_its_neighbours(package, tmp_path):
    import subprocess
    home = tmp_path / "home"
    assert I.main(["--home", str(home)]) == 0
    skills = home / ".claude" / "skills"
    (skills / "other").mkdir()
    who = [subprocess.run(["icacls", str(skills / n)], capture_output=True, text=True, creationflags=0x08000000).stdout.replace(str(skills / n), "") for n in (I.NAME, "other")]
    assert who[0].split("\n\n")[0].split() == who[1].split("\n\n")[0].split()


def test_tools_go_where_the_skill_looks_for_them(tmp_path, monkeypatch):
    monkeypatch.setenv("MV_CONFIG", str(tmp_path / "elsewhere" / "config.yaml"))
    assert I.tools_folder(I.Path.home().resolve()) == (tmp_path / "elsewhere").resolve()
    assert I.tools_folder(tmp_path) != (tmp_path / "elsewhere").resolve(), "another home keeps its own"
