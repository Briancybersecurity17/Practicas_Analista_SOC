# -*- coding: utf-8 -*-
"""
Exámenes de cierre por módulo y examen final.

docs/superpowers/specs/2026-12-10-examenes-entrenamiento-design.md §4
(schema del banco), §6 (gates) y §10.1 (el contenido lo redacta el
asistente; la última palabra es del instructor). La cuarta forma `rule` y el
final a 70 salen de la spec B6 2026-12-12 §6.

Este archivo es sólo el subsistema estático: carga y valida el banco.
No hay IA, no hay reloj y no se guardan respuestas (SPEC-v2 §9) — el
examen se corrige en memoria y lo único que persiste es la mejor nota.

Correr:  python training/test_exam.py
"""

import json
import sys
from datetime import datetime, timezone
from math import ceil
from pathlib import Path

import yaml

_ENGINE = Path(__file__).resolve().parent.parent / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)

import sigma_steps
import text_match
import track

# i18n_msg vive en engine/ (spec i18n Fase 3): este módulo no tenía
# ningún insert de sys.path propio.
_ENGINE = str(Path(__file__).resolve().parent.parent / "engine")
if _ENGINE not in sys.path:
    sys.path.insert(0, _ENGINE)

import i18n_msg  # noqa: E402  (tr() de los mensajes, spec i18n Fase 3)

# Los siete bloques del camino, en el orden en que se rinden, y el
# examen final que se desbloquea con los siete aprobados.
BLOCKS = ("B0", "B1", "B2", "B3", "B4", "B5", "B6")
FINAL = "final"

# Las cuatro formas de pregunta del schema §4 (la cuarta, `rule`, es la
# de la spec B6). Un tipo fuera de esta lista es un error de carga del
# banco, no una pregunta que se ignora.
KINDS = ("mc", "query", "text", "rule")

# Preguntas por módulo: diez. La mezcla la declara cada bloque: la
# estándar es 4 opción múltiple + 4 query + 2 escritura libre, y B6
# cambia a 3 + 3 + 2 rule + 2 (spec B6 §6, D7).
#
# Tres bloques se apartan de la estándar porque lo que enseñan no es
# sintaxis (revisión didáctica A-01, A-23): B0 es orientación y no enseñó
# ni `where` (8 mc + 2 text, sin queries); B4 es criterio y B5 es
# decisión, así que dejan sólo las 2 queries que revelan información
# (alcance, quién lanzó a quién) y ganan preguntas de situación.
PER_MODULE = 10
MEZCLA_DEFAULT = {"mc": 4, "query": 4, "text": 2}
MEZCLA = {
    "B0": {"mc": 8, "text": 2},
    "B4": {"mc": 6, "query": 2, "text": 2},
    "B5": {"mc": 6, "query": 2, "text": 2},
    "B6": {"mc": 3, "query": 3, "rule": 2, "text": 2},
}

# Umbral de aprobación. Módulo: 7 de 10. Final: 49 de 70 abren el
# camino, 63 de 70 dan la distinción (los porcentajes 70/90 intactos).
PASS_MODULE = 70
PASS_FINAL = 70
DISTINCTION = 90

# Claves que `expect` acepta -- exactamente las que mira
# track.check_expectation. Una clave inventada haría fallar la corrección
# en silencio, que es el peor modo de fallar para el alumno.
EXPECT_KEYS = {"rows", "min_rows", "columns", "order", "first_field", "join"}

# La clave principal de cada tipo: lo que una variante DEBE traer, para que
# el examen final no quede con un enunciado vacío.
CLAVE_PRINCIPAL = {"mc": "question", "query": "task", "text": "task",
                   "rule": "task"}

BANK = Path(__file__).resolve().parent / "exam-bank.yaml"
BLOCKS_YAML = Path(__file__).resolve().parent / "blocks.yaml"


def load_bank(path=None):
    """
    El banco de exámenes, tal cual está en disco.

    `path` sólo lo usan los tests para apuntar a un banco distinto; en
    producción siempre es exam-bank.yaml, al lado de este archivo.
    """
    destino = Path(path) if path else BANK
    return load_content_yaml(destino)


