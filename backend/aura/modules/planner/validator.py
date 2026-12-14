"""Semantic validation for Timeline JSON (Section 10)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from aura.modules.media.schemas import AssetRecord
from aura.modules.planner.schemas import BUILTIN_LUTS, BUILTIN_TEXT_STYLES, Timeline


@dataclass(frozen=True)
class ValidationReport:
    valid: bool
    errors: list[str]
    total_duration_s: float
    cut_times_s: list[float]
    cut_on_beat_ratio: float | None = None


def compute_timeline_timing(timeline: Timeline) -> tuple[float, list[float]]:
    """Compute effective output duration and timeline timestamps of every cut after clip 0."""
    if not timeline.clips:
        return 0.0, []

    cursor = timeline.clips[0].effective_duration
    cut_times: list[float] = []
    for clip in timeline.clips[1:]:
        overlap = 0.0
        if clip.transition_in and clip.transition_in.type != "cut":
            overlap = clip.transition_in.duration
        cut_start = max(0.0, cursor - overlap)
        cut_times.append(round(cut_start, 3))
        cursor = cut_start + clip.effective_duration
    return round(cursor, 3), cut_times


def _scenes_overlap(a_in: float, a_out: float, b_in: float, b_out: float) -> bool:
    return max(a_in, b_in) < min(a_out, b_out)


def validate_timeline(
    timeline: Timeline,
    assets_by_id: dict[UUID, AssetRecord],
    *,
    target_duration_s: float | None = None,
    beat_times: list[float] | None = None,
) -> ValidationReport:
    """Validate all Section 10 semantic rules against real asset metadata and beats."""
    errors: list[str] = []
    total_duration, cut_times = compute_timeline_timing(timeline)

    if total_duration > timeline.output.max_duration_s + 0.01:
        errors.append(
            f"Total duration {total_duration:.2f}s exceeds output.max_duration_s {timeline.output.max_duration_s:.2f}s."
        )

    if target_duration_s is not None and target_duration_s > 0:
        min_allowed = target_duration_s * 0.90
        max_allowed = target_duration_s * 1.10
        if not (min_allowed <= total_duration <= max_allowed):
            errors.append(
                f"Total duration {total_duration:.2f}s must be within 10% of target {target_duration_s:.2f}s "
                f"([{min_allowed:.2f}s, {max_allowed:.2f}s])."
            )

    if timeline.global_grade and timeline.global_grade.lut_id:
        if timeline.global_grade.lut_id not in BUILTIN_LUTS:
            errors.append(
                f"global_grade.lut_id '{timeline.global_grade.lut_id}' is not in built-in LUTs {BUILTIN_LUTS}."
            )

    for idx, clip in enumerate(timeline.clips):
        asset = assets_by_id.get(clip.asset_id)
        if asset is None:
            errors.append(f"Clip {clip.id}: unknown asset_id {clip.asset_id}.")
            continue

        if asset.kind == "audio":
            errors.append(f"Clip {clip.id}: asset_id {clip.asset_id} is audio, expected video or photo.")
        elif asset.kind == "video":
            if clip.src_out > asset.probe.duration + 0.05:
                errors.append(
                    f"Clip {clip.id}: src_out {clip.src_out:.2f}s exceeds asset duration {asset.probe.duration:.2f}s."
                )
        elif asset.kind == "photo":
            if clip.motion == "none":
                errors.append(
                    f"Clip {clip.id}: photo assets require a Ken Burns motion value (zoom_in, zoom_out, pan_left, pan_right)."
                )

        if clip.grade and clip.grade.lut_id and clip.grade.lut_id not in BUILTIN_LUTS:
            errors.append(
                f"Clip {clip.id}: lut_id '{clip.grade.lut_id}' is not in built-in LUTs {BUILTIN_LUTS}."
            )

        if clip.transition_in and clip.transition_in.type != "cut":
            if idx == 0 and clip.transition_in.type != "fade":
                errors.append(
                    f"Clip {clip.id}: first clip cannot use xfade transition '{clip.transition_in.type}'."
                )
            elif idx > 0:
                prev_dur = timeline.clips[idx - 1].effective_duration
                curr_dur = clip.effective_duration
                max_trans = 0.5 * min(prev_dur, curr_dur)
                if clip.transition_in.duration >= max_trans:
                    errors.append(
                        f"Clip {clip.id}: transition duration {clip.transition_in.duration:.2f}s must be "
                        f"less than half of adjacent clip durations (max < {max_trans:.2f}s)."
                    )

        if idx > 0:
            prev = timeline.clips[idx - 1]
            if clip.scene_id and prev.scene_id and clip.scene_id == prev.scene_id:
                errors.append(
                    f"Clips {prev.id} and {clip.id} consecutively reuse source scene '{clip.scene_id}'."
                )
            elif clip.asset_id == prev.asset_id:
                if asset.kind == "photo" or _scenes_overlap(prev.src_in, prev.src_out, clip.src_in, clip.src_out):
                    errors.append(
                        f"Clips {prev.id} and {clip.id} consecutively reuse overlapping footage from asset {clip.asset_id}."
                    )

    for overlay in timeline.text:
        if overlay.style_id not in BUILTIN_TEXT_STYLES:
            errors.append(
                f"TextOverlay '{overlay.text}': unknown style_id '{overlay.style_id}'. "
                f"Allowed: {sorted(BUILTIN_TEXT_STYLES)}."
            )
        if overlay.end > total_duration + 0.05:
            errors.append(
                f"TextOverlay '{overlay.text}': end {overlay.end:.2f}s exceeds timeline duration {total_duration:.2f}s."
            )

    for track in timeline.audio:
        audio_asset = assets_by_id.get(track.asset_id)
        if audio_asset is None:
            errors.append(f"AudioTrack: unknown asset_id {track.asset_id}.")
        elif audio_asset.kind == "photo":
            errors.append(f"AudioTrack: asset_id {track.asset_id} is a photo, cannot be used as audio.")

    cut_on_beat_ratio: float | None = None
    has_music = any(t.kind == "music" for t in timeline.audio)
    if has_music and beat_times:
        if cut_times:
            aligned = 0
            for ct in cut_times:
                if min(abs(ct - bt) for bt in beat_times) <= 0.080:
                    aligned += 1
            cut_on_beat_ratio = round(aligned / len(cut_times), 3)
            if cut_on_beat_ratio < 0.70:
                errors.append(
                    f"Beat sync failed: only {cut_on_beat_ratio * 100:.1f}% of cuts land within 80ms of a beat "
                    "(minimum 70% required)."
                )
        else:
            cut_on_beat_ratio = 1.0

    return ValidationReport(
        valid=len(errors) == 0,
        errors=errors,
        total_duration_s=total_duration,
        cut_times_s=cut_times,
        cut_on_beat_ratio=cut_on_beat_ratio,
    )
