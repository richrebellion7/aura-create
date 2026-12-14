"""Tests for Planner single-repair loop using a test-only mock LLMProvider."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from aura.modules.media.schemas import AudioAnalysis, AssetRecord, ProbeInfo, SceneAnalysisLLM, SceneRecord
from aura.modules.planner.planner import plan_timeline
from aura.modules.planner.schemas import AudioTrack, Clip, Output, Timeline
from aura.providers.llm.base import CostTracker, EmbeddingResult, LLMProvider, LLMResult, UsageStats


class MockSequentialLLM(LLMProvider):
    def __init__(self, responses: list[Timeline]) -> None:
        self._responses = list(responses)
        self.cost_tracker = CostTracker()
        self.calls = 0

    def analyze_media(self, images: list[Path], prompt: str, response_schema, *, system_instruction=None):
        raise NotImplementedError

    def generate_structured(self, prompt: str, response_schema, *, system_instruction=None):
        self.calls += 1
        tl = self._responses.pop(0)
        return LLMResult(data=tl, usage=UsageStats(model="mock", input_tokens=10, output_tokens=10, total_tokens=20))

    def embed(self, texts: list[str]) -> EmbeddingResult:
        raise NotImplementedError


def _sample_assets():
    v1_id, v2_id, m_id = uuid4(), uuid4(), uuid4()
    scene_meta = SceneAnalysisLLM(
        description="Beach sunrise drone",
        objects=["ocean", "sand"],
        environment="beach",
        lighting="golden_hour",
        time_of_day="dawn",
        camera_motion="drone",
        people_present=False,
        shot_type="drone",
        aesthetic_score=9.0,
        usable=True,
    )
    v1 = AssetRecord(
        asset_id=v1_id,
        source_path="v1.mp4",
        filename="v1.mp4",
        kind="video",
        content_hash="h1",
        probe=ProbeInfo(duration=5.0, width=1080, height=1920, fps=30.0, codec="h264"),
        scenes=[SceneRecord(scene_id="s1", asset_id=v1_id, start=0.0, end=5.0, analysis=scene_meta)],
    )
    v2 = AssetRecord(
        asset_id=v2_id,
        source_path="v2.mp4",
        filename="v2.mp4",
        kind="video",
        content_hash="h2",
        probe=ProbeInfo(duration=5.0, width=1080, height=1920, fps=30.0, codec="h264"),
        scenes=[SceneRecord(scene_id="s2", asset_id=v2_id, start=0.0, end=5.0, analysis=scene_meta)],
    )
    music = AssetRecord(
        asset_id=m_id,
        source_path="m.wav",
        filename="m.wav",
        kind="audio",
        content_hash="hm",
        probe=ProbeInfo(duration=15.0, width=1, height=1, fps=0.0, codec="pcm_s16le", has_audio=True),
        audio=AudioAnalysis(duration=15.0, bpm=120.0, beat_times=[0.5 * i for i in range(1, 30)]),
    )
    return v1, v2, music


def test_planner_repairs_invalid_first_timeline() -> None:
    v1, v2, music = _sample_assets()
    # First attempt uses unknown asset_id -> triggers repair
    bad_tl = Timeline(
        output=Output(max_duration_s=12.0),
        clips=[Clip(id="c1", asset_id=uuid4(), src_in=0.0, src_out=5.0)],
    )
    good_tl = Timeline(
        output=Output(max_duration_s=12.0),
        clips=[
            Clip(id="c1", asset_id=v1.asset_id, scene_id="s1", src_in=0.0, src_out=3.0),
            Clip(id="c2", asset_id=v2.asset_id, scene_id="s2", src_in=0.0, src_out=3.0),
        ],
        audio=[AudioTrack(kind="music", asset_id=music.asset_id)],
    )
    llm = MockSequentialLLM([bad_tl, good_tl])
    result = plan_timeline("make a 6s travel reel", [v1, v2], llm, music_asset=music)
    assert llm.calls == 2
    assert len(result.clips) == 2


def test_planner_raises_after_second_failure() -> None:
    v1, v2, music = _sample_assets()
    bad_tl = Timeline(
        output=Output(max_duration_s=12.0),
        clips=[Clip(id="c1", asset_id=uuid4(), src_in=0.0, src_out=5.0)],
    )
    llm = MockSequentialLLM([bad_tl, bad_tl])
    with pytest.raises(ValueError, match="failed semantic validation after repair"):
        plan_timeline("make a 6s travel reel", [v1, v2], llm, music_asset=music)
