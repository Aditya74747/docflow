"""Map every leaf value in a JSON string to its character span and dotted path.

Used to turn token logprobs into per-field confidence: the confidence of `total` is the
lowest token probability among the tokens that spell the value of `total`.
"""
from __future__ import annotations

import math


def leaf_spans(text: str) -> dict[str, tuple[int, int]]:
    spans: dict[str, tuple[int, int]] = {}
    i = 0
    n = len(text)

    def ws():
        nonlocal i
        while i < n and text[i] in " \t\r\n":
            i += 1

    def string() -> str:
        nonlocal i
        assert text[i] == '"'
        i += 1
        buf = []
        while text[i] != '"':
            if text[i] == "\\":
                buf.append(text[i : i + 2])
                i += 2
            else:
                buf.append(text[i])
                i += 1
        i += 1
        return "".join(buf)

    def value(path: str):
        nonlocal i
        ws()
        c = text[i]
        if c == "{":
            i += 1
            ws()
            if text[i] == "}":
                i += 1
                return
            while True:
                ws()
                key = string()
                ws()
                i += 1  # :
                value(f"{path}.{key}" if path else key)
                ws()
                if text[i] == ",":
                    i += 1
                    continue
                i += 1  # }
                return
        if c == "[":
            i += 1
            ws()
            if text[i] == "]":
                i += 1
                return
            k = 0
            while True:
                value(f"{path}[{k}]")
                k += 1
                ws()
                if text[i] == ",":
                    i += 1
                    continue
                i += 1  # ]
                return
        start = i
        if c == '"':
            string()
            spans[path] = (start + 1, i - 1)
            return
        while i < n and text[i] not in ",}] \t\r\n":
            i += 1
        spans[path] = (start, i)

    try:
        value("")
    except (IndexError, AssertionError):
        pass
    return spans


def field_confidence(content: str, token_logprobs: list[dict]) -> dict[str, float]:
    """token_logprobs: OpenAI format [{'token': str, 'logprob': float}, ...]."""
    if not token_logprobs:
        return {}
    offsets = []
    pos = 0
    for t in token_logprobs:
        tok = t.get("token", "")
        offsets.append((pos, pos + len(tok), t.get("logprob", 0.0)))
        pos += len(tok)
    joined = "".join(t.get("token", "") for t in token_logprobs)
    if joined.strip() != content.strip():
        # tokenizer output does not reproduce the content byte-for-byte (rare); give up
        return {}
    shift = len(joined) - len(joined.lstrip())
    out = {}
    for path, (a, b) in leaf_spans(content).items():
        a2, b2 = a + shift, max(b + shift, a + shift + 1)
        lps = [lp for (s, e, lp) in offsets if s < b2 and e > a2]
        if lps:
            out[path] = round(math.exp(min(lps)), 4)
    return out
