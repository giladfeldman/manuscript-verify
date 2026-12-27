"""Settings, read from one YAML file in the user's configuration folder. Every key is optional.

Order: the environment variable MV_CONFIG names the file; else ~/.config/manuscript-verify/config.yaml
(Windows: %APPDATA%\\manuscript-verify\\config.yaml). No file means the defaults below.
"""
import os
import re

SKIPPABLE = ("links", "effectcheck", "citelink", "referencecheck")
DEFAULTS = {
    "read_models": ["opus", "sonnet", "opus"],   # models of the blind reads, in turn; at least two different ones
    "second_model": "sonnet",                    # checks, in the sources, what was set aside or changed
    "careful_model": None,                       # reads the original article, and checks merges and wordings; empty = opus if you use it, else the first of read_models
    "house_rules": None,                         # a Python file with your own wording rules
    "house_rules_brief": None,                   # a text file with the same rules in words, for the blind reads
    "private_folders": [],                       # folders the blind reads may never open, besides ~/.claude and ~/.codex
    "skip": [],                                   # what the user does not want: links (opening the addresses), effectcheck, citelink, referencecheck
    "stages": None,                              # your own list of stages, added to checks/stages.yaml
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


def family(m):
    """Two versions, or two names, of one model are one model."""
    known = re.search(r"(?i)opus|sonnet|haiku|fable", str(m))
    if known:
        return known[0].lower()
    return re.sub(r"[\d.\-]*(?:-latest)?(?:\[.*\])?$", "", re.sub(r"^claude-(?:[\d-]+)?", "", str(m).strip().lower())) or str(m)


def folder(p, where):
    """A private folder as a full path. One that cannot be meant exactly is an error: a rule about a folder that does not exist forbids nothing."""
    full = os.path.expandvars(os.path.expanduser(p.strip()))
    if not os.path.isabs(full):
        raise SystemExit(f"{where}: private_folders needs full paths (or ~/...); not {p!r}")
    return os.path.normpath(full)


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
    if isinstance(m, list) and not all(isinstance(x, str) and x.strip() for x in m):
        raise SystemExit(f"{p}: read_models is a list of model names, like [opus, sonnet]")
    if not isinstance(m, list) or len({family(x) for x in m}) < 2:
        raise SystemExit(f"{p}: read_models needs at least two different models. The programs alone do not "
                         "find enough, and one model repeats its own misses.")
    bad = [x for x in d["skip"] or [] if x not in SKIPPABLE] if isinstance(d["skip"] or [], list) else [d["skip"]]
    if bad:
        raise SystemExit(f"{p}: skip can name {', '.join(SKIPPABLE)}; not {', '.join(map(str, bad))}. The blind reads cannot be switched off.")
    for k, default in DEFAULTS.items():
        if not isinstance(default, list) and d[k] is not None and not isinstance(d[k], str):
            raise SystemExit(f"{p}: {k} takes one value in words, not {d[k]!r}")
    own = d["private_folders"] or []
    if not isinstance(own, list) or not all(isinstance(x, str) and x.strip() for x in own):
        raise SystemExit(f"{p}: private_folders is a list, like [~/Documents/patients]")
    return {**d, "skip": d["skip"] or [], "private_folders": [folder(x, p) for x in own]}


def careful_model():
    """The model of the read against the original article and of the checks `covered` and `wording`."""
    d = load()
    return d["careful_model"] or next((m for m in d["read_models"] if family(m) == "opus"), d["read_models"][0])


def get(key):
    return load()[key]
