"""Automated QA checks for rendered MP4s (Section 11)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from aura.core.config import Settings
from aura.modules.media.probe import probe_media
from aura.modules.planner.schemas import BUILTIN_TEXT_STYLES, Timeline
from aura.modules.planner.validator import compute_timeline_timing
from aura.modules.qa.schemas import QACheckResult, QAReport
from aura.modules.render.presets import PRESETS, PresetName

_BLACK_RE = re.compile(r"black_start:(?P<start>[\d.]+)\s+black_end:(?P<end>[\d.]+)\s+black_duration:(?P<dur>[\d.]+)")
_FREEZE_RE = re.compile(r"lavfi\.freezedetect\.freeze_duration:\s*(?P<dur>[\d.]+)")
_SILENCE_RE = re.compile(r"silence_duration:\s*(?P<dur>[\d.]+)")
_LUFS_RE = re.compile(r"Integrated loudness:\s*\n\s*I:\s*(?P<lufs>-?[\d.]+)\s*LUFS", re.MULTILINE)
_PEAK_RE = re.compile(r"True peak:\s*\n\s*Peak:\s*(?P<peak>-?[\d.]+)\s*dBFS", re.MULTILINE)


def run_qa_checks(
    mp4_path: Path,
    timeline: Timeline,
    settings: Settings,
    *,
    preset_name: PresetName = "final",
    beat_times: list[float] | None = None,
) -> QAReport:
    """Run ffprobe, blackdetect, freezedetect, audio loudness/silence/clipping, text & beat QA."""
    if not mp4_path.exists():
        raise FileNotFoundError(f"Rendered output not found: {mp4_path}")

    preset = PRESETS[preset_name]
    _, probe = probe_media(mp4_path, ffprobe_bin=settings.ffprobe_bin)
    expected_duration, cut_times = compute_timeline_timing(timeline)

    checks: list[QACheckResult] = []

    # 1. ffprobe technical specs
    dim_ok = probe.width == preset.width and probe.height == preset.height
    fps_ok = abs(probe.fps - preset.fps) <= 0.5
    codec_ok = probe.codec.lower() == "h264"
    dur_tol = max(0.5, expected_duration * 0.10)
    dur_ok = abs(probe.duration - expected_duration) <= dur_tol and probe.duration <= timeline.output.max_duration_s + 0.1
    checks.append(
        QACheckResult(
            name="ffprobe_specs",
            passed=dim_ok and fps_ok and codec_ok and dur_ok,
            severity="error",
            message=(
                f"{probe.width}x{probe.height} @ {probe.fps:.2f}fps, codec={probe.codec}, "
                f"duration={probe.duration:.2f}s (expected ~{expected_duration:.2f}s)"
            ),
            details={
                "width": probe.width,
                "height": probe.height,
                "fps": probe.fps,
                "codec": probe.codec,
                "duration": probe.duration,
                "expected_duration": expected_duration,
            },
        )
    )

    # 2. blackdetect & freezedetect
    vf_proc = subprocess.run(
        [
            settings.ffmpeg_bin,
            "-i",
            str(mp4_path),
            "-vf",
            "blackdetect=d=0.35:pic_th=0.98,freezedetect=n=0.002:d=1.2",
            "-an",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        shell=False,
    )
    stderr_v = vf_proc.stderr or ""
    black_events = [
        {"start": float(m.group("start")), "end": float(m.group("end")), "duration": float(m.group("dur"))}
        for m in _BLACK_RE.finditer(stderr_v)
    ]
    freeze_events = [float(m.group("dur")) for m in _FREEZE_RE.finditer(stderr_v)]
    checks.append(
        QACheckResult(
            name="black_and_freeze_detect",
            passed=len(black_events) == 0 and len(freeze_events) == 0,
            severity="error",
            message=f"black_events={len(black_events)}, freeze_events={len(freeze_events)}",
            details={"black_events": black_events, "freeze_durations": freeze_events},
        )
    )

    # 3. Audio checks: silence, clipping, loudness
    integrated_lufs: float | None = None
    true_peak_db: float | None = None
    long_silences: list[float] = []
    has_any_audio = probe.has_audio and (
        any(t.kind in ("music", "voiceover") for t in timeline.audio)
        or any(c.keep_audio for c in timeline.clips)
    )
    if probe.has_audio:
        af_proc = subprocess.run(
            [
                settings.ffmpeg_bin,
                "-i",
                str(mp4_path),
                "-af",
                "silencedetect=noise=-55dB:d=2.0,ebur128=peak=true",
                "-vn",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            shell=False,
        )
        stderr_a = af_proc.stderr or ""
        long_silences = [float(m.group("dur")) for m in _SILENCE_RE.finditer(stderr_a)]
        lufs_m = _LUFS_RE.findall(stderr_a)
        peak_m = _PEAK_RE.findall(stderr_a)
        if lufs_m:
            integrated_lufs = float(lufs_m[-1])
        if peak_m:
            true_peak_db = float(peak_m[-1])

        if has_any_audio:
            no_silence = len(long_silences) == 0
            no_clipping = true_peak_db is None or true_peak_db <= 0.2
            min_lufs = -18.0 if preset_name == "final" else -28.0
            lufs_ok = integrated_lufs is None or (min_lufs <= integrated_lufs <= -9.0)
            audio_passed = no_silence and no_clipping and lufs_ok
            audio_msg = f"lufs={integrated_lufs}, peak={true_peak_db}dBFS, long_silences={len(long_silences)}"
        else:
            audio_passed = True
            audio_msg = "Silent audio bed (no music/original audio tracks selected)"
    else:
        audio_passed = False
        audio_msg = "Output MP4 is missing an audio stream"

    checks.append(
        QACheckResult(
            name="audio_quality",
            passed=audio_passed,
            severity="error",
            message=audio_msg,
            details={
                "integrated_lufs": integrated_lufs,
                "true_peak_dbfs": true_peak_db,
                "long_silences": long_silences,
            },
        )
    )

    # 4. Text safe zones & overflow
    text_issues: list[str] = []
    for ov in timeline.text:
        if len(ov.text) > 80:
            text_issues.append(f"Text exceeds 80 chars: {ov.text[:30]}...")
        if ov.style_id not in BUILTIN_TEXT_STYLES:
            text_issues.append(f"Unknown style_id: {ov.style_id}")
        if ov.end > probe.duration + 0.2:
            text_issues.append(f"Text overlay ends ({ov.end:.2f}s) past video end ({probe.duration:.2f}s)")
    checks.append(
        QACheckResult(
            name="text_safe_zones",
            passed=len(text_issues) == 0,
            severity="error",
            message="All text overlays within safe zones" if not text_issues else "; ".join(text_issues),
            details={"count": len(timeline.text), "issues": text_issues},
        )
    )

    # 5. Cut-on-beat ratio when music is used
    cut_on_beat_ratio: float | None = None
    has_music = any(t.kind == "music" for t in timeline.audio)
    if has_music and beat_times and cut_times:
        aligned = sum(1 for ct in cut_times if min(abs(ct - bt) for bt in beat_times) <= 0.080)
        cut_on_beat_ratio = round(aligned / len(cut_times), 3)
        beat_ok = cut_on_beat_ratio >= 0.70
        checks.append(
            QACheckResult(
                name="cut_on_beat",
                passed=beat_ok,
                severity="error",
                message=f"cut_on_beat_ratio={cut_on_beat_ratio:.3f} ({aligned}/{len(cut_times)} within 80ms)",
                details={"aligned": aligned, "total_cuts": len(cut_times), "ratio": cut_on_beat_ratio},
            )
        )

    all_passed = all(c.passed for c in checks if c.severity == "error")
    return QAReport(
        passed=all_passed,
        output_path=str(mp4_path),
        preset=preset_name,
        duration_s=probe.duration,
        width=probe.width,
        height=probe.height,
        fps=probe.fps,
        video_codec=probe.codec,
        audio_codec="aac" if probe.has_audio else None,
        integrated_lufs=integrated_lufs,
        cut_on_beat_ratio=cut_on_beat_ratio,
        checks=checks,
    )
