# Testing

Run everything:

    cd backend && python -m pytest -q
    cd frontend && npm run typecheck && npm run lint && npm run build

## SRS section 9 acceptance tests

All use made-up data and local test pages.

| SRS test | Expected result | Automated test |
|---|---|---|
| Upload sample file with repeated domain | One record, linked to both complaints | test_repeated_domain_is_one_record_with_both_complaints |
| Dead or CAPTCHA-protected URL | Failure reason recorded | test_failure_reasons |
| URL redirecting to a private address | Blocked and logged | test_redirect_to_private_address_is_blocked (blocking; the audit entry is not asserted) |
| Change a risk weight | New score with new rule version | test_changing_a_weight_rescores_with_a_new_version |
| Generate notice before review | Not allowed | test_no_notice_until_verified |
| AI service switched off | App keeps working; item can be rerun | test_ai_off_keeps_working_and_can_rerun |

## Speed (NFR-07)

Measured once on the build machine with AI off and 1,000 made-up rows: loading took 3.2 s, each
screen's data under 0.1 s and the XLSX export 1.0 s. Screen drawing in the browser is not included,
and no websites had been visited. Measure again on the demo machine.

## Not tested

- The real Team A agent (only the mock and test stand-ins)
- Domain lookups against the live internet
- PostgreSQL, and running the browser in a container
- `start.ps1` (there was no PowerShell on the build machine)
