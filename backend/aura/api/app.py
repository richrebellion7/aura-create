"""Real FastAPI backend for AuraCreate Studio."""

from __future__ import annotations

import asyncio
import math
import os
import shutil
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from aura.api.director import (
    create_director_concept_and_timeline,
    generate_publishing_copy,
    revise_timeline_by_chat,
)
from aura.api.state import (
    ConceptRecord,
    ProfileModel,
    ProjectMessage,
    ProjectRecord,
    ReferenceRecord,
    RenderRecord,
    StudioStore,
    TimelineVersionRecord,
)
from aura.core.cache import LocalCache
from aura.core.config import Settings, get_settings
from aura.modules.media.ingest import ingest_asset
from aura.modules.media.probe import detect_media_kind
from aura.modules.planner.schemas import Timeline
from aura.modules.qa.checker import run_qa_checks
from aura.modules.references.extractor import extract_style_blueprint
from aura.modules.references.schemas import StyleBlueprint
from aura.modules.render.presets import PresetName
from aura.modules.render.renderer import render_timeline
from aura.providers.llm.base import CostTracker, ProviderConfigurationError
from aura.providers.llm.gemini import GeminiProvider


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _make_llm(settings: Settings, tracker: CostTracker | None = None) -> GeminiProvider:
    try:
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            embed_model=settings.gemini_embed_model,
            cost_tracker=tracker or CostTracker(),
        )
    except ProviderConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na > 0 and nb > 0 else 0.0


def _resolve_music_asset(
    audio_assets: list[Any],
    explicit_id: UUID | None,
    prompt_text: str,
    assets_by_str: dict[str, Any],
) -> Any | None:
    """Pick explicit music, else filename match in prompt, else user-uploaded audio before sample song."""
    if explicit_id is not None:
        found = assets_by_str.get(str(explicit_id))
        if found is not None:
            return found
    if not audio_assets:
        return None
    lower_prompt = prompt_text.lower()
    for a in reversed(audio_assets):
        stem = Path(a.filename).stem.lower()
        # Strip random 8-hex upload prefix if present (e.g. fcb9f6d4_lamberghini)
        clean_stem = stem.split("_", 1)[1] if len(stem) > 9 and "_" in stem else stem
        if clean_stem and clean_stem in lower_prompt:
            return a
    user_uploads = [a for a in audio_assets if Path(a.source_path).name != "song.mp3" or ".aura_studio" in a.source_path]
    return user_uploads[-1] if user_uploads else audio_assets[-1]


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=24, ge=1, le=100)


class CreateProjectRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    brief: str = ""
    blueprint_id: UUID | None = None
    music_asset_id: UUID | None = None


class ChatMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
    preset: PresetName = "final"
    blueprint_id: UUID | None = None
    music_asset_id: UUID | None = None


class RenderTriggerRequest(BaseModel):
    preset: PresetName = "final"


class UpdateBlueprintRequest(BaseModel):
    name: str | None = None
    avg_shot_s: float | None = Field(default=None, gt=0.2, le=20.0)
    saturation: float | None = Field(default=None, ge=0.5, le=1.8)
    contrast: float | None = Field(default=None, ge=0.7, le=1.5)
    temperature: float | None = Field(default=None, ge=-1.0, le=1.0)
    lut_id: str | None = None


