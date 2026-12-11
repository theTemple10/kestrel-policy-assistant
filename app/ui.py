"""Browser UI. Not part of the API contract: /health and /ask are unchanged.

GET /            serves one static page (app/static/index.html, no build step, no new dependencies).
GET /ui/policies returns every policy section so the page can show each citation in its context.

The page asks questions through POST /ask/debug, which returns the contract fields plus the
retrieval scores and the gate decision, so it can explain why a question was refused.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

STATIC_DIR = Path(__file__).parent / "static"

router = APIRouter(include_in_schema=False)


@router.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


@router.get("/ui/policies")
def policies(request: Request) -> dict:
    corpus = request.app.state.pipeline.corpus
    return {
        "documents": [
            {
                "doc_id": doc.doc_id,
                "title": doc.title,
                "policy_code": doc.policy_code,
                "sections": [
                    {"number": s.number, "title": s.title, "body": s.body_raw}
                    for s in doc.sections
                ],
            }
            for doc in sorted(corpus.documents.values(), key=lambda d: d.doc_id)
        ]
    }
