"""ASS subtitle file generator for Timeline TextOverlay entries."""

from __future__ import annotations

import textwrap
from pathlib import Path

from aura.modules.planner.schemas import BUILTIN_TEXT_STYLES, TextOverlay

_POSITION_MAP = {
    "top": (8, 180),
    "center": (5, 0),
    "bottom": (2, 260),
}


def _format_ass_time(seconds: float) -> str:
    total_cs = max(0, int(round(seconds * 100)))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    cleaned = text.replace("\\", "").replace("{", "(").replace("}", ")")
    wrapped = textwrap.wrap(cleaned, width=26) or [cleaned]
    return r"\N".join(wrapped)


def write_ass_subtitles(
    overlays: list[TextOverlay],
    out_path: Path,
    *,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Generate a deterministic ASS subtitle file honoring safe zones and built-in styles."""
    scale_factor = width / 1080.0
    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
    ]

    for style_id, cfg in BUILTIN_TEXT_STYLES.items():
        fs = max(18, int(round(int(cfg["fontsize"]) * scale_factor)))
        margin_lr = max(40, int(round(90 * scale_factor)))
        header.append(
            f"Style: {style_id},{cfg['font']},{fs},{cfg['primary_colour']},&H00FFFFFF,"
            f"{cfg['outline_colour']},&H00000000,{cfg['bold']},0,0,0,100,100,0,0,1,"
            f"{cfg['outline']},{cfg['shadow']},2,{margin_lr},{margin_lr},220,1"
        )

    header.extend(
        [
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    events: list[str] = []
    for ov in overlays:
        if ov.style_id not in BUILTIN_TEXT_STYLES:
            raise ValueError(f"Unknown text style_id: {ov.style_id}")
        align, base_margin_v = _POSITION_MAP[ov.position]
        margin_v = int(round(base_margin_v * (height / 1920.0)))
        start_s = _format_ass_time(ov.start)
        end_s = _format_ass_time(ov.end)
        escaped = _escape_ass_text(ov.text)
        events.append(
            f"Dialogue: 0,{start_s},{end_s},{ov.style_id},,0,0,{margin_v},,{{\\an{align}}}{escaped}"
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(header + events) + "\n", encoding="utf-8")
    return out_path
