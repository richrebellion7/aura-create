"""Integration test exercising real FFmpeg render, librosa audio, reference extractor, and QA."""

from __future__ import annotations

import math
import subprocess
import wave
from pathlib import Path
from uuid import uuid4

import numpy as np
from PIL import Image, ImageDraw

from aura.core.cache import LocalCache
from aura.core.config import get_settings
from aura.modules.media.audio import analyze_audio_file
from aura.modules.media.normalise import ensure_proxy_and_thumbnail
from aura.modules.media.probe import probe_media
from aura.modules.media.scenes import detect_video_scenes
from aura.modules.media.schemas import AssetRecord
from aura.modules.planner.beat_sync import snap_timeline_to_beats
from aura.modules.planner.schemas import AudioTrack, Clip, Grade, Output, TextOverlay, Timeline, Transition
from aura.modules.planner.validator import validate_timeline
from aura.modules.qa.checker import run_qa_checks
from aura.modules.references.extractor import extract_style_blueprint
from aura.modules.render.renderer import render_timeline


def _write_beat_wav(path: Path, duration_s: float = 12.0, bpm: float = 120.0) -> None:
    sr = 22050
    t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)
    signal = 0.08 * np.sin(2 * math.pi * 220.0 * t)
    beat_interval = 60.0 / bpm
    for b in np.arange(0.0, duration_s, beat_interval):
        idx = int(b * sr)
        burst_len = min(int(0.08 * sr), len(signal) - idx)
        if burst_len > 0:
            env = np.exp(-np.linspace(0, 6, burst_len))
            signal[idx : idx + burst_len] += 0.65 * env * np.sin(2 * math.pi * 110.0 * np.arange(burst_len) / sr)
    pcm = np.clip(signal * 32767, -32767, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _make_sample_video(path: Path, ffmpeg_bin: str, color: str, duration_s: float = 4.0) -> None:
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size=720x1280:rate=30:duration={duration_s}",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:size=720x1280:rate=30:duration={duration_s}",
        "-filter_complex",
        "[0:v][1:v]blend=all_mode=addition:all_opacity=0.35[v]",
        "-map",
        "[v]",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, shell=False)


def test_real_ffmpeg_reference_render_and_qa(tmp_path: Path) -> None:
    settings = get_settings()
    cache = LocalCache(tmp_path / "cache")

    clip1 = tmp_path / "clip1.mp4"
    clip2 = tmp_path / "clip2.mp4"
    photo = tmp_path / "photo.jpg"
    music = tmp_path / "song.wav"
    ref_vid = tmp_path / "ref.mp4"

    _make_sample_video(clip1, settings.ffmpeg_bin, "0x114488", duration_s=4.0)
    _make_sample_video(clip2, settings.ffmpeg_bin, "0x884411", duration_s=4.0)
    _write_beat_wav(music, duration_s=12.0, bpm=120.0)

    img = Image.new("RGB", (1200, 1600), (40, 110, 180))
    draw = ImageDraw.Draw(img)
    draw.ellipse((350, 500, 850, 1000), fill=(255, 190, 90))
    img.save(photo, quality=90)

    # Create a 2-shot reference video with audio
    subprocess.run(
        [
            settings.ffmpeg_bin,
            "-y",
            "-i",
            str(clip1),
            "-i",
            str(clip2),
            "-i",
            str(music),
            "-filter_complex",
            "[0:v]trim=0:2,setpts=PTS-STARTPTS[v0];[1:v]trim=0:2,setpts=PTS-STARTPTS[v1];[v0][v1]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
            "-t",
            "4.0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(ref_vid),
        ],
        check=True,
        capture_output=True,
        shell=False,
    )

    blueprint = extract_style_blueprint(ref_vid, cache, settings)
    assert blueprint.pacing.avg_shot_s > 0.5
    assert blueprint.audio.bpm > 60.0

    _, p1 = probe_media(clip1, ffprobe_bin=settings.ffprobe_bin)
    _, p2 = probe_media(clip2, ffprobe_bin=settings.ffprobe_bin)
    _, pp = probe_media(photo, ffprobe_bin=settings.ffprobe_bin)
    _, pm = probe_media(music, ffprobe_bin=settings.ffprobe_bin)
    audio_info = analyze_audio_file(music)

    progress_ticks: list[float] = []
    proxy1, _ = ensure_proxy_and_thumbnail(
        clip1,
        "video",
        p1,
        tmp_path / "p1.mp4",
        tmp_path / "t1.jpg",
        ffmpeg_bin=settings.ffmpeg_bin,
        progress_cb=progress_ticks.append,
        cancel_check=lambda: False,
    )
    assert proxy1 is not None and proxy1.exists()
    assert len(progress_ticks) >= 1 and progress_ticks[0] == 0.0
    scenes1 = detect_video_scenes(proxy1, p1.duration, tmp_path / "frames1")
    assert len(scenes1) >= 1

    a1 = AssetRecord(asset_id=uuid4(), source_path=str(clip1), filename="clip1.mp4", kind="video", content_hash="h1", probe=p1, proxy_path=str(proxy1))
    a2 = AssetRecord(asset_id=uuid4(), source_path=str(clip2), filename="clip2.mp4", kind="video", content_hash="h2", probe=p2)
    a3 = AssetRecord(asset_id=uuid4(), source_path=str(photo), filename="photo.jpg", kind="photo", content_hash="h3", probe=pp)
    am = AssetRecord(asset_id=uuid4(), source_path=str(music), filename="song.wav", kind="audio", content_hash="hm", probe=pm, audio=audio_info)
    assets_by_id = {a.asset_id: a for a in (a1, a2, a3, am)}

    tl = Timeline(
        output=Output(width=1080, height=1920, fps=30, max_duration_s=12.0),
        clips=[
            Clip(id="c1", asset_id=a1.asset_id, scene_id="s1", src_in=0.0, src_out=2.2),
            Clip(
                id="c2",
                asset_id=a2.asset_id,
                scene_id="s2",
                src_in=0.0,
                src_out=2.4,
                transition_in=Transition(type="dissolve", duration=0.4),
            ),
            Clip(id="c3", asset_id=a3.asset_id, scene_id="s3", src_in=0.0, src_out=2.5, motion="zoom_in"),
        ],
        text=[TextOverlay(text="AuraCreate QA Test", start=0.3, end=2.5, position="bottom", style_id="clean_white")],
        audio=[AudioTrack(kind="music", asset_id=am.asset_id, fade_in=0.2, fade_out=0.4)],
        global_grade=Grade(saturation=1.1, contrast=1.05, lut_id="crisp_natural"),
    )
    tl = snap_timeline_to_beats(tl, audio_info.beat_times, assets_by_id)
    val_report = validate_timeline(tl, assets_by_id, target_duration_s=6.5, beat_times=audio_info.beat_times)
    assert val_report.valid, val_report.errors

    out_mp4 = tmp_path / "final_1080x1920.mp4"
    render_timeline(tl, assets_by_id, out_mp4, cache, settings, preset_name="final")
    assert out_mp4.exists()

    qa = run_qa_checks(out_mp4, tl, settings, preset_name="final", beat_times=audio_info.beat_times)
    assert qa.passed, qa.model_dump_json(indent=2)
    assert qa.width == 1080 and qa.height == 1920
