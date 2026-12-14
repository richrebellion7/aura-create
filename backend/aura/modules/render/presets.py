"""Render quality presets (Section 11)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

PresetName = Literal["preview", "final"]


@dataclass(frozen=True)
class RenderPreset:
    name: PresetName
    width: int
    height: int
    fps: int
    x264_preset: str
    x264_profile: str
    crf: int
    audio_bitrate: str
    apply_loudnorm: bool


PRESETS: dict[PresetName, RenderPreset] = {
    "preview": RenderPreset(
        name="preview",
        width=540,
        height=960,
        fps=30,
        x264_preset="veryfast",
        x264_profile="main",
        crf=26,
        audio_bitrate="128k",
        apply_loudnorm=False,
    ),
    "final": RenderPreset(
        name="final",
        width=1080,
        height=1920,
        fps=30,
        x264_preset="medium",
        x264_profile="high",
        crf=18,
        audio_bitrate="192k",
        apply_loudnorm=True,
    ),
}
