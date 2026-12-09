"""End-to-end evaluation against the LIVE service over HTTP.

    python eval/run_eval.py --base-url http://localhost:8000 \
        --questions eval/test_questions.csv --gold eval/gold.yaml --out eval/results.csv \
        [--repeats 3] [--sleep 15] [--overrides eval/overrides.yaml]

For every response it checks the contract (status, exact keys, echoed question, citation
invariants, numeric section, every quote verified against policies/<doc_id>.md), auto-grades
against the gold file, writes factual notes for non-correct rows (using /ask/debug to tell a
retrieval failure from a generation failure), then applies the manual review in overrides.yaml.

results.csv is written from run 1; --repeats N > 1 adds a consistency report to the summary.
Raw responses go to eval/reports/raw_<out>.jsonl. After editing overrides.yaml, rebuild the CSV
and summary from them without calling the service (no LLM calls):

    python eval/run_eval.py --from-raw --out eval/results.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

import httpx
import yaml

from common import EVAL_DIR, REPORTS_DIR, ROOT, load_gold, load_questions

from app.citations import normalise, verify_quote
from app.ingest import load_corpus

CSV_COLUMNS = ["id", "question", "answered", "answer", "citations", "outcome", "notes"]
CONTRACT_KEYS = {"question", "answered", "answer", "citations"}
POLICIES = ROOT / "policies"
CORPUS = load_corpus(POLICIES)


# --------------------------------------------------------------------------- HTTP
def post(client: httpx.Client, path: str, question: str, max_attempts: int = 4) -> tuple[int, dict, float, int]:
    """POST with retry on rate-limit 500s, so the eval itself doesn't create failures.
    Returns (status, body, latency_s of the final attempt, attempts)."""
    for attempt in range(1, max_attempts + 1):
        t0 = time.perf_counter()
        r = client.post(path, json={"question": question})
        latency = time.perf_counter() - t0
        try:
            body = r.json()
        except ValueError:
            body = {"_raw": r.text}
        rate_limited = r.status_code == 500 and "rate-limited" in str(body.get("error", ""))
        if rate_limited and attempt < max_attempts:
            wait = 20 * attempt
            print(f"    rate-limited; waiting {wait}s and retrying", flush=True)
            time.sleep(wait)
            continue
        return r.status_code, body, latency, attempt
    raise AssertionError("unreachable")


# --------------------------------------------------------------------------- contract checks
def contract_violations(question: str, status: int, body: dict) -> tuple[list[str], int, int]:
    """Returns (violations, quotes_checked, quotes_verified)."""
    v: list[str] = []
    checked = verified = 0
    if status != 200:
        return [f"HTTP {status}: {body}"], 0, 0
    if set(body) != CONTRACT_KEYS:
        v.append(f"keys {sorted(body)} != {sorted(CONTRACT_KEYS)}")
    if body.get("question") != question:
        v.append("question not echoed exactly")
    answered, cites = body.get("answered"), body.get("citations")
    if not isinstance(answered, bool):
        v.append("answered is not a boolean")
    if not isinstance(body.get("answer"), str) or not body.get("answer"):
        v.append("answer is not a non-empty string")
    if not isinstance(cites, list):
        return v + ["citations is not a list"], 0, 0
    if answered is True and len(cites) < 1:
        v.append("answered=true with no citations")
    if answered is False and cites != []:
        v.append("answered=false with non-empty citations")
    for c in cites:
        if not isinstance(c, dict) or set(c) != {"doc_id", "section", "quote"}:
            v.append(f"bad citation shape {c}")
            continue
        if not (isinstance(c["section"], str) and c["section"].isdigit()):
            v.append(f"section {c['section']!r} is not a numeric string")
        path = POLICIES / f"{c['doc_id']}.md"
        if not path.is_file():
            v.append(f"unknown doc_id {c['doc_id']}")
            continue
        checked += 1
        if verify_quote(c["quote"], path.read_text(encoding="utf-8")):
            verified += 1
        else:
            v.append(f"quote does not verify in {c['doc_id']}: {c['quote'][:60]}")
        section = CORPUS.section(c["doc_id"], c["section"])
        if section is None or normalise(c["quote"]) not in normalise(section.body_raw):
            v.append(f"quote not inside cited section {c['doc_id']}#{c['section']}")
    return v, checked, verified


# --------------------------------------------------------------------------- grading
def cited_sections(body: dict) -> list[str]:
    out: list[str] = []
    for c in body.get("citations") or []:
        key = f"{c.get('doc_id')}#{c.get('section')}"
        if key not in out:
            out.append(key)
    return out


def grade(gold: dict, body: dict) -> tuple[str, dict]:
    """Auto-grade one response. Returns (outcome, facts used for notes)."""
    expected = gold["expected"]
    answered = bool(body.get("answered"))
    if expected == "refuse":
        return ("missed_refusal" if answered else "correct_refusal"), {}
    if not answered:
        return "wrong_refusal", {}
    answer = body.get("answer", "")
    cited = cited_sections(body)
    required = gold.get("required_citations") or []
    missing_cites = [r for r in required if r not in cited]
    missing_facts = [p for p in gold.get("must_include") or [] if not re.search(p, answer, re.IGNORECASE)]
    facts = {"missing_cites": missing_cites, "missing_facts": missing_facts, "cited": cited}
    if not missing_cites and not missing_facts:
        return "correct", facts
    req_docs = {r.split("#")[0] for r in required}
    some_doc = any(c.split("#")[0] in req_docs for c in cited)
    some_fact = len(missing_facts) < len(gold.get("must_include") or [])
    if some_doc or some_fact:
        return "partially_correct", facts
    return "incorrect", facts


def auto_note(client: httpx.Client, gold: dict, question: str, outcome: str, facts: dict, body: dict) -> str:
    if outcome in ("correct", "correct_refusal"):
        return ""
    parts: list[str] = []
    debug: dict = {}
    _, debug, _, _ = post(client, "/ask/debug", question)
    retrieved = [h["section"] for h in debug.get("retrieval", [])]
    gate = debug.get("gate", {})

    if outcome == "missed_refusal":
        parts.append(
            f"answered although the documents do not cover this; cited {';'.join(cited_sections(body)) or '-'}"
        )
    elif outcome == "wrong_refusal":
        if gate and not gate.get("passed", True):
            parts.append(f"refused by the retrieval gate (max cosine {gate.get('max_dense')} < {gate.get('threshold')})")
        else:
            parts.append("LLM judged the context insufficient")
        for r in gold.get("required_citations") or []:
            parts.append(f"{r} {'retrieved (rank ' + str(retrieved.index(r) + 1) + ')' if r in retrieved else 'NOT retrieved'}")
    else:
        for r in facts.get("missing_cites", []):
            if r in retrieved:
                parts.append(f"missing citation {r} (retrieved at rank {retrieved.index(r) + 1} -> generation failure)")
            else:
                parts.append(f"missing citation {r} (not in top-{len(retrieved)} -> retrieval failure)")
        for p in facts.get("missing_facts", []):
            parts.append(f"missing fact /{p}/")
    parts.append(f"top-{len(retrieved)}: [{', '.join(retrieved)}]")
    return "; ".join(parts)


# --------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--questions", default=str(EVAL_DIR / "test_questions.csv"))
    ap.add_argument("--gold", default=str(EVAL_DIR / "gold.yaml"))
    ap.add_argument("--out", default=str(EVAL_DIR / "results.csv"))
    ap.add_argument("--overrides", default=str(EVAL_DIR / "overrides.yaml"))
    ap.add_argument("--summary", default=None, help="default: eval/reports/eval_summary[_<suffix>].md")
    ap.add_argument("--raw", default=None, help="default: eval/reports/raw_<out-stem>.jsonl")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--sleep", type=float, default=2.0, help="seconds between calls (Groq free tier)")
    ap.add_argument("--from-raw", action="store_true",
                    help="rebuild results/summary from the raw jsonl + overrides.yaml (no HTTP calls)")
    args = ap.parse_args()

    out = Path(args.out)
    suffix = out.stem.removeprefix("results")
    summary_path = Path(args.summary) if args.summary else REPORTS_DIR / f"eval_summary{suffix}.md"
    raw_path = Path(args.raw) if args.raw else REPORTS_DIR / f"raw_{out.stem}.jsonl"
    questions = load_questions(Path(args.questions))
    gold = load_gold(Path(args.gold))
    missing = [q["id"] for q in questions if q["id"] not in gold]
    if missing:
        sys.exit(f"No gold entry for {missing}")

    runs: list[list[dict]] = []
    if args.from_raw:
        by_run: dict[int, list[dict]] = {}
        for line in raw_path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            by_run.setdefault(row["run"], []).append(row)
        runs = [by_run[k] for k in sorted(by_run)]
        args.repeats = len(runs)
        print(f"Rebuilding from {raw_path} ({len(runs)} run(s)); no service calls.")
    else:
        client = httpx.Client(base_url=args.base_url, timeout=70)
        try:
            h = client.get("/health")
            assert h.status_code == 200 and h.json() == {"status": "ok"}, h.text
        except Exception as e:  # noqa: BLE001
            sys.exit(f"Service not healthy at {args.base_url}: {e}")

    for rep in (range(1, args.repeats + 1) if not args.from_raw else []):
        rows = []
        for q in questions:
            qid, text, g = q["id"], q["question"], gold[q["id"]]
            status, body, latency, attempts = post(client, "/ask", text)
            violations, checked, verified = contract_violations(text, status, body)
            if status == 200:
                outcome, facts = grade(g, body)
            else:
                outcome, facts = ("wrong_refusal" if g["expected"] != "refuse" else "correct_refusal"), {}
            row = {
                "run": rep, "id": qid, "question": text, "status": status, "body": body,
                "latency_s": latency, "attempts": attempts, "violations": violations,
                "quotes_checked": checked, "quotes_verified": verified,
                "outcome": outcome, "facts": facts,
            }
            if rep == 1:  # notes only for the reported run (costs an extra /ask/debug call)
                time.sleep(args.sleep)
                row["notes"] = (
                    f"HTTP {status} error: {body}" if status != 200
                    else auto_note(client, g, text, outcome, facts, body)
                )
            rows.append(row)
            flag = " CONTRACT VIOLATION: " + "; ".join(violations) if violations else ""
            print(f"[run {rep}] {qid:>4} {outcome:<18} {latency * 1000:6.0f} ms{flag}", flush=True)
            time.sleep(args.sleep)
        runs.append(rows)

    if not args.from_raw:
        with open(raw_path, "w", encoding="utf-8", newline="\n") as f:
            for rows in runs:
                for row in rows:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")

    # ---------------- manual review overrides
    overrides: dict[str, dict] = {}
    ov_path = Path(args.overrides)
    if ov_path.is_file():
        for o in yaml.safe_load(ov_path.read_text(encoding="utf-8")) or []:
            overrides[str(o["id"])] = o
    final = runs[0]
    for row in final:
        o = overrides.get(row["id"])
        if not o:
            continue
        row["auto_outcome"] = row["outcome"]
        row["outcome"] = o["outcome"]
        note = f"(manual review: {o['reason']})"
        row["notes"] = f"{row['notes']} {note}".strip() if row["notes"] else note

    # ---------------- results.csv (contract columns, in order)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, lineterminator="\n")
        w.writeheader()
        for row in final:
            body = row["body"]
            w.writerow({
                "id": row["id"],
                "question": row["question"],
                "answered": "true" if body.get("answered") else "false",
                "answer": body.get("answer", body.get("error", "")),
                "citations": ";".join(cited_sections(body)),
                "outcome": row["outcome"],
                "notes": row.get("notes", ""),
            })

    # ---------------- summary
    all_rows = [r for rows in runs for r in rows]
    lat = sorted(r["latency_s"] * 1000 for r in all_rows)
    p95 = lat[min(len(lat) - 1, int(round(0.95 * (len(lat) - 1))))]
    violations = [(r["run"], r["id"], v) for r in all_rows for v in r["violations"]]
    checked = sum(r["quotes_checked"] for r in all_rows)
    verified = sum(r["quotes_verified"] for r in all_rows)
    counts = Counter(r["outcome"] for r in final)
    n_answer = sum(1 for q in questions if gold[q["id"]]["expected"] != "refuse")
    n_refuse = len(questions) - n_answer
    failures = len(final) - counts["correct"] - counts["correct_refusal"]

    md = [f"# Evaluation summary: `{out.name}`\n"]
    md.append(f"- Questions: {len(questions)} ({n_answer} answerable, {n_refuse} should be refused)")
    md.append(f"- Runs: {args.repeats} (results file = run 1, after manual review)")
    md.append(f"- Service: {args.base_url}\n")
    md.append("## Outcomes (run 1, after manual review)\n")
    md.append(f"- Correct answers: **{counts['correct']} / {n_answer}**")
    md.append(f"- Correct refusals: **{counts['correct_refusal']} / {n_refuse}**")
    md.append(
        f"- Failures: **{failures}** (partially_correct: {counts['partially_correct']}, incorrect: "
        f"{counts['incorrect']}, wrong_refusal: {counts['wrong_refusal']}, missed_refusal: {counts['missed_refusal']})"
    )
    overridden = [r for r in final if "auto_outcome" in r]
    if overridden:
        md.append("\nManual overrides: " + ", ".join(f"{r['id']} ({r['auto_outcome']} → {r['outcome']})" for r in overridden))
    md.append("\n## Contract and citations (all runs)\n")
    md.append(f"- Requests: {len(all_rows)}; contract violations: **{len(violations)}**")
    md.append(f"- Citation quotes verified against source files: **{verified} / {checked}** "
              f"({(100 * verified / checked) if checked else 100:.1f}%)")
    md.append(f"- Latency (client-side, ms): mean {statistics.mean(lat):.0f}, p50 {statistics.median(lat):.0f}, "
              f"p95 {p95:.0f}, max {lat[-1]:.0f}")
    retried = sum(1 for r in all_rows if r["attempts"] > 1)
    md.append(f"- Requests that needed a client retry after a rate-limit 500: {retried}")
    for run, qid, v in violations:
        md.append(f"  - run {run} q{qid}: {v}")
    if args.repeats > 1:
        md.append("\n## Consistency across runs (auto-graded, before manual review)\n")
        md.append("| id | " + " | ".join(f"run {i + 1}" for i in range(args.repeats)) + " | stable |")
        md.append("|---|" + "---|" * (args.repeats + 1))
        stable = 0
        for i, q in enumerate(questions):
            outs = [runs[k][i].get("auto_outcome", runs[k][i]["outcome"]) for k in range(args.repeats)]
            same = len(set(outs)) == 1
            stable += same
            md.append(f"| {q['id']} | " + " | ".join(outs) + f" | {'yes' if same else '**no**'} |")
        md.append(f"\nStable outcome on **{stable} / {len(questions)}** questions across {args.repeats} runs.")
    md.append("\n## Per-question (run 1)\n")
    md.append("| id | outcome | citations | latency ms | notes |")
    md.append("|---|---|---|---|---|")
    for r in final:
        md.append(f"| {r['id']} | {r['outcome']} | {';'.join(cited_sections(r['body']))} | "
                  f"{r['latency_s'] * 1000:.0f} | {(r.get('notes') or '').replace('|', '/')} |")
    md.append("\n## Review sheet (run 1): answer vs reference, with the cited quotes\n")
    for r in final:
        g = gold[r["id"]]
        body = r["body"]
        md.append(f"### {r['id']}. {r['question']}\n")
        md.append(f"- **Outcome:** {r['outcome']}" + (f" (auto: {r['auto_outcome']})" if "auto_outcome" in r else ""))
        md.append(f"- **Answer:** {body.get('answer', body.get('error', ''))}")
        md.append(f"- **Reference ({g['expected']}):** {g['reference_answer']}")
        for c in body.get("citations") or []:
            md.append(f"  - `{c['doc_id']}#{c['section']}`: \"{c['quote']}\"")
        if r.get("notes"):
            md.append(f"- **Notes:** {r['notes']}")
        md.append("")
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(md[:12]))
    print(f"\nWrote {out}, {summary_path}, {raw_path}")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
