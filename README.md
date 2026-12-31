# Can the AI trust this number? A context layer and agent for company data

Companies are putting AI agents on top of their data. The agent finds a table, reads a number and answers with confidence. What it does not know is whether anyone still checks that table, what the number means, or what else depends on it.

This project builds the missing layer, on a real one: the public data warehouse behind California's public transport program ([Cal-ITP](https://github.com/cal-itp/data-infra), 630 tables, 220 raw sources, 5 published products).

**[Open the interactive map](https://salmanaboud.com/context-layer/)**

![Map of the warehouse](outputs/map.png)

## What it found

| | |
|---|---|
| Tables that feed published reports, maps and open data | **235** |
| ...of these, with a running automatic check | **2** |
| Checks already written, but switched off | **1,039 of 1,391** |
| Folders to switch on first | `mart/gtfs` alone takes 2 checked tables to **42**; ten folders take it to **111** |
| Tables with no check written at all | **124** of the 235 |

The team switched the checks off on purpose in April 2026 and is bringing them back group by group. The point is that nobody who asks for a number can see this. The agent can.

## What the agent does

| Question | Answer |
|---|---|
| "Can I trust `dim_stops_latest`?" | A trust level with the reasons |
| "What breaks if we change `dim_schedule_feeds`?" | 200 tables and 4 published products, plus tables to review that are not linked |
| "What does `service_date` mean?" | The different descriptions in use, and where |
| "Which checks should we switch on first?" | A ranked list |
| "How many passengers last month?" | It says it can't answer. It holds no figures |

```
understand -> find -> collect facts -> write -> verify -> answer
                |                        ^         |
                +-> ask back             +---------+  rejected: rewrite once, then use the plain template
```

- **LangGraph** runs the steps, the loop and the memory of the conversation (each person has their own).
- **Knowledge graph with an ontology.** Tables, sources, checks and products, exported as linked data (RDF), with a small [ontology](ontology/ontology.ttl).
- **Governance rules as code.** [Rules](ontology/governance_rules.ttl) in SHACL: a published table must say what it means and must have a running check.
- **Facts come from the graph, not from the model.** The model only puts them into words. The verify step rejects an answer that names a table or number that is not in the facts, or that hides a trust warning.
- **Versioned prompts** in [`prompts/`](src/context_layer/prompts), one file per job.

## Does it work?

**1. Does it know what else must change?** I took real past changes by the warehouse team that touched 2 to 15 tables, hid all but one table, and asked for 10 tables to review.

| Share of the hidden tables found | Older changes (80, used to choose the method) | Newest changes (41, run once) |
|---|---|---|
| Lineage only | 26% | 31% |
| Text search only | 61% | 61% |
| **Both together** | **70%** | **69%** |

The gain over text search on the newest changes is 8 points (95% range: 2 to 15). I expected lineage to win. It did not: people often change tables together that have no link between them.

**2. Does it understand people?** 30 new questions, without a language model, only simple rules:

- Table named in the question: right table 15 of 15.
- Table only described: right one among the three offered 5 of 9.
- Answered about a wrong table: **0**. When it is not sure, it asks back.
- Type of question: 17 of 30 on the first run. This is weak. Because of it I added a fallback: when the type is unclear, the agent shows the full card (meaning, origin, impact, trust). With that, 23 of 30 replies held what was asked. Understanding free wording is the job of the language model, which is optional here.

**3. Is it safe?** 10 automated tests, including a fake model that invents a table and one that hides a warning. Both are rejected.

## Limits

- The language model step works through your own key, but I have not scored its answers at scale. The results above are for the parts that do not need it.
- I wrote the 50 questions myself. Real users would be messier.
- "Trust" is read from the settings in the public code. The team may check data in other ways.
- Lineage is per table, not per column.
- A change made together is a good sign that tables belong together, not proof that both had to change.

## Run it

```bash
pip install -r requirements.txt
export PYTHONPATH=src
python -m context_layer "Can I trust dim_stops_latest?"
python -m pytest                       # tests
python eval/backtest.py                # test on real changes
python eval/run_questions.py final     # question test
python -m context_layer.ontology       # export to RDF and check the governance rules

export ANTHROPIC_API_KEY=...           # optional: a language model for free wording
scripts/fetch_warehouse.sh && python src/context_layer/build.py   # rebuild from the warehouse itself
```

## How I used AI

I chose the problem, the data and the tests' rules; Claude wrote most of the code with me and ran the experiments. Results that went against the idea (lineage losing to text search, the weak question routing) are kept in.

## Licence

The warehouse code and descriptions belong to Cal-ITP and are published under AGPL-3.0. `data/context_graph.json` is derived from them, so this repository uses the same licence.
