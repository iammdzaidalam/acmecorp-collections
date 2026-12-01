"""LLM providers. Each one turns an email into a Classification; none of them writes figures."""

import json
import logging
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from app.core.config import Settings
from app.domain.agent.classification import CLASSIFICATION_JSON_SCHEMA, Classification
from app.domain.agent.fake_classifier import classify_by_rules

logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 20.0


class LLMError(Exception):
    """This provider could not produce a valid classification."""


@dataclass(frozen=True, slots=True)
class ClassifyRequest:
    system: str
    user: str
    subject: str  # the fake provider works from the raw text, not the prompt
    body: str
    today: date


class Classifier(Protocol):
    name: str

    async def classify(self, request: ClassifyRequest) -> Classification: ...


def _parse(raw: str) -> Classification:
    try:
        return Classification.model_validate(json.loads(raw))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise LLMError("the model returned JSON that does not fit the schema") from exc


async def _post(url: str, headers: dict[str, str], body: dict[str, Any]) -> Any:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as http:
            response = await http.post(url, headers=headers, json=body)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        # The status is enough to diagnose; the body may echo the prompt, so it is not logged.
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else "network"
        raise LLMError(f"request failed ({status})") from exc


class GeminiClassifier:
    name = "gemini"

    def __init__(self, api_key: str, model: str) -> None:
        self._api_key, self._model = api_key, model

    async def classify(self, request: ClassifyRequest) -> Classification:
        data = await _post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self._model}:generateContent",
            {"x-goog-api-key": self._api_key},
            {
                "systemInstruction": {"parts": [{"text": request.system}]},
                "contents": [{"role": "user", "parts": [{"text": request.user}]}],
                "generationConfig": {
                    "temperature": 0,
                    "responseMimeType": "application/json",
                    "responseJsonSchema": CLASSIFICATION_JSON_SCHEMA,
                },
            },
        )
        try:
            return _parse(data["candidates"][0]["content"]["parts"][0]["text"])
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("unexpected response shape") from exc


class GroqClassifier:
    name = "groq"

    def __init__(self, api_key: str, model: str) -> None:
        self._api_key, self._model = api_key, model

    async def classify(self, request: ClassifyRequest) -> Classification:
        data = await _post(
            "https://api.groq.com/openai/v1/chat/completions",
            {"Authorization": f"Bearer {self._api_key}"},
            {
                "model": self._model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": request.system},
                    {"role": "user", "content": request.user},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "email_classification",
                        "strict": True,
                        "schema": CLASSIFICATION_JSON_SCHEMA,
                    },
                },
            },
        )
        try:
            return _parse(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("unexpected response shape") from exc


class FakeClassifier:
    """Keyword rules. Lets the whole app run with no API key."""

    name = "fake"

    async def classify(self, request: ClassifyRequest) -> Classification:
        return classify_by_rules(request.subject, request.body, request.today)


def build_classifiers(settings: Settings) -> list[Classifier]:
    """The configured providers in order. One without a key is left out."""
    gemini_key = settings.gemini_api_key.get_secret_value()
    groq_key = settings.groq_api_key.get_secret_value()
    chain: list[Classifier] = []
    for name in settings.csv(settings.llm_providers):
        if name == "gemini" and gemini_key:
            chain.append(GeminiClassifier(gemini_key, settings.gemini_model))
        elif name == "groq" and groq_key:
            chain.append(GroqClassifier(groq_key, settings.groq_model))
        elif name == "fake":
            chain.append(FakeClassifier())
    return chain


async def classify(chain: list[Classifier], request: ClassifyRequest) -> tuple[Classification, str]:
    """Try each provider in turn. Returns the classification and the provider that produced it."""
    for classifier in chain:
        try:
            return await classifier.classify(request), classifier.name
        except LLMError as exc:
            logger.warning("llm provider %s failed: %s", classifier.name, exc)
    raise LLMError("no LLM provider is available")
