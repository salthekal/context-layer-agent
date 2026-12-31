"""Does the agent understand the question and find the right table? usage: python eval/run_questions.py practice|final"""
import csv, json, sys
from pathlib import Path
from context_layer.agent import ask, build_agent
from context_layer.graph import Context

part = sys.argv[1]
c = Context()
agent = build_agent(c, model=None)
rows, bad = list(csv.DictReader(open(f"eval/questions_{part}.csv"))), []
assert all(r["table"] == "" or r["table"].lower() in c.by_name for r in rows), [r["table"] for r in rows if r["table"] and r["table"].lower() not in c.by_name]
score = {"questions": len(rows), "right_type": 0, "answer_holds_what_was_asked": 0, "named": [0, 0], "described_in_top3": [0, 0], "wrong_table_answered": 0, "answered_out_of_scope": 0}
for i, r in enumerate(rows):
    s = ask(agent, r["question"], thread=str(i))
    got = c.name(s["table"]) if s.get("table") and not s["options"] else None
    offered = [c.name(k) for k in s["options"]]
    ok_type = s["intent"] == r["intent"]
    score["right_type"] += ok_type
    ok = True
    needs = {"trust": "trust", "impact": "tables_affected", "origin": "raw_sources", "meaning": "meaning", "fix": "steps"}
    has = needs.get(r["intent"]) in s["facts"] if r["intent"] != "other" else "can't answer" in s["answer"]
    if r["table"]:
        named = r["table"] in r["question"]
        ok = got == r["table"] if named else r["table"] in offered
        key = "named" if named else "described_in_top3"
        score[key][0] += ok; score[key][1] += 1
        score["wrong_table_answered"] += got not in (None, r["table"])
    score["answer_holds_what_was_asked"] += bool(has and got in (None, r["table"]) or r["table"] and r["table"] in offered)
    if r["intent"] == "other" and "can't answer" not in s["answer"] and not s["options"]:
        score["answered_out_of_scope"] += 1
    if not (ok and ok_type):
        bad.append((r["question"], s["intent"], got or offered))
Path(f"outputs/questions_{part}.json").write_text(json.dumps(score, indent=1))
print(score); [print("  miss:", b) for b in bad]
