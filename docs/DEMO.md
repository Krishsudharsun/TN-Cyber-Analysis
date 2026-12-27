# Demo script (about 8 minutes)

## Before

Use a fresh data folder so earlier uploads do not show as duplicates. In PowerShell, from the
project folder:

    $env:CP_DATA_DIR = "$PWD\demo-data"
    $env:CP_ADMIN_PASSWORD = "<choose one, 8+ characters>"
    $env:CP_ALLOW_HOSTS = "127.0.0.1:8765"
    powershell -ExecutionPolicy Bypass -File .\start.ps1 -Mock

In a second window, start the local test scam page:

    .\.venv\Scripts\python.exe samples\demo_site.py

`CP_ALLOW_HOSTS` lets the app open this one private test page. Do not set it for real work.
If the mock AI is used, say so during the demo.

## Steps

1. **Upload** `samples/ncrp_sample.csv`: column mapping, one duplicate skipped, one bad row.
2. **Indicators**: hidden forms such as `hxxps://...[.]xyz` became one domain with several
   complaints. Open it to show the look-alike domain.
3. **Upload** `samples/demo_site_complaint.csv`, then open the `http://127.0.0.1:8765` indicator.
4. **Visit website**: screenshot, forms, claims, payment ID. Press **Verify** on the screenshot hash.
5. **Risk**: show the weight and reason for each flag.
6. **Create notice draft** is disabled. Save a review (Accept), create the draft, download the PDF.
7. **Monitor this**. Open `http://127.0.0.1:8765/_change` in another tab, then on **Monitoring**
   press **Check now**: the alert shows the old and new payment ID.
8. **Complaints > Export XLSX**.
9. **Safety**: in Settings show the audit log; explain that private addresses are refused.

## Questions to expect

- *Why is the demo page only Medium?* Flags marked "proposed" are placeholders and lower the
  percentage when not found. Agree the real flag list and switch the rest off.
- *Is the notice wording final?* No. It is a placeholder until an approved template is entered.

## Still to confirm with the organisers

Sample NCRP column format; authorised blacklist sources; approved notice template; whether internet
lookups are allowed; demo hardware; whether the 6B parameter limit is per model or in total; the 16
payment red flags in section (g).
