"""
Exportar / importar el progreso del alumno como un .zip validado
(versión móvil: llevar lo avanzado en la PC al teléfono y viceversa).

Módulo PURO: recibe rutas por argumento, no importa `server.py` ni toca
`progress/<usuario>/` por su cuenta. Task 4 lo conecta a HTTP.

EL ZIP ES ENTRADA NO CONFIABLE. Un archivo que llega por "Importar" puede
haber sido armado a mano por cualquiera, así que `inspect_bundle` y
`apply_bundle` pasan por UNA sola validación que corre entera, en memoria,
antes de escribir un solo byte (un rechazo deja `progress_dir` idéntico):

  1. es un zip legible y no repite nombres (ni en mayúsculas/minúsculas:
     Windows los fusionaría);
  2. trae `manifest.json` y su `format_version` no es de una versión
     MÁS NUEVA de la app (si lo es: "actualizá la app");
  3. no pasa de MAX_FILES entradas;
  4. por entrada: nombre sin `/`, `\\`, `..`, `:` ni caracteres fuera de
     [A-Za-z0-9._-]; matchea ALLOWED; no está en NEVER; no es directorio
     ni symlink; los bytes LEÍDOS (con tope, no el `file_size` que declara
     la cabecera, que puede mentir) no pasan de MAX_FILE_BYTES;
  5. el total no pasa de MAX_TOTAL_BYTES (se corta apenas se excede, no
     después de inflar todo: defensa contra zip bomb);
  6. cada `.json` parsea (sin NaN/Infinity, que Python acepta y JSON no) y
     tiene la forma de raíz que la app espera: un objeto, salvo
     teacher-suspicious.json, que es una lista; cada `.md` decodifica
     como UTF-8.

`ai-credentials.json` (API keys) NUNCA entra a un export ni se pisa en un
import: está en NEVER y fuera de ALLOWED, así que ni el borrado previo ni
la extracción lo alcanzan. Las subcarpetas de `progress/<usuario>/` tampoco.

Importar REEMPLAZA (no mezcla): borra del directorio los archivos de
ALLOWED y deja solo los del zip. Antes guarda un backup con el progreso
actual (restaurable: es un bundle más). Si algo falla a mitad del
reemplazo, se restaura desde ese backup.

ALLOWED — los archivos que la app escribe en `progress/<usuario>/`
(cerrada con un Grep acotado a console/, engine/progress/, training/*.py y
los .py de la raíz; escritor entre paréntesis):

  training.json, training-*.json   (training/progress_track.py, bridge.py)
  session-*.json                   (console/server.py, close.py, play.py)
  informe-*.md                     (console/server.py, close.py, play.py)
  evaluacion-*.md                  (console/server.py, evaluador manual)
  evaluacion-*.json                (console/server.py)
  selfcheck-*.json                 (close.py)
  handoff-*.md                     (close.py)
  realtime-*.json                  (realtime.py)
  campaign-*.json                  (campaign.py)
  interview.json                   (console/server.py, interview.py)
  exam.json                        (console/server.py, training/exam.py)
  drill-answers.json               (drill.py)
  escalation-answers.json          (escalate.py)
  current-scenario.json            (console/current_scenario.py)
  teacher-seed.json                (engine/progress/teacher_seed.py)
  teacher-memory.json              (engine/teacher_memory.py)
  teacher-suspicious.json          (engine/teacher.py)
  profile-state.json               (engine/progress/learning_profile.py)
  chat-topics.json                 (engine/progress/learning_profile.py)
  academia.json                    (training/academy.py, training/mixed.py)

NEVER: ai-credentials.json (console/ai_credentials.py).
"""
import fnmatch
import io
import json
import os
import re
import stat
import uuid
import zipfile
import zlib
from datetime import datetime
from pathlib import Path

FORMAT_VERSION = 1

