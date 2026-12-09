# Development changelog (evidence-driven changes)

Each entry: what changed, why (the evidence), and the measured effect.

## 1. BM25 tokenizer: add Snowball stemming
- **Evidence:** first retrieval run (`eval/retrieval_eval.py`). Q11's second required section
  `05_expense_reimbursement_policy#3` ("Approvals") was hybrid rank **9** (BM25 rank 16): the
  question says "approve my claim", the section says "approval" / "claims". x8 ("password
  length") was missed by BM25 entirely ("Passwords").
- **Change:** stem tokens with Snowball (English) in `app/index.py::tokenize`.
- **Effect:** Q11 `05#3` hybrid rank 9 → **7**; x8 BM25 miss → rank 1. Hybrid recall@8 over all
  22 answerable questions 0.98 → **1.00**; smallest k with full hybrid recall: >8 → **7**.

## 2. TOP_K = 8, provisional MIN_DENSE_SCORE = 0.58
- **Evidence:** smallest k with hybrid recall 1.0 on every answerable question is 7 → +1 margin.
  Lowest max-cosine of an answerable question is 0.643 (x9); unanswerable questions span
  0.558–0.688, so the distributions overlap and the gate can only catch clearly off-topic ones.
- **Change:** `TOP_K=8`; `MIN_DENSE_SCORE=0.58` (≈0.06 below the lowest answerable score).
