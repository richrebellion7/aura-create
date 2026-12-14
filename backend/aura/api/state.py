"""Thread-safe local persistence & real background job manager for AuraCreate Studio."""

from __future__ import annotations

import json
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from aura.modules.media.schemas import AssetRecord
from aura.modules.planner.schemas import Timeline
from aura.modules.qa.schemas import QAReport
from aura.modules.references.schemas import StyleBlueprint


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProfileModel(BaseModel):
    name: str = "Tazeem"
    niche: str = "Travel & Lifestyle"
    platforms: list[str] = Field(default_factory=lambda: ["Instagram Reels"])
    language: str = "English"
    default_duration_s: float = 30.0


class ReferenceRecord(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    name: str
    collection: str = "Default"
    source_path: str
    content_hash: str
    blueprint_id: UUID
    created_at: str = Field(default_factory=_now_iso)


class ProjectMessage(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    role: Literal["user", "assistant"]
    content: str
    tool_activity: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now_iso)


class ConceptRecord(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    title: str
    logline: str
    target_duration_s: float = 30.0
    created_at: str = Field(default_factory=_now_iso)


class TimelineVersionRecord(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    concept_id: UUID
    version: int
    parent_version_id: UUID | None = None
    summary: str
    created_by: Literal["ai", "user"] = "ai"
    timeline: Timeline
    created_at: str = Field(default_factory=_now_iso)


class RenderRecord(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    project_id: UUID
    version_id: UUID
    preset: Literal["preview", "final"] = "final"
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"] = "queued"
    output_path: str | None = None
    qa_report: QAReport | None = None
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    cover_time_s: float = 0.5
    error: str | None = None
    created_at: str = Field(default_factory=_now_iso)


class ProjectRecord(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    title: str
    brief: str = ""
    blueprint_id: UUID | None = None
    music_asset_id: UUID | None = None
    status: str = "ready"
    created_at: str = Field(default_factory=_now_iso)
    updated_at: str = Field(default_factory=_now_iso)


class JobRecord(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    type: Literal["ingest", "reference", "plan_render", "render", "import_samples"]
    project_id: UUID | None = None
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"] = "queued"
    progress: int = 0
    stage: str = "Queued"
    error: str | None = None
    result: dict[str, Any] = Field(default_factory=dict)
    cost_usd: float = 0.0
    total_tokens: int = 0
    cancel_requested: bool = False
    created_at: str = Field(default_factory=_now_iso)
    updated_at: str = Field(default_factory=_now_iso)


class UsageRecord(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    kind: str
    tokens: int = 0
    cost_usd: float = 0.0
    detail: str = ""
    created_at: str = Field(default_factory=_now_iso)


class StudioDatabase(BaseModel):
    profile: ProfileModel = Field(default_factory=ProfileModel)
    creator_style_profile: StyleBlueprint | None = None
    assets: dict[str, AssetRecord] = Field(default_factory=dict)
    asset_embeddings: dict[str, list[float]] = Field(default_factory=dict)
    references: dict[str, ReferenceRecord] = Field(default_factory=dict)
    blueprints: dict[str, StyleBlueprint] = Field(default_factory=dict)
    projects: dict[str, ProjectRecord] = Field(default_factory=dict)
    concepts: dict[str, ConceptRecord] = Field(default_factory=dict)
    versions: dict[str, TimelineVersionRecord] = Field(default_factory=dict)
    renders: dict[str, RenderRecord] = Field(default_factory=dict)
    messages: dict[str, list[ProjectMessage]] = Field(default_factory=dict)
    jobs: dict[str, JobRecord] = Field(default_factory=dict)
    usage: list[UsageRecord] = Field(default_factory=list)


class StudioStore:
    """Persistent JSON store + background executor + SSE subscriber fan-out."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir = self.root_dir / "uploads"
        self.renders_dir = self.root_dir / "renders"
        self.refs_dir = self.root_dir / "references"
        for d in (self.uploads_dir, self.renders_dir, self.refs_dir):
            d.mkdir(parents=True, exist_ok=True)

        self.db_path = self.root_dir / "store.json"
        self._lock = threading.RLock()
        self._subscribers: dict[str, list[queue.Queue[str]]] = {}
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="aura-worker")

        if self.db_path.exists():
            self.db = StudioDatabase.model_validate_json(self.db_path.read_text(encoding="utf-8"))
        else:
            self.db = StudioDatabase()
            self._save_locked()

    def _save_locked(self) -> None:
        tmp = self.db_path.with_suffix(".json.tmp")
        tmp.write_text(self.db.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(self.db_path)

    def save(self) -> None:
        with self._lock:
            self._save_locked()

    def subscribe_job(self, job_id: str) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue()
        with self._lock:
            self._subscribers.setdefault(job_id, []).append(q)
            job = self.db.jobs.get(job_id)
            if job:
                q.put(job.model_dump_json())
        return q

    def unsubscribe_job(self, job_id: str, q: queue.Queue[str]) -> None:
        with self._lock:
            subs = self._subscribers.get(job_id, [])
            if q in subs:
                subs.remove(q)

    def _emit_job(self, job: JobRecord) -> None:
        payload = job.model_dump_json()
        subs = list(self._subscribers.get(str(job.id), []))
        for q in subs:
            q.put(payload)

    def create_job(self, job_type: JobRecord.__annotations__["type"], project_id: UUID | None = None, stage: str = "Queued") -> JobRecord:  # type: ignore[valid-type]
        with self._lock:
            job = JobRecord(type=job_type, project_id=project_id, stage=stage)
            self.db.jobs[str(job.id)] = job
            self._save_locked()
            self._emit_job(job)
            return job

    def update_job(
        self,
        job_id: UUID,
        *,
        status: str | None = None,
        progress: int | None = None,
        stage: str | None = None,
        error: str | None = None,
        result: dict[str, Any] | None = None,
        cost_usd: float | None = None,
        total_tokens: int | None = None,
    ) -> JobRecord:
        with self._lock:
            job = self.db.jobs[str(job_id)]
            updates: dict[str, Any] = {"updated_at": _now_iso()}
            if status is not None:
                updates["status"] = status
            if progress is not None:
                updates["progress"] = max(0, min(100, progress))
            if stage is not None:
                updates["stage"] = stage
            if error is not None:
                updates["error"] = error
            if result is not None:
                updates["result"] = result
            if cost_usd is not None:
                updates["cost_usd"] = cost_usd
            if total_tokens is not None:
                updates["total_tokens"] = total_tokens
            updated = job.model_copy(update=updates)
            self.db.jobs[str(job_id)] = updated
            self._save_locked()
            self._emit_job(updated)
            return updated

    def is_cancelled(self, job_id: UUID) -> bool:
        with self._lock:
            job = self.db.jobs.get(str(job_id))
            return bool(job and job.cancel_requested)

    def record_usage(self, kind: str, tokens: int, cost_usd: float, detail: str = "") -> None:
        if tokens == 0 and cost_usd == 0.0:
            return
        with self._lock:
            self.db.usage.append(UsageRecord(kind=kind, tokens=tokens, cost_usd=cost_usd, detail=detail))
            self._save_locked()
