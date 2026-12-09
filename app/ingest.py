"""Parse the policy Markdown files into Documents → Sections → EvidenceUnits.

An EvidenceUnit is the smallest citable piece of a section (one bullet, or one sentence of a
paragraph). Its text is copied verbatim from the source file, so it can be used as a citation
quote without any risk of paraphrase.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

SECTION_RE = re.compile(r"^##\s+(\d+)\.\s+(.+?)\s*$")
TITLE_RE = re.compile(r"^#\s+(.+?)\s*$")
POLICY_CODE_RE = re.compile(r"Policy\s+([A-Z]{2,}-\d+)")
BULLET_RE = re.compile(r"^\s*[-*]\s+(.*\S)\s*$")

# Split after . ! ? when followed by whitespace and a capital / "(" / bold marker.
# Fixed-width negative lookbehinds keep abbreviations like "e.g." and "i.e." intact.
# Emails ("it-support@kestrelnova.example)") and numbers ("NGN 5,000") never match because the
# dot is not followed by whitespace.
SENTENCE_SPLIT_RE = re.compile(
    r"(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\betc\.)(?<!\bvs\.)(?<!\bNo\.)(?<=[.!?])\s+(?=[A-Z(*])"
)


@dataclass(frozen=True)
class EvidenceUnit:
    id: str  # "{docnum}-{section}-{n}", e.g. "04-4-1"
    doc_id: str
    section: str
    text: str  # verbatim source text (markdown bold kept, bullet marker removed)


@dataclass
class Section:
    doc_id: str
    number: str
    title: str
    body_raw: str
    units: list[EvidenceUnit] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.doc_id}#{self.number}"


@dataclass
class Document:
    doc_id: str
    title: str
    policy_code: str
    path: Path
    raw_text: str
    sections: list[Section] = field(default_factory=list)

    @property
    def docnum(self) -> str:
        return self.doc_id.split("_", 1)[0]


@dataclass
class Corpus:
    documents: dict[str, Document]
    sections: list[Section]
    units: dict[str, EvidenceUnit]

    def section(self, doc_id: str, number: str) -> Section | None:
        for s in self.sections:
            if s.doc_id == doc_id and s.number == number:
                return s
        return None


def split_sentences(paragraph: str) -> list[str]:
    parts = SENTENCE_SPLIT_RE.split(paragraph.strip())
    return [p.strip() for p in parts if p.strip()]


def _units_for_section(doc: Document, number: str, body: str) -> list[EvidenceUnit]:
    texts: list[str] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            texts.extend(split_sentences(" ".join(paragraph)))
            paragraph.clear()

    for line in body.splitlines():
        if not line.strip():
            flush()
            continue
        m = BULLET_RE.match(line)
        if m:
            flush()
            texts.append(m.group(1))
        else:
            paragraph.append(line.strip())
    flush()

    return [
        EvidenceUnit(id=f"{doc.docnum}-{number}-{i}", doc_id=doc.doc_id, section=number, text=t)
        for i, t in enumerate(texts, start=1)
    ]


def parse_document(path: Path) -> Document:
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()

    title = ""
    policy_code = ""
    for line in lines:
        if not title and (m := TITLE_RE.match(line)):
            title = m.group(1)
        if not policy_code and (m := POLICY_CODE_RE.search(line)):
            policy_code = m.group(1)
        if title and policy_code:
            break

    doc = Document(
        doc_id=path.stem, title=title, policy_code=policy_code, path=path, raw_text=raw
    )

    # Everything before the first "## N." heading is the preamble (disclaimer, title, metadata)
    # and is not citable.
    current: tuple[str, str] | None = None
    body: list[str] = []

    def close() -> None:
        if current is None:
            return
        number, sec_title = current
        body_raw = "\n".join(body).strip("\n")
        section = Section(doc_id=doc.doc_id, number=number, title=sec_title, body_raw=body_raw)
        section.units = _units_for_section(doc, number, body_raw)
        doc.sections.append(section)

    for line in lines:
        m = SECTION_RE.match(line)
        if m:
            close()
            current = (m.group(1), m.group(2))
            body = []
        elif current is not None:
            body.append(line)
    close()
    return doc


def load_corpus(policies_dir: Path) -> Corpus:
    paths = sorted(policies_dir.glob("*.md"))
    if not paths:
        raise FileNotFoundError(f"No policy .md files found in {policies_dir}")
    documents: dict[str, Document] = {}
    sections: list[Section] = []
    units: dict[str, EvidenceUnit] = {}
    for path in paths:
        doc = parse_document(path)
        documents[doc.doc_id] = doc
        for s in doc.sections:
            sections.append(s)
            for u in s.units:
                if u.id in units:
                    raise ValueError(f"Duplicate evidence unit id {u.id}")
                units[u.id] = u
    return Corpus(documents=documents, sections=sections, units=units)


def strip_markdown(text: str) -> str:
    """Plain text for indexing: drop bold/italic markers and bullet dashes, keep line breaks."""
    out = []
    for line in text.splitlines():
        line = BULLET_RE.sub(r"\1", line)
        line = line.replace("**", "").replace("__", "").replace("`", "")
        out.append(line.strip())
    return "\n".join(l for l in out if l)
