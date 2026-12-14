"""Built-in 3D .cube LUT generator for whitelisted colour grades."""

from __future__ import annotations

from pathlib import Path

from aura.modules.planner.schemas import BUILTIN_LUTS


def _clamp(v: float) -> float:
    return max(0.0, min(1.0, v))


def _transform_rgb(lut_id: str, r: float, g: float, b: float) -> tuple[float, float, float]:
    if lut_id == "teal_orange":
        # Push shadows slightly cool/teal, highlights warm/orange
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        if luma < 0.45:
            r = r * 0.92
            g = g * 1.01
            b = _clamp(b * 1.08 + 0.02)
        else:
            r = _clamp(r * 1.07 + 0.015)
            g = _clamp(g * 1.01)
            b = b * 0.92
    elif lut_id == "warm_film":
        # Subtle lifted blacks + warm midtones
        r = _clamp(0.02 + r * 0.98 + 0.03 * (1.0 - r) * r)
        g = _clamp(0.015 + g * 0.96)
        b = _clamp(0.02 + b * 0.90)
    elif lut_id == "golden_hour":
        r = _clamp(r * 1.08 + 0.02)
        g = _clamp(g * 1.02 + 0.01)
        b = _clamp(b * 0.88)
    elif lut_id == "crisp_natural":
        # Gentle S-curve contrast boost
        r = _clamp(r + 0.06 * (r - 0.5) * (1.0 - abs(r - 0.5)))
        g = _clamp(g + 0.06 * (g - 0.5) * (1.0 - abs(g - 0.5)))
        b = _clamp(b + 0.06 * (b - 0.5) * (1.0 - abs(b - 0.5)))
    return (_clamp(r), _clamp(g), _clamp(b))


def ensure_builtin_lut(lut_id: str, lut_dir: Path, size: int = 17) -> Path:
    """Create (if missing) and return the path to a built-in .cube 3D LUT file."""
    if lut_id not in BUILTIN_LUTS:
        raise ValueError(f"Unsupported lut_id '{lut_id}'. Allowed: {BUILTIN_LUTS}")
    lut_dir.mkdir(parents=True, exist_ok=True)
    lut_path = lut_dir / f"{lut_id}.cube"
    if lut_path.exists():
        return lut_path

    lines = [
        f"TITLE \"{lut_id}\"",
        f"LUT_3D_SIZE {size}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
    ]
    denom = float(size - 1)
    for b_i in range(size):
        for g_i in range(size):
            for r_i in range(size):
                tr, tg, tb = _transform_rgb(lut_id, r_i / denom, g_i / denom, b_i / denom)
                lines.append(f"{tr:.6f} {tg:.6f} {tb:.6f}")

    lut_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lut_path
