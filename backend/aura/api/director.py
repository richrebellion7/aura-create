"""AI Director & Conversational Timeline Editor (Section 9, 12, M5)."""

from __future__ import annotations

import json
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from aura.modules.media.schemas import AssetRecord
from aura.modules.planner.beat_sync import snap_timeline_to_beats
from aura.modules.planner.planner import plan_timeline
from aura.modules.planner.schemas import BUILTIN_LUTS, BUILTIN_TEXT_STYLES, Timeline
from aura.modules.planner.validator import validate_timeline
from aura.modules.references.schemas import StyleBlueprint
from aura.providers.llm.base import LLMProvider


class DirectorConceptPlan(BaseModel):
    """Structured Director response when generating a new reel concept & timeline."""

    title: str = Field(min_length=2, max_length=80)
    logline: str = Field(min_length=5, max_length=220)
    reply: str = Field(min_length=5, max_length=500)
    caption: str = Field(min_length=3, max_length=300)
    hashtags: list[str] = Field(default_factory=list, max_length=12)


class DirectorRevisionPlan(BaseModel):
    """Structured Director response for conversational Timeline revisions."""

    action: Literal["patch", "clarify", "new_concept"]
    reply: str = Field(min_length=3, max_length=500)
    summary: str = Field(min_length=2, max_length=120)
    timeline: Timeline | None = None


class PublishingCopy(BaseModel):
    """Generated Instagram caption & hashtags for an export."""

    caption: str = Field(min_length=5, max_length=400)
    hashtags: list[str] = Field(default_factory=list, max_length=15)


_CONCEPT_COPY_SYSTEM = (
    "You are AuraCreate's Creative Director. Write a concise reel title, 1-sentence logline, "
    "friendly studio reply summarizing the edit choices, an engaging Instagram Reels caption, and 6-8 relevant hashtags."
)

_REVISION_SYSTEM = (
    "You are AuraCreate's conversational reel editor. "
    "The user wants to refine an existing Timeline JSON (e.g. reorder opening, shorten length, change pace, "
    "warm up grade, swap clip by description, change music/text). "
    "If the request is genuinely ambiguous, set action='clarify' and ask one short clarifying question with timeline=null. "
    "Otherwise set action='patch' (or 'new_concept' if they want a completely different storyline), "
    "preserve existing clip IDs/assets where unchanged so segment cache stays hot, and return the complete updated Timeline JSON. "
    "If the user asks to change or use a specific audio track / background music from the Media Vault, "
    "update timeline.audio[0].asset_id to the matching asset_id from Available Audio Tracks (never keep an old placeholder track). "
    "Respect all schema rules: valid asset_ids, src_out <= asset duration, photos require motion != 'none', "
    "no two consecutive clips from the same scene, only built-in lut_id and style_id."
)


def create_director_concept_and_timeline(
    prompt: str,
    assets: list[AssetRecord],
    llm: LLMProvider,
    *,
    music_asset: AssetRecord | None = None,
    blueprint: StyleBlueprint | None = None,
) -> tuple[DirectorConceptPlan, Timeline]:
    """Generate a validated beat-synced Timeline and accompanying Director concept metadata."""
    timeline = plan_timeline(
        prompt,
        assets,
        llm,
        music_asset=music_asset,
        blueprint=blueprint,
    )
    copy_prompt = (
        f"User prompt: {prompt}\n"
        f"Planned {len(timeline.clips)} clips, output {timeline.output.width}x{timeline.output.height}.\n"
        f"Clip assets used: {[c.id for c in timeline.clips]}\n"
        f"Text overlays: {[t.text for t in timeline.text]}"
    )
    copy_res = llm.generate_structured(
        copy_prompt,
        DirectorConceptPlan,
        system_instruction=_CONCEPT_COPY_SYSTEM,
    )
    return copy_res.data, timeline


