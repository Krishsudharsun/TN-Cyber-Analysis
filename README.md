# Cyber Patrolling - Team B (SRS 1.0)

## Run

Needs Python 3.11+ and Node 22+. Run from this folder.

    python -m venv .venv
    source .venv/bin/activate            # Windows: .venv\Scripts\activate
    pip install -r backend/requirements.txt
    playwright install chromium          # Linux may also need: playwright install-deps chromium

    # Terminal 1: mock AI (replace with the real agent later)
    cd mock_ai && uvicorn main:app --port 8000

    # Terminal 2: build the screens once, then start the app
    cd frontend && npm ci && npm run build
    cd ../backend && uvicorn app.main:app --port 8080

Open http://127.0.0.1:8080. On first start the server log prints the `admin` password.
To choose it yourself, set `CP_ADMIN_PASSWORD` before the first start.
Try it with `samples/ncrp_sample.csv` (made-up data).

For UI development: `npm run dev` in `frontend/` (proxies /api to port 8080).

## Settings (environment variables)

| Name | Default | Meaning |
|---|---|---|
| CP_AI_URL | http://127.0.0.1:8000 | Team A service |
| CP_AI_ENABLED | 1 | 0 turns AI off |
| CP_AI_TIMEOUT | 120 | seconds |
| CP_DATA_DIR | backend/data | database and secret key |
| CP_DATABASE_URL | SQLite in data dir | database |
| CP_VISIT_TIMEOUT | 30 | seconds to wait for a page |
| CP_BROWSER_SANDBOX | 1 | set 0 only if Chromium cannot start (root in a container) |
| CP_ALLOW_HOSTS | empty | `host:port` of your own private test pages |

## Demo of a website visit

    python samples/demo_site.py                      # a local fake scam page
    # start the app with CP_ALLOW_HOSTS=127.0.0.1:8765
    # upload samples/demo_site_complaint.csv, open the URL indicator, press "Visit website"

Domain lookups are off by default. An administrator turns them on in Settings.

## Checks

    cd backend && python -m pytest -q
    cd frontend && npm run typecheck && npm run lint && npm run build

## Status against the SRS

| Requirement | State |
|---|---|
| FR-01 to FR-03 login, roles, audit | Done (notice, review and export are logged when built) |
| FR-04 to FR-06 upload, mapping, duplicates | Done |
| FR-07, FR-08 extraction, AI merge, normalising | Done |
| FR-09, FR-11 matching and status | Done against local lists entered in Settings |
| FR-10 look-alike domains | Done, shown on the domain page |
| FR-12, FR-13, FR-15, FR-16 website access and evidence | Done |
| FR-14 forms, contacts, claims | Done, rule based |
| FR-17, FR-18 registration, DNS, hosting, SSL | Built; not yet run against the live internet. No historical DNS source. RDAP only, no WHOIS fallback |
| FR-19 blacklists | Done for imported or hand-entered lists. No external feed until one is authorised |
| FR-20 related domains | Done |
| FR-21 to FR-28 payments, scoring, review | Phase 4, not started |
| FR-29, FR-31 notices, export | Phase 5, not started |
| FR-30 monitoring | Phase 6, not started |

Look-alike checks compare domains seen in complaints or on a list. Add genuine brand domains to the
whitelist so copies of them are flagged.

Website safety: all browser traffic passes through a local guard that refuses private and local
addresses, including after redirects. Only GET, HEAD and OPTIONS requests are allowed, downloads
are off and each visit starts with no cookies. The browser is not yet run in a container. Suspect
sites see this machine's public IP address, so ask the organisers which network to use.

The app is for local use on 127.0.0.1. It has no HTTPS and no login rate limit yet.
