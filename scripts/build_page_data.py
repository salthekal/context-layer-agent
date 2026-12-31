"""Small data file for the interactive page (page/data.js)."""
import json, sys
from pathlib import Path
from context_layer.agent import ask, build_agent
from context_layer.graph import CARE, SAFE, Context

c = Context()
ids = list(c.n); ix = {k: i for i, k in enumerate(ids)}
feeds = {x for p in c.products for x in c.origin(p) if c.n[x]["kind"] == "table"}
col = lambda n: {"source": 0, "reference": 0, "product": 4}.get(n["kind"], {"staging": 1, "intermediate": 2}.get(n["layer"], 3))
nodes = []
for k in ids:
    n = c.n[k]; t = c.trust(k) if n["kind"] == "table" else None
    nodes.append([n["name"], col(n), n["domain"], c.meaning(k)[:260], len(n["checks_running"]), len(n["checks_off"]),
                  -1 if not t else {SAFE: 0, CARE: 1}.get(t["level"], 2), int(k in feeds),
                  [ix[x] for x in c.review_with(k, 10) if x not in set(c.affected(k))][:4] if t else [], n["layer"] + "/" + n["domain"]])
a = build_agent(c, model=None)
qs = ["Can I trust dim_stops_latest?", "What breaks if we change dim_schedule_feeds?", "What does service_date mean?",
      "Which checks should we switch on first?", "How many passengers did we carry last month?", "Can I trust dim_bus_drivers_salary?"]
chat = [{"q": q, "a": (r := ask(a, q, str(i)))["answer"], "r": r["route"]} for i, q in enumerate(qs)]
out = {"n": nodes, "e": [[ix[x], ix[y]] for x, y in c.g.edges], "fix": c.fix_first(), "bt": json.loads(Path("outputs/backtest.json").read_text())["newest"],
       "chat": chat, "commit": c.meta["commit"][:8]}
Path(sys.argv[1]).write_text("const D=" + json.dumps(out, separators=(",", ":")) + ";")
print(Path(sys.argv[1]).stat().st_size)
