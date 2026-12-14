# AuraCreate: Build Spec for Google Antigravity

v1.0 · 2 December 2026 · Product owner: Tazeem

## 0. How to use this doc

Put this file at `/docs/SPEC.md` in the repo. Put section 17 at `/AGENTS.md`. Build strictly in milestone order (section 3). Do not start M1 until M0 passes its gate. The gate exists because output quality is the product, and no UI can fix a bad editor.

## 1. Product in one paragraph

AuraCreate is a web workspace where a creator uploads photos and videos, optionally uploads reference reels, and describes what they want in plain language. The system returns several distinct, finished 9:16 MP4 reels. The creator refines them by chat (start with the drone shot, make it 20 seconds) and downloads them. First audience: Instagram travel and lifestyle creators.

Core rule: the LLM decides, the code executes. The LLM only outputs validated Timeline JSON. Deterministic Python builds FFmpeg commands from that JSON. The LLM never writes shell commands.

Other principles:
- Original footage only. No generative video.
- Analyse once, cache forever (keyed by file content hash).
- Real functionality only: upload buttons upload, progress bars reflect real job state, AI features call real AI, exports are real MP4s. Mocks are allowed only in tests.
- Everything the AI produces is schema-validated before it is used.

## 2. Scope

- **In v1 (M0 to M5):** media upload and library, media analysis and search, reference analysis into style blueprints, multi-concept reel generation, FFmpeg rendering, chat-based revisions with version history, MP4 download with caption, hashtags and cover.
- **Later:** credits and billing (M6), Instagram direct publishing (M7).
- **Not in v1:** generative video, embedding trending Instagram audio, YouTube or TikTok exports, team workspaces, mobile app.

## 3. Milestones and acceptance criteria

### M0: Quality proof (CLI only, 2 to 3 weeks)
- No UI, no auth, no database beyond SQLite or local files.
- Input: folder of about 20 clips and photos, optional reference video, optional music file, one text prompt.
- Command: `python -m aura.cli make --media ./clips --ref ./ref.mp4 --music ./song.mp3 --prompt 'cinematic 30s travel reel'`
- Output: one beat-synced 1080x1920 MP4 of about 30 seconds, plus the Timeline JSON that produced it.
- Gate: make the same reel from the same clips in a CapCut template and in the free plan of Selects. Show all three blind to 5 people. Pass means at least 3 of 5 prefer ours or call it postable. If it fails, stop and rethink the editing logic. Do not build M1.

### M1: Foundation and Media Vault
- Auth, creator profile, navigation shell, resumable uploads to R2, thumbnails, duplicate detection.
- Acceptance: upload 200 files including one 2 GB video; interrupt and resume the upload; all files show thumbnails; a second user cannot reach any file by any URL.

### M2: Media Intelligence
- Scene detection, per-scene tags and descriptions, embeddings, natural-language search.
- Acceptance: on a 100-clip hand-labelled test set, the query `beach sunset walking` returns a correct clip in the top 5 at least 80% of the time. Re-uploading the same file triggers zero new AI calls.

### M3: Reference Lab
- Reference upload, Style Blueprint extraction, save and reuse, Creator Style Profile.
- Acceptance: on 5 hand-measured reference reels, average shot length is within 15% and BPM within 3 of the manual measurement.

### M4: Creative Director
- Natural-language request into 2 to 4 distinct concepts, each rendered.
- Acceptance: no two concepts share more than 30% of their clips; every render passes QA (section 11); a 100-clip project produces 4 reels in under 10 minutes (target, tune after measuring).

### M5: Conversational editing and versions
- Acceptance: 10 canned edit commands each produce a correct Timeline patch and a new version; restoring an old version works; only changed segments re-render.

### M6: Credits and billing
- Credit ledger, plans, payment integration, usage limits. See section 16.

### M7: Publishing
- First a download pack (MP4, caption, hashtags, cover image). Then Instagram publishing through Meta's official API for professional accounts, always with explicit user approval before anything goes live.

### M8: Hardening
- Security review, load test, monitoring, backups, production deploy.

