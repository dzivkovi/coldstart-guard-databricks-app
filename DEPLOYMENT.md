# Deploying the coldstart-guard mock to Databricks Apps

A battle-tested runbook (every command here was actually run and worked). Generic by design - no secrets, no proprietary names. Safe to email or commit to a private repo.

## What this is (and is not)

A self-contained FastAPI app (`deploy/app.py`) that mocks the Databricks serving-endpoint `/invocations` contract and exposes a friendly Swagger UI at `/docs`. It runs as a **Databricks App** - a plain web app, NOT an MLflow model, NOT off Databricks.

IMPORTANT: A Databricks App stays warm while Running (no scale-to-zero), so there is **no cold start to measure here**. This deployment is a DEMO (show the team the Swagger; prove a web app runs in Databricks without MLflow). Cold-start measurement belongs to the scale-to-zero Model Serving endpoint plus the facade - not to this App.

## The bundle (3 files - email/commit these)

- `app.py` - the FastAPI app (single file: `/invocations` mock + `/health` + Swagger).
- `app.yaml` - run config (`uvicorn app:app --host 0.0.0.0 --port 8000`).
- `requirements.txt` - `fastapi`, `uvicorn[standard]`, `pydantic`.

## Prerequisites

- Access to a Databricks workspace; note the host URL, e.g. `https://<workspace-host>` (AWS looks like `https://<id>.cloud.databricks.com`, Azure `https://adb-<id>.azuredatabricks.net`).
- Permission to create and deploy Apps. Confirm this first: without the "Can create App" entitlement no command below will work, and that is a failure you cannot script around. Ask a workspace admin if `databricks apps create` returns a permissions error.

## Step 0: Preconditions and parameters (set these once)

This section removes the judgment calls that otherwise creep into a deploy. Read it before running anything; the annotated steps below assume it.

Assumed shell: Git Bash on Windows. Two consequences that bite if ignored:

- Git Bash rewrites `/Workspace/...` into a local path. Prefix every command that takes a workspace path with `MSYS_NO_PATHCONV=1` (shown where needed below).
- The `databricks` command may resolve differently depending on your PATH and whether a Python virtualenv is active. A `.venv` can shadow the global CLI with a different version. Run these commands with NO virtualenv active, and pin the binary explicitly (the `DB=...` line below). Both the global v1.x CLI and any v0.205+ build are fine; a v0.1x Python build is the deprecated legacy tool and will not have `apps`.

Set these variables once, then paste them into your shell. Fill the blanks for your target workspace:

```bash
PROFILE=<your-profile-name>                 # the auth profile, e.g. what `databricks auth profiles` lists
HOST=https://<workspace-host>               # the target workspace
USER_EMAIL=<your-workspace-email>
APP_NAME=<from `apps list`, or a new name>  # see Step 4 for the create-vs-reuse rule
REMOTE=/Workspace/Users/$USER_EMAIL/coldstart-guard-mock
# Resolve the CLI once. Falls back to the WinGet install location if PATH lacks it.
DB=$(command -v databricks || echo "/c/Users/<you>/AppData/Local/Microsoft/WinGet/Links/databricks")

"$DB" version                               # must print 0.205 or higher (v1.x is fine)
"$DB" current-user me -p "$PROFILE"         # confirms auth works before you spend a DBU
```

## Deterministic one-shot (copy-paste after Step 0)

The whole deploy as a single scriptable sequence: sync, ensure the app exists, start it, wait for RUNNING (do not race the deploy), deploy, then smoke-test headless without a browser. The annotated Steps 1 to 6 below explain each piece.

```bash
# 1. push the bundle
MSYS_NO_PATHCONV=1 "$DB" sync ./deploy "$REMOTE" -p "$PROFILE" --full

# 2. reuse an existing app if there is one, else create (handles the Free Edition one-app cap)
"$DB" apps list -p "$PROFILE"
"$DB" apps create "$APP_NAME" -p "$PROFILE" 2>/dev/null || echo "app exists; reusing $APP_NAME"

# 3. start, then WAIT until compute is actually RUNNING before deploying
"$DB" apps start "$APP_NAME" -p "$PROFILE"
until "$DB" apps get "$APP_NAME" -p "$PROFILE" 2>/dev/null | grep -q '"state": "RUNNING"'; do
  echo "waiting for RUNNING..."; sleep 10
done

# 4. deploy the synced source onto the running app
MSYS_NO_PATHCONV=1 "$DB" apps deploy "$APP_NAME" --source-code-path "$REMOTE" -p "$PROFILE"

# 5. headless smoke test (no browser): bearer-token the app's own URL
TOKEN=$("$DB" auth token -p "$PROFILE" | grep -oE '"access_token": *"[^"]+"' | sed 's/.*: *"//;s/"//')
APP_URL=$("$DB" apps get "$APP_NAME" -p "$PROFILE" | grep -oE '"url": *"[^"]+"' | head -1 | sed 's/.*: *"//;s/"//')
curl -s -H "Authorization: Bearer $TOKEN" "$APP_URL/health"
curl -s -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -X POST \
  "$APP_URL/serving-endpoints/mock-agent-endpoint/invocations" \
  -d '{"dataframe_records":[{"route":"/agent/chat","query":"ping"}]}'
```

