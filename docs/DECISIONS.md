# Architecture & Implementation Decisions (`DECISIONS.md`)

## ADR-001: M0 CLI Scope & Local Storage
- **Date:** 2026-12-02
- **Context:** Milestone M0 specifies a CLI-only quality proof without UI, auth, PostgreSQL, or R2.
- **Decision:** Use a local JSON/file-based content-hash cache (`.aura_cache/`) in the working/project cache directory for analysed media, proxies, sampled frames, audio analysis, and rendered segments. Keep all provider calls behind `LLMProvider` (`backend/aura/providers/llm/`).
- **Reason:** Satisfies "analyse once, cache forever (keyed by file content hash)" while keeping M0 free of heavy infra dependencies.

## ADR-002: M0 Reference Style Blueprint Extraction
- **Date:** 2026-12-02
- **Context:** Section 18 M0 kickoff specifies "extract a Style Blueprint from the reference using measured values only", while Section 8 describes deterministic extraction plus optional AI extraction.
- **Decision:** Implement deterministic OpenCV + PySceneDetect + librosa extraction for M0 (`modules/references/extractor.py`) to compute shot lengths, cut rate, hook length, color warmth/saturation/contrast/brightness/vignette, transition ratios, BPM, and cut-on-beat ratio without extra AI calls in M0.
- **Reason:** Strictly satisfies M0 kickoff requirement ("using measured values only") and reduces cost and variance.

## ADR-003: Gemini SDK & Model Configuration
- **Date:** 2026-12-02
- **Context:** Google's official `google-genai` SDK supports structured JSON output (`response_mime_type="application/json"`, `response_schema=...`), multimodal image frame inputs, and token usage metadata.
- **Decision:** Implement `GeminiProvider` in `backend/aura/providers/llm/gemini.py` using `google-genai` with configurable model name (`AURA_GEMINI_MODEL`, defaulting to `gemini-2.5-flash`) and explicit token-to-USD cost calculation logged per call.
- **Reason:** Keeps Gemini imports strictly confined to `backend/aura/providers/` as required by Section 4.

## ADR-004: Deterministic FFmpeg Command Builder & Segment Caching
- **Date:** 2026-12-02
- **Context:** Section 11 requires all FFmpeg commands to be built deterministically by code from a validated `Timeline` using whitelisted operations only, with no shell string interpolation.
- **Decision:** Implement `backend/aura/modules/render/command_builder.py` returning `list[str]` argv lists executed via `subprocess.run(..., shell=False)`. Render each clip to a cached normalised intermediate segment first, then chain `xfade` video transitions and mix audio (`amix` / `sidechaincompress` / `loudnorm`).
- **Reason:** Guarantees zero shell injection risk, isolates per-clip failures, and enables segment caching.

## ADR-005: Studio Frontend & Real Local FastAPI Server
- **Date:** 2026-12-02
- **Context:** After M0 CLI verification passed on `samples/`, the product owner requested the polished, premium-looking frontend (`apps/web/`) immediately. Per `AGENTS.md`, no mock implementations are allowed in app code.
- **Decision:** Build the Next.js + TypeScript + Tailwind CSS Studio UI (`apps/web/`) following Section 15's design language, backed by a real local FastAPI server (`backend/aura/api/`) executing the real M0 media ingest, Gemini analysis, reference Style Blueprint extraction, beat-synced Timeline planning, FFmpeg rendering, and QA checks, persisted in local JSON state (`.aura_studio/`) until M1 PostgreSQL/R2/Supabase Auth are wired.
- **Reason:** Delivers real uploads, real progress streams (SSE), real AI search/planning, and real MP4 playback/export without violating the zero-mock rule.
