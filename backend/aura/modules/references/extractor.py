"""Deterministic Style Blueprint extractor from reference reels (Section 8 & M0)."""

from __future__ import annotations

import statistics
import subprocess
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import cv2
import numpy as np
from scenedetect import ContentDetector, detect

from aura.core.cache import LocalCache, sha256_file
from aura.core.config import Settings
from aura.core.logging import get_logger
from aura.modules.media.audio import analyze_audio_file
from aura.modules.media.probe import probe_media
from aura.modules.references.schemas import (
    AudioStyleStats,
    ColorStyleStats,
    PacingStats,
    ShotMix,
    StructureBeat,
    StyleBlueprint,
    TextStyleStats,
    TransitionMix,
)

logger = get_logger(__name__)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _measure_color_and_transitions(
    video_path: Path,
    cut_times: list[float],
    duration_s: float,
) -> tuple[ColorStyleStats, TransitionMix]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open reference video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

    warmths: list[float] = []
    saturations: list[float] = []
    contrasts: list[float] = []
    brightnesses: list[float] = []
    vignettes: list[float] = []

    try:
        sample_count = min(24, max(4, int(duration_s)))
        sample_times = np.linspace(0.1, max(0.2, duration_s - 0.1), sample_count)
        for t in sample_times:
            idx = min(max(int(t * fps), 0), max(total_frames - 1, 0))
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                continue

            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32) / 255.0
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0

            # Warmth: R - B mean scaled into [-1, 1]
            r_mean = float(np.mean(rgb[:, :, 0]))
            b_mean = float(np.mean(rgb[:, :, 2]))
            warmths.append(_clamp((r_mean - b_mean) * 2.0, -1.0, 1.0))

            # Saturation: map mean S (~0.35 neutral) into [0.5, 1.8]
            s_mean = float(np.mean(hsv[:, :, 1]))
            saturations.append(_clamp(0.75 + s_mean * 1.1, 0.5, 1.8))

            # Contrast: map luma std (~0.22 neutral) into [0.7, 1.5]
            luma_std = float(np.std(gray))
            contrasts.append(_clamp(0.75 + luma_std * 1.4, 0.7, 1.5))

            # Brightness: map mean luma around 0.45 into [-0.2, 0.2]
            luma_mean = float(np.mean(gray))
            brightnesses.append(_clamp((luma_mean - 0.45) * 0.5, -0.2, 0.2))

            # Vignette: drop in corner brightness relative to center
            h, w = gray.shape
            cy0, cy1 = int(h * 0.3), int(h * 0.7)
            cx0, cx1 = int(w * 0.3), int(w * 0.7)
            center_val = float(np.mean(gray[cy0:cy1, cx0:cx1]))
            corner_vals = [
                float(np.mean(gray[: max(1, h // 6), : max(1, w // 6)])),
                float(np.mean(gray[: max(1, h // 6), -max(1, w // 6) :])),
                float(np.mean(gray[-max(1, h // 6) :, : max(1, w // 6)])),
                float(np.mean(gray[-max(1, h // 6) :, -max(1, w // 6) :])),
            ]
            corner_mean = sum(corner_vals) / len(corner_vals)
            vig = _clamp((center_val - corner_mean) / max(center_val, 0.1), 0.0, 1.0)
            vignettes.append(vig)

        # Transition classification heuristic around cuts
        hard_cuts = 0
        fades_or_dissolves = 0
        for ct in cut_times:
            pre_idx = max(0, int((ct - 0.15) * fps))
            at_idx = min(max(total_frames - 1, 0), int(ct * fps))
            post_idx = min(max(total_frames - 1, 0), int((ct + 0.15) * fps))
            cap.set(cv2.CAP_PROP_POS_FRAMES, pre_idx)
            ok1, f1 = cap.read()
            cap.set(cv2.CAP_PROP_POS_FRAMES, at_idx)
            ok2, f2 = cap.read()
            cap.set(cv2.CAP_PROP_POS_FRAMES, post_idx)
            ok3, f3 = cap.read()
            if not (ok1 and ok2 and ok3):
                hard_cuts += 1
                continue
            mid_luma = float(np.mean(cv2.cvtColor(f2, cv2.COLOR_BGR2GRAY))) / 255.0
            diff_pre_post = float(np.mean(cv2.absdiff(f1, f3))) / 255.0
            if mid_luma < 0.08 or diff_pre_post < 0.12:
                fades_or_dissolves += 1
            else:
                hard_cuts += 1
    finally:
        cap.release()

    avg_temp = round(float(np.mean(warmths)) if warmths else 0.0, 3)
    avg_sat = round(float(np.mean(saturations)) if saturations else 1.0, 3)
    avg_con = round(float(np.mean(contrasts)) if contrasts else 1.0, 3)
    avg_bri = round(float(np.mean(brightnesses)) if brightnesses else 0.0, 3)
    avg_vig = round(float(np.mean(vignettes)) if vignettes else 0.0, 3)

    lut_id: str | None = None
    if avg_temp > 0.12 and avg_sat >= 1.05:
        lut_id = "golden_hour"
    elif avg_temp < -0.08 and avg_con >= 1.05:
        lut_id = "teal_orange"
    elif avg_con > 1.1:
        lut_id = "warm_film"
    else:
        lut_id = "crisp_natural"

    total_cuts = max(1, hard_cuts + fades_or_dissolves)
    cut_pct = round((hard_cuts / total_cuts) * 100.0, 1)
    dissolve_pct = round((fades_or_dissolves / total_cuts) * 100.0, 1)

    return (
        ColorStyleStats(
            temperature=avg_temp,
            saturation=avg_sat,
            contrast=avg_con,
            brightness=avg_bri,
            vignette=avg_vig,
            lut_id=lut_id,
        ),
        TransitionMix(
            cut=cut_pct,
            fade=0.0,
            dissolve=dissolve_pct,
            slide=0.0,
            zoom=0.0,
        ),
    )


def extract_style_blueprint(
    ref_path: Path,
    cache: LocalCache,
    settings: Settings,
) -> StyleBlueprint:
    """Measure pacing, BPM, cut-on-beat ratio, and colour stats from a reference video."""
    ref_hash = sha256_file(ref_path)
    cached = cache.get_model("blueprints", ref_hash, StyleBlueprint)
    if cached is not None:
        logger.info("Cache hit for reference blueprint %s (%s)", ref_path.name, ref_hash[:10])
        return cached

    kind, probe = probe_media(ref_path, ffprobe_bin=settings.ffprobe_bin)
    if kind != "video":
        raise ValueError(f"Reference must be a video file, got {kind}: {ref_path}")

    duration_s = max(probe.duration, 0.1)
    scenes = detect(str(ref_path), ContentDetector(threshold=27.0))
    shot_lengths: list[float] = []
    cut_times: list[float] = []
    for idx, (start_tc, end_tc) in enumerate(scenes):
        s = float(start_tc.get_seconds())
        e = float(end_tc.get_seconds())
        length = round(max(e - s, 0.1), 3)
        shot_lengths.append(length)
        if idx > 0:
            cut_times.append(round(s, 3))

    if not shot_lengths:
        shot_lengths = [round(duration_s, 3)]

    avg_shot = round(statistics.mean(shot_lengths), 3)
    median_shot = round(statistics.median(shot_lengths), 3)
    hook_s = round(shot_lengths[0], 3)

    # Cut rate curve in 5-second buckets
    num_buckets = max(1, int(np.ceil(duration_s / 5.0)))
    cut_rate_curve = [0.0] * num_buckets
    for ct in cut_times:
        b = min(num_buckets - 1, int(ct // 5.0))
        cut_rate_curve[b] += 1.0

    # Audio & beat alignment
    bpm = 0.0
    cut_on_beat_ratio = 0.0
    energy_curve: list[float] = []
    if probe.has_audio:
        wav_path = cache.path_for("ref_audio_wav", ref_hash, ".wav")
        try:
            audio_info = analyze_audio_file(
                ref_path,
                cache_wav_path=wav_path,
                ffmpeg_bin=settings.ffmpeg_bin,
            )
            bpm = audio_info.bpm
            energy_curve = audio_info.energy_curve
            if cut_times and audio_info.beat_times:
                beats = np.array(audio_info.beat_times)
                aligned = sum(1 for ct in cut_times if float(np.min(np.abs(beats - ct))) <= 0.080)
                cut_on_beat_ratio = round(aligned / len(cut_times), 3)
        except Exception as exc:  # pragma: no cover - audio extraction edge cases
            logger.warning("Reference audio analysis skipped (%s): %s", ref_path.name, exc)

    color_stats, trans_mix = _measure_color_and_transitions(ref_path, cut_times, duration_s)
    aspect_ratio = "9:16" if probe.height > probe.width else f"{probe.width}:{probe.height}"

    blueprint = StyleBlueprint(
        id=uuid5(NAMESPACE_URL, f"aura:blueprint:{ref_hash}"),
        name=f"Blueprint ({ref_path.stem})",
        source_reference_ids=[ref_hash],
        duration_s=round(duration_s, 3),
        aspect_ratio=aspect_ratio,
        pacing=PacingStats(
            avg_shot_s=avg_shot,
            median_shot_s=median_shot,
            cut_rate_curve=cut_rate_curve,
            hook_s=hook_s,
            shot_lengths_s=shot_lengths,
        ),
        audio=AudioStyleStats(
            bpm=bpm,
            cut_on_beat_ratio=cut_on_beat_ratio,
            energy_curve=energy_curve,
        ),
        color=color_stats,
        transitions=trans_mix,
        text=TextStyleStats(
            position="bottom",
            style_id="clean_white",
            density_per_10s=0.0,
            avg_on_screen_s=0.0,
        ),
        structure=[
            StructureBeat(beat="hook", start_pct=0.0, end_pct=0.15),
            StructureBeat(beat="build", start_pct=0.15, end_pct=0.55),
            StructureBeat(beat="peak", start_pct=0.55, end_pct=0.85),
            StructureBeat(beat="resolution", start_pct=0.85, end_pct=1.0),
        ],
        shot_mix=ShotMix(wide=30.0, medium=30.0, close=20.0, drone=10.0, detail=10.0),
    )
    cache.set_model("blueprints", ref_hash, blueprint)
    return blueprint
