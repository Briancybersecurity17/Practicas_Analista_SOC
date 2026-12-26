"""
Motor puro de «Ejercicios mixtos» (spec 2026-11-28, §3.2).

QUÉ GUARDA Y POR QUÉ
────────────────────
Los 20 ejercicios globales de la tarjeta 11 (7 escenarios, 7 registros,
6 phishing) más la cadena de niveles de terminal Linux con FS falso
(formato Bandit), sus cuatro jueces y el progreso propio en
`academia.json` bajo las claves `mixed` y `mixed_chain`.

Acá NO hay HTTP, HTML ni estado global: funciones con contrato exacto.
Los endpoints (console/server.py) y la UI (console/shell.js) son
wrappers delgados sobre estas — si algún día cambia una regla de
corrección, la consola y la CLI cambian juntas.

DOS REGLAS DE ORO (spec §3.4-3.5 y §2.4)
─────────────────────────────────────────
1. El catálogo público NUNCA trae `answer`, `suspicious`, `teach`,
   `goal_check`, `ref` ni el FS: `public_view()` los elimina antes de
   que el JSON salga del servidor.
2. La terminal corre server-side: la whitelist de comandos y el FS del
   nivel viven acá; el cliente sólo manda la línea escrita y pinta la
   salida que el juez devuelve.

EL PROGRESO VIVE EN SU PROPIO ARCHIVO
──────────────────────────────────────
`<perfil>/academia.json`, jamás `training.json` (calco de academy.py):
`solved` pegajoso, `first_try` sólo si acertó al primero, `solved_at`
ISO-8601 con Z.
"""

import base64
import json
import posixpath
import re
import shlex
from datetime import datetime, timezone
import sys
from pathlib import Path

import yaml

_ENGINE = Path(__file__).resolve().parent.parent / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)

import sigma_steps  # noqa: E402  (training/: jueces de Práctica Sigma)
import text_match  # noqa: E402  (training/: corrección por palabras clave)

YAML_PATH = Path(__file__).resolve().parent / "mixed-exercises.yaml"

SECCIONES = ["scenarios", "records", "phishing", "terminal", "rules"]

# Cantidades mínimas de la spec: las cuatro listas a 15 (Task 1 subió
# escenarios/records/phishing; Task 3 llevó la cadena a 15 niveles) y
# la 5ª sección «Práctica Sigma» también a 15 (spec B6 §7).
CANTIDADES = {"scenarios": 15, "records": 15, "phishing": 15,
              "terminal": 15, "rules": 15}

TECNICAS = ["urgencia", "autoridad", "prueba social", "premio", "miedo",
            "personalización"]
# `technique` es un id (no se traduce): en la copia en inglés, la opción
# correcta nombra la técnica con su nombre en inglés.
TECNICAS_EN = {"urgencia": "urgency", "autoridad": "authority",
               "prueba social": "social proof", "premio": "prize",
               "miedo": "fear", "personalización": "personalization"}

# Whitelist de la terminal (spec §2.4): sólo esto se ejecuta server-side.
# 17 comandos: los 12 de la ronda anterior + base64, cut, sort, uniq y tr
# (spec 2026-11-30 §2.4), que son los que juzgan los niveles mx-t6..t14.
COMANDOS = ["ls", "cd", "pwd", "cat", "grep", "find", "head", "tail",
            "wc", "file", "strings", "echo", "base64", "cut", "sort",
            "uniq", "tr"]

# Ni pipes, ni redirección, ni comodines: se rechazan antes de parsear.
METACARACTERES = "|><;&`*?$\n\r"

# Progreso (spec §5): `mixed` para los ejercicios de lista, la cadena
# de terminal en su clave propia `mixed_chain` y Práctica Sigma en
# `mixed_rules` (spec B6 §7) — el modo "rule" es el registro del
# intento, no un andamiaje: junior/advanced viaja en el payload.
MODOS = ("junior", "advanced", "terminal", "rule")
CADENA = "mx-t"

_OCTAL = re.compile(r"[0-7]{3,4}\Z")

# Nada de esto puede salir en el catálogo público (spec §3.4).
# `technique` también: es la respuesta del junior en phishing.
# `key`/`reference_rule`/`attack`/`benign`: la clave y la solución
# medida de Práctica Sigma (spec B6 §7 — las dos reglas de oro).
FUGA = {"answer", "suspicious", "teach", "ref", "goal_check", "fs",
        "technique", "key", "reference_rule", "attack", "benign",
        "confusions", "model"}

# Sesiones de la terminal (FS de arranque + cwd por nivel). Sólo en
# memoria: si se recarga a mitad de nivel, se re-empezá (spec §3.5).
_SESSIONS = {}


def load():
    """
    mixed-exercises.yaml validado (dict interior `mixed_exercises`).
    ValueError con todos los errores si el contenido no valida.
    """
    try:
        raw = load_content_yaml(YAML_PATH)
    except OSError as e:
        raise ValueError(f"mixed-exercises.yaml ilegible: {e}")
    doc = (raw or {}).get("mixed_exercises") if isinstance(raw, dict) else None
    if not isinstance(doc, dict):
        raise ValueError("mixed-exercises.yaml: falta 'mixed_exercises'.")
    errs = validate(doc)
    if errs:
        raise ValueError("\n".join(errs))
    return doc


