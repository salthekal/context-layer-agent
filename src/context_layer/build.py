"""Turn the warehouse's own files into one context graph: tables, columns, sources, checks and published products."""
import argparse, json, re, subprocess
from collections import defaultdict
from pathlib import Path

PROJECT = "calitp_warehouse"
KINDS = {"model": "table", "source": "source", "seed": "reference", "exposure": "product"}


def norm(text):
    return re.sub(r"\W+", " ", (text or "").lower()).strip()


def test_targets(test):
    """The table a check is about: the attached node, or every table a hand-written check reads."""
    return [test["attached_node"]] if test.get("attached_node") else test["depends_on"]["nodes"]


def history(repo, since, known):
    """Real changes: which tables people edited together. Used by the back-test and as project memory."""
    out = subprocess.run(["git", "-C", repo, "log", f"--since={since}", "--name-only", "--no-merges", "--date=short",
                          "--format=@@%H|%ad|%s", "--", "warehouse/models"], capture_output=True, text=True, check=True).stdout
    changes = []
    for block in out.split("@@")[1:]:
        head, *files = block.strip().split("\n")
        sha, date, title = head.split("|", 2)
        sql = [f for f in files if f.endswith(".sql")]
        tables = [known[f] for f in sql if f in known]
        if tables:
            changes.append({"sha": sha[:10], "date": date, "title": title, "tables": tables, "files": len(sql)})
    return changes


def build(manifest, repo=None, since="2024-07-01"):
    raw = {**manifest["nodes"], **manifest["sources"], **manifest["exposures"]}
    keep = {k: v for k, v in raw.items() if v["package_name"] == PROJECT and v["resource_type"] in KINDS}
    running, switched_off = defaultdict(list), defaultdict(list)
    for t in manifest["nodes"].values():
        if t["resource_type"] == "test":
            for d in test_targets(t):
                running[d].append((t.get("test_metadata") or {}).get("name") or t["name"])
    for versions in manifest["disabled"].values():
        for t in versions:
            if t["resource_type"] == "test":
                for d in test_targets(t):
                    switched_off[d].append((t.get("test_metadata") or {}).get("name") or t["name"])
    nodes, edges, known = {}, [], {}
    for k, v in keep.items():
        kind = KINDS[v["resource_type"]]
        nodes[k] = {
            "name": v["name"], "kind": kind,
            "layer": v["fqn"][1] if kind == "table" else kind,
            "domain": v["fqn"][2] if kind == "table" and len(v["fqn"]) > 3 else (v.get("source_name") or kind),
            "description": " ".join((v.get("description") or "").split()),
            "columns": {c["name"]: " ".join((c["description"] or "").split()) for c in v.get("columns", {}).values()},
            "path": v["original_file_path"],
            "owner": (v.get("owner") or {}).get("email"),
            "checks_running": sorted(running[k]), "checks_off": sorted(switched_off[k])}
        if v["resource_type"] == "model":
            known["warehouse/" + v["original_file_path"]] = k
        edges += [[d, k] for d in sorted(set(v.get("depends_on", {}).get("nodes", []))) if d in keep]
    graph = {"source": "https://github.com/cal-itp/data-infra", "nodes": nodes, "edges": edges}
    if repo:
        graph["commit"] = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        graph["changes"] = history(repo, since, known)
    return graph


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--repo", default="work/data-infra")
    a.add_argument("--out", default="data/context_graph.json")
    a = a.parse_args()
    g = build(json.load(open(f"{a.repo}/warehouse/target/manifest.json")), a.repo)
    Path(a.out).write_text(json.dumps(g, indent=0, sort_keys=True))
    print(len(g["nodes"]), "nodes,", len(g["edges"]), "links,", len(g["changes"]), "real changes")
