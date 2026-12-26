"""The settings file: a typing mistake is an error, and nothing in it can switch the AI reads off."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import config                                                    # noqa: E402


@pytest.fixture
def settings(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    monkeypatch.setenv("MV_CONFIG", str(p))
    return lambda text: p.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("text,why", [
    ("read_models: [opus]", "two different"), ("read_models: [opus, opus]", "two different"), ("read_models: []", "two different"), ("read_models: opus", "two different"),
    ("read_model: [opus, sonnet]", "unknown setting"), ("skip: [reads]", "cannot be switched off"), ("skip: citelink", "skip can name"), ("- a", "key: value")])
def test_refused(settings, text, why):
    settings(text)
    with pytest.raises(SystemExit, match=why):
        config.load()


@pytest.mark.parametrize("text,key,value", [("", "read_models", ["opus", "sonnet", "opus"]), ("skip: [citelink]", "skip", ["citelink"]), ("skip: [links]", "skip", ["links"]), ("skip:", "skip", []), ("second_model: haiku", "second_model", "haiku")])
def test_read(settings, text, key, value):
    settings(text)
    assert config.get(key) == value


def test_a_named_file_that_is_missing_is_an_error(settings):
    with pytest.raises(SystemExit, match="does not exist"):
        config.load()


# ------------------------------------------------------------------ audit of version 1.0.0
@pytest.mark.parametrize("text,why", [
    ("read_models: [opus, claude-opus-5-6]", "two different"), ("read_models: [claude-sonnet-5-6, sonnet]", "two different"), ("read_models: ['opus[1m]', opus]", "two different"),
    ("read_models: [opus, 5]", "model names"), ("read_models: [opus, '']", "model names"),
    ("second_model: [sonnet]", "one value"), ("house_rules: 3", "one value"),
    ("private_folders: patients", "is a list"), ("private_folders: [5]", "is a list"), ("private_folders: [patients]", "full paths"), ("private_folders: [../patients]", "full paths")])
def test_a_setting_that_would_not_do_what_it_says_is_refused(settings, text, why):
    settings(text)
    with pytest.raises(SystemExit, match=why):
        config.load()


def test_a_private_folder_under_home_is_the_real_folder(settings):
    settings("private_folders: [~/patients]")
    assert config.get("private_folders") == [str(Path.home() / "patients")]


@pytest.mark.parametrize("text,want", [("", "opus"), ("read_models: [sonnet, claude-opus-5-6]", "claude-opus-5-6"), ("read_models: [sonnet, haiku]", "sonnet"), ("careful_model: haiku", "haiku")])
def test_the_careful_model_is_one_the_user_has(settings, text, want):
    settings(text)
    assert config.careful_model() == want
