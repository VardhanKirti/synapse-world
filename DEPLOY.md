# Deploy Synapse World

The frontend runs on Vercel, the FastAPI/WebSocket backend runs on an Oracle Cloud Always Free VM, and the existing Supabase PostgreSQL database stores the simulation.

## World previews on Vercel and Render

For the Render deployment, configure `VITE_API_BASE_URL` and `VITE_WORLD_ID` in Vercel for the public default world. The production build captures one existing state as a static fallback. `/api/world-preview` serves a visual projection through Vercel's regional CDN with a 15-minute freshness period and stale-while-revalidate. Its Render upstream reads an already-committed runner snapshot in memory, without starting a world or querying Supabase. No additional checkpoint rows are created. The browser accepts a preview for the matching world only and follows the authoritative WebSocket snapshot when connected.

Set the public GitHub Actions repository variables `BACKEND_URL` and `FRONTEND_URL` to the Render and Vercel production URLs. The existing ten-minute keep-alive workflow also warms the preview cache. CDN cache residency and workflow timing are best effort. The static fallback is accepted for up to 24 hours and is labeled as a saved checkpoint until live state arrives.

## 1. Prepare a GitHub repository

Create a private repository on GitHub. From the project root, initialize Git if needed, then commit the source and push to that repository. Check that .env, apps/web/.env, .env.oracle, logs and .venv are excluded. Do not commit credentials. Vercel can import a private personal repository.

## 2. Provision the Oracle VM

1. Sign in at https://cloud.oracle.com and choose your home region.
2. Open Compute > Instances and create an Ubuntu 24.04 LTS instance.
3. Select the Always Free eligible VM.Standard.A1.Flex shape, with up to 2 OCPUs and 12 GB memory within your tenancy's free allowance. Use a public subnet and public IP. Do not select paid resources.
4. Add your SSH public key. Keep the private key on your computer.
5. In the instance's network security group or subnet security list, allow incoming TCP 22 from your own IP, and 80/443 from the internet. Leave 8000 closed to the internet. Also allow these ports in the VM's own firewall if necessary.
6. Connect from PowerShell using the VM IP and your SSH private key:

       ssh -i PATH_TO_PRIVATE_KEY ubuntu@ORACLE_PUBLIC_IP

   Install Docker Engine and the Compose plugin using https://docs.docker.com/engine/install/ubuntu/. Enable the Docker service:

       sudo systemctl enable --now docker

7. Clone the private GitHub repo using a read-only deploy key or other authorized GitHub authentication on the VM. In the following steps, run commands from the cloned project root.

## 3. Connect the existing Supabase database

1. Open your existing Supabase project and select Connect. Copy the session pooler connection details on port 5432 (the direct connection also works if the VM can reach IPv6). The app uses session-scoped PostgreSQL locks, so use session mode rather than transaction mode.
2. On the VM:

       cp .env.oracle.example .env.oracle
       chmod 600 .env.oracle
       nano .env.oracle

3. Set DATABASE_URL with your existing project's connection details using the postgresql+asyncpg scheme. URL-encode special characters in the password and use ssl=require. Preserve any existing API provider keys and budget settings you want to use. Keep them on the VM.
4. Set API_HOSTNAME to an actual hostname pointing at your Oracle public IP. Use an existing domain or a free DNS hostname you control. Create the DNS A record and wait for resolution. Caddy automatically obtains HTTPS certificates when the hostname resolves and ports 80/443 are reachable.
5. Set CORS_ORIGINS to your Vercel production origin. You can update this once Vercel assigns the URL. Keep the existing mutation protection enabled and set MUTATION_API_TOKEN to your existing private token or create one using openssl rand -hex 32.

## 4. Deploy the backend

Before migrating the live database, make a Supabase export/backup using the session pooler and stop the local API if it is accessing the same world. This avoids competing simulation writers.

       sudo docker compose --env-file .env.oracle -f compose.oracle.yml build api
       sudo docker compose --env-file .env.oracle -f compose.oracle.yml run --rm api uv run --no-sync --project /app alembic -c alembic.ini upgrade head
       sudo docker compose --env-file .env.oracle -f compose.oracle.yml up -d
       sudo docker compose --env-file .env.oracle -f compose.oracle.yml ps
       sudo docker compose --env-file .env.oracle -f compose.oracle.yml logs --tail 50

Verify from your computer:

       curl https://YOUR_API_HOSTNAME/health

Expected response: {"status":"ok"}.

The VM and Docker restart policies keep the backend service available when possible. Existing simulation behavior is retained: a running world resumes when its stream is opened. An always-running world supervisor is not included.

## 5. Deploy the frontend

1. Sign in at https://vercel.com and choose Add New > Project.
2. Import the GitHub repository. Select apps/web as Root Directory. Vercel uses its Vite config file, npm ci, npm run build and dist.
3. Set VITE_API_BASE_URL to https://YOUR_API_HOSTNAME without a trailing slash. This is the public backend address.
4. The app already supports VITE_WORLD_ID as an optional initial world ID. If you want visitors to open an existing world by default, set it to that world's UUID (the existing session world selection remains supported). Without a selected world or such a default, a fresh browser displays the existing World offline state. You can find IDs in the Supabase SQL Editor with this read-only query:

       select id, scenario_id, status, tick from worlds order by created_at desc;

5. Deploy. Copy the production .vercel.app URL, add the exact HTTPS origin to CORS_ORIGINS in .env.oracle on the VM, and recreate the backend:

       sudo docker compose --env-file .env.oracle -f compose.oracle.yml up -d --force-recreate api

6. Open the Vercel URL, check that the map and existing world load, and confirm ticks and WebSocket updates when an active world is open. The existing mutation token prompt is used for protected actions.

## Visitor counter (optional)

The header shows new and returning visitor totals from GoatCounter. Without the setting below nothing is loaded or shown.

1. Create a site at https://www.goatcounter.com/signup and pick a code, giving https://YOURCODE.goatcounter.com.
2. In that site's Settings, enable "Allow adding visitor counts on your website" (off by default).
3. In Vercel, set VITE_GOATCOUNTER_URL to https://YOURCODE.goatcounter.com for the Production environment only, then redeploy.

GoatCounter does not recognise returning people itself. The browser keeps a small localStorage record and sends the event `visitor-new` once, then `visitor-returning` once if it comes back 30 minutes or more after its previous page load. "Returning" is therefore how many of the new visitors came back. Clearing site data or using another device counts as new. GoatCounter.com is free for reasonable public use, and its public totals are cached for up to four hours.

## Updates and free-tier limits

For backend changes, pull the source on the VM, build, apply needed migrations, and recreate the service. Vercel rebuilds the frontend from the linked branch.

Oracle's free instances are subject to capacity limitations and idle-instance reclamation. Keep Supabase usage within its free database and egress allocation and keep AI provider spending disabled or capped. Existing settings for retention and AI budget remain available in .env.example. Vercel Hobby is for personal and non-commercial projects.

References:
- https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- https://supabase.com/docs/guides/database/connecting-to-postgres
- https://vercel.com/docs/frameworks/frontend/vite
- https://caddyserver.com/docs/automatic-https
