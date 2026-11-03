import json
from pathlib import Path
from typing import Any
from music_analyzer.infra.storage import atomic_text_writer


def write_report(report: dict[str, Any], path: Path) -> None:
    with atomic_text_writer(path) as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
