"""Google Gemini implementation of LLMProvider using the google-genai SDK."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from aura.providers.llm.base import (
    CostTracker,
    EmbeddingResult,
    LLMProvider,
    LLMResult,
    ProviderConfigurationError,
    ProviderError,
    UsageStats,
)

T = TypeVar("T", bound=BaseModel)

# Approximate per-1M-token USD pricing for common Gemini models.
_MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-flash-lite": (0.075, 0.30),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
    "text-embedding-004": (0.025, 0.0),
}


def _estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    in_rate, out_rate = _MODEL_PRICING_PER_1M.get(model, (0.15, 0.60))
    return (input_tokens * in_rate + output_tokens * out_rate) / 1_000_000.0


def _sanitize_json_schema(node: object) -> object:
    """Convert Pydantic JSON Schema keywords (e.g. exclusiveMinimum) into Gemini-supported ones."""
    if isinstance(node, list):
        return [_sanitize_json_schema(item) for item in node]
    if isinstance(node, dict):
        cleaned: dict[str, object] = {}
        for k, v in node.items():
            if k == "exclusiveMinimum" and "minimum" not in node:
                cleaned["minimum"] = v
            elif k == "exclusiveMaximum" and "maximum" not in node:
                cleaned["maximum"] = v
            elif k in ("exclusiveMinimum", "exclusiveMaximum", "default"):
                continue
            else:
                cleaned[k] = _sanitize_json_schema(v)
        return cleaned
    return node


class GeminiProvider(LLMProvider):
    """Gemini-backed LLMProvider implementation."""

    def __init__(
        self,
        api_key: str | None,
        model: str = "gemini-2.5-flash",
        embed_model: str = "text-embedding-004",
        cost_tracker: CostTracker | None = None,
    ) -> None:
        if not api_key:
            raise ProviderConfigurationError(
                "GEMINI_API_KEY is missing. Set GEMINI_API_KEY in your environment or .env file."
            )
        self.model = model
        self.embed_model = embed_model
        self.cost_tracker = cost_tracker or CostTracker()
        self._client = genai.Client(api_key=api_key)

    def _extract_usage(self, response: object, model: str, operation: str) -> UsageStats:
        meta = getattr(response, "usage_metadata", None)
        input_tokens = int(getattr(meta, "prompt_token_count", 0) or 0)
        output_tokens = int(getattr(meta, "candidates_token_count", 0) or 0)
        total_tokens = int(getattr(meta, "total_token_count", 0) or (input_tokens + output_tokens))
        cost_usd = _estimate_cost(model, input_tokens, output_tokens)
        stats = UsageStats(
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            cost_usd=cost_usd,
            operation=operation,
        )
        self.cost_tracker.add(stats)
        return stats

    def _call_structured(
        self,
        contents: list[object] | str,
        response_schema: type[T],
        *,
        system_instruction: str | None,
        operation: str,
    ) -> LLMResult[T]:
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_json_schema=_sanitize_json_schema(response_schema.model_json_schema()),
            temperature=0.2,
            system_instruction=system_instruction,
        )
        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )
        except Exception as exc:  # pragma: no cover - network/SDK errors
            raise ProviderError(f"Gemini {operation} failed: {exc}") from exc

        usage = self._extract_usage(response, self.model, operation)
        raw_text = getattr(response, "text", None)
        if not raw_text:
            raise ProviderError(f"Gemini {operation} returned an empty response")

        try:
            parsed = response_schema.model_validate_json(raw_text)
        except Exception as exc:
            raise ProviderError(
                f"Gemini {operation} returned invalid JSON for {response_schema.__name__}: {exc}"
            ) from exc

        return LLMResult(data=parsed, usage=usage)

    def analyze_media(
        self,
        images: list[Path],
        prompt: str,
        response_schema: type[T],
        *,
        system_instruction: str | None = None,
    ) -> LLMResult[T]:
        if not images:
            raise ValueError("analyze_media requires at least one image path")
        parts: list[object] = []
        for img_path in images:
            mime_type, _ = mimetypes.guess_type(str(img_path))
            parts.append(
                types.Part.from_bytes(
                    data=img_path.read_bytes(),
                    mime_type=mime_type or "image/jpeg",
                )
            )
        parts.append(prompt)
        return self._call_structured(
            parts,
            response_schema,
            system_instruction=system_instruction,
            operation="analyze_media",
        )

    def generate_structured(
        self,
        prompt: str,
        response_schema: type[T],
        *,
        system_instruction: str | None = None,
    ) -> LLMResult[T]:
        return self._call_structured(
            prompt,
            response_schema,
            system_instruction=system_instruction,
            operation="generate_structured",
        )

    def embed(self, texts: list[str]) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(
                vectors=[],
                usage=UsageStats(model=self.embed_model, operation="embed"),
            )
        try:
            response = self._client.models.embed_content(
                model=self.embed_model,
                contents=texts,
            )
        except Exception as exc:  # pragma: no cover - network/SDK errors
            raise ProviderError(f"Gemini embed failed: {exc}") from exc

        embeddings = getattr(response, "embeddings", None) or []
        vectors = [list(getattr(item, "values", [])) for item in embeddings]
        approx_tokens = sum(max(1, len(t) // 4) for t in texts)
        stats = UsageStats(
            model=self.embed_model,
            input_tokens=approx_tokens,
            output_tokens=0,
            total_tokens=approx_tokens,
            cost_usd=_estimate_cost(self.embed_model, approx_tokens, 0),
            operation="embed",
        )
        self.cost_tracker.add(stats)
        return EmbeddingResult(vectors=vectors, usage=stats)
