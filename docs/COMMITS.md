# Commit messages, one per phase

## Phase 1

```
feat: add AI service contract, mock service, database schema and auth

Define the Team A interface in Pydantic with a mock service and a contract
checker. Declare all SRS tables. Add scrypt password hashing, analyst and
administrator roles, and an audit log (FR-01 to FR-03).

Co-Authored-By: Claude Sonnet 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UMUKuYPuFn1ryaGXRC4o49
```

## Phase 2

```
feat: add complaint upload, indicator extraction and correlation

Load XLSX/CSV with saved column mappings, skipping duplicates and reporting
bad rows. Extract and normalise indicators by regex and AI, match them against
local lists, flag look-alike domains, and add the main screens (FR-04 to FR-11).

Co-Authored-By: Claude Sonnet 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UMUKuYPuFn1ryaGXRC4o49
```

## Phase 3

```
feat: add guarded website visits, evidence and domain intelligence

Visit pages read-only through a proxy that refuses private addresses, store
hashed evidence, and add domain, DNS and SSL lookups (off by default),
blacklist import and related-domain grouping (FR-12 to FR-20).

Co-Authored-By: Claude Sonnet 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UMUKuYPuFn1ryaGXRC4o49
```

## Phase 4

```
feat: add payment detection, risk scoring and officer review

Detect payment modes and UPI QR codes, score websites with versioned weights
and a reason per flag, show the AI classification, and keep both the AI result
and the officer decision (FR-21 to FR-28).

Co-Authored-By: Claude Sonnet 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UMUKuYPuFn1ryaGXRC4o49
```

## Phase 5

```
feat: add draft notices, record export and AI OCR and similarity

Generate editable DOCX/PDF drafts, only for verified websites. Export CSV/XLSX
with formula-injection protection. Send screenshots to /ocr, compare complaints
with /similar, allow social profiles to be reviewed, and add start.ps1
(FR-29, FR-31, NFR-06).

Co-Authored-By: Claude Sonnet 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UMUKuYPuFn1ryaGXRC4o49
```

## Phase 6

```
feat: add website monitoring with change alerts and demo material

Recheck watched sites on a configurable interval and record old and new values
for each change. Keep the officer review when nothing new can be reviewed and
require a new one when the page changes (FR-30). Add the acceptance test map
and demo script.

Co-Authored-By: Claude Sonnet 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UMUKuYPuFn1ryaGXRC4o49
```