ALLOWED = (
    "training.json",
    "training-*.json",
    "session-*.json",
    "informe-*.md",
    "evaluacion-*.md",
    "evaluacion-*.json",
    "selfcheck-*.json",
    "handoff-*.md",
    "realtime-*.json",
    "campaign-*.json",
    "interview.json",
    "exam.json",
    "drill-answers.json",
    "escalation-answers.json",
    "current-scenario.json",
    "teacher-seed.json",
    "teacher-memory.json",
    "teacher-suspicious.json",
    "profile-state.json",
    "chat-topics.json",
    "academia.json",
)
NEVER = ("ai-credentials.json",)
# Los .json de ALLOWED tienen un objeto en la raíz, salvo estos, que son lista
# (engine/teacher.py:_log_suspicious). Un valor de otra forma (`NaN`, `[]`,
# `"x"`) parsea pero rompe a quien lo lee después con un 500.
_LIST_ROOT = ("teacher-suspicious.json",)

MAX_FILES = 500
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TOTAL_BYTES = 20 * 1024 * 1024

MANIFEST = "manifest.json"
_MAX_MANIFEST_BYTES = 1024 * 1024
_NAME_RE = re.compile(r"[A-Za-z0-9._-]{1,200}")
_PLATFORM_RE = re.compile(r"[A-Za-z0-9._ -]{1,40}")
_CREATED_RE = re.compile(r"[0-9TZ:+.\- ]{1,40}")
_CASE_RE = re.compile(r"session-(SC-\d{3})\.json")

# Mismos bloques y umbral que training/exam.py (BLOCKS, PASS_MODULE);
# duplicado a propósito para que este módulo siga siendo puro (sin yaml).
_EXAM_BLOCKS = ("B0", "B1", "B2", "B3", "B4", "B5", "B6")
_EXAM_PASS = 70


def _reject_constant(token):
    # json.loads acepta NaN/Infinity/-Infinity (no son JSON): se rechazan.
    raise ValueError(f"constante no válida: {token}")


class BundleError(ValueError):
    """Un bundle que no valida. El mensaje nombra la causa, nunca el
    contenido del archivo."""


# ---------------------------------------------------------------- nombres

def _show(name) -> str:
    """Un nombre de entrada, seguro para ir en un mensaje de error."""
    text = str(name)[:60]
    return "'" + "".join(c if c.isprintable() else "?" for c in text) + "'"


def _is_never(name: str) -> bool:
    return any(fnmatch.fnmatchcase(name, p) for p in NEVER)


def _is_allowed(name: str) -> bool:
    return (_NAME_RE.fullmatch(name) is not None
            and not _is_never(name)
            and any(fnmatch.fnmatchcase(name, p) for p in ALLOWED))


def _entry_name_error(name: str):
    """None si el nombre de una entrada es aceptable; si no, la causa."""
    shown = _show(name)
    if "/" in name or "\\" in name:
        return f"La entrada {shown} lleva una ruta (subcarpeta o ruta absoluta)."
    if ".." in name:
        return f"La entrada {shown} intenta salir de la carpeta ('..')."
    if ":" in name:
        return f"La entrada {shown} tiene ':' en el nombre."
    if _is_never(name):
        return f"La entrada {shown} es un secreto local y no se importa."
    if _NAME_RE.fullmatch(name) is None:
        return f"La entrada {shown} tiene caracteres no permitidos en el nombre."
    if not _is_allowed(name):
        return f"La entrada {shown} no es un archivo de progreso conocido."
    return None


# --------------------------------------------------------------- escritura

