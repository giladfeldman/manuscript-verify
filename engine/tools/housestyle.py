"""Your own wording rules, if you have any.

The tool ships without rules about how a finding should be worded. If you or your team avoid certain
constructions, write them in a Python file and name it in the configuration (`house_rules:`, see
docs/configuration.md). A correction that would write such a construction into the manuscript is then refused.

The file must define:
    REPAIR                          what to write instead, as one short text
    introduced(replace, find=None)  [(rule name, matched text)] for each construction the replacement writes
                                    and the text it replaces did not already hold

It runs as code on your machine, so name only a file you wrote or trust. A file that is named but cannot be
used stops the run: rules that silently do not apply would look like a manuscript that follows them.
"""
import importlib.util
import os

import config

REPAIR = ""


def introduced(replace, find=None):
    return []


_path = config.get("house_rules")
if _path:
    _path = os.path.expanduser(_path)
    if not os.path.isfile(_path):
        raise SystemExit(f"house_rules: {_path} does not exist (configuration: {config.path()})")
    _spec = importlib.util.spec_from_file_location("mv_house_rules", _path)
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    REPAIR, introduced = _mod.REPAIR, _mod.introduced
