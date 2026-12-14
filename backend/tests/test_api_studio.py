"""Tests for the FastAPI Studio API surface."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from aura.api.app import create_app


def test_studio_api_crud_and_health(tmp_path: Path) -> None:
    app = create_app(studio_dir=tmp_path / "studio")
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    me = client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["name"] == "Tazeem"

    upd = client.patch(
        "/api/me",
        json={
            "name": "Tazeem A.",
            "niche": "Travel",
            "platforms": ["Instagram Reels"],
            "language": "English",
            "default_duration_s": 25.0,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Tazeem A."

    proj = client.post("/api/projects", json={"title": "Vizag Trip", "brief": "Sunset drone reel"})
    assert proj.status_code == 200
    pid = proj.json()["id"]

    listed = client.get("/api/projects")
    assert listed.status_code == 200
    assert any(p["id"] == pid for p in listed.json()["projects"])

    detail = client.get(f"/api/projects/{pid}")
    assert detail.status_code == 200
    assert detail.json()["project"]["title"] == "Vizag Trip"

    missing = client.get(f"/api/projects/{uuid4()}")
    assert missing.status_code == 404

    usage = client.get("/api/usage")
    assert usage.status_code == 200
    assert "total_cost_usd" in usage.json()


def test_detect_media_kind_does_not_read_entire_file(tmp_path: Path, monkeypatch) -> None:
    from aura.modules.media.probe import detect_media_kind

    sample = tmp_path / "big.mp4"
    sample.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 1024)

    def _forbid_read_bytes(self):  # pragma: no cover
        raise AssertionError("detect_media_kind must not call read_bytes() on large files")

    monkeypatch.setattr(Path, "read_bytes", _forbid_read_bytes)
    assert detect_media_kind(sample) == "video"


def test_resolve_music_asset_prefers_named_and_uploaded_tracks() -> None:
    from aura.api.app import _resolve_music_asset
    from aura.modules.media.schemas import AudioAnalysis, AssetRecord, ProbeInfo

    sample_song = AssetRecord(
        asset_id=uuid4(),
        source_path=r"C:\repo\samples\song.mp3",
        filename="song.mp3",
        kind="audio",
        content_hash="h1",
        probe=ProbeInfo(duration=35.0, width=1, height=1, fps=0.0, codec="mp3", has_audio=True),
        audio=AudioAnalysis(duration=35.0, bpm=117.5, beat_times=[0.5, 1.0]),
    )
    user_song = AssetRecord(
        asset_id=uuid4(),
        source_path=r"C:\repo\.aura_studio\uploads\fcb9f6d4_Lamberghini.mp3",
        filename="fcb9f6d4_Lamberghini.mp3",
        kind="audio",
        content_hash="h2",
        probe=ProbeInfo(duration=180.0, width=1, height=1, fps=0.0, codec="mp3", has_audio=True),
        audio=AudioAnalysis(duration=180.0, bpm=103.4, beat_times=[0.58, 1.16]),
    )
    assets = {str(sample_song.asset_id): sample_song, str(user_song.asset_id): user_song}

    picked_named = _resolve_music_asset([sample_song, user_song], None, "use lamberghini track", assets)
    assert picked_named is not None and picked_named.asset_id == user_song.asset_id

    picked_default = _resolve_music_asset([sample_song, user_song], None, "make a cool reel", assets)
    assert picked_default is not None and picked_default.asset_id == user_song.asset_id