def validate(doc):
    """
    [] = doc válido; si no, un error en español por problema encontrado.

    Task 1: forma (claves de sección, tipos, IDs únicos). Task 2:
    cantidades mínimas y forma por tipo (spec §3.1) y los títulos de
    cada tarjeta (no vacíos, únicos, sin `ref` = anti-spoiler). Task 3
    agrega las reglas de la cadena terminal y del FS.
    """
    if not isinstance(doc, dict):
        return ["el doc no es un dict."]

    errs = []
    if not isinstance(doc.get("title"), str) or not doc["title"].strip():
        errs.append("'title' falta o está vacío.")

    for sec in SECCIONES:
        if sec not in doc:
            errs.append(f"falta la sección '{sec}'.")
        elif not isinstance(doc[sec], list):
            errs.append(f"'{sec}' debe ser una lista.")
    if errs:
        return errs

    ids = [e.get("id") for sec in SECCIONES for e in doc[sec]
           if isinstance(e, dict)]
    vistos = set()
    for i in ids:
        if not isinstance(i, str) or not i:
            errs.append("hay un ejercicio sin 'id'.")
        elif i in vistos:
            errs.append(f"id duplicado: {i}.")
        vistos.add(i)
    if errs:
        return errs

    for sec, minimo in CANTIDADES.items():
        if len(doc[sec]) < minimo:
            errs.append(f"'{sec}' necesita al menos {minimo} ejercicios "
                        f"(hay {len(doc[sec])}).")

    # Títulos: el rótulo de cada tarjeta («SITUACIÓN 1: …») viaja en el
    # catálogo público (spec §3.4) y tiene que nombrar el contenido SIN
    # spoilers: no vacío, único entre las 60 tarjetas y sin ningún `ref`
    # de ninguna ficha adentro — el listado no revela de qué ataque se
    # trata antes de que el alumno responda.
    refs = {e.get("ref") for sec in SECCIONES for e in doc[sec]
            if isinstance(e, dict) and isinstance(e.get("ref"), str)}
    vistos_t = set()
    for sec in SECCIONES:
        for e in doc[sec]:
            if not isinstance(e, dict):
                continue
            eid, t = e.get("id"), e.get("title")
            if not isinstance(t, str) or not t.strip():
                errs.append(f"{eid}: 'title' falta o está vacío.")
                continue
            if t in vistos_t:
                errs.append(f"title repetido: {t!r} ({eid}).")
            vistos_t.add(t)
            for r in refs:
                if r.lower() in t.lower():
                    errs.append(f"{eid}: el title nombra el ref {r!r} "
                                f"(anti-spoiler).")
                    break

    for e in doc["scenarios"]:
        errs += _val_base(e, "escenario")
        errs += _val_junior(e)
        errs += _val_grupos(e)
    for e in doc["records"]:
        errs += _val_base(e, "registro")
        errs += _val_junior(e)
        errs += _val_log(e)
    for e in doc["phishing"]:
        errs += _val_junior(e)
        errs += _val_grupos(e)
        errs += _val_email(e)
        if not (e.get("teach") or "").strip():
            errs.append(f"{e.get('id')}: 'teach' vacío.")
        tec = e.get("technique")
        if tec not in TECNICAS:
            errs.append(f"{e.get('id')}: technique '{tec}' fuera de la "
                        f"lista cerrada de {TECNICAS}.")
        else:
            j = e.get("junior") or {}
            opts = j.get("options") or []
            ans = j.get("answer")
            elegida = opts[ans] if (type(ans) is int
                                    and 0 <= ans < len(opts)) else ""
            nombra = str(elegida).lower()
            if tec not in nombra and TECNICAS_EN[tec] not in nombra:
                errs.append(f"{e.get('id')}: la opción correcta "
                            f"({elegida!r}) no nombra la técnica "
                            f"{tec!r}.")
    for i, e in enumerate(doc["terminal"]):
        if not isinstance(e, dict):
            errs.append(f"terminal[{i}] no es un dict.")
            continue
        esperado = f"{CADENA}{i}"
        if e.get("id") != esperado:
            errs.append(f"terminal[{i}]: id {e.get('id')!r} debería ser "
                        f"{esperado!r} (cadena ordenada sin huecos, T0 "
                        f"primero).")
        errs += _val_nivel(e)
    for e in doc["rules"]:
        if not isinstance(e, dict):
            errs.append("rules: hay un ejercicio que no es un dict.")
            continue
        errs += _val_rules(e)
    return errs


def _val_base(e, tipo):
    errs = []
    if not isinstance(e.get("ref"), str) or not (e.get("ref") or "").strip():
        errs.append(f"{e.get('id')}: '{tipo}' sin 'ref' (ficha que ejercita).")
    if tipo == "escenario" and not (e.get("context") or "").strip():
        errs.append(f"{e.get('id')}: 'context' vacío.")
    if not (e.get("teach") or "").strip():
        errs.append(f"{e.get('id')}: 'teach' vacío.")
    return errs


def _val_junior(e):
    errs = []
    j = e.get("junior")
    if not isinstance(j, dict):
        return [f"{e.get('id')}: falta 'junior'."]
    if not (j.get("question") or "").strip():
        errs.append(f"{e.get('id')}: 'junior.question' vacío.")
    opts = j.get("options")
    if not isinstance(opts, list) or len(opts) != 4:
        errs.append(f"{e.get('id')}: junior necesita exactamente 4 options.")
    ans = j.get("answer")
    if type(ans) is not int or not (isinstance(opts, list)
                                    and 0 <= ans < len(opts)):
        errs.append(f"{e.get('id')}: junior.answer fuera de rango.")
    return errs


def _val_grupos(e):
    """Respuesta por grupos de sinónimos del avanzado (spec §2.4)."""
    a = e.get("advanced")
    if not isinstance(a, dict):
        return [f"{e.get('id')}: falta 'advanced'."]
    errs = []
    if not (a.get("question") or "").strip():
        errs.append(f"{e.get('id')}: 'advanced.question' vacío.")
    grupos = a.get("answer")
    if (not isinstance(grupos, list) or not grupos
            or not all(isinstance(g, list) and g
                       and all(isinstance(w, str) and w.strip() for w in g)
                       for g in grupos)):
        errs.append(f"{e.get('id')}: advanced.answer debe ser una lista "
                    f"no vacía de grupos de sinónimos.")
    errs += text_match.problemas_confusiones(
        e.get("id"), a.get("confusions"), a.get("model"))
    return errs


def _val_log(e):
    errs = []
    log = e.get("log")
    if not isinstance(log, list) or not (8 <= len(log) <= 14):
        errs.append(f"{e.get('id')}: 'log' debe tener de 8 a 14 líneas.")
        return errs
    sus = e.get("suspicious")
    if (not isinstance(sus, list) or len(sus) != 1
            or type(sus[0]) is not int or not (0 <= sus[0] < len(log))):
        errs.append(f"{e.get('id')}: 'suspicious' debe ser 1 índice dentro "
                    f"del log.")
    return errs


def _val_email(e):
    em = e.get("email")
    if not isinstance(em, dict):
        return [f"{e.get('id')}: falta 'email'."]
    vacios = [k for k in ("from", "to", "subject", "body")
              if not isinstance(em.get(k), str) or not em[k].strip()]
    if vacios:
        return [f"{e.get('id')}: email con campos vacíos: {vacios}."]
    return []


