"""Schemas for deterministic Reference Lab Style Blueprint extraction."""

from __future__ import annotations

from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class PacingStats(BaseModel):
    avg_shot_s: float = Field(gt=0.0)
    median_shot_s: float = Field(gt=0.0)
    cut_rate_curve: list[float] = Field(default_factory=list)
    hook_s: float = Field(gt=0.0)
    shot_lengths_s: list[float] = Field(default_factory=list)


class AudioStyleStats(BaseModel):
    bpm: float = Field(ge=0.0)
    cut_on_beat_ratio: float = Field(ge=0.0, le=1.0)
    energy_curve: list[float] = Field(default_factory=list)


class ColorStyleStats(BaseModel):
    temperature: float = Field(ge=-1.0, le=1.0)
    saturation: float = Field(ge=0.5, le=1.8)
    contrast: float = Field(ge=0.7, le=1.5)
    brightness: float = Field(ge=-0.2, le=0.2)
    vignette: float = Field(ge=0.0, le=1.0)
    lut_id: str | None = None


class TransitionMix(BaseModel):
    cut: float = Field(ge=0.0, le=100.0)
    fade: float = Field(ge=0.0, le=100.0)
    dissolve: float = Field(ge=0.0, le=100.0)
    slide: float = Field(ge=0.0, le=100.0)
    zoom: float = Field(ge=0.0, le=100.0)


class TextStyleStats(BaseModel):
    position: Literal["top", "center", "bottom"] = "bottom"
    style_id: str = "clean_white"
    density_per_10s: float = Field(ge=0.0)
    avg_on_screen_s: float = Field(ge=0.0)


class StructureBeat(BaseModel):
    beat: Literal["hook", "build", "peak", "resolution"]
    start_pct: float = Field(ge=0.0, le=1.0)
    end_pct: float = Field(ge=0.0, le=1.0)


class ShotMix(BaseModel):
    wide: float = Field(ge=0.0, le=100.0)
    medium: float = Field(ge=0.0, le=100.0)
    close: float = Field(ge=0.0, le=100.0)
    drone: float = Field(ge=0.0, le=100.0)
    detail: float = Field(ge=0.0, le=100.0)


class StyleBlueprint(BaseModel):
    """Measured Style Blueprint extracted from a reference reel (Section 8)."""

    id: UUID = Field(default_factory=uuid4)
    name: str
    source_reference_ids: list[str] = Field(default_factory=list)
    duration_s: float = Field(gt=0.0)
    aspect_ratio: str = "9:16"
    pacing: PacingStats
    audio: AudioStyleStats
    color: ColorStyleStats
    transitions: TransitionMix
    text: TextStyleStats
    structure: list[StructureBeat] = Field(default_factory=list)
    shot_mix: ShotMix
