"""End-to-end M0 media ingest pipeline with content-hash caching and live progress."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable
from uuid import NAMESPACE_URL, uuid5

from aura.core.cache import LocalCache, sha256_file
from aura.core.config import Settings
from aura.core.logging import get_logger
from aura.modules.media.audio import analyze_audio_file
from aura.modules.media.normalise import ensure_proxy_and_thumbnail
from aura.modules.media.probe import compute_dhash, detect_media_kind, probe_media
from aura.modules.media.scenes import DetectedScene, detect_video_scenes
from aura.modules.media.schemas import AssetRecord, SceneAnalysisLLM, SceneRecord
from aura.providers.llm.base import LLMProvider

logger = get_logger(__name__)

_SCENE_ANALYSIS_SYSTEM = (
    "You are an expert vertical travel & lifestyle video editor analysing raw footage frames. "
    "Evaluate composition, lighting, stability, subject focus, and usability accurately. "
    "Return strictly valid JSON matching the schema."
)


def _deterministic_asset_uuid(content_hash: str):
    return uuid5(NAMESPACE_URL, f"aura:asset:{content_hash}")


def ingest_asset(
    path: Path,
    cache: LocalCache,
    llm: LLMProvider,
    settings: Settings,
    *,
    photo_default_duration: float = 4.0,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> AssetRecord:
    """Probe, hash, normalise, detect scenes, and analyse an asset once (cached by SHA-256)."""

    def report(pct: int, stage: str) -> None:
        if progress_cb:
            progress_cb(pct, stage)

    report(1, f"Hashing {path.name}")
    content_hash = sha256_file(
        path,
        progress_cb=lambda frac: report(1 + int(frac * 7), f"Hashing {path.name} ({int(frac * 100)}%)"),
    )
    cached = cache.get_model("assets", content_hash, AssetRecord)
    if cached is not None:
        logger.info("Cache hit for %s (%s) -> 0 AI calls", path.name, content_hash[:10])
        report(100, f"Cache hit for {path.name}")
        return cached

    if cancel_check and cancel_check():
        raise RuntimeError("Ingest cancelled by user")

    report(9, f"Probing {path.name}")
    kind, probe = probe_media(path, ffprobe_bin=settings.ffprobe_bin)
    asset_id = _deterministic_asset_uuid(content_hash)
    logger.info("Ingesting %s [%s, %.2fs]", path.name, kind, probe.duration)

    if kind == "audio":
        report(35, f"Extracting BPM & beats for {path.name}")
        wav_cache = cache.path_for("audio_wav", content_hash, ".wav")
        audio_info = analyze_audio_file(
            path,
            cache_wav_path=wav_cache,
            ffmpeg_bin=settings.ffmpeg_bin,
        )
        record = AssetRecord(
            asset_id=asset_id,
            source_path=str(path.resolve()),
            filename=path.name,
            kind="audio",
            content_hash=content_hash,
            probe=probe,
            audio=audio_info,
        )
        cache.set_model("assets", content_hash, record)
        report(100, f"Analysed {path.name}")
        return record

    proxy_target = cache.path_for("proxies", content_hash, ".mp4")
    thumb_target = cache.path_for("thumbnails", content_hash, ".jpg")
    proxy_path, thumb_path = ensure_proxy_and_thumbnail(
        path,
        kind,
        probe,
        proxy_target,
        thumb_target,
        ffmpeg_bin=settings.ffmpeg_bin,
        progress_cb=lambda frac: report(
            10 + int(frac * 52),
            f"Encoding 720p proxy for {path.name} ({int(frac * 100)}%)",
        ),
        cancel_check=cancel_check,
    )
    phash = compute_dhash(thumb_path) if thumb_path and thumb_path.exists() else None

    scenes: list[SceneRecord] = []
    if kind == "photo":
        report(70, f"Analysing photo {path.name} with Gemini")
        frame_for_ai = [thumb_path] if thumb_path else [path]
        prompt = (
            f"Analyse this photograph ({path.name}, {probe.width}x{probe.height}) for a 9:16 vertical reel. "
            "Describe the scene, shot type, lighting, aesthetic score (1-10), usability, and normalized "
            "subject center coordinates (subject_center_x, subject_center_y in [0,1])."
        )
        result = llm.analyze_media(
            frame_for_ai,
            prompt,
            SceneAnalysisLLM,
            system_instruction=_SCENE_ANALYSIS_SYSTEM,
        )
        scenes.append(
            SceneRecord(
                scene_id=f"{content_hash[:8]}_photo_000",
                asset_id=asset_id,
                start=0.0,
                end=photo_default_duration,
                frame_paths=[str(p) for p in frame_for_ai],
                analysis=result.data,
            )
        )
    else:
        assert proxy_path is not None
        report(64, f"Detecting scenes in {path.name}")
        frames_dir = cache.root / "frames" / content_hash
        detected = detect_video_scenes(proxy_path, probe.duration, frames_dir)
        total_sc = max(1, len(detected))

        def _analyse_one(idx_sc: tuple[int, DetectedScene]) -> tuple[int, DetectedScene, SceneAnalysisLLM]:
            idx, sc = idx_sc
            scene_cache_key = f"{content_hash}_{sc.scene_id}"
            cached_scene = cache.get_model("scenes", scene_cache_key, SceneAnalysisLLM)
            if cached_scene is not None:
                return idx, sc, cached_scene
            prompt = (
                f"Analyse scene {idx + 1} ({sc.start:.2f}s to {sc.end:.2f}s) of video {path.name}. "
                "These sampled frames are from this single scene. Describe the action/subject, "
                "camera motion, shot type, lighting, aesthetic score (1-10), usability "
                "(mark usable=false if blurry, black, overly shaky, or unusable), and subject center [0,1]."
            )
            ai_res = llm.analyze_media(
                sc.frame_paths,
                prompt,
                SceneAnalysisLLM,
                system_instruction=_SCENE_ANALYSIS_SYSTEM,
            )
            cache.set_model("scenes", scene_cache_key, ai_res.data)
            return idx, sc, ai_res.data

        results_by_idx: dict[int, tuple[DetectedScene, SceneAnalysisLLM]] = {}
        report(75, f"Analysing {len(detected)} scene(s) with Gemini")
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(_analyse_one, (idx, sc)): idx for idx, sc in enumerate(detected)}
            completed = 0
            for fut in as_completed(futures):
                if cancel_check and cancel_check():
                    raise RuntimeError("Ingest cancelled by user")
                idx, sc, analysis = fut.result()
                results_by_idx[idx] = (sc, analysis)
                completed += 1
                report(
                    75 + int((completed / total_sc) * 23),
                    f"Analysing scenes {completed}/{total_sc} for {path.name}",
                )

        for idx in range(len(detected)):
            sc, analysis = results_by_idx[idx]
            scenes.append(
                SceneRecord(
                    scene_id=f"{content_hash[:8]}_{sc.scene_id}",
                    asset_id=asset_id,
                    start=sc.start,
                    end=sc.end,
                    frame_paths=[str(p) for p in sc.frame_paths],
                    analysis=analysis,
                )
            )

    record = AssetRecord(
        asset_id=asset_id,
        source_path=str(path.resolve()),
        filename=path.name,
        kind=kind,
        content_hash=content_hash,
        perceptual_hash=phash,
        probe=probe,
        proxy_path=str(proxy_path) if proxy_path else None,
        thumbnail_path=str(thumb_path) if thumb_path else None,
        scenes=scenes,
        audio=None,
    )
    cache.set_model("assets", content_hash, record)
    report(100, f"Analysed {path.name}")
    return record


def ingest_directory(
    media_dir: Path,
    cache: LocalCache,
    llm: LLMProvider,
    settings: Settings,
) -> list[AssetRecord]:
    """Ingest all supported video/photo assets in a directory (sorted deterministically)."""
    records: list[AssetRecord] = []
    for item in sorted(media_dir.iterdir()):
        if not item.is_file():
            continue
        try:
            kind = detect_media_kind(item)
        except ValueError:
            continue
        if kind in ("video", "photo"):
            records.append(ingest_asset(item, cache, llm, settings))
    return records
