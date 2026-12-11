import json

import httpx

from docflow import llm
from docflow.config import ModelTier
from docflow.jsonspans import field_confidence, leaf_spans
from docflow.schemas import Invoice, strict_json_schema


def test_leaf_spans():
    s = '{"a": "x", "b": [{"c": 1.5}, {"c": null}], "d": {"e": true}}'
    sp = leaf_spans(s)
    assert s[slice(*sp["a"])] == "x"
    assert s[slice(*sp["b[0].c"])] == "1.5"
    assert s[slice(*sp["b[1].c"])] == "null"
    assert s[slice(*sp["d.e"])] == "true"


def test_field_confidence_takes_min_token_prob():
    content = '{"total": 123.45, "currency": "EUR"}'
    toks = ['{"', "total", '":', " ", "123", ".", "45", ',', ' "', "currency", '":', ' "', "EUR", '"}']
    lps = [0.0] * len(toks)
    lps[5] = -0.9  # uncertain decimal point
    conf = field_confidence(content, [{"token": t, "logprob": lp} for t, lp in zip(toks, lps)])
    assert 0.39 < conf["total"] < 0.42
    assert conf["currency"] == 1.0


def test_strict_schema_shape():
    s = strict_json_schema(Invoice)
    assert s["additionalProperties"] is False and set(s["required"]) == set(s["properties"])
    li = s["properties"]["line_items"]["items"]
    assert li["additionalProperties"] is False and "$ref" not in json.dumps(s)


def test_openai_compatible_call_repairs_invalid_json(monkeypatch):
    """Fake an OpenAI-compatible server (what Ollama / OpenRouter / vLLM expose)."""
    calls = []
    good = json.dumps({"vendor_name": "ACME", "total": 10.0, "currency": "EUR", "line_items": []})

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        calls.append(body)
        assert body["response_format"]["type"] == "json_schema"
        assert body["messages"][1]["content"][1]["type"] == "image_url"
        content = "Sure! {not json" if len(calls) == 1 else good
        toks = [{"token": c, "logprob": -0.01} for c in content]
        return httpx.Response(200, json={"choices": [{"message": {"content": content}, "logprobs": {"content": toks}}],
                                         "usage": {"prompt_tokens": 1000, "completion_tokens": 50}})

    real = httpx.Client
    monkeypatch.setattr(llm.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    tier = ModelTier(name="t", base_url="http://x/v1", model="m", price_in=0.2, price_out=0.6, logprobs=True)
    r = llm.chat_json(tier, "sys", "user", ["data:image/jpeg;base64,AAA"], Invoice, strict_json_schema(Invoice))
    assert len(calls) == 2  # one repair turn
    assert r.data["vendor_name"] == "ACME" and r.tokens_in == 2000
    assert abs(r.cost_usd - (2000 * 0.2 + 100 * 0.6) / 1e6) < 1e-12
    assert r.field_conf["total"] > 0.98
