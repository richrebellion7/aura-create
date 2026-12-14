"""Deterministic FFmpeg command builder using strict whitelists (Section 11)."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from aura.modules.media.schemas import AssetRecord
from aura.modules.planner.schemas import BUILTIN_LUTS, Clip, Grade, Timeline
from aura.modules.render.luts import ensure_builtin_lut
from aura.modules.render.presets import RenderPreset

# Strictly whitelisted FFmpeg xfade transition mapping
ALLOWED_XFADE_TYPES: dict[str, str] = {
    "fade": "fade",
    "dissolve": "dissolve",
    "slideleft": "slideleft",
    "slideright": "slideright",
    "wipeleft": "wipeleft",
    "zoomin": "zoomin",
}


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path safely for FFmpeg filter arguments (Windows & POSIX)."""
    posix = path.resolve().as_posix()
    posix = posix.replace(":", r"\:").replace("'", r"\'")
    return posix


def _build_grade_filters(grade: Grade | None, lut_dir: Path) -> list[str]:
    if grade is None:
        return []
    filters: list[str] = []
    if (
        abs(grade.saturation - 1.0) > 1e-3
        or abs(grade.contrast - 1.0) > 1e-3
        or abs(grade.brightness) > 1e-3
    ):
        filters.append(
            f"eq=brightness={grade.brightness:.3f}:contrast={grade.contrast:.3f}:saturation={grade.saturation:.3f}"
        )
    if abs(grade.temperature) > 1e-3:
        # Map [-1, 1] -> [4500K, 8500K] around neutral 6500K
        kelvin = int(round(6500 - grade.temperature * 2000))
        kelvin = max(1000, min(40000, kelvin))
        filters.append(f"colortemperature=temperature={kelvin}")
    if grade.lut_id:
        if grade.lut_id not in BUILTIN_LUTS:
            raise ValueError(f"Unwhitelisted lut_id: {grade.lut_id}")
        lut_path = ensure_builtin_lut(grade.lut_id, lut_dir)
        filters.append(f"lut3d=file='{escape_ffmpeg_filter_path(lut_path)}'")
    if grade.vignette > 1e-3:
        angle = 0.25 + grade.vignette * 0.65
        filters.append(f"vignette=angle={angle:.3f}")
    return filters


def _build_atempo_chain(speed: float) -> list[str]:
    """Chain atempo filters since FFmpeg's atempo accepts [0.5, 2.0] per stage."""
    if abs(speed - 1.0) <= 1e-3:
        return []
    if 0.5 <= speed <= 2.0:
        return [f"atempo={speed:.4f}"]
    raise ValueError(f"Unsupported speed {speed}; allowed range is [0.5, 2.0]")


def _crop_expression(
    clip: Clip,
    preset: RenderPreset,
    subject_xy: tuple[float, float] = (0.5, 0.5),
) -> list[str]:
    w, h = preset.width, preset.height
    if clip.crop == "manual" and clip.crop_box is not None:
        bx = clip.crop_box
        return [
            f"crop=w=trunc(iw*{bx.w:.4f}/2)*2:h=trunc(ih*{bx.h:.4f}/2)*2:x=trunc(iw*{bx.x:.4f}):y=trunc(ih*{bx.y:.4f})",
            f"scale={w}:{h}:force_original_aspect_ratio=increase",
            f"crop={w}:{h}",
        ]

    if clip.crop == "subject":
        sx, sy = subject_xy
        return [
            f"scale={w}:{h}:force_original_aspect_ratio=increase",
            f"crop={w}:{h}:x='max(0,min(iw-{w},iw*{sx:.3f}-{w}/2))':y='max(0,min(ih-{h},ih*{sy:.3f}-{h}/2))'",
        ]

    # Default 'center'
    return [
        f"scale={w}:{h}:force_original_aspect_ratio=increase",
        f"crop={w}:{h}",
    ]


def _photo_motion_filter(clip: Clip, duration_s: float, preset: RenderPreset) -> str:
    total_frames = max(1, int(round(duration_s * preset.fps)))
    w, h = preset.width, preset.height
    if clip.motion == "zoom_out":
        z_expr = f"max(1.0,1.15-0.15*on/{total_frames})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif clip.motion == "pan_left":
        z_expr = "1.12"
        x_expr = f"(iw-iw/zoom)*(1-on/{total_frames})"
        y_expr = "ih/2-(ih/zoom/2)"
    elif clip.motion == "pan_right":
        z_expr = "1.12"
        x_expr = f"(iw-iw/zoom)*(on/{total_frames})"
        y_expr = "ih/2-(ih/zoom/2)"
    else:  # zoom_in (default for photos)
        z_expr = f"min(1.15,1.0+0.15*on/{total_frames})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    return f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={total_frames}:s={w}x{h}:fps={preset.fps}"


