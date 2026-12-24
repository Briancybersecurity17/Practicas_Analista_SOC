# -*- coding: utf-8 -*-
"""Mensajes del backend en el idioma del usuario (spec i18n 2026-12-21).

El idioma llega en el header X-Lang y se fija con set_lang() al inicio
de CADA request (el HTTPServer es mono-hilo: un global alcanza, y el
set de cada request limpia cualquier fuga entre requests). Sin header o
con un idioma desconocido se responde en español, que es el
comportamiento de siempre — los clientes viejos no cambian.

tr() jamás lanza: clave faltante → la clave misma; formato roto → el
texto crudo. Una traducción no puede tumbar la app (spec §manejo de
errores). Los placeholders no seteados quedan a la vista como {nombre}.
"""
import json
from contextlib import contextmanager
from pathlib import Path

_LANG = "es"
_TABLE = None  # carga perezosa de strings.json


def set_lang(lang):
    """Sólo "en" es inglés; cualquier otra cosa (None, "fr") → es."""
    global _LANG
    _LANG = "en" if lang == "en" else "es"


def get_lang():
    return _LANG


@contextmanager
def otro_idioma():
    """Fija el otro idioma mientras dura el bloque."""
    previo = _LANG
    set_lang("es" if previo == "en" else "en")
    try:
        yield
    finally:
        set_lang(previo)


def reply_language_note():
    """Aviso para el system prompt de la IA que le habla al alumno: en
    inglés, que responda en inglés; en castellano, nada (los prompts ya
    están en castellano). Los datos del caso siguen en castellano."""
    if _LANG != "en":
        return ""
    return ("\n\nIMPORTANT: the student is using the app in English. Write your "
            "whole answer in English. Keep log lines, commands, hostnames, "
            "account names and quoted evidence exactly as they appear.")


def _load():
    global _TABLE
    if _TABLE is None:
        path = (Path(__file__).resolve().parent.parent
                / "console" / "i18n" / "strings.json")
        try:
            _TABLE = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _TABLE = {"es": {}, "en": {}}
    return _TABLE


class _Echo(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def tr(key, **params):
    table = _load()
    msg = ((table.get(_LANG) or {}).get(key)
           or (table.get("es") or {}).get(key) or key)
    try:
        return msg.format_map(_Echo(params))
    except (IndexError, KeyError, ValueError):
        return msg
