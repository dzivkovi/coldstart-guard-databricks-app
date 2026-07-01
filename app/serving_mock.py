"""Faithful mock of the Databricks serving endpoint's /invocations contract.

Spring Boot in the office does not call the inner Flask routes directly; it calls
a Databricks model serving endpoint at POST /serving-endpoints/<name>/invocations
with an MLflow request envelope. The pyfunc reads the inner `route` field to pick
a handler, and Databricks wraps the return value in a top-level `predictions` key.

This module reproduces that external contract so the FastAPI app is a drop-in for
the real endpoint: same request envelope, same `route` dispatch, same response
shape. The inner field contract comes from the (uncommitted) orchestrator script;
the envelope comes from Databricks serving docs:
https://docs.databricks.com/aws/en/machine-learning/model-serving/score-custom-model-endpoints

Nothing client-identifying is hardcoded: the endpoint path is configurable
(settings.serving_invocations_path) and dispatch keys off the route SUFFIX
(/chat, /feedback, /health/, /cache/stats), so the real route prefix lives only
in the office .env.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional
from uuid import uuid4

from fastapi import Body, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import settings


class InvocationsRequest(BaseModel):
    """MLflow serving request envelope. Databricks accepts several formats; the
    orchestrator consumes one record, so dataframe_records is the common one."""

    dataframe_records: Optional[list[dict[str, Any]]] = None
    dataframe_split: Optional[dict[str, Any]] = None
    inputs: Optional[Any] = None


# Swagger request examples (dropdown). These mirror the real inner contract; the
# `sim` field is mock-only (not part of the real endpoint) and forces an outcome.
INVOCATIONS_EXAMPLES = {
    "chat": {
        "summary": "Chat (warm success)",
        "value": {
            "dataframe_records": [
                {
                    "route": "/agent/chat",
                    "query": "How do I reset my card PIN?",
                    "user_email": "user@example.com",
                    "conversation_id": "abc-123",
                }
            ]
        },
    },
    "chat_cold_start": {
        "summary": "Chat (cold start - raw endpoint behaviour)",
        "description": (
            "Simulates the scale-to-zero cold start as the RAW endpoint shows it: a "
            f"{settings.serving_cold_fail_status} with no friendly message. This is what "
            "Spring Boot mishandles today; the facade is what turns it into a polite hold."
        ),
        "value": {
            "dataframe_records": [
                {"route": "/agent/chat", "query": "Hello", "sim": "cold"}
            ]
        },
    },
    "chat_slow": {
        "summary": "Chat (slow success - woke in time)",
        "value": {
            "dataframe_records": [
                {"route": "/agent/chat", "query": "Hello", "sim": "slow"}
            ]
        },
    },
    "feedback": {
        "summary": "Feedback (thumbs up)",
        "value": {
            "dataframe_records": [
                {
                    "route": "/agent/feedback",
                    "thumb_up": "true",
                    "feedback_text": "Helpful",
                    "conversation_turn_id": "abc-123",
                }
            ]
        },
    },
    "cache_stats": {
        "summary": "Cache stats",
        "value": {"dataframe_records": [{"route": "/agent/cache/stats"}]},
    },
}


def _extract_record(req: InvocationsRequest) -> dict[str, Any]:
    """Pull the single inner record out of whichever MLflow envelope was sent."""

    if req.dataframe_records:
        return dict(req.dataframe_records[0])
    if req.dataframe_split:
        columns = req.dataframe_split.get("columns", [])
        rows = req.dataframe_split.get("data", [])
        if columns and rows:
            return dict(zip(columns, rows[0]))
        return {}
    if isinstance(req.inputs, dict):
        return dict(req.inputs)
    if isinstance(req.inputs, list) and req.inputs and isinstance(req.inputs[0], dict):
        return dict(req.inputs[0])
    return {}


def _wrap(model_output: Any, status_code: int = 200) -> JSONResponse:
    """Apply Databricks' outer envelope: {"predictions": <model output>}."""

    return JSONResponse(status_code=status_code, content={"predictions": model_output})


def _prompt_text(record: dict[str, Any]) -> Optional[str]:
    """Honour both the current `query` field and the legacy `messages[]` contract."""

    if record.get("query"):
        return str(record["query"])
    messages = record.get("messages")
    if isinstance(messages, list):
        for message in reversed(messages):
            if isinstance(message, dict) and message.get("role") == "user":
                return message.get("content")
    return None


async def _handle_chat(record: dict[str, Any]) -> JSONResponse:
    sim = (record.get("sim") or "ok").lower()

    if sim == "cold":
        # Raw cold start: the real endpoint does NOT emit a friendly message; it
        # fails. Reproduce that so callers can test their hold logic against reality.
        return _wrap(
            {"error": "Endpoint is warming up (scaled to zero).", "status": settings.serving_cold_fail_status},
            status_code=settings.serving_cold_fail_status,
        )

    if sim == "slow":
        await asyncio.sleep(settings.serving_slow_seconds)

    prompt = _prompt_text(record)
    if not prompt:
        return _wrap({"error": "Missing 'query' or 'messages' in request", "status": 400}, status_code=400)

    turn_id = str(uuid4())
    conversation_id = record.get("conversation_id") or str(uuid4())
    return _wrap(
        {
            "predictions": [
                {
                    "answer": f"Mock answer to: {prompt}",
                    "citations": [{"topic_title": "Mock source", "topic_source": "mock://source/1"}],
                    "image_paths": [],
                }
            ],
            "conversation_turn_id": turn_id,
            "conversation_id": conversation_id,
            "query_id": turn_id,
            "conversation_response_id": turn_id,
        }
    )


def _handle_feedback(record: dict[str, Any]) -> JSONResponse:
    return _wrap({"status": "Successfully recorded feedback", "code": 200})


def _handle_health(route: str) -> JSONResponse:
    turn_id = route.rsplit("/", 1)[-1] if "/health/" in route else ""
    return _wrap({"turn_id": turn_id, "status": "completed", "code": 200})


def _handle_cache_stats() -> JSONResponse:
    return _wrap(
        {
            "cache_hits": 0,
            "cache_misses": 0,
            "hit_rate_percent": 0.0,
            "cache_size": 0,
            "cache_max_size": 1000,
            "cache_ttl_seconds": 300,
            "active_background_threads": 0,
            "thread_pool_max_workers": 5,
            "connection_pool_size": 1,
            "connection_pool_max": 5,
            "connection_type": "mock (no backend)",
            "schema": "mock_schema",
        }
    )


async def handle_invocations(
    request: InvocationsRequest = Body(openapi_examples=INVOCATIONS_EXAMPLES),
) -> Response:
    """Mimic the Databricks serving endpoint: dispatch on the inner `route` suffix."""

    record = _extract_record(request)
    route = str(record.get("route") or "/agent/chat")

    if "/feedback" in route:
        return _handle_feedback(record)
    if "/health/" in route:
        return _handle_health(route)
    if "/cache/stats" in route:
        return _handle_cache_stats()
    if route.endswith("/chat") or "/chat" in route:
        return await _handle_chat(record)

    return _wrap({"error": "Invalid Route", "status": 404}, status_code=404)