def _ruta_ok(p):
    """Ruta absoluta de FS sin traversal: ni relativa ni con '..'."""
    return isinstance(p, str) and p.startswith("/") and ".." not in p.split("/")


def _val_nivel(e):
    """
    Nivel de la cadena (spec §3.1): objetivo Bandit + pista `commands`
    ⊆ whitelist, FS declarativo sin traversal, `goal_check` apuntando a
    un path que existe y teach presente.
    """
    errs = []
    eid = e.get("id")
    if not isinstance(e.get("goal"), str) or not e["goal"].strip():
        errs.append(f"{eid}: 'goal' vacío.")
    if not isinstance(e.get("teach"), str) or not e["teach"].strip():
        errs.append(f"{eid}: 'teach' vacío.")
    cmds = e.get("commands")
    if not isinstance(cmds, list) or not cmds:
        errs.append(f"{eid}: 'commands' debe ser una lista no vacía.")
    else:
        for c in cmds:
            if not isinstance(c, str) or not c.split():
                errs.append(f"{eid}: pista 'commands' inválida: {c!r}.")
            elif c.split()[0] not in COMANDOS:
                errs.append(f"{eid}: pista {c!r} usa un comando fuera de "
                            f"la whitelist.")
    fs = e.get("fs")
    if not isinstance(fs, dict):
        errs.append(f"{eid}: falta 'fs'.")
        return errs
    entries = fs.get("entries")
    if not isinstance(entries, list) or not entries:
        errs.append(f"{eid}: 'fs.entries' debe ser una lista no vacía.")
        return errs
    rutas, dirs = {}, set()
    for n, x in enumerate(entries):
        if not isinstance(x, dict):
            errs.append(f"{eid}: fs.entries[{n}] no es un dict.")
            continue
        p = x.get("path")
        if not _ruta_ok(p):
            errs.append(f"{eid}: ruta {p!r} debe ser absoluta y sin "
                        f"'..'.")
            continue
        if p in rutas:
            errs.append(f"{eid}: ruta duplicada {p}.")
        rutas[p] = x
        if x.get("type") not in ("dir", "file"):
            errs.append(f"{eid}: type {x.get('type')!r} desconocido en "
                        f"{p}.")
        elif x["type"] == "dir":
            dirs.add(p)
        for k in ("user", "group"):
            if not isinstance(x.get(k), str) or not x[k].strip():
                errs.append(f"{eid}: '{k}' vacío en {p}.")
        if not (_OCTAL.match(x.get("mode"))
                if isinstance(x.get("mode"), str) else False):
            errs.append(f"{eid}: mode {x.get('mode')!r} no es octal en "
                        f"{p}.")
        tam, cont = x.get("size"), x.get("content")
        if tam is not None and (type(tam) is not int or tam < 0):
            errs.append(f"{eid}: size {tam!r} inválido en {p}.")
        if "content" in x:
            if not isinstance(cont, str):
                errs.append(f"{eid}: content no es texto en {p}.")
            elif (type(tam) is int
                    and tam != len(cont.encode("utf-8"))):
                errs.append(f"{eid}: size {tam} no coincide con los "
                            f"{len(cont.encode('utf-8'))} bytes de {p}.")
        elif x.get("type") == "file":
            errs.append(f"{eid}: archivo {p} sin 'content'.")
    cwd = fs.get("cwd")
    if not _ruta_ok(cwd):
        errs.append(f"{eid}: 'fs.cwd' debe ser una ruta absoluta sin "
                    f"'..'.")
    elif cwd not in dirs:
        errs.append(f"{eid}: 'fs.cwd' {cwd} no existe como directorio "
                    f"del FS.")
    gc = e.get("goal_check")
    if not isinstance(gc, dict):
        errs.append(f"{eid}: falta 'goal_check'.")
        return errs
    gf = gc.get("file")
    if not isinstance(gf, str) or gf not in rutas:
        errs.append(f"{eid}: goal_check.file {gf!r} no existe en el FS.")
    if not isinstance(gc.get("contains"), str) or not gc["contains"].strip():
        errs.append(f"{eid}: goal_check.contains vacío.")
    return errs


def _val_rules(e):
    """Forma de la 5ª sección «Práctica Sigma» (spec B6 §7).

    write/fix: par de datasets sano (lo que `measure` exige en
    runtime), `reference_rule` medida y `key` {min_tp, max_fp} con
    enteros. decision: `key` {action, keywords} como en B6. Los tres
    modos: teach, scaffold S1 (pista) y S2 (plantilla del modo
    junior). La clave JAMÁS viaja en `public_view` (FUGA).
    """
    errs = []
    iid = e.get("id")
    modo = e.get("mode")
    if modo not in ("write", "fix", "decision"):
        errs.append(f"{iid}: mode {modo!r} fuera de "
                    "write/fix/decision.")
    if not (e.get("teach") or "").strip():
        errs.append(f"{iid}: 'teach' vacío.")
    sc = e.get("scaffold")
    if (not isinstance(sc, dict) or not str(sc.get("S1") or "").strip()
            or not str(sc.get("S2") or "").strip()):
        errs.append(f"{iid}: scaffold necesita S1 y S2 no vacíos.")
    key = e.get("key")
    if not isinstance(key, dict):
        errs.append(f"{iid}: falta 'key'.")
        return errs
    if modo in ("write", "fix"):
        if not (e.get("reference_rule") or "").strip():
            errs.append(f"{iid}: sin reference_rule (la solución "
                        "medida).")
        errs += sigma_steps._dataset_problems(iid, e)
        if type(key.get("min_tp")) is not int or key["min_tp"] < 1:
            errs.append(f"{iid}: key.min_tp debe ser un entero >= 1.")
        if type(key.get("max_fp")) is not int or key["max_fp"] < 0:
            errs.append(f"{iid}: key.max_fp debe ser un entero >= 0.")
    elif modo == "decision":
        if key.get("action") not in sigma_steps.ACTIONS:
            errs.append(f"{iid}: key.action fuera de "
                        f"{sigma_steps.ACTIONS}.")
        grupos = key.get("keywords")
        if (not isinstance(grupos, list) or not grupos
                or not all(isinstance(g, list) and g
                           and all(isinstance(w, str) and w.strip()
                                   for w in g)
                           for g in grupos)):
            errs.append(f"{iid}: key.keywords debe ser una lista no "
                        "vacía de grupos de sinónimos.")
        errs += text_match.problemas_confusiones(
            iid, key.get("confusions"), key.get("model"))
    return errs


