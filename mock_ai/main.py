"""Stand-in for the Team A service. Returns sample JSON that follows the contract.

Run:  uvicorn main:app --port 8000        (from this folder)
Set MOCK_AI_BUSY=1 to test how Team B behaves when the model is busy.
"""
import os
import re
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import contract  # noqa: E402

MODEL = contract.ModelInfo(name="mock", version="0.1")
app = FastAPI(title="Team A mock AI service")


@app.middleware("http")
async def busy(request, call_next):  # type: ignore[no-untyped-def]
    if os.getenv("MOCK_AI_BUSY") == "1":
        error = {"error": {"code": "MODEL_BUSY", "message": "Try again"}}
        return JSONResponse(error, status_code=503)
    return await call_next(request)


@app.get("/health")
def health() -> contract.HealthResponse:
    return contract.HealthResponse(status="ok", models=[MODEL])


@app.post("/extract")
def extract(request: contract.ExtractRequest) -> contract.ExtractResponse:
    # Imitates a contextual find that regex misses: "telegram user abc_123" without "@".
    found = [
        contract.ExtractedIndicator(type="telegram", value=m.group(1), context=m.group())
        for m in re.finditer(r"telegram (?:user|group) (\w{5,32})", request.text, re.I)
    ]
    return contract.ExtractResponse(indicators=found, model=MODEL)


@app.post("/classify")
def classify(request: contract.ClassifyRequest) -> contract.ClassifyResponse:
    # A crude stand-in: it only looks for one phrase.
    match = re.search(r"double your money[^.\n]*", request.page_text, re.I)
    if not match:
        return contract.ClassifyResponse(
            website_type="Other", fraud_type="Other", confidence=0.3, red_flags=[],
            reasons=["The mock service found nothing it recognises"], model=MODEL)
    return contract.ClassifyResponse(
        website_type="Fake investment/trading website",
        fraud_type="Investment fraud",
        confidence=0.82,
        red_flags=[contract.RedFlag(code="UNREALISTIC_RETURN", evidence=match.group())],
        reasons=["Promises unrealistic returns"],
        model=MODEL,
    )


@app.post("/ocr")
def ocr(_: contract.OcrRequest) -> contract.OcrResponse:
    # The mock cannot read images; returning invented text would pollute the findings.
    return contract.OcrResponse(text="", model=MODEL)


@app.post("/similar")
def similar(request: contract.SimilarRequest) -> contract.SimilarResponse:
    words = set(request.text.lower().split())
    matches = []
    for candidate in request.candidates:
        other = set(candidate.text.lower().split())
        score = len(words & other) / len(words | other) if words | other else 0.0
        matches.append(contract.Match(id=candidate.id, similarity=round(score, 3)))
    return contract.SimilarResponse(matches=matches, model=MODEL)
