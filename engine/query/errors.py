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

SUPPORTED_KQL = (
    "where · project · order by · summarize (count, min, max, dcount, bin) · "
    "distinct · top · join"
)
SUPPORTED_SPL = (
    "search (filtros en la base) · table · sort · stats (count, min, max, dc) · "
    "timechart · dedup · head · join"
)

# Sugerencias para los operadores que quedan fuera (SPEC §9bis.3)
HINTS = {
    "mv-expand": "Lo que intentás hacer probablemente se resuelva con `summarize`.",
    "extract": "No hay extracción por regex en este lab. Probá con `contains`.",
    "parse": "No hay parsing de strings. Probá filtrar con `contains`/`startswith`.",
    "split": "No hay split de strings en este lab.",
    "make-series": "Para series de tiempo usá `summarize count() by bin(Timestamp, 1m)`.",
    "let": "No hay variables. Escribí la expresión completa en la query.",
    "union": "No se pueden unir tablas. Consultá una tabla por vez.",
    "render": "No hay visualización; el motor devuelve filas.",
    "evaluate": "Los plugins de `evaluate` no están soportados.",
    "rex": "No hay regex en este lab. Probá con wildcards: Campo=\"*texto*\".",
    "eval": "No hay campos calculados. Filtrá directamente sobre los campos existentes.",
    "lookup": "No hay lookups externos. Para correlacionar, usá `join`.",
    "transaction": "No está soportado. Para agrupar, usá `stats`.",
    "rare": "No está soportado. Probá con `stats count by` y ordená ascendente.",
    "regex": "No hay regex en este lab. Probá con wildcards: Campo=\"*texto*\".",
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
        supported = SUPPORTED_KQL if stack == "kql" else SUPPORTED_SPL
        hint = HINTS.get(operator.lower().strip())

        msg = [
            f"Operador no soportado: '{operator}'",
            "",
            f"   Este lab implementa un subconjunto de {'KQL' if stack == 'kql' else 'SPL'}:",
            f"   {supported}",
        ]
        if hint:
            msg += ["", f"   {hint}"]
        msg += ["", "   Ver: training/kql-spl-equivalencias.md"]
        super().__init__("\n".join(msg))


class SchemaError(QueryError):
    """La tabla o el campo no existen en el esquema del stack."""