Note on the two URLs: the management UI (start/stop/logs/permissions) lives inside your workspace at `<workspace-host>/apps` (left sidebar: Compute -> Apps). The running app itself is on a separate `*.databricksapps.com` domain (the `url` field above); its Swagger is at `<app-url>/docs`. The App never appears in the SQL or notebook dashboard because it is compute, not a dataset.

## 1. Install the Databricks CLI (unified CLI, v1.x)

- Windows: `winget install Databricks.DatabricksCLI` (or `scoop bucket add extras && scoop install databricks-cli`, or `choco install databricks-cli`).
- macOS/Linux: `brew install databricks/tap/databricks` or `curl -fsSL https://raw.githubusercontent.com/databricks/setup-cli/main/install.sh | sh`.
- Verify: `databricks --version` (expect v1.x).
- Windows note: winget edits PATH - open a NEW terminal so `databricks` resolves.

## 2. Authenticate - tokenless OAuth (recommended)

```bash
databricks auth login --host https://<workspace-host> --profile coldstart
```

Opens a browser; approve once. Saves the profile - no Personal Access Token needed.

- Token alternative (only if OAuth is unavailable): `databricks configure --host https://<workspace-host> --profile coldstart` then paste a PAT. Revoke it when done.
- Verify: `databricks current-user me --profile coldstart`

## 3. Upload the bundle to a workspace folder

```bash
databricks sync <local-bundle-dir> /Workspace/Users/<your-username>/coldstart-guard-mock --profile coldstart --full
```

- GOTCHA (Windows Git Bash only): it mangles `/Workspace/...` into a local path. Prefix the command with `MSYS_NO_PATHCONV=1`.
- Verify: `databricks workspace list /Workspace/Users/<your-username>/coldstart-guard-mock --profile coldstart`

## 4. Create or reuse the App (it must be RUNNING to deploy)

```bash
# New workspace:
databricks apps create coldstart-guard-mock --profile coldstart
# GOTCHA: Free Edition caps you at ONE app. If you already have one, reuse it (deploy onto it) instead of creating.

# The app must be RUNNING before you can deploy onto it:
databricks apps start <app-name> --profile coldstart   # provisions compute, ~2 min
```

## 5. Deploy

```bash
databricks apps deploy <app-name> --source-code-path /Workspace/Users/<your-username>/coldstart-guard-mock --profile coldstart
```

- GOTCHA: deploy fails with "not in RUNNING state" if you skipped the `start` in step 4.

## 6. Verify

```bash
databricks apps get <app-name> --profile coldstart   # read the "url" field
```

Open `<url>/docs` in a browser signed into the same Databricks. Expand `POST /serving-endpoints/.../invocations` -> Try it out -> pick an example (chat / cold / slow / feedback) -> Execute.

To verify without a browser (scriptable, no click), use the bearer-token smoke test from the Deterministic one-shot above: `databricks auth token` yields an `access_token` you pass as `Authorization: Bearer` against `<app-url>/health` and the `/invocations` route. A `{"status":"ok"}` and a `predictions` envelope confirm the deploy is live.

## Cost control (Apps bill while Running - no scale-to-zero)

```bash
databricks apps stop  <app-name> --profile coldstart   # -> $0
databricks apps start <app-name> --profile coldstart   # bring it back (~2 min)
```

Rule: STOP it when you're not demoing. A Medium app is ~0.5 DBU/hr (~$0.375/hr at list); idle-but-Running costs the same as busy. Scheduled stop/start via a Job can cut cost ~76% (business hours only).

## Redeploy after editing

```bash
databricks sync <local-bundle-dir> /Workspace/Users/<your-username>/coldstart-guard-mock --profile coldstart --full
databricks apps deploy <app-name> --source-code-path /Workspace/Users/<your-username>/coldstart-guard-mock --profile coldstart
```

## Caveats

- Access is behind Databricks auth - NOT anonymous-public. Viewers must sign in and be granted access (app permissions). Good for a screen-share or peers with workspace access; not an open URL.
- No cold start on Apps (always warm while Running). This is a demo, not a cold-start rig.
- Never commit secrets or client/proprietary names. This bundle is intentionally generic.

## Worked example (the exact sequence that succeeded, AWS Free Edition)

```bash
# host: https://<your-aws-free-workspace>.cloud.databricks.com ; user: <your-email>
databricks auth login  --host https://<host> --profile coldstart
databricks current-user me --profile coldstart
MSYS_NO_PATHCONV=1 databricks sync ./deploy /Workspace/Users/<your-email>/coldstart-guard-mock --profile coldstart --full
databricks apps start  coldstart-flask-demo --profile coldstart     # reused the existing app (1-app cap)
MSYS_NO_PATHCONV=1 databricks apps deploy coldstart-flask-demo --source-code-path /Workspace/Users/<your-email>/coldstart-guard-mock --profile coldstart
# -> deployment SUCCEEDED ; Swagger at https://coldstart-flask-demo-<id>.aws.databricksapps.com/docs
```