def _norm(s):
    """Minúsculas, sin acentos, espacios colapsados (grade_text)."""
    s = str(s).lower()
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"),
                 ("ú", "u"), ("ü", "u"), ("ñ", "n")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def grade_choice(item, choice):
    """
    Corrige una respuesta Junior (opción múltiple) de cualquier tipo.
    ValueError con payload mal tipado (el endpoint lo traduce en 400).
    """
    junior = item.get("junior") or {}
    opts = junior.get("options") or []
    if type(choice) is not int or not (0 <= choice < len(opts)):
        raise ValueError("choice debe ser un índice de opción (int).")
    return {"correct": choice == junior.get("answer"),
            "teach": item.get("teach") or ""}


def grade_lines(item, line):
    """
    Corrige el modo AVANZADO de registros: el alumno marca la línea
    sospechosa del bloque (selección única, como las fichas).
    """
    log = item.get("log") or []
    if type(line) is not int or not (0 <= line < len(log)):
        raise ValueError("line debe ser un índice dentro del log (int).")
    sus = item.get("suspicious") or []
    return {"correct": bool(sus) and line == sus[0],
            "teach": item.get("teach") or ""}


def _texto_visible(item):
    """
    Lo que el alumno ya tiene a la vista en un ejercicio de texto: título,
    contexto, enunciado, correo y log. Una clave que está ahí no suma
    (text_match): copiar el enunciado no aprueba.
    """
    partes = [item.get("title"), item.get("context"),
              (item.get("advanced") or {}).get("question")]
    correo = item.get("email")
    if isinstance(correo, dict):
        partes += list(correo.values())
    log = item.get("log")
    if isinstance(log, list):
        partes += log
    return "\n".join(str(p) for p in partes if p)


