"""Check any AI service against the contract.

Usage:  python check_contract.py http://127.0.0.1:8000
"""
import base64
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import contract  # noqa: E402

PIXEL = base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c02"
        "0000000b4944415478da63fcff1f0003030200efa1e3b50000000049454e44ae426082"
    )
).decode()

CASES = [
    ("GET", "/health", None, contract.HealthResponse),
    ("POST", "/extract",
     contract.ExtractRequest(complaint_id="TEST-1", text="Paid to fraud@ybl via example[.]com"),
     contract.ExtractResponse),
    ("POST", "/classify",
     contract.ClassifyRequest(complaint_text="Lost money", url="http://example.com",
                              page_text="Double your money in 7 days"),
     contract.ClassifyResponse),
    ("POST", "/ocr", contract.OcrRequest(image_base64=PIXEL), contract.OcrResponse),
    ("POST", "/similar",
     contract.SimilarRequest(text="double money",
                             candidates=[contract.Candidate(id="1", text="double your money")]),
     contract.SimilarResponse),
]


def main(base: str) -> int:
    failures = 0
    for method, path, body, expected in CASES:
        try:
            response = httpx.request(
                method, base.rstrip("/") + path,
                json=body.model_dump() if body else None, timeout=120, trust_env=False,
            )
            response.raise_for_status()
            expected.model_validate(response.json())
            print(f"PASS  {method} {path}")
        except Exception as error:  # report every endpoint, then exit
            failures += 1
            print(f"FAIL  {method} {path}: {error}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"))
