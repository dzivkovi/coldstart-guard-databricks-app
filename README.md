# coldstart-guard-databricks-app (deploy bundle + backup)

This folder is a backup of the local FastAPI mock built on 2026-06-30, repackaged as a deployable Databricks App. It lives OUTSIDE the genai-coldstart-guard git repo on purpose (the repo was restored to its demoed state; this work is not committed there).

What it is: a FastAPI app that mocks the same signature as the office MLflow serving endpoint, with a friendly Swagger UI - served as a plain web app on Databricks Apps, NOT as an MLflow model and NOT off Databricks.

## Related repo (provenance)

This bundle is derived from the parent proof-of-concept:

- **genai-coldstart-guard** - https://github.com/dzivkovi/genai-coldstart-guard

The parent repo holds the reference implementation and the reasoning: the cold-start classification facade (the honest "warming / please hold" responses), the Databricks endpoint-state model, the latency-axes and Apps-vs-Model-Serving analysis, and the mock backend. This folder takes the mock's serving-endpoint signature and repackages it as a deployable Databricks App.

## Files

- app/ - the FastAPI application (copied from the repo, plus serving_mock.py).
- tests/ - unit tests (including test_serving_mock.py).
- app.yaml - Databricks Apps run config (uvicorn command + BACKEND_MODE=mock).
- requirements.txt - runtime dependencies.

## Key endpoints

- GET /docs - Swagger UI.
- POST /serving-endpoints/mock-agent-endpoint/invocations - the faithful drop-in for the real serving endpoint (MLflow envelope in, predictions-wrapped out; route field dispatches chat/feedback/health/cache-stats; sim field forces warm/slow/cold).

## Deploy to Databricks Apps (CLI path)

Prereqid: Databricks CLI installed and authenticated to the workspace (a fresh token; rotate/revoke when done).

```
# 1. point the CLI at the workspace (one time)
databricks configure --host https://<workspace-host>   # paste a fresh PAT when prompted

# 2. create the app (one time)
databricks apps create coldstart-guard-mock

# 3. upload the source to a workspace folder
databricks sync --watch . /Workspace/Users/<you>/coldstart-guard-mock

# 4. deploy from that folder
databricks apps deploy coldstart-guard-mock --source-code-path /Workspace/Users/<you>/coldstart-guard-mock
```

The app URL will look like https://coldstart-guard-mock-<id>.aws.databricksapps.com (Swagger at /docs).

## Cost control (Free trial / paid)

- Running = billed (~0.5 DBU/hr, ~$0.375/hr at list). Stopped = $0.
- Stop:  `databricks apps stop coldstart-guard-mock`   (or UI: app -> More actions (...) -> Stop -> confirm)
- Start: `databricks apps start coldstart-guard-mock`  (or UI: app -> Deploy/Start)
- Apps do NOT scale to zero - stop them manually when not demoing. Scheduled start/stop via a Job can cut cost ~76% (business hours only).

## Access / sharing

Databricks Apps sit behind Databricks authentication - viewers need to sign in and be granted access (app permissions). They are NOT anonymous-public by default.
