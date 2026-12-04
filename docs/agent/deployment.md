# Deployment

## ASCII-only rule for scripts

All deploy and auth scripts must use standard ASCII characters only. Do not use Unicode box-drawing characters, em dashes, curly quotes, or any non-ASCII characters in `.ps1` or `.sh` scripts. Non-ASCII characters cause encoding errors on some terminals and editors.

## How deploys work

`scripts/deploy.ps1` (Windows) / `scripts/deploy-mac.sh` (Mac/Linux) runs `az acr run` with the task file `acr-task.yaml` -- the Docker image is built in Azure's cloud (ACR Tasks), not locally. No local Docker daemon is required.

Do not switch back to `az acr build`: it uses the legacy builder, which fails on the Dockerfile's secret mount (`the --mount option requires BuildKit`). The task file turns BuildKit on with `DOCKER_BUILDKIT=1`.

`az` uses `.dockerignore` to decide what to upload, but it ignores any rule that ends in a slash: `scratch/` would upload the folder, `scratch` keeps it out. Docker accepts both forms, so write every rule without the trailing slash.

## Dockerfile: Node base image

**Use `node:22-slim` directly from Docker Hub.** Do not use the MCR mirror for Node.

```dockerfile
FROM node:22-slim AS frontend-build
```

### Why Node 22

`camera-controls@3.1.2` (transitive dependency of `@react-three/drei`) requires Node >= 22. Using Node 20 causes `npm ci` to fail with an `EBADENGINE` warning and broken build.

### Why not the MCR mirror

`mcr.microsoft.com/mirror/docker/library/node` only carries tags up to Node 20 -- `node:22-slim` fails with `manifest unknown`. ACR Tasks pulls from Docker Hub directly without rate-limit issues at personal deploy cadence.

## Ingestion is build-time only

All three ingestion artifacts (ChromaDB collection, `.chroma/pca.npz`, `src/api/static/points.json`) are baked into the Docker image at build time. The runtime entrypoint (`scripts/start.sh`) is a single `exec uvicorn` line — it does not call `ingest.py` or make any OpenAI embedding calls on startup. `OPENAI_API_KEY` must be available at image build time (passed as a build secret) so `scripts/ingest.py` can call the embedding API.

### How the key reaches the build

The `ingest` stage mounts the key as the BuildKit secret `openai_api_key` and reads it from `/run/secrets/openai_api_key`. Never pass it as a build argument: BuildKit prints `ARG` values in the build output.

- **Local:** `docker-compose.yml` defines the secret from `OPENAI_API_KEY`, which Compose reads from `.env` (a shell variable of the same name wins).
- **Azure:** the deploy scripts pass it with `--set-secret`, and `acr-task.yaml` hands it to `docker build --secret`.

Changing the key does not invalidate Docker's cached `ingest` layer. The build fails if the secret is missing.

### Dockerfile stage layout

The Python side is split into three stages so the final image receives only the ingest artifacts:

1. `python-base` — installs Python deps, copies source, data, and the built frontend.
2. `ingest` — `FROM python-base`, runs `scripts/ingest.py` with the secret mounted.
3. `runtime` — `FROM python-base` (the final image). Receives only the ingest artifacts via `COPY --from=ingest /app/.chroma` and `COPY --from=ingest /app/src/api/static/points.json`.

Verify the final image is clean with:

```
docker history --no-trunc <image> | grep -i OPENAI || echo OK
docker run --rm --entrypoint env <image> | grep -i OPENAI || echo OK
```

Both should print `OK`. If you add a new build-time step that needs `OPENAI_API_KEY`, put it in the `ingest` stage with the same secret mount — never in `runtime`.

## Deploy script

`scripts/deploy.ps1` / `scripts/deploy-mac.sh` -- idempotent, re-runnable. Steps:

