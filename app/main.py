"""FastAPI app: GET /health, POST /ask (contract), POST /ask/debug (non-contract, debug only),
and a browser UI at GET / (non-contract, see app/ui.py).

Every error body is {"error": "<short message>"}: FastAPI's default {"detail": [...]} bodies are
replaced by custom handlers. A failure is never reported as 200 + answered:false.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.index import HybridIndex, make_embedder
from app.ingest import load_corpus
from app.llm import LLMError
from app.pipeline import Pipeline, build_llm
from app.schemas import AskRequest, AskResponse, DebugAskResponse, HealthResponse
from app.ui import router as ui_router

log = logging.getLogger("app")


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # The OpenAI SDK / httpx log request URLs only; keep them quiet anyway.
    for noisy in ("httpx", "httpcore", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def build_pipeline() -> Pipeline:
    settings = get_settings()
    corpus = load_corpus(settings.policies_path)
    index = HybridIndex(corpus, make_embedder(settings))
    return Pipeline(settings, corpus, index, build_llm(settings))


def _validation_message(exc: RequestValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "Invalid request"
    err = errors[0]
    etype = err.get("type", "")
    loc = [str(p) for p in err.get("loc", ()) if p != "body"]
    if etype == "json_invalid":
        return "Invalid JSON body"
    if etype == "missing":
        return f"'{loc[-1]}' is required" if loc else "Request body is required"
    if not loc:
        return "Request body must be a JSON object with a 'question' string"
    if etype.endswith("_type") or etype == "string_type":
        return f"'{loc[-1]}' must be a string"
    msg = str(err.get("msg", "Invalid value"))
    return msg.removeprefix("Value error, ")


def create_app(pipeline: Pipeline | None = None) -> FastAPI:
    """`pipeline` is injected by tests; otherwise it is built at startup (lifespan)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = get_settings()
        _configure_logging(settings.log_level)
        app.state.pipeline = pipeline or build_pipeline()
        p = app.state.pipeline
        log.info(
            "Ready: %d documents, %d sections, %d evidence units; model=%s; top_k=%d; gate=%.2f",
            len(p.corpus.documents), len(p.corpus.sections), len(p.corpus.units),
            getattr(p.llm, "model", "<not configured>"), p.settings.top_k, p.settings.min_dense_score,
        )
        yield

    app = FastAPI(
        title="Kestrel Nova Policy Q&A",
        version="1.0.0",
        lifespan=lifespan,
        description="Answers employee questions only from the policy documents, with verified citations.",
    )

    # ------------------------------------------------------------- error handlers
    @app.exception_handler(RequestValidationError)
    async def _on_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": _validation_message(exc)})

    @app.exception_handler(StarletteHTTPException)
    async def _on_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": str(exc.detail)})

    @app.exception_handler(LLMError)
    async def _on_llm(request: Request, exc: LLMError) -> JSONResponse:
        log.error("LLM failure on %s: %s: %s", request.url.path, type(exc).__name__, exc)
        return JSONResponse(status_code=500, content={"error": exc.public_message})

    @app.exception_handler(Exception)
    async def _on_any(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"error": "Internal server error"})

    # ------------------------------------------------------------- routes
    @app.get("/health", response_model=HealthResponse)
    def health() -> dict:
        return {"status": "ok"}

    # Sync handlers: FastAPI runs them in a worker thread, so a slow LLM call never blocks
    # the event loop (and /health stays responsive).
    @app.post("/ask", response_model=AskResponse)
    def ask(body: AskRequest, request: Request) -> JSONResponse:
        result = request.app.state.pipeline.ask(body.question)
        return JSONResponse(content=result.response.model_dump())

    @app.post("/ask/debug", response_model=DebugAskResponse, include_in_schema=True,
              summary="Debug only (not part of the contract)")
    def ask_debug(body: AskRequest, request: Request) -> JSONResponse:
        r = request.app.state.pipeline.ask(body.question)
        payload = DebugAskResponse(
            **r.response.model_dump(),
            retrieval=r.retrieval,
            gate=r.gate,
            evidence_ids_raw=r.evidence_ids_raw,
            dropped_ids=r.dropped_ids,
            latency_ms=r.latency_ms,
            model=r.model,
        )
        return JSONResponse(content=payload.model_dump())

    # Browser UI (not part of the contract): GET / and GET /ui/policies.
    app.include_router(ui_router)

    return app


app = create_app()
