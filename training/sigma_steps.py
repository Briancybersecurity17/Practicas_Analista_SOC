# -*- coding: utf-8 -*-
"""
Pista Sigma en Entrenamiento (spec 2026-12-12-b6-deteccion-sigma §4).

Carga y validación de `sigma-exercises.yaml` y de los datasets en
formato directorio que exige `engine/sigma/measure.py`:

    sigma-datasets/attacks/<atk>/events.yaml + noise.yaml
    sigma-datasets/<benign>/events.yaml

Sólo datos y validación estática: la corrección por medición vive en
`grade_rule` (Task 2) y la de decisión en `grade_decision` (Task 3).

Correr:  python training/test_sigma_steps.py
"""

import hashlib
import sys
from math import ceil
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import yaml  # noqa: E402

_ENGINE = Path(__file__).resolve().parent.parent / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)
import i18n_msg  # noqa: E402  (tr() del feedback, según el idioma del usuario)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATASETS = HERE / "sigma-datasets"
EXERCISES = HERE / "sigma-exercises.yaml"

sys.path.insert(0, str(ROOT / "engine" / "sigma"))

from measure import SigmaError, load_dataset, measure  # noqa: E402

import text_match  # noqa: E402  (corrección por palabras clave)

MODES = ("write", "fix", "decision")
ACTIONS = ("detection", "block", "hunt", "monitor")


def load(path=None):
    """
    sigma-exercises.yaml validado -> {"exercises": [item, ...]}.
    ValueError con TODOS los errores si el contenido no valida.
    """
    path = Path(path) if path else EXERCISES
    try:
        raw = load_content_yaml(path)
    except OSError as e:
        raise ValueError(f"sigma-exercises.yaml ilegible: {e}")
    doc = raw if isinstance(raw, dict) else None
    if not isinstance(doc, dict) or not isinstance(doc.get("exercises"), list):
        raise ValueError("sigma-exercises.yaml: falta la lista 'exercises'.")
    errs = validate(doc)
    if errs:
        raise ValueError("\n".join(errs))
    return doc


def find(exercises, item_id):
    """Primer ejercicio con ese id, o None."""
    for item in exercises:
        if isinstance(item, dict) and item.get("id") == item_id:
            return item
    return None


def attack_dir(item):
    """Dir del dataset de ataque (bajo sigma-datasets/attacks/)."""
    return DATASETS / "attacks" / str(item.get("attack", ""))


def benign_dir(item):
    """Dir del corpus benigno rotado (bajo sigma-datasets/)."""
    return DATASETS / str(item.get("benign", ""))


# Resultado de `_lista_ok` por (ruta, mtime, tamaño). Validar Práctica
# Sigma parsea ~36 datasets enteros solo para ver que sean listas: sin
# esto, cada apertura de «Ejercicios mixtos» (y cada corrección) tardaba
# 4 s en la PC y bastante más en el celular. Si el archivo cambia, cambia
# su mtime o su tamaño y se vuelve a parsear.
_LISTA_OK_CACHE = {}


def _lista_ok(path):
    """True si el YAML existe y parsea como lista."""
    try:
        st = path.stat()
    except OSError:
        return False
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key not in _LISTA_OK_CACHE:
        try:
            ok = isinstance(
                yaml.safe_load(path.read_text(encoding="utf-8")), list)
        except (OSError, yaml.YAMLError):
            ok = False
        _LISTA_OK_CACHE[key] = ok
    return _LISTA_OK_CACHE[key]


def _dataset_problems(iid, item):
    """Chequeo de estructura de dirs (lo que measure() exige en runtime)."""
    errs = []
    attack, benign = item.get("attack"), item.get("benign")
    if not isinstance(attack, str) or not attack:
        errs.append(f"{iid}: falta 'attack'.")
    if not isinstance(benign, str) or not benign:
        errs.append(f"{iid}: falta 'benign'.")
    if errs:
        return errs
    base = attack_dir(item)
    for path in (base / "events.yaml", base / "noise.yaml"):
        if not _lista_ok(path):
            errs.append(f"{iid}: {path} no existe o no es lista.")
    if not _lista_ok(benign_dir(item) / "events.yaml"):
        errs.append(f"{iid}: {benign_dir(item) / 'events.yaml'} "
                    "no existe o no es lista.")
    return errs


