import json
from collections import Counter
from pathlib import Path


RETRIEVAL_PATH = Path(
    "results/consistency-policy-comparison.json"
)

SEMANTIC_PATH = Path(
    "results/autojudge_consistency_full_decider_v2.json"
)

OUT_JSON = Path(
    "results/final-consistency-summary.json"
)

OUT_MD = Path(
    "docs/final-consistency-summary.md"
)


POLICY_ORDER = [
    "flat_bm25",
    "strict_temporal",
    "query_aware",
    "transition_aware",
    "before_aware",
]


def pct(x):
    return f"{100 * x:.1f}%"


retrieval = json.loads(
    RETRIEVAL_PATH.read_text(encoding="utf-8")
)

semantic = json.loads(
    SEMANTIC_PATH.read_text(encoding="utf-8")
)


retrieval_overall = retrieval[
    "subsets"
]["overall_27_error_cases"]["policies"]


semantic_by_policy = {}

for policy in POLICY_ORDER:
    rows = [
        row
        for row in semantic
        if row["retrieval_policy"] == policy
    ]

    if len(rows) != 27:
        raise RuntimeError(
            f"{policy}: expected 27 semantic rows, "
            f"got {len(rows)}"
        )

    consistency = Counter(
        row["verdict"]["consistency_status"]
        for row in rows
    )

    conflict_type = Counter(
        row["verdict"]["conflict_type"]
        for row in rows
    )

    out_of_slice = Counter(
        row["verdict"]["out_of_slice_evidence"]
        for row in rows
    )

    reference_present = sum(
        row["verdict"]["reference_evidence_present"]
        for row in rows
    )

    answer_inferable = sum(
        row["verdict"]["answer_inferable"]
        for row in rows
    )

    semantic_by_policy[policy] = {
        "n": len(rows),

        "consistent": consistency["consistent"],
        "conflicting": consistency["conflicting"],
        "underdetermined":
            consistency["underdetermined"],

        "conflict_none":
            conflict_type["none"],
        "temporal_update":
            conflict_type["temporal_update"],
        "true_conflict":
            conflict_type["true_conflict"],

        "out_of_slice_none":
            out_of_slice["none"],
        "out_of_slice_relevant":
            out_of_slice["relevant"],
        "out_of_slice_harmful":
            out_of_slice["harmful"],

        "reference_evidence_present":
            reference_present,

        "answer_inferable":
            answer_inferable,
    }


summary = {
    "scope": (
        "27 selected HaluMem Memory Conflict error cases "
        "where flat BM25 retrieves reference evidence "
        "and strict temporal filtering misses it"
    ),
    "case_count": 27,
    "policies": {},
}


for policy in POLICY_ORDER:
    r = retrieval_overall[policy]
    s = semantic_by_policy[policy]

    summary["policies"][policy] = {
        "retrieval": {
            "hit5": r["hit5"],
            "recall5": r["recall5"],
            "stale_slots": r["stale_slots"],
            "cases_with_out_of_slice":
                r["cases_with_out_of_slice"],
            "out_of_slice_case_rate":
                r["out_of_slice_case_rate"],
        },
        "semantic": s,
    }


OUT_JSON.write_text(
    json.dumps(
        summary,
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf-8",
)


lines = []

lines.append(
    "# Final consistency-policy comparison"
)
lines.append("")
lines.append(
    "## Scope"
)
lines.append("")
lines.append(
    "This analysis combines retrieval metrics and "
    "semantic evaluation for the same 27 selected "
    "HaluMem `Memory Conflict` error cases."
)
lines.append("")
lines.append(
    "The subset is intentionally biased toward cases "
    "where flat BM25 retrieves benchmark reference "
    "evidence and strict temporal filtering misses it. "
    "Therefore these numbers must not be interpreted "
    "as benchmark-wide accuracy."
)
lines.append("")
lines.append(
    "Semantic judgments were produced by "
    "`perplexity/pplx-decider-v1.3:free` after "
    "representative validation against Jev."
)
lines.append("")

lines.append(
    "## Combined results"
)
lines.append("")

lines.append(
    "| Policy | Hit@5 | Recall@5 | "
    "Out-of-slice cases | Ref evidence | "
    "Answer inferable | Relevant OOS | Harmful OOS | "
    "True conflict | Temporal update |"
)

lines.append(
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"
)

for policy in POLICY_ORDER:
    r = summary["policies"][policy]["retrieval"]
    s = summary["policies"][policy]["semantic"]

    lines.append(
        f"| `{policy}` "
        f"| {pct(r['hit5'])} "
        f"| {pct(r['recall5'])} "
        f"| {r['cases_with_out_of_slice']}/27 "
        f"| {s['reference_evidence_present']}/27 "
        f"| {s['answer_inferable']}/27 "
        f"| {s['out_of_slice_relevant']}/27 "
        f"| {s['out_of_slice_harmful']}/27 "
        f"| {s['true_conflict']}/27 "
        f"| {s['temporal_update']}/27 |"
    )


lines.append("")
lines.append(
    "## Interpretation"
)
lines.append("")

lines.append(
    "- `flat_bm25` maximizes evidence recovery on this "
    "selected subset, but also exposes every case to "
    "out-of-slice information and includes harmful "
    "historical evidence."
)

lines.append(
    "- `strict_temporal` eliminates out-of-slice "
    "retrieval, but loses most benchmark reference "
    "evidence on the selected error cases."
)

lines.append(
    "- `query_aware` provides the strongest observed "
    "trade-off among the temporal-aware policies: it "
    "recovers substantially more evidence and enables "
    "more answers than strict filtering, while semantic "
    "evaluation marks relatively few cases as harmful."
)

lines.append(
    "- `transition_aware` is more restrictive in "
    "evidence recovery but does not achieve a lower "
    "harmful-out-of-slice count than `query_aware`."
)

lines.append(
    "- `before_aware` is the most conservative adaptive "
    "variant, but its evidence recovery is limited."
)

lines.append("")
lines.append(
    "These results support the hypothesis that temporal "
    "retrieval should depend on query type rather than "
    "apply one global filtering rule."
)

OUT_MD.write_text(
    "\n".join(lines) + "\n",
    encoding="utf-8",
)


print("Saved:", OUT_JSON)
print("Saved:", OUT_MD)

print("\nFINAL TABLE\n")

for line in lines:
    if line.startswith("|"):
        print(line)
