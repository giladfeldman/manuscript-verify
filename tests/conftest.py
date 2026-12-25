"""No test may start R or Node, reach the network, or read the settings of the person who runs it."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))   # open_read.py imports item_list.py

_dir = tempfile.TemporaryDirectory(prefix="mv-test-settings-", ignore_cleanup_errors=True)
os.environ["MV_CONFIG"] = os.path.join(_dir.name, "config.yaml")
with open(os.environ["MV_CONFIG"], "w", encoding="utf-8") as fh:
    fh.write("skip: [effectcheck, citelink, referencecheck]\n")
