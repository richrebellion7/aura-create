"""Scene detection (PySceneDetect) and representative frame sampling."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
from scenedetect import ContentDetector, SceneManager, open_video


@dataclass(frozen=True)
class DetectedScene:
    scene_id: str
    start: float
    end: float
    frame_paths: list[Path]


def detect_video_scenes(
    video_path: Path,
    duration_s: float,
    frames_dir: Path,
    *,
    content_threshold: float = 27.0,
    min_scene_len_s: float = 0.6,
    frame_skip: int = 2,
) -> list[DetectedScene]:
    """Run PySceneDetect on a normalised video proxy and sample 1-3 frames per scene."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    video = open_video(str(video_path))
    manager = SceneManager()
    manager.add_detector(ContentDetector(threshold=content_threshold))
    manager.detect_scenes(video, frame_skip=frame_skip)
    scene_list = manager.get_scene_list()

    intervals: list[tuple[float, float]] = []
    for start_tc, end_tc in scene_list:
        s = round(float(start_tc.get_seconds()), 3)
        e = round(float(end_tc.get_seconds()), 3)
        if e - s >= min_scene_len_s:
            intervals.append((s, e))

    if not intervals and duration_s > 0:
        intervals = [(0.0, round(duration_s, 3))]

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Failed to open video for frame sampling: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

    detected: list[DetectedScene] = []
    try:
        for idx, (start_s, end_s) in enumerate(intervals):
            span = max(end_s - start_s, 0.1)
            if span < 1.5:
                sample_times = [start_s + span * 0.5]
            elif span < 4.0:
                sample_times = [start_s + span * 0.25, start_s + span * 0.75]
            else:
                sample_times = [
                    start_s + span * 0.2,
                    start_s + span * 0.5,
                    start_s + span * 0.8,
                ]

            saved_frames: list[Path] = []
            for f_idx, t_s in enumerate(sample_times):
                frame_num = min(max(int(t_s * fps), 0), max(total_frames - 1, 0))
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_num)
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                out_path = frames_dir / f"scene_{idx:03d}_frame_{f_idx}.jpg"
                cv2.imwrite(str(out_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
                saved_frames.append(out_path)

            if saved_frames:
                detected.append(
                    DetectedScene(
                        scene_id=f"scene_{idx:03d}",
                        start=start_s,
                        end=end_s,
                        frame_paths=saved_frames,
                    )
                )
    finally:
        cap.release()

    return detected