def validate(doc=None):
    """
    [] = doc sano; si no, un mensaje en español por problema.

    Chequea: id único, mode ∈ {write, fix, decision}, key presente y
    con forma (min_tp/max_fp enteros; o action/keywords en decision),
    y estructura de datasets para write/fix (events.yaml + noise.yaml
    como listas, que es lo que measure() lee en runtime).
    """
    if doc is None:
        try:
            doc = yaml.safe_load(EXERCISES.read_text(encoding="utf-8"))
        except OSError as e:
            return [f"sigma-exercises.yaml ilegible: {e}"]
    if not isinstance(doc, dict):
        return ["el doc no es un dict."]
    items = doc.get("exercises")
    if not isinstance(items, list):
        return ["falta la lista 'exercises'."]

    errs, vistos = [], set()
    for item in items:
        if not isinstance(item, dict):
            errs.append("hay un ejercicio que no es dict.")
            continue
        iid = item.get("id")
        if not isinstance(iid, str) or not iid:
            errs.append("hay un ejercicio sin 'id'.")
            continue
        if iid in vistos:
            errs.append(f"id duplicado: {iid}.")
        vistos.add(iid)

        mode = item.get("mode")
        if mode not in MODES:
            errs.append(f"{iid}: mode '{mode}' desconocido "
                        f"({', '.join(MODES)}).")
            continue

        key = item.get("key")
        if not isinstance(key, dict):
            errs.append(f"{iid}: falta 'key'.")
            continue

        if mode == "decision":
            if key.get("action") not in ACTIONS:
                errs.append(f"{iid}: key.action debe ser una de "
                            f"{', '.join(ACTIONS)}.")
            groups = key.get("keywords")
            if not isinstance(groups, list) or not groups:
                errs.append(f"{iid}: key.keywords debe ser una lista "
                            "no vacía de grupos.")
            else:
                for g in groups:
                    if not isinstance(g, list) or not g:
                        errs.append(f"{iid}: grupo de keywords vacío.")
                        break
            errs += text_match.problemas_confusiones(
                iid, key.get("confusions"), key.get("model"))
        else:
            for k in ("min_tp", "max_fp"):
                if not isinstance(key.get(k), int):
                    errs.append(f"{iid}: key.{k} falta o no es entero.")
            errs.extend(_dataset_problems(iid, item))
    return errs


# Lo ÚNICO que sale de un evento hacia el alumno: columna Sigma → ruta en el
# formato neutral. Es una lista blanca: ids, horas, equipos, cuentas y los
# campos de corrección no tienen por dónde salir.
_SAMPLE_FIELDS = {
    "process_creation": ("process_creation", [
        ("ParentImage", "parent.image"), ("Image", "process.image"),
        ("CommandLine", "process.cmdline"), ("IntegrityLevel", "integrity")]),
    "file_create": ("file_event", [
        ("Image", "process.image"), ("TargetFilename", "file.path")]),
    "registry_set": ("registry_set", [
        ("Image", "process.image"), ("TargetObject", "registry.key"),
        ("Details", "registry.data")]),
    "network_connection": ("network_connection", [
        ("Image", "process.image"), ("DestinationIp", "dst.ip"),
        ("DestinationPort", "dst.port"),
        ("DestinationHostname", "dst.hostname")]),
}

# Filas de actividad normal que acompañan a las del caso, por categoría.
_SAMPLE_BENIGN = 8


def _field(event, path):
    value = event
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return "" if value is None else str(value)


def _by_hash(row):
    """Orden estable que no dice nada de dónde salió la fila."""
    return hashlib.sha256(repr(sorted(row.items())).encode("utf-8")).hexdigest()


def sample_events(item):
    """
    [{"category", "columns", "rows"}]: los eventos del caso mezclados con
    una muestra de actividad normal, en las categorías que el caso tiene.
    """
    case = (load_dataset(attack_dir(item) / "events.yaml")
            + load_dataset(attack_dir(item) / "noise.yaml"))
    benign = load_dataset(benign_dir(item) / "events.yaml")

    def rows_of(events, kind, fields):
        return [{col: _field(e, path) for col, path in fields}
                for e in events if e.get("type") == kind]

    # Todas las categorías y la misma cantidad de filas en cada una: si no,
    # «filas - muestra» contaba los eventos del caso y la categoría que
    # aparecía decía dónde buscar.
    total = _SAMPLE_BENIGN + max(len(rows_of(case, k, f))
                                 for k, (_, f) in _SAMPLE_FIELDS.items())
    groups = []
    for kind, (category, fields) in _SAMPLE_FIELDS.items():
        rows = rows_of(case, kind, fields)
        # Primero una fila por «forma» (programa, padre, ruta o clave), así
        # la muestra trae variedad; después el resto, hasta completar.
        shapes, rest = {}, []
        for row in sorted(rows_of(benign, kind, fields), key=_by_hash):
            shape = tuple(row.get(c, "")[:45] for c in
                          ("ParentImage", "Image", "TargetFilename",
                           "TargetObject", "DestinationIp"))
            if shape in shapes:
                rest.append(row)
            else:
                shapes[shape] = row
        rows += (list(shapes.values()) + rest)[:total - len(rows)]
        groups.append({"category": category,
                       "columns": [col for col, _ in fields],
                       "rows": sorted(rows, key=_by_hash)})
    return groups


