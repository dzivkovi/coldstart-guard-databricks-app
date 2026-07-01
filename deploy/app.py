"""Self-contained FastAPI mock of the office Databricks serving endpoint.

A plain web app (NOT an MLflow model, NOT off Databricks) that reproduces the
/invocations contract Spring Boot calls, with a friendly Swagger UI at /docs.
Single file on purpose: easy to drop into a Databricks App and easy to read.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional
from uuid import uuid4

from fastapi import Body, FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

app = FastAPI(
    title="coldstart-guard-mock",
    version="1.0.0",
    description=(
        "Mock of the Databricks serving endpoint behind the office Spring Boot app. "
        "Same /invocations signature, friendly Swagger, served as a plain web app "
        "on Databricks Apps - not as an MLflow model."
    ),
)

COLD_FAIL_STATUS = 503
SLOW_SECONDS = 5.0


class InvocationsRequest(BaseModel):
    dataframe_records: Optional[list[dict[str, Any]]] = None
    dataframe_split: Optional[dict[str, Any]] = None
    inputs: Optional[Any] = None


EXAMPLES = {
    "chat": {
        "summary": "Chat (warm success)",
        "value": {"dataframe_records": [
            {"route": "/agent/chat", "query": "How do I reset my card PIN?",
             "user_email": "user@example.com", "conversation_id": "abc-123"}]},
    },
    "chat_cold": {
        "summary": "Chat (cold start - raw 503, what Spring Boot mishandles today)",
        "value": {"dataframe_records": [{"route": "/agent/chat", "query": "Hello", "sim": "cold"}]},
    },
    "chat_slow": {
        "summary": "Chat (slow success - woke in time)",
        "value": {"dataframe_records": [{"route": "/agent/chat", "query": "Hello", "sim": "slow"}]},
    },
    "feedback": {
        "summary": "Feedback (thumbs up)",
        "value": {"dataframe_records": [
            {"route": "/agent/feedback", "thumb_up": "true", "feedback_text": "Helpful",
             "conversation_turn_id": "abc-123"}]},
    },
    "cache_stats": {"summary": "Cache stats", "value": {"dataframe_records": [{"route": "/agent/cache/stats"}]}},
}


def _record(req: InvocationsRequest) -> dict[str, Any]:
    if req.dataframe_records:
        return dict(req.dataframe_records[0])
    if req.dataframe_split:
        cols = req.dataframe_split.get("columns", [])
        rows = req.dataframe_split.get("data", [])
        if cols and rows:
            return dict(zip(cols, rows[0]))
    if isinstance(req.inputs, dict):
        return dict(req.inputs)
    return {}


def _wrap(output: Any, status_code: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"predictions": output})


def _prompt(record: dict[str, Any]) -> Optional[str]:
    if record.get("query"):
        return str(record["query"])
    messages = record.get("messages")
    if isinstance(messages, list):
        for m in reversed(messages):
            if isinstance(m, dict) and m.get("role") == "user":
                return m.get("content")
    return None


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/serving-endpoints/mock-agent-endpoint/invocations",
    tags=["Serving endpoint (faithful mock)"],
    summary="Databricks serving /invocations (drop-in mock)",
)
async def invocations(request: InvocationsRequest = Body(openapi_examples=EXAMPLES)) -> Any:
    record = _record(request)
    route = str(record.get("route") or "/agent/chat")

    if "/feedback" in route:
        return _wrap({"status": "Successfully recorded feedback", "code": 200})
    if "/health/" in route:
        return _wrap({"turn_id": route.rsplit("/", 1)[-1], "status": "completed", "code": 200})
    if "/cache/stats" in route:
        return _wrap({"cache_hits": 0, "cache_misses": 0, "hit_rate_percent": 0.0,
                      "cache_size": 0, "connection_type": "mock (no backend)", "schema": "mock_schema"})

    sim = (record.get("sim") or "ok").lower()
    if sim == "cold":
        return _wrap({"error": "Endpoint is warming up (scaled to zero).", "status": COLD_FAIL_STATUS},
                     status_code=COLD_FAIL_STATUS)
    if sim == "slow":
        await asyncio.sleep(SLOW_SECONDS)

    prompt = _prompt(record)
    if not prompt:
        return _wrap({"error": "Missing 'query' or 'messages' in request", "status": 400}, status_code=400)

    turn_id = str(uuid4())
    conversation_id = record.get("conversation_id") or str(uuid4())
    return _wrap({
        "predictions": [{
            "answer": f"Mock answer to: {prompt}",
            "citations": [{"topic_title": "Mock source", "topic_source": "mock://source/1"}],
            "image_paths": [],
        }],
        "conversation_turn_id": turn_id,
        "conversation_id": conversation_id,
        "query_id": turn_id,
        "conversation_response_id": turn_id,
    })
