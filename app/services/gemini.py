import asyncio
import json
import logging
import os
import re
from typing import Any, Dict

import google.generativeai as genai
from google.api_core import exceptions as google_exceptions

logger = logging.getLogger(__name__)

_model = None


class GeminiError(Exception):
    pass


def _build_model() -> genai.GenerativeModel:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GeminiError("GEMINI_API_KEY is not configured")

    genai.configure(api_key=api_key)

    return genai.GenerativeModel(
        model_name="gemini-1.5-flash",
        generation_config=genai.types.GenerationConfig(
            temperature=0.3,
            response_mime_type="application/json",
        ),
    )


def _get_model() -> genai.GenerativeModel:
    global _model
    if _model is None:
        _model = _build_model()
    return _model


def _clean_response(text: str) -> str:
    text = text.strip()
    # Strip ```json ... ``` or ``` ... ``` wrappers that some models emit
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


async def call_gemini(prompt: str, timeout: float = 30.0) -> Dict[str, Any]:
    """Call Gemini and return parsed JSON. Raises GeminiError on any failure."""
    loop = asyncio.get_event_loop()

    def _sync_call() -> genai.types.GenerateContentResponse:
        return _get_model().generate_content(prompt)

    try:
        response: genai.types.GenerateContentResponse = await asyncio.wait_for(
            loop.run_in_executor(None, _sync_call),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        raise GeminiError("Gemini request timed out")
    except GeminiError:
        raise
    except google_exceptions.PermissionDenied as e:
        logger.error("Gemini API key rejected: %s", e)
        raise GeminiError("Invalid API key")
    except google_exceptions.ResourceExhausted as e:
        logger.warning("Gemini quota exceeded: %s", e)
        raise GeminiError("Gemini quota exceeded")
    except google_exceptions.GoogleAPIError as e:
        logger.error("Gemini API error: %s", e)
        raise GeminiError(f"Gemini API error: {e}")
    except Exception as e:
        logger.error("Unexpected Gemini error: %s", e)
        raise GeminiError(f"Unexpected error calling Gemini: {e}")

    # Safety / empty response checks
    if not response.candidates:
        raise GeminiError("Gemini returned no candidates (possibly blocked by safety filters)")

    try:
        raw_text = response.text
    except Exception:
        raise GeminiError("Gemini response has no text (possibly blocked)")

    if not raw_text or not raw_text.strip():
        raise GeminiError("Gemini returned an empty response")

    cleaned = _clean_response(raw_text)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        logger.error("JSON decode error — raw response: %.300s", cleaned)
        raise GeminiError(f"Gemini response is not valid JSON: {e}")
