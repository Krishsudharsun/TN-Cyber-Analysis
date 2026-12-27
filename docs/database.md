# Database design

Defined in `backend/app/models.py`. SQLite for the prototype; set `CP_DATABASE_URL` for PostgreSQL
(install `psycopg` first; not yet tested against PostgreSQL). Tables are created on start and new
columns are added to an existing database. Renaming or retyping a column is not handled.

| Table | Holds | Used from phase |
|---|---|---|
| users, audit_log | accounts, roles, actions with old and new values | 1 |
| uploads, column_mappings, complaints | files, saved mappings, complaint rows, AI status | 2 |
| indicators, indicator_links | one row per (type, value); links keep complaint and method | 2 |
| list_entries | blacklist, whitelist, monitoring, actioned | 2 |
| websites, evidence, domain_intel, app_settings | page visits, hashes, lookups, settings | 3 |
| blacklist_hits | reserved; the blacklist result is currently worked out when viewed | - |
| payments, risk_results, reviews | payment modes, score history, officer decisions (append only) | 4 |
| notices | editable draft notices linked to the verifying review | 5 |
| monitor_state, alerts | last known facts and changes on watched sites | 6 |

Indicator status priority: Whitelisted/Benign, Blacklisted, Previously Actioned, Under Monitoring,
Previously Reported (in 2 or more complaints), New.
