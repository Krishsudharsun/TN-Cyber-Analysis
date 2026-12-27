# Cyber Patrolling - Team B (SRS 1.0)

## Quick start on Windows

From the project folder (needs Python 3.11+ and Node 22+):

    powershell -ExecutionPolicy Bypass -File .\start.ps1 -Mock

It creates `.venv`, installs what is missing, builds the screens and starts the app. Drop `-Mock`
when your own AI service is running.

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
| CP_SCHEDULER | 1 | 0 stops the scheduled rechecks |
| CP_ALLOW_HOSTS | empty | `host:port` of your own private test pages |

## Updating an existing copy

Stop the app, keep `backend/data` and `.venv`, copy the new files over the old ones, then:

    python -m pip install -r backend/requirements.txt     # inside the .venv
    cd frontend && npm ci && npm run build

The database gains new columns on the next start. Press "Run analysis again" on websites visited
before this version.

## Connecting the real AI agent

Run it on this machine, then set `CP_AI_URL` if it is not on port 8000, and check it first:

    python mock_ai/check_contract.py http://127.0.0.1:8000

The app uses `/health`, `/extract`, `/classify`, `/ocr` and `/similar`. NFR-01 requires AI
processing to stay local, so the agent must not send complaint text to a cloud model.

PDF notices use built-in fonts and show Tamil and other non-Latin scripts as `?`. The DOCX keeps
them.

## Scoring

`percentage = 100 x weights of flags found / weights of flags that could be checked`. Flags marked
"proposed" are placeholders, not from the hackathon document. Every enabled flag that is checked
and not found lowers the percentage, so enable only flags the team has agreed.

## Demo of a website visit

    python samples/demo_site.py                      # a local fake scam page
    # start the app with CP_ALLOW_HOSTS=127.0.0.1:8765
    # upload samples/demo_site_complaint.csv, open the URL indicator, press "Visit website"

Domain lookups are off by default. An administrator turns them on in Settings.

## Monitoring

Press "Monitor this" on a website or profile. It is rechecked every 24 hours (change this in
Settings) and on "Check now". A change raises an alert with old and new values. A changed page needs
a new officer review; an unchanged or unreachable one keeps the earlier review. IP, DNS, registrar
and SSL changes are compared only when domain lookups are allowed. Pages that change their wording
on every load will raise "Content" alerts.

See `docs/DEMO.md` for a demo script and `docs/TESTING.md` for test coverage.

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
| FR-21, FR-22 payment modes, QR, payment flags | Done with rules. Section (g)'s 16 flags are not yet entered |
| FR-23 to FR-25 scoring and indicators | Done; weights, levels and gateways set in Settings |
| FR-26, FR-27 AI classification and officer review | Done against the mock AI |
| FR-28 verification before notices | Done |
| FR-29 DOCX and PDF draft notices | Done with placeholder wording; enter the approved template in Settings |
| FR-31 CSV and XLSX export | Done |
| FR-30 monitoring | Done; runs only while the app is running |

Look-alike checks compare domains seen in complaints or on a list. Add genuine brand domains to the
whitelist so copies of them are flagged.

Website safety: all browser traffic passes through a local guard that refuses private and local
addresses, including after redirects. Only GET, HEAD and OPTIONS requests are allowed, downloads
are off and each visit starts with no cookies. The browser is not yet run in a container. Suspect
sites see this machine's public IP address, so ask the organisers which network to use.

The app is for local use on 127.0.0.1. It has no HTTPS and no login rate limit yet.
