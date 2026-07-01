# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A FastAPI app that mocks the Databricks GenAI serving-endpoint `/invocations` contract, with a friendly Swagger UI at `/docs`, packaged to deploy as a **Databricks App** (a plain web app, NOT an MLflow model, NOT off Databricks). It is a backup/deploy bundle split out of the parent proof-of-concept `genai-coldstart-guard` (https://github.com/dzivkovi/genai-coldstart-guard); this folder lives outside that repo on purpose and is not committed there.

The domain problem it demonstrates: a scale-to-zero Databricks Model Serving endpoint returns a raw failure on the first request after idle (cold start). A facade layer turns that into an honest "service is warming, please hold" response. This repo mocks both the raw endpoint behaviour and the facade so the team can see it in Swagger without touching real infrastructure.

Note: a Databricks *App* stays warm while Running (no scale-to-zero), so there is no real cold start to measure in this deployment. It is a demo of the signature and the friendly responses; actual cold-start measurement belongs to the parent repo's Model Serving endpoint.

## Two deployables (do not confuse them - they share a contract, not code)

- **`app/` package** - the full application, run as `app.main:app` via [app.yaml](app.yaml). Multi-module, mode-switching (mock vs real Databricks), config-driven, has the test suite. This is the primary source of truth.
- **`deploy/` directory** - a self-contained, hand-collapsed **single file** ([deploy/app.py](deploy/app.py)) run as `app:app` via [deploy/app.yaml](deploy/app.yaml). It reproduces only the `/invocations` mock subset for a clean 3-file Databricks Apps bundle (`app.py` + `app.yaml` + `requirements.txt`). It does NOT import from `app/`.

Because they are independent, a change to serving-mock behaviour in [app/serving_mock.py](app/serving_mock.py) does not propagate to [deploy/app.py](deploy/app.py). If you change the wire contract, update both.

## Architecture of the `app/` package

Three HTTP faces, wired in [app/main.py](app/main.py):

1. **`/agentservice/agent/chat` + `/agentservice/agent/feedback`** - the Java-compatible facade. Dispatches on `settings.backend_mode`: `mock` -> [app/mock_backend.py](app/mock_backend.py), `databricks` -> [app/databricks_client.py](app/databricks_client.py).
2. **`/serving-endpoints/<name>/invocations`** (path from `settings.serving_invocations_path`) - a faithful drop-in mock of the real MLflow serving endpoint, in [app/serving_mock.py](app/serving_mock.py). Takes the MLflow envelope (`dataframe_records` / `dataframe_split` / `inputs`), dispatches on the inner `route` **suffix** (`/chat`, `/feedback`, `/health/`, `/cache/stats`), wraps output in a top-level `predictions` key.
3. **`/health`**.

Two independent routing vocabularies exist, and mixing them is the most common mistake:
- The **facade** (`/agentservice/agent/chat`) selects simulated outcomes via the `route` field using `mock:*` values (e.g. `mock:success_fast`, `mock:cold_start_timeout`, `mock:databricks_stopped`, `mock:state:READY:NOT_UPDATING`). See the `CHAT_EXAMPLES` dropdown in [app/main.py](app/main.py) and the branches in [app/mock_backend.py](app/mock_backend.py).
- The **serving mock** (`/invocations`) uses real-style `route` values (`/agent/chat`, `/agent/feedback`, ...) plus a mock-only `sim` field (`cold` / `slow`) to force outcomes.

Supporting modules:
- [app/config.py](app/config.py) - `Settings` (pydantic-settings), loaded from env or `.env`. Key flags: `backend_mode`, `compatibility_http_200`, `serving_invocations_path`, and the stateful cold-start knobs `mock_warmup_seconds` / `mock_idle_reset_seconds`.
- [app/models.py](app/models.py) - request/response Pydantic models (`ChatRequest`, `ChatResponsePayload`, etc.).
- [app/responses.py](app/responses.py) - canned facade payload builders (`ok_response`, `warming_response`, `stopped_response`, `updating_response`, `error_response`).

### Two behaviours worth knowing before you edit

- **`compatibility_http_200`** (default `True`): the facade always returns HTTP 200 and carries the real status in the payload `status` field (Java-client compatibility). When `False`, the payload status becomes the HTTP status. This is why tests assert `status_code == 200` while checking `body["status"] == 503`. Logic in `to_http_response` in [app/main.py](app/main.py).
- **`classify_state()`** in [app/databricks_client.py](app/databricks_client.py) is the real endpoint-state classifier and the piece most likely to hide bugs. The endpoint state has no "STOPPED" enum: a stopped endpoint reports `ready=NOT_READY` with `config_update` not `IN_PROGRESS`. Scale-to-zero keeps `ready=READY`, so a cold start is invisible at the status API and only shows at inference time. The `mock:state:*` facade route runs fake states through this real classifier so it has coverage even in mock mode (see [tests/test_classify_state.py](tests/test_classify_state.py)).

## Commands

Setup (no venv is committed; create one and install dev deps):

```bash
python -m venv .venv && source .venv/Scripts/activate   # Windows Git Bash
pip install -e ".[dev]"
```

Run locally:

```bash
uvicorn app.main:app --reload --port 8000        # full app; Swagger at http://localhost:8000/docs
uvicorn app:app --port 8000 --app-dir deploy     # the single-file deploy bundle
```

Test and lint:

```bash
pytest                                # all tests (testpaths=tests in pyproject.toml)
pytest tests/test_classify_state.py   # one file
pytest tests/test_mock_routes.py::test_success_fast   # one test
ruff check .                          # lint (line-length 100)
```

Switch the facade to a real Databricks endpoint: set `BACKEND_MODE=databricks` plus `DATABRICKS_HOST`, `DATABRICKS_TOKEN`, `DATABRICKS_ENDPOINT_NAME` in `.env`.

## Deploying to Databricks Apps

Full runbook is in [DEPLOYMENT.md](DEPLOYMENT.md) (deploys the `deploy/` bundle). Short form:

```bash
databricks auth login --host https://<workspace-host> --profile coldstart
databricks sync ./deploy /Workspace/Users/<you>/coldstart-guard-mock --profile coldstart --full
databricks apps start <app-name> --profile coldstart      # must be RUNNING before deploy
databricks apps deploy <app-name> --source-code-path /Workspace/Users/<you>/coldstart-guard-mock --profile coldstart
```

Gotchas: on Windows Git Bash prefix workspace-path commands with `MSYS_NO_PATHCONV=1`; Free Edition caps you at one app (reuse it); the app must be `start`ed before `deploy`; apps bill while Running (~0.5 DBU/hr, no scale-to-zero) so `databricks apps stop` when not demoing.

## Conventions specific to this repo

- **Nothing client-identifying is hardcoded.** The real serving route lives only in the office `.env` via `SERVING_INVOCATIONS_PATH`; the default is a neutral placeholder. Keep secrets and proprietary names out of committed files - this bundle is intentionally generic and safe to share.
- The parent repo `genai-coldstart-guard` holds the reference implementation, the `docs/databricks-endpoint-states.md` state model, and the reasoning; consult it for provenance rather than reinventing the design here.
