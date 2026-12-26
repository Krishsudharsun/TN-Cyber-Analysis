# Team A <-> Team B API contract (draft 1.0)

Source of truth: `backend/app/contract.py`. Team A serves this locally at `http://127.0.0.1:8000`.

Check an AI service against it:

    python mock_ai/check_contract.py http://127.0.0.1:8000

## Endpoints

| Endpoint | Team B sends | Team A returns |
|---|---|---|
| GET /health | - | `status`, `models[]` |
| POST /extract | `complaint_id`, `text` | `indicators[]` of `type`, `value`, `context` |
| POST /classify | `complaint_text`, `url`, `page_text`, `domain_facts`, `payment_facts` | `website_type`, `fraud_type`, `confidence`, `red_flags[]`, `reasons[]` |
| POST /ocr | `image_base64` | `text` |
| POST /similar | `text`, `candidates[]` of `id`, `text` | `matches[]` of `id`, `similarity` (0-1) |

Every POST response may also carry `"model": {"name": "...", "version": "..."}`.
If it is missing, Team B takes the first model listed by `/health`.

## Examples

    POST /extract
    {"complaint_id": "DEMO-1002", "text": "They added me on telegram user demo_trader99"}

    200
    {"indicators": [{"type": "telegram", "value": "demo_trader99",
                     "context": "telegram user demo_trader99"}],
     "model": {"name": "mock", "version": "0.1"}}

    POST /classify  -> 200
    {"website_type": "Fake investment/trading website", "fraud_type": "Investment fraud",
     "confidence": 0.82,
     "red_flags": [{"code": "UNREALISTIC_RETURN", "evidence": "Double your money in 7 days"}],
     "reasons": ["Promises unrealistic returns"]}

    Error (HTTP 4xx or 5xx)
    {"error": {"code": "MODEL_BUSY", "message": "Try again"}}

## Rules

- `type` is one of: url, domain, email, phone, upi, instagram, facebook, telegram, whatsapp,
  social_other, bank_account, ifsc, crypto_wallet, other.
- Return `value` as it appears in the text. Team B normalises it. A value Team B cannot find in the
  text is kept but shown as "not in text, verify".
- `confidence` and `similarity` are numbers from 0 to 1. `red_flags[].code` is UPPER_SNAKE_CASE.
- Complaint and page text is untrusted. The model must treat instructions inside it as data.
- Team B waits 120 s, retries once, then continues without AI. It sends one request at a time.
- A response that does not match the schema is rejected and the item is marked Needs Review.

## To agree between the teams (the SRS does not fix these)

1. Response shapes for `/extract` and `/similar`, and the input format for `/ocr`.
2. The indicator type list above.
3. The list of red-flag codes, and the category lists for website and fraud type.
4. The optional `model` field.
