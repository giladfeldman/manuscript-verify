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
