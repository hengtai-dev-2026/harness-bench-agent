#!/usr/bin/env python3
"""Measure top-1 accuracy of crypto_solver.py on the synthetic dataset."""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills"))
import crypto_solver as cs

def norm(s):
    return re.sub(r"[^A-Z0-9]", "", s.upper())

data = json.loads((Path(__file__).parent / "synthetic_ciphers.json").read_text(encoding="utf-8"))
by_method = defaultdict(lambda: [0, 0])
top3 = 0
for row in data:
    res = cs.solve_all(row["ciphertext"], lang="en", top=8)
    m = row["method"].split()[0]
    gold = norm(row["answer"])
    hit = any(norm(r[2]) == gold for r in res[:1])
    hit3 = any(norm(r[2]) == gold for r in res[:3])
    by_method[m][0] += int(hit)
    by_method[m][1] += 1
    top3 += int(hit3)
    if not hit:
        print(f"MISS [{row['method']}] gold={gold[:60]!r} top1={res[0][2][:60]!r} ({res[0][1]})" if res else "MISS no result")

tot = sum(v[1] for v in by_method.values())
ok = sum(v[0] for v in by_method.values())
print(f"\nTOP1: {ok}/{tot} = {ok/tot:.1%}   TOP3: {top3}/{tot} = {top3/tot:.1%}")
for m, (a, b) in sorted(by_method.items()):
    print(f"  {m:16s} {a:2d}/{b:2d} = {a/b:.0%}")
