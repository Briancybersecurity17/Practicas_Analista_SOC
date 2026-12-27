"""
AST del motor de queries.

KQL y SPL son sintaxis distintas sobre las mismas operaciones. Ambos parsers
producen este mismo AST y un único ejecutor lo corre. Agregar un tercer stack
sería escribir un parser, no un motor nuevo.

Operaciones soportadas: SPEC §9bis.2.
"""

from dataclasses import dataclass, field
from typing import Any, Optional


# ── Expresiones de filtro ─────────────────────────────────────────────

@dataclass
class Comparison:
    """campo OP valor  —  OP: == != < > <= >= contains startswith endswith in
    (y `re`/`glob`, que solo arma el compilador Sigma)"""
    field: str
    op: str
    value: Any

    def __repr__(self):
        return f"{self.field} {self.op} {self.value!r}"


@dataclass
class Between:
    """campo entre dos instantes (inclusive)."""
    field: str
    start: str
    end: str

    def __repr__(self):
        return f"{self.field} between ({self.start} .. {self.end})"


@dataclass
class BoolOp:
    """and / or sobre una lista de operandos."""
    op: str              # "and" | "or"
    operands: list

    def __repr__(self):
        return "(" + f" {self.op} ".join(repr(o) for o in self.operands) + ")"


@dataclass
class Not:
    operand: Any

    def __repr__(self):
        return f"not {self.operand!r}"


# ── Etapas del pipeline ───────────────────────────────────────────────

@dataclass
class Where:
    condition: Any


@dataclass
class Project:
    """project / table — elegir columnas."""
    columns: list


@dataclass
class Sort:
    """order by / sort"""
    field: str
    descending: bool = True


@dataclass
class Aggregation:
    """count() / min(x) / max(x) / dcount(x), con alias opcional."""
    func: str                       # count | min | max | dcount
    field: Optional[str] = None
    alias: Optional[str] = None

    def output_name(self):
        if self.alias:
            return self.alias
        if self.func == "count":
            return "count_"
        return f"{self.func}_{self.field}"


@dataclass
class TimeBucket:
    """bin(campo, span) / span= — agrupar por intervalo de tiempo."""
    field: str
    span_seconds: int
    span_text: str                  # "1m", "5m"... para mostrar

    def output_name(self):
        return self.field


@dataclass
class Summarize:
    """summarize / stats — agregar por grupos."""
    aggregations: list              # [Aggregation]
    by: list = field(default_factory=list)   # [str | TimeBucket]


@dataclass
class Distinct:
    """distinct / dedup"""
    columns: list


@dataclass
class Top:
    """top N by campo / head N"""
    count: int
    by_field: Optional[str] = None
    descending: bool = True


@dataclass
class Join:
    """join con otra tabla sobre una clave.

    `on` es la sintaxis vieja (retrocompat, SC-003): un único nombre de
    campo, igual en ambos lados. `on_left`/`on_right` son la sintaxis
    nueva (SC-004, D-6): `$left.CampoA == $right.CampoB`, un camino
    ADICIONAL para unir tablas cuyo campo de unión se llama distinto de
    cada lado — no reemplaza la sintaxis vieja. Un Join válido tiene
    `on` poblado XOR `on_left`/`on_right` poblados — nunca ambos, nunca
    ninguno.
    """
    table: str
    on: Optional[str] = None
    kind: str = "inner"             # inner | leftouter
    subquery: list = field(default_factory=list)   # etapas aplicadas al lado derecho
    on_left: Optional[str] = None
    on_right: Optional[str] = None
    # Semántica de Splunk (los defaults de acá son los de KQL):
    # `max_matches` = cuántas filas de la subbúsqueda recibe cada fila
    # principal (0 = todas). `overwrite`: None = KQL (la columna repetida
    # de la derecha sale con sufijo `1`); True/False = SPL, sin sufijos
    # (gana la derecha / gana la izquierda).
    max_matches: int = 0
    overwrite: Optional[bool] = None


@dataclass
class Rename:
    """rename A AS B[, C AS D...] — SPL (SC-004, Task 4).

    `pairs` es una lista de tuplas (nombre_viejo, nombre_nuevo), en el
    orden en que se escribieron. El ejecutor las aplica en ese mismo
    orden, así que `rename A AS B, B AS C` encadena como se espera.
    """
    pairs: list        # [(str, str), ...]


@dataclass
class Extend:
    """extend — agrega una columna calculada (SC-004, Task 3).

    Por ahora solo soporta una asignación con `tostring(ruta)` (D-6):
    `extend Nombre = tostring(Campo.subcampo)`. `path` es la ruta tal
    cual la escribió el usuario (con puntos incluidos) — el lexer ya
    la trae como un solo IDENT.
    """
    name: str
    func: str            # por ahora siempre "tostring"
    path: str


# ── La query completa ─────────────────────────────────────────────────

@dataclass
class Query:
    source: str                     # tipo de evento neutral, ya resuelto
    source_display: str             # cómo lo escribió el usuario
    stages: list = field(default_factory=list)

    def __repr__(self):
        parts = [self.source_display] + [type(s).__name__ for s in self.stages]
        return " | ".join(parts)
