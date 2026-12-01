"""Recompute the V4 rag-mode numbers that compare_trials does not cover.

    python -m eval.compare_rag   # V3 control (eval/trials) vs rag mode (eval/runs_v4)

Only the security reviewer retrieves, so this looks at that role: which seeded
defects it tags, split by the role each defect belongs to, and how its concerns
cite the retrieved NIST chunks (eval/metrics/citations.py). Overall recall,
precision, cost and latency come from:
    python -m eval.compare_trials --trials-dir eval --baseline trials/v3_control --configs trials/v3_control runs_v4/v4_rag
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import yaml

from eval.metrics.citations import citation_stats
from eval.runners.run_scenario import RAG_ROLES

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = {"v3_control": ROOT / "eval" / "trials" / "v3_control", "v4_rag": ROOT / "eval" / "runs_v4" / "v4_rag"}
(ROLE,) = {role.value for role in RAG_ROLES}  # this script assumes one retrieving role


def main() -> int:
    owner = {}
    for path in (ROOT / "eval" / "scenarios").glob("*.yaml"):
        scenario = yaml.safe_load(path.read_text(encoding="utf-8"))
        for d in scenario.get("seeded_defects", []):
            owner[(scenario["id"], d["id"])] = d["should_be_caught_by"]
    queries = yaml.safe_load((ROOT / "eval" / "retrieval" / "queries.yaml").read_text(encoding="utf-8"))["queries"]
    labels = {q["scenario"]: set(q["relevant"]) for q in queries if q["group"] == "pipeline" and q["relevant"]}

    for name, root in CONFIGS.items():
        tags, cites = Counter(), Counter()
        for path in sorted(root.glob("t*/*.json")):
            run = json.loads(path.read_text(encoding="utf-8"))
            for gate in run["gate_results"]:
                for response in gate["agent_responses"]:
                    if response["agent"] != ROLE:
                        continue
                    for concern in response["concerns"]:
                        tags["concerns"] += 1
                        defect_owner = owner.get((run["scenario_id"], concern.get("defect_id")))
                        if defect_owner:
                            tags["own role" if defect_owner == ROLE else "other roles"] += 1
            if name != "v4_rag":  # control-mode references are free-text artifact pointers, not chunk IDs
                continue
            stats = citation_stats(run, {ROLE}, labels.get(run["scenario_id"]))
            cites.update(concerns=stats.concerns, citing=stats.citing, cited=stats.cited)
            if stats.cited_relevant is not None:
                cites.update(labeled_cited=stats.cited, labeled_relevant=stats.cited_relevant)
        print(f"{name}: security reviewer concerns {tags['concerns']}, seeded-defect tags "
              f"{tags['own role']} own role / {tags['other roles']} other roles (3 trials)")
        if cites["cited"]:
            print(f"  citation rate {cites['citing'] / cites['concerns']:.2f} ({cites['citing']}/{cites['concerns']}), "
                  f"citation relevance {cites['labeled_relevant'] / cites['labeled_cited']:.2f} "
                  f"({cites['labeled_relevant']}/{cites['labeled_cited']} cited chunks in labeled scenarios)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
