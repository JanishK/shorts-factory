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

## Mac (full setup, can be the main machine)
Yes, everything runs on a Mac, Apple Silicon included. Every image in `docker-compose.yml` has an arm64 build.
```
git clone https://github.com/janishk/shorts-factory && cd shorts-factory
python3 scripts/setup.py          # checks Docker, writes .env, installs native Ollama via Homebrew, starts the stack
python3 ops/watchdog.py --install # launchd agent: starts at login, restarts if it dies, keeps the Mac awake
python3 ops/benchmark.py          # optional: times a real run and projects videos per day
```
Prerequisites: Docker Desktop for Mac (tick "Start Docker Desktop when you sign in") and, for a smooth setup, Homebrew.
- **Ollama runs natively**, not in Docker, because Docker on a Mac cannot use the GPU. `setup.py` handles this
  (sets `OLLAMA_BASE_URL=http://host.docker.internal:11434`, disables the container). The watchdog restarts it if it stops.
- **Stays awake:** the launchd agent runs the watchdog under `caffeinate`, so the Mac won't sleep on power. Closing the lid
  on a MacBook still sleeps it unless an external display is attached; leave the lid open for 24/7.
- **Remote access:** Tailscale or the Cloudflare tunnel above work the same on a Mac (`brew install tailscale`, or the App Store app).
- **M4 with 16 GB (your Mac):** a good fit. `qwen2.5:7b` (about 5 GB) runs on the GPU natively; set Docker Desktop > Settings > Resources to 4 GB memory and 4 CPUs so Ollama, FFmpeg rendering and Docker never compete. The watchdog already produces one video at a time. 8 GB Macs would need a smaller model.
- **Blender (3D step):** the 3D work is being built in a separate thread. It will use a configurable `BLENDER_BIN`
  and prefer running inside the container; on a Mac you would otherwise `brew install --cask blender`.
- Logs: `ops/status.md`, `ops/watchdog.log`, `ops/launchd.err.log`. Remove autostart: `launchctl unload ~/Library/LaunchAgents/com.shortsfactory.watchdog.plist`.

Do not run the same stack on two machines against the same YouTube account at once (double uploads). Pick one producer.
