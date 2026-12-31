"""The agent, as a LangGraph state machine. If the type of question is unclear, it shows the full card: meaning, origin, impact and trust.

understand -> find -> collect -> write -> verify -> answer
                 |                          |
                 +-> ask back               +-> rewrite once -> plain template
"""
import json, re
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from .graph import SAFE, Context
from .llm import claude, prompt

RULES = [  # first match wins; order matters
    ("fix", r"\b(fix|repair|improve|switch(ed)? on|turn(ed)? on|enable|prioriti[sz]e|start with)\b.*\b(first|checks?|quality|tests?)\b|biggest (gap|risk)"),
    ("other", r"\b(how many|how much|what was|total|average|forecast|predict|write (me )?(a|an|the)|delete|drop|update the data)\b"),
    ("impact", r"\b(break\w*|impact\w*|affect\w*|downstream|depend\w*|uses? it|who uses|if (i|we|someone) (change|rename|remove|drop)\w*|changing|before (i|we) change|remove|rename)\b"),
    ("trust", r"\b(trust\w*|reliab\w*|safe|rely|confiden\w*|tested|checked|quality|(use|put|show|quote) .* (in|on|to) (a|the|my|our) (\w+ )?(report|board|deck|dashboard|minister|director|client)|correct|accurate)\b"),
    ("origin", r"\b(come from|comes from|coming from|where (does|do|is|are) .* (get|got)|origin\w*|sources?|lineage|built from|made from|feeds?|upstream|behind)\b"),
    ("meaning", r"\b(mean\w*|definition|defin\w*|describe|what is|what's|what does|which table|where (can|do) i find|find|explain|difference)\b")]
KNOWN = {name for name, _ in RULES}
FOLLOW_UP = re.compile(r"\b(it|its|that table|this table|that one|this one|the same table)\b", re.I)
NAME = re.compile(r"[a-z][a-z0-9]*(?:_+[a-z0-9]+)+", re.I)


class State(TypedDict, total=False):
    question: str
    intent: str
    table: str | None
    options: list
    facts: dict
    draft: str
    problems: list
    tries: int
    answer: str
    route: list


