"""Citations are built by the server from evidence units, never typed by the LLM.

The LLM only returns evidence IDs. Each citation quote is the verbatim text of that unit, and
every quote is checked against its source file with the same normalisation the reviewers use
before it is returned.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable

from app.ingest import Corpus
from app.schemas import Citation

log = logging.getLogger(__name__)

MAX_CITATIONS = 6

_BULLET_PREFIX_RE = re.compile(r"^\s*[-*]\s+", re.MULTILINE)
_WS_RE = re.compile(r"\s+")


def normalise(s: str) -> str:
    """Mirror the reviewers' check: ignore Markdown symbols (**, #, -, >) and extra spaces."""
    s = _BULLET_PREFIX_RE.sub("", s)
    for token in ("**", "__", "#", ">", "`"):
        s = s.replace(token, "")
    return _WS_RE.sub(" ", s).strip()


def verify_quote(quote: str, raw_doc: str) -> bool:
    q = normalise(quote)
    return bool(q) and q in normalise(raw_doc)


def build_citations(
    evidence_ids: Iterable[str], corpus: Corpus, max_citations: int = MAX_CITATIONS
) -> tuple[list[Citation], list[str]]:
    """Map evidence IDs to verified citations.

    Returns (citations, dropped_ids). Keeps the LLM's order, dedupes, caps the list, and drops
    unknown (hallucinated) IDs and any quote that fails verification.
    """
    citations: list[Citation] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for raw_id in evidence_ids:
        eid = str(raw_id).strip().strip("[]").strip()
        if eid in seen:
            continue
        seen.add(eid)
        unit = corpus.units.get(eid)
        if unit is None:
            log.warning("Dropping unknown evidence id %r (hallucinated)", raw_id)
            dropped.append(str(raw_id))
            continue
        doc = corpus.documents[unit.doc_id]
        if not verify_quote(unit.text, doc.raw_text):  # should be impossible
            log.error("Evidence unit %s failed quote verification; dropping", eid)
            dropped.append(eid)
            continue
        if len(citations) < max_citations:
            citations.append(Citation(doc_id=unit.doc_id, section=unit.section, quote=unit.text))
    return citations, dropped
