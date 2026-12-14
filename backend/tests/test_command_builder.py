"""Tests for deterministic FFmpeg command builder and whitelists."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from aura.modules.media.schemas import AssetRecord, ProbeInfo
from aura.modules.planner.schemas import AudioTrack, Box, Clip, Grade, TextOverlay, Timeline, Transition
from aura.modules.render.command_builder import (
    build_assembly_command,
    build_segment_command,
    escape_ffmpeg_filter_path,
)
from aura.modules.render.presets import PRESETS


def test_segment_command_video_with_subject_crop_and_grade(tmp_path: Path) -> None:
    vid = AssetRecord(
        asset_id=uuid4(),
        source_path=str(tmp_path / "beach.mp4"),
        filename="beach.mp4",
        kind="video",
        content_hash="abc123",
        probe=ProbeInfo(duration=8.0, width=1920, height=1080, fps=30.0, codec="h264", has_audio=True),
    )
    clip = Clip(
        id="c1",
        asset_id=vid.asset_id,
        src_in=1.0,
        src_out=4.0,
        speed=1.5,
        crop="subject",
        grade=Grade(temperature=0.3, saturation=1.2, contrast=1.1, vignette=0.4, lut_id="golden_hour"),
        keep_audio=True,
    )
    cmd = build_segment_command(
        clip,
        vid,
        tmp_path / "seg_1.mp4",
        PRESETS["final"],
        tmp_path / "luts",
        subject_xy=(0.3, 0.4),
    )
    assert isinstance(cmd, list)
    assert cmd[0] == "ffmpeg"
    assert "-ss" in cmd and "1.000" in cmd
    assert "-to" in cmd and "4.000" in cmd
    vf_idx = cmd.index("-vf") + 1
    vf = cmd[vf_idx]
    assert "setpts=PTS/1.5000" in vf
    assert "eq=brightness=0.000:contrast=1.100:saturation=1.200" in vf
    assert "colortemperature=temperature=" in vf
    assert "lut3d=file=" in vf
    assert "vignette=angle=" in vf
    assert "-af" in cmd and "atempo=1.5000" in cmd[cmd.index("-af") + 1]
    assert (tmp_path / "luts" / "golden_hour.cube").exists()


def test_segment_command_photo_ken_burns_and_manual_crop(tmp_path: Path) -> None:
    photo = AssetRecord(
        asset_id=uuid4(),
        source_path=str(tmp_path / "sunset.jpg"),
        filename="sunset.jpg",
        kind="photo",
        content_hash="def456",
        probe=ProbeInfo(duration=0.0, width=4000, height=3000, fps=0.0, codec="jpeg"),
    )
    clip = Clip(
        id="c_photo",
        asset_id=photo.asset_id,
        src_in=0.0,
        src_out=3.0,
        crop="manual",
        crop_box=Box(x=0.1, y=0.1, w=0.8, h=0.8),
        motion="pan_right",
    )
    cmd = build_segment_command(
        clip,
        photo,
        tmp_path / "seg_photo.mp4",
        PRESETS["preview"],
        tmp_path / "luts",
    )
    assert "-loop" in cmd
    vf = cmd[cmd.index("-vf") + 1]
    assert "zoompan=" in vf
    assert "s=540x960" in vf


def test_assembly_command_xfade_ass_music_ducking_and_loudnorm(tmp_path: Path) -> None:
    v1_id, v2_id, m_id = uuid4(), uuid4(), uuid4()
    assets = {
        v1_id: AssetRecord(
            asset_id=v1_id,
            source_path=str(tmp_path / "v1.mp4"),
            filename="v1.mp4",
            kind="video",
            content_hash="h1",
            probe=ProbeInfo(duration=5.0, width=1080, height=1920, fps=30.0, codec="h264"),
        ),
        v2_id: AssetRecord(
            asset_id=v2_id,
            source_path=str(tmp_path / "v2.mp4"),
            filename="v2.mp4",
            kind="video",
            content_hash="h2",
            probe=ProbeInfo(duration=5.0, width=1080, height=1920, fps=30.0, codec="h264"),
        ),
        m_id: AssetRecord(
            asset_id=m_id,
            source_path=str(tmp_path / "song.wav"),
            filename="song.wav",
            kind="audio",
            content_hash="hm",
            probe=ProbeInfo(duration=15.0, width=1, height=1, fps=0.0, codec="pcm_s16le", has_audio=True),
        ),
    }
    tl = Timeline(
        clips=[
            Clip(id="c1", asset_id=v1_id, src_in=0.0, src_out=3.0),
            Clip(
                id="c2",
                asset_id=v2_id,
                src_in=0.0,
                src_out=3.0,
                transition_in=Transition(type="slideleft", duration=0.4),
            ),
        ],
        text=[TextOverlay(text="Hello Vizag", start=0.5, end=2.5, position="bottom", style_id="clean_white")],
        audio=[AudioTrack(kind="music", asset_id=m_id, gain_db=-3.0, fade_in=0.2, fade_out=0.5, duck_under_speech=True)],
    )
    ass_file = tmp_path / "sub.ass"
    ass_file.write_text("[Script Info]\n", encoding="utf-8")

    cmd = build_assembly_command(
        tl,
        [tmp_path / "s1.mp4", tmp_path / "s2.mp4"],
        assets,
        tmp_path / "out.mp4",
        PRESETS["final"],
        ass_path=ass_file,
        total_duration_s=5.6,
    )
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "xfade=transition=slideleft:duration=0.400:offset=2.600" in fc
    assert "ass='" in fc
    assert "sidechaincompress=" in fc
    assert "loudnorm=I=-14" in fc
    assert "+faststart" in cmd


def test_rejects_unwhitelisted_lut() -> None:
    vid = AssetRecord(
        asset_id=uuid4(),
        source_path="x.mp4",
        filename="x.mp4",
        kind="video",
        content_hash="x",
        probe=ProbeInfo(duration=5.0, width=1080, height=1920, fps=30.0, codec="h264"),
    )
    clip = Clip(id="c1", asset_id=vid.asset_id, src_in=0.0, src_out=2.0, grade=Grade(lut_id="arbitrary_shell;rm"))
    with pytest.raises(ValueError, match="Unwhitelisted lut_id"):
        build_segment_command(clip, vid, Path("out.mp4"), PRESETS["preview"], Path("luts"))


def test_escape_ffmpeg_filter_path_escapes_colons() -> None:
    escaped = escape_ffmpeg_filter_path(Path("C:/Users/Test/sub.ass"))
    assert r"\:" in escaped
