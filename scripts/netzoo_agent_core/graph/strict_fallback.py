"""Strict tool schemas, with a plain retry when the provider refuses them (2026-11-27).

Particle AI (particle-ai/particle-1) refused the capability check's strict function declaration with
`unsupported_strict_tool_schema` ("ambiguous, unsupported, or exceeds the validation limits") at 1,348 enum values and
again at the compact 363, so a confirmed data turn was answered "The LLM router was unavailable". The same call
without strict mode returned a reply that validates against the same schema. Every caller still validates the reply
with its pydantic schema, so dropping the provider's own strict decoding loosens nothing it relies on.

A model whose provider refused once is asked without strict mode for the rest of the process.
"""

from __future__ import annotations

STRICT_REFUSED: set[str] = set()
"""Model names whose provider refused a strict tool schema in this process."""

_REFUSALS = ("unsupported_strict_tool_schema", "strict function declaration")


def strict_refused(error: BaseException) -> bool:
    """Whether the provider refused the strict schema. The app container's openai SDK says only "Error code: 400 -
    Provider returned error"; the refusal code is in the error's body (metadata.provider_error_code), so the body of
    the error and of what it wraps is read too."""
    import json

    seen, texts, current = set(), [], error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        texts.append(str(current))
        if (body := getattr(current, "body", None)) is not None:
            texts.append(json.dumps(body, default=str))
        current = current.__cause__ or current.__context__
    return any(word in text for text in texts for word in _REFUSALS)


class _StructuredCall:
    def __init__(self, llm, schema):
        self.llm, self.schema = llm, schema

    def _adapter(self, strict: bool):
        return self.llm.with_structured_output(self.schema, method="function_calling", include_raw=True, strict=strict)

    def invoke(self, *args, **kwargs):
        key = str(getattr(self.llm, "model_name", None) or getattr(self.llm, "model", None) or "")
        if not key or key not in STRICT_REFUSED:
            try:
                return self._adapter(True).invoke(*args, **kwargs)
            except Exception as error:  # noqa: BLE001 - only a strict-schema refusal is retried
                if not strict_refused(error):
                    raise
                if key:
                    STRICT_REFUSED.add(key)
        return self._adapter(False).invoke(*args, **kwargs)


def structured(llm, schema):
    """`llm.with_structured_output(schema, method="function_calling", include_raw=True, strict=True)`, retried once
    without strict mode when the provider refuses the strict schema."""
    return _StructuredCall(llm, schema)
