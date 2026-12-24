"""
Errores del motor de queries.

SPEC §9bis.4 — dos clases de error, deliberadamente distintas:

  QuerySyntaxError  -> operador SOPORTADO pero mal escrito.
                       Mensaje seco y realista, como un SIEM de verdad.

  UnsupportedError  -> operador FUERA del alcance de Fase 1.
                       Mensaje didáctico: qué no hay, qué sí hay, por dónde ir.

Si todo fuera didáctico, el motor sería más indulgente que un SIEM real y
enseñaría sintaxis inválida (riesgo #1).
"""

import sys
from pathlib import Path

# El idioma del alumno (header X-Lang → i18n_msg, por request). Sin él,
# castellano: el motor también corre suelto, en tests y en demo.py.
_ENGINE = str(Path(__file__).resolve().parents[1])
if _ENGINE not in sys.path:
    sys.path.append(_ENGINE)
try:
    import i18n_msg
except ImportError:  # pragma: no cover
    i18n_msg = None


def bil(es, en):
    """El texto de un error en el idioma del alumno. Cada mensaje nace en
    los dos idiomas juntos, así ninguno queda sin traducir."""
    if i18n_msg is not None and i18n_msg.get_lang() == "en":
        return en
    return es


SUPPORTED_KQL = (
    "where · project · order by · summarize (count, min, max, dcount, bin) · "
    "distinct · top · join"
)
SUPPORTED_SPL = (
    ("search (filtros en la base) · table · sort · stats (count, min, max, dc) · "
     "timechart · dedup · head · join"),
    ("search (filters in the base search) · table · sort · stats (count, min, "
     "max, dc) · timechart · dedup · head · join"),
)

# Sugerencias para los operadores que quedan fuera (SPEC §9bis.3), en
# castellano y en inglés. El puente (engine/bridge) reconoce los dos.
HINTS = {
    "mv-expand": ("Lo que intentás hacer probablemente se resuelva con `summarize`.",
                  "What you're trying to do is probably solved with `summarize`."),
    "extract": ("No hay extracción por regex en este lab. Probá con `contains`.",
                "There's no regex extraction in this lab. Try `contains`."),
    "parse": ("No hay parsing de strings. Probá filtrar con `contains`/`startswith`.",
              "There's no string parsing. Try filtering with `contains`/`startswith`."),
    "split": ("No hay split de strings en este lab.",
              "There's no string split in this lab."),
    "make-series": ("Para series de tiempo usá `summarize count() by bin(Timestamp, 1m)`.",
                    "For time series use `summarize count() by bin(Timestamp, 1m)`."),
    "let": ("No hay variables. Escribí la expresión completa en la query.",
            "There are no variables. Write the full expression in the query."),
    "union": ("No se pueden unir tablas. Consultá una tabla por vez.",
              "Tables can't be combined with union. Query one table at a time."),
    "render": ("No hay visualización; el motor devuelve filas.",
               "There's no visualization; the engine returns rows."),
    "evaluate": ("Los plugins de `evaluate` no están soportados.",
                 "`evaluate` plugins aren't supported."),
    "rex": ("No hay regex en este lab. Probá con wildcards: Campo=\"*texto*\".",
            "There's no regex in this lab. Try wildcards: Field=\"*text*\"."),
    "eval": ("No hay campos calculados. Filtrá directamente sobre los campos existentes.",
             "There are no calculated fields. Filter directly on the existing fields."),
    "lookup": ("No hay lookups externos. Para correlacionar, usá `join`.",
               "There are no external lookups. To correlate, use `join`."),
    "transaction": ("No está soportado. Para agrupar, usá `stats`.",
                    "Not supported. To group, use `stats`."),
    "rare": ("No está soportado. Probá con `stats count by` y ordená ascendente.",
             "Not supported. Try `stats count by` and sort ascending."),
    "regex": ("No hay regex en este lab. Probá con wildcards: Campo=\"*texto*\".",
              "There's no regex in this lab. Try wildcards: Field=\"*text*\"."),
}


class QueryError(Exception):
    """Base de todos los errores del motor."""


class QuerySyntaxError(QueryError):
    """Operador soportado, escrito mal. Error seco y realista."""

    def __init__(self, message, position=None, query=None):
        self.position = position
        self.query = query
        super().__init__(message)

    def __str__(self):
        base = super().__str__()
        if self.position is not None and self.query:
            line = self.query.splitlines()[0] if self.query else ""
            return f"{base}\n  {line}\n  {' ' * self.position}^"
        return base


class UnsupportedError(QueryError):
    """Operador fuera del alcance de Fase 1. Error didáctico (SPEC §9bis.4)."""

    def __init__(self, operator, stack="kql"):
        self.operator = operator
        self.stack = stack
        supported = SUPPORTED_KQL if stack == "kql" else bil(*SUPPORTED_SPL)
        hint = HINTS.get(operator.lower().strip())
        lang = "KQL" if stack == "kql" else "SPL"

        msg = [
            bil(f"Operador no soportado: '{operator}'",
                f"Unsupported operator: '{operator}'"),
            "",
            bil(f"   Este lab implementa un subconjunto de {lang}:",
                f"   This lab implements a subset of {lang}:"),
            f"   {supported}",
        ]
        if hint:
            msg += ["", f"   {bil(*hint)}"]
        msg += ["", bil("   Ver: training/kql-spl-equivalencias.md",
                        "   See: training/kql-spl-equivalencias.md (in Spanish)")]
        super().__init__("\n".join(msg))


class SchemaError(QueryError):
    """La tabla o el campo no existen en el esquema del stack."""