def build_agent(context=None, model="auto", memory=True):
    c = context or Context()
    llm = claude() if model == "auto" else model

    def understand(s):
        q, intent = s["question"], None
        for name, pattern in RULES:
            if re.search(pattern, q, re.I):
                intent = name
                break
        if intent is None and llm:
            try:
                r = json.loads(re.search(r"\{.*\}", llm(prompt("understand", question=q, last_table=s.get("table") and c.name(s["table"]))), re.S)[0])
                intent = r.get("intent")
            except Exception:
                intent = None
        return {"intent": intent if intent in KNOWN else "card", "options": [], "problems": [], "tries": 0, "draft": "", "facts": {},
                "route": ["understand"], "answer": ""}

    def find(s):
        q, route = s["question"], s["route"] + ["find"]
        if s["intent"] in ("fix", "other"):
            return {"route": route}
        named = [c.by_name[w.lower()] for w in NAME.findall(q) if w.lower() in c.by_name]
        if named:
            return {"table": named[0], "route": route}
        unknown = [w for w in NAME.findall(q) if w.lower() not in c.definitions]
        if FOLLOW_UP.search(q) and s.get("table") and not unknown:
            return {"route": route + ["memory"]}
        columns = [w for w in NAME.findall(q) if w.lower() in c.definitions]
        if s["intent"] in ("meaning", "card") and columns:
            return {"table": None, "facts": {"column": columns[0]}, "route": route}
        return {"table": None, "options": c.suggest(q, 3), "route": route}

    def ask_back(s):
        """Never guess the table: offer the closest ones and let the person choose."""
        if not s["options"]:
            text = "I could not find a table for that. Can you name it or describe what it holds?"
        else:
            lines = [f"- `{c.name(k)}`: {(c.meaning(k) or 'no description written')[:140]} ({c.trust(k)['level']})" for k in s["options"]]
            text = "Which of these do you mean?\n" + "\n".join(lines)
        return {"answer": text, "route": s["route"] + ["ask back"]}

    def refuse(s):
        return {"answer": "I can't answer that. I know what the tables mean, where they come from, what depends on them and "
                          "whether they are checked, but I don't hold the figures and I can't change data. Please ask the data team.",
                "route": s["route"] + ["hand to a person"]}

    def collect(s):
        """Facts come from the graph only. This is everything the answer is allowed to say."""
        k, f = s.get("table"), {}
        if s["intent"] == "fix":
            r = c.fix_first()
            f = {"tables_behind_published_products": r["feeding_products"], "with_a_running_check": r["checked_today"],
                 "steps": r["steps"][:3], "no_check_written": r["never_written"]}
        elif s["facts"].get("column"):
            col = s["facts"]["column"]
            v = c.conflicts(col)
            f = {"column": col, "definitions": len(v), "examples": [{"tables": len(ks), "for_example": c.name(ks[0]), "text": t[:220]} for ks, t in v[:3]]}
        else:
            t = c.trust(k) if c.n[k]["kind"] == "table" else None
            f = {"table": c.name(k), "kind": c.n[k]["kind"], "meaning": c.meaning(k)[:400] or "no description written"}
            if t:
                f |= {"trust": t["level"], "why": t["reasons"]}
            if s["intent"] in ("origin", "trust", "card"):
                src = c.raw_sources(k)
                f |= {"tables_it_is_built_from": sum(c.n[x]["kind"] == "table" for x in c.origin(k)), "raw_sources": len(src),
                      "directly_from": [c.name(x) for x in sorted(c.g.predecessors(k))][:8]}
            if s["intent"] in ("impact", "card"):
                hit = [x for x in c.affected(k) if c.n[x]["kind"] == "table"]
                f |= {"tables_affected": len(hit), "nearest": [c.name(x) for x in hit[:8]],
                      "published_products_affected": [c.name(x) for x in c.products_reached(k)]}
                if c.n[k]["kind"] == "table":
                    f["also_review"] = [c.name(x) for x in c.review_with(k, 10) if x not in hit][:5]
        return {"facts": f, "route": s["route"] + ["collect"]}

    def template(f, s_intent=None):
        if "steps" in f:
            out = [f"Only {f['with_a_running_check']} of the {f['tables_behind_published_products']} tables behind published products have a running check. Switch these on first:"]
            out += [f"{i}. `{x['folder']}`: {x['checks']} checks already written, protects {x['tables']} more tables (total {x['covered_after']})" for i, x in enumerate(f["steps"], 1)]
            return "\n".join(out + [f"{f['no_check_written']} tables have no check written at all, so they need new ones."])
        if "column" in f:
            out = [f"`{f['column']}` is described in {f['definitions']} different way(s)" + (". Check which one you need:" if f["definitions"] > 1 else ":")]
            return "\n".join(out + [f"- in {x['tables']} table(s), for example `{x['for_example']}`: {x['text']}" for x in f["examples"]])
        out = [f"`{f['table']}`: {f['meaning']}"]
        if "tables_affected" in f:
            out = (out if "raw_sources" in f else []) + [f"A change to `{f['table']}` reaches {f['tables_affected']} tables and {len(f['published_products_affected'])} published product(s)"
                   + (": " + ", ".join(f"`{x}`" for x in f["published_products_affected"]) if f["published_products_affected"] else "") + "."]
            if f["nearest"]:
                out.append("Closest tables affected: " + ", ".join(f"`{x}`" for x in f["nearest"]) + ".")
            if f.get("also_review"):
                out.append("Not connected, but often worth reviewing together: " + ", ".join(f"`{x}`" for x in f["also_review"]) + ".")
        if "raw_sources" in f:
            out.append(f"It is built from {f['tables_it_is_built_from']} tables and {f['raw_sources']} raw sources, directly from: " + (", ".join(f"`{x}`" for x in f["directly_from"]) or "nothing") + ".")
        if f.get("trust"):
            why = "; ".join(f["why"])
            line = f"Trust: {f['trust']}. {why[0].upper() + why[1:]}."
            out = [line] + out if s_intent == "trust" else out + [line]
        return "\n".join(out)

    def write(s):
        plain, facts = template(s["facts"], s["intent"]), json.dumps(s["facts"], indent=1)
        if not llm or s["tries"] >= 2:
            return {"draft": plain, "tries": s["tries"] + 1, "route": s["route"] + ["write (template)"]}
        fix = "- Your last answer was rejected: " + "; ".join(s["problems"]) if s["problems"] else ""
        return {"draft": llm(prompt("write", question=s["question"], facts=facts, correction=fix)).strip(),
                "tries": s["tries"] + 1, "route": s["route"] + ["write (model)"]}

    def verify(s):
        """Reject an answer that names a table or a number the facts do not contain, or hides a trust warning."""
        facts, d = json.dumps(s["facts"]) + template(s["facts"]), s["draft"]
        problems = []
        if "CANNOT_ANSWER" in d:
            problems.append("the facts do contain an answer")
        known = {w.lower() for w in NAME.findall(facts)}
        invented = sorted({w for w in NAME.findall(d) if w.lower() not in known})
        if invented:
            problems.append("tables not in the facts: " + ", ".join(invented))
        numbers = lambda t: set(re.findall(r"(?<![\w.])\d[\d,.]*\d|(?<![\w.])\d", t))
        extra = sorted(numbers(d) - numbers(facts))
        if extra:
            problems.append("numbers not in the facts: " + ", ".join(extra))
        level = s["facts"].get("trust")
        if level and level != SAFE and level.lower() not in d.lower():
            problems.append(f"missing trust warning '{level}'")
        return {"problems": problems, "answer": "" if problems else d, "route": s["route"] + ["verify: " + ("rejected" if problems else "passed")]}

    g = StateGraph(State)
    for name, f in dict(understand=understand, find=find, ask_back=ask_back, refuse=refuse, collect=collect, write=write, verify=verify).items():
        g.add_node(name, f)
    g.add_edge(START, "understand")
    g.add_edge("understand", "find")
    g.add_conditional_edges("find", lambda s: "refuse" if s["intent"] == "other" else "collect" if s["intent"] == "fix" or s["facts"].get("column") or (s.get("table") and not s["options"]) else "ask_back",
                            ["refuse", "collect", "ask_back"])
    g.add_edge("collect", "write")
    g.add_edge("write", "verify")
    g.add_conditional_edges("verify", lambda s: END if s["answer"] else "write", [END, "write"])
    g.add_edge("ask_back", END)
    g.add_edge("refuse", END)
    return g.compile(checkpointer=InMemorySaver() if memory else None)


def ask(agent, question, thread="me"):
    return agent.invoke({"question": question}, {"configurable": {"thread_id": thread}, "recursion_limit": 15})
