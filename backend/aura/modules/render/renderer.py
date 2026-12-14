"""FFmpeg renderer with segment caching and live progress callbacks (Section 11)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable
from uuid import UUID

from aura.core.cache import LocalCache, sha256_json
from aura.core.config import Settings
from aura.core.logging import get_logger
from aura.modules.media.schemas import AssetRecord
from aura.modules.planner.schemas import Timeline
from aura.modules.planner.validator import compute_timeline_timing
from aura.modules.render.ass_subtitles import write_ass_subtitles
from aura.modules.render.command_builder import build_assembly_command, build_segment_command
from aura.modules.render.presets import PRESETS, PresetName

logger = get_logger(__name__)


def _subject_xy_for_clip(asset: AssetRecord, src_in: float, src_out: float) -> tuple[float, float]:
    mid = (src_in + src_out) * 0.5
    for sc in asset.scenes:
        if sc.start <= mid <= sc.end:
            return (sc.analysis.subject_center_x, sc.analysis.subject_center_y)
    if asset.scenes:
        return (asset.scenes[0].analysis.subject_center_x, asset.scenes[0].analysis.subject_center_y)
    return (0.5, 0.5)


def render_timeline(
    timeline: Timeline,
    assets_by_id: dict[UUID, AssetRecord],
    output_path: Path,
    cache: LocalCache,
    settings: Settings,
    *,
    preset_name: PresetName = "final",
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> Path:
    """Render each clip to a cached normalised segment, then assemble the final MP4."""
    preset = PRESETS[preset_name]
    lut_dir = cache.root / "luts"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    total_clips = max(1, len(timeline.clips))
    segment_paths: list[Path] = []
    for idx, clip in enumerate(timeline.clips):
        if cancel_check and cancel_check():
            raise RuntimeError("Render cancelled by user")

        asset = assets_by_id[clip.asset_id]
        if progress_cb:
            progress_cb(
                int((idx / total_clips) * 80),
                f"Rendering clip {idx + 1}/{total_clips} ({asset.filename})",
            )

        subject_xy = _subject_xy_for_clip(asset, clip.src_in, clip.src_out)
        seg_key = sha256_json(
            {
                "asset_hash": asset.content_hash,
                "src_in": clip.src_in,
                "src_out": clip.src_out,
                "speed": clip.speed,
                "crop": clip.crop,
                "crop_box": clip.crop_box.model_dump() if clip.crop_box else None,
                "motion": clip.motion,
                "grade": (clip.grade or timeline.global_grade).model_dump()
                if (clip.grade or timeline.global_grade)
                else None,
                "keep_audio": clip.keep_audio,
                "preset": preset_name,
                "subject_xy": subject_xy,
            }
        )
        seg_path = cache.path_for("segments", seg_key, ".mp4")
        if not seg_path.exists() or seg_path.stat().st_size == 0:
            tmp_seg = seg_path.with_suffix(".tmp.mp4")
            tmp_seg.unlink(missing_ok=True)
            logger.info("Rendering segment %s (%s)", clip.id, asset.filename)
            cmd = build_segment_command(
                clip,
                asset,
                tmp_seg,
                preset,
                lut_dir,
                global_grade=timeline.global_grade,
                subject_xy=subject_xy,
                ffmpeg_bin=settings.ffmpeg_bin,
            )
            proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, shell=False)
            if proc.returncode != 0:
                tmp_seg.unlink(missing_ok=True)
                raise RuntimeError(
                    f"Segment render failed for clip {clip.id} ({asset.filename}):\n{proc.stderr[-1200:]}"
                )
            tmp_seg.replace(seg_path)
        else:
            logger.info("Segment cache hit for %s", clip.id)
        segment_paths.append(seg_path)

    if cancel_check and cancel_check():
        raise RuntimeError("Render cancelled by user")

    if progress_cb:
        progress_cb(85, f"Assembling {total_clips} clips & mastering audio")

    total_duration_s, _ = compute_timeline_timing(timeline)
    ass_path: Path | None = None
    if timeline.text:
        ass_key = sha256_json([t.model_dump() for t in timeline.text] + [preset.width, preset.height])
        ass_path = write_ass_subtitles(
            timeline.text,
            cache.path_for("subtitles", ass_key, ".ass"),
            width=preset.width,
            height=preset.height,
        )

    asm_cmd = build_assembly_command(
        timeline,
        segment_paths,
        assets_by_id,
        output_path,
        preset,
        ass_path=ass_path,
        total_duration_s=total_duration_s,
        ffmpeg_bin=settings.ffmpeg_bin,
    )
    logger.info("Assembling %d segments into %s (%s)", len(segment_paths), output_path, preset_name)
    proc = subprocess.run(asm_cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, shell=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Final assembly failed:\n{proc.stderr[-1500:]}")
    if progress_cb:
        progress_cb(100, "Render complete")
    return output_path
