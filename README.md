# AuraCreate — AI-Directed Vertical Video Editing Studio

**Live Studio App:** https://aura-create.vercel.app/  
**Backend API (Health):** https://auracreate-api.onrender.com/api/health

AuraCreate is an AI-directed 9:16 video editing pipeline and full-stack studio workspace. Creators upload raw photos, video clips, music, and optional reference reels, describe what they want in plain English, and receive beat-synced `1080×1920` MP4 reels refined through chat.

> **Core rule:** The LLM decides, deterministic code executes. Gemini outputs strictly Pydantic-validated `Timeline JSON`; deterministic Python compiles whitelisted, non-shell FFmpeg commands.

## Architecture

```
Next.js 16 Studio (apps/web)  ──SSE / REST──▶  FastAPI Backend (backend/aura/api)
                                                   ├── Media Ingest (ffprobe, PySceneDetect, librosa, Gemini Vision)
                                                   ├── Reference Lab (OpenCV, PySceneDetect, librosa Style Blueprint)
                                                   ├── Creative Director & Planner (Timeline JSON + 80ms Beat Sync)
                                                   ├── FFmpeg Renderer (segment cache, LUTs, ASS subtitles, -14 LUFS)
                                                   └── Automated QA (ffprobe, blackdetect, freezedetect, ebur128)
```

## Key Engineering Highlights
- **Zero-Shell AI Boundary:** All AI outputs are validated against Pydantic v2 schemas (`packages/schemas/`) plus semantic checks (duration tolerances, photo Ken Burns motion, `xfade` bounds, consecutive scene deduplication, `>= 70%` cuts within `80 ms` of beats) with an automatic single-repair loop.
- **Content-Hash & Segment Caching:** SHA-256 asset cache (*analyse once, cache forever*) and per-clip segment caching so conversational Timeline patches only re-render changed clips.
- **Live Streaming & Automated QA:** Real-time FFmpeg `-progress` streaming, SSE job updates with polling fallback, immutable version history with restore, and automated post-render QA.

## Local Development

### Prerequisites
- Python 3.12+, Node.js 20+, and FFmpeg (`ffmpeg` + `ffprobe` on `PATH`)
- A `GEMINI_API_KEY`

### 1. Backend & CLI
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
pip install --no-deps -e backend
copy .env.example .env  # set GEMINI_API_KEY

# Optional: generate synthetic sample clips in samples/
python samples/generate_samples.py

# Run M0 CLI
python -m aura.cli make --media ./samples/clips --ref ./samples/ref.mp4 --music ./samples/song.mp3 --prompt "cinematic 30s travel reel"

# Start FastAPI Studio Backend
uvicorn aura.api.app:app --host 127.0.0.1 --port 8000
```

### 2. Frontend Studio (`apps/web`)
```powershell
cd apps/web
copy .env.example .env.local
npm install
npm run dev
```

### 3. Tests
```powershell
pytest backend/tests -v
```

## Deploying to GitHub + Cloud (Public Link)

Because the backend executes `ffmpeg`, `OpenCV`, `PySceneDetect`, and `librosa`, deploy the **frontend to Vercel** and the **Dockerized backend to Render / Railway / Fly.io**:

1. **Backend (Render via `render.yaml` or Railway via `Dockerfile`):**
   - Connect your GitHub repo as a **Docker Web Service** (`Dockerfile` at repo root).
   - Set env var `GEMINI_API_KEY` (and optionally `AURA_CORS_ORIGINS=https://your-app.vercel.app`).
   - Health check endpoint: `/api/health`.
2. **Frontend (Vercel):**
   - Import the same GitHub repo on Vercel with **Root Directory** = `apps/web`.
   - Set env var `NEXT_PUBLIC_API_URL=https://<your-backend-url>`.
   - Deploy to get your live public URL.
