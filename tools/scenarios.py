"""Regenerate the twelve synthetic examples in a new folder."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "codeverify-stepcode"))
from cv_checks.samples import examples


def write(folder):
    folder.mkdir()
    files = {}
    for kind, e, x in examples():
        file = kind + ".json"
        (folder / file).write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        files[kind] = dict(name=file, rules=dict(audit=dict(domain=kind, expect=e)))
    plan = dict(files=files, groups={"all": list(files)})
    (folder / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    write(Path(sys.argv[1]))
