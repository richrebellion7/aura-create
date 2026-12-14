"""Abstract LLMProvider interface and usage/cost tracking."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class ProviderError(RuntimeError):
    """Base error raised by LLM providers."""


class ProviderConfigurationError(ProviderError):
    """Raised when required provider credentials or configuration are missing."""


@dataclass(frozen=True)
class UsageStats:
    """Token usage and estimated cost for a single AI call."""

    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    operation: str = ""


@dataclass
class CostTracker:
    """Accumulates AI token usage and USD cost across a pipeline run."""

    records: list[UsageStats] = field(default_factory=list)

    def add(self, stats: UsageStats) -> None:
        self.records.append(stats)

    @property
    def total_input_tokens(self) -> int:
        return sum(r.input_tokens for r in self.records)

    @property
    def total_output_tokens(self) -> int:
        return sum(r.output_tokens for r in self.records)

    @property
    def total_tokens(self) -> int:
        return sum(r.total_tokens for r in self.records)

    @property
    def total_cost_usd(self) -> float:
        return round(sum(r.cost_usd for r in self.records), 8)

    def summary(self) -> dict[str, object]:
        return {
            "calls": len(self.records),
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "total_tokens": self.total_tokens,
            "total_cost_usd": self.total_cost_usd,
        }


@dataclass(frozen=True)
class LLMResult(Generic[T]):
    """Validated structured response together with usage stats."""

    data: T
    usage: UsageStats


@dataclass(frozen=True)
class EmbeddingResult:
    """Embedding vectors together with usage stats."""

    vectors: list[list[float]]
    usage: UsageStats


class LLMProvider(ABC):
    """Provider boundary for all AI calls. No SDK imports outside providers/."""

    cost_tracker: CostTracker

    @abstractmethod
    def analyze_media(
        self,
        images: list[Path],
        prompt: str,
        response_schema: type[T],
        *,
        system_instruction: str | None = None,
    ) -> LLMResult[T]:
        """Inspect sampled image frames and return a schema-validated model."""

    @abstractmethod
    def generate_structured(
        self,
        prompt: str,
        response_schema: type[T],
        *,
        system_instruction: str | None = None,
    ) -> LLMResult[T]:
        """Generate a schema-validated structured object from text prompts."""

    @abstractmethod
    def embed(self, texts: list[str]) -> EmbeddingResult:
        """Compute embedding vectors for one or more strings."""
