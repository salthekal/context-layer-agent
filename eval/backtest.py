"""Does the context layer know what else must change? Tested on real changes made by the warehouse team.

For every past change that touched 2 or more tables: hide all but one table, ask for 10 tables to review,
and count how many of the hidden ones are in the list. Older changes were used to choose the method; the
newest ones were run once, after the method was fixed.
"""
import csv, json
from collections import defaultdict
from pathlib import Path
import numpy as np
from context_layer.graph import Context

SPLIT, TOP = "2026-05-01", 10
c = Context()
methods = {
    "Text search only": lambda k: [t for t, _ in c.search(c.name(k) + " " + c.n[k]["description"], TOP + 1) if t != k][:TOP],
    "Lineage only": lambda k: [x for x in c.affected(k) if c.n[x]["kind"] == "table"][:TOP],
    "Context layer (both)": lambda k: c.review_with(k, TOP)}
cases = [x for x in c.changes if len(x["tables"]) >= 2 and x["files"] <= 15]
rows, out = [], {}
for part, group in (("older", [x for x in cases if x["date"] < SPLIT]), ("newest", [x for x in cases if x["date"] >= SPLIT])):
    score = defaultdict(list)
    for x in group:
        for m, f in methods.items():
            got = np.mean([len(set(f(k)) & (set(x["tables"]) - {k})) / min(TOP, len(set(x["tables"])) - 1) for k in x["tables"]])
            score[m].append(got)
            rows.append([part, x["sha"], x["date"], len(x["tables"]), m, round(float(got), 3)])
    rng = np.random.default_rng(7)
    diff = np.array(score["Context layer (both)"]) - np.array(score["Text search only"])
    boot = [rng.choice(diff, len(diff)).mean() for _ in range(5000)]
    out[part] = {"changes": len(group), **{m: round(float(np.mean(v)), 3) for m, v in score.items()},
                 "gain_vs_text": [round(float(v), 3) for v in (diff.mean(), *np.percentile(boot, [2.5, 97.5]))]}
Path("outputs/backtest.json").write_text(json.dumps(out, indent=1))
with open("outputs/backtest_per_change.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["part", "change", "date", "tables", "method", "share_found"]); w.writerows(rows)
print(json.dumps(out, indent=1))
