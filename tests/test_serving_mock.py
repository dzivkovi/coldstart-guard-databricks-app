from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

client = TestClient(app)
PATH = settings.serving_invocations_path


def _records(record: dict) -> dict:
    return {"dataframe_records": [record]}


def test_chat_success_envelope():
    r = client.post(PATH, json=_records({"route": "/agent/chat", "query": "hello"}))
    assert r.status_code == 200
    body = r.json()
    # Databricks outer wrapper + the script's inner shape.
    assert "predictions" in body
    inner = body["predictions"]
    assert inner["predictions"][0]["answer"].startswith("Mock answer")
    assert inner["conversation_turn_id"] == inner["query_id"] == inner["conversation_response_id"]
    assert inner["conversation_id"]


def test_chat_cold_start_raw_failure():
    r = client.post(PATH, json=_records({"route": "/agent/chat", "query": "hi", "sim": "cold"}))
    assert r.status_code == settings.serving_cold_fail_status
    assert r.json()["predictions"]["status"] == settings.serving_cold_fail_status


def test_chat_missing_prompt_is_400():
    r = client.post(PATH, json=_records({"route": "/agent/chat"}))
    assert r.status_code == 400
    assert r.json()["predictions"]["status"] == 400


def test_feedback():
    r = client.post(PATH, json=_records({"route": "/agent/feedback", "thumb_up": "true"}))
    assert r.status_code == 200
    assert r.json()["predictions"]["status"] == "Successfully recorded feedback"


def test_cache_stats():
    r = client.post(PATH, json=_records({"route": "/agent/cache/stats"}))
    assert r.status_code == 200
    assert "cache_hits" in r.json()["predictions"]


def test_dataframe_split_envelope():
    body = {"dataframe_split": {"columns": ["route", "query"], "data": [["/agent/chat", "hello"]]}}
    r = client.post(PATH, json=body)
    assert r.status_code == 200
    assert r.json()["predictions"]["predictions"][0]["answer"].startswith("Mock answer")
