"""AuraCreate M0 CLI entry point (`python -m aura.cli make ...`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from aura.core.cache import LocalCache
from aura.core.config import get_settings
from aura.modules.media.ingest import ingest_asset, ingest_directory
from aura.modules.planner.planner import plan_timeline
from aura.modules.qa.checker import run_qa_checks
from aura.modules.references.extractor import extract_style_blueprint
from aura.modules.render.presets import PresetName
from aura.modules.render.renderer import render_timeline
from aura.providers.llm.base import CostTracker, ProviderConfigurationError
from aura.providers.llm.gemini import GeminiProvider
from aura.schemas_export import export_schemas

app = typer.Typer(name="aura", help="AuraCreate M0 Quality-Proof CLI")
console = Console()


@app.command("export-schemas")
def cmd_export_schemas(
    out_dir: Path = typer.Option(Path("packages/schemas"), "--out-dir", help="Target schema output directory."),
) -> None:
    """Export Pydantic v2 JSON schemas to packages/schemas."""
    written = export_schemas(out_dir)
    for p in written:
        console.print(f"[green]Exported[/green] {p}")


@app.command("make")
def cmd_make(
    media: Path = typer.Option(..., "--media", exists=True, file_okay=False, help="Folder of clips and photos."),
    prompt: str = typer.Option(..., "--prompt", help="Plain-language description of the reel."),
    ref: Optional[Path] = typer.Option(None, "--ref", exists=True, dir_okay=False, help="Optional reference reel MP4."),
    music: Optional[Path] = typer.Option(None, "--music", exists=True, dir_okay=False, help="Optional music file."),
    out: Path = typer.Option(Path("output/reel.mp4"), "--out", help="Output MP4 path."),
    preset: PresetName = typer.Option("final", "--preset", help="Render preset: preview or final."),
) -> None:
    """Build a beat-synced 9:16 reel from raw media, optional reference, and music."""
    settings = get_settings()
    cache = LocalCache(settings.cache_dir)
    tracker = CostTracker()

    try:
        llm = GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            embed_model=settings.gemini_embed_model,
            cost_tracker=tracker,
        )
    except ProviderConfigurationError as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {exc}")
        raise typer.Exit(code=2)

    console.print("[cyan]1/6[/cyan] Ingesting and analysing media assets...")
    assets = ingest_directory(media, cache, llm, settings)
    if not assets:
        console.print(f"[bold red]No supported video/photo files found in {media}[/bold red]")
        raise typer.Exit(code=1)

    music_asset = None
    beat_times: list[float] = []
    if music is not None:
        console.print(f"[cyan]2/6[/cyan] Analysing music beats ({music.name})...")
        music_asset = ingest_asset(music, cache, llm, settings)
        if music_asset.audio:
            beat_times = music_asset.audio.beat_times
            console.print(
                f"     BPM={music_asset.audio.bpm:.1f}, beats={len(beat_times)}, "
                f"duration={music_asset.audio.duration:.2f}s"
            )
    else:
        console.print("[cyan]2/6[/cyan] No music file provided; skipping beat extraction.")

    blueprint = None
    if ref is not None:
        console.print(f"[cyan]3/6[/cyan] Extracting Style Blueprint from {ref.name}...")
        blueprint = extract_style_blueprint(ref, cache, settings)
        console.print(
            f"     avg_shot={blueprint.pacing.avg_shot_s:.2f}s, hook={blueprint.pacing.hook_s:.2f}s, "
            f"bpm={blueprint.audio.bpm:.1f}, lut={blueprint.color.lut_id}"
        )
    else:
        console.print("[cyan]3/6[/cyan] No reference video provided; using prompt-driven pacing.")

    console.print("[cyan]4/6[/cyan] Planning and validating Timeline JSON...")
    timeline = plan_timeline(
        prompt,
        assets,
        llm,
        music_asset=music_asset,
        blueprint=blueprint,
    )

    out.parent.mkdir(parents=True, exist_ok=True)
    timeline_path = out.with_suffix(".timeline.json")
    timeline_path.write_text(timeline.model_dump_json(indent=2), encoding="utf-8")

    assets_by_id = {a.asset_id: a for a in assets}
    if music_asset is not None:
        assets_by_id[music_asset.asset_id] = music_asset

    console.print(f"[cyan]5/6[/cyan] Rendering {len(timeline.clips)} clips with FFmpeg ({preset})...")
    render_timeline(timeline, assets_by_id, out, cache, settings, preset_name=preset)

    console.print("[cyan]6/6[/cyan] Running automated QA checks...")
    qa_report = run_qa_checks(out, timeline, settings, preset_name=preset, beat_times=beat_times)
    if not qa_report.passed:
        console.print("[yellow]QA failed on first render; retrying once with preview/safe fallback...[/yellow]")
        render_timeline(timeline, assets_by_id, out, cache, settings, preset_name=preset)
        qa_report = run_qa_checks(out, timeline, settings, preset_name=preset, beat_times=beat_times)

    qa_path = out.with_suffix(".qa.json")
    qa_path.write_text(qa_report.model_dump_json(indent=2), encoding="utf-8")

    cost_summary = tracker.summary()
    table = Table(title="AuraCreate M0 Run Summary")
    table.add_column("Metric", style="bold")
    table.add_column("Value")
    table.add_row("Output MP4", str(out.resolve()))
    table.add_row("Timeline JSON", str(timeline_path.resolve()))
    table.add_row("QA Report", f"{qa_path.resolve()} (passed={qa_report.passed})")
    table.add_row("Duration / Specs", f"{qa_report.duration_s:.2f}s | {qa_report.width}x{qa_report.height} @ {qa_report.fps}fps")
    table.add_row("Cut-on-beat ratio", str(qa_report.cut_on_beat_ratio))
    table.add_row("AI Calls / Tokens", f"{cost_summary['calls']} calls | {cost_summary['total_tokens']} tokens")
    table.add_row("Total AI Cost (USD)", f"${cost_summary['total_cost_usd']:.6f}")
    console.print(table)
    console.print(json.dumps({"qa_passed": qa_report.passed, "cost": cost_summary}, indent=2))

    if not qa_report.passed:
        raise typer.Exit(code=3)


if __name__ == "__main__":
    app()
