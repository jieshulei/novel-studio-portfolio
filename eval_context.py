"""Offline scene selection diagnostic. Run from a clean checkout, no configuration."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "SKILL/fanqie-fiction-studio/scripts"))
import scene_recall
import task_inputs

CASES = ROOT / "docs/scene-cases.json"


def evaluate():
    payload = CASES.read_bytes()
    spec = json.loads(payload)
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        cfg = dict(root=root, active=True, materials="materials.json")
        materials = []
        for ident, tag, title in spec["materials"]:
            source = root / (ident + ".txt")
            source.write_text(title, encoding="utf8")
            selector = f"voice={source}#L1-L1"
            record, _ = task_inputs.parse_input(selector)
            materials.append(dict(id=ident, kind="story", tags=[tag], title=title,
                                  body=title, when_to_use=title,
                                  sources=[dict(input=selector, selected_sha256=record["selected_sha256"])]))
        (root / cfg["materials"]).write_text(json.dumps(dict(schema=1, scope="demo",
                                                           materials=materials)), encoding="utf8")
        for ident, question, expected in spec["cases"]:
            hits = scene_recall.rank("demo", cfg, question)
            got = [item["id"] for item in hits[:2]]
            rows.append(dict(id=ident, selected=got, missed=sorted(set(expected)-set(got)),
                             extra=sorted(set(got)-set(expected))))
    return dict(cases_sha256=hashlib.sha256(payload.replace(b"\r\n", b"\n")).hexdigest(),
                exact=sum(not (r["missed"] or r["extra"]) for r in rows), total=len(rows),
                missed=sum(len(r["missed"]) for r in rows), extra=sum(len(r["extra"]) for r in rows),
                rows=rows)


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
