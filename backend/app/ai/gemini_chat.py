"""Farm assistant conversation through Google Gemini (function calling), using the Google AI Studio key
already configured for Plant Doctor. Mirrors the Claude assistant: same system prompt, same read-only tools."""
import json
import logging
import time
from typing import Callable

import httpx

from app.ai import gemini
from app.ai.gemini_vision import GEMINI_API_URL, RETIRED_MODEL_MAP
from app.core.config import get_settings

log = logging.getLogger("agrimind.gemini_chat")

# Tried in order after the configured model. Kept to fast models: a model that does not answer within
# REQUEST_TIMEOUT is skipped straight away so the farmer is not left waiting.
CHAT_FALLBACK_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite"]
REQUEST_TIMEOUT = 45.0


class GeminiAuthError(Exception):
    """The API key was rejected."""


class GeminiUnavailable(Exception):
    """Gemini could not answer (network, quota, all models failing)."""


class GeminiRateLimited(GeminiUnavailable):
    pass


def _declarations(tools: list[dict]) -> list[dict]:
    """Anthropic-style tool definitions -> Gemini functionDeclarations."""
    out = []
    for t in tools:
        d = {"name": t["name"], "description": t["description"]}
        schema = t.get("input_schema") or {}
        if schema.get("properties"):
            params = {"type": "object", "properties": schema["properties"]}
            if schema.get("required"):
                params["required"] = schema["required"]
            d["parameters"] = params
        out.append(d)
    return out


def _models() -> list[str]:
    s = get_settings()
    first = (s.assistant_gemini_model or s.gemini_model or "gemini-3.5-flash-lite").removeprefix("models/")
    first = RETIRED_MODEL_MAP.get(first, first)
    return [first] + [m for m in CHAT_FALLBACK_MODELS if m != first]


def _post(payload: dict, models: list[str] | None = None) -> dict:
    key = gemini.get_api_key()
    if not key:
        raise GeminiAuthError("no key")
    last = "no model answered"
    for model in (models or _models()):
        for attempt in range(2):
            try:
                with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
                    resp = client.post(GEMINI_API_URL.format(model=model), headers={"x-goog-api-key": key}, json=payload)
            except httpx.TimeoutException:
                log.warning("Gemini model %s did not answer within %ss, trying the next one", model, REQUEST_TIMEOUT)
                last = f"model {model} timed out"
                break
            except httpx.RequestError as e:
                last = f"network error: {e}"
                time.sleep(1.0 * (attempt + 1))
                continue
            if resp.status_code in (401, 403) or (resp.status_code == 400 and "API_KEY_INVALID" in resp.text):
                raise GeminiAuthError(resp.text[:200])
            if resp.status_code in (429, 503):
                last = f"HTTP {resp.status_code}"
                time.sleep(1.5 * (attempt + 1))
                continue
            if resp.status_code == 404:
                log.warning("Gemini model %s not found, trying the next one", model)
                last = f"model {model} not found"
                break
            if resp.is_error:
                log.warning("Gemini chat error HTTP %s on %s: %s", resp.status_code, model, resp.text[:300])
                last = f"HTTP {resp.status_code}"
                break
            return resp.json()
    if last.startswith("HTTP 429"):
        raise GeminiRateLimited(last)
    raise GeminiUnavailable(last)


def chat(system_prompt: str, tools: list[dict], history: list[dict], run_tool: Callable[[str, dict], tuple[str, bool]],
         max_rounds: int = 6, models: list[str] | None = None, temperature: float = 0.4) -> tuple[str, list[str], bool]:
    """Runs the tool loop. history: [{"role": "user"|"assistant", "content": str}].
    Returns (reply text, tools used, refused)."""
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in history]
    payload_base = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "tools": [{"functionDeclarations": _declarations(tools)}],
        "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
        # Flash models spend part of the budget on internal reasoning, so leave room for the visible answer.
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 8192},
    }
    used: list[str] = []
    for _ in range(max_rounds):
        payload = {**payload_base, "contents": contents}
        data = _post(payload, models) if models else _post(payload)
        cands = data.get("candidates") or []
        if not cands:
            if (data.get("promptFeedback") or {}).get("blockReason"):
                return "", used, True
            raise GeminiUnavailable("no candidates")
        cand = cands[0]
        if cand.get("finishReason") in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
            return "", used, True
        content = cand.get("content") or {}
        parts = content.get("parts") or []
        calls = [p["functionCall"] for p in parts if p.get("functionCall")]
        if not calls:
            text = "\n".join(p["text"] for p in parts if p.get("text") and not p.get("thought")).strip()
            return text, used, False
        # Keep the model turn exactly as returned (it may carry thought signatures the API needs back).
        contents.append({"role": "model", "parts": parts})
        responses = []
        for call in calls:
            name = call.get("name", "")
            used.append(name)
            result, is_error = run_tool(name, call.get("args") or {})
            try:
                value = json.loads(result)
            except (TypeError, ValueError):
                value = result
            responses.append({"functionResponse": {"name": name, "response": {"error": value} if is_error else {"result": value}}})
        contents.append({"role": "user", "parts": responses})
    return "", used, False
