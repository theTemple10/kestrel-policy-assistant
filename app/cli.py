"""Ask questions from the command line, without the HTTP server (handy for development).

    python -m app.cli "How much paternity leave do I get?"
    python -m app.cli --csv eval/test_questions.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys

from app.config import get_settings
from app.index import HybridIndex, make_embedder
from app.ingest import load_corpus
from app.llm import LLMError
from app.pipeline import Pipeline, build_llm


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser()
    ap.add_argument("questions", nargs="*")
    ap.add_argument("--csv", help="CSV with id,question columns")
    ap.add_argument("--debug", action="store_true", help="also print retrieval/gate details")
    args = ap.parse_args()

    settings = get_settings()
    logging.basicConfig(level=logging.WARNING)
    corpus = load_corpus(settings.policies_path)
    pipeline = Pipeline(settings, corpus, HybridIndex(corpus, make_embedder(settings)), build_llm(settings))

    questions = [(str(i + 1), q) for i, q in enumerate(args.questions)]
    if args.csv:
        with open(args.csv, encoding="utf-8", newline="") as f:
            questions += [(r["id"], r["question"]) for r in csv.DictReader(f)]

    for qid, q in questions:
        try:
            res = pipeline.ask(q)
        except LLMError as e:
            print(f"--- {qid}: ERROR {e.public_message} ({e})")
            continue
        print(f"--- {qid}: {q}")
        print(json.dumps(res.response.model_dump(), indent=2, ensure_ascii=False))
        if args.debug:
            print(json.dumps({"gate": res.gate, "evidence_ids_raw": res.evidence_ids_raw,
                              "dropped_ids": res.dropped_ids, "latency_ms": res.latency_ms}, indent=2))


if __name__ == "__main__":
    main()
