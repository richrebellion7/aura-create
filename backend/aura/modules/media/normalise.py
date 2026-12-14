"""Video normalisation to 720p CFR 30fps SDR proxy and thumbnail generation."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from aura.modules.media.schemas import MediaKind, ProbeInfo


def build_proxy_command(
    source_path: Path,
    proxy_path: Path,
    probe: ProbeInfo,
    ffmpeg_bin: str = "ffmpeg",
    *,
    use_hwaccel: bool = True,
) -> list[str]:
    """Build deterministic FFmpeg argv to create a 720p 30fps H.264 SDR analysis proxy."""
    vf_parts = [
        "scale='if(gte(iw,ih),min(1280,iw),-2)':'if(gte(iw,ih),-2,min(1280,ih))':flags=fast_bilinear",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "fps=30",
    ]
    if probe.is_hdr:
        vf_parts.append("zscale=t=linear:npl=100,format=gbrpf32le,tonemap=hable,zscale=p=bt709:t=bt709:m=bt709,format=yuv420p")
    else:
        vf_parts.append("format=yuv420p")

    cmd = [ffmpeg_bin, "-nostdin", "-y"]
    if use_hwaccel:
        cmd.extend(["-hwaccel", "auto"])
    cmd.extend(
        [
            "-i",
            str(source_path),
            "-vf",
            ",".join(vf_parts),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "26",
            "-threads",
            "0",
            "-an",
            str(proxy_path),
        ]
    )
    return cmd


def _run_ffmpeg_with_progress(
    cmd: list[str],
    duration_s: float,
    progress_cb: Callable[[float], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> None:
    """Run FFmpeg with -progress pipe:1 without stderr pipe deadlock."""
    if progress_cb is None and cancel_check is None:
        subprocess.run(cmd, capture_output=True, text=True, check=True, shell=False)
        return

    prog_cmd = [cmd[0], "-nostdin", "-progress", "pipe:1", "-nostats", *cmd[1:]]
    if progress_cb:
        progress_cb(0.0)

    # Write stderr to a TemporaryFile instead of subprocess.PIPE so FFmpeg never blocks
    # waiting for stderr to be drained while Python reads stdout progress lines.
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as err_file:
        proc = subprocess.Popen(
            prog_cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=err_file,
            text=True,
            shell=False,
        )
        try:
            assert proc.stdout is not None
            last_pct = -1.0
            for line in proc.stdout:
                if cancel_check and cancel_check():
                    proc.kill()
                    proc.wait()
                    raise RuntimeError("Proxy encoding cancelled by user")
                if line.startswith("out_time_ms=") and duration_s > 0:
                    raw = line.split("=", 1)[1].strip()
                    if raw.isdigit():
                        elapsed_s = int(raw) / 1_000_000.0
                        pct = min(1.0, max(0.0, elapsed_s / duration_s))
                        if pct - last_pct >= 0.02 or pct >= 0.99:
                            last_pct = pct
                            if progress_cb:
                                progress_cb(pct)
            rc = proc.wait()
            if rc != 0:
                err_file.seek(0)
                stderr_text = err_file.read()
                raise subprocess.CalledProcessError(rc, prog_cmd, stderr=stderr_text)
        except Exception:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            raise


def ensure_proxy_and_thumbnail(
    source_path: Path,
    kind: MediaKind,
    probe: ProbeInfo,
    proxy_path: Path,
    thumbnail_path: Path,
    ffmpeg_bin: str = "ffmpeg",
    *,
    progress_cb: Callable[[float], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[Path | None, Path | None]:
    """Create analysis proxy (for videos) and poster thumbnail (for videos and photos)."""
    thumbnail_path.parent.mkdir(parents=True, exist_ok=True)
    if kind == "audio":
        return None, None

    if kind == "photo":
        if not thumbnail_path.exists():
            cmd = [
                ffmpeg_bin,
                "-nostdin",
                "-y",
                "-i",
                str(source_path),
                "-vf",
                "scale='min(720,iw)':-2",
                "-frames:v",
                "1",
                str(thumbnail_path),
            ]
            subprocess.run(cmd, capture_output=True, text=True, check=True, shell=False)
        return None, thumbnail_path

    proxy_path.parent.mkdir(parents=True, exist_ok=True)
    if not proxy_path.exists() or proxy_path.stat().st_size == 0:
        tmp_proxy = proxy_path.with_suffix(".tmp.mp4")
        tmp_proxy.unlink(missing_ok=True)
        try:
            cmd = build_proxy_command(source_path, tmp_proxy, probe, ffmpeg_bin=ffmpeg_bin, use_hwaccel=True)
            try:
                _run_ffmpeg_with_progress(cmd, probe.duration, progress_cb=progress_cb, cancel_check=cancel_check)
            except subprocess.CalledProcessError:
                # Fallback without -hwaccel auto if decoder does not support hardware path
                tmp_proxy.unlink(missing_ok=True)
                cmd = build_proxy_command(source_path, tmp_proxy, probe, ffmpeg_bin=ffmpeg_bin, use_hwaccel=False)
                _run_ffmpeg_with_progress(cmd, probe.duration, progress_cb=progress_cb, cancel_check=cancel_check)
            tmp_proxy.replace(proxy_path)
        except Exception:
            tmp_proxy.unlink(missing_ok=True)
            raise

    if not thumbnail_path.exists():
        seek_t = min(max(probe.duration * 0.2, 0.0), max(probe.duration - 0.1, 0.0))
        cmd = [
            ffmpeg_bin,
            "-nostdin",
            "-y",
            "-ss",
            f"{seek_t:.3f}",
            "-i",
            str(proxy_path),
            "-frames:v",
            "1",
            "-vf",
            "scale='min(720,iw)':-2",
            str(thumbnail_path),
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=True, shell=False)

    return proxy_path, thumbnail_path