def fichas():
    """
    Las fichas del camino: `{id: {"title", "block", "text"}}`.

    Sale de blocks.yaml (una sola fuente): el título es lo que el alumno
    ve en el camino, y `block` es el bloque donde la ficha aparece, que
    es lo que dice desde qué examen se la puede mencionar. `text` es el
    cuerpo + el takeaway, para los tests de alineación.
    """
    doc = load_content_yaml(BLOCKS_YAML) or {}
    cartas = {c["id"]: c for c in doc.get("cards") or []}
    salida = {}
    for b in doc.get("blocks") or []:
        for it in b.get("items") or []:
            if it.get("kind") == "card" and it.get("id") in cartas:
                c = cartas[it["id"]]
                salida[c["id"]] = {
                    "title": c.get("title") or c["id"],
                    "block": b["id"],
                    # `more` = "Para saber más" colapsable (A-32): es parte
                    # de lo que la ficha enseña, aunque esté a un click.
                    "text": (c.get("body") or "") + "\n"
                            + (c.get("more") or "") + "\n"
                            + (c.get("takeaway") or ""),
                }
    return salida


def validate(bank=None):
    """
    Qué está roto en el banco: una lista de problemas legibles.

    Fallo ruidoso a propósito. Una puerta que se rompe a mitad de camino
    es el fallo de onboarding de la v1 (SPEC-v2 §0.1bis): un examen que no
    carga tiene que decir qué bloque y qué id arreglar, no devolver un
    `None` ni un traceback tres pantallas después.

    Cada problema nombra el bloque y el id. No cruza contra blocks.yaml
    (§10.4): un bloque `pending` puede traer examen declarado.
    """
    banco = load_bank() if bank is None else bank

    if not isinstance(banco, dict):
        return ["falta el mapa del banco: no es un YAML con version/dataset/exams"]

    problemas = []
    for campo in ("version", "dataset", "exams"):
        if not banco.get(campo):
            problemas.append(f"falta el campo '{campo}' en el banco")

    exams = banco.get("exams")
    if not isinstance(exams, dict):
        return problemas

    # Los siete módulos tienen que estar: sin uno, build() reventaría a
    # mitad de un examen en vez de nombrar el hueco acá (§0.1bis).
    for bloque in BLOCKS:
        if bloque not in exams:
            problemas.append(f"falta el modulo {bloque} en exams")

    # Ids vistos, con el bloque donde aparecieron: un id repetido entre
    # módulos haría que el historial pisara el de otro examen.
    vistos = {}
    for bloque, preguntas in exams.items():
        if not isinstance(preguntas, list):
            problemas.append(f"{bloque}: exams[{bloque}] no es una lista")
            continue
        if len(preguntas) != PER_MODULE:
            problemas.append(
                f"{bloque}: modulo con {len(preguntas)} preguntas, "
                f"se esperan {PER_MODULE}")
        problemas += _valide_mezcla(bloque, preguntas)
        for q in preguntas:
            problemas += _valide_pregunta(bloque, q, vistos)

    return problemas


def build(bank, block):
    """
    Las preguntas de un examen, listas para rendir.

    Módulo → sus 10 bases, en el orden del banco. Final → las 70, diez
    por módulo en orden B0..B6, **priorizando la variante** donde existe:
    si no, el final sería una copia del examen de módulo.

    Cada pregunta sale con su `module` y SIN `variant`: la variante ya se
    aplicó (o no viajaba). Nunca toca el banco de entrada — el mismo
    `bank` sirve para armar el de módulo y el final.
    """
    if block == FINAL:
        return [q for b in BLOCKS for q in _armar(bank, b, True)]

    if block not in BLOCKS:
        raise ValueError(
            f"Examen desconocido: {block!r}. Válidos: "
            + ", ".join(BLOCKS + (FINAL,)))

    return _armar(bank, block, False)


def _armar(bank, bloque, con_variante):
    """
    Las preguntas de un módulo, con su `module` y sin `variant`.

    Con `con_variante` (el final) cada pregunta se arma como
    `{**base, **variant}`: la variante aporta el enunciado (`question` o
    `task`, y en mc `options`/`answer`) y la base conserva `type`, `why`,
    `expect`, `keywords` y `min_hits` — así la corrección es idéntica a
    la del examen de módulo.
    """
    armadas = []
    for q in bank["exams"][bloque]:
        if con_variante and q.get("variant"):
            salida = {**q, **q["variant"]}
        else:
            salida = dict(q)
        # En la pantalla del examen no hay dos enunciados para la misma
        # pregunta: o va la variante, o va la base, nunca las dos.
        salida.pop("variant", None)
        salida["module"] = bloque
        armadas.append(salida)
    return armadas