def grade_text(item, text, otro=None):
    """
    Corrige el modo AVANZADO sin opciones (escenario y phishing):
    grupos de palabras clave — cada grupo es una lista de sinónimos
    (se acepta cualquiera) y se exigen TODOS los grupos.

    Semántica de `text_match` (la misma de los exámenes): minúsculas y
    sin acentos, la clave matchea al inicio de una palabra (`conten`
    matchea "contención"; `ir` ya no matchea "dirección"), y una clave que
    ya aparece en el texto visible del ejercicio no suma. KISS: sin LLM,
    testeable.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text debe ser una respuesta no vacía (str).")
    grupos = ((item.get("advanced") or {}).get("answer")) or []
    if not isinstance(grupos, list) or not grupos:
        raise ValueError("el ejercicio no tiene respuesta por grupos.")
    alcanzados, _ = text_match.grupos_alcanzados(
        text, grupos, visible=_texto_visible(item),
        otros=((otro or {}).get("advanced") or {}).get("answer"),
        otro_visible=_texto_visible(otro or {}))
    avanzado = item.get("advanced") or {}
    confusion = text_match.confusiones(
        text, avanzado.get("confusions"),
        ((otro or {}).get("advanced") or {}).get("confusions"))
    return {"correct": alcanzados == len(grupos) and not confusion,
            "confusion": confusion,
            "model": str(avanzado.get("model") or "").strip(),
            "teach": item.get("teach") or ""}


# ── Práctica Sigma: grade_rule / grade_decision (spec B6 §7) ────────────

def grade_rule(item, rule_text, stack="kql"):
    """
    Corrige una regla de write/fix con la ejecución doble del motor:
    contra el ataque (TP) y contra el corpus benigno (FP). Devuelve
    {passed, tp, fp, fp_limit, fp_sources} — SIEMPRE con medición,
    nunca con la clave del ejercicio (sigma_steps.grade_rule).

    SigmaError (regla que no compila) propaga: el endpoint la
    traduce a un error de formato, igual que la pestaña Regla.
    """
    return sigma_steps.grade_rule(item, rule_text, stack)


def grade_decision(item, action, justification, otro=None):
    """
    Corrige una decisión (detection/block/hunt/monitor): acción
    correcta vale 60, justificación con al menos ceil(grupos/2)
    grupos vale 40 (mismo motor que B6). Devuelve (score, notes).

    ValueError si la justificación tiene menos de 20 caracteres
    (el endpoint lo traduce en 400).
    """
    return sigma_steps.grade_decision(item, action, justification, otro)


# ── Terminal: sesiones + juez grade_cmd (spec §2.4, §3.2) ──────────────


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def reset_session(level_id=None):
    """
    Re-empezar la terminal (spec §3.5): borra el FS de sesión de un
    nivel — o de todos si no se pasa id. El endpoint lo llama al abrir
    la sección, así que una recarga re-inicia el nivel en su cwd inicial.
    """
    if level_id is None:
        _SESSIONS.clear()
    else:
        _SESSIONS.pop(level_id, None)


def _sesion(level, fs):
    sid = level.get("id") or "?"
    if sid not in _SESSIONS:
        inicial = fs.get("cwd") if isinstance(fs.get("cwd"), str) else "/"
        _SESSIONS[sid] = {"cwd": inicial, "home": inicial}
    return _SESSIONS[sid]


def _absoluta(arg, cwd):
    """Ruta absoluta: lo relativo se resuelve contra cwd y 'a/../b' se
    colapsa léxicamente (el FS declarado ya no contiene '..')."""
    return posixpath.normpath(arg if arg.startswith("/")
                              else posixpath.join(cwd, arg))


def _mapa(level):
    fs = level.get("fs") or {}
    return {x.get("path"): x for x in (fs.get("entries") or [])
            if isinstance(x, dict)}


def _hijos(mapa, path):
    """(ruta, entrada) de los hijos directos de un directorio, en orden."""
    fuera = [(p, x) for p, x in mapa.items()
             if p != path and posixpath.dirname(p) == path]
    return sorted(fuera)


def _bajo(mapa, path):
    """La ruta y todo lo que contiene, en orden de ruta (find)."""
    pref = path.rstrip("/") + "/"
    return sorted((p, x) for p, x in mapa.items()
                  if p == path or p.startswith(pref))


def _tamano(x):
    """Bytes: el `size` declarado si existe; si no, el contenido
    (los directorios, 4096 al estilo de un FS real)."""
    if type(x.get("size")) is int and x["size"] >= 0:
        return x["size"]
    cont = x.get("content")
    if isinstance(cont, str):
        return len(cont.encode("utf-8"))
    return 4096


def _permisos(x):
    """Modo octal → cadena tipo `ls -l` (drwxr-xr-x)."""
    m = x.get("mode")
    m = m if isinstance(m, str) and _OCTAL.match(m) else "644"
    bits = int(m, 8)
    cadena = "".join("rwx" if (bits >> b) & 1 else "-"
                     for b in (8, 7, 6, 5, 4, 3, 2, 1, 0))
    return ("d" if x.get("type") == "dir" else "-") + cadena


def _cmd_ls(argv, mapa, cwd):
    # `l` (largo) y `a` (todo, incluidos los ocultos) se acumulan: `-la`
    # anda igual que `-l -a`. Los dotfiles sólo se listan con `-a`
    # (spec 2026-11-30 §2.4: `ls` solo no los muestra).
    largo, todos, rutas = False, False, []
    for a in argv[1:]:
        if a.startswith("-") and a != "-":
            for ch in a[1:]:
                if ch == "l":
                    largo = True
                elif ch == "a":
                    todos = True
                else:
                    return f"ls: opción no soportada: -{ch}", cwd
        else:
            rutas.append(a)
    obj = _absoluta(rutas[0], cwd) if rutas else cwd
    if obj not in mapa:
        return f"ls: no existe: {obj}", obj
    if mapa[obj].get("type") == "file":
        return obj, obj
    lineas = []
    for p, x in _hijos(mapa, obj):
        nombre = posixpath.basename(p)
        if not todos and nombre.startswith("."):
            continue
        if largo:
            lineas.append(f"{_permisos(x)} {x.get('user')} "
                          f"{x.get('group')} {_tamano(x)} {nombre}")
        else:
            lineas.append(nombre)
    return "\n".join(lineas), obj


def _cmd_cd(argv, mapa, sesion):
    cwd = sesion["cwd"]
    destino = (_absoluta(argv[1], cwd) if len(argv) > 1
               else sesion["home"])
    if destino not in mapa or mapa[destino].get("type") != "dir":
        return f"cd: no existe el directorio: {destino}", destino
    sesion["cwd"] = destino
    return "", destino


def _cmd_cat(argv, mapa, cwd):
    args = argv[1:]
    if not args:
        return "cat: falta el archivo.", None
    obj = _absoluta(args[0], cwd)
    partes = []
    for a in args:
        p = _absoluta(a, cwd)
        if p not in mapa:
            return f"cat: {p}: No existe el archivo o el directorio", obj
        if mapa[p].get("type") == "dir":
            return f"cat: {p}: Es un directorio", obj
        partes.append(mapa[p].get("content") or "")
    return "".join(partes), obj


def _cmd_grep(argv, mapa, cwd):
    args, banderas = list(argv[1:]), set()
    while args and args[0].startswith("-"):
        f = args.pop(0)
        if not f[1:] or set(f[1:]) - set("ric"):
            return f"grep: opción no soportada: {f}", None
        banderas |= set(f[1:])
    if not args:
        return "grep: falta el patrón.", None
    patron = args.pop(0)
    objetivos = args or [cwd]
    obj = _absoluta(objetivos[0], cwd)
    lineas, conteos = [], []
    for o in objetivos:
        p = _absoluta(o, cwd)
        if p not in mapa:
            return (f"grep: {p}: No existe el archivo o el directorio",
                    obj)
        es_dir = mapa[p].get("type") == "dir"
        if es_dir and "r" not in banderas:
            return f"grep: {p}: Es un directorio", obj
        if es_dir:
            pref = p.rstrip("/") + "/"
            archs = [(q, y) for q, y in mapa.items()
                     if y.get("type") == "file" and q.startswith(pref)]
        else:
            archs = [(p, mapa[p])]
        for q, y in archs:
            n = 0
            for ln in (y.get("content") or "").splitlines():
                hit = (patron.lower() in ln.lower()
                       if "i" in banderas else patron in ln)
                if hit:
                    if "c" in banderas:
                        n += 1
                    else:
                        lineas.append(f"{q}:{ln}" if es_dir else ln)
            if "c" in banderas:
                conteos.append((q, n))
    if "c" in banderas:
        # `grep -c` imprime sólo el número (GNU): una meta, un número;
        # varias, «ruta: número» por archivo.
        if len(conteos) == 1:
            return str(conteos[0][1]), obj
        return "\n".join(f"{q}: {n}" for q, n in conteos), obj
    return "\n".join(lineas), obj


def _pasa(x, filtros):
    """Aplica los filtros de find (-type f/d, -size Nc/Nk, -user)."""
    for tipo, valor in filtros:
        if tipo == "type":
            if x.get("type") != ("dir" if valor == "d" else "file"):
                return False
        elif tipo == "user":
            if x.get("user") != valor:
                return False
        else:
            tam = _tamano(x)
            if valor.endswith("c"):
                if tam != int(valor[:-1]):
                    return False
            elif -(-tam // 1024) != int(valor[:-1]):
                return False
    return True


def _cmd_find(argv, mapa, cwd):
    args, raiz, filtros = list(argv[1:]), None, []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-size", "-user", "-type"):
            if i + 1 >= len(args):
                return f"find: {a} necesita un valor.", None
            filtros.append((a[1:], args[i + 1]))
            i += 2
        elif a.startswith("-"):
            return f"find: opción no soportada: {a}", None
        else:
            if raiz is None:
                raiz = a
            i += 1
    for tipo, valor in filtros:
        if tipo == "type" and valor not in ("f", "d"):
            return f"find: tipo no soportado: {valor} (usá f o d).", None
        if tipo == "size" and not re.fullmatch(r"\d+[ck]", valor):
            return f"find: tamaño no soportado: {valor} (usá Nc o Nk).", None
    p0 = _absoluta(raiz, cwd) if raiz else cwd
    if p0 not in mapa:
        return f"find: no existe: {p0}", p0
    sal = [p for p, x in _bajo(mapa, p0) if _pasa(x, filtros)]
    return "\n".join(sal), p0


def _flag_n(args, default):
    """`-n N` o `-N` → (n, resto de args, error o None)."""
    n, resto, i = default, [], 0
    while i < len(args):
        a = args[i]
        if a == "-n":
            if i + 1 >= len(args):
                return None, resto, "-n necesita un valor."
            valor, i = args[i + 1], i + 2
        elif a.startswith("-") and a[1:].isdigit():
            valor, i = a[1:], i + 1
        elif a.startswith("-"):
            return None, resto, f"opción no soportada: {a}"
        else:
            resto.append(a)
            i += 1
            continue
        try:
            n = int(valor)
        except ValueError:
            return None, resto, f"cantidad no numérica: {valor!r}"
    return n, resto, None


def _cmd_head_tail(argv, mapa, cwd, cola):
    nombre = argv[0]
    n, resto, err = _flag_n(argv[1:], 10)
    if err:
        return f"{nombre}: {err}", None
    if not resto:
        return f"{nombre}: falta el archivo.", None
    obj = _absoluta(resto[0], cwd)
    if obj not in mapa:
        return f"{nombre}: {obj}: No existe el archivo o el directorio", obj
    if mapa[obj].get("type") == "dir":
        return f"{nombre}: {obj}: Es un directorio", obj
    lineas = (mapa[obj].get("content") or "").splitlines()
    if cola:
        trozo = lineas[len(lineas) - n:] if n > 0 else []
    else:
        trozo = lineas[:n] if n >= 0 else []
    return "\n".join(trozo), obj


def _cmd_wc(argv, mapa, cwd):
    solo_lineas, resto = False, []
    for a in argv[1:]:
        if a in ("-l", "--lines"):
            solo_lineas = True
        elif a.startswith("-"):
            return f"wc: opción no soportada: {a}", None
        else:
            resto.append(a)
    if not resto:
        return "wc: falta el archivo.", None
    obj = _absoluta(resto[0], cwd)
    if obj not in mapa:
        return f"wc: {obj}: No existe el archivo o el directorio", obj
    if mapa[obj].get("type") == "dir":
        return f"wc: {obj}: Es un directorio", obj
    cont = mapa[obj].get("content") or ""
    lineas = len(cont.splitlines())
    if solo_lineas:
        return f"{lineas} {obj}", obj
    return (f"{lineas} {len(cont.split())} "
            f"{len(cont.encode('utf-8'))} {obj}"), obj


def _cmd_file(argv, mapa, cwd):
    args = list(argv[1:])
    for a in args:
        if a.startswith("-"):
            return f"file: opción no soportada: {a}", None
    if not args:
        return "file: falta el archivo.", None
    obj = _absoluta(args[0], cwd)
    if obj not in mapa:
        return f"file: {obj}: No existe el archivo o el directorio", obj
    x = mapa[obj]
    if x.get("type") == "dir":
        return f"{obj}: directory", obj
    cont = x.get("content") or ""
    if not cont:
        tipo = "empty"
    elif all(ord(c) < 128 for c in cont):
        tipo = "ASCII text"
    else:
        tipo = "Unicode text, UTF-8"
    return f"{obj}: {tipo}", obj


def _cmd_strings(argv, mapa, cwd):
    args = [a for a in argv[1:] if not a.startswith("-")]
    if not args:
        return "strings: falta el archivo.", None
    obj = _absoluta(args[0], cwd)
    if obj not in mapa:
        return f"strings: {obj}: No existe el archivo o el directorio", obj
    if mapa[obj].get("type") == "dir":
        return f"strings: {obj}: Es un directorio", obj
    cont = mapa[obj].get("content") or ""
    corridas = re.findall(r"[ -~]{4,}", cont)
    return "\n".join(corridas), obj


def _cmd_base64(argv, mapa, cwd):
    """`base64 -d FILE` → el contenido decodificado (spec §2.4).
    Sólo decodificamos: sin `-d` no hay nada que juzgar, y un contenido
    que no es base64 da error claro, nunca un traceback."""
    args = list(argv[1:])
    decodificar = False
    rutas = []
    for a in args:
        if a in ("-d", "--decode"):
            decodificar = True
        elif a.startswith("-"):
            return f"base64: opción no soportada: {a}", None
        else:
            rutas.append(a)
    if not rutas:
        return "base64: falta el archivo.", None
    obj = _absoluta(rutas[0], cwd)
    if obj not in mapa:
        return f"base64: {obj}: No existe el archivo o el directorio", obj
    if mapa[obj].get("type") == "dir":
        return f"base64: {obj}: Es un directorio", obj
    if not decodificar:
        return (f"base64: {obj} sigue codificado — usá -d para "
                f"decodificarlo."), obj
    cont = mapa[obj].get("content") or ""
    try:
        crudo = base64.b64decode(cont.encode("ascii"), validate=True)
        return crudo.decode("utf-8"), obj
    except (ValueError, UnicodeError):
        return f"base64: {obj}: contenido inválido, no es base64 válido", obj


def _campos_cut(texto):
    """`-f` de cut: lista 1-based separada por comas → índices 0-based."""
    try:
        idx = [int(t) - 1 for t in texto.split(",")]
    except ValueError:
        return None
    return idx if idx and all(i >= 0 for i in idx) else None


def _cmd_cut(argv, mapa, cwd):
    """`cut -d SEP -f LISTA FILE` → los campos pedidos, uno por línea
    (spec §2.4): `-d` y `-f` obligatorios, campos 1-based."""
    sep, campos, rutas = None, None, []
    args = list(argv[1:])
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("-d"):
            resto = a[2:]
            if not resto:
                i += 1
                if i >= len(args):
                    return "cut: -d necesita el separador.", None
                resto = args[i]
            if len(resto) != 1:
                return f"cut: separador inválido: {resto}", None
            sep = resto
        elif a.startswith("-f"):
            resto = a[2:]
            if not resto:
                i += 1
                if i >= len(args):
                    return "cut: -f necesita los campos.", None
                resto = args[i]
            campos = _campos_cut(resto)
            if campos is None:
                return f"cut: campos inválidos: {resto}", None
        elif a.startswith("-"):
            return f"cut: opción no soportada: {a}", None
        else:
            rutas.append(a)
        i += 1
    if sep is None:
        return "cut: falta -d (el separador).", None
    if campos is None:
        return "cut: falta -f (los campos, 1-based).", None
    if not rutas:
        return "cut: falta el archivo.", None
    obj = _absoluta(rutas[0], cwd)
    if obj not in mapa:
        return f"cut: {obj}: No existe el archivo o el directorio", obj
    if mapa[obj].get("type") == "dir":
        return f"cut: {obj}: Es un directorio", obj
    cont = mapa[obj].get("content") or ""
    lineas = []
    for linea in cont.splitlines():
        partes = linea.split(sep)
        elegidos = [partes[i] if i < len(partes) else "" for i in campos]
        lineas.append("\t".join(elegidos))
    return "\n".join(lineas), obj


def _cmd_sort(argv, mapa, cwd):
    """`sort [-n] FILE` → las líneas en orden ascendente (spec §2.4)."""
    numerico, rutas = False, []
    for a in argv[1:]:
        if a in ("-n", "--numeric-sort"):
            numerico = True
        elif a.startswith("-"):
            return f"sort: opción no soportada: {a}", None
        else:
            rutas.append(a)
    if not rutas:
        return "sort: falta el archivo.", None
    obj = _absoluta(rutas[0], cwd)
    if obj not in mapa:
        return f"sort: {obj}: No existe el archivo o el directorio", obj
    if mapa[obj].get("type") == "dir":
        return f"sort: {obj}: Es un directorio", obj
    cont = mapa[obj].get("content") or ""
    lineas = cont.splitlines()
    if numerico:
        clave = lambda s: (0, float(re.match(r"-?\d+(\.\d+)?", s).group()))
        try:
            lineas.sort(key=clave)
        except (ValueError, AttributeError):
            lineas.sort()
    else:
        lineas.sort()
    return "\n".join(lineas), obj


def _cmd_uniq(argv, mapa, cwd):
    """`uniq [-d|-c] FILE` → las líneas consecutivas agrupadas, con el
    conteo GNU (`%7d `) si pide `-c` (spec §2.4)."""
    bandera, rutas = None, []
    for a in argv[1:]:
        if a in ("-d", "--repeated", "-c", "--count"):
            if bandera and bandera != a:
                return "uniq: no se combinan -d y -c.", None
            bandera = a
        elif a.startswith("-"):
            return f"uniq: opción no soportada: {a}", None
        else:
            rutas.append(a)
    if not rutas:
        return "uniq: falta el archivo.", None
    obj = _absoluta(rutas[0], cwd)
    if obj not in mapa:
        return f"uniq: {obj}: No existe el archivo o el directorio", obj
    if mapa[obj].get("type") == "dir":
        return f"uniq: {obj}: Es un directorio", obj
    cont = mapa[obj].get("content") or ""
    grupos = []
    for linea in cont.splitlines():
        if grupos and grupos[-1][0] == linea:
            grupos[-1][1] += 1
        else:
            grupos.append([linea, 1])
    salida = []
    for linea, n in grupos:
        if bandera == "-d" and n == 1:
            continue
        if bandera == "-c":
            salida.append(f"{n:>7} {linea}")
        else:
            salida.append(linea)
    return "\n".join(salida), obj


def _rango_tr(conjunto):
    """Expande los rangos de `tr` (`A-Za-z` → las 52 letras) → lista de
    caracteres, o None si el rango está mal escrito."""
    salida = []
    for m in re.finditer(r"[!-~]-[!-~]|[^-]", conjunto):
        trozo = m.group(0)
        if len(trozo) == 3:
            a, b = ord(trozo[0]), ord(trozo[2])
            if a > b:
                return None
            salida.extend(chr(c) for c in range(a, b + 1))
        else:
            salida.append(trozo)
    return salida


def _cmd_tr(argv, mapa, cwd):
    """`tr SET1 SET2 FILE` → el contenido con SET1 → SET2 (spec §2.4).
    Sin stdin: el archivo es el tercero, y los dos conjuntos tienen que
    tener la misma longitud (si no, `tr` real aborta)."""
    args = list(argv[1:])
    if len(args) != 3:
        return ("tr: uso: tr SET1 SET2 ARCHIVO (sin stdin en esta "
                "terminal)."), None
    s1, s2, ruta = args
    a1, a2 = _rango_tr(s1), _rango_tr(s2)
    if a1 is None or a2 is None:
        return f"tr: rango inválido: {s1} {s2}", None
    if len(a1) != len(a2):
        return "tr: los conjuntos deben tener la misma longitud.", None
    obj = _absoluta(ruta, cwd)
    if obj not in mapa:
        return f"tr: {obj}: No existe el archivo o el directorio", obj
    if mapa[obj].get("type") == "dir":
        return f"tr: {obj}: Es un directorio", obj
    cont = mapa[obj].get("content") or ""
    tabla = str.maketrans("".join(a1), "".join(a2))
    return cont.translate(tabla), obj


def _ejecutar(argv, mapa, sesion):
    """Corre un comando de la whitelist → (salida, objetivo del comando).
    El objetivo es la ruta con la que trabaja: clave para juzgar que el
    alumno se ocupó del archivo del goal."""
    cwd = sesion["cwd"]
    c = argv[0]
    if c == "ls":
        return _cmd_ls(argv, mapa, cwd)
    if c == "cd":
        return _cmd_cd(argv, mapa, sesion)
    if c == "pwd":
        return cwd, cwd
    if c == "cat":
        return _cmd_cat(argv, mapa, cwd)
    if c == "grep":
        return _cmd_grep(argv, mapa, cwd)
    if c == "find":
        return _cmd_find(argv, mapa, cwd)
    if c in ("head", "tail"):
        return _cmd_head_tail(argv, mapa, cwd, c == "tail")
    if c == "wc":
        return _cmd_wc(argv, mapa, cwd)
    if c == "file":
        return _cmd_file(argv, mapa, cwd)
    if c == "strings":
        return _cmd_strings(argv, mapa, cwd)
    if c == "base64":
        return _cmd_base64(argv, mapa, cwd)
    if c == "cut":
        return _cmd_cut(argv, mapa, cwd)
    if c == "sort":
        return _cmd_sort(argv, mapa, cwd)
    if c == "uniq":
        return _cmd_uniq(argv, mapa, cwd)
    if c == "tr":
        return _cmd_tr(argv, mapa, cwd)
    if c == "echo":
        return " ".join(argv[1:]), None
    return "", None  # inalcanzable: la whitelist ya filtró


def grade_cmd(level, command):
    """
    Juez de la terminal (spec §2.4 / §3.2): parsea contra la whitelist,
    simula el comando sobre el FS declarativo del nivel y devuelve
    {correct, output, teach}. Salidas CALCULADAS, nunca hardcodeadas.

    `correct` exige dos cosas: que la salida traiga el
    `goal_check.contains` y que el comando se haya ocupado del
    `goal_check.file` (trabajando sobre esa ruta o mostrándola en su
    salida) — así `echo` no zanja ningún nivel.

    ValueError con mensaje amigable ante payload inválido (fuera de la
    whitelist, pipes, redirección, comodines, línea mal escrita): el
    endpoint lo traduce en 400, nunca en traceback.
    """
    if not isinstance(level, dict):
        raise ValueError("level debe ser un nivel de la cadena.")
    fs, gc = level.get("fs"), level.get("goal_check")
    if not isinstance(fs, dict) or not isinstance(gc, dict):
        raise ValueError("el nivel no tiene 'fs' o 'goal_check'.")
    if not isinstance(command, str) or not command.strip():
        raise ValueError("comando vacío: escribí una línea.")
    if any(c in command for c in METACARACTERES):
        raise ValueError("la terminal no admite pipes (|), redirección "
                         "(>, <) ni comodines (*, ?, $, ;, &).")
    try:
        argv = shlex.split(command)
    except ValueError as e:
        raise ValueError(f"comando mal escrito: {e}")
    if not argv:
        raise ValueError("comando vacío: escribí una línea.")
    if argv[0] not in COMANDOS:
        raise ValueError(f"comando fuera de la whitelist — este "
                        f"ejercicio usa: {', '.join(COMANDOS)}.")
    mapa = _mapa(level)
    sesion = _sesion(level, fs)
    salida, objetivo = _ejecutar(argv, mapa, sesion)
    meta = gc.get("file") if isinstance(gc.get("file"), str) else None
    contiene = (gc.get("contains") if isinstance(gc.get("contains"), str)
                else "")
    envuelto = (objetivo is not None and meta is not None
                and (objetivo == meta or meta in salida))
    return {"correct": bool(contiene) and contiene in salida and envuelto,
            "output": salida, "teach": level.get("teach") or ""}


# ── Progreso: mixed + mixed_chain en academia.json (spec §5) ───────────


def _load_dir(profile_dir):
    p = Path(profile_dir) / "academia.json"
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _intento(e, correct):
    """Un intento con la semántica de la casa: `solved` pegajoso y
    `first_try` sólo si acertó al intento 1."""
    e["attempts"] = e.get("attempts", 0) + 1
    if correct and not e.get("solved"):
        e["solved"] = True
        e["solved_at"] = now()
        e["first_try"] = e["attempts"] == 1
    return e


def _desbloqueado(levels):
    """Niveles desbloqueados = 1 + prefijo resuelto desde mx-t0: un
    hueco mantiene el candado, no se saltea un nivel sin resolverlo."""
    n = 0
    while True:
        e = levels.get(f"{CADENA}{n}")
        if not isinstance(e, dict) or not e.get("solved"):
            break
        n += 1
    return n + 1


def record(profile_dir, item_id, mode, correct):
    """
    Un intento de `item_id` en `<perfil>/academia.json` y el progreso
    completo (calco del semáforo de academy.record):

    - mode junior/advanced → `mixed[item_id][mode]` (spec §5);
    - mode terminal        → `mixed_chain.levels[item_id]` con el
      `unlocked` derivado del prefijo resuelto;
    - mode rule            → `mixed_rules[item_id]` (Práctica Sigma,
      spec B6 §7): SIEMPRE en esta clave, sin dividir por el nivel
      de andamiaje junior/advanced.

    ValueError ante mode desconocido (el endpoint lo traduce en 400).
    Sólo se escribe `academia.json`: ni `training.json` ni las claves
    de fichas existentes se tocan.
    """
    if mode not in MODOS:
        raise ValueError(f"mode debe ser uno de {MODOS}.")
    if not isinstance(item_id, str) or not item_id:
        raise ValueError("item_id vacío.")
    base = Path(profile_dir)
    base.mkdir(parents=True, exist_ok=True)
    data = _load_dir(base)
    if mode == "terminal":
        chain = data.setdefault("mixed_chain", {})
        levels = chain.setdefault("levels", {})
        _intento(levels.setdefault(item_id, {"attempts": 0,
                                             "solved": False,
                                             "solved_at": None,
                                             "first_try": False}),
                 bool(correct))
        chain["unlocked"] = _desbloqueado(levels)
    elif mode == "rule":
        rules = data.setdefault("mixed_rules", {})
        _intento(rules.setdefault(item_id, {"attempts": 0,
                                            "solved": False,
                                            "solved_at": None,
                                            "first_try": False}),
                 bool(correct))
    else:
        mix = data.setdefault("mixed", {})
        e = mix.setdefault(item_id, {}).setdefault(
            mode, {"attempts": 0, "solved": False, "solved_at": None,
                   "first_try": False})
        _intento(e, bool(correct))
    (base / "academia.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data


def chain_state(profile_dir):
    """
    Estado de la cadena para el cliente (spec §2.3): los niveles con su
    progreso y `unlocked` derivado del prefijo consecutivo resuelto.
    """
    data = _load_dir(profile_dir)
    chain = data.get("mixed_chain")
    levels = chain.get("levels") if isinstance(chain, dict) else None
    levels = levels if isinstance(levels, dict) else {}
    return {"unlocked": _desbloqueado(levels), "levels": levels}


def progress(profile_dir):
    """Progreso del perfil completo (academia.json); {} si no existe."""
    return _load_dir(profile_dir)


def public_view(doc):
    """
    Catálogo strippado para el cliente (spec §3.4): elimina `answer`,
    `suspicious`, `teach`, `ref`, `goal_check`, `fs` y `technique` —
    el cliente recibe sólo lo que el alumno necesita ver o escribir.
    """
    return _santuario(doc)


def _santuario(v):
    if isinstance(v, dict):
        return {k: _santuario(x) for k, x in v.items() if k not in FUGA}
    if isinstance(v, list):
        return [_santuario(x) for x in v]
    return v
