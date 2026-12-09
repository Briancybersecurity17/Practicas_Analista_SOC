"""
Credenciales locales de los proveedores de IA del profesor (v2.6 — ver
docs/superpowers/specs/2026-10-14-profesor-ia-opencode-rag-design.md §11.2).

Mismo patrón que `current_scenario.py`: un archivo chico en
`progress/<usuario>/`, gitignored (ver .gitignore), que NUNCA se versiona.
La diferencia de fondo es que esto es un secreto, no un puntero público —
por eso `status()` es la única forma en que una API key sale de este
módulo hacia el frontend, y nunca devuelve el valor completo.
"""
import json
import os
from pathlib import Path

FILE_NAME = "ai-credentials.json"
# `anthropic` entra con el sub-proyecto A (spec 2026-12-08-proveedor-
# anthropic-por-area-design.md): mismo tratamiento de guardado/enmascara-
# que los otros tres, aunque su uso dependa de una preferencia explícita
# por área (nunca entra al orden automático).
PROVIDERS = ("groq", "gemini", "openrouter", "anthropic")


def _path(progress_dir: Path) -> Path:
    return progress_dir / FILE_NAME


def read_all(progress_dir: Path) -> dict:
    path = _path(progress_dir)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_key(progress_dir: Path, provider: str, key: str) -> None:
    """
    Escritura atómica (tmp + os.replace, nunca un write_text a medio
    truncar) con permisos 0o600/0o700. En Windows `os.chmod` solo puede
    alternar el flag de solo-lectura -- no reemplaza una ACL real -- pero
    no falla, así que no hace daño dejarlo puesto para cuando esto corra
    en Linux/Mac. La protección real en este proyecto sigue siendo la
    misma de siempre: el archivo nunca se versiona (.gitignore) y nunca
    sale completo por HTTP (`status()`/`mask()`).
    """
    if provider not in PROVIDERS:
        raise ValueError(f"Proveedor desconocido: {provider!r}")
    data = read_all(progress_dir)
    key = key.strip()
    if key:
        data[provider] = key
    else:
        data.pop(provider, None)

    progress_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(progress_dir, 0o700)

    path = _path(progress_dir)
    tmp_path = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(str(tmp_path), str(path))
    os.chmod(path, 0o600)


def get_key(progress_dir: Path, provider: str) -> str | None:
    """Para uso interno del motor del profesor (engine/teacher.py, cuando
    exista) — nunca para exponer por HTTP."""
    return read_all(progress_dir).get(provider) or None


def mask(key: str) -> str:
    if len(key) <= 8:
        return "•" * len(key)
    return f"{key[:4]}…{key[-4:]}"


def status(progress_dir: Path) -> dict:
    data = read_all(progress_dir)
    out = {}
    for provider in PROVIDERS:
        key = data.get(provider)
        out[provider] = {"configured": bool(key),
                          "preview": mask(key) if key else None}
    return out
