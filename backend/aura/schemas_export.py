"""Export Pydantic v2 JSON Schemas into packages/schemas/."""

from __future__ import annotations

import json
from pathlib import Path

from aura.modules.media.schemas import SceneAnalysisLLM
from aura.modules.planner.schemas import Timeline
from aura.modules.qa.schemas import QAReport
from aura.modules.references.schemas import StyleBlueprint


def export_schemas(output_dir: Path) -> list[Path]:
    """Write JSON Schema files for core contracts."""
    output_dir.mkdir(parents=True, exist_ok=True)
    models = {
        "timeline.schema.json": Timeline,
        "scene_analysis.schema.json": SceneAnalysisLLM,
        "style_blueprint.schema.json": StyleBlueprint,
        "qa_report.schema.json": QAReport,
    }
    written: list[Path] = []
    for filename, model_cls in models.items():
        target = output_dir / filename
        schema = model_cls.model_json_schema()
        target.write_text(json.dumps(schema, indent=2), encoding="utf-8")
        written.append(target)
    return written
