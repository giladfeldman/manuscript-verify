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
