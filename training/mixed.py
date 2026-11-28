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

import re
from pathlib import Path

import yaml

YAML_PATH = Path(__file__).resolve().parent / "mixed-exercises.yaml"

SECCIONES = ["scenarios", "records", "phishing", "terminal"]

# Cantidades mínimas de la spec §2.5 (la cadena de terminal se exige
# desde la Task 3, cuando existe contenido).
CANTIDADES = {"scenarios": 7, "records": 7, "phishing": 6}

TECNICAS = ["urgencia", "autoridad", "prueba social", "premio", "miedo",
            "personalización"]

# Nada de esto puede salir en el catálogo público (spec §3.4).
# `technique` también: es la respuesta del junior en phishing.
FUGA = {"answer", "suspicious", "teach", "ref", "goal_check", "fs",
        "technique"}


def load():
    """
    mixed-exercises.yaml validado (dict interior `mixed_exercises`).
    ValueError con todos los errores si el contenido no valida.
    """
    try:
        raw = yaml.safe_load(YAML_PATH.read_text(encoding="utf-8"))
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
    cantidades mínimas y forma por tipo (spec §3.1). Task 3 agrega las
    reglas de la cadena terminal y del FS.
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
            if tec not in str(elegida).lower():
                errs.append(f"{e.get('id')}: la opción correcta "
                            f"({elegida!r}) no nombra la técnica "
                            f"{tec!r}.")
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


def grade_text(item, text):
    """
    Corrige el modo AVANZADO sin opciones (escenario y phishing):
    grupos de palabras clave — cada grupo es una lista de sinónimos
    (se acepta cualquiera) y se exigen TODOS los grupos.
    Case-insensitive y sin acentos (_norm). KISS: sin LLM, testeable.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text debe ser una respuesta no vacía (str).")
    grupos = ((item.get("advanced") or {}).get("answer")) or []
    if not isinstance(grupos, list) or not grupos:
        raise ValueError("el ejercicio no tiene respuesta por grupos.")
    t = _norm(text)
    correct = all(any(_norm(w) in t for w in g) for g in grupos)
    return {"correct": correct, "teach": item.get("teach") or ""}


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
