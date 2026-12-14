"""Timeline Pydantic v2 schema (Section 10) and built-in style/LUT registries."""

from __future__ import annotations

from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, model_validator

BUILTIN_TEXT_STYLES: dict[str, dict[str, object]] = {
    "clean_white": {
        "font": "Arial",
        "fontsize": 56,
        "primary_colour": "&H00FFFFFF",
        "outline_colour": "&H64000000",
        "outline": 2,
        "shadow": 1,
        "bold": 1,
    },
    "bold_editorial": {
        "font": "Arial",
        "fontsize": 68,
        "primary_colour": "&H00FFFFFF",
        "outline_colour": "&H80000000",
        "outline": 3,
        "shadow": 2,
        "bold": 1,
    },
    "minimal_caption": {
        "font": "Arial",
        "fontsize": 44,
        "primary_colour": "&H00F2F2F2",
        "outline_colour": "&H50000000",
        "outline": 1,
        "shadow": 1,
        "bold": 0,
    },
    "travel_title": {
        "font": "Georgia",
        "fontsize": 72,
        "primary_colour": "&H00FFF8EE",
        "outline_colour": "&H70000000",
        "outline": 2,
        "shadow": 2,
        "bold": 1,
    },
    "warm_serif": {
        "font": "Georgia",
        "fontsize": 52,
        "primary_colour": "&H00E8F1FF",
        "outline_colour": "&H60000000",
        "outline": 2,
        "shadow": 1,
        "bold": 0,
    },
}

BUILTIN_LUTS: tuple[str, ...] = (
    "teal_orange",
    "warm_film",
    "golden_hour",
    "crisp_natural",
)

TRANSITION_TYPES = Literal[
    "cut",
    "fade",
    "dissolve",
    "slideleft",
    "slideright",
    "wipeleft",
    "zoomin",
]


class Box(BaseModel):
    """Normalized crop region in [0, 1] coordinates."""

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float = Field(gt=0.0, le=1.0)
    h: float = Field(gt=0.0, le=1.0)

    @model_validator(mode="after")
    def _within_bounds(self) -> Box:
        if self.x + self.w > 1.0001 or self.y + self.h > 1.0001:
            raise ValueError("crop_box x+w and y+h must not exceed 1.0")
        return self


class Output(BaseModel):
    """Target output specifications (9:16 vertical MP4)."""

    width: int = Field(default=1080, gt=0)
    height: int = Field(default=1920, gt=0)
    fps: int = Field(default=30, ge=24, le=60)
    max_duration_s: float = Field(default=60.0, gt=0.0, le=180.0)


class Transition(BaseModel):
    type: TRANSITION_TYPES
    duration: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _cut_has_zero_duration(self) -> Transition:
        if self.type == "cut" and self.duration != 0.0:
            raise ValueError("Transition type 'cut' must have duration == 0.0")
        if self.type != "cut" and self.duration <= 0.0:
            raise ValueError(f"Transition type '{self.type}' must have duration > 0.0")
        return self


class Grade(BaseModel):
    temperature: float = Field(default=0.0, ge=-1.0, le=1.0)
    saturation: float = Field(default=1.0, ge=0.5, le=1.8)
    contrast: float = Field(default=1.0, ge=0.7, le=1.5)
    brightness: float = Field(default=0.0, ge=-0.2, le=0.2)
    vignette: float = Field(default=0.0, ge=0.0, le=1.0)
    lut_id: str | None = None


class Clip(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    asset_id: UUID
    scene_id: str | None = None
    src_in: float = Field(ge=0.0)
    src_out: float = Field(gt=0.0)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    crop: Literal["center", "subject", "manual"] = "subject"
    crop_box: Box | None = None
    motion: Literal["none", "zoom_in", "zoom_out", "pan_left", "pan_right"] = "none"
    transition_in: Transition | None = None
    grade: Grade | None = None
    keep_audio: bool = False

    @model_validator(mode="after")
    def _valid_span_and_crop(self) -> Clip:
        if self.src_out <= self.src_in:
            raise ValueError(f"Clip {self.id}: src_out ({self.src_out}) must exceed src_in ({self.src_in})")
        if self.crop == "manual" and self.crop_box is None:
            raise ValueError(f"Clip {self.id}: crop='manual' requires crop_box")
        return self

    @property
    def effective_duration(self) -> float:
        return (self.src_out - self.src_in) / self.speed


class TextOverlay(BaseModel):
    text: str = Field(min_length=1, max_length=80)
    start: float = Field(ge=0.0)
    end: float = Field(gt=0.0)
    position: Literal["top", "center", "bottom"] = "bottom"
    style_id: str = "clean_white"

    @model_validator(mode="after")
    def _valid_span(self) -> TextOverlay:
        if self.end <= self.start:
            raise ValueError("TextOverlay end must exceed start")
        return self


class AudioTrack(BaseModel):
    kind: Literal["music", "original", "voiceover"]
    asset_id: UUID
    start: float = Field(default=0.0, ge=0.0)
    gain_db: float = Field(default=0.0, ge=-60.0, le=24.0)
    fade_in: float = Field(default=0.0, ge=0.0)
    fade_out: float = Field(default=0.5, ge=0.0)
    duck_under_speech: bool = False


class Timeline(BaseModel):
    """Canonical validated Timeline JSON (Section 10)."""

    schema_version: int = 1
    concept_id: UUID = Field(default_factory=uuid4)
    style_blueprint_id: UUID | None = None
    output: Output = Field(default_factory=Output)
    clips: list[Clip] = Field(min_length=1)
    text: list[TextOverlay] = Field(default_factory=list)
    audio: list[AudioTrack] = Field(default_factory=list)
    global_grade: Grade | None = None
