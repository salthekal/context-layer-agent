"""Export the context graph as linked data (RDF) and check it against the governance rules (SHACL)."""
import json
from collections import Counter
from pathlib import Path
from rdflib import RDF, Graph, Literal, Namespace
from .graph import Context

ROOT = Path(__file__).resolve().parents[2]
O, D = Namespace("https://salmanaboud.com/context-layer/ontology#"), Namespace("https://salmanaboud.com/context-layer/data/")
CLASS = {"table": O.Table, "source": O.Source, "reference": O.Reference, "product": O.Product}


def to_rdf(c):
    g = Graph()
    g.bind("", O); g.bind("d", D)
    for k, n in c.n.items():
        s = D[k]
        g.add((s, RDF.type, CLASS[n["kind"]]))
        if n["kind"] == "table":
            if c.products_reached(k):
                g.add((s, RDF.type, O.PublishedTable))
            if c.meaning(k):
                g.add((s, O.meaning, Literal(c.meaning(k))))
            g.add((s, O.checksRunning, Literal(len(n["checks_running"]))))
            g.add((s, O.checksSwitchedOff, Literal(len(n["checks_off"]))))
        if n["owner"]:
            g.add((s, O.owner, Literal(n["owner"])))
    for a, b in c.g.edges:
        g.add((D[a], O.feeds, D[b]))
    return g


def check(c):
    from pyshacl import validate
    _, report, _ = validate(to_rdf(c), shacl_graph=str(ROOT / "ontology/governance_rules.ttl"), advanced=False)
    SH = Namespace("http://www.w3.org/ns/shacl#")
    return dict(Counter(str(report.value(r, SH.resultMessage)) for r in report.subjects(RDF.type, SH.ValidationResult)))


if __name__ == "__main__":
    c = Context()
    to_rdf(c).serialize(ROOT / "outputs/context_graph.ttl")
    broken = check(c)
    (ROOT / "outputs/governance_check.json").write_text(json.dumps(broken, indent=1))
    print(json.dumps(broken, indent=1))
