"""
Production AI Agent — Part 6 Final Project
"""
import json
import logging
import signal
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth import verify_api_key
from app.config import settings
from app.cost_guard import check_budget, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import redis_healthy
from utils.mock_llm import ask as llm_ask


class JsonFormatter(logging.Formatter):
    """Định dạng mọi dòng log của app thành 1 JSON object hợp lệ."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "environment": settings.environment,
        }
        for extra_key in ("event", "path", "method", "status", "ms", "cost_usd"):
            if hasattr(record, extra_key):
                payload[extra_key] = getattr(record, extra_key)
        return json.dumps(payload, ensure_ascii=False)


def _setup_logger() -> logging.Logger:
    app_logger = logging.getLogger("production_agent")
    app_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    app_logger.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    app_logger.addHandler(handler)
    app_logger.propagate = False
    return app_logger


logger = _setup_logger()
START_TIME = time.time()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Agent starting up", extra={"event": "startup"})
    yield
    logger.info("Agent shutting down gracefully", extra={"event": "shutdown"})


app = FastAPI(title="Production AI Agent", version="1.0.0", lifespan=lifespan)

_prev_sigterm = signal.getsignal(signal.SIGTERM)


def _handle_sigterm(signum, frame):
    logger.info("Received SIGTERM — initiating graceful shutdown", extra={"event": "sigterm"})
    if callable(_prev_sigterm):
        _prev_sigterm(signum, frame)


try:
    signal.signal(signal.SIGTERM, _handle_sigterm)
except (ValueError, OSError):
    pass


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = Field(default="anonymous")


@app.get("/health")
def health():
    """Liveness probe: luôn trả 200 khi process còn chạy."""
    return {
        "status": "ok",
        "environment": settings.environment,
        "uptime_seconds": round(time.time() - START_TIME, 2),
    }


@app.get("/ready")
def ready():
    """Readiness probe: trả 200 khi Redis kết nối được, 503 khi mất kết nối."""
    if not redis_healthy():
        logger.warning("Readiness check failed: Redis unreachable", extra={"event": "ready_failed", "status": 503})
        raise HTTPException(status_code=503, detail="Redis is not ready")
    return {"status": "ready", "redis": "connected"}


@app.post("/ask")
def ask(
    body: AskRequest,
    request: Request,
    api_key: str = Depends(verify_api_key),
):
    started = time.time()
    check_rate_limit(api_key)
    check_budget()

    answer = llm_ask(body.question)
    input_tokens = max(1, len(body.question.split()) * 2)
    output_tokens = max(1, len(answer.split()) * 2)
    cost = record_cost(input_tokens, output_tokens)

    elapsed_ms = round((time.time() - started) * 1000.0, 2)
    logger.info(
        "Processed /ask request",
        extra={
            "event": "ask",
            "path": str(request.url.path),
            "method": request.method,
            "status": 200,
            "ms": elapsed_ms,
            "cost_usd": round(cost, 8),
        },
    )
    return {
        "question": body.question,
        "answer": answer,
        "user_id": body.user_id,
        "cost_usd": round(cost, 8),
    }
