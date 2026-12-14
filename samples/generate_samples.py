"""Generate small licensed-free synthetic sample clips, photos, reference reel, and beat track in samples/."""

from __future__ import annotations

import math
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from aura.core.config import get_settings


def _generate_beat_music(wav_path: Path, mp3_path: Path, ffmpeg_bin: str, duration_s: float = 35.0, bpm: float = 120.0) -> None:
    sr = 22050
    t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)
    # Warm ambient chord + rhythmic beat pulse
    pad = (
        0.07 * np.sin(2 * math.pi * 220.0 * t)
        + 0.05 * np.sin(2 * math.pi * 277.18 * t)
        + 0.05 * np.sin(2 * math.pi * 329.63 * t)
    )
    beat_interval = 60.0 / bpm
    for b in np.arange(0.0, duration_s, beat_interval):
        idx = int(b * sr)
        burst_len = min(int(0.09 * sr), len(pad) - idx)
        if burst_len > 0:
            env = np.exp(-np.linspace(0, 7, burst_len))
            pad[idx : idx + burst_len] += 0.55 * env * np.sin(2 * math.pi * 95.0 * np.arange(burst_len) / sr)

    pcm = np.clip(pad * 32767, -32767, 32767).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    subprocess.run(
        [ffmpeg_bin, "-y", "-i", str(wav_path), "-b:a", "192k", str(mp3_path)],
        check=True,
        capture_output=True,
        shell=False,
    )
    wav_path.unlink(missing_ok=True)


def _generate_clip(path: Path, ffmpeg_bin: str, tint: str, duration_s: float = 6.0, landscape: bool = False) -> None:
    size = "1280x720" if landscape else "720x1280"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={size}:rate=30:duration={duration_s}",
            "-f",
            "lavfi",
            "-i",
            f"color=c={tint}:size={size}:rate=30:duration={duration_s}",
            "-filter_complex",
            "[0:v][1:v]blend=all_mode=addition:all_opacity=0.32[v]",
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
        capture_output=True,
        shell=False,
    )


def _generate_photo(path: Path, bg: tuple[int, int, int], accent: tuple[int, int, int]) -> None:
    img = Image.new("RGB", (1440, 1920), bg)
    draw = ImageDraw.Draw(img)
    draw.ellipse((320, 480, 1120, 1280), fill=accent)
    draw.rectangle((0, 1300, 1440, 1920), fill=(max(0, bg[0] - 25), max(0, bg[1] - 25), max(0, bg[2] - 10)))
    img.save(path, quality=92)


def main() -> None:
    settings = get_settings()
    samples_dir = Path(__file__).resolve().parent
    clips_dir = samples_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    clip_specs = [
        ("clip_01_drone_coast.mp4", "0x1A6FA8", 6.0, True),
        ("clip_02_golden_beach.mp4", "0xC87A28", 6.0, False),
        ("clip_03_cafe_morning.mp4", "0x8C5230", 5.5, False),
        ("clip_04_city_walk.mp4", "0x385870", 6.0, False),
        ("clip_05_ocean_waves.mp4", "0x1C7C7C", 6.5, True),
        ("clip_06_sunset_horizon.mp4", "0xB84A39", 6.0, False),
    ]
    clip_paths: list[Path] = []
    for fname, tint, dur, is_land in clip_specs:
        p = clips_dir / fname
        if not p.exists():
            _generate_clip(p, settings.ffmpeg_bin, tint, duration_s=dur, landscape=is_land)
        clip_paths.append(p)

    _generate_photo(clips_dir / "photo_01_palms.jpg", (30, 95, 150), (245, 195, 95))
    _generate_photo(clips_dir / "photo_02_lighthouse.jpg", (55, 65, 95), (255, 140, 85))

    song_mp3 = samples_dir / "song.mp3"
    if not song_mp3.exists():
        _generate_beat_music(samples_dir / "song.wav", song_mp3, settings.ffmpeg_bin, duration_s=35.0, bpm=120.0)

    ref_mp4 = samples_dir / "ref.mp4"
    if not ref_mp4.exists() or ref_mp4.stat().st_size == 0:
        # Build a 10s 4-cut reference reel synced to 2.5s shots
        subprocess.run(
            [
                settings.ffmpeg_bin,
                "-y",
                "-i",
                str(clip_paths[0]),
                "-i",
                str(clip_paths[1]),
                "-i",
                str(clip_paths[2]),
                "-i",
                str(clip_paths[3]),
                "-i",
                str(song_mp3),
                "-filter_complex",
                (
                    "[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,trim=0:2.5,setpts=PTS-STARTPTS[v0];"
                    "[1:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,trim=0:2.5,setpts=PTS-STARTPTS[v1];"
                    "[2:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,trim=0:2.5,setpts=PTS-STARTPTS[v2];"
                    "[3:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,trim=0:2.5,setpts=PTS-STARTPTS[v3];"
                    "[v0][v1][v2][v3]concat=n=4:v=1:a=0[v]"
                ),
                "-map",
                "[v]",
                "-map",
                "4:a",
                "-t",
                "10.0",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(ref_mp4),
            ],
            check=True,
            capture_output=True,
            shell=False,
        )


if __name__ == "__main__":
    main()
