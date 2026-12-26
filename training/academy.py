"""
Motor puro de ◆ Academia (spec §3.1).

QUÉ GUARDA Y POR QUÉ
─────────────────────
Las 10 fichas de ataques (currículo genérico, anti-fuga §4.4) con sus
diagramas inlineados, los dos jueces (opción múltiple y "señalar la
línea sospechosa") y el progreso propio en `academia.json`.

Acá NO hay HTTP, HTML ni estado global: funciones con contrato exacto.
Los endpoints (console/server.py) y la UI (console/shell.js) son
wrappers delgados sobre estas — si algún día cambia una regla de
corrección, la consola y la CLI cambian juntas.

EL PROGRESO VIVE EN SU PROPIO ARCHIVO
─────────────────────────────────────
`<perfil>/academia.json`, jamás `training.json`: la pista de
entrenamiento tiene su gate de desbloqueo (spec-v2 §8) y mezclar los
contadores la rompería. Calca la semántica de progress_track:
`solved` pegajoso (un intento incorrecto posterior no lo deshace),
`first_try` sólo si acertó al primero, `solved_at` ISO-8601 con Z.
"""

import json
import re
from datetime import datetime, timezone
import sys
from pathlib import Path

import yaml

_ENGINE = Path(__file__).resolve().parent.parent / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
from content_lang import content_path, load_content_yaml  # noqa: E402  (contenido por idioma)

ROOT = Path(__file__).resolve().parents[1]
ACADEMY_DIR = Path(__file__).resolve().parent / "academy"
YAML_PATH = Path(__file__).resolve().parent / "academy.yaml"

