"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def resolve_binary(name: str) -> str:
    """Resolve an executable from PATH, falling back to WinGet FFmpeg package location on Windows."""
    found = shutil.which(name)
    if found:
        return found
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        pkg_root = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
        if pkg_root.exists():
            matches = sorted(pkg_root.glob(f"Gyan.FFmpeg*/**/bin/{name}.exe"))
            if matches:
                return str(matches[-1])
    return name


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for AuraCreate M0."""

    gemini_api_key: str | None = field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    )
    gemini_model: str = field(
        default_factory=lambda: os.getenv("AURA_GEMINI_MODEL", "gemini-2.5-flash")
    )
    gemini_embed_model: str = field(
        default_factory=lambda: os.getenv("AURA_GEMINI_EMBED_MODEL", "text-embedding-004")
    )
    cache_dir: Path = field(
        default_factory=lambda: Path(os.getenv("AURA_CACHE_DIR", ".aura_cache"))
    )
    ffmpeg_bin: str = field(
        default_factory=lambda: os.getenv("AURA_FFMPEG_BIN") or resolve_binary("ffmpeg")
    )
    ffprobe_bin: str = field(
        default_factory=lambda: os.getenv("AURA_FFPROBE_BIN") or resolve_binary("ffprobe")
    )


def get_settings() -> Settings:
    """Return a fresh Settings instance from the current environment."""
    return Settings()
