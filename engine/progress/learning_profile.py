"""
Perfil de aprendizaje del alumno (docs/superpowers/plans/
2026-11-05-perfil-aprendizaje.md, Task 2): señal B (temas del chat del
profesor) + estado de "ya avisé este caso" para el aviso post-cierre.

FRONTERA DE AISLAMIENTO (§4.2): este módulo lee `training/
teacher-knowledge.yaml` (público, vía teacher_rag) y escribe/lee
metadatos propios en `progress/<usuario>/` -- nunca abre
`answer-key.yaml`, `events.yaml` ni `noise.yaml` de ningún escenario.
"""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

import teacher_rag  # noqa: E402


def tag_question(question: str, knowledge: list[dict] | None = None) -> str | None:
    """Categoría del documento mejor rankeado del RAG del profesor, o
    None si la pregunta no matcheó nada (no es un error, pasa con
    preguntas genéricas como "hola")."""
    if knowledge is None:
        knowledge = teacher_rag.load_knowledge()
    docs = teacher_rag.retrieve(question, knowledge, top_k=1)
    if not docs:
        return None
    return docs[0]["category"]


def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(json.dumps(data), encoding="utf-8")
    os.replace(str(tmp_path), str(path))


def load_topics(progress_dir: Path) -> dict:
    path = progress_dir / "chat-topics.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def record_topic(progress_dir: Path, category: str) -> None:
    topics = load_topics(progress_dir)
    topics[category] = topics.get(category, 0) + 1
    _atomic_write_json(progress_dir / "chat-topics.json", topics)


def _load_state(progress_dir: Path) -> dict:
    path = progress_dir / "profile-state.json"
    if not path.exists():
        return {"notified_post_close": []}
    return json.loads(path.read_text(encoding="utf-8"))


def pending_post_close(progress_dir: Path, history: dict) -> str | None:
    """El `scenario` del caso más reciente de `history["cases"]" que
    todavía no se le avisó al alumno, o None si no hay ninguno (incluye
    el caso de cero casos cerrados)."""
    cases = history.get("cases", [])
    if not cases:
        return None
    notified = set(_load_state(progress_dir).get("notified_post_close", []))
    for case in reversed(cases):
        scenario = case.get("scenario")
        if scenario not in notified:
            return scenario
    return None


def excluded_scenarios(progress_dir: Path) -> set:
    """IDs de escenario que NO cuentan para la Señal A -- evaluaciones
    que ya existían antes de que este módulo se conectara a la consola
    (hallazgo de la revisión final del plan: progress/brian/
    evaluacion-SC-001.md es real y anterior a esta feature)."""
    return set(_load_state(progress_dir).get("excluded_from_profile", []))


def mark_notified(progress_dir: Path, scenario_id: str) -> None:
    state = _load_state(progress_dir)
    notified = state.setdefault("notified_post_close", [])
    if scenario_id not in notified:
        notified.append(scenario_id)
    _atomic_write_json(progress_dir / "profile-state.json", state)
