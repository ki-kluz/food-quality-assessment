"""Сопоставление требований с планом, дополнениями и тестами pytest."""

import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def build(report):
    specs = read(HERE / "manual/srs.csv")
    ids = {s["ID"] for s in specs}
    assert len(specs) == len(ids) == 162
    protocol = (HERE / "manual/protocol.md").read_text(encoding="utf-8")
    official = re.findall(r"^## (\S+) ·", protocol, re.M)
    assert len(official) == len(set(official)) == 72
    variants = defaultdict(list)
    lines = (HERE / "manual/variants.md").read_text(encoding="utf-8").splitlines()
    used = set()
    for line in lines:
        if not line.startswith("| ВР-"):
            continue
        _, case, requirements, steps, expected, _ = [v.strip() for v in line.split("|")]
        assert case not in used and steps and expected
        used.add(case)
        for key in requirements.split():
            assert key in ids, key
            variants[key].append(case)
    tested = defaultdict(list)
    counts = Counter()
    seen = set()
    for item in read(report):
        name = item["pytest"]
        assert name not in seen, name
        seen.add(name)
        counts[item["result"]] += 1
        for key in item["SRS"].split():
            assert key in ids, key
            tested[key].append(name)
    target = HERE / "results" / (report.stem + "-trace.csv")
    single = []
    with target.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["SRS", "priority", "requirement", "protocol", "supplement", "pytest count", "pytest nodes"]
        )
        for spec in specs:
            key = spec["ID"]
            cases = [x.strip() for x in spec["protocol"].split(",")]
            assert set(cases) <= set(official) and len(set(cases)) == len(cases), cases
            if len(cases + variants[key]) < 2:
                single.append(key)
            writer.writerow(
                [
                    key,
                    spec["priority"],
                    spec["requirement"],
                    spec["protocol"],
                    ", ".join(variants[key]),
                    len(tested[key]),
                    "\n".join(tested[key]),
                ]
            )
    print(f"Документированные сценарии: {len(official)} + {len(used)} дополнительных")
    print("Требования с единственным сценарием плана:", len(single), " ".join(single))
    print(f"Ссылки на pytest в выбранном наборе: {sum(bool(v) for v in tested.values())}/162")
    print("Без прямой связи с pytest:", ", ".join(k for k in sorted(ids) if not tested[k]))
    print("Тесты:", dict(counts))
    print(target)
    if single:
        raise ValueError("Не хватает второго сценария " + ", ".join(single))


if __name__ == "__main__":
    build(HERE / "results" / (sys.argv[1] if len(sys.argv) > 1 else "list.csv"))
