"""Schemas for media probing, scene detection, AI visual analysis, and audio analysis."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

MediaKind = Literal["video", "photo", "audio"]


class ProbeInfo(BaseModel):
    """Technical metadata extracted via ffprobe / Pillow."""

    duration: float = Field(ge=0.0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps: float = Field(ge=0.0)
    rotation: int = 0
    codec: str = "unknown"
    color_space: str = "unknown"
    is_hdr: bool = False
    has_audio: bool = False
    audio_sample_rate: int | None = None
    audio_channels: int | None = None


class SceneAnalysisLLM(BaseModel):
    """Strict schema returned by Gemini for sampled frames of a scene."""

    description: str = Field(min_length=3, max_length=400)
    objects: list[str] = Field(default_factory=list, max_length=12)
    environment: str = Field(min_length=2, max_length=120)
    lighting: Literal[
        "golden_hour",
        "daylight",
        "overcast",
        "blue_hour",
        "night",
        "indoor_warm",
        "indoor_cool",
        "mixed",
    ]
    time_of_day: Literal["dawn", "morning", "midday", "afternoon", "sunset", "night", "unknown"]
    camera_motion: Literal["static", "pan", "tilt", "tracking", "drone", "handheld", "zoom"]
    people_present: bool
    shot_type: Literal["wide", "medium", "close", "drone", "pov", "detail"]
    aesthetic_score: float = Field(ge=1.0, le=10.0)
    usable: bool
    unusable_reason: str | None = None
    subject_center_x: float = Field(default=0.5, ge=0.0, le=1.0)
    subject_center_y: float = Field(default=0.5, ge=0.0, le=1.0)


class SceneRecord(BaseModel):
    """Detected scene interval paired with its cached AI analysis."""

    scene_id: str
    asset_id: UUID
    start: float = Field(ge=0.0)
    end: float = Field(gt=0.0)
    frame_paths: list[str] = Field(default_factory=list)
    analysis: SceneAnalysisLLM


class AudioAnalysis(BaseModel):
    """Measured audio properties (librosa / ffprobe)."""

    duration: float = Field(ge=0.0)
    bpm: float = Field(ge=0.0)
    beat_times: list[float] = Field(default_factory=list)
    energy_curve: list[float] = Field(default_factory=list)
    speech_present: bool = False
    loudness_lufs: float | None = None


class AssetRecord(BaseModel):
    """Complete analysed media asset stored in the M0 local cache."""

    asset_id: UUID
    source_path: str
    filename: str
    kind: MediaKind
    content_hash: str
    perceptual_hash: str | None = None
    probe: ProbeInfo
    proxy_path: str | None = None
    thumbnail_path: str | None = None
    scenes: list[SceneRecord] = Field(default_factory=list)
    audio: AudioAnalysis | None = None