# Diagrama: sólo rutas planas dentro de academy/diagrams/ — el patrón
# es el guard de traversal (nunca "..", nunca absoluto).
DIAGRAM_RE = re.compile(r"diagrams/[a-z0-9-]+\.svg")
MITRE_RE = re.compile(r"T\d{4}(\.\d{3})?")


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def validate(doc):
    """
    [] = doc válido; si no, un error en español por problema encontrado.

    Valida el currículo ANTES de inlinear diagramas (los paths son
    rutas) — load_academy() la usa como gate.
    """
    attacks = doc.get("attacks") if isinstance(doc, dict) else None
    if not isinstance(attacks, list) or not attacks:
        return ["el doc no tiene 'attacks'."]

    errs = []
    seen = set()
    for i, a in enumerate(attacks):
        if not isinstance(a, dict):
            errs.append(f"ataque #{i + 1}: no es un mapping.")
            continue
        where = f"ataque #{i + 1}"

        aid = a.get("id")
        if not _text(aid):
            errs.append(f"{where}: falta 'id'.")
        elif aid in seen:
            errs.append(f"{where}: id duplicado '{aid}'.")
        else:
            seen.add(aid)

        # "EN POCAS PALABRAS" (§4.3) — una frase encima del diagrama.
        if not _text(a.get("plain")):
            errs.append(f"{where}: falta 'plain'.")

        mitre = a.get("mitre")
        if mitre is not None and not (
                isinstance(mitre, str) and MITRE_RE.fullmatch(mitre)):
            errs.append(f"{where}: mitre '{mitre}' no es T####(.###)?.")

        d = a.get("diagram")
        if not isinstance(d, str) or not DIAGRAM_RE.fullmatch(d):
            errs.append(f"{where}: diagrama '{d}' debe ser "
                        "diagrams/<id>.svg.")
        elif not (ACADEMY_DIR / d).is_file():
            errs.append(f"{where}: diagrama '{d}' no existe.")

        # Notas de la ficha (enmienda 2026-11-19): OPCIONAL — tabla de
        # 3 columnas (Carácter | Codificado | Qué significa) para la
        # ventana flotante. Sólo teoría pública; si está, filas
        # char/enc/why sin campos de más (anti-fuga).
        notes = a.get("notes")
        if notes is not None:
            if not isinstance(notes, list) or not notes:
                errs.append(f"{where}: 'notes' debe ser una lista no "
                            "vacía de filas char/enc/why.")
            else:
                for k, p in enumerate(notes):
                    if not isinstance(p, dict):
                        errs.append(f"{where}: notes #{k + 1} no es un "
                                    "mapping.")
                        continue
                    for key in ("char", "enc", "why"):
                        if not _text(p.get(key)):
                            errs.append(f"{where}: notes #{k + 1} debe "
                                        f"tener '{key}' no vacío.")
                    extra = set(p) - {"char", "enc", "why"}
                    if extra:
                        errs.append(f"{where}: notes #{k + 1} tiene "
                                    f"campos de más: {sorted(extra)}.")

        practice = a.get("practice")
        if not isinstance(practice, list) or not practice:
            errs.append(f"{where}: 'practice' vacío.")
            continue
        for j, u in enumerate(practice):
            if not isinstance(u, dict):
                errs.append(f"{where}: práctica #{j + 1} no es un mapping.")
                continue
            uwhere = f"{where} práctica #{j + 1}"

            snip = u.get("snippet")
            snip_len = len(snip) if isinstance(snip, list) else 0
            if snip_len < 6:
                errs.append(f"{uwhere}: snippet con menos de 6 líneas.")

            # H29 (ola 5): 1 o más líneas sospechosas dentro del
            # snippet — la exfiltración low & slow se repite 12 veces
            # y cada repetición es tan sospechosa como la última
            # (shell.js resalta cada acierto con `indexOf`).
            sus = u.get("suspicious")
            if (not isinstance(sus, list) or not sus
                    or any(type(i) is not int or not (0 <= i < snip_len)
                           for i in sus)):
                errs.append(f"{uwhere}: 'suspicious' debe ser [índice...] "
                            "dentro del snippet.")

            if not _text(u.get("teach")):
                errs.append(f"{uwhere}: falta 'teach'.")

            # Snippet propio del modo avanzado (enmienda 2026-11-19):
            # OPCIONAL — sin él, avanzado usa el par junior (fallback).
            # Pero si está, tiene que estar completo: un adv_snippet sin
            # sospechosa o sin explicación no se podría juzgar.
            adv = u.get("adv_snippet")
            if adv is not None:
                if not isinstance(adv, list) or not adv:
                    errs.append(f"{uwhere}: 'adv_snippet' debe ser una "
                                "lista de líneas.")
                else:
                    if tuple(adv) == tuple(snip if isinstance(snip, list)
                                           else []):
                        errs.append(f"{uwhere}: 'adv_snippet' idéntico al "
                                    "junior (el avanzado regalaría la "
                                    "respuesta).")
                    if len(adv) < 6:
                        errs.append(f"{uwhere}: adv_snippet con menos de "
                                    "6 líneas.")
                    sus_adv = u.get("adv_suspicious")
                    if (not isinstance(sus_adv, list) or not sus_adv
                            or any(type(i) is not int
                                   or not (0 <= i < len(adv))
                                   for i in sus_adv)):
                        errs.append(f"{uwhere}: 'adv_suspicious' debe ser "
                                    "[índice...] dentro de "
                                    "adv_snippet.")
                    if not _text(u.get("adv_teach")):
                        errs.append(f"{uwhere}: falta 'adv_teach' "
                                    "(sin él no se explica el ruido del "
                                    "snippet avanzado).")
                    # H41 (ola 5): el avanzado tiene que SUMAR un
                    # concepto que el junior no ve. Declarado como
                    # frase con la clave entre backticks — el test
                    # además exige que se enseñe en adv_teach y que
                    # todavía no esté en el material junior.
                    concepto = u.get("adv_concept")
                    if (not _text(concepto)
                            or not re.search(r"`[^`\n]+`", concepto)):
                        errs.append(f"{uwhere}: falta 'adv_concept' con "
                                    "la clave entre backticks (H41: el "
                                    "avanzado debe sumar un concepto "
                                    "nuevo).")

            # Opcionales del avanzado: consigna puntual y plegable.
            for key in ("adv_question", "adv_more"):
                if key in u and not _text(u[key]):
                    errs.append(f"{uwhere}: '{key}' vacío.")

            junior = u.get("junior")
            opts = junior.get("options") if isinstance(junior, dict) else None
            ans = junior.get("answer") if isinstance(junior, dict) else None
            if not isinstance(opts, list) or len(opts) != 4:
                errs.append(f"{uwhere}: junior necesita 4 opciones.")
            elif type(ans) is not int or not (0 <= ans < len(opts)):
                errs.append(f"{uwhere}: junior.answer fuera de options.")
    return errs


