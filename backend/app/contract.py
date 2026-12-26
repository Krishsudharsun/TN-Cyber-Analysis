"""Team A <-> Team B interface (SRS section 5).

This file is the single source of truth. The mock service, the real AI agent and the
Team B client must all agree with it.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IndicatorType = Literal[
    "url", "domain", "email", "phone", "upi", "instagram", "facebook", "telegram",
    "whatsapp", "social_other", "bank_account", "ifsc", "crypto_wallet", "other",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="ignore", protected_namespaces=())


class ModelInfo(Strict):
    name: str
    version: str


class ExtractRequest(Strict):
    complaint_id: str
    text: str


class ExtractedIndicator(Strict):
    type: IndicatorType
    value: str = Field(min_length=1, max_length=2048)
    context: str = ""


class ExtractResponse(Strict):
    indicators: list[ExtractedIndicator]
    model: ModelInfo | None = None


class ClassifyRequest(Strict):
    complaint_text: str
    url: str
    page_text: str
    domain_facts: dict = Field(default_factory=dict)
    payment_facts: dict = Field(default_factory=dict)


class RedFlag(Strict):
    code: str = Field(pattern=r"^[A-Z0-9_]+$")
    evidence: str


class ClassifyResponse(Strict):
    website_type: str
    fraud_type: str
    confidence: float = Field(ge=0, le=1)
    red_flags: list[RedFlag]
    reasons: list[str]
    model: ModelInfo | None = None


class OcrRequest(Strict):
    image_base64: str


class OcrResponse(Strict):
    text: str
    model: ModelInfo | None = None


class Candidate(Strict):
    id: str
    text: str


class SimilarRequest(Strict):
    text: str
    candidates: list[Candidate]


class Match(Strict):
    id: str
    similarity: float = Field(ge=0, le=1)


class SimilarResponse(Strict):
    matches: list[Match]
    model: ModelInfo | None = None


class HealthResponse(Strict):
    status: str
    models: list[ModelInfo] = Field(default_factory=list)


class ErrorBody(Strict):
    code: str
    message: str


class ErrorResponse(Strict):
    error: ErrorBody
