# Write-up: Kestrel Nova Policy Q&A Assistant

Demo video (3 min): <https://youtu.be/cmL-9godyJE>

## Approach in brief

- **Ingestion.** Each policy is parsed into its numbered sections. Each section is split into **evidence units**, one bullet or one sentence copied verbatim from the file, with a stable ID such as `04-4-1`. A test checks that every unit is a literal substring of its source file.
- **Retrieval.** There is one chunk per section, with a contextual header ("Business Travel Policy (FIN-03) > 4. Accommodation"). Dense search (bge-small-en-v1.5 via fastembed, local) and Snowball-stemmed BM25 are fused with Reciprocal Rank Fusion, and the top 8 sections go to the LLM.
- **Generation.** The LLM is gpt-oss-120b on Groq, with temperature 0 and JSON mode. It sees the excerpts tagged with their IDs and returns `{answerable, answer, evidence_ids}`.
- **Citations.** The model **never writes a quote**. The server turns each evidence ID into a citation from the unit's source text and re-verifies every quote with the reviewers' normalisation before responding.
- **Refusal** fails closed, in three layers:
  1. a retrieval gate (best dense cosine < 0.58 → refuse without an LLM call);
  2. the LLM's own judgement ("a merely related topic does not count");
  3. grounding validation: IDs must come from the context shown; if there's no valid evidence after one corrective retry, the service refuses.
- **Errors.** Provider failures always return `500 {"error": …}`, never `200 + answered:false`. Retries happen only inside a 50 s budget.

## Results

All numbers are from real runs; the raw responses are in `eval/reports/raw_*.jsonl`.

| | Official 15 | Adversarial 14 |
|---|---|---|
| Correct answers | 12 / 12 | 10 / 10 |
| Correct refusals | 3 / 3 | 4 / 4 |
| Same outcome in all 3 runs | 15 / 15 | 14 / 14 |
| Contract violations | 0 / 45 requests | 0 / 42 requests |
| Citation quotes verified | 60 / 60 | 42 / 42 |
| Latency p95 | 1.83 s | 1.50 s |

Retrieval, with no LLM involved: hybrid search reaches recall 1.0 on all 22 answerable questions at k = 7. Dense alone needs k = 8, and BM25 alone never gets there within 8. I hand-reviewed all 29 rows; the review produced no overrides.

## Where it failed and why

The final run has no graded failures, but that isn't the whole story.

1. **The first end-to-end run (prompt v1) failed on 3 of 22 answerable questions.**
   - **Q10** (NGN 25,000 gift): partially correct. The answer said "declare it to Compliance" but never stated the NGN 15,000 limit that decides the question.
   - **x9** (NGN 60,000 client dinner): partially correct, and a **generation failure**. The per-person meal-limit section was retrieved at rank 1 but not used or cited.
   - **Q11**: graded partially correct, but the answer was right. The grader's regex `line manager` didn't match "line-manager’s". That was a **grader bug**, not a system failure.
2. **Retrieval missed a required section before stemming.** Q11's approvals section ranked 9th of 48 (outside the top 8) because BM25 couldn't match "approve" to "Approvals". With TOP_K = 8, that would have been a retrieval failure.
3. **Answers that passed but are thinner than the reference.** I flagged these during review:
   - x3 says "no overtime pay, TOIL instead" but drops the 1:1 rate and the 2-month expiry.
   - Q3 drops "registered medical practitioner".
   - Q10 opens with "No, you cannot keep it without first declaring it", where "Not automatically" would be more precise.

   The regex grader checks key facts, not completeness.
4. **Wording isn't fully deterministic at temperature 0.** Q12 sometimes drops "where possible", which I saw in a demo run. The graded outcome never changed across the 3 eval runs, but the exact text can vary.

## What changed during development, and the measured effect

Full log: `eval/CHANGELOG.md`.

| Change | Evidence | Effect |
|---|---|---|
| Snowball stemming in the BM25 tokenizer | Q11 `05#3` at hybrid rank 9; x8 missed by BM25 | Q11 `05#3` → rank 7; hybrid recall@8 0.98 → **1.00**; full recall from k = 7 |
| TOP_K = 8, gate = 0.58 | Full recall at k = 7 (+1 margin). Lowest answerable max-cosine 0.643; unanswerable 0.558–0.688 (ranges overlap) | Gate refuses the dog question and the prompt injection without an LLM call; no wrong refusals |
| Model → gpt-oss-120b | Groq no longer lists llama-3.3-70b-versatile | JSON mode works; `max_tokens` raised to 2000 because reasoning tokens count |
| Listen on IPv6 as well as IPv4 | On Windows, `localhost` → `::1` first; `Invoke-RestMethod` timed out against the IPv4-only server | The README's Windows commands work as written |
| Grader: `line[ -]manager` | Q11 false negative | Grader-only fix |
| Prompt v2 (state the deciding limit; keep qualifiers) | Q10, x9, Q12 | Official 10/12 → 12/12; extra 9/10 → 10/10 |
| Neutral arithmetic example in the prompt | The starting prompt used Q12's exact numbers (50% of NGN 300,000) | Removes test-answer leakage |

**Caveat:** prompt v2 was written after seeing the official baseline, so 12/12 is not a blind estimate. The new rules are general (they name no question, policy or number), and the adversarial set, which also improved, is the overfitting guard. A fresh held-out set is the honest next step.

## What I'd improve next

- **A larger gold set with an LLM-as-judge**, including completeness checks, so thin-but-correct answers like x3 get flagged automatically, and a held-out split.
- **Query decomposition** for multi-part questions: one retrieval per sub-question, which makes multi-document recall less dependent on TOP_K.
- **A cross-encoder reranker** over the top 8, then possibly a smaller k.
- **Response caching** for repeated questions, and **streaming**, mainly to stay under free-tier rate limits.
- **Observability:** the structured per-request logs already exist; next would be shipping them to a dashboard with latency, refusal-rate and gate-hit metrics.

## Known limitations

- The gate threshold and the prompt were tuned on the same 29 questions they're evaluated on.
- Partial-coverage judgement depends on the LLM.
- The sentence splitter is heuristic. It's tested on this corpus, and failures are dropped rather than shown.
- On Groq's free tier, 8,000 tokens per minute means about 3–5 questions a minute. Beyond that the service waits for `retry-after` inside its budget, and otherwise returns 500.
- English only; no conversation memory; no auth or rate limiting on the API.
- The index is rebuilt at start-up (a few seconds at this size). A persistent vector store would be needed at scale.