def grade_rule(item, rule_text, stack):
    """
    Ejecución doble: la regla contra el ataque (TP) y contra el
    corpus benigno (FP). Devuelve:

        {"passed", "tp", "fp", "fp_limit", "fp_sources"}

    El umbral es `key.max_fp` DEL EJERCICIO (puede ser 0): el
    DEPLOYABLE_FP_LIMIT global (5) es el techo operativo de la
    plataforma, no la clave de un ejercicio puntual. Lanza
    SigmaError si la regla no compila — el endpoint la traduce a
    un error de formato, igual que la pestaña Regla.
    """
    m = measure(rule_text, stack, attack_dir(item), benign_dir(item))
    key = item.get("key") or {}
    limit = key.get("max_fp", 0)
    passed = m.tp >= key.get("min_tp", 1) and m.fp <= limit
    return {
        "passed": passed,
        "tp": m.tp,
        "fp": m.fp,
        "fp_limit": limit,
        "fp_sources": [{"parent": s[0][0], "cmdline": s[0][1],
                        "count": s[1]} for s in m.fp_sources()[:8]],
    }


def decision_feedback(item, justification, otro=None):
    """`{"confusion": [...], "model": "..."}` de una decisión ya corregida."""
    key = item.get("key") or {}
    return {"confusion": text_match.confusiones(
                justification, key.get("confusions"),
                ((otro or {}).get("key") or {}).get("confusions")),
            "model": str(key.get("model") or "").strip()}


def grade_decision(item, action, justification, otro=None):
    """
    ¿Regla o no? Puntaje fijo sobre 100: la acción correcta vale 60 y
    la justificación que alcanza al menos ceil(grupos/2) grupos de
    sinónimos vale 40. Devuelve (score, notes) con notes =
    [(area, verdict, text), ...] en el orden accion, justificacion.

    Una confusión de concepto afirmada en la justificación no aprueba:
    la justificación no suma y el total queda debajo de 60.

    ValueError si la justificación tiene menos de 20 caracteres (el
    endpoint la traduce en 400, igual que error_cost en los drills):
    una respuesta de una palabra no es una justificación.
    """
    text = "" if justification is None else str(justification)
    if len(text.strip()) < 20:
        raise ValueError(i18n_msg.tr("srv.sigma.steps.short"))

    key = item.get("key") or {}
    notes = []
    score = 0

    if action == key.get("action"):
        score += 60
        notes.append(("accion", "ok",
                      i18n_msg.tr("srv.sigma.steps.action.ok",
                                  expected=key.get("action"))))
    else:
        notes.append(("accion", "mal",
                      i18n_msg.tr("srv.sigma.steps.action.wrong",
                                  expected=key.get("action"),
                                  action=action)))

    # Cuenta GRUPOS de sinónimos alcanzados, no palabras sueltas, con la
    # semántica común de `text_match` (la misma de los exámenes y de los
    # ejercicios mixtos): sin acentos, la clave matchea al inicio de una
    # palabra (`conten` -> "contener"; `ir` ya no matchea "dirección") y
    # una clave que ya está en el enunciado no suma (copiarlo no aprueba).
    keywords = key.get("keywords") or []
    visible = f"{item.get('title') or ''}\n{item.get('brief') or ''}"
    otro = otro or {}
    hits, _ = text_match.grupos_alcanzados(
        text, keywords, visible=visible,
        otros=(otro.get("key") or {}).get("keywords"),
        otro_visible=f"{otro.get('title') or ''}\n{otro.get('brief') or ''}")
    need = ceil(len(keywords) / 2) or 1
    if decision_feedback(item, text, otro)["confusion"]:
        score = min(score, 50)
        notes.append(("justificacion", "mal",
                      i18n_msg.tr("srv.sigma.steps.why.confused")))
    elif hits >= need:
        score += 40
        notes.append(("justificacion", "ok",
                      i18n_msg.tr("srv.sigma.steps.why.ok", hits=hits,
                                  total=len(keywords), need=need)))
    else:
        notes.append(("justificacion", "mal",
                      i18n_msg.tr("srv.sigma.steps.why.wrong", hits=hits,
                                  total=len(keywords), need=need)))
    return score, notes
