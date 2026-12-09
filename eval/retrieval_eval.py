"""Retrieval ablation (no LLM): recall@k for dense-only, BM25-only and hybrid (RRF).

Also prints the max dense cosine for every question (answerable and unanswerable), which is
used to calibrate the MIN_DENSE_SCORE refusal gate.

    python eval/retrieval_eval.py [--out eval/reports/retrieval_report.md]
"""

from __future__ import annotations

import argparse
import statistics

from common import EVAL_DIR, REPORTS_DIR, load_gold, load_questions

from app.config import get_settings
from app.index import HybridIndex, make_embedder
from app.ingest import load_corpus

KS = list(range(1, 9))
MODES = ("dense", "bm25", "hybrid")


def recall(ranked_keys: list[str], required: list[str], k: int) -> float:
    if not required:
        return 1.0
    top = set(ranked_keys[:k])
    return sum(1 for r in required if r in top) / len(required)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPORTS_DIR / "retrieval_report.md"))
    args = ap.parse_args()

    settings = get_settings()
    corpus = load_corpus(settings.policies_path)
    index = HybridIndex(corpus, make_embedder(settings))
    keys = [s.key for s in index.sections]

    sets = [
        ("official", load_questions(EVAL_DIR / "test_questions.csv"), load_gold(EVAL_DIR / "gold.yaml")),
        ("extra", load_questions(EVAL_DIR / "extra_questions.csv"), load_gold(EVAL_DIR / "extra_gold.yaml")),
    ]

    rows = []  # per question
    for set_name, questions, gold in sets:
        for q in questions:
            g = gold[q["id"]]
            text = q["question"]
            rankings = {
                "dense": [keys[i] for i in index.dense_ranking(text)],
                "bm25": [keys[i] for i in index.bm25_ranking(text)],
                "hybrid": [h.section.key for h in index.search(text, k=len(keys)).hits],
            }
            max_dense = float(index.dense_scores(text).max())
            rows.append(
                {
                    "set": set_name,
                    "id": q["id"],
                    "question": text,
                    "expected": g["expected"],
                    "required": g["required_citations"],
                    "rankings": rankings,
                    "max_dense": max_dense,
                    "recall": {m: {k: recall(rankings[m], g["required_citations"], k) for k in KS} for m in MODES},
                }
            )

    answerable = [r for r in rows if r["expected"] != "refuse"]
    refusals = [r for r in rows if r["expected"] == "refuse"]
    official_ans = [r for r in answerable if r["set"] == "official"]
    multi = [r for r in answerable if len(r["required"]) > 1]

    out = []
    out.append("# Retrieval report\n")
    out.append(f"Embedder: `{index.embedder.name}` · sections indexed: {len(keys)} · fusion: RRF (k=60)\n")
    out.append("Recall@k = share of a question's required sections found in the top k (averaged).\n")

    def table(title: str, subset: list[dict]) -> None:
        out.append(f"\n## {title} (n={len(subset)})\n")
        out.append("| mode | " + " | ".join(f"@{k}" for k in KS) + " |")
        out.append("|---|" + "---|" * len(KS))
        for m in MODES:
            vals = [statistics.mean(r["recall"][m][k] for r in subset) for k in KS]
            out.append(f"| {m} | " + " | ".join(f"{v:.2f}" for v in vals) + " |")

    table("Official answerable questions 1-12", official_ans)
    table("Multi-section questions (11, 12, x9, ...)", multi)
    table("All answerable questions (official + extra)", answerable)

    out.append("\n## Per-question: rank of each required section\n")
    out.append("| set | id | required section | dense rank | BM25 rank | hybrid rank |")
    out.append("|---|---|---|---|---|---|")
    for r in answerable:
        for req in r["required"]:
            ranks = []
            for m in MODES:
                lst = r["rankings"][m]
                ranks.append(str(lst.index(req) + 1) if req in lst else "-")
            out.append(f"| {r['set']} | {r['id']} | {req} | " + " | ".join(ranks) + " |")

    def k_full(r: dict) -> int | None:
        return next((k for k in KS if r["recall"]["hybrid"][k] == 1.0), None)

    needed = [k_full(r) for r in answerable]
    worst = None if None in needed else max(needed)
    out.append(
        f"\nSmallest k at which hybrid reaches recall 1.0 for **every** answerable question: "
        f"**{worst if worst is not None else '> 8'}**\n"
    )

    out.append("\n## Max dense cosine per question (refusal-gate calibration)\n")
    out.append("| set | id | expected | max cosine | top hybrid section | question |")
    out.append("|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: r["max_dense"]):
        out.append(
            f"| {r['set']} | {r['id']} | {r['expected']} | {r['max_dense']:.4f} | "
            f"{r['rankings']['hybrid'][0]} | {r['question']} |"
        )
    lo_ans = min(r["max_dense"] for r in answerable)
    hi_ref = max(r["max_dense"] for r in refusals)
    lo_ref = min(r["max_dense"] for r in refusals)
    out.append(
        f"\n- Lowest max-cosine among answerable questions: **{lo_ans:.4f}**"
        f"\n- Unanswerable questions range: **{lo_ref:.4f} - {hi_ref:.4f}**"
        f"\n- Current MIN_DENSE_SCORE: **{settings.min_dense_score}**\n"
    )

    text = "\n".join(out) + "\n"
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
