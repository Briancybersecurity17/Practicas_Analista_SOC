"""
Semilla del onboarding del profesor (docs/superpowers/specs/
2026-10-14-profesor-ia-opencode-rag-design.md §5/§13.1): carga, valida
y guarda `progress/<usuario>/teacher-seed.json` — las 5 preguntas que
el alumno contesta UNA sola vez antes de entrar a la consola.

La validación vive ACÁ y no en el cliente porque "obligatorio, sin
Saltar" (decisión de diseño, §5) es una garantía de integridad del
perfil: un archivo a medias (nombre vacío, meta de 4000 chars)
convertiría el prompt del profesor en prosa inventada.

FRONTERA DE AISLAMIENTO (§4): este módulo sólo toca su propio archivo
en `progress/<usuario>/` — nunca abre `answer-key.yaml`, `events.yaml`
ni `noise.yaml` de ningún escenario. El seed es dato del alumno, no
del caso.
"""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

SEED_FILE = "teacher-seed.json"

# Las 5 preguntas del onboarding (§5), en el orden en que se muestran.
SEED_KEYS = ("name", "soc_experience", "siem_stack", "insecurity", "goal")

EXPERIENCIAS = ("no", "algo", "si")
STACKS = ("kql", "spl", "ambos", "ninguno")

# Sólo los campos de texto libre: los de opción se validan por
# pertenencia a su lista cerrada.
MAX_LENS = {"name": 60, "insecurity": 240, "goal": 240}


def load(progress_dir) -> dict | None:
    """El seed guardado, o None si todavía no existe (primer arranque)
    o si el archivo quedó ilegible — en cuyo caso el onboarding vuelve a
    ofrecerse y al completarlo se reescribe entero."""
    path = Path(progress_dir) / SEED_FILE
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def validate(answers) -> str | None:
    """None si las respuestas están completas y en rango; si no, un
    mensaje de error para el alumno. Ninguna respuesta se considera
    opcional (§5: sin botón "Saltar")."""
    if not isinstance(answers, dict):
        return "Las respuestas del onboarding tienen que ser un objeto."
    for key in SEED_KEYS:
        if key not in answers:
            return f"Falta la respuesta obligatoria: {key}."
        if not isinstance(answers[key], str):
            return f"La respuesta {key} tiene que ser texto."

    if not answers["name"].strip():
        return "El nombre es obligatorio."
    if len(answers["name"]) > MAX_LENS["name"]:
        return (f"El nombre es demasiado largo (máximo "
                f"{MAX_LENS['name']} caracteres).")

    for key in ("insecurity", "goal"):
        if not answers[key].strip():
            return f"La respuesta {key} es obligatoria."
        if len(answers[key]) > MAX_LENS[key]:
            return (f"La respuesta {key} es demasiado larga (máximo "
                    f"{MAX_LENS[key]} caracteres).")

    if answers["soc_experience"] not in EXPERIENCIAS:
        return ("Experiencia en SOC inválida: tiene que ser "
                f"una de {', '.join(EXPERIENCIAS)}.")
    if answers["siem_stack"] not in STACKS:
        return f"Stack de SIEM inválido: tiene que ser uno de {', '.join(STACKS)}."
    return None


def save(progress_dir, answers) -> str | None:
    """Valida y escribe atómico el seed completo. Si algo falla, NO
    crea ningún archivo (nunca queda una semilla a medias). Devuelve
    None si guardó."""
    err = validate(answers)
    if err is not None:
        return err
    # Normalizado: los textos se guardan sin espacios sobrantes.
    data = {k: (answers[k].strip() if k in MAX_LENS else answers[k])
            for k in SEED_KEYS}
    path = Path(progress_dir) / SEED_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False),
                        encoding="utf-8")
    os.replace(str(tmp_path), str(path))
    return None