def grade_choice(unit, choice):
    """
    Corrige una respuesta Junior (opción múltiple).
    ValueError con payload mal tipado (el endpoint lo traduce en 400).
    """
    junior = unit.get("junior") or {}
    opts = junior.get("options") or []
    if type(choice) is not int or not (0 <= choice < len(opts)):
        raise ValueError("choice debe ser un índice de opción (int).")
    return {"correct": choice == junior.get("answer"),
            "teach": unit.get("teach") or ""}


def adv_pair(unit):
    """
    (snippet, suspicious, teach) del modo AVANZADO para esta unidad.

    Enmienda 2026-11-19: cada unidad puede traer su propio
    `adv_snippet`/`adv_suspicious`/`adv_teach` — si el junior ya
    identificó la línea en SU snippet, mostrarle la misma en avanzado
    regalaría la respuesta. Sin `adv_snippet` (las 9 fichas aún no
    replicadas) cae al par junior: mismo comportamiento que antes.
    """
    adv = unit.get("adv_snippet")
    if isinstance(adv, list) and adv:
        return (adv, unit.get("adv_suspicious") or [],
                unit.get("adv_teach") or unit.get("teach") or "")
    return (unit.get("snippet") or [], unit.get("suspicious") or [],
            unit.get("teach") or "")


def grade_lines(unit, line):
    """
    Corrige una respuesta Avanzada (índice de la línea sospechosa),
    SIEMPRE contra el snippet de avanzado (ver adv_pair).
    `suspicious` lista TODAS las líneas que cuentan: cualquiera del
    ataque, salvo que la unidad pida una puntual con `adv_question`.
    `more` es el plegable «Para saber más» (sólo post-respuesta).
    ValueError con payload mal tipado.
    """
    snip, sus, teach = adv_pair(unit)
    if type(line) is not int or not (0 <= line < len(snip)):
        raise ValueError("line debe ser un índice del snippet (int).")
    return {"correct": line in sus, "teach": teach,
            "more": unit.get("adv_more") or ""}


