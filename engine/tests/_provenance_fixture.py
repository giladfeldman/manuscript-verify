import os

import yaml

SOURCE_FILE = "test-sources.csv"


def with_provenance(edits_yaml, directory):
    edits = yaml.safe_load(edits_yaml) or []
    rows = []
    for e in edits:
        e.setdefault("layer", "1-coherence")
        if e.get("replace") is None or e.get("source"):
            continue
        rows.append(f"{e['id']},{e.get('replace')!r}")
        e["source"] = "analysis"
        e["source_ref"] = f"{SOURCE_FILE}:{len(rows)}"
        e["source_quote"] = rows[-1]
    if rows:
        with open(os.path.join(directory, SOURCE_FILE), "w", encoding="utf-8") as f:
            f.write("\n".join(rows) + "\n")
    return yaml.safe_dump(edits, sort_keys=False, allow_unicode=True)
