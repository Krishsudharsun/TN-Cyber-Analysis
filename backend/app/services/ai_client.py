"""Calls to the Team A service. The only module that talks to the AI."""
import base64
import logging
import threading
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .. import contract
from ..config import AI_TIMEOUT, AI_URL

log = logging.getLogger("ai")
_one_at_a_time = threading.Lock()  # the models share one 16 GB machine
T = TypeVar("T", bound=BaseModel)


class AIUnavailable(Exception):
    """Service is off, slow or returned an error. Safe to rerun later."""


class AIInvalid(Exception):
    """Service answered but broke the contract. Mark Needs Review."""


def _call(method: str, path: str, model: type[T], payload: BaseModel | None, timeout: float) -> T:
    last = ""
    for _attempt in range(2):  # first try plus one retry
        try:
            response = httpx.request(
                method,
                AI_URL.rstrip("/") + path,
                json=payload.model_dump() if payload else None,
                timeout=timeout,
                trust_env=False,  # never send complaint text through a proxy
            )
        except httpx.HTTPError as error:
            last = f"{type(error).__name__}: {error}"
            continue
        if response.status_code >= 400:
            last = f"HTTP {response.status_code}"
            continue
        try:
            return model.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise AIInvalid(f"{path} returned data that does not match the contract") from error
    log.warning("AI call %s failed: %s", path, last)
    raise AIUnavailable(last)


def health(timeout: float = 3) -> contract.HealthResponse:
    return _call("GET", "/health", contract.HealthResponse, None, timeout)


def extract(complaint_id: str, text: str) -> contract.ExtractResponse:
    request = contract.ExtractRequest(complaint_id=complaint_id, text=text)
    with _one_at_a_time:
        return _call("POST", "/extract", contract.ExtractResponse, request, AI_TIMEOUT)


def classify(**facts: object) -> contract.ClassifyResponse:
    request = contract.ClassifyRequest.model_validate(facts)
    with _one_at_a_time:
        return _call("POST", "/classify", contract.ClassifyResponse, request, AI_TIMEOUT)


def ocr(image: bytes) -> contract.OcrResponse:
    request = contract.OcrRequest(image_base64=base64.b64encode(image).decode())
    with _one_at_a_time:
        return _call("POST", "/ocr", contract.OcrResponse, request, AI_TIMEOUT)


def similar(text: str, candidates: list[contract.Candidate]) -> contract.SimilarResponse:
    request = contract.SimilarRequest(text=text, candidates=candidates)
    with _one_at_a_time:
        return _call("POST", "/similar", contract.SimilarResponse, request, AI_TIMEOUT)