1. Create resource group + ACR (Basic SKU, admin enabled)
2. Build image in ACR with a timestamp tag (`yyyyMMddHHmmss`), passing `OPENAI_API_KEY` as a build secret (required for build-time ingestion)
3. Retrieve ACR admin credentials
4. Create Container App Environment if it does not already exist
5. Create or update Azure Container App (target port 8000, external ingress, 0-3 replicas)
6. Set `OPENAI_API_KEY` as a secret and wire it as an env var via `secretref` (required at runtime for LLM generation calls)

Required env var: `OPENAI_API_KEY`. Optional overrides: `APP_NAME`, `RESOURCE_GROUP`, `LOCATION`.

## Rotating `OPENAI_API_KEY`

The key is used in two places: the build secret (read by `scripts/ingest.py` in the `ingest` stage, not stored) and the Container App `openai-api-key` secret (consumed at runtime via `secretref`). Both are set from `$env:OPENAI_API_KEY` by `scripts/deploy.ps1` on each run.

Procedure:

1. Create the new key in the OpenAI dashboard. Do not revoke the old one yet.
2. `$env:OPENAI_API_KEY = "<new key>"; .\scripts\deploy.ps1` — rebuilds the image with a fresh timestamp tag and updates the runtime secret.
3. Verify the runtime secret matches: `az containerapp secret show --name <app> --resource-group <rg> --secret-name openai-api-key --query value -o tsv`.
4. Restart the new revision: `az containerapp revision restart --name <app> --resource-group <rg> --revision <revision>`. The script sets the secret after it starts the new revision, and a running container keeps the value it started with.
5. Run one query end-to-end through the deployed app, and check in the OpenAI dashboard that the new key was used. The old key still works at this point, so an answer alone proves nothing.
6. Only then revoke the old key in the OpenAI dashboard.

## Auth script

`scripts/setup_auth.ps1` / `scripts/setup_auth-mac.sh` -- configures Azure AD Easy Auth on an already-deployed Container App. Steps:

1. Resolve tenant ID and app FQDN from the live Container App
2. Create or reuse an Entra app registration (`<APP_NAME>-auth`)
   - **Existing registration**: always resets the client secret and adds the default-host redirect URI if it is missing, keeping any others (such as a custom-domain callback)
   - **New registration**: creates the app, enables ID token issuance, then creates a client secret
3. Wire the Microsoft provider into Container Apps Easy Auth with the client ID, secret, and issuer URL
4. Enable authentication and redirect unauthenticated requests to the login page

Required: the Container App must already be deployed. Optional overrides: `APP_NAME`, `RESOURCE_GROUP`.

## Demo auth toggle

Two `workflow_dispatch` GitHub Actions workflows that flip Easy Auth between open (demo) and locked (normal) without local tooling. Triggered from the GitHub mobile app during live demos.

- `.github/workflows/demo-auth-off.yml` -- sets `unauthenticatedClientAction` to `AllowAnonymous`
- `.github/workflows/demo-auth-on.yml` -- restores `unauthenticatedClientAction` to `RedirectToLoginPage`

Both workflows keep `--enabled true` so the Microsoft provider config is never torn down. Re-locking is instant.

**One-time setup:** `scripts/setup_demo_auth_toggle.ps1` (Windows only, no `-mac.sh` variant). Creates:
- Entra app registration `<APP_NAME>-demo-auth-toggle` and its service principal
- Custom role with `Microsoft.App/containerApps/read`, `authConfigs/read`, `authConfigs/write` -- scoped to the Container App resource ID only
- OIDC federated credential for `repo:samww/product-portfolio-rag:ref:refs/heads/main`

Prints `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` values and ready-to-run `gh secret set` commands. Idempotent -- safe to re-run.

**Constraints for agents:**
- Do not touch `scripts/setup_auth.ps1` or either `-mac.sh` variant when working on the toggle -- they are independent.
- The federated credential subject is pinned to `refs/heads/main`. Workflows must be triggered from `main` or OIDC login will fail.
- `az role definition update` requires ARM field names (`roleName`, `permissions[].actions`) not the simplified create format (`Name`, `Actions`). The setup script handles this correctly -- do not normalise the two branches to the same format.
- `azure/login` is currently pinned to `v3` (Node.js 24). Do not downgrade to `v2`.