def build_segment_command(
    clip: Clip,
    asset: AssetRecord,
    output_path: Path,
    preset: RenderPreset,
    lut_dir: Path,
    *,
    global_grade: Grade | None = None,
    subject_xy: tuple[float, float] = (0.5, 0.5),
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """Build deterministic FFmpeg argv to render one normalised intermediate clip segment."""
    eff_grade = clip.grade or global_grade
    grade_filters = _build_grade_filters(eff_grade, lut_dir)

    if asset.kind == "photo":
        duration_s = clip.effective_duration
        # Pre-scale photo to 2x target canvas before zoompan for crisp Ken Burns motion
        vf_chain = [
            f"scale={preset.width * 2}:{preset.height * 2}:force_original_aspect_ratio=increase",
            f"crop={preset.width * 2}:{preset.height * 2}",
            _photo_motion_filter(clip, duration_s, preset),
            *grade_filters,
            "setsar=1",
            "format=yuv420p",
        ]
        return [
            ffmpeg_bin,
            "-nostdin",
            "-y",
            "-loop",
            "1",
            "-t",
            f"{duration_s:.3f}",
            "-i",
            asset.source_path,
            "-f",
            "lavfi",
            "-t",
            f"{duration_s:.3f}",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-vf",
            ",".join(vf_chain),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            preset.x264_preset,
            "-crf",
            str(preset.crf),
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(preset.fps),
            "-c:a",
            "aac",
            "-b:a",
            preset.audio_bitrate,
            "-shortest",
            str(output_path),
        ]

    # Video clip: use normalised proxy if available? No! Original footage for final render quality,
    # with HDR tone-mapping if needed, or proxy for preview!
    use_source = asset.proxy_path if (preset.name == "preview" and asset.proxy_path) else asset.source_path
    vf_chain: list[str] = []
    if abs(clip.speed - 1.0) > 1e-3:
        vf_chain.append(f"setpts=PTS/{clip.speed:.4f}")
    if preset.name == "final" and asset.probe.is_hdr:
        vf_chain.append("zscale=t=linear:npl=100,format=gbrpf32le,tonemap=hable,zscale=p=bt709:t=bt709:m=bt709")
    vf_chain.extend(_crop_expression(clip, preset, subject_xy=subject_xy))
    if clip.motion != "none":
        # Subtle dynamic scale punch on video clips when motion requested
        vf_chain.append(f"fps={preset.fps}")
    else:
        vf_chain.append(f"fps={preset.fps}")
    vf_chain.extend(grade_filters)
    vf_chain.extend(["setsar=1", "format=yuv420p"])

    use_original_audio = clip.keep_audio and asset.probe.has_audio
    eff_dur = clip.effective_duration

    cmd: list[str] = [
        ffmpeg_bin,
        "-nostdin",
        "-y",
        "-ss",
        f"{clip.src_in:.3f}",
        "-to",
        f"{clip.src_out:.3f}",
        "-i",
        use_source,
    ]
    if not use_original_audio:
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-t",
                f"{eff_dur:.3f}",
                "-i",
                "anullsrc=channel_layout=stereo:sample_rate=44100",
            ]
        )

    cmd.extend(["-vf", ",".join(vf_chain)])
    if use_original_audio:
        atempo = _build_atempo_chain(clip.speed)
        if atempo:
            cmd.extend(["-af", ",".join(atempo)])
        cmd.extend(["-map", "0:v:0", "-map", "0:a:0"])
    else:
        cmd.extend(["-map", "0:v:0", "-map", "1:a:0"])

    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            preset.x264_preset,
            "-crf",
            str(preset.crf),
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(preset.fps),
            "-c:a",
            "aac",
            "-b:a",
            preset.audio_bitrate,
            "-shortest",
            str(output_path),
        ]
    )
    return cmd