def _atomic_write(path: Path, data: bytes) -> None:
    """Temp + os.replace, en bytes (nada de write_text: en Windows
    traduciría \\n a \\r\\n y alteraría el archivo)."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


# ------------------------------------------------------------------ export

def _manifest_bytes(files, platform: str) -> bytes:
    manifest = {
        "format_version": FORMAT_VERSION,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "platform": platform,
        "files": sorted(files),
    }
    return json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")


def _local_files(progress_dir: Path):
    """[(nombre, ruta)] de los archivos de ALLOWED, sin recursión ni
    symlinks, ordenados."""
    out = []
    try:
        entries = sorted(Path(progress_dir).iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return out
    for p in entries:
        if _is_allowed(p.name) and p.is_file() and not p.is_symlink():
            out.append((p.name, p))
    return out


def _zip_bytes(files: dict, platform: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(MANIFEST, _manifest_bytes(files, platform))
        for name in sorted(files):
            zf.writestr(name, files[name])
    return buf.getvalue()


def _pack_local(progress_dir: Path, platform: str) -> bytes:
    """Empaqueta SIN validar tamaños ni JSON: es la red de seguridad del
    import, y un archivo local roto no puede impedir recuperarse."""
    files = {}
    for name, path in _local_files(progress_dir):
        try:
            files[name] = path.read_bytes()
        except OSError:
            continue
    return _zip_bytes(files, platform)


def build_bundle(progress_dir: Path, platform: str) -> tuple:
    """(nombre, bytes) del zip con el progreso de `progress_dir`.

    Estricto: lo que exporta tiene que poder importarse. Un archivo local
    demasiado grande o con JSON roto aborta con BundleError que lo nombra
    (mejor enterarse acá que en el teléfono)."""
    if not isinstance(platform, str) or not _PLATFORM_RE.fullmatch(platform):
        raise BundleError("La plataforma del respaldo no es válida.")
    files = {}
    total = 0
    for name, path in _local_files(progress_dir):
        try:
            data = path.read_bytes()
        except OSError as e:
            raise BundleError(
                f"No se pudo leer {_show(name)}: {e.strerror or type(e).__name__}.")
        if len(data) > MAX_FILE_BYTES:
            raise BundleError(
                f"{_show(name)} pesa más de {MAX_FILE_BYTES // (1024 * 1024)} MB; "
                "no se puede exportar.")
        total += len(data)
        files[name] = data
    if len(files) > MAX_FILES:
        raise BundleError(f"Hay más de {MAX_FILES} archivos de progreso.")
    if total > MAX_TOTAL_BYTES:
        raise BundleError(
            f"El progreso pesa más de {MAX_TOTAL_BYTES // (1024 * 1024)} MB.")
    data = _zip_bytes(files, platform)
    # Autoverificación: nada se exporta que no pase la misma validación
    # del import (nombra, p. ej., un .json local corrupto).
    _validate(data)
    return f"soc-progreso-{datetime.now().strftime('%Y-%m-%d')}.zip", data


# -------------------------------------------------------------- validación

def _read_capped(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """Lee la entrada con tope: `limit + 1` bytes como máximo, sin confiar
    en el `file_size` de la cabecera."""
    try:
        with zf.open(info) as f:
            return f.read(limit + 1)
    except Exception:
        # BadZipFile, zlib.error, LZMAError, ValueError ("negative seek"),
        # NotImplementedError...: cualquier entrada que no se pueda leer
        # es un archivo dañado, nunca una excepción cruda hacia HTTP.
        raise BundleError(
            f"La entrada {_show(info.filename)} está dañada o usa un "
            "formato de compresión no soportado.")


def _validate(zip_bytes) -> dict:
    """La validación única. Devuelve {"manifest": dict, "files": {nombre:
    bytes}} o levanta BundleError (y SOLO BundleError: un zip malformado
    nunca escapa como otra excepción). No escribe nada."""
    try:
        return _validate_zip(zip_bytes)
    except BundleError:
        raise
    except Exception:
        raise BundleError("El archivo está dañado y no se puede leer como zip.")


def _validate_zip(zip_bytes) -> dict:
    if not isinstance(zip_bytes, (bytes, bytearray)):
        raise BundleError("El archivo no se recibió como datos binarios.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(bytes(zip_bytes)))
    except Exception:
        # BadZipFile, NotImplementedError ("zip file version X"),
        # UnicodeDecodeError en nombres, EOFError, OSError...
        raise BundleError("El archivo no es un zip válido.")

    with zf:
        infos = zf.infolist()
        seen = set()
        for info in infos:
            key = info.filename.lower()
            if key in seen:
                raise BundleError(
                    f"La entrada {_show(info.filename)} aparece repetida.")
            seen.add(key)

        # Solo los métodos que produce build_bundle: lzma/bzip2 (y los que
        # zipfile no sabe leer) se rechazan sin intentar descomprimir.
        for info in infos:
            if info.compress_type not in (zipfile.ZIP_STORED,
                                          zipfile.ZIP_DEFLATED):
                raise BundleError(
                    f"La entrada {_show(info.filename)} usa un método de "
                    "compresión no soportado.")

        # 2. manifiesto y versión
        manifest_info = next((i for i in infos if i.filename == MANIFEST), None)
        if manifest_info is None:
            raise BundleError(
                "El archivo no es un respaldo de progreso: falta manifest.json.")
        raw = _read_capped(zf, manifest_info, _MAX_MANIFEST_BYTES)
        if len(raw) > _MAX_MANIFEST_BYTES:
            raise BundleError("manifest.json es demasiado grande.")
        try:
            manifest = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            raise BundleError("manifest.json no es JSON válido.")
        if not isinstance(manifest, dict):
            raise BundleError("manifest.json no tiene la forma esperada.")
        version = manifest.get("format_version")
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise BundleError("manifest.json no trae un format_version válido.")
        if version > FORMAT_VERSION:
            raise BundleError(
                "El archivo viene de una versión más nueva de la app: "
                "actualizá la app (al abrirla te ofrece la versión nueva).")
        created = manifest.get("created_at", "")
        platform = manifest.get("platform", "")
        if not isinstance(created, str) or (
                created and not _CREATED_RE.fullmatch(created)):
            raise BundleError("manifest.json trae un created_at inválido.")
        if not isinstance(platform, str) or (
                platform and not _PLATFORM_RE.fullmatch(platform)):
            raise BundleError("manifest.json trae una plataforma inválida.")

        # 3. cantidad
        entries = [i for i in infos if i.filename != MANIFEST]
        if len(entries) > MAX_FILES:
            raise BundleError(
                f"El archivo trae más de {MAX_FILES} entradas.")

        # 4-6. por entrada
        files = {}
        total = 0
        for info in entries:
            name = info.filename
            problem = _entry_name_error(name)
            if problem:
                raise BundleError(problem)
            mode = info.external_attr >> 16
            if info.is_dir() or stat.S_ISDIR(mode):
                raise BundleError(f"La entrada {_show(name)} es un directorio.")
            if stat.S_ISLNK(mode):
                raise BundleError(f"La entrada {_show(name)} es un symlink.")
            if info.flag_bits & 0x1:
                raise BundleError(f"La entrada {_show(name)} está cifrada.")
            if info.file_size > MAX_FILE_BYTES:
                raise BundleError(
                    f"La entrada {_show(name)} declara más de "
                    f"{MAX_FILE_BYTES // (1024 * 1024)} MB.")
            # Tope de lectura: el menor entre el límite por archivo y lo que
            # queda del total, así una bomba se corta apenas se pasa.
            limit = min(MAX_FILE_BYTES, MAX_TOTAL_BYTES - total)
            data = _read_capped(zf, info, limit)
            if len(data) > MAX_FILE_BYTES:
                raise BundleError(
                    f"La entrada {_show(name)} pesa más de "
                    f"{MAX_FILE_BYTES // (1024 * 1024)} MB.")
            total += len(data)
            if total > MAX_TOTAL_BYTES:
                raise BundleError(
                    f"El contenido pesa más de {MAX_TOTAL_BYTES // (1024 * 1024)} MB.")
            if name.endswith(".json"):
                try:
                    parsed = json.loads(data.decode("utf-8"),
                                        parse_constant=_reject_constant)
                except (ValueError, RecursionError):
                    raise BundleError(
                        f"La entrada {_show(name)} no es JSON válido.")
                want = list if name in _LIST_ROOT else dict
                if not isinstance(parsed, want):
                    raise BundleError(
                        f"La entrada {_show(name)} no tiene la forma esperada "
                        f"(debería ser {'una lista' if want is list else 'un objeto'} JSON).")
            else:
                try:
                    data.decode("utf-8")
                except UnicodeDecodeError:
                    raise BundleError(
                        f"La entrada {_show(name)} no es texto UTF-8.")
            files[name] = data

    return {"manifest": {"created_at": created, "platform": platform},
            "files": files}


def _exams_passed(files: dict) -> int:
    raw = files.get("exam.json")
    if raw is None:
        return 0
    try:
        exams = json.loads(raw.decode("utf-8")).get("exams")
    except (ValueError, AttributeError, RecursionError):
        return 0
    if not isinstance(exams, dict):
        return 0
    passed = 0
    for block in _EXAM_BLOCKS:
        reg = exams.get(block)
        if not isinstance(reg, dict):
            continue
        attempts = reg.get("attempts")
        if not isinstance(attempts, list):
            continue
        scores = [a["score"] for a in attempts
                  if isinstance(a, dict) and isinstance(a.get("score"), int)
                  and not isinstance(a.get("score"), bool)]
        if scores and max(scores) >= _EXAM_PASS:
            passed += 1
    return passed


def inspect_bundle(zip_bytes: bytes) -> dict:
    """Resumen de un bundle ya validado, sin escribir nada."""
    v = _validate(zip_bytes)
    files = v["files"]
    cases = sorted({m.group(1) for n in files
                    if (m := _CASE_RE.fullmatch(n))})
    return {
        "created_at": v["manifest"]["created_at"],
        "platform": v["manifest"]["platform"],
        "files": sorted(files),
        "cases": cases,
        "exams_passed": _exams_passed(files),
    }


# ------------------------------------------------------------------ import

def _restore(progress_dir: Path, backup: bytes) -> None:
    """Deja `progress_dir` como lo describe `backup` (best-effort, para el
    rollback). Solo toca nombres de ALLOWED."""
    wanted = {}
    with zipfile.ZipFile(io.BytesIO(backup)) as zf:
        for info in zf.infolist():
            if _is_allowed(info.filename):
                wanted[info.filename] = zf.read(info)
    for name, _path in _local_files(progress_dir):
        if name not in wanted:
            try:
                (progress_dir / name).unlink()
            except OSError:
                pass
    for name, data in wanted.items():
        _atomic_write(progress_dir / name, data)


def apply_bundle(progress_dir: Path, zip_bytes: bytes, backups_dir: Path) -> dict:
    """Reemplaza el progreso de `progress_dir` por el del zip.

    Valida TODO antes de escribir (un rechazo no toca nada), guarda un
    backup del progreso actual en `backups_dir/<YYYYmmdd-HHMMSS>.zip`,
    borra los archivos de ALLOWED y extrae los del zip. Nunca toca NEVER
    ni subcarpetas. Devuelve {"backup": nombre, "files": [...]}.
    """
    progress_dir = Path(progress_dir)
    backups_dir = Path(backups_dir)
    files = _validate(zip_bytes)["files"]

    # Backup del estado actual
    current = _pack_local(progress_dir, "backup")
    try:
        backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_name, n = f"{stamp}.zip", 1
        while (backups_dir / backup_name).exists():
            backup_name, n = f"{stamp}-{n}.zip", n + 1
        _atomic_write(backups_dir / backup_name, current)
    except OSError as e:
        raise BundleError(
            "No se pudo guardar el backup del progreso actual "
            f"({e.strerror or type(e).__name__}); no se importó nada.")

    # Etapa 1: todo a archivos temporales. Si falla, no se borró nada.
    try:
        progress_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise BundleError(
            f"No se pudo preparar la carpeta de progreso ({e.strerror or type(e).__name__}).")
    staged = []
    try:
        for name, data in files.items():
            tmp = progress_dir / f"{name}.{uuid.uuid4().hex[:8]}.tmp"
            with open(tmp, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            staged.append((tmp, progress_dir / name))
    except OSError as e:
        for tmp, _final in staged:
            tmp.unlink(missing_ok=True)
        raise BundleError(
            f"No se pudo escribir el progreso importado ({e.strerror or type(e).__name__}); "
            "el progreso actual quedó intacto.")

    # Etapa 2: borrar lo viejo y poner lo nuevo; si algo falla, rollback.
    try:
        for name, path in _local_files(progress_dir):
            if name not in files:
                path.unlink()
        for tmp, final in staged:
            os.replace(tmp, final)
    except OSError as e:
        for tmp, _final in staged:
            tmp.unlink(missing_ok=True)
        try:
            _restore(progress_dir, current)
            outcome = "se restauró el progreso anterior"
        except Exception:
            outcome = f"el progreso anterior quedó guardado en {backup_name}"
        raise BundleError(
            f"Falló el reemplazo ({e.strerror or type(e).__name__}): {outcome}.")

    return {"backup": backup_name, "files": sorted(files)}
