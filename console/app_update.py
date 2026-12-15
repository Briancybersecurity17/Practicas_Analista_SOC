"""
Actualizar desde la app: ¿hay una versión nueva en GitHub? ¿se puede bajar?

Módulo sin estado. Habla con git por `subprocess` (nunca pide credenciales,
con timeout en todo) y lee `novedades.yaml`, el archivo versionado con las
notas de parche. La decisión de actualizar es del usuario: este módulo solo
informa (`status`) y, cuando se lo piden (`apply`), avanza la copia local con
`git merge --ff-only` — nunca otra cosa, nunca toca `progress/`.

Estados de `status()`:
  al_dia        — la copia local ya tiene todo lo del upstream.
  disponible    — detrás del upstream, avance rápido posible, archivos
                  versionados sin cambios locales. Incluye las notas nuevas.
  sin_conexion  — `git fetch` falló o venció el timeout.
  no_aplica     — sin git, sin upstream, HEAD separado, adelantado o
                  divergido (la copia de desarrollo cae acá: silencio).
  bloqueado     — detrás, pero con cambios locales en archivos versionados:
                  no se toca nada y se explica por qué.

Una excepción de git nunca se propaga: cae en `no_aplica`.
"""
import os
import subprocess
from pathlib import Path

import yaml

NOVEDADES = "novedades.yaml"

# Texto para el usuario (sin jerga, sin nombres de casos).
WHY_BLOQUEADO = (
    "Hay una actualización, pero esta copia tiene cambios propios en "
    "archivos de la app y no se puede actualizar sola sin pisarlos. "
    "No se tocó nada."
)
WHY_NO_APLICA = "Esta copia no se actualiza desde la app."
WHY_SIN_CONEXION = "No se pudo comprobar si hay actualizaciones."


def _env():
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"      # nunca pide usuario ni clave
    env["GCM_INTERACTIVE"] = "never"
    env["GIT_OPTIONAL_LOCKS"] = "0"       # `git status` no reescribe el índice
    # Un remoto ssh nunca pregunta por clave ni por la huella del host: falla.
    # Si el usuario ya fijó su GIT_SSH_COMMAND, se respeta.
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    return env


