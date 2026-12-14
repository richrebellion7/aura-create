"""Media probing (ffprobe / Pillow), magic-byte classification, and perceptual hashing."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image

from aura.modules.media.schemas import MediaKind, ProbeInfo

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".bmp"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".aac", ".m4a", ".flac", ".ogg"}

HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}


def detect_media_kind(path: Path) -> MediaKind:
    """Classify a media file using magic bytes first, falling back to extension."""
    with path.open("rb") as f:
        header = f.read(32)
    if header.startswith(b"\xff\xd8\xff") or header.startswith(b"\x89PNG\r\n\x1a\n") or header.startswith(b"BM"):
        return "photo"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "photo"
    if header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        return "audio"
    if header[:3] == b"ID3" or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        return "audio"
    if header.startswith(b"fLaC") or header.startswith(b"OggS"):
        return "audio"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "video"
    if len(header) >= 12 and header[4:8] == b"ftyp":
        major = header[8:12]
        if major in {b"M4A ", b"M4B "}:
            return "audio"
        if major in {b"heic", b"heix", b"mif1", b"avif"}:
            return "photo"
        return "video"

    ext = path.suffix.lower()
    if ext in PHOTO_EXTENSIONS:
        return "photo"
    if ext in AUDIO_EXTENSIONS:
        return "audio"
    if ext in VIDEO_EXTENSIONS:
        return "video"
    raise ValueError(f"Unsupported or unrecognized media file: {path}")


def compute_dhash(image_path: Path, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (dHash) hex string for near-duplicate detection."""
    with Image.open(image_path) as img:
        gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
        pixels = list(gray.getdata())
    bits: list[str] = []
    for row in range(hash_size):
        row_start = row * (hash_size + 1)
        for col in range(hash_size):
            bits.append("1" if pixels[row_start + col] > pixels[row_start + col + 1] else "0")
    value = int("".join(bits), 2)
    return f"{value:0{hash_size * hash_size // 4}x}"


def _parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        d = float(den)
        return round(float(num) / d, 3) if d else 0.0
    return round(float(rate_str), 3)


def _extract_rotation(video_stream: dict) -> int:
    tags = video_stream.get("tags") or {}
    if "rotate" in tags:
        try:
            return int(tags["rotate"]) % 360
        except (TypeError, ValueError):
            pass
    for sd in video_stream.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                return int(sd["rotation"]) % 360
            except (TypeError, ValueError):
                pass
    return 0


def probe_media(path: Path, ffprobe_bin: str = "ffprobe") -> tuple[MediaKind, ProbeInfo]:
    """Probe a video, photo, or audio file using Pillow / ffprobe without shell interpolation."""
    kind = detect_media_kind(path)
    if kind == "photo":
        with Image.open(path) as img:
            w, h = img.size
            fmt = (img.format or path.suffix.lstrip(".")).lower()
        return kind, ProbeInfo(
            duration=0.0,
            width=w,
            height=h,
            fps=0.0,
            rotation=0,
            codec=fmt,
            color_space="srgb",
            is_hdr=False,
            has_audio=False,
        )

    cmd = [
        ffprobe_bin,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True, shell=False)
    payload = json.loads(proc.stdout)
    streams = payload.get("streams") or []
    fmt = payload.get("format") or {}

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = float(fmt.get("duration") or (video_stream or audio_stream or {}).get("duration") or 0.0)
    if kind == "audio" or video_stream is None:
        sr = int(audio_stream["sample_rate"]) if audio_stream and audio_stream.get("sample_rate") else None
        ch = int(audio_stream["channels"]) if audio_stream and audio_stream.get("channels") else None
        return "audio", ProbeInfo(
            duration=duration,
            width=1,
            height=1,
            fps=0.0,
            codec=(audio_stream or {}).get("codec_name", "unknown"),
            has_audio=True,
            audio_sample_rate=sr,
            audio_channels=ch,
        )

    width = int(video_stream.get("width") or 1)
    height = int(video_stream.get("height") or 1)
    rotation = _extract_rotation(video_stream)
    if rotation in (90, 270):
        width, height = height, width

    fps = _parse_fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate"))
    color_transfer = (video_stream.get("color_transfer") or "").lower()
    color_space = (video_stream.get("color_space") or "unknown").lower()
    is_hdr = color_transfer in HDR_TRANSFERS

    sr = int(audio_stream["sample_rate"]) if audio_stream and audio_stream.get("sample_rate") else None
    ch = int(audio_stream["channels"]) if audio_stream and audio_stream.get("channels") else None

    return "video", ProbeInfo(
        duration=duration,
        width=width,
        height=height,
        fps=fps,
        rotation=rotation,
        codec=video_stream.get("codec_name", "unknown"),
        color_space=color_space,
        is_hdr=is_hdr,
        has_audio=audio_stream is not None,
        audio_sample_rate=sr,
        audio_channels=ch,
    )