## 4. Architecture

Modular monolith plus separate worker processes. No microservices.

```
Browser (Next.js)    |FastAPI  -----  PostgreSQL (+ pgvector)
    |      \         |       Cloudflare R2 (private buckets, signed URLs)
    |       Redis  --  Celery workers: ingest | analysis | plan | render
                                   |          |        |
                                 Gemini     Gemini    FFmpeg
```

### Stack
- Frontend: Next.js, TypeScript, Tailwind CSS, shadcn/ui.
- Backend: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2.
- Database: PostgreSQL with pgvector.
- Storage: Cloudflare R2 (S3 API). MinIO in local dev.
- Jobs: Redis and Celery. Queues: ingest, analysis, plan, render.
- Video: FFmpeg (build with libx264, libass, libfreetype), PySceneDetect, OpenCV, librosa for beats and BPM.
- AI: Gemini behind a provider interface.
- Auth: Supabase Auth, JWT verified in FastAPI.
- Deploy: Vercel for the web app. Backend, workers and render workers as Docker containers on a cloud VM or container service.

**Provider interface:** Define `LLMProvider` with `analyze_media()`, `generate_structured()` and `embed()`. Gemini is the first implementation. No Gemini imports outside `backend/aura/providers/`.

Render workers run in their own image, with low concurrency and CPU limits, so heavy renders never starve the API.

Local dev: a single `docker compose up` starts postgres, redis, minio, api, workers and web.

## 5. Repository structure

```
aura/
  AGENTS.md
  docs/            SPEC.md, ARCHITECTURE.md, API.md, TIMELINE_SCHEMA.md
  apps/web/        Next.js app
  backend/
    aura/
      api/         routers
      core/        config, auth, db, logging
      modules/
        profiles/ projects/ media/ references/
        director/ planner/ render/ qa/
        exports/ billing/ publishing/
      providers/   llm/, storage/
      workers/     celery tasks
      cli.py       M0 entry point
    tests/
  packages/schemas/   shared JSON schemas (generated from Pydantic)
  infra/           docker, compose, deploy
  samples/         small test clips, reference reels, music (licensed)
```

## 6. Data model (PostgreSQL)

Rules for every table: UUID primary key, `user_id` column, `created_at`, soft delete where users can delete. All queries are scoped by `user_id`; add row-level security as a second layer.

- `profiles`: name, niche, platforms, language, defaults.
- `creator_style_profiles`: user_id, blueprint JSON, version, editable flag.
- `projects`: title, brief, status.
- `assets`: project_id, kind (video, photo, audio), storage_key, content_hash, duration, width, height, fps, rotation, codec, color_space, status.
- `scenes`: asset_id, start, end, description, tags[], quality_score, thumbnail_key.
- `scene_embeddings`: scene_id, vector (pgvector).
- `references`: user_id, storage_key, status.
- `style_blueprints`: reference_ids[], name, blueprint JSON.
- `messages`: project_id, role, content, tool_calls JSON.
- `concepts`: project_id, title, logline, structure JSON, scene_ids[].
- `timelines`: concept_id, version, parent_version_id, timeline JSON, created_by (ai or user).
- `render_jobs`: timeline_id, preset, status, progress, output_key, qa_report JSON, cost.
- `jobs`: generic job record (section 13).
- `exports`: render_job_id, caption, hashtags[], cover_key.
- `usage_ledger`: user_id, kind, amount, unit_cost, job_id.
- `plans`, `subscriptions`, `publish_accounts` (tokens encrypted).

## 7. Media ingest pipeline

