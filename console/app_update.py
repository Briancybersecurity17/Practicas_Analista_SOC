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
  bloqueado     — detrás, pero con cambios locales en archivos versionados.
                  Trae `changed` (hasta 10 rutas) y `changed_more`. `apply`
                  solo actúa con `discard_local=True`: los cambios no se
                  borran, se guardan aparte con `git stash` (recuperables).

Una excepción de git nunca se propaga: cae en `no_aplica`.
"""
import os
import subprocess
import sys
from pathlib import Path

import yaml

# i18n_msg vive en engine/ (spec i18n Fase 3): console/ no lo tenía.
_ENGINE = str(Path(__file__).resolve().parent.parent / "engine")
if _ENGINE not in sys.path:
    sys.path.insert(0, _ENGINE)

import i18n_msg  # noqa: E402  (tr() de los mensajes, spec i18n Fase 3)

NOVEDADES = "novedades.yaml"

# Texto para el usuario (sin jerga, sin nombres de casos).
WHY_BLOQUEADO = (
    "Cambiaste archivos de la app. Si actualizás, se reemplazan por la "
    "versión oficial, pero tus cambios quedan guardados aparte: no se "
    "pierden. Tu progreso no se toca."
)
MAX_CHANGED = 10                 # rutas que `status` lista; el resto se cuenta
WHY_STASH = ("No se pudieron guardar tus cambios antes de actualizar. "
             "No se tocó nada.")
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


def _git(repo, args, timeout, capture=True, input_text=None):
    """Corre git en `repo`. Devuelve (returncode, stdout). Lanza lo que lance
    subprocess (TimeoutExpired, OSError): el que llama decide qué estado es.

    Con capture=False la salida va a DEVNULL: así, si vence el timeout, no
    queda esperando una tubería que un proceso hijo de git (ssh, un helper)
    siga teniendo abierta.

    `input_text` se manda por stdin (la lista de rutas de un stash: evita el
    tope de largo de la línea de comandos en Windows)."""
    kwargs = dict(cwd=str(repo), env=_env(), timeout=timeout,
                  stdin=subprocess.DEVNULL)       # nada que pueda esperar tecla
    if input_text is not None:
        kwargs.pop("stdin")
        kwargs.update(input=input_text, text=True, encoding="utf-8")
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


NOVEDADES_EN = "novedades.en.yaml"


def _con_ingles(entries, texto_en):
    """En inglés, las notas de cada versión traducida reemplazan a las de
    castellano; la versión que no está traducida queda en castellano. Las
    versiones (y el orden) siempre salen del castellano."""
    if i18n_msg.get_lang() != "en" or not texto_en:
        return entries
    en = {e["version"]: e["notas"] for e in _parse_novedades(texto_en)}
    return [dict(e, notas=en.get(e["version"]) or e["notas"]) for e in entries]


_WHY_KEYS = {"no_aplica": "srv.app.update.no.aplica",
             "sin_conexion": "srv.app.update.sin.conexion",
             "bloqueado": "srv.app.update.bloqueado"}


def localizar(st):
    """Pasa un estado ya calculado al idioma del pedido actual: el chequeo
    corre en otro hilo y su resultado se reusa. Quita el texto crudo."""
    crudo = st.pop("_novedades", None)
    if crudo:
        entries = _con_ingles(_parse_novedades(crudo[0]), crudo[1])
        st["notes"] = [e for e in entries
                       if e["version"] > (st.get("version") or 0)]
    key = _WHY_KEYS.get(st.get("state"))
    if key and st.get("why"):
        actual = i18n_msg.tr(key)
        with i18n_msg.otro_idioma():
            otro = i18n_msg.tr(key)
        if st["why"] == otro:
            st["why"] = actual
    return st


def _local_entries(repo):
    try:
        text = (Path(repo) / NOVEDADES).read_text(encoding="utf-8")
    except Exception:
        return []
    try:
        text_en = (Path(repo) / NOVEDADES_EN).read_text(encoding="utf-8")
    except Exception:
        text_en = ""
    return _con_ingles(_parse_novedades(text), text_en)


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

def _result(state, version, remote_version=None, notes=None, why=None,
            changed=None, changed_more=0):
    return {"state": state, "version": version,
            "remote_version": remote_version,
            "notes": notes or [], "why": why,
            "changed": changed or [], "changed_more": changed_more}


def _changed_files(repo):
    """Rutas (con `/`) de TODOS los archivos versionados con cambios, en el
    orden de git. Sin detección de renombres: un renombre lista las dos."""
    rc, out = _git(repo, ["diff", "--name-only", "-z", "--no-renames", "HEAD"],
                   10)
    if rc != 0:
        return []
    return [p for p in out.split("\0") if p]


def _upstream_adds_over_untracked(repo):
    """Archivos que el upstream agrega y que en disco ya existen sin
    versionar (y sin estar ignorados): `merge --ff-only` los rechazaría."""
    rc, out = _git(repo, ["diff", "--name-only", "-z", "--diff-filter=A",
                          "HEAD", "@{u}"], 10)
    if rc != 0:
        return []
    added = [p for p in out.split("\0") if p and (Path(repo) / p).exists()]
    if not added:
        return []
    rc, out = _git(repo, ["ls-files", "--others", "--exclude-standard", "-z",
                          "--"] + added, 10)
    return [p for p in out.split("\0") if p] if rc == 0 else []


def status(repo, fetch=True, timeout=8.0):
    """Ver el docstring del módulo para los estados. Nunca lanza."""
    repo = Path(repo)
    version = local_version(repo)
    try:
        # `@{u}` falla en: carpeta que no es repo, HEAD separado y rama sin
        # upstream; las tres son no_aplica (una sola llamada a git).
        rc, _ = _git(repo, ["rev-parse", "--abbrev-ref", "@{u}"], 10)
        if rc != 0:
            return _result("no_aplica", version, why=i18n_msg.tr("srv.app.update.no.aplica"))

        if fetch:
            try:
                rc, _ = _git(repo, ["fetch", "--quiet"], timeout,
                             capture=False)
            except subprocess.TimeoutExpired:
                return _result("sin_conexion", version, why=i18n_msg.tr("srv.app.update.sin.conexion"))
            if rc != 0:
                return _result("sin_conexion", version, why=i18n_msg.tr("srv.app.update.sin.conexion"))

        rc, out = _git(repo, ["rev-list", "--left-right", "--count",
                              "HEAD...@{u}"], 10)
        if rc != 0:
            return _result("no_aplica", version, why=i18n_msg.tr("srv.app.update.no.aplica"))
        ahead, behind = (int(x) for x in out.split())
        if ahead > 0:                                 # adelantado o divergido
            return _result("no_aplica", version, why=i18n_msg.tr("srv.app.update.no.aplica"))
        if behind == 0:
            return _result("al_dia", version)

        # detrás: las notas nuevas vienen del upstream
        remote, crudo = [], None
        rc, text = _git(repo, ["show", "@{u}:" + NOVEDADES], 10)
        if rc == 0:
            rc_en, text_en = _git(repo, ["show", "@{u}:" + NOVEDADES_EN], 10)
            crudo = [text, text_en if rc_en == 0 else ""]
            remote = _con_ingles(_parse_novedades(crudo[0]), crudo[1])
        remote_version = remote[-1]["version"] if remote else None
        notes = [e for e in remote if e["version"] > version]

        # cambios locales en archivos versionados (los sin trackear no cuentan)
        rc, out = _git(repo, ["status", "--porcelain", "--untracked-files=no"],
                       10)
        if rc != 0:
            return _result("no_aplica", version, why=i18n_msg.tr("srv.app.update.no.aplica"))
        if out.strip():
            files = _changed_files(repo)
            st = _result("bloqueado", version, remote_version, notes,
                         i18n_msg.tr("srv.app.update.bloqueado"),
                         files[:MAX_CHANGED],
                         max(0, len(files) - MAX_CHANGED))
        else:
            st = _result("disponible", version, remote_version, notes)
        if crudo:
            st["_novedades"] = crudo
        return st
    except Exception:
        return _result("no_aplica", version, why=i18n_msg.tr("srv.app.update.no.aplica"))


# ---------------------------------------------------------------------------
# aplicar
# ---------------------------------------------------------------------------

def _stash_local(repo, paths, version, remote_version, timeout):
    """Guarda aparte (`git stash`, recuperable) las rutas dadas. True si salió
    bien. La identidad va solo en este comando: un Termux recién instalado no
    tiene user.name y el stash lo exige; no se escribe ninguna config."""
    msg = (f"soc-app: cambios locales antes de actualizar "
           f"{version}→{remote_version if remote_version else '?'}")
    try:
        rc, _ = _git(repo, ["-c", "user.name=soc-app",
                            "-c", "user.email=soc-app@localhost",
                            "stash", "push", "--include-untracked", "-m", msg,
                            "--pathspec-from-file=-", "--pathspec-file-nul"],
                     timeout, capture=False,
                     input_text="\0".join(paths) + "\0")
    except Exception:
        return False
    return rc == 0


def apply(repo, timeout=30.0, discard_local=False):
    """Avanza la copia local al upstream (solo avance rápido). Idempotente:
    si ya está al día devuelve ok sin tocar nada. Nunca lanza.

    `bloqueado` solo se actualiza con `discard_local is True` (exactamente el
    bool): los cambios locales a archivos versionados se guardan antes con
    `git stash`. Los archivos sin versionar que el upstream agrega con la
    misma ruta también se guardan (si no, el merge falla), en `disponible` y
    en `bloqueado`; el resto de lo sin versionar y `progress/` no se tocan."""
    repo = Path(repo)
    st = status(repo, fetch=False)
    state = st["state"]
    extra = {"changed": st["changed"], "changed_more": st["changed_more"]}
    if state == "al_dia":
        return {"ok": True, "state": "al_dia", "version": st["version"],
                "error": None, **extra}
    forced = state == "bloqueado" and discard_local is True
    if state != "disponible" and not forced:
        # st["why"] ya viene traducido por status(); el fallback es nuestro.
        motivo = st["why"] or i18n_msg.tr("srv.app.update.no.aplica")
        return {"ok": False, "state": state, "version": st["version"],
                "error": motivo, **extra}
    try:
        paths = (_changed_files(repo) if forced else [])
        paths += [p for p in _upstream_adds_over_untracked(repo)
                  if p not in paths]
    except Exception:
        paths = None
    if paths is None:
        return {"ok": False, "state": state, "version": st["version"],
                "error": i18n_msg.tr("srv.app.update.stash"), **extra}
    if paths and not _stash_local(repo, paths, st["version"],
                                  st["remote_version"], timeout):
        return {"ok": False, "state": state, "version": st["version"],
                "error": i18n_msg.tr("srv.app.update.stash"), **extra}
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
                "error": None if done
                else i18n_msg.tr("srv.app.update.timeout.retry"),
                "changed": after["changed"],
                "changed_more": after["changed_more"]}
    except Exception:
        return {"ok": False, "state": "no_aplica", "version": st["version"],
                "error": i18n_msg.tr("srv.app.update.git.failed"), **extra}
    after = status(repo, fetch=False)
    tail = {"changed": after["changed"], "changed_more": after["changed_more"]}
    if rc != 0:
        return {"ok": False, "state": after["state"],
                "version": after["version"],
                "error": i18n_msg.tr("srv.app.update.apply.failed"), **tail}
    return {"ok": True, "state": after["state"], "version": after["version"],
            "error": None, **tail}