def create_app(studio_dir: Path | None = None) -> FastAPI:
    settings = get_settings()
    root = _repo_root()
    env_studio = os.getenv("AURA_STUDIO_DIR")
    default_studio = Path(env_studio) if env_studio else (root / ".aura_studio")
    store_root = studio_dir or default_studio
    cache = LocalCache(settings.cache_dir if settings.cache_dir.is_absolute() else root / settings.cache_dir)
    store = StudioStore(store_root)

    raw_origins = os.getenv("AURA_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    allow_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    allow_origin_regex = os.getenv("AURA_CORS_ORIGIN_REGEX", r"https://.*\.vercel\.app") or None

    app = FastAPI(title="AuraCreate Studio API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_origin_regex=allow_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "gemini_configured": bool(settings.gemini_api_key),
            "ffmpeg_bin": settings.ffmpeg_bin,
        }

    # --- Profile & Usage ---
    @app.get("/api/me")
    def get_me() -> ProfileModel:
        return store.db.profile

    @app.patch("/api/me")
    def update_me(patch: ProfileModel) -> ProfileModel:
        with store._lock:
            store.db.profile = patch
            store._save_locked()
            return store.db.profile

    @app.get("/api/me/style-profile")
    def get_style_profile() -> StyleBlueprint | None:
        return store.db.creator_style_profile

    @app.patch("/api/me/style-profile")
    def update_style_profile(blueprint: StyleBlueprint) -> StyleBlueprint:
        with store._lock:
            store.db.creator_style_profile = blueprint
            store._save_locked()
            return blueprint

    @app.get("/api/usage")
    def get_usage() -> dict[str, Any]:
        records = store.db.usage
        return {
            "total_cost_usd": round(sum(r.cost_usd for r in records), 6),
            "total_tokens": sum(r.tokens for r in records),
            "total_renders": len([r for r in store.db.renders.values() if r.status == "succeeded"]),
            "total_assets": len(store.db.assets),
            "records": [r.model_dump() for r in reversed(records[-50:])],
        }

    # --- Media Vault ---
    @app.get("/api/assets")
    def list_assets() -> dict[str, Any]:
        assets = list(store.db.assets.values())
        phash_counts: dict[str, int] = {}
        for a in assets:
            if a.perceptual_hash:
                phash_counts[a.perceptual_hash] = phash_counts.get(a.perceptual_hash, 0) + 1
        items = []
        for a in assets:
            d = a.model_dump(mode="json")
            d["is_duplicate"] = bool(a.perceptual_hash and phash_counts.get(a.perceptual_hash, 0) > 1)
            items.append(d)
        return {"assets": items}

    def _index_asset_embedding(asset_id: str, text: str, llm: GeminiProvider) -> None:
        if not text.strip() or asset_id in store.db.asset_embeddings:
            return
        try:
            emb = llm.embed([text])
            if emb.vectors:
                with store._lock:
                    store.db.asset_embeddings[asset_id] = emb.vectors[0]
                    store._save_locked()
                store.record_usage("embed", emb.usage.total_tokens, emb.usage.cost_usd, "asset_index")
        except Exception:
            pass

    @app.post("/api/assets/upload")
    async def upload_assets(files: list[UploadFile] = File(...)) -> dict[str, Any]:
        _make_llm(settings)
        saved_paths: list[Path] = []
        for upload in files:
            safe_name = Path(upload.filename or f"upload_{uuid4().hex}").name
            dest = store.uploads_dir / f"{uuid4().hex[:8]}_{safe_name}"
            with dest.open("wb") as out_f:
                shutil.copyfileobj(upload.file, out_f, length=4 * 1024 * 1024)
            saved_paths.append(dest)

        job = store.create_job("ingest", stage=f"Queued {len(saved_paths)} files")

        def _worker() -> None:
            tracker = CostTracker()
            llm = GeminiProvider(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                embed_model=settings.gemini_embed_model,
                cost_tracker=tracker,
            )
            ingested_ids: list[str] = []
            try:
                store.update_job(job.id, status="running", progress=2, stage="Starting analysis")
                total = max(1, len(saved_paths))
                for idx, path in enumerate(saved_paths):
                    if store.is_cancelled(job.id):
                        store.update_job(job.id, status="cancelled", stage="Cancelled by user")
                        return

                    def _on_progress(sub_pct: int, sub_stage: str) -> None:
                        overall = int(((idx + (sub_pct / 100.0)) / total) * 95)
                        store.update_job(job.id, progress=max(2, overall), stage=sub_stage)

                    rec = ingest_asset(
                        path,
                        cache,
                        llm,
                        settings,
                        progress_cb=_on_progress,
                        cancel_check=lambda: store.is_cancelled(job.id),
                    )
                    with store._lock:
                        store.db.assets[str(rec.asset_id)] = rec
                        store._save_locked()
                    scene_text = " ".join(
                        f"{sc.analysis.description} {sc.analysis.environment} {' '.join(sc.analysis.objects)}"
                        for sc in rec.scenes
                    )
                    _index_asset_embedding(str(rec.asset_id), scene_text, llm)
                    ingested_ids.append(str(rec.asset_id))

                store.record_usage("ingest", tracker.total_tokens, tracker.total_cost_usd, f"{len(ingested_ids)} assets")
                store.update_job(
                    job.id,
                    status="succeeded",
                    progress=100,
                    stage=f"Analysed {len(ingested_ids)} assets",
                    result={"asset_ids": ingested_ids},
                    cost_usd=tracker.total_cost_usd,
                    total_tokens=tracker.total_tokens,
                )
            except Exception as exc:
                store.update_job(job.id, status="failed", stage="Ingest failed", error=str(exc))

        store.executor.submit(_worker)
        return {"job": job.model_dump(mode="json")}

    @app.delete("/api/assets/{asset_id}")
    def delete_asset(asset_id: UUID) -> dict[str, bool]:
        with store._lock:
            removed = store.db.assets.pop(str(asset_id), None)
            store.db.asset_embeddings.pop(str(asset_id), None)
            if removed is None:
                raise HTTPException(status_code=404, detail="Asset not found")
            store._save_locked()
        return {"deleted": True}

    @app.post("/api/assets/search")
    def search_assets(req: SearchRequest) -> dict[str, Any]:
        q_lower = req.query.lower()
        q_tokens = [tok for tok in q_lower.split() if len(tok) > 1]
        query_vec: list[float] = []
        if settings.gemini_api_key:
            try:
                llm = _make_llm(settings)
                emb = llm.embed([req.query])
                if emb.vectors:
                    query_vec = emb.vectors[0]
                    store.record_usage("search_embed", emb.usage.total_tokens, emb.usage.cost_usd, req.query)
            except Exception:
                query_vec = []

        scored: list[tuple[float, dict[str, Any]]] = []
        for asset in store.db.assets.values():
            if asset.kind not in ("video", "photo"):
                continue
            scene_blob = " ".join(
                f"{sc.analysis.description} {sc.analysis.environment} {sc.analysis.shot_type} "
                f"{sc.analysis.lighting} {sc.analysis.time_of_day} {' '.join(sc.analysis.objects)}"
                for sc in asset.scenes
            ).lower()
            kw_hits = sum(1 for tok in q_tokens if tok in scene_blob or tok in asset.filename.lower())
            kw_score = kw_hits / max(1, len(q_tokens))
            vec = store.db.asset_embeddings.get(str(asset.asset_id))
            sem_score = _cosine_similarity(query_vec, vec) if (query_vec and vec) else 0.0
            score = sem_score * 0.65 + kw_score * 0.35 if vec and query_vec else kw_score
            if score > 0.05:
                d = asset.model_dump(mode="json")
                d["search_score"] = round(score, 3)
                scored.append((score, d))

        scored.sort(key=lambda x: x[0], reverse=True)
        return {"results": [item for _, item in scored[: req.limit]]}

    # --- One-click Samples Import (real ingest + blueprint) ---
    @app.post("/api/samples/import")
    def import_samples() -> dict[str, Any]:
        _make_llm(settings)
        samples_dir = root / "samples"
        clips_dir = samples_dir / "clips"
        if not clips_dir.exists():
            raise HTTPException(status_code=404, detail="samples/clips directory not found")

        job = store.create_job("import_samples", stage="Importing sample media & reference")

        def _worker() -> None:
            tracker = CostTracker()
            llm = GeminiProvider(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                embed_model=settings.gemini_embed_model,
                cost_tracker=tracker,
            )
            try:
                media_files = [
                    p for p in sorted(clips_dir.iterdir())
                    if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".jpg", ".jpeg", ".png"}
                ]
                song_path = samples_dir / "song.mp3"
                if song_path.exists():
                    media_files.append(song_path)

                store.update_job(job.id, status="running", progress=10, stage="Ingesting sample clips")
                total = max(1, len(media_files))
                for idx, p in enumerate(media_files):
                    if store.is_cancelled(job.id):
                        store.update_job(job.id, status="cancelled", stage="Cancelled")
                        return
                    store.update_job(
                        job.id,
                        progress=10 + int((idx / total) * 65),
                        stage=f"Analysing {p.name}",
                    )
                    rec = ingest_asset(p, cache, llm, settings)
                    with store._lock:
                        store.db.assets[str(rec.asset_id)] = rec
                        store._save_locked()
                    scene_text = " ".join(
                        f"{sc.analysis.description} {sc.analysis.environment} {' '.join(sc.analysis.objects)}"
                        for sc in rec.scenes
                    )
                    _index_asset_embedding(str(rec.asset_id), scene_text, llm)

                ref_path = samples_dir / "ref.mp4"
                bp_id: str | None = None
                if ref_path.exists():
                    store.update_job(job.id, progress=82, stage="Extracting Reference Style Blueprint")
                    bp = extract_style_blueprint(ref_path, cache, settings)
                    ref_rec = ReferenceRecord(
                        id=bp.id,
                        name=ref_path.name,
                        collection="Travel References",
                        source_path=str(ref_path.resolve()),
                        content_hash=bp.source_reference_ids[0],
                        blueprint_id=bp.id,
                    )
                    with store._lock:
                        store.db.blueprints[str(bp.id)] = bp
                        store.db.references[str(ref_rec.id)] = ref_rec
                        if store.db.creator_style_profile is None:
                            store.db.creator_style_profile = bp
                        store._save_locked()
                    bp_id = str(bp.id)

                store.record_usage("import_samples", tracker.total_tokens, tracker.total_cost_usd, "samples")
                store.update_job(
                    job.id,
                    status="succeeded",
                    progress=100,
                    stage="Sample workspace ready",
                    result={"blueprint_id": bp_id, "assets_count": len(store.db.assets)},
                    cost_usd=tracker.total_cost_usd,
                    total_tokens=tracker.total_tokens,
                )
            except Exception as exc:
                store.update_job(job.id, status="failed", stage="Sample import failed", error=str(exc))

        store.executor.submit(_worker)
        return {"job": job.model_dump(mode="json")}

    # --- Reference Lab ---
    @app.get("/api/references")
    def list_references() -> dict[str, Any]:
        return {
            "references": [r.model_dump(mode="json") for r in store.db.references.values()],
            "blueprints": [b.model_dump(mode="json") for b in store.db.blueprints.values()],
        }

    @app.post("/api/references/upload")
    async def upload_reference(
        file: UploadFile = File(...),
        collection: str = Form("Default"),
    ) -> dict[str, Any]:
        safe_name = Path(file.filename or f"ref_{uuid4().hex}.mp4").name
        dest = store.refs_dir / f"{uuid4().hex[:8]}_{safe_name}"
        with dest.open("wb") as out_f:
            shutil.copyfileobj(file.file, out_f)

        job = store.create_job("reference", stage=f"Extracting blueprint from {safe_name}")

        def _worker() -> None:
            try:
                store.update_job(job.id, status="running", progress=30, stage=f"Measuring cuts, BPM & colour on {safe_name}")
                bp = extract_style_blueprint(dest, cache, settings)
                ref_rec = ReferenceRecord(
                    id=bp.id,
                    name=safe_name,
                    collection=collection,
                    source_path=str(dest.resolve()),
                    content_hash=bp.source_reference_ids[0],
                    blueprint_id=bp.id,
                )
                with store._lock:
                    store.db.blueprints[str(bp.id)] = bp
                    store.db.references[str(ref_rec.id)] = ref_rec
                    store._save_locked()
                store.update_job(
                    job.id,
                    status="succeeded",
                    progress=100,
                    stage="Style Blueprint extracted",
                    result={"blueprint_id": str(bp.id)},
                )
            except Exception as exc:
                store.update_job(job.id, status="failed", stage="Reference extraction failed", error=str(exc))

        store.executor.submit(_worker)
        return {"job": job.model_dump(mode="json")}

    @app.patch("/api/style-blueprints/{blueprint_id}")
    def patch_blueprint(blueprint_id: UUID, req: UpdateBlueprintRequest) -> StyleBlueprint:
        with store._lock:
            bp = store.db.blueprints.get(str(blueprint_id))
            if bp is None:
                raise HTTPException(status_code=404, detail="Style Blueprint not found")
            if req.name is not None:
                bp = bp.model_copy(update={"name": req.name})
            if req.avg_shot_s is not None:
                bp = bp.model_copy(update={"pacing": bp.pacing.model_copy(update={"avg_shot_s": req.avg_shot_s})})
            color_updates: dict[str, Any] = {}
            if req.saturation is not None:
                color_updates["saturation"] = req.saturation
            if req.contrast is not None:
                color_updates["contrast"] = req.contrast
            if req.temperature is not None:
                color_updates["temperature"] = req.temperature
            if req.lut_id is not None:
                color_updates["lut_id"] = req.lut_id or None
            if color_updates:
                bp = bp.model_copy(update={"color": bp.color.model_copy(update=color_updates)})
            store.db.blueprints[str(blueprint_id)] = bp
            store._save_locked()
            return bp

    # --- Projects, Director Chat, Versions & Renders ---
    @app.get("/api/projects")
    def list_projects() -> dict[str, Any]:
        projects = sorted(store.db.projects.values(), key=lambda p: p.updated_at, reverse=True)
        enriched = []
        for p in projects:
            versions = [v for v in store.db.versions.values() if v.project_id == p.id]
            renders = [r for r in store.db.renders.values() if r.project_id == p.id]
            d = p.model_dump(mode="json")
            d["versions_count"] = len(versions)
            d["renders_count"] = len([r for r in renders if r.status == "succeeded"])
            latest_render = sorted(renders, key=lambda r: r.created_at, reverse=True)[:1]
            d["latest_render"] = latest_render[0].model_dump(mode="json") if latest_render else None
            enriched.append(d)
        return {"projects": enriched}

    @app.post("/api/projects")
    def create_project(req: CreateProjectRequest) -> ProjectRecord:
        with store._lock:
            proj = ProjectRecord(
                title=req.title,
                brief=req.brief,
                blueprint_id=req.blueprint_id,
                music_asset_id=req.music_asset_id,
            )
            store.db.projects[str(proj.id)] = proj
            store.db.messages[str(proj.id)] = []
            store._save_locked()
            return proj

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: UUID) -> dict[str, Any]:
        proj = store.db.projects.get(str(project_id))
        if proj is None:
            raise HTTPException(status_code=404, detail="Project not found")
        concepts = [c.model_dump(mode="json") for c in store.db.concepts.values() if c.project_id == project_id]
        versions = sorted(
            [v for v in store.db.versions.values() if v.project_id == project_id],
            key=lambda v: v.version,
            reverse=True,
        )
        renders = sorted(
            [r for r in store.db.renders.values() if r.project_id == project_id],
            key=lambda r: r.created_at,
            reverse=True,
        )
        msgs = [m.model_dump(mode="json") for m in store.db.messages.get(str(project_id), [])]
        return {
            "project": proj.model_dump(mode="json"),
            "concepts": concepts,
            "versions": [v.model_dump(mode="json") for v in versions],
            "renders": [r.model_dump(mode="json") for r in renders],
            "messages": msgs,
        }

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: UUID) -> dict[str, bool]:
        with store._lock:
            if str(project_id) not in store.db.projects:
                raise HTTPException(status_code=404, detail="Project not found")
            store.db.projects.pop(str(project_id), None)
            store.db.messages.pop(str(project_id), None)
            store._save_locked()
        return {"deleted": True}

    def _run_render_job(
        job_id: UUID,
        project_id: UUID,
        version: TimelineVersionRecord,
        render_rec: RenderRecord,
        beat_times: list[float],
    ) -> None:
        try:
            store.update_job(job_id, status="running", progress=50, stage=f"Rendering {render_rec.preset} MP4 with FFmpeg")
            out_path = store.renders_dir / f"{render_rec.id}.mp4"
            assets_by_id = {a.asset_id: a for a in store.db.assets.values()}
            render_timeline(
                version.timeline,
                assets_by_id,
                out_path,
                cache,
                settings,
                preset_name=render_rec.preset,
                progress_cb=lambda pct, stage: store.update_job(
                    job_id,
                    progress=50 + int(pct * 0.38),
                    stage=stage,
                ),
                cancel_check=lambda: store.is_cancelled(job_id),
            )
            if store.is_cancelled(job_id):
                store.update_job(job_id, status="cancelled", stage="Cancelled")
                return
            store.update_job(job_id, progress=88, stage="Running automated QA checks")
            qa = run_qa_checks(
                out_path,
                version.timeline,
                settings,
                preset_name=render_rec.preset,
                beat_times=beat_times,
            )
            with store._lock:
                updated_render = store.db.renders[str(render_rec.id)].model_copy(
                    update={
                        "status": "succeeded" if qa.passed else "failed",
                        "output_path": str(out_path.resolve()),
                        "qa_report": qa,
                        "error": None if qa.passed else "QA checks failed; inspect QA report.",
                    }
                )
                store.db.renders[str(render_rec.id)] = updated_render
                store._save_locked()
            store.update_job(
                job_id,
                status="succeeded" if qa.passed else "failed",
                progress=100,
                stage="Render & QA passed" if qa.passed else "Render completed with QA errors",
                result={"render_id": str(render_rec.id), "version_id": str(version.id), "qa_passed": qa.passed},
            )
        except Exception as exc:
            with store._lock:
                if str(render_rec.id) in store.db.renders:
                    store.db.renders[str(render_rec.id)] = store.db.renders[str(render_rec.id)].model_copy(
                        update={"status": "failed", "error": str(exc)}
                    )
                    store._save_locked()
            store.update_job(job_id, status="failed", stage="Render failed", error=str(exc))

    @app.post("/api/projects/{project_id}/messages")
    def send_project_message(project_id: UUID, req: ChatMessageRequest) -> dict[str, Any]:
        _make_llm(settings)
        proj = store.db.projects.get(str(project_id))
        if proj is None:
            raise HTTPException(status_code=404, detail="Project not found")

        visual_assets = [a for a in store.db.assets.values() if a.kind in ("video", "photo") and a.scenes]
        if not visual_assets:
            raise HTTPException(status_code=400, detail="Media Vault has no analysed clips/photos yet. Upload media or import samples first.")

        user_msg = ProjectMessage(role="user", content=req.content)
        with store._lock:
            store.db.messages.setdefault(str(project_id), []).append(user_msg)
            store._save_locked()

        job = store.create_job("plan_render", project_id=project_id, stage="Director analysing brief & scenes")

        def _worker() -> None:
            tracker = CostTracker()
            llm = GeminiProvider(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                embed_model=settings.gemini_embed_model,
                cost_tracker=tracker,
            )
            try:
                store.update_job(job.id, status="running", progress=15, stage="Director selecting scenes & beats")
                all_assets = list(store.db.assets.values())
                audio_assets = [a for a in all_assets if a.kind == "audio"]
                music_id = req.music_asset_id or proj.music_asset_id
                music_asset = _resolve_music_asset(audio_assets, music_id, f"{proj.brief} {req.content}", store.db.assets)
                bp_id = req.blueprint_id or proj.blueprint_id
                blueprint = store.db.blueprints.get(str(bp_id)) if bp_id else store.db.creator_style_profile
                beat_times = music_asset.audio.beat_times if (music_asset and music_asset.audio) else []

                existing_versions = sorted(
                    [v for v in store.db.versions.values() if v.project_id == project_id],
                    key=lambda v: v.version,
                )

                if not existing_versions:
                    concept_copy, timeline = create_director_concept_and_timeline(
                        req.content,
                        all_assets,
                        llm,
                        music_asset=music_asset,
                        blueprint=blueprint,
                    )
                    concept = ConceptRecord(
                        id=timeline.concept_id,
                        project_id=project_id,
                        title=concept_copy.title,
                        logline=concept_copy.logline,
                    )
                    version = TimelineVersionRecord(
                        project_id=project_id,
                        concept_id=concept.id,
                        version=1,
                        summary=f"Initial concept: {concept_copy.title}",
                        created_by="ai",
                        timeline=timeline,
                    )
                    reply_text = concept_copy.reply
                    tool_activity = ["search_scenes", "get_style_blueprint", "create_concept", "create_timeline", "start_render"]
                    caption = concept_copy.caption
                    hashtags = concept_copy.hashtags
                else:
                    latest = existing_versions[-1]
                    rev = revise_timeline_by_chat(
                        req.content,
                        latest.timeline,
                        all_assets,
                        llm,
                        music_asset=music_asset,
                    )
                    if rev.action == "clarify" or rev.timeline is None:
                        ai_msg = ProjectMessage(role="assistant", content=rev.reply, tool_activity=["clarify"])
                        with store._lock:
                            store.db.messages.setdefault(str(project_id), []).append(ai_msg)
                            store._save_locked()
                        store.record_usage("director_clarify", tracker.total_tokens, tracker.total_cost_usd, req.content[:40])
                        store.update_job(
                            job.id,
                            status="succeeded",
                            progress=100,
                            stage="Clarification requested",
                            cost_usd=tracker.total_cost_usd,
                            total_tokens=tracker.total_tokens,
                        )
                        return

                    concept = ConceptRecord(
                        id=rev.timeline.concept_id,
                        project_id=project_id,
                        title=f"Revision v{latest.version + 1}",
                        logline=rev.summary,
                    )
                    version = TimelineVersionRecord(
                        project_id=project_id,
                        concept_id=latest.concept_id,
                        version=latest.version + 1,
                        parent_version_id=latest.id,
                        summary=rev.summary,
                        created_by="user",
                        timeline=rev.timeline,
                    )
                    reply_text = rev.reply
                    tool_activity = ["patch_timeline", "validate_timeline", "start_render"]
                    caption = ""
                    hashtags = []

                render_rec = RenderRecord(
                    project_id=project_id,
                    version_id=version.id,
                    preset=req.preset,
                    status="running",
                    caption=caption,
                    hashtags=hashtags,
                )
                ai_msg = ProjectMessage(role="assistant", content=reply_text, tool_activity=tool_activity)
                with store._lock:
                    if str(concept.id) not in store.db.concepts:
                        store.db.concepts[str(concept.id)] = concept
                    store.db.versions[str(version.id)] = version
                    store.db.renders[str(render_rec.id)] = render_rec
                    store.db.messages.setdefault(str(project_id), []).append(ai_msg)
                    store.db.projects[str(project_id)] = proj.model_copy(update={"brief": proj.brief or req.content})
                    store._save_locked()

                store.record_usage("director_plan", tracker.total_tokens, tracker.total_cost_usd, version.summary)
                store.update_job(
                    job.id,
                    progress=45,
                    stage="Timeline validated; starting FFmpeg render",
                    cost_usd=tracker.total_cost_usd,
                    total_tokens=tracker.total_tokens,
                )
                # Use beat times of the actual music track chosen in the final timeline
                chosen_beats = beat_times
                for tr in version.timeline.audio:
                    if tr.kind == "music":
                        chosen_aud = store.db.assets.get(str(tr.asset_id))
                        if chosen_aud and chosen_aud.audio and chosen_aud.audio.beat_times:
                            chosen_beats = chosen_aud.audio.beat_times
                            break
                _run_render_job(job.id, project_id, version, render_rec, chosen_beats)
            except Exception as exc:
                err_msg = ProjectMessage(role="assistant", content=f"Could not complete edit: {exc}", tool_activity=["error"])
                with store._lock:
                    store.db.messages.setdefault(str(project_id), []).append(err_msg)
                    store._save_locked()
                store.update_job(job.id, status="failed", stage="Director failed", error=str(exc))

        store.executor.submit(_worker)
        return {"job": job.model_dump(mode="json")}

    @app.post("/api/versions/{version_id}/restore")
    def restore_version(version_id: UUID) -> dict[str, Any]:
        orig = store.db.versions.get(str(version_id))
        if orig is None:
            raise HTTPException(status_code=404, detail="Version not found")
        existing = [v for v in store.db.versions.values() if v.project_id == orig.project_id]
        next_num = max((v.version for v in existing), default=0) + 1
        restored = TimelineVersionRecord(
            project_id=orig.project_id,
            concept_id=orig.concept_id,
            version=next_num,
            parent_version_id=orig.id,
            summary=f"Restored from v{orig.version}",
            created_by="user",
            timeline=orig.timeline,
        )
        render_rec = RenderRecord(
            project_id=orig.project_id,
            version_id=restored.id,
            preset="final",
            status="running",
        )
        with store._lock:
            store.db.versions[str(restored.id)] = restored
            store.db.renders[str(render_rec.id)] = render_rec
            store._save_locked()

        job = store.create_job("render", project_id=orig.project_id, stage=f"Rendering restored v{next_num}")
        music_tracks = [t for t in restored.timeline.audio if t.kind == "music"]
        music_asset = store.db.assets.get(str(music_tracks[0].asset_id)) if music_tracks else None
        beat_times = music_asset.audio.beat_times if (music_asset and music_asset.audio) else []
        store.executor.submit(_run_render_job, job.id, orig.project_id, restored, render_rec, beat_times)
        return {"version": restored.model_dump(mode="json"), "job": job.model_dump(mode="json")}

    # --- Exports / Publishing Hub ---
    @app.get("/api/exports")
    def list_exports() -> dict[str, Any]:
        renders = [r for r in store.db.renders.values() if r.status == "succeeded" and r.output_path]
        renders.sort(key=lambda r: r.created_at, reverse=True)
        items = []
        for r in renders:
            proj = store.db.projects.get(str(r.project_id))
            ver = store.db.versions.get(str(r.version_id))
            d = r.model_dump(mode="json")
            d["project_title"] = proj.title if proj else "Untitled Reel"
            d["version_number"] = ver.version if ver else 1
            d["summary"] = ver.summary if ver else ""
            items.append(d)
        return {"exports": items}

    @app.post("/api/exports/{render_id}/generate-copy")
    def regenerate_export_copy(render_id: UUID) -> RenderRecord:
        llm = _make_llm(settings)
        render_rec = store.db.renders.get(str(render_id))
        if render_rec is None:
            raise HTTPException(status_code=404, detail="Render not found")
        ver = store.db.versions.get(str(render_rec.version_id))
        proj = store.db.projects.get(str(render_rec.project_id))
        if ver is None:
            raise HTTPException(status_code=404, detail="Version not found")
        copy = generate_publishing_copy(proj.brief if proj else ver.summary, ver.timeline, llm)
        with store._lock:
            updated = render_rec.model_copy(update={"caption": copy.caption, "hashtags": copy.hashtags})
            store.db.renders[str(render_id)] = updated
            store._save_locked()
        store.record_usage("export_copy", llm.cost_tracker.total_tokens, llm.cost_tracker.total_cost_usd, str(render_id))
        return updated

    # --- Background Jobs & SSE ---
    @app.get("/api/jobs")
    def list_jobs() -> dict[str, Any]:
        jobs = sorted(store.db.jobs.values(), key=lambda j: j.created_at, reverse=True)[:30]
        return {"jobs": [j.model_dump(mode="json") for j in jobs]}

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: UUID) -> dict[str, Any]:
        job = store.db.jobs.get(str(job_id))
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return job.model_dump(mode="json")

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: UUID) -> dict[str, Any]:
        with store._lock:
            job = store.db.jobs.get(str(job_id))
            if job is None:
                raise HTTPException(status_code=404, detail="Job not found")
            updated = job.model_copy(update={"cancel_requested": True, "stage": "Cancelling..."})
            store.db.jobs[str(job_id)] = updated
            store._save_locked()
            return updated.model_dump(mode="json")

    @app.get("/api/jobs/{job_id}/events")
    async def job_events(job_id: UUID) -> StreamingResponse:
        q = store.subscribe_job(str(job_id))

        async def event_stream():
            try:
                while True:
                    try:
                        payload = q.get_nowait()
                        yield f"data: {payload}\n\n"
                        if '"status":"succeeded"' in payload or '"status":"failed"' in payload or '"status":"cancelled"' in payload:
                            break
                    except Exception:
                        await asyncio.sleep(0.25)
            finally:
                store.unsubscribe_job(str(job_id), q)

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    # --- Real File Serving ---
    @app.get("/api/files/thumb/{asset_id}")
    def get_thumb(asset_id: UUID) -> FileResponse:
        asset = store.db.assets.get(str(asset_id))
        if asset is None or not asset.thumbnail_path or not Path(asset.thumbnail_path).exists():
            raise HTTPException(status_code=404, detail="Thumbnail not found")
        return FileResponse(asset.thumbnail_path, media_type="image/jpeg")

    @app.get("/api/files/asset/{asset_id}")
    def get_asset_media(asset_id: UUID) -> FileResponse:
        asset = store.db.assets.get(str(asset_id))
        if asset is None:
            raise HTTPException(status_code=404, detail="Asset not found")
        target = asset.proxy_path if (asset.proxy_path and Path(asset.proxy_path).exists()) else asset.source_path
        if not Path(target).exists():
            raise HTTPException(status_code=404, detail="Media file not found")
        return FileResponse(target)

    @app.get("/api/files/render/{render_id}")
    def get_render_mp4(render_id: UUID, download: bool = False) -> FileResponse:
        render_rec = store.db.renders.get(str(render_id))
        if render_rec is None or not render_rec.output_path or not Path(render_rec.output_path).exists():
            raise HTTPException(status_code=404, detail="Rendered MP4 not found")
        headers = {"Content-Disposition": f'attachment; filename="aura-reel-{str(render_id)[:8]}.mp4"'} if download else None
        return FileResponse(render_rec.output_path, media_type="video/mp4", headers=headers)

    return app


app = create_app()
