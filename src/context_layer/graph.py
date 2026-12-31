"""Questions the context graph can answer exactly: origin, impact, meaning and trust."""
import json, re
from collections import Counter, defaultdict
from functools import cached_property
from pathlib import Path

import networkx as nx
import numpy as np
from rank_bm25 import BM25Okapi

from .build import norm

DATA = Path(__file__).resolve().parents[2] / "data" / "context_graph.json"
SAFE, CARE, STOP = "Safe to use", "Use with care", "Check with a person first"


STOP_WORDS = set("a an the is are was be do does did can could may i we you our my me it its this that these those there what which who where when how why "
                 "of for in on to from with by about and or if any one table tables hold holds data need want have has show shows find use rely trust each".split())
PLACEHOLDER = re.compile(r"^(add description|todo\b.*|tbd)?\W*$", re.I)


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower().replace("_", " "))


class Context:
    def __init__(self, graph=None):
        g = graph or json.loads(DATA.read_text())
        self.n, self.changes, self.meta = g["nodes"], g.get("changes", []), {k: g.get(k) for k in ("source", "commit")}
        self.g = nx.DiGraph()
        self.g.add_nodes_from(self.n)
        self.g.add_edges_from(g["edges"])
        self.tables = [k for k in self.n if self.n[k]["kind"] == "table"]
        self.products = [k for k in self.n if self.n[k]["kind"] == "product"]
        self.by_name = {self.n[k]["name"].lower(): k for k in reversed(list(self.n))}

    @cached_property
    def undirected(self):
        return self.g.to_undirected()

    @cached_property
    def index(self):
        return BM25Okapi([words((self.n[k]["name"] + " ") * 3 + self.n[k]["description"] + " " + " ".join(self.n[k]["columns"]))
                          for k in self.tables])

    def name(self, k):
        return self.n[k]["name"]

    def meaning(self, k):
        """The written description, or '' when it is missing or only a placeholder such as 'Add description'."""
        d = self.n[k]["description"]
        return "" if PLACEHOLDER.match(d) else d

    # ---- finding the right table
    def search(self, text, top=10):
        s = self.index.get_scores(words(text))
        return [(self.tables[i], float(s[i])) for i in np.argsort(-s, kind="stable")[:top] if s[i] > 0]

    def suggest(self, question, top=3):
        """Tables to offer for a question in plain words. Common words are dropped and finished tables are preferred."""
        q = " ".join(w for w in words(question) if w not in STOP_WORDS)
        found = [(k, s * (1.3 if self.n[k]["layer"] == "mart" else 1)) for k, s in self.search(q, 40)]
        return [k for k, _ in sorted(found, key=lambda x: -x[1])[:top]]

    # ---- lineage
    def _walk(self, g, k):
        d = nx.single_source_shortest_path_length(g, k)
        return [x for x in sorted(d, key=lambda x: (d[x], x)) if x != k]

    def affected(self, k):
        """Everything that receives a change in k, nearest first. Exact: read from the lineage, not guessed."""
        return self._walk(self.g, k)

    def origin(self, k):
        return self._walk(self.g.reverse(copy=False), k)

    def raw_sources(self, k):
        return [x for x in self.origin(k) if self.n[x]["kind"] == "source"]

    def products_reached(self, k):
        return [x for x in ([k] + self.affected(k)) if self.n[x]["kind"] == "product"]

    def review_with(self, k, top=10):
        """Tables people are likely to change together with k: similar meaning + close in the lineage (rank fusion)."""
        text = [t for t, _ in self.search(self.name(k) + " " + self.n[k]["description"], len(self.tables)) if t != k]
        d = nx.single_source_shortest_path_length(self.undirected, k, cutoff=3)
        near = [x for x in sorted(d, key=lambda x: (d[x], x)) if x != k and self.n[x]["kind"] == "table"]
        score = Counter()
        for ranking in (text, near):
            for r, x in enumerate(ranking[:60]):
                score[x] += 1 / (20 + r)
        return [x for x, _ in score.most_common(top)]

    # ---- meaning
    @cached_property
    def definitions(self):
        d = defaultdict(lambda: defaultdict(list))
        for k in self.tables:
            for c, text in self.n[k]["columns"].items():
                if text:
                    d[c.lower()][norm(text)].append(k)
        return d

    def conflicts(self, column):
        """The same column name described in different ways: [(tables, one description), ...], most common first."""
        found = self.definitions.get(column.lower(), {})
        return sorted(((ks, self.n[ks[0]]["columns"].get(column) or t) for t, ks in found.items()), key=lambda x: -len(x[0]))

    # ---- trust
    def trust(self, k):
        n = self.n[k]
        up = [x for x in self.origin(k) if self.n[x]["kind"] == "table"]
        up_checked = [x for x in up if self.n[x]["checks_running"]]
        reasons, level = [], SAFE
        if n["checks_running"]:
            reasons.append(f"{len(n['checks_running'])} automatic checks are running on it")
        elif n["checks_off"]:
            level = CARE
            reasons.append(f"{len(n['checks_off'])} checks are written for it, but all of them are switched off")
        else:
            level = STOP
            reasons.append("no automatic check has been written for it")
        if n["checks_running"] and up and not up_checked:
            level = CARE
            reasons.append(f"none of the {len(up)} tables it is built from has a running check")
        elif up:
            reasons.append(f"{len(up_checked)} of the {len(up)} tables it is built from have a running check")
        if not self.meaning(k):
            level = STOP
            reasons.append("nobody has written down what it means")
        return {"level": level, "reasons": reasons}

    def fix_first(self):
        """Which group of switched-off checks protects the most published tables? Checks are switched per folder, so rank folders."""
        feeds = {x for p in self.products for x in self.origin(p) if self.n[x]["kind"] == "table"}
        covered = {x for x in feeds if self.n[x]["checks_running"]}
        groups = defaultdict(set)
        for k in feeds - covered:
            if self.n[k]["checks_off"]:
                groups[f"{self.n[k]['layer']}/{self.n[k]['domain']}"].add(k)
        steps, done = [], set(covered)
        while groups:
            best = max(groups, key=lambda x: (len(groups[x]), x))
            ks = groups.pop(best)
            done |= ks
            steps.append({"folder": best, "tables": len(ks), "checks": sum(len(self.n[k]["checks_off"]) for k in ks),
                          "covered_after": len(done), "of": len(feeds)})
        return {"feeding_products": len(feeds), "checked_today": len(covered), "never_written": len(feeds) - len(done), "steps": steps}