Triggered when an upload completes. Each step is a separate idempotent task.
1. **Upload.** Browser requests presigned multipart upload URLs, sends chunks, then calls complete. Resumable. Validate file type by magic bytes, not extension. Enforce per-plan size limits.
2. **Probe.** ffprobe: duration, resolution, fps, rotation, codec, HDR flag, audio streams.
3. **Hash.** SHA-256 of the file. If the user already has this hash, link to existing analysis and stop. Also compute a perceptual hash for near-duplicates.
4. **Normalise.** Create an analysis proxy: 720p, constant 30 fps, H.264, rotation applied, HDR tone-mapped to SDR. This step prevents most later FFmpeg problems with iPhone HDR, variable frame rate and mixed sources.
5. **Thumbnails.** Poster frame plus a filmstrip per video.
6. **Scenes.** PySceneDetect on the proxy. Store start and end per scene.
7. **Frame sampling.** One to three representative frames per scene. Never send full video to the AI when frames will do.
8. **Visual analysis.** Send sampled frames to Gemini with a strict JSON schema: description, objects, environment, lighting, time of day, camera motion, people present, shot type, aesthetic score 1 to 10, usable boolean. Cache by content hash.
9. **Embed.** Embed each scene description and store in pgvector.
10. **Audio.** For music files: BPM, beat timestamps, energy curve (librosa). For video: speech detection and loudness.
11. **Done.** Set asset status, emit progress events.

Search: Natural-language query is embedded, run against pgvector, then optionally filtered by tags and time of day. The UI shows the actual clips, not text.

## 8. Reference pipeline and Style Blueprint

Principle: measure what can be measured, and use AI only for what cannot. Avoid vague style words.

Deterministic extraction (OpenCV, PySceneDetect, librosa):
- Average and median shot length, shot length distribution, cut rate over time.
- Cut-on-beat ratio and BPM.
- Total duration, aspect ratio, hook length (time to first cut).
- Colour statistics: warmth, saturation, contrast, brightness, vignette estimate; optionally a derived grade preset.
- Text overlay detection: position zone, on-screen time, count.
- Transition frequency by type (hard cut, fade, whip, zoom) using frame-difference heuristics.

AI extraction (Gemini, constrained to enums and short fields):
- Structure beats: hook, build, peak, resolution, with timestamps.
- Typography description mapped to the nearest built-in text style.
- Shot-type mix: wide, medium, close-up, drone, POV, detail.

Blueprint JSON (stored in `style_blueprints`):
`name, source_reference_ids[], pacing: { avg_shot_s, median_shot_s, cut_rate_curve[], hook_s }, audio: { bpm, cut_on_beat_ratio, energy_curve[] }, color: { temperature, saturation, contrast, brightness, vignette, lut_id? }, transitions: { cut, fade, dissolve, slide, zoom } as percentages, text: { position, style_id, density_per_10s }, structure: [ { beat, start_pct, end_pct } ], shot_mix: { wide, medium, close, drone, detail } as percentages`

Reference videos are uploaded directly. Instagram URLs are best-effort only and must fail gracefully, because public links often do not give reliable video access.

The Creator Style Profile is a Blueprint averaged over the user's chosen examples plus onboarding preferences. It stays editable.

## 9. Creative Director and Editing Planner

Flow for a request like: *make four reels from my Vizag trip*.
1. **Intent parse.** Extract number of reels, durations, requested styles, references to use, music preference.
2. **Retrieve.** Pull candidate scenes using vector search and filters, plus the Creator Style Profile and any selected Style Blueprints.
3. **Concept generation.** The Director proposes N concepts, each with title, logline, structure, target duration and a distinct scene set. Hard rule: concepts may share at most 30% of clips. Reject and regenerate if violated.
4. **Planning.** For each concept the Planner outputs a Timeline JSON (section 10), picking clips, in and out points, order, transitions, grade, text and audio. Clip cuts snap to beat timestamps when music is used.
5. **Validate.** Pydantic validation plus semantic checks. On failure, return errors to the model for one repair attempt, then fail the job with a clear message.
6. **Render** (section 11).

Director tools (function calling, all server-side): `search_scenes`, `get_asset_info`, `get_style_blueprint`, `get_creator_profile`, `create_concept`, `create_timeline`, `patch_timeline`, `start_render`, `get_render_status`. The model never touches files or the shell.

Skip rules: The Planner must drop unusable footage (blurred, shaky, black, duplicate) and does not need to use every asset.

## 10. Timeline schema

Implement in Pydantic v2 and export JSON Schema to `packages/schemas`.

