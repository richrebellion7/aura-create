"""Tests for Timeline Pydantic & semantic validator and beat-snapping."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from aura.modules.media.schemas import AudioAnalysis, AssetRecord, ProbeInfo
from aura.modules.planner.beat_sync import snap_timeline_to_beats
from aura.modules.planner.schemas import AudioTrack, Clip, Grade, Output, TextOverlay, Timeline, Transition
from aura.modules.planner.validator import validate_timeline


def _video_asset(asset_id: UUID | None = None, duration: float = 10.0) -> AssetRecord:
    aid = asset_id or uuid4()
    return AssetRecord(
        asset_id=aid,
        source_path=f"clips/{aid}.mp4",
        filename=f"{aid}.mp4",
        kind="video",
        content_hash=str(aid),
        probe=ProbeInfo(duration=duration, width=1080, height=1920, fps=30.0, codec="h264"),
    )


def _photo_asset(asset_id: UUID | None = None) -> AssetRecord:
    aid = asset_id or uuid4()
    return AssetRecord(
        asset_id=aid,
        source_path=f"clips/{aid}.jpg",
        filename=f"{aid}.jpg",
        kind="photo",
        content_hash=str(aid),
        probe=ProbeInfo(duration=0.0, width=1080, height=1920, fps=0.0, codec="jpeg"),
    )


def _music_asset(asset_id: UUID | None = None, beats: list[float] | None = None) -> AssetRecord:
    aid = asset_id or uuid4()
    return AssetRecord(
        asset_id=aid,
        source_path="song.wav",
        filename="song.wav",
        kind="audio",
        content_hash=str(aid),
        probe=ProbeInfo(duration=30.0, width=1, height=1, fps=0.0, codec="pcm_s16le", has_audio=True),
        audio=AudioAnalysis(
            duration=30.0,
            bpm=120.0,
            beat_times=beats or [0.5 * i for i in range(1, 60)],
        ),
    )


def test_valid_timeline_passes() -> None:
    v1, v2, p1, m1 = _video_asset(duration=8.0), _video_asset(duration=8.0), _photo_asset(), _music_asset()
    assets = {a.asset_id: a for a in (v1, v2, p1, m1)}
    tl = Timeline(
        output=Output(width=1080, height=1920, fps=30, max_duration_s=15.0),
        clips=[
            Clip(id="c1", asset_id=v1.asset_id, scene_id="s1", src_in=0.0, src_out=3.0),
            Clip(
                id="c2",
                asset_id=v2.asset_id,
                scene_id="s2",
                src_in=1.0,
                src_out=4.5,
                transition_in=Transition(type="dissolve", duration=0.5),
            ),
            Clip(id="c3", asset_id=p1.asset_id, scene_id="s3", src_in=0.0, src_out=3.0, motion="zoom_in"),
        ],
        text=[TextOverlay(text="Vizag Sunrise", start=0.2, end=2.5, position="bottom", style_id="clean_white")],
        audio=[AudioTrack(kind="music", asset_id=m1.asset_id)],
        global_grade=Grade(lut_id="golden_hour"),
    )
    report = validate_timeline(tl, assets, target_duration_s=9.0, beat_times=m1.audio.beat_times)
    assert report.valid, report.errors
    assert report.total_duration_s == pytest.approx(9.0, abs=0.01)
    assert report.cut_on_beat_ratio == 1.0


def test_rejects_src_out_exceeding_duration() -> None:
    v1 = _video_asset(duration=4.0)
    tl = Timeline(clips=[Clip(id="c1", asset_id=v1.asset_id, src_in=0.0, src_out=5.0)])
    report = validate_timeline(tl, {v1.asset_id: v1})
    assert not report.valid
    assert any("exceeds asset duration" in e for e in report.errors)


def test_rejects_photo_without_motion() -> None:
    p1 = _photo_asset()
    tl = Timeline(clips=[Clip(id="c1", asset_id=p1.asset_id, src_in=0.0, src_out=3.0, motion="none")])
    report = validate_timeline(tl, {p1.asset_id: p1})
    assert not report.valid
    assert any("Ken Burns motion" in e for e in report.errors)


def test_rejects_consecutive_same_scene_or_overlap() -> None:
    v1 = _video_asset(duration=10.0)
    tl = Timeline(
        clips=[
            Clip(id="c1", asset_id=v1.asset_id, scene_id="s1", src_in=0.0, src_out=3.0),
            Clip(id="c2", asset_id=v1.asset_id, scene_id="s1", src_in=4.0, src_out=7.0),
        ]
    )
    report = validate_timeline(tl, {v1.asset_id: v1})
    assert not report.valid
    assert any("consecutively reuse source scene" in e for e in report.errors)


def test_rejects_transition_too_long_and_unknown_styles() -> None:
    v1, v2 = _video_asset(duration=10.0), _video_asset(duration=10.0)
    tl = Timeline(
        clips=[
            Clip(id="c1", asset_id=v1.asset_id, src_in=0.0, src_out=1.5),
            Clip(
                id="c2",
                asset_id=v2.asset_id,
                src_in=0.0,
                src_out=3.0,
                transition_in=Transition(type="fade", duration=0.8),
            ),
        ],
        text=[TextOverlay(text="Hi", start=0.0, end=1.0, style_id="nonexistent_style")],
        global_grade=Grade(lut_id="bad_lut"),
    )
    report = validate_timeline(tl, {v1.asset_id: v1, v2.asset_id: v2})
    assert not report.valid
    assert any("less than half" in e for e in report.errors)
    assert any("unknown style_id" in e for e in report.errors)
    assert any("not in built-in LUTs" in e for e in report.errors)


def test_beat_alignment_validation_and_snapping() -> None:
    v1, v2, v3 = _video_asset(duration=10.0), _video_asset(duration=10.0), _video_asset(duration=10.0)
    # Beats every 1.0s
    beats = [1.0 * i for i in range(1, 20)]
    m1 = _music_asset(beats=beats)
    assets = {a.asset_id: a for a in (v1, v2, v3, m1)}

    # Intentionally off-beat cuts (at 2.35s and 4.70s)
    tl = Timeline(
        clips=[
            Clip(id="c1", asset_id=v1.asset_id, scene_id="s1", src_in=0.0, src_out=2.35),
            Clip(id="c2", asset_id=v2.asset_id, scene_id="s2", src_in=0.0, src_out=2.35),
            Clip(id="c3", asset_id=v3.asset_id, scene_id="s3", src_in=0.0, src_out=2.30),
        ],
        audio=[AudioTrack(kind="music", asset_id=m1.asset_id)],
    )
    off_beat_report = validate_timeline(tl, assets, beat_times=beats)
    assert not off_beat_report.valid
    assert any("Beat sync failed" in e for e in off_beat_report.errors)

    snapped = snap_timeline_to_beats(tl, beats, assets)
    snapped_report = validate_timeline(snapped, assets, beat_times=beats)
    assert snapped_report.valid, snapped_report.errors
    assert snapped_report.cut_on_beat_ratio is not None and snapped_report.cut_on_beat_ratio >= 0.70