def grade(built, answers, engine, block, ai=None, otros=None):
    """
    Corrige un examen entero y devuelve la nota.

    `answers` = `[{"id", "value"}]` tal cual llega del navegador. Lo que
    no se respondió cuenta mal (`total` es `len(built)` siempre) y un id
    que no está en el examen se ignora: una respuesta de más no rompe la
    corrección de las que sí van.

    `ai` (spec 2026-12-19 §3) es opcional: la interface chica
    `ai(task, keywords, respuesta)` de `exam_ai`, que sólo puede subir
    el veredicto de una pregunta de escritura en el borde. Sin ella —
    o si falla — la corrección es la de siempre.

    `otros` (opcional) es el mismo examen en el otro idioma: en las de texto
    también valen sus palabras clave.

    Nunca lanza. Una sintaxis rota o un campo sin responder es una
    respuesta mala, no un 500: el examen se corrige en memoria y lo
    único que persiste es la nota (SPEC §9).
    """
    por_id = {}
    for a in answers or []:
        if isinstance(a, dict) and a.get("id") is not None:
            por_id[a["id"]] = a.get("value")

    otro = {q.get("id"): q for q in otros or []}
    items = [_corrige(q, por_id.get(q.get("id")), engine, ai,
                      otro.get(q.get("id")))
             for q in built]

    right = sum(1 for i in items if i["ok"])
    total = len(built)
    score = round(100 * right / total) if total else 0
    umbral = PASS_FINAL if block == FINAL else PASS_MODULE

    return {
        "block": block,
        "right": right,
        "total": total,
        "score": score,
        "passed": score >= umbral,
        # La distinción es sólo del final: en un módulo no existe.
        "distinction": block == FINAL and score >= DISTINCTION,
        "items": items,
    }


# ── Almacenamiento: progress/<perfil>/exam.json ────────────────────────

def public_question(q):
    """
    Lo que el alumno ve ANTES de responder: nada que delate la respuesta.

    Whitelist, no blacklist: un campo nuevo del banco que alguien agregue
    sin acordarse de la frontera queda afuera por defecto, no se filtra
    al DOM. Las claves (`answer`, `why`, `expect`, `keywords`,
    `min_hits`) y el enunciado de la variante salen recién en
    `/api/exam/answer`, post-respuesta (spec §9).
    """
    salida = {k: q.get(k) for k in ("id", "type", "module",
                                    "question", "task")
              if k in q}
    if "options" in q:
        salida["options"] = q["options"]
    return salida


