"""Audio analysis using librosa (BPM, beat timestamps, energy curve) and FFmpeg."""

from __future__ import annotations

import subprocess
from pathlib import Path

import librosa
import numpy as np

from aura.modules.media.schemas import AudioAnalysis


def analyze_audio_file(
    audio_path: Path,
    *,
    cache_wav_path: Path | None = None,
    ffmpeg_bin: str = "ffmpeg",
) -> AudioAnalysis:
    """Extract BPM, beat timestamps, and normalized energy curve from an audio file."""
    load_path = audio_path
    if audio_path.suffix.lower() not in {".wav", ".flac", ".ogg"} and cache_wav_path is not None:
        if not cache_wav_path.exists():
            cache_wav_path.parent.mkdir(parents=True, exist_ok=True)
            cmd = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(audio_path),
                "-ac",
                "1",
                "-ar",
                "22050",
                str(cache_wav_path),
            ]
            subprocess.run(cmd, capture_output=True, text=True, check=True, shell=False)
        load_path = cache_wav_path

    y, sr = librosa.load(str(load_path), sr=22050, mono=True)
    duration = round(float(librosa.get_duration(y=y, sr=sr)), 3)
    if len(y) == 0 or duration <= 0.0:
        return AudioAnalysis(duration=0.0, bpm=0.0, beat_times=[], energy_curve=[])

    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    bpm_val = float(np.atleast_1d(tempo)[0])
    beat_times = [round(float(t), 3) for t in librosa.frames_to_time(beat_frames, sr=sr)]

    # Downsampled 1-second energy curve normalized to [0, 1]
    rms = librosa.feature.rms(y=y)[0]
    times = librosa.times_like(rms, sr=sr)
    n_bins = max(1, int(np.ceil(duration)))
    curve: list[float] = []
    max_rms = float(np.max(rms)) if len(rms) > 0 else 1.0
    max_rms = max(max_rms, 1e-6)
    for sec in range(n_bins):
        mask = (times >= sec) & (times < sec + 1)
        val = float(np.mean(rms[mask])) / max_rms if np.any(mask) else 0.0
        curve.append(round(min(max(val, 0.0), 1.0), 3))

    return AudioAnalysis(
        duration=duration,
        bpm=round(bpm_val, 2),
        beat_times=beat_times,
        energy_curve=curve,
        speech_present=False,
    )
