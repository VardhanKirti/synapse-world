# Deploying Synapse World

Netlify/Vercel only host static sites (and short-lived serverless
functions) — they can't run `apps/api`, which is a long-running FastAPI
process with a persistent WebSocket stream and a background world-runner
loop that needs to keep running between ticks. So this is a two-host setup:

- **Frontend** (`apps/web`) → Netlify (config already in `netlify.toml`
  at the repo root).
- **Backend** (`apps/api`) → Render (config already in `render.yaml` at
  the repo root), talking to your existing Supabase Postgres.

Both steps need you to sign in yourself (GitHub login) — nothing here can
create third-party accounts or enter credentials on your behalf.

## 1. Backend on Render

1. Go to [render.com](https://render.com) and sign in with GitHub.
2. **New → Blueprint**, pick this repository. Render reads `render.yaml`
   and proposes one service: `synapse-world-api`.
3. Before the first deploy, fill in its environment variables (Render
   dashboard → the service → Environment):
   - `DATABASE_URL`: your Supabase connection string, in SQLAlchemy's
     async form:
     `postgresql+asyncpg://postgres:<url-encoded-password>@db.qvcypgrwcnpjilpdogge.supabase.co:5432/postgres`
     (the `@` in the password must be URL-encoded as `%40`).
   - `GROQ_API_KEY` / `GEMINI_API_KEY` / `ANTHROPIC_API_KEY`: whatever
     you've already put in your local `.env`, if you want AI decisions
     enabled live. Leave blank to run AI-free (the rule-based policy
     works fine without them).
   - `CLAUDE_MONTHLY_USD_CAP` is pre-set to `0` (Claude stays disabled
     until you raise it).
4. Deploy. Once it's live, run the database migration **once** (Render
   dashboard → the service → Shell):
   ```
   cd /app/apps/api && uv run --project /app alembic -c alembic.ini upgrade head
   ```
5. Note the service's URL, something like
   `https://synapse-world-api.onrender.com`. Confirm it's up:
   `curl https://synapse-world-api.onrender.com/health` → `{"status":"ok"}`.

Render's free tier spins a service down after 15 minutes idle and takes
~30–60s to wake back up on the next request — the first load after a
quiet period will be slow, not broken.

## 2. Frontend on Netlify

1. Go to [netlify.com](https://netlify.com) and sign in with GitHub.
2. **Add new site → Import an existing project**, pick this repository.
   Netlify reads `netlify.toml` (base directory `apps/web`, build command
   and publish directory already set).
3. Before the first deploy, add one environment variable (Site
   configuration → Environment variables):
   - `VITE_API_BASE_URL` = the Render URL from step 1.5 above (no
     trailing slash), e.g. `https://synapse-world-api.onrender.com`.
4. Deploy. Netlify gives you a URL like
   `https://<some-name>.netlify.app` — that's the live link to share.

## Updating after a code change

Both Render and Netlify auto-deploy on every push to the connected
branch, so once this is set up once, future changes just need a
`git push` to go live — no manual redeploy step.