```python
class Transition(BaseModel):
    type: Literal['cut','fade','dissolve','slideleft','slideright','wipeleft','zoomin']
    duration: float            # 0 to 1.0 seconds

class Grade(BaseModel):
    temperature: float = 0     # -1 to 1
    saturation: float = 1      # 0.5 to 1.8
    contrast: float = 1        # 0.7 to 1.5
    brightness: float = 0      # -0.2 to 0.2
    vignette: float = 0        # 0 to 1
    lut_id: str | None = None   # from built-in LUT list only

class Clip(BaseModel):
    id: str
    asset_id: UUID
    src_in: float              # seconds, >= 0
    src_out: float             # > src_in and <= asset duration
    speed: float = 1.0         # 0.5 to 2.0
    crop: Literal['center','subject','manual'] = 'subject'
    crop_box: Box | None = None
    motion: Literal['none','zoom_in','zoom_out','pan_left','pan_right'] = 'none'
    transition_in: Transition | None = None
    grade: Grade | None = None
    keep_audio: bool = False

class TextOverlay(BaseModel):
    text: str                  # max 80 chars
    start: float
    end: float
    position: Literal['top','center','bottom']
    style_id: str              # from built-in text styles

class AudioTrack(BaseModel):
    kind: Literal['music','original','voiceover']
    asset_id: UUID
    start: float = 0
    gain_db: float = 0
    fade_in: float = 0
    fade_out: float = 0.5
    duck_under_speech: bool = False

class Timeline(BaseModel):
    schema_version: int = 1
    concept_id: UUID
    style_blueprint_id: UUID | None
    output: Output             # 1080x1920, 30 fps, max_duration_s
    clips: list[Clip]
    text: list[TextOverlay] = []
    audio: list[AudioTrack] = []
    global_grade: Grade | None = None
```

### Semantic validation rules
- Every `asset_id` belongs to the same user and project.
- `src_out` never exceeds the asset's real duration.
- Photos are clips with `src_out - src_in` as display time and a motion value.
- Total duration is within 10% of the target, and never above the output max.
- Transition duration is less than half of either adjacent clip.
- Every `style_id` and `lut_id` exists in the built-in lists.
- If music is present, at least 70% of cuts land within 80 ms of a beat.
- No two consecutive clips use the same source scene.

## 11. Rendering engine and QA

Rule: FFmpeg commands are built by code from a validated Timeline. Strings from the LLM are never executed.

Supported operations (whitelist): trim, speed change, scale and crop to 9:16 (center, subject-aware or manual box), Ken Burns on photos, transitions via xfade for the listed types, colour adjustments via eq, colortemperature and lut3d, vignette, text via generated ASS subtitle files, audio mix with fades, ducking and loudnorm.

Approach: Render each clip to a normalised intermediate segment first, cache by hash of `(asset, in, out, speed, crop, grade)`. Then assemble with transitions and mix audio. Segment caching makes revisions fast and failures easy to isolate.

Two presets:
- `preview`: 540x960, fast preset, quick.
- `final`: 1080x1920, 30 fps, H.264 High, yuv420p, AAC 192k, `-movflags +faststart`, target loudness about -14 LUFS.

Automated QA (runs on every render, result stored in `qa_report`):
- `ffprobe`: correct resolution, fps, codec, duration within tolerance.
- `blackdetect` and `freezedetect`: fail on black or frozen frames not in the plan.
- Audio: no long silence, no clipping, loudness in range.
- Text: overlays within safe zones, no overflow.
- Cut-on-beat ratio matches the plan when music is used.

On failure: auto-retry once with fixes where possible, otherwise mark the version as failed with the reason.

Music licensing: Only user-uploaded audio (user confirms they hold the rights) or a licensed royalty-free library bundled with the app. Do not scrape trending Instagram audio into exports. The Publishing Hub should tell users they can add platform audio inside Instagram after upload.

## 12. Conversational editing and versions

User messages are converted into patches to the existing Timeline (JSON Patch operations), not full regenerations. This keeps edits predictable and cheap.

