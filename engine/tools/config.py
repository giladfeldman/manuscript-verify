"""Settings, read from one YAML file in the user's configuration folder. Every key is optional.

Order: the environment variable MV_CONFIG names the file; else ~/.config/manuscript-verify/config.yaml
(Windows: %APPDATA%\\manuscript-verify\\config.yaml). No file means the defaults below.
"""
import os

SKIPPABLE = ("links", "effectcheck", "citelink", "referencecheck")
DEFAULTS = {
    "read_models": ["opus", "sonnet", "opus"],   # models of the blind reads, in turn; at least two different ones
    "second_model": "sonnet",                    # checks, in the sources, what was set aside or changed
    "house_rules": None,                         # a Python file with your own wording rules
    "house_rules_brief": None,                   # a text file with the same rules in words, for the blind reads
    "private_folders": [],                       # folders the blind reads may never open, besides ~/.claude and ~/.codex
    "skip": [],                                   # what the user does not want: links (opening the addresses), effectcheck, citelink, referencecheck
    "rscript": None,                             # Rscript, when it is not on PATH (for effectcheck)
    "citelink": None,                            # folder of an installed citelink
    "referencecheck": None,                      # folder of an installed referencecheck
}


def path():
    if os.environ.get("MV_CONFIG"):
        return os.environ["MV_CONFIG"]
    base = os.environ.get("APPDATA") if os.name == "nt" else None
    base = base or os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "manuscript-verify", "config.yaml")


def load():
    p = path()
    if not os.path.isfile(p):
        if os.environ.get("MV_CONFIG"):
            raise SystemExit(f"MV_CONFIG names {p}, which does not exist")
        return dict(DEFAULTS)
    import yaml
    d = yaml.safe_load(open(p, encoding="utf-8")) or {}
    if not isinstance(d, dict):
        raise SystemExit(f"{p}: expected `key: value` lines")
    unknown = sorted(set(d) - set(DEFAULTS))
    if unknown:
        raise SystemExit(f"{p}: unknown setting(s) {', '.join(unknown)}; known: {', '.join(DEFAULTS)}")
    d = {**DEFAULTS, **d}
    m = d["read_models"]
    if not isinstance(m, list) or len(set(m)) < 2:
        raise SystemExit(f"{p}: read_models needs at least two different models. The programs alone do not "
                         "find enough, and one model repeats its own misses.")
    bad = [x for x in d["skip"] or [] if x not in SKIPPABLE] if isinstance(d["skip"] or [], list) else [d["skip"]]
    if bad:
        raise SystemExit(f"{p}: skip can name {', '.join(SKIPPABLE)}; not {', '.join(map(str, bad))}. The blind reads cannot be switched off.")
    return {**d, "skip": d["skip"] or []}


def get(key):
    return load()[key]
