"""LLM-backed Timeline Planner with schema validation, beat-snapping, and single-repair loop."""

from __future__ import annotations

import json
import re
from uuid import UUID, uuid4

from aura.core.logging import get_logger
from aura.modules.media.schemas import AssetRecord
from aura.modules.planner.beat_sync import snap_timeline_to_beats
from aura.modules.planner.schemas import BUILTIN_LUTS, BUILTIN_TEXT_STYLES, Timeline
from aura.modules.planner.validator import validate_timeline
from aura.modules.references.schemas import StyleBlueprint
from aura.providers.llm.base import LLMProvider

logger = get_logger(__name__)

_PLANNER_SYSTEM = (
    "You are AuraCreate's lead vertical reel editor. "
    "Given a user prompt, analysed usable scenes, optional Style Blueprint metrics, and music beat timestamps, "
    "produce a single cohesive 9:16 (1080x1920, 30fps) Timeline JSON.\n"
    "Rules:\n"
    "- Use ONLY asset_id UUIDs and scene_id values provided in the inventory.\n"
    "- Skip any scene marked usable=false.\n"
    "- Never exceed an asset's duration for video clips.\n"
    "- For photos, set src_in=0, src_out=display seconds (e.g. 2.0-4.0), and choose a Ken Burns motion "
    "(zoom_in, zoom_out, pan_left, pan_right).\n"
    "- Do NOT place two consecutive clips from the same source scene or overlapping asset segment.\n"
    "- Use only built-in style_id and lut_id values listed in the prompt.\n"
    "- Match the reference Style Blueprint's pacing, colour feel, and transition mix when provided.\n"
    "- Align clip durations so cuts land near music beat timestamps when music is provided.\n"
    "- Output valid JSON matching the Timeline schema."
)


def parse_target_duration(prompt: str, default_s: float = 30.0) -> float:
    """Extract target duration in seconds from prompt text (e.g. '30s travel reel')."""
    match = re.search(r"\b(\d{1,3})\s*(?:s|sec|secs|second|seconds)\b", prompt.lower())
    if match:
        val = float(match.group(1))
        if 5.0 <= val <= 180.0:
            return val
    return default_s


def _build_inventory_payload(
    assets: list[AssetRecord],
    music_asset: AssetRecord | None,
    blueprint: StyleBlueprint | None,
    target_duration_s: float,
) -> dict[str, object]:
    usable_scenes: list[dict[str, object]] = []
    for asset in assets:
        if asset.kind not in ("video", "photo"):
            continue
        for sc in asset.scenes:
            if not sc.analysis.usable:
                continue
            usable_scenes.append(
                {
                    "asset_id": str(asset.asset_id),
                    "filename": asset.filename,
                    "kind": asset.kind,
                    "asset_duration_s": round(asset.probe.duration, 3) if asset.kind == "video" else None,
                    "scene_id": sc.scene_id,
                    "scene_start_s": sc.start,
                    "scene_end_s": sc.end,
                    "description": sc.analysis.description,
                    "shot_type": sc.analysis.shot_type,
                    "camera_motion": sc.analysis.camera_motion,
                    "lighting": sc.analysis.lighting,
                    "aesthetic_score": sc.analysis.aesthetic_score,
                    "people_present": sc.analysis.people_present,
                }
            )

    payload: dict[str, object] = {
        "target_duration_s": target_duration_s,
        "output_spec": {"width": 1080, "height": 1920, "fps": 30, "max_duration_s": round(target_duration_s * 1.15, 2)},
        "builtin_text_styles": sorted(BUILTIN_TEXT_STYLES.keys()),
        "builtin_luts": list(BUILTIN_LUTS),
        "usable_scenes": usable_scenes,
    }
    if music_asset and music_asset.audio:
        payload["music"] = {
            "asset_id": str(music_asset.asset_id),
            "filename": music_asset.filename,
            "duration_s": music_asset.audio.duration,
            "bpm": music_asset.audio.bpm,
            "beat_times_s": [b for b in music_asset.audio.beat_times if b <= target_duration_s + 5.0],
        }
    audio_choices = [
        {
            "asset_id": str(a.asset_id),
            "filename": a.filename,
            "duration_s": a.audio.duration if a.audio else a.probe.duration,
            "bpm": a.audio.bpm if a.audio else 0.0,
        }
        for a in assets
        if a.kind == "audio"
    ]
    if audio_choices:
        payload["available_audio_tracks"] = audio_choices
    if blueprint:
        payload["style_blueprint"] = blueprint.model_dump(mode="json")
    return payload


def plan_timeline(
    prompt: str,
    assets: list[AssetRecord],
    llm: LLMProvider,
    *,
    music_asset: AssetRecord | None = None,
    blueprint: StyleBlueprint | None = None,
    target_duration_s: float | None = None,
) -> Timeline:
    """Generate, beat-snap, and semantically validate a Timeline (with 1 repair attempt)."""
    resolved_target = target_duration_s or parse_target_duration(prompt, default_s=30.0)
    assets_by_id: dict[UUID, AssetRecord] = {a.asset_id: a for a in assets}
    if music_asset:
        assets_by_id[music_asset.asset_id] = music_asset

    inventory = _build_inventory_payload(assets, music_asset, blueprint, resolved_target)
    if not inventory["usable_scenes"]:
        raise ValueError("No usable scenes found in media inventory to plan a reel.")

    beat_times = music_asset.audio.beat_times if (music_asset and music_asset.audio) else []
    concept_id = uuid4()

    planning_prompt = (
        f"Creator prompt: {prompt}\n"
        f"Use concept_id='{concept_id}'"
        + (f" and style_blueprint_id='{blueprint.id}'." if blueprint else " and style_blueprint_id=null.")
        + "\n\nInventory & Constraints (JSON):\n"
        + json.dumps(inventory, indent=2)
    )

    result = llm.generate_structured(
        planning_prompt,
        Timeline,
        system_instruction=_PLANNER_SYSTEM,
    )
    timeline = result.data
    if beat_times:
        timeline = snap_timeline_to_beats(timeline, beat_times, assets_by_id)

    report = validate_timeline(
        timeline,
        assets_by_id,
        target_duration_s=resolved_target,
        beat_times=beat_times,
    )
    if report.valid:
        return timeline

    logger.warning("Initial timeline failed validation (%d errors); attempting single repair.", len(report.errors))
    repair_prompt = (
        "Your previous Timeline JSON failed semantic validation. Fix ALL errors below and return a valid Timeline JSON.\n\n"
        "Validation errors:\n- "
        + "\n- ".join(report.errors)
        + "\n\nPrevious Timeline JSON:\n"
        + timeline.model_dump_json(indent=2)
        + "\n\nInventory & Constraints (JSON):\n"
        + json.dumps(inventory, indent=2)
    )
    repaired_res = llm.generate_structured(
        repair_prompt,
        Timeline,
        system_instruction=_PLANNER_SYSTEM,
    )
    repaired = repaired_res.data
    if beat_times:
        repaired = snap_timeline_to_beats(repaired, beat_times, assets_by_id)

    repair_report = validate_timeline(
        repaired,
        assets_by_id,
        target_duration_s=resolved_target,
        beat_times=beat_times,
    )
    if not repair_report.valid:
        raise ValueError(
            "Timeline failed semantic validation after repair attempt:\n- "
            + "\n- ".join(repair_report.errors)
        )
    return repaired