Intent types to support in M5:
- Reorder or replace the opening (start with the beach drone shot).
- Change total length (make it 20 seconds): trim lowest-scored clips first.
- Remove or add a scene or clip by description (search, then patch).
- Change pace (faster, slower): scale clip durations and transition density.
- Change grade (more cinematic, warmer).
- Change music, or move to a different Style Blueprint.
- Regenerate with a different storyline (creates a new concept, keeps the old one).

Every edit creates a new immutable version with `parent_version_id`. The UI lists versions, plays any of them side by side, and restores an older one as a new head. Only segments affected by the patch are re-rendered.

If an instruction is ambiguous, the Director asks one short clarifying question instead of guessing.

## 13. Background jobs

Every long operation is a job row plus a Celery task.
- Fields: `id, user_id, project_id, type, status (queued, running, succeeded, failed, cancelled), progress 0 to 100, stage label, attempts, max_attempts, error (code and message), cost_estimate, cost_actual, timestamps`.
- Idempotent tasks: running the same task twice must not duplicate output.
- Retries with exponential backoff for transient errors (network, AI rate limits). No retry for validation errors.
- Progress pushed to the browser by SSE or WebSocket. Polling is the fallback.
- Cancellation supported for render and analysis jobs.
- Per-user concurrency limits, so one user cannot fill the queue.

## 14. API surface (REST, JSON)

- Auth and profile: `GET/PATCH /me`, `GET/PATCH /me/style-profile`.
- Projects: `POST/GET /projects`, `GET/PATCH/DELETE /projects/{id}`.
- Media: `POST /uploads/init`, `POST /uploads/{id}/parts`, `POST /uploads/{id}/complete`, `GET /assets`, `GET /assets/{id}`, `DELETE /assets/{id}`, `POST /assets/search`.
- References: `POST /references`, `GET /references`, `GET /style-blueprints`, `PATCH /style-blueprints/{id}`.
- Director: `POST /projects/{id}/messages` (streams the reply and tool activity), `GET /projects/{id}/concepts`.
- Timelines and renders: `GET /timelines/{id}`, `POST /timelines/{id}/render`, `GET /renders/{id}`, `GET /projects/{id}/versions`, `POST /versions/{id}/restore`.
- Exports: `GET /exports/{id}` (signed MP4 URL, caption, hashtags, cover).
- Jobs: `GET /jobs/{id}`, `GET /jobs/{id}/events` (SSE), `POST /jobs/{id}/cancel`.
- Billing (M6): `GET /usage`, `POST /billing/checkout`, webhook endpoint.

Publish OpenAPI. Generate a typed TypeScript client for the web app from it.

## 15. Frontend

Design language: desktop-first, refined dark theme, restrained violet accent, clean sans-serif type, generous spacing, subtle motion. Define colour, spacing and type tokens once in Tailwind config and reuse them. Build a small design system (buttons, inputs, cards, dialogs, toasts, empty states, skeleton loaders) before building screens.

Screens:
- **My Studio (home):** greeting (*Hey {name}, what do you wanna cook today?*), recent projects, running jobs, completed reels, quick create.
- **Media Vault:** drag-and-drop and batch upload with real per-file progress, grid with thumbnails, natural-language search that returns clips, duplicates flagged.
- **Reference Lab:** upload references, group into collections, view the extracted Style Blueprint as readable numbers and charts, edit and save.
- **Project workspace:** three panes: chat with the Director, video preview player, versions and concepts list. Concept cards show each reel with status and QA result.
- **Publishing Hub:** preview, download MP4, copy caption and hashtags, cover image picker.
- **Settings:** creator profile and style profile, usage and plan.

Every list needs loading, empty and error states. Every job needs visible progress and a cancel option.

## 16. Security, privacy and cost control

### Security
- Private buckets only. Access through short-lived signed URLs (minutes, not days).
- Every query scoped by user. Add automated tests that try to read another user's data and must fail.
- Validate uploads by magic bytes, size and duration limits. Run ffprobe on untrusted files inside the worker container with resource limits.
- No shell string interpolation anywhere. Use argument lists and whitelisted options.
- Secrets only in environment variables. Social tokens encrypted at rest.
- Retention policy: deleted projects and assets are purged from storage after a set window; account deletion purges everything.
- Rate limiting on auth, upload and message endpoints.