def load(path):
    """
    El progreso de exámenes, o vacío si no hay — o si está roto.

    Best-effort: un JSON corrupto no puede cerrar el camino (SPEC-v2
    §0.1bis). Si se perdió el archivo, el alumno rinde de nuevo: pierde
    la nota, no el camino.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # ValueError cubre el JSON inválido (JSONDecodeError) y hasta el
        # archivo guardado en un encoding que no se puede decodificar.
        return {"version": 1, "exams": {}}

    if not isinstance(data, dict):
        return {"version": 1, "exams": {}}

    data.setdefault("version", 1)
    data.setdefault("exams", {})
    # Forma rara a mano: un `exams` que no es mapa haría reventar al
    # resumen con un AttributeError — best-effort o nada (§0.1bis).
    if not isinstance(data["exams"], dict):
        data["exams"] = {}
    return data


def save(data, path):
    """Escribe el progreso en UTF-8 sin BOM y con LF. Sólo notas."""
    texto = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    # write_bytes: write_text traduciría el \n a \r\n en Windows.
    Path(path).write_bytes(texto.encode("utf-8"))


def record_attempt(data, block, score, right, total, ts=None):
    """
    Agrega un intento y recalcula la mejor nota. Devuelve `data`.

    Guarda SÓLO la nota: ni las respuestas ni el texto que escribió el
    alumno (spec §7). `best` se recalcula de TODOS los intentos con max,
    así un intento peor nunca puede bajar la nota.
    """
    if ts is None:
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")

    exams = data.setdefault("exams", {})
    registro = exams.get(block)
    if not isinstance(registro, dict):
        registro = {"best": None, "attempts": []}
        exams[block] = registro

    intentos = registro.setdefault("attempts", [])
    if not isinstance(intentos, list):
        intentos = registro["attempts"] = []

    intentos.append({"ts": ts, "score": score, "right": right,
                     "total": total})
    registro["best"] = best(data, block)
    return data


def best(data, block):
    """
    La mejor nota de un examen, o None si nunca se rindió.

    Se recalcula de los intentos (no se le cree al campo `best` de un
    archivo a mano): es lo que hace que un intento peor no pueda bajar
    la nota.
    """
    registro = (data.get("exams") or {}).get(block)
    if not isinstance(registro, dict):
        return None
    puntajes = [i["score"] for i in registro.get("attempts") or []
                if isinstance(i, dict) and isinstance(i.get("score"), int)]
    return max(puntajes) if puntajes else None


def summary(data):
    """
    Estado de todo el camino de exámenes, para los gates y la pantalla.

    Los módulos SIN intentos aparecen igual (`best: None`, `attempts: 0`,
    `passed: False`): itera BLOCKS y tolera que falte un bloque en el
    archivo — Task 6 construye resúmenes a mano con sólo un módulo y no
    puede reventar.
    """
    exams = data.get("exams") or {}

    modulos = {}
    for b in BLOCKS:
        registro = exams.get(b)
        registro = registro if isinstance(registro, dict) else {}
        puntaje = best(data, b)
        modulos[b] = {
            "best": puntaje,
            "attempts": len(registro.get("attempts") or []),
            "passed": puntaje is not None and puntaje >= PASS_MODULE,
        }

    final_reg = exams.get(FINAL)
    if not isinstance(final_reg, dict):
        final = None
    else:
        puntaje = best(data, FINAL)
        final = {
            "best": puntaje,
            "attempts": len(final_reg.get("attempts") or []),
            "passed": puntaje is not None and puntaje >= PASS_FINAL,
            "distinction": puntaje is not None and puntaje >= DISTINCTION,
        }

    return {
        "exams": modulos,
        "passed_modules": sum(1 for m in modulos.values() if m["passed"]),
        "final": final,
    }


def _corrige(q, value, engine, ai=None, otro=None):
    """Una pregunta, contra su forma: opción múltiple, query, texto o regla."""
    tipo = q.get("type")
    item = {
        "id": q.get("id"),
        "module": q.get("module"),
        "type": tipo,
        "why": q.get("why") or "",
        # A-38: qué fichas repasar, por TÍTULO (el id interno no le dice
        # nada al alumno). Se resuelve contra blocks.yaml al corregir.
        "review": _titulos(q.get("ficha")),
    }

    if tipo == "mc":
        # `int(value)`: el índice llega como texto del formulario. Un
        # valor que no es número (o falta) es una respuesta mala.
        try:
            elegido = int(value)
        except (TypeError, ValueError):
            elegido = None
        item.update(your=elegido, model=q.get("answer"),
                    ok=elegido is not None and elegido == q.get("answer"))
    elif tipo == "query":
        item.update(_corrige_query(q, value, engine))
        # Una solución en el lenguaje que el alumno rindió (KQL o SPL):
        # se muestra recién al corregir, igual que el `why`.
        stack = getattr(engine, "stack", "kql")
        item["model"] = str((q.get("solution") or {}).get(stack) or "").strip()
    elif tipo == "text":
        item.update(_corrige_texto(q, value, ai, otro))
    elif tipo == "rule":
        item.update(_corrige_rule(q, value, engine))
    else:
        # validate() lo rechaza, pero un tipo roto que llegue acá tiene
        # que salir mal y con el motivo, no aprobado en silencio.
        item.update(your=value, model="", ok=False,
                    problems=[f"tipo de pregunta desconocido: {tipo!r}"])

    # Anti-fuga (ola 5): entregar con una pregunta respondida no
    # puede regalar las otras nueve. La corrección completa es de lo que
    # se RENDIÓ (spec §6); un ítem sin responder sólo tiene que decir
    # eso. El `why` explica la respuesta, las fichas `review` pueden
    # nombrarla y las pistas `missing` son casi la respuesta: no salen
    # sin intento. El `problems` del vacío ("No escribiste ninguna
    # query") sí queda: no delata nada y explica el sin responder.
    if not _intento(value):
        item["why"] = ""
        item["model"] = ""
        item["review"] = []
        item.pop("missing", None)
        item.pop("confusion", None)

    return item


def _intento(value):
    """¿El alumno escribió algo? Ausente o vacío = sin intento.

    El índice 0 de una opción múltiple es un intento (por eso no se
    mira el truthiness: `0` es respuesta, `""` no).
    """
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip() != ""
    return True


def _titulos(ids):
    """Los títulos de las fichas `ids`; un id que no existe no rompe nada."""
    if not ids:
        return []
    try:
        todas = fichas()
    except (OSError, yaml.YAMLError):
        return []
    return [todas[i]["title"] for i in ids if i in todas]


def _corrige_query(q, value, engine):
    """
    `track.verify` compara el RESULTADO, no el texto de la query: si
    llegás a la misma tabla por otro camino, vale.

    Nunca propaga excepción — una query con la mitad escrita es una
    respuesta mala, no un error del examen.
    """
    try:
        outcome = track.verify(engine, q, value)
    except Exception as e:  # red de seguridad: ver docstring de grade()
        # El prefijo es nuestro; `e` puede traer el detalle del motor
        # (didáctico, en español — decisión de Brian 2026-12-22).
        outcome = {"ok": False,
                   "message": i18n_msg.tr("srv.exam.grade.failed", e=e)}

    # `problems` explica qué falló (filas, columnas, orden); sólo cuando
    # no viene, se explica el mensaje crudo del motor o del vacío.
    problems = outcome.get("problems")
    if not problems and outcome.get("message"):
        problems = [outcome["message"]]

    return {
        "your": value,
        "model": "",
        "ok": bool(outcome.get("ok")),
        "problems": problems or [],
    }


def _corrige_texto(q, value, ai=None, otro=None):
    """
    Cuenta GRUPOS de sinónimos alcanzados, no palabras sueltas: si la
    respuesta dice "scope", el grupo ["alcance", "scope"] cuenta uno.

    Usa `text_match` (la misma semántica que los ejercicios mixtos):
    mayúsculas y acentos no importan, una clave matchea al inicio de una
    palabra, y una clave que ya está en el enunciado no suma — copiar la
    pregunta no aprueba (A-05).

    Una confusión declarada (`confusions`) afirmada en la respuesta no
    aprueba aunque los grupos alcancen: viaja en `confusion` y la IA no
    puede subir ese ítem. `model` es la respuesta de referencia.

    Si no aprobó, `missing` trae una frase por cada idea que faltó, la que
    el banco escribió como pista (`hints`, una por grupo): sin dar la
    respuesta palabra por palabra.

    `ai` (spec 2026-12-19 §3) es la capa opcional: sólo entra en el
    borde (`hits == min_hits - 1`), sólo con algo escrito, y sólo puede
    SUBIR el veredicto — las ideas que confirma traen su cita textual
    de la propia respuesta. Lo que no confirme sigue siendo
    determinístico, y cualquier fallo de la capa deja el veredicto
    exactamente donde estaba.
    """
    keywords = q.get("keywords") or []
    hits, faltaron = text_match.grupos_alcanzados(
        value, keywords, visible=q.get("task") or "",
        otros=(otro or {}).get("keywords"),
        otro_visible=(otro or {}).get("task") or "")

    # Nunca 0: sin grupos declarados no se podría aprobar de pedo.
    min_hits = q.get("min_hits") or ceil(len(keywords) / 2) or 1
    confusion = text_match.confusiones(value, q.get("confusions"),
                                       (otro or {}).get("confusions"))
    ok = hits >= min_hits and not confusion

    ai_ideas = []
    if not ok and not confusion and hits == min_hits - 1 and ai is not None and _intento(value):
        try:
            confirmadas = ai(q.get("task") or "", keywords, value)
        except Exception:  # noqa: BLE001 — grade() nunca lanza
            confirmadas = None
        ai_ideas = [x for x in (confirmadas or [])
                    if isinstance(x, dict)
                    and isinstance(x.get("id"), int)
                    and not isinstance(x.get("id"), bool)
                    and x["id"] - 1 in faltaron]
        if ai_ideas:
            hits += len(ai_ideas)
            ok = hits >= min_hits

    hints = q.get("hints") or []
    item = {
        "your": value,
        "model": str(q.get("model") or "").strip(),
        "confusion": confusion,
        "ok": ok,
        "hits": hits,
        "min_hits": min_hits,
        "missing": ([] if ok else
                    [hints[i] for i in faltaron
                     if i < len(hints) and hints[i]]),
    }
    if ok and ai_ideas:
        # Badge del spec §6: la idea agregada con la cita del alumno.
        item["ai"] = {"ideas": ai_ideas}
    return item


def _corrige_rule(q, value, engine):
    """
    Corrección por MEDICIÓN: la regla del alumno contra el par de
    datasets del banco (spec B6 §6), con la misma ejecución doble que
    el camino de Entrenamiento (TP contra el ataque, FP contra el
    benigno). El texto no se compara — se corre.

    Nunca propaga excepción: una regla que no compila es una respuesta
    mala, no un 500 (docstring de `grade`). Y no se persiste el texto —
    sólo vuelve el resultado de la medición, como todo el subsistema.
    """
    stack = getattr(engine, "stack", "kql")
    try:
        r = sigma_steps.grade_rule(
            {"attack": q.get("attack"), "benign": q.get("benign"),
             "key": q.get("expect") or {}},
            "" if value is None else str(value), stack)
    except Exception as e:  # red de seguridad: ver docstring de grade()
        return {"your": value, "model": "", "ok": False,
                "problems": [i18n_msg.tr("srv.exam.rule.failed", e=e)]}

    problemas = []
    if not r["passed"]:
        min_tp = (q.get("expect") or {}).get("min_tp", 1)
        problemas.append(
            f"TP {r['tp']} (minimo {min_tp}) y FP {r['fp']} "
            f"(maximo {r['fp_limit']})")
    return {
        "your": value,
        "model": "",
        "ok": bool(r["passed"]),
        "tp": r["tp"],
        "fp": r["fp"],
        "fp_limit": r["fp_limit"],
        "problems": problemas,
    }


def _valide_mezcla(bloque, preguntas):
    """
    La mezcla que el bloque declara: 4 + 4 + 2 en B0..B5, y 3 + 3 +
    2 rule + 2 en B6 (spec B6 §6).

    Sin excepciones: diez preguntas con la proporción cambiada dejarían
    un tipo sin representar en el examen — el conteo solo no lo ve.
    """
    esperada = {t: MEZCLA.get(bloque, MEZCLA_DEFAULT).get(t, 0)
                for t in KINDS}
    mezcla = {t: sum(1 for q in preguntas
                     if isinstance(q, dict) and q.get("type") == t)
              for t in KINDS}
    if mezcla != esperada:
        tra = ", ".join(f"{mezcla[t]} {t}" for t in KINDS)
        pide = " + ".join(f"{esperada[t]} {t}" for t in KINDS
                          if esperada.get(t))
        return [f"{bloque}: mezcla {tra}; se esperan {pide}"]
    return []


def _valide_pregunta(bloque, q, vistos):
    """La forma de una pregunta según su tipo, más lo que comparten."""
    if not isinstance(q, dict):
        return [f"{bloque}: pregunta sin forma ({q!r})"]

    qid = str(q.get("id") or "?")
    if qid in vistos:
        return [f"id duplicado: {qid} ({vistos[qid]} y {bloque})"]
    vistos[qid] = bloque

    problemas = []
    tipo = q.get("type")
    if tipo not in KINDS:
        # Sin tipo no hay cómo leer el resto, pero el problema se nombra
        # igual: "tipo" y el id, para que se encuentre con buscar.
        problemas.append(
            f"{bloque}/{qid}: tipo {tipo!r}, se espera mc|query|text|rule")
    elif tipo == "mc":
        problemas += _valide_mc(qid, q)
    elif tipo == "query":
        problemas += _valide_query(qid, q)
    elif tipo == "rule":
        problemas += _valide_rule(qid, q)
    else:
        problemas += _valide_text(qid, q)

    if not q.get("why"):
        # `why` es lo que ve el alumno en la corrección: sin él, la
        # pregunta corrige pero no enseña.
        problemas.append(f"{qid}: falta why")

    problemas += _valide_ficha(bloque, qid, q)

    if "scaffold" in q:
        # El andamiaje revela pistas y en un examen no las hay.
        problemas.append(f"{qid}: una pregunta de examen no puede traer scaffold")

    if "variant" in q:
        problemas += _valide_variante(qid, q, tipo)

    return problemas


def _valide_mc(qid, q):
    """question + options (>= 2) + answer como índice dentro de options."""
    problemas = []
    if not q.get("question"):
        problemas.append(f"{qid}: una mc necesita question")
    opciones = q.get("options")
    if not isinstance(opciones, list) or len(opciones) < 2:
        problemas.append(f"{qid}: options necesita al menos 2 opciones")
    elif not isinstance(q.get("answer"), int) or \
            not 0 <= q["answer"] < len(opciones):
        problemas.append(
            f"{qid}: answer fuera de options (answer={q.get('answer')!r})")
    return problemas


def _valide_ficha(bloque, qid, q):
    """
    `ficha`: qué fichas repasa el alumno si falla (A-38), por id.

    Tiene que existir y ser de ESTE bloque o de uno anterior: mandar a
    repasar una ficha que el alumno todavía no vio es mandarlo a un lugar
    donde no estuvo.
    """
    ids = q.get("ficha")
    if not isinstance(ids, list) or not ids \
            or any(not isinstance(i, str) or not i for i in ids):
        return [f"{qid}: falta ficha (lista de ids de las fichas que se "
                f"repasan si la respuesta falla)"]
    try:
        todas = fichas()
    except (OSError, yaml.YAMLError) as e:
        return [f"{qid}: no se pudo leer blocks.yaml para validar ficha ({e})"]
    problemas = []
    for i in ids:
        f = todas.get(i)
        if f is None:
            problemas.append(
                f"{qid}: la ficha {i!r} no existe (o no está en ningún "
                f"bloque de blocks.yaml)")
        elif bloque in BLOCKS and BLOCKS.index(f["block"]) > BLOCKS.index(bloque):
            problemas.append(
                f"{qid}: la ficha {i} es de {f['block']}, después del "
                f"examen de {bloque}: no se puede mandar a repasar algo "
                f"que todavía no se vio")
    return problemas


def _valide_query(qid, q):
    """task + un expect que el motor entiende + solución en los dos stacks."""
    problemas = []
    if not q.get("task"):
        problemas.append(f"{qid}: una query necesita task")
    problemas += _valide_expect(qid, q.get("expect"))
    sol = q.get("solution")
    if not isinstance(sol, dict) or any(
            not isinstance(sol.get(s), str) or not sol[s].strip()
            for s in ("kql", "spl")):
        problemas.append(
            f"{qid}: la query necesita solution con kql y spl (se muestra "
            f"al corregir, en el lenguaje del alumno)")
    return problemas


def _valide_expect(qid, expect):
    """
    Sólo claves que track.check_expectation entiende, y nunca vacío.

    Un expect vacío pasaría toda corrección: el alumno respondería
    cualquier cosa y saldría aprobado.
    """
    if not isinstance(expect, dict) or not expect:
        return [f"{qid}: expect vacio"]
    extra = sorted(set(expect) - EXPECT_KEYS)
    if extra:
        return [f"{qid}: expect con claves que check_expectation no "
                f"entiende: {extra}"]
    return []


def _valide_rule(qid, q):
    """
    task + par de datasets + expect de medición + su variante.

    A diferencia de las demás formas, acá no se lee texto: la regla se
    corre dos veces (contra el ataque y contra el benigno) y lo que
    manda es el TP/FP que devuelve `measure`. Sin los dos dirs no hay
    qué medir, sin el expect no hay umbral, y sin variante el examen
    final mandaría exactamente la misma medición que el de módulo.
    """
    problemas = []
    if not q.get("task"):
        problemas.append(f"{qid}: una regla necesita task")

    attack, benign = q.get("attack"), q.get("benign")
    if not isinstance(attack, str) or not attack \
            or not isinstance(benign, str) or not benign:
        problemas.append(
            f"{qid}: la forma rule necesita attack y benign "
            "(dirs bajo sigma-datasets)")
    else:
        problemas += sigma_steps._dataset_problems(qid, q)

    problemas += _valide_expect_rule(qid, q.get("expect"))

    if "variant" not in q:
        problemas.append(
            f"{qid}: la forma rule exige variant obligatoria "
            "(el final no puede repetir la base)")
    return problemas


def _valide_expect_rule(qid, expect):
    """
    `min_tp` y `max_fp`, enteros: son el umbral de la medición.

    Las claves de las queries (rows/columnas) no aplican acá — una regla
    no se corrige contra una tabla — y una clave inventada quedaría sin
    efecto en silencio, que es el peor modo de fallar para el alumno.
    """
    if not isinstance(expect, dict) or not expect:
        return [f"{qid}: expect vacio"]
    extra = sorted(set(expect) - {"min_tp", "max_fp"})
    if extra:
        return [f"{qid}: expect de rule con claves que la medicion no "
                f"entiende: {extra}"]
    faltan = sorted({"min_tp", "max_fp"} - set(expect))
    if faltan:
        return [f"{qid}: expect de rule sin {faltan}"]
    malos = [f"{k}={expect[k]!r}" for k, minimo in (("min_tp", 1),
                                                    ("max_fp", 0))
             if not isinstance(expect[k], int) or isinstance(expect[k], bool)
             or expect[k] < minimo]
    if malos:
        return [f"{qid}: expect de rule {', '.join(malos)}: tienen que "
                f"ser enteros (min_tp >= 1, max_fp >= 0)"]
    return []


def _valide_text(qid, q):
    """task + keywords (grupos de sinónimos) + min_hits dentro del rango."""
    problemas = []
    if not q.get("task"):
        problemas.append(f"{qid}: una escritura libre necesita task")

    keywords = q.get("keywords")
    if not isinstance(keywords, list) or not keywords:
        problemas.append(f"{qid}: keywords sin grupos de sinonimos")
        return problemas
    if any(not isinstance(g, list) or not g for g in keywords):
        problemas.append(f"{qid}: keywords con grupos vacios")

    problemas += _valide_hints(qid, q)
    problemas += text_match.problemas_confusiones(
        qid, q.get("confusions"), q.get("model"))

    min_hits = q.get("min_hits")
    if min_hits is None:
        return problemas
    if not isinstance(min_hits, int) or isinstance(min_hits, bool):
        problemas.append(f"{qid}: min_hits {min_hits!r} no es un numero")
    elif min_hits > len(keywords):
        problemas.append(
            f"{qid}: min_hits {min_hits} sobre {len(keywords)} grupos")
    elif min_hits < 1:
        problemas.append(f"{qid}: min_hits {min_hits} debe ser al menos 1")
    return problemas


def _valide_hints(qid, q):
    """
    `hints`: una frase por grupo de `keywords`, en el mismo orden. Es lo
    que se muestra cuando falta esa idea. Y ningún grupo puede estar
    hecho sólo de palabras del enunciado: `text_match` no las cuenta, así
    que nadie podría alcanzarlo (el enunciado de la variante también).
    """
    keywords = q.get("keywords")
    problemas = []
    hints = q.get("hints")
    if not isinstance(hints, list) or len(hints) != len(keywords) \
            or any(not isinstance(h, str) or not h.strip() for h in hints):
        problemas.append(
            f"{qid}: hints tiene que ser una frase por grupo de keywords "
            f"({len(keywords)} grupos)")
    for texto in (q.get("task"), (q.get("variant") or {}).get("task")):
        if not texto:
            continue
        for n, grupo in enumerate(keywords, 1):
            if isinstance(grupo, list) and grupo \
                    and not text_match.grupo_alcanzable(grupo, texto):
                problemas.append(
                    f"{qid}: el grupo {n} de keywords repite el enunciado "
                    f"y nadie podría alcanzarlo")
    return problemas


def _valide_variante(qid, q, tipo):
    """
    La variante es una hermana de su base, no una pregunta aparte.

    Hereda `why` (por eso no lo declara) y sólo puede cambiar el enunciado:
    mismo tipo, misma clave principal, ninguna pista de andamiaje. Si no,
    el examen final mandaría una pregunta distinta a la que se corrigió.
    """
    variante = q.get("variant")
    if variante is None:
        return []
    if not isinstance(variante, dict):
        return [f"{qid}: variante no es un mapa"]

    problemas = []
    tipo_variante = variante.get("type", tipo)
    if tipo_variante != tipo:
        problemas.append(
            f"{qid}: variante declarada con otro tipo que su base")

    clave = CLAVE_PRINCIPAL.get(tipo_variante)
    if clave and clave not in variante:
        problemas.append(f"{qid}: variante sin la clave principal de su tipo")

    if "scaffold" in variante:
        problemas.append(f"{qid}: una variante no puede traer scaffold")

    if "why" in variante:
        problemas.append(f"{qid}: la variante hereda why de su base")

    # La forma de la variante se chequea igual que la de la base, pero
    # sólo lo que la variante declara: lo demás lo aporta la base.
    if tipo_variante == "mc":
        problemas += _valide_mc(qid, variante)
    elif tipo_variante == "query" and "expect" in variante:
        problemas += _valide_expect(qid, variante["expect"])
    elif tipo_variante == "text" and "keywords" in variante:
        problemas += _valide_text(qid, variante)
    elif tipo_variante == "text":
        # La variante hereda las confusiones: su model tampoco puede caer.
        problemas += text_match.problemas_confusiones(
            qid, q.get("confusions"), variante.get("model"))
    elif tipo_variante == "rule":
        # La variante cambia el PAR de datasets (y por eso trae sus dos
        # dirs): con el mismo par sería la misma medición y el final no
        # probaría nada distinto. El expect lo hereda de la base — si
        # lo declara igual, se valida igual.
        faltan = [k for k in ("attack", "benign") if not variante.get(k)]
        if faltan:
            problemas.append(
                f"{qid}: la variante rule declara task + attack + benign")
        else:
            problemas += sigma_steps._dataset_problems(
                qid, {**q, **variante})
        if "expect" in variante:
            problemas += _valide_expect_rule(qid, variante["expect"])

    return problemas
