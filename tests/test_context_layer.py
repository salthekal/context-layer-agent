import json
import networkx as nx
import pytest
from context_layer.agent import ask, build_agent
from context_layer.graph import STOP, Context
from context_layer.ontology import check


@pytest.fixture(scope="module")
def c():
    return Context()


def test_lineage_has_no_loops(c):
    assert nx.is_directed_acyclic_graph(c.g)


def test_impact_and_origin_agree(c):
    k = c.by_name["dim_stops"]
    assert all(k in c.origin(x) for x in c.affected(k))


def test_placeholder_is_not_a_meaning(c):
    k = c.by_name["fct_service_by_agency"]
    assert c.n[k]["description"] == "Add description" and c.meaning(k) == "" and c.trust(k)["level"] == STOP


def test_memory_keeps_the_table_between_questions(c):
    a = build_agent(c, model=None)
    ask(a, "What is dim_stops?", "x")
    r = ask(a, "What breaks if we change it?", "x")
    assert r["intent"] == "impact" and r["facts"]["table"] == "dim_stops"
    assert ask(a, "What breaks if we change it?", "someone else")["options"], "another person's chat must not share memory"


def test_unknown_table_is_never_guessed(c):
    r = ask(build_agent(c, model=None), "Can I trust dim_bus_drivers_salary?")
    assert not r["facts"] and "Which of these" in r["answer"]


def test_no_figures(c):
    assert "can't answer" in ask(build_agent(c, model=None), "How many trips ran yesterday?")["answer"]


def test_invented_table_is_rejected_then_replaced(c):
    calls = []

    def bad_model(text):
        calls.append(text)
        return "Yes, use `fct_perfect_stops`, it has 9999 checks."
    r = ask(build_agent(c, model=bad_model), "Can I trust dim_stops_latest?")
    assert "fct_perfect_stops" not in r["answer"] and STOP in r["answer"]
    assert len(calls) == 2 and "fct_perfect_stops" in calls[1], "the second try must be told what was wrong"
    assert [s for s in r["route"] if s.startswith("verify")] == ["verify: rejected", "verify: rejected", "verify: passed"]


def test_hidden_warning_is_rejected(c):
    r = ask(build_agent(c, model=lambda t: "Yes, `dim_stops_latest` is fine."), "Can I trust dim_stops_latest?")
    assert STOP in r["answer"]


def test_good_model_answer_passes(c):
    good = "Check with a person first: `dim_stops_latest` has no automatic check."
    assert ask(build_agent(c, model=lambda t: good), "Can I trust dim_stops_latest?")["answer"] == good


def test_rules_and_code_count_the_same_gap(c):
    f = c.fix_first()
    assert check(c)["A published table must have at least one running check."] == f["feeding_products"] - f["checked_today"]