### Cost control
- Send only proxies and sampled frames to the AI, never original files.
- Cache all analysis by content hash.
- Log estimated and actual cost on every job (AI tokens, render seconds, storage, egress).
- Dashboard query for cost per generated reel and per user.
- Hard per-plan caps on storage, analysis minutes and renders.
- Plans (hypotheses to validate, in INR per month): Free (small media limit, a few preview-quality generations), Creator at roughly 499, Pro at roughly 999, Studio at roughly 1,999. No unlimited rendering. Use a credit ledger: each analysis minute and each render consumes credits. Use an India-friendly payment provider (Razorpay) behind a `PaymentProvider` interface.

## 17. AGENTS.md rules (copy into repo root)

- Read `docs/SPEC.md` before starting any task. Work only on the current milestone.
- The LLM outputs Timeline JSON only. Never execute model-generated strings as shell, SQL or code.
- No mock implementations in app code. Mocks are allowed only inside `tests/`. If a real integration is blocked, stop and report the blocker.
- Every feature ships with tests and meets the acceptance criteria listed for its milestone. Run the tests and the app, then report real results.
- Every table and query is scoped by `user_id`. Add a cross-user access test for every new endpoint.
- All AI outputs are validated against Pydantic schemas. Cache by content hash.
- Keep module boundaries: modules talk through service interfaces, not each other's tables.
- Pin dependency versions. Document env vars in `.env.example`. Never commit secrets.
- Small commits, one concern each, with clear messages. Update docs when contracts change.
- If the spec and reality disagree, update the spec in the same change and say so.

## 18. Antigravity workflow

Agent roles (separate tasks with clear file ownership to avoid conflicts):
- **Technical Lead:** repo setup, docker compose, CI, module boundaries, reviews every merge.
- **Backend Engineer:** auth, DB, migrations, uploads, jobs, APIs.
- **AI Engineer:** providers, media analysis, reference analysis, Director, Planner, prompts and schemas.
- **Video Engineer:** probe and normalise, renderer, segment cache, QA, beat sync.
- **Frontend Engineer:** design system and screens.

Working rules:
- One milestone at a time. Within a milestone, run agents in parallel only when they own different folders.
- Every task prompt includes: goal, files owned, inputs and outputs, acceptance criteria, how to run and test it.
- Require each agent to run the code and show evidence: test output, a sample MP4, a screenshot of the working screen.
- Review all diffs yourself, especially anything touching auth, storage and FFmpeg.
- Keep a `docs/DECISIONS.md` log of choices and reasons.

First task to give Antigravity (M0 kickoff):
> Build the M0 CLI in `backend/aura/`. Steps: probe and normalise input clips; detect scenes; sample frames and call Gemini through the provider interface with a JSON schema to describe and score each scene; extract BPM and beat times from the music file; extract a Style Blueprint from the reference using measured values only; have the Planner output a validated Timeline JSON with cuts snapped to beats; render with FFmpeg through a command builder with a whitelist of operations; run QA checks. Provide tests for the validator and the command builder, and run the full pipeline on `samples/`. Report the output MP4 path, the Timeline JSON, the QA report and the total AI cost.

## 19. Metrics to instrument from day one

- Upload success rate; analysis and render success rate.
- Time from upload complete to first reel.
- Accept-without-major-edit rate (target 70%, a hypothesis to test, not a promise).
- Revisions per reel; repeat projects per user.
- Cost per reel; gross margin per plan.
- Weekly active creators and 30-day retention.

Log these as structured events from M1 so the data exists when it is needed.

## 20. Definition of done for v1

A new user can sign up, upload a trip's photos and videos, upload one or two reference reels, ask for four reels, watch four distinct, QA-passed videos appear with real progress, refine one by chat, compare versions, and download the MP4 with caption and hashtags. Cost per reel is measured and known. At least five real creators have used it and at least one has said they would pay.