def _git(repo, args, timeout, capture=True):
    """Corre git en `repo`. Devuelve (returncode, stdout). Lanza lo que lance
    subprocess (TimeoutExpired, OSError): el que llama decide qué estado es.

    Con capture=False la salida va a DEVNULL: así, si vence el timeout, no
    queda esperando una tubería que un proceso hijo de git (ssh, un helper)
    siga teniendo abierta."""
    kwargs = dict(cwd=str(repo), env=_env(), timeout=timeout,
                  stdin=subprocess.DEVNULL)       # nada que pueda esperar tecla
    if capture:
        kwargs.update(capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
    else:
        kwargs.update(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    r = subprocess.run(["git"] + list(args), **kwargs)
    return r.returncode, (r.stdout if capture else "")


# ---------------------------------------------------------------------------
# novedades.yaml
# ---------------------------------------------------------------------------

def _parse_novedades(text):
    """Texto YAML -> lista de entradas válidas, de más vieja a más nueva.
    Lo roto se ignora: nunca lanza."""
    try:
        data = yaml.safe_load(text) if text else None
        raw = data.get("entradas") if isinstance(data, dict) else None
        if not isinstance(raw, list):
            return []
        out = []
        for e in raw:
            if not isinstance(e, dict):
                continue
            v = e.get("version")
            if not isinstance(v, int) or isinstance(v, bool):
                continue
            notas = e.get("notas")
            notas = [n.strip() for n in notas if isinstance(n, str)
                     and n.strip()] if isinstance(notas, list) else []
            fecha = e.get("fecha")
            out.append({"version": v,
                        "fecha": "" if fecha is None else str(fecha),
                        "notas": notas})
        out.sort(key=lambda x: x["version"])
        return out
    except Exception:
        return []


def _local_entries(repo):
    try:
        text = (Path(repo) / NOVEDADES).read_text(encoding="utf-8")
    except Exception:
        return []
    return _parse_novedades(text)


def local_version(repo):
    """Mayor `version` de novedades.yaml local; 0 si falta o está roto."""
    entries = _local_entries(repo)
    return entries[-1]["version"] if entries else 0


def notes_since(repo, seen):
    """Entradas locales con version > seen, de más vieja a más nueva."""
    return [e for e in _local_entries(repo) if e["version"] > seen]


# ---------------------------------------------------------------------------
# estado
# ---------------------------------------------------------------------------

def _result(state, version, remote_version=None, notes=None, why=None):
    return {"state": state, "version": version,
            "remote_version": remote_version,
            "notes": notes or [], "why": why}


def status(repo, fetch=True, timeout=8.0):
    """Ver el docstring del módulo para los estados. Nunca lanza."""
    repo = Path(repo)
    version = local_version(repo)
    try:
        # `@{u}` falla en: carpeta que no es repo, HEAD separado y rama sin
        # upstream; las tres son no_aplica (una sola llamada a git).
        rc, _ = _git(repo, ["rev-parse", "--abbrev-ref", "@{u}"], 10)
        if rc != 0:
            return _result("no_aplica", version, why=WHY_NO_APLICA)

        if fetch:
            try:
                rc, _ = _git(repo, ["fetch", "--quiet"], timeout,
                             capture=False)
            except subprocess.TimeoutExpired:
                return _result("sin_conexion", version, why=WHY_SIN_CONEXION)
            if rc != 0:
                return _result("sin_conexion", version, why=WHY_SIN_CONEXION)

        rc, out = _git(repo, ["rev-list", "--left-right", "--count",
                              "HEAD...@{u}"], 10)
        if rc != 0:
            return _result("no_aplica", version, why=WHY_NO_APLICA)
        ahead, behind = (int(x) for x in out.split())
        if ahead > 0:                                 # adelantado o divergido
            return _result("no_aplica", version, why=WHY_NO_APLICA)
        if behind == 0:
            return _result("al_dia", version)

        # detrás: las notas nuevas vienen del upstream
        remote = []
        rc, text = _git(repo, ["show", "@{u}:" + NOVEDADES], 10)
        if rc == 0:
            remote = _parse_novedades(text)
        remote_version = remote[-1]["version"] if remote else None
        notes = [e for e in remote if e["version"] > version]

        # cambios locales en archivos versionados (los sin trackear no cuentan)
        rc, out = _git(repo, ["status", "--porcelain", "--untracked-files=no"],
                       10)
        if rc != 0:
            return _result("no_aplica", version, why=WHY_NO_APLICA)
        if out.strip():
            return _result("bloqueado", version, remote_version, notes,
                           WHY_BLOQUEADO)
        return _result("disponible", version, remote_version, notes)
    except Exception:
        return _result("no_aplica", version, why=WHY_NO_APLICA)


# ---------------------------------------------------------------------------
# aplicar
# ---------------------------------------------------------------------------

def apply(repo, timeout=30.0):
    """Avanza la copia local al upstream (solo avance rápido). Idempotente:
    si ya está al día devuelve ok sin tocar nada. Nunca lanza."""
    repo = Path(repo)
    st = status(repo, fetch=False)
    state = st["state"]
    if state == "al_dia":
        return {"ok": True, "state": "al_dia", "version": st["version"],
                "error": None}
    if state != "disponible":
        return {"ok": False, "state": state, "version": st["version"],
                "error": st["why"] or WHY_NO_APLICA}
    try:
        rc, _ = _git(repo, ["merge", "--ff-only", "@{u}"], timeout,
                     capture=False)
    except subprocess.TimeoutExpired:
        # Vencer no es fallar: git pudo haber terminado el avance justo
        # después. No se afirma nada; se mide el estado real.
        after = status(repo, fetch=False)
        done = after["state"] == "al_dia"
        return {"ok": done, "state": after["state"],
                "version": after["version"],
                "error": None if done else (
                    "La actualización tardó más de lo esperado. "
                    "Volvé a abrir la app para ver cómo quedó.")}
    except Exception:
        return {"ok": False, "state": "no_aplica", "version": st["version"],
                "error": "No se pudo ejecutar git."}
    after = status(repo, fetch=False)
    if rc != 0:
        return {"ok": False, "state": after["state"],
                "version": after["version"],
                "error": "No se pudo aplicar la actualización."}
    return {"ok": True, "state": after["state"], "version": after["version"],
            "error": None}
