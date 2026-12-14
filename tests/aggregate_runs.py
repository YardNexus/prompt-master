#!/usr/bin/env python3
"""Aggregate repeated eval runs into per-check pass rates.

Usage:
  python3 tests/aggregate_runs.py --before DIR [DIR ...] --after DIR [DIR ...]
"""
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import output_checks as oc  # noqa: E402


def collect(dirs):
    rates = defaultdict(lambda: [0, 0])  # (case, id) -> [passed, runs]
    for d in dirs:
        for case, rows in oc.grade_dir(Path(d)).items():
            for r in rows or []:
                k = (case, r["id"])
                rates[k][0] += r["ok"]
                rates[k][1] += 1
    return rates


def main(argv):
    i, j = argv.index("--before"), argv.index("--after")
    before = argv[i + 1:j] if i < j else argv[i + 1:]
    after = argv[j + 1:] if j > i else argv[j + 1:i]
    b, a = collect(before), collect(after)
    for case in oc.CASES:
        print(f"\n== {case}")
        for c in oc.CASES[case]:
            bp, bn = b.get((case, c.id), [0, 0])
            ap, an = a.get((case, c.id), [0, 0])
            flag = "" if (bn and ap / an == bp / bn) else ("  ↑" if an and bn and ap / an > bp / bn else "  ↓" if an and bn else "")
            print(f"   {c.id:3} [{c.finding:9}] before {bp}/{bn}  after {ap}/{an}{flag}  {c.desc}")
    tb = sum(p for p, _ in b.values()); nb = sum(n for _, n in b.values())
    ta = sum(p for p, _ in a.values()); na = sum(n for _, n in a.values())
    print(f"\nBefore: {tb}/{nb} ({100*tb/nb:.1f}%) over {len(before)} runs · After: {ta}/{na} ({100*ta/na:.1f}%) over {len(after)} runs")
    full_b = {case: all(b[(case, c.id)][0] == b[(case, c.id)][1] for c in oc.CASES[case]) for case in oc.CASES}
    full_a = {case: all(a[(case, c.id)][0] == a[(case, c.id)][1] for c in oc.CASES[case]) for case in oc.CASES}
    print(f"Cases passing every check in every run: before {sum(full_b.values())}/{len(full_b)} · after {sum(full_a.values())}/{len(full_a)}")


if __name__ == "__main__":
    main(sys.argv[1:])