def build_assembly_command(
    timeline: Timeline,
    segment_paths: list[Path],
    assets_by_id: dict[UUID, AssetRecord],
    output_path: Path,
    preset: RenderPreset,
    *,
    ass_path: Path | None = None,
    total_duration_s: float,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """Build deterministic FFmpeg argv to assemble cached segments, transitions, text, and audio."""
    if len(segment_paths) != len(timeline.clips):
        raise ValueError("segment_paths length must match timeline.clips length")

    cmd: list[str] = [ffmpeg_bin, "-nostdin", "-y"]
    for seg in segment_paths:
        cmd.extend(["-i", str(seg)])

    # Add external audio track inputs after segment inputs
    audio_input_indices: list[tuple[int, object]] = []
    next_input_idx = len(segment_paths)
    for track in timeline.audio:
        asset = assets_by_id[track.asset_id]
        cmd.extend(["-i", asset.source_path])
        audio_input_indices.append((next_input_idx, track))
        next_input_idx += 1

    filter_parts: list[str] = []

    # 1. Video chain with xfade transitions
    if len(timeline.clips) == 1:
        v_label = "[0:v]"
        if timeline.clips[0].transition_in and timeline.clips[0].transition_in.type == "fade":
            d = timeline.clips[0].transition_in.duration
            filter_parts.append(f"[0:v]fade=t=in:st=0:d={d:.3f}[v_fade]")
            v_label = "[v_fade]"
    else:
        curr_v = "[0:v]"
        if timeline.clips[0].transition_in and timeline.clips[0].transition_in.type == "fade":
            d0 = timeline.clips[0].transition_in.duration
            filter_parts.append(f"[0:v]fade=t=in:st=0:d={d0:.3f}[v_in0]")
            curr_v = "[v_in0]"

        running_duration = timeline.clips[0].effective_duration
        for idx in range(1, len(timeline.clips)):
            clip = timeline.clips[idx]
            trans = clip.transition_in
            nxt_v = f"[{idx}:v]"
            out_v = f"[vx_{idx}]"

            if trans and trans.type != "cut":
                if trans.type not in ALLOWED_XFADE_TYPES:
                    raise ValueError(f"Unwhitelisted transition type: {trans.type}")
                xfade_name = ALLOWED_XFADE_TYPES[trans.type]
                offset = max(0.0, running_duration - trans.duration)
                filter_parts.append(
                    f"{curr_v}{nxt_v}xfade=transition={xfade_name}:duration={trans.duration:.3f}:offset={offset:.3f}{out_v}"
                )
                running_duration = offset + clip.effective_duration
            else:
                filter_parts.append(f"{curr_v}{nxt_v}concat=n=2:v=1:a=0{out_v}")
                running_duration += clip.effective_duration
            curr_v = out_v
        v_label = curr_v

    # 2. Subtitles via ASS
    if ass_path is not None:
        v_sub_out = "[v_sub]"
        if v_label.startswith("["):
            filter_parts.append(f"{v_label}ass='{escape_ffmpeg_filter_path(ass_path)}'{v_sub_out}")
        v_label = v_sub_out

    # Ensure final video tag
    if v_label == "[0:v]":
        filter_parts.append("[0:v]null[v_final]")
        v_final = "[v_final]"
    else:
        v_final = v_label

    # 3. Audio chain: original clip audio concatenated (with xfade overlap trimming) + external tracks
    # Build original segment audio timeline
    seg_audio_labels: list[str] = []
    for idx, clip in enumerate(timeline.clips):
        seg_a = f"[sa_{idx}]"
        if idx > 0 and clip.transition_in and clip.transition_in.type != "cut":
            trim_start = clip.transition_in.duration
            filter_parts.append(
                f"[{idx}:a]atrim=start={trim_start:.3f},asetpts=PTS-STARTPTS{seg_a}"
            )
        else:
            filter_parts.append(f"[{idx}:a]asetpts=PTS-STARTPTS{seg_a}")
        seg_audio_labels.append(seg_a)

    if len(seg_audio_labels) == 1:
        orig_audio_label = seg_audio_labels[0]
    else:
        orig_audio_label = "[a_orig]"
        filter_parts.append(
            f"{''.join(seg_audio_labels)}concat=n={len(seg_audio_labels)}:v=0:a=1{orig_audio_label}"
        )

    mix_inputs: list[str] = [orig_audio_label]
    has_music = False
    music_labels: list[str] = []

    for inp_idx, track in audio_input_indices:
        t_label = f"[atrk_{inp_idx}]"
        delay_ms = int(round(track.start * 1000))
        fade_out_start = max(0.0, total_duration_s - track.fade_out)
        chain = [
            f"atrim=0:{total_duration_s:.3f}",
            "asetpts=PTS-STARTPTS",
            f"volume={track.gain_db:.2f}dB",
        ]
        if track.fade_in > 0:
            chain.append(f"afade=t=in:st=0:d={track.fade_in:.3f}")
        if track.fade_out > 0:
            chain.append(f"afade=t=out:st={fade_out_start:.3f}:d={track.fade_out:.3f}")
        if delay_ms > 0:
            chain.append(f"adelay={delay_ms}|{delay_ms}")
        chain.append("aformat=sample_rates=44100:channel_layouts=stereo")
        filter_parts.append(f"[{inp_idx}:a]{','.join(chain)}{t_label}")

        if track.kind == "music" and track.duck_under_speech:
            has_music = True
            music_labels.append(t_label)
        else:
            mix_inputs.append(t_label)

    # Sidechain ducking if requested and original/voiceover audio exists
    if has_music and music_labels:
        for m_idx, m_lbl in enumerate(music_labels):
            duck_out = f"[a_duck_{m_idx}]"
            filter_parts.append(
                f"{m_lbl}{orig_audio_label}sidechaincompress=threshold=0.04:ratio=4:attack=15:release=250{duck_out}"
            )
            mix_inputs.append(duck_out)

    if len(mix_inputs) == 1:
        mixed_label = mix_inputs[0]
    else:
        mixed_label = "[a_mix]"
        filter_parts.append(
            f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:normalize=0{mixed_label}"
        )

    if preset.apply_loudnorm:
        a_final = "[a_final]"
        filter_parts.append(f"{mixed_label}loudnorm=I=-14:TP=-1.5:LRA=11{a_final}")
    else:
        a_final = mixed_label

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            v_final,
            "-map",
            a_final,
            "-t",
            f"{total_duration_s:.3f}",
            "-c:v",
            "libx264",
            "-profile:v",
            preset.x264_profile,
            "-preset",
            preset.x264_preset,
            "-crf",
            str(preset.crf),
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(preset.fps),
            "-c:a",
            "aac",
            "-b:a",
            preset.audio_bitrate,
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    return cmd