def revise_timeline_by_chat(
    instruction: str,
    current_timeline: Timeline,
    assets: list[AssetRecord],
    llm: LLMProvider,
    *,
    music_asset: AssetRecord | None = None,
) -> DirectorRevisionPlan:
    """Apply a natural-language edit instruction to an existing Timeline with validation & 1 repair."""
    assets_by_id: dict[UUID, AssetRecord] = {a.asset_id: a for a in assets}
    if music_asset:
        assets_by_id[music_asset.asset_id] = music_asset

    usable_scenes = [
        {
            "asset_id": str(a.asset_id),
            "filename": a.filename,
            "kind": a.kind,
            "duration_s": round(a.probe.duration, 3) if a.kind == "video" else None,
            "scene_id": sc.scene_id,
            "start": sc.start,
            "end": sc.end,
            "description": sc.analysis.description,
            "shot_type": sc.analysis.shot_type,
            "aesthetic_score": sc.analysis.aesthetic_score,
        }
        for a in assets
        if a.kind in ("video", "photo")
        for sc in a.scenes
        if sc.analysis.usable
    ]

    available_audio = [
        {
            "asset_id": str(a.asset_id),
            "filename": a.filename,
            "duration_s": round(a.audio.duration if a.audio else a.probe.duration, 2),
            "bpm": a.audio.bpm if a.audio else 0.0,
        }
        for a in assets
        if a.kind == "audio"
    ]

    def _beats_for_timeline(tl: Timeline) -> list[float]:
        for tr in tl.audio:
            if tr.kind == "music":
                aud = assets_by_id.get(tr.asset_id)
                if aud and aud.audio and aud.audio.beat_times:
                    return aud.audio.beat_times
        return music_asset.audio.beat_times if (music_asset and music_asset.audio) else []

    beat_times = _beats_for_timeline(current_timeline)
    prompt = (
        f"User instruction: {instruction}\n\n"
        f"Built-in LUTs: {list(BUILTIN_LUTS)}\n"
        f"Built-in Text Styles: {sorted(BUILTIN_TEXT_STYLES.keys())}\n"
        f"Available Audio Tracks:\n{json.dumps(available_audio, indent=2)}\n\n"
        f"Current Timeline JSON:\n{current_timeline.model_dump_json(indent=2)}\n\n"
        f"Available Usable Scenes:\n{json.dumps(usable_scenes, indent=2)}"
    )
    res = llm.generate_structured(prompt, DirectorRevisionPlan, system_instruction=_REVISION_SYSTEM)
    plan = res.data
    if plan.action == "clarify" or plan.timeline is None:
        return plan

    updated = plan.timeline
    target_beats = _beats_for_timeline(updated)
    if target_beats:
        updated = snap_timeline_to_beats(updated, target_beats, assets_by_id)
    report = validate_timeline(updated, assets_by_id, beat_times=target_beats)
    if report.valid:
        return plan.model_copy(update={"timeline": updated})

    # One repair attempt
    repair_prompt = (
        "The revised Timeline failed semantic validation. Fix ALL errors and return a valid DirectorRevisionPlan.\n"
        "Errors:\n- " + "\n- ".join(report.errors) + "\n\n"
        f"Previous Timeline:\n{updated.model_dump_json(indent=2)}"
    )
    repaired_res = llm.generate_structured(repair_prompt, DirectorRevisionPlan, system_instruction=_REVISION_SYSTEM)
    repaired_plan = repaired_res.data
    if repaired_plan.timeline is not None:
        rep_beats = _beats_for_timeline(repaired_plan.timeline)
        cand = snap_timeline_to_beats(repaired_plan.timeline, rep_beats, assets_by_id) if rep_beats else repaired_plan.timeline
        rep_report = validate_timeline(cand, assets_by_id, beat_times=rep_beats)
        if not rep_report.valid:
            raise ValueError("Revised timeline failed validation: " + "; ".join(rep_report.errors))
        repaired_plan = repaired_plan.model_copy(update={"timeline": cand})
    return repaired_plan


def generate_publishing_copy(
    prompt_context: str,
    timeline: Timeline,
    llm: LLMProvider,
) -> PublishingCopy:
    """Generate fresh Instagram caption and hashtags for a rendered reel."""
    p = (
        f"Context: {prompt_context}\n"
        f"Clips count: {len(timeline.clips)}, Text overlays: {[t.text for t in timeline.text]}\n"
        "Generate an authentic, concise Instagram Reels caption and 8 relevant travel/lifestyle hashtags."
    )
    return llm.generate_structured(p, PublishingCopy).data
