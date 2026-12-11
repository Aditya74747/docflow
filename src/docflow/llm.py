"""One client for every model backend.

Ollama, OpenRouter, vLLM, LM Studio, llama.cpp server, Together, OpenAI ... all expose
`POST /v1/chat/completions` with image_url content parts and `response_format`. So the
pipeline only knows about a ModelTier (base_url + model + price) and swapping a local
model for an API model is a config change, not a code change.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

import httpx
from pydantic import BaseModel, ValidationError

from .config import ModelTier
from .jsonspans import field_confidence


@dataclass
class LLMResult:
    data: dict
    raw: str
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    cost_usd: float = 0.0
    field_conf: dict[str, float] = field(default_factory=dict)
    model: str = ""
    tier: str = ""


class LLMError(RuntimeError):
    pass


def _cost(tier: ModelTier, tin: int, tout: int, latency_ms: int) -> float:
    if tier.price_in or tier.price_out:
        return (tin * tier.price_in + tout * tier.price_out) / 1_000_000
    # self-hosted: amortised GPU time
    return tier.gpu_cost_per_hour * latency_ms / 3_600_000


def _strip_fences(s: str) -> str:
    s = s.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s[3:]
        s = s.rsplit("```", 1)[0]
    # some models wrap JSON in prose; take the outermost object
    a, b = s.find("{"), s.rfind("}")
    return s[a : b + 1] if a >= 0 and b > a else s


def chat_json(
    tier: ModelTier,
    system: str,
    user_text: str,
    images: list[str],
    schema_model: type[BaseModel],
    json_schema: dict,
    max_tokens: int = 2048,
    retries: int = 1,
) -> LLMResult:
    """Call the model and return output that is guaranteed to parse into `schema_model`."""
    content = [{"type": "text", "text": user_text}] + [
        {"type": "image_url", "image_url": {"url": u}} for u in images
    ]
    messages = [{"role": "system", "content": system}, {"role": "user", "content": content}]
    body: dict = {"model": tier.model, "temperature": 0, "max_tokens": max_tokens}
    if tier.structured == "json_schema":
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": schema_model.__name__, "schema": json_schema, "strict": True},
        }
    else:
        body["response_format"] = {"type": "json_object"}
        messages[0]["content"] += "\nReturn ONLY JSON matching this schema:\n" + json.dumps(json_schema)
    if tier.logprobs:
        body["logprobs"] = True
    if "openrouter.ai" in tier.base_url:
        # only route to providers that actually honour response_format
        body["provider"] = {"require_parameters": True}

    headers = {"Authorization": f"Bearer {tier.api_key}"}
    url = tier.base_url.rstrip("/") + "/chat/completions"
    tin = tout = 0
    t0 = time.perf_counter()
    last_err = ""
    with httpx.Client(timeout=tier.timeout_s) as client:
        for _attempt in range(retries + 1):
            r = client.post(url, json=body | {"messages": messages}, headers=headers)
            if r.status_code >= 400:
                raise LLMError(f"{tier.name}: HTTP {r.status_code}: {r.text[:500]}")
            resp = r.json()
            usage = resp.get("usage") or {}
            tin += int(usage.get("prompt_tokens") or 0)
            tout += int(usage.get("completion_tokens") or 0)
            choice = resp["choices"][0]
            raw = choice["message"].get("content") or ""
            try:
                data = json.loads(_strip_fences(raw))
                parsed = schema_model.model_validate(data)
            except (json.JSONDecodeError, ValidationError) as e:
                last_err = str(e)[:800]
                # repair turn: show the model its output and the error
                messages = messages + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": f"That was not valid for the schema: {last_err}\nReturn corrected JSON only."},
                ]
                continue
            lp = ((choice.get("logprobs") or {}).get("content")) or []
            latency = int((time.perf_counter() - t0) * 1000)
            return LLMResult(
                data=parsed.model_dump(),
                raw=raw,
                tokens_in=tin,
                tokens_out=tout,
                latency_ms=latency,
                cost_usd=_cost(tier, tin, tout, latency),
                field_conf=field_confidence(_strip_fences(raw), lp) if lp else {},
                model=tier.model,
                tier=tier.name,
            )
    raise LLMError(f"{tier.name}: invalid JSON after {retries + 1} attempts: {last_err}")
