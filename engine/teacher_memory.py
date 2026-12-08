"""Memoria persistente del profesor ENTRE sesiones (progress/).

El chat del profesor vivía sólo en `session["teacher_chat"]` — la
sesión del caso activo —, así que al cerrar el caso (o reiniciar el
server) el profesor olvidaba todo lo conversado. Esta memoria vive en
`progress/<perfil>/teacher-memory.json`, junto a teacher-seed.json y
profile-state.json, y es de donde sale el `history` que viaja al LLM.

La sesión del caso sigue guardando su propio chat: la UI y el
contrato de /api/state no cambian. La memoria es adicional, global y
es la que sostiene el contexto entre casos.

Formato: {"turns": [{question, answer, ts, ...}, ...]} — los últimos
`KEEP` turnos, en orden cronológico.
"""
import json
from pathlib import Path

FILENAME = "teacher-memory.json"
KEEP = 40  # turnos retenidos; al LLM viajan sólo los últimos 6


def path(progress_dir):
    return Path(progress_dir) / FILENAME


def load(progress_dir):
    """La memoria, o vacío. Un archivo corrupto no rompe el chat: se
    trata como si no hubiera memoria (mejor perder historia que el
    endpoint)."""
    p = path(progress_dir)
    if not p.exists():
        return {"turns": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"turns": []}
    turns = data.get("turns") if isinstance(data, dict) else None
    if not isinstance(turns, list):
        return {"turns": []}
    return {"turns": turns}


def append(progress_dir, turn, keep=KEEP):
    """Agrega un turno y recorta a los últimos `keep`. Devuelve la
    memoria ya guardada."""
    data = load(progress_dir)
    data["turns"].append(turn)
    data["turns"] = data["turns"][-keep:]
    p = path(progress_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                 encoding="utf-8")
    return data


def turns(progress_dir, n):
    """Los últimos `n` turnos para mandarlos al LLM (0/None = ninguno)."""
    if not n:
        return []
    return load(progress_dir)["turns"][-n:]
