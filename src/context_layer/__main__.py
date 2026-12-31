"""python -m context_layer "Can I trust dim_stops_latest?"   (no question: opens a chat)"""
import sys
from .agent import ask, build_agent

agent = build_agent()
if len(sys.argv) > 1:
    r = ask(agent, " ".join(sys.argv[1:]))
    print(r["answer"], "\n\nSteps:", " > ".join(r["route"]))
else:
    while (q := input("\nAsk (empty line to stop): ").strip()):
        print(ask(agent, q)["answer"])
