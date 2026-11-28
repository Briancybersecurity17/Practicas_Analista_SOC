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

from pathlib import Path

import yaml

YAML_PATH = Path(__file__).resolve().parent / "mixed-exercises.yaml"

SECCIONES = ["scenarios", "records", "phishing", "terminal"]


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

    Task 1: forma (claves de sección, tipos, IDs únicos). Las reglas de
    contenido (cantidades, rangos, técnicas, cadena, FS) se agregan en
    las tareas siguientes.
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
    return errs


def public_view(doc):
    """
    Catálogo strippado para el cliente (spec §3.4): hoy sólo la forma;
    Task 2+ elimina `answer`, `suspicious`, `teach`, `ref`, `goal_check`
    y el FS de cada ejercicio.
    """
    out = {"title": doc.get("title", "")}
    for sec in SECCIONES:
        out[sec] = doc.get(sec) or []
    return out
