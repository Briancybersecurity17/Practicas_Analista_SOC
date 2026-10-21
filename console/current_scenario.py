"""
Puntero fijo al escenario activo (spec 2026-10-20-multi-escenario-design.md
§3). Único archivo de nombre constante del que depende toda la
resolución de nombres por escenario — sin él, session_path() no sabría
qué archivo abrir antes de haberlo abierto.
"""
import json
from pathlib import Path

POINTER_NAME = "current-scenario.json"


def read(progress_dir: Path) -> str | None:
    path = progress_dir / POINTER_NAME
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("scenario")


def write(progress_dir: Path, scenario_id: str | None) -> None:
    progress_dir.mkdir(parents=True, exist_ok=True)
    path = progress_dir / POINTER_NAME
    path.write_text(json.dumps({"scenario": scenario_id}), encoding="utf-8")
