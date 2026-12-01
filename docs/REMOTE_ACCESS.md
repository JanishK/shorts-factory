# Remote access (phone, anywhere) and running on a Mac

## What "24/7" means here
Video production needs Docker, Ollama, FFmpeg (and soon Blender). Cloudflare Workers/Pages/Wrangler cannot run those,
so **production stays on your computer** and Cloudflare only gives you a secure, free front door to its dashboard.
The dashboard is reachable from your phone whenever the computer is on and awake. If the computer is off, the site is
off. A truly always-on host would need a paid server (not in the Tier 1 free plan).

## Free options with no domain
**A. Tailscale (recommended: free, private, stable address, no domain).** Only your own devices can reach it.
1. Install Tailscale on the computer and on your phone (free Personal plan), sign in with the same account on both.
2. In the Tailscale admin console > DNS, enable MagicDNS and HTTPS certificates.
3. On the computer run `tailscale serve --bg 8080`. It prints a permanent address like `https://<computer>.<tailnet>.ts.net`.
4. In `.env` set `DASHBOARD_PASSWORD=<long password>` and `DASHBOARD_URL=<that address>`, then `docker compose up -d`.
5. Open the address on your phone (Tailscale app connected). Add to Home Screen.

**B. Cloudflare quick tunnel (no account at all, but public and the address changes on every restart).**
`docker compose --profile quick up -d`, then `docker compose logs cloudflared-quick` and look for the `https://....trycloudflare.com` line.
Anyone with the link can reach the login page, so set a long `DASHBOARD_PASSWORD` first. Good for trying it out, not for daily use.

## Set up the tunnel with your own domain (free software, ~10 minutes, no router changes)
1. Free Cloudflare account, plus a domain added to it (about $10/yr; the only cost). No domain? Use a quick tunnel
   for testing: `docker run --rm cloudflare/cloudflared tunnel --url http://host.docker.internal:8080` prints a temporary
   random `https://*.trycloudflare.com` address (changes each run, not for daily use).
2. Cloudflare dashboard > Zero Trust > Networks > Tunnels > Create tunnel (Cloudflared). Copy the **token**.
3. Public hostname: `shorts.yourdomain.com` -> Service `HTTP` -> `web:80`.
4. In `.env` set:
   ```
   TUNNEL_TOKEN=<token>
   DASHBOARD_PASSWORD=<a long password>      # required, the app login is your lock
   DASHBOARD_URL=https://shorts.yourdomain.com
   ```
5. `docker compose --profile remote up -d` (or `python scripts/setup.py --remote`).
6. Recommended second lock: Zero Trust > Access > Applications > Self-hosted, hostname above, policy "allow my email"
   (free for up to 50 users). Then it asks for an emailed code before the app login even shows.

Open the address on your phone and "Add to Home Screen": it installs like an app (the dashboard has a web manifest).
Keep the computer awake (power settings) and Docker set to start at login. The `watchdog` script restarts things on Windows.

## Mac
Yes, it runs on a Mac. All images in `docker-compose.yml` (postgres, ollama, nginx, node, python) have arm64 builds, so
Apple Silicon works.
1. Install Docker Desktop for Mac, then `python3 scripts/setup.py`.
2. Faster LLM: Docker on a Mac cannot use the GPU. Install Ollama natively (`brew install ollama`, `ollama pull qwen2.5:7b`),
   set `OLLAMA_BASE_URL=http://host.docker.internal:11434` in `.env` and stop the `ollama` container
   (`docker compose up -d --scale ollama=0`).
3. Stop the Mac sleeping: `caffeinate -s` or System Settings > Battery > prevent sleep when on power.
4. `ops/watchdog.py` is Windows-only at the moment (Docker Desktop path, tasklist, PowerShell toasts, Startup folder).
   A launchd version is planned after the 3D/Blender work merges. Until then Docker's "start at login" plus `restart: unless-stopped` covers most of it.
5. Blender 3D step (in progress) has native macOS builds; it will be run via the container so no Mac install is expected.

Do not run the same stack on both machines against the same YouTube account at once (double uploads). Pick one producer.