def _load_dir(profile_dir):
    p = Path(profile_dir) / "academia.json"
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def record(profile_dir, attack_id, mode, unit, correct, units_total):
    """
    Un intento de la UNIDAD `unit` (0-based) en `<perfil>/academia.json`
    — devuelve el progreso completo.

    Forma de la spec §3.4 (autoridad vinculante):
    `{"<ataque>": {"junior"|"advanced": {attempts, solved, solved_at,
    first_try, units: {"0": {...}, ...}}}}` — cada unidad lleva su
    propio registro con la semántica calcada de progress_track (solved
    pegajoso, first_try sólo en el acierto del intento 1).

    El AGREGADO del modo sólo se completa cuando las `units_total`
    unidades quedaron resueltas: `attempts` es la suma de todas, y
    `first_try` sólo es True si cada unidad se resolvió a la primera.

    `units_total` es obligatorio (no tiene default): adivinarlo haría
    que un archivo de 3 unidades contara como resuelto con sólo una.
    """
    base = Path(profile_dir)
    base.mkdir(parents=True, exist_ok=True)
    data = _load_dir(base)
    modes = data.setdefault(attack_id, {})
    e = modes.setdefault(mode, {"attempts": 0, "solved": False,
                                "solved_at": None, "first_try": False})
    units = e.setdefault("units", {})
    # academia.json escrito por la v1 (sin `units`): el agregado viejo se
    # atribuye a la unidad 0 para no perder ni los intentos ni el solved.
    if not units and e.get("attempts"):
        units["0"] = {"attempts": e["attempts"],
                      "solved": bool(e.get("solved")),
                      "solved_at": e.get("solved_at"),
                      "first_try": bool(e.get("first_try"))}
    u = units.setdefault(str(unit), {"attempts": 0, "solved": False,
                                     "solved_at": None, "first_try": False})
    e["attempts"] += 1
    u["attempts"] += 1
    if correct and not u["solved"]:
        u["solved"] = True
        u["solved_at"] = now()
        u["first_try"] = u["attempts"] == 1
    # El agregado se completa recién con TODAS las unidades (pegajoso:
    # una vez True nunca vuelve a False, ni un intento posterior lo
    # deshace ni reescribe solved_at).
    if (not e["solved"] and units_total > 0
            and all(units.get(str(i), {}).get("solved")
                    for i in range(units_total))):
        e["solved"] = True
        e["solved_at"] = now()
        e["first_try"] = all(units.get(str(i), {}).get("first_try")
                             for i in range(units_total))
    (base / "academia.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data


def progress(profile_dir):
    """Progreso del perfil; {} si todavía no hay academia.json."""
    return _load_dir(profile_dir)


def public_view(doc):
    """
    Catálogo para el GET: NUNCA answer/suspicious/teach (anti-fuga
    §4.4 — sólo el juez post-respuesta los revela).
    """
    attacks = []
    for a in doc.get("attacks", []):
        out = {k: a[k] for k in
               ("id", "name", "full", "tagline", "plain", "mitre",
                "diagram", "what_it_is", "how_it_looks", "what_to_search")
               if k in a and a[k] is not None}
        # Notas: teoría pública (tabla de códigos para la ventana
        # flotante del investigador) — sólo las 3 columnas, nada más.
        if isinstance(a.get("notes"), list):
            out["notes"] = [{k: p[k] for k in ("char", "enc", "why")
                             if k in p}
                            for p in a["notes"] if isinstance(p, dict)]
        units = []
        for u in a.get("practice", []):
            junior = u.get("junior") or {}
            out_u = {
                "snippet": list(u.get("snippet") or []),
                "junior": {"question": junior.get("question"),
                           "options": list(junior.get("options") or [])},
            }
            # El snippet de avanzado lo ve el alumno (para marcar), pero
            # su respuesta y su explicación son secreto — igual que el
            # par junior. Sólo sale post-respuesta, vía el juez.
            if isinstance(u.get("adv_snippet"), list):
                out_u["adv_snippet"] = list(u["adv_snippet"])
            # Contexto de situación (árbol de procesos): el alumno lo
            # ve ANTES de responder en ambos modos — sitúa sin regalar
            # (sin procesos ni números de línea), no es respuesta.
            # La consigna puntual del avanzado se lee antes de marcar.
            if _text(u.get("adv_question")):
                out_u["adv_question"] = u["adv_question"]
            if _text(u.get("context")):
                out_u["context"] = u["context"]
            if _text(u.get("adv_context")):
                out_u["adv_context"] = u["adv_context"]
            units.append(out_u)
        out["practice"] = units
        attacks.append(out)
    return {"title": doc.get("title", "Academia"), "attacks": attacks}


def load_academy():
    """
    academy.yaml validado + diagramas inlineados (path → texto SVG).
    ValueError con todos los errores si el currículo no valida.
    """
    try:
        raw = load_content_yaml(YAML_PATH)
    except OSError as e:
        raise ValueError(f"academy.yaml ilegible: {e}")
    doc = (raw or {}).get("academy") if isinstance(raw, dict) else None
    if not isinstance(doc, dict):
        raise ValueError("academy.yaml: falta la clave 'academy'.")
    errs = validate(doc)
    if errs:
        raise ValueError("\n".join(errs))
    for a in doc["attacks"]:
        # Copia X.en.svg al lado (tools/svg_en.py) si la interfaz está en
        # inglés; si no existe, el original.
        a["diagram"] = content_path(ACADEMY_DIR / a["diagram"]).read_text(
            encoding="utf-8")
    return doc
