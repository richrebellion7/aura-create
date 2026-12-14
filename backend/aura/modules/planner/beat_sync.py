"""Deterministic beat-snapping for Timeline cuts against extracted music beat times."""

from __future__ import annotations

from uuid import UUID

from aura.modules.media.schemas import AssetRecord
from aura.modules.planner.schemas import Clip, Timeline, Transition


def snap_timeline_to_beats(
    timeline: Timeline,
    beat_times: list[float],
    assets_by_id: dict[UUID, AssetRecord],
    *,
    min_clip_duration_s: float = 0.8,
) -> Timeline:
    """Adjust clip src_out/src_in deterministically so cut boundaries land on music beats."""
    if not beat_times or len(timeline.clips) <= 1:
        return timeline

    sorted_beats = sorted(set(round(b, 3) for b in beat_times if b > 0.2))
    if not sorted_beats:
        return timeline

    updated_clips: list[Clip] = []
    cursor = 0.0
    used_beats: set[float] = set()

    for idx, clip in enumerate(timeline.clips):
        asset = assets_by_id.get(clip.asset_id)
        max_asset_dur = asset.probe.duration if (asset and asset.kind == "video") else clip.src_out + 4.0

        overlap = 0.0
        if idx > 0 and clip.transition_in and clip.transition_in.type != "cut":
            overlap = clip.transition_in.duration
        clip_start = max(0.0, cursor - overlap)

        next_overlap = 0.0
        if idx < len(timeline.clips) - 1:
            nxt = timeline.clips[idx + 1]
            if nxt.transition_in and nxt.transition_in.type != "cut":
                next_overlap = nxt.transition_in.duration

        desired_dur = clip.effective_duration
        approx_cut = clip_start + desired_dur - next_overlap

        # Snap intermediate cut points (where the next clip starts) to the nearest beat
        if idx < len(timeline.clips) - 1:
            min_cut = clip_start + max(min_clip_duration_s - next_overlap, 0.4)
            candidate_beats = [
                b for b in sorted_beats
                if b not in used_beats and b >= min_cut
            ]
            if candidate_beats:
                nearest_beat = min(candidate_beats, key=lambda b: abs(b - approx_cut))
                if abs(nearest_beat - approx_cut) <= 1.5:
                    new_eff_dur = (nearest_beat - clip_start) + next_overlap
                    new_src_span = new_eff_dur * clip.speed
                    new_src_out = clip.src_in + new_src_span

                    if new_src_out > max_asset_dur and asset and asset.kind == "video":
                        shift = new_src_out - max_asset_dur
                        if clip.src_in >= shift:
                            clip = clip.model_copy(
                                update={
                                    "src_in": round(clip.src_in - shift, 3),
                                    "src_out": round(max_asset_dur, 3),
                                }
                            )
                        else:
                            fitting_beats = [
                                b for b in candidate_beats
                                if ((b - clip_start) + next_overlap) * clip.speed + clip.src_in <= max_asset_dur
                                and b >= min_cut
                            ]
                            if fitting_beats:
                                nearest_beat = min(fitting_beats, key=lambda b: abs(b - approx_cut))
                                new_eff_dur = (nearest_beat - clip_start) + next_overlap
                                new_src_out = clip.src_in + new_eff_dur * clip.speed
                                clip = clip.model_copy(update={"src_out": round(new_src_out, 3)})
                    else:
                        clip = clip.model_copy(update={"src_out": round(new_src_out, 3)})
                    used_beats.add(nearest_beat)

        # Ensure transition duration remains strictly < 0.5 * min(prev, curr)
        if idx > 0 and clip.transition_in and clip.transition_in.type != "cut":
            prev_dur = updated_clips[-1].effective_duration
            curr_dur = clip.effective_duration
            max_trans = 0.45 * min(prev_dur, curr_dur)
            if clip.transition_in.duration >= 0.5 * min(prev_dur, curr_dur):
                if max_trans >= 0.15:
                    clip = clip.model_copy(
                        update={
                            "transition_in": Transition(
                                type=clip.transition_in.type,
                                duration=round(max_trans, 2),
                            )
                        }
                    )
                else:
                    clip = clip.model_copy(update={"transition_in": Transition(type="cut", duration=0.0)})

        cursor = clip_start + clip.effective_duration
        updated_clips.append(clip)

    return timeline.model_copy(update={"clips": updated_clips})
