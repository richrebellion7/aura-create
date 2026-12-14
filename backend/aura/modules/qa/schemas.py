"""Automated QA schemas for rendered MP4 verification (Section 11)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class QACheckResult(BaseModel):
    name: str
    passed: bool
    severity: Literal["error", "warning"] = "error"
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class QAReport(BaseModel):
    passed: bool
    output_path: str
    preset: str
    duration_s: float = Field(ge=0.0)
    width: int = Field(ge=0)
    height: int = Field(ge=0)
    fps: float = Field(ge=0.0)
    video_codec: str = "unknown"
    audio_codec: str | None = None
    integrated_lufs: float | None = None
    cut_on_beat_ratio: float | None = None
    checks: list[QACheckResult] = Field(default_factory=list)
