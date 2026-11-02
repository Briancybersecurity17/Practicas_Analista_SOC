"""
Parser de KQL -> AST.

Subconjunto implementado (SPEC §9bis.2):
  Tabla
  | where <cond>
  | project a, b
  | order by campo [asc|desc]
  | summarize count(), max(x) by campo, bin(Timestamp, 5m)
  | distinct a, b
  | top 10 by campo
  | join kind=inner (Tabla | where ...) on Campo

Todo lo demás lanza UnsupportedError con mensaje didáctico (SPEC §9bis.4).
"""

from qast import (
    Aggregation, Between, BoolOp, Comparison, Distinct, Extend, Join, Not,
    Project, Query, Sort, Summarize, TimeBucket, Top, Where,
)
from errors import QuerySyntaxError, UnsupportedError
from lexer import TokenStream, tokenize

KQL_OPERATORS = {
    "where", "project", "order", "sort", "summarize", "distinct", "top", "join",
    "extend",
}

EXTEND_FUNCS = {"tostring"}

STRING_OPS = {
    "contains", "startswith", "endswith", "has",
    "!contains", "!startswith", "!endswith",
}

SPAN_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

AGG_FUNCS = {"count", "min", "max", "dcount", "sum", "avg"}
SUPPORTED_AGGS = {"count", "min", "max", "dcount"}


def parse_span(text, stream=None):
    """'5m' -> (300, '5m')"""
    raw = text.strip().lower()
    unit = raw[-1]
    if unit not in SPAN_UNITS or not raw[:-1].replace(".", "").isdigit():
        raise QuerySyntaxError(
            f"Intervalo de tiempo inválido: '{text}'. Formato: 1m, 5m, 1h, 1d"
        )
    return int(float(raw[:-1]) * SPAN_UNITS[unit]), raw


class KQLParser:
    def __init__(self, text):
        self.text = text
        self.ts = TokenStream(tokenize(text), text)

    # ── Entrada ───────────────────────────────────────────────────────

    def parse(self):
        table = self.ts.expect("IDENT", what="un nombre de tabla").value
        if self.ts.accept("LPAREN"):
            # Sintaxis de función ASIM real: _Im_WebSession(). No soportamos
            # parámetros — cualquier cosa antes del ')' es un error normal.
            self.ts.expect("RPAREN", what="')' (no se soportan parámetros)")
        stages = []
        while self.ts.accept("PIPE"):
            stages.append(self.parse_stage())
        if not self.ts.at_end():
            tok = self.ts.peek()
            raise QuerySyntaxError(
                f"Se esperaba '|' entre operadores, se encontró '{tok.value}'",
                position=tok.pos, query=self.text,
            )
        return Query(source=table, source_display=table, stages=stages)

    def parse_stage(self):
        tok = self.ts.peek()
        if tok.kind != "IDENT":
            raise QuerySyntaxError(
                f"Se esperaba un operador después de '|', se encontró '{tok.value}'",
                position=tok.pos, query=self.text,
            )

        name = tok.value.lower()
        if name not in KQL_OPERATORS:
            raise UnsupportedError(tok.value, stack="kql")

        self.ts.next()
        return {
            "where": self.parse_where,
            "project": self.parse_project,
            "order": self.parse_order,
            "sort": self.parse_order,
            "summarize": self.parse_summarize,
            "distinct": self.parse_distinct,
            "top": self.parse_top,
            "join": self.parse_join,
            "extend": self.parse_extend,
        }[name]()

    # ── where ─────────────────────────────────────────────────────────

    def parse_where(self):
        return Where(self.parse_or())

    def parse_or(self):
        operands = [self.parse_and()]
        while self.ts.at_keyword("or"):
            self.ts.next()
            operands.append(self.parse_and())
        return operands[0] if len(operands) == 1 else BoolOp("or", operands)

    def parse_and(self):
        operands = [self.parse_condition()]
        while self.ts.at_keyword("and"):
            self.ts.next()
            operands.append(self.parse_condition())
        return operands[0] if len(operands) == 1 else BoolOp("and", operands)

    def parse_condition(self):
        if self.ts.at_keyword("not"):
            self.ts.next()
            return Not(self.parse_condition())

        if self.ts.accept("LPAREN"):
            inner = self.parse_or()
            self.ts.expect("RPAREN", what="')'")
            return inner

        field_tok = self.ts.expect("IDENT", what="un nombre de campo")
        field = field_tok.value

        # between (datetime(..) .. datetime(..))
        if self.ts.at_keyword("between"):
            self.ts.next()
            self.ts.expect("LPAREN", what="'(' después de between")
            start = self.parse_value()
            self.ts.expect("DOTDOT", what="'..' entre las dos fechas")
            end = self.parse_value()
            self.ts.expect("RPAREN", what="')'")
            return Between(field, start, end)

        # in (a, b, c)
        if self.ts.at_keyword("in"):
            self.ts.next()
            self.ts.expect("LPAREN", what="'(' después de in")
            values = [self.parse_value()]
            while self.ts.accept("COMMA"):
                values.append(self.parse_value())
            self.ts.expect("RPAREN", what="')'")
            return Comparison(field, "in", values)

        # contains / startswith / endswith / has
        if self.ts.peek().kind == "IDENT":
            op_tok = self.ts.peek()
            op = op_tok.value.lower()
            if op in STRING_OPS:
                self.ts.next()
                if op.startswith("!"):
                    return Not(Comparison(field, op[1:], self.parse_value()))
                return Comparison(field, "contains" if op == "has" else op,
                                  self.parse_value())
            raise QuerySyntaxError(
                f"Operador de comparación desconocido: '{op_tok.value}'. "
                f"Soportados: == != < > <= >= contains startswith endswith in between",
                position=op_tok.pos, query=self.text,
            )

        # Comparadores simbólicos
        op_tok = self.ts.peek()
        if op_tok.kind != "OP":
            raise QuerySyntaxError(
                f"Se esperaba un operador de comparación después de '{field}'",
                position=op_tok.pos, query=self.text,
            )
        self.ts.next()
        op = op_tok.value
        if op == "=":
            raise QuerySyntaxError(
                "En KQL la igualdad se escribe '==', no '='",
                position=op_tok.pos, query=self.text,
            )
        if op == "=~":
            op = "=="
        if op == "!~":
            op = "!="
        return Comparison(field, op, self.parse_value())

    def parse_value(self):
        tok = self.ts.peek()

        if tok.kind == "STRING":
            self.ts.next()
            return tok.value

        if tok.kind == "NUMBER":
            self.ts.next()
            return float(tok.value) if "." in tok.value else int(tok.value)

        # datetime(2026-03-14 09:00) — el lexer ya lo trajo entero
        if tok.kind == "DATETIME":
            self.ts.next()
            return tok.value

        if tok.kind == "IDENT":
            low = tok.value.lower()
            if low in ("true", "false"):
                self.ts.next()
                return low == "true"
            if low == "ago":
                raise UnsupportedError("ago", stack="kql")
            self.ts.next()
            return tok.value

        raise QuerySyntaxError(
            f"Se esperaba un valor, se encontró '{tok.value}'",
            position=tok.pos, query=self.text,
        )

    # ── project / distinct ────────────────────────────────────────────

    def parse_column_list(self, operator):
        cols = [self.ts.expect("IDENT", what=f"un nombre de columna en {operator}").value]
        while self.ts.accept("COMMA"):
            cols.append(self.ts.expect("IDENT", what="un nombre de columna").value)
        return cols

    def parse_project(self):
        return Project(self.parse_column_list("project"))

    def parse_distinct(self):
        return Distinct(self.parse_column_list("distinct"))

    # ── order by ──────────────────────────────────────────────────────

    def parse_order(self):
        if self.ts.at_keyword("by"):
            self.ts.next()
        field = self.ts.expect("IDENT", what="un campo para ordenar").value
        descending = True
        if self.ts.at_keyword("asc"):
            self.ts.next()
            descending = False
        elif self.ts.at_keyword("desc"):
            self.ts.next()
        return Sort(field, descending)

    # ── summarize ─────────────────────────────────────────────────────

    def parse_summarize(self):
        aggs = []
        by = []

        if not self.ts.at_keyword("by"):
            aggs.append(self.parse_aggregation())
            while self.ts.accept("COMMA"):
                aggs.append(self.parse_aggregation())

        if self.ts.at_keyword("by"):
            self.ts.next()
            by.append(self.parse_group_key())
            while self.ts.accept("COMMA"):
                by.append(self.parse_group_key())

        if not aggs and not by:
            raise QuerySyntaxError(
                "summarize necesita al menos una agregación o un 'by'. "
                "Ejemplo: summarize count() by DeviceName"
            )
        return Summarize(aggs, by)

    def parse_aggregation(self):
        first = self.ts.expect("IDENT", what="una función de agregación")

        # alias = func(...)
        alias = None
        if self.ts.at("OP", "="):
            self.ts.next()
            alias = first.value
            first = self.ts.expect("IDENT", what="una función de agregación")

        func = first.value.lower()
        if func not in AGG_FUNCS:
            raise UnsupportedError(first.value, stack="kql")
        if func not in SUPPORTED_AGGS:
            raise UnsupportedError(f"{func}()", stack="kql")

        self.ts.expect("LPAREN", what=f"'(' después de {func}")
        arg = None
        if not self.ts.at("RPAREN"):
            arg = self.ts.expect("IDENT", what="un nombre de campo").value
        self.ts.expect("RPAREN", what="')'")

        if func == "count" and arg:
            raise QuerySyntaxError("count() no lleva argumentos. Usá dcount(campo).")
        if func != "count" and not arg:
            raise QuerySyntaxError(f"{func}() necesita un campo. Ejemplo: {func}(Timestamp)")

        return Aggregation(func, arg, alias)

    def parse_group_key(self):
        tok = self.ts.peek()
        if tok.kind == "IDENT" and tok.value.lower() == "bin":
            self.ts.next()
            self.ts.expect("LPAREN", what="'(' después de bin")
            field = self.ts.expect("IDENT", what="un campo de tiempo").value
            self.ts.expect("COMMA", what="',' entre el campo y el intervalo")
            span_tok = self.ts.next()
            if span_tok.kind == "NUMBER":
                unit = self.ts.expect("IDENT", what="una unidad de tiempo (m, h, d)").value
                span_text = f"{span_tok.value}{unit}"
            else:
                span_text = span_tok.value
            seconds, text = parse_span(span_text)
            self.ts.expect("RPAREN", what="')'")
            return TimeBucket(field, seconds, text)
        return self.ts.expect("IDENT", what="un campo para agrupar").value

    # ── top ───────────────────────────────────────────────────────────

    def parse_top(self):
        count_tok = self.ts.expect("NUMBER", what="un número después de top")
        count = int(float(count_tok.value))
        by_field = None
        descending = True
        if self.ts.at_keyword("by"):
            self.ts.next()
            by_field = self.ts.expect("IDENT", what="un campo después de by").value
            if self.ts.at_keyword("asc"):
                self.ts.next()
                descending = False
            elif self.ts.at_keyword("desc"):
                self.ts.next()
        return Top(count, by_field, descending)

    # ── join ──────────────────────────────────────────────────────────

    def parse_join(self):
        kind = "inner"
        if self.ts.at_keyword("kind"):
            self.ts.next()
            self.ts.expect("OP", "=", what="'=' después de kind")
            kind_tok = self.ts.expect("IDENT", what="inner o leftouter")
            kind = kind_tok.value.lower()
            if kind not in ("inner", "leftouter"):
                raise UnsupportedError(f"join kind={kind}", stack="kql")

        self.ts.expect("LPAREN", what="'(' con la tabla a unir")
        right_table = self.ts.expect("IDENT", what="el nombre de la tabla a unir").value

        subquery = []
        while self.ts.accept("PIPE"):
            subquery.append(self.parse_stage())
        self.ts.expect("RPAREN", what="')' cerrando la subconsulta del join")

        if not self.ts.at_keyword("on"):
            raise QuerySyntaxError(
                "join necesita 'on' con la clave de unión. "
                "Ejemplo: | join (DeviceLogonEvents) on DeviceName"
            )
        self.ts.next()

        # Sintaxis nueva (SC-004): `$left.CampoA == $right.CampoB`, para
        # cuando el campo de unión se llama distinto en cada tabla. Se
        # detecta por el primer token después de 'on' siendo '$' — la
        # sintaxis vieja (un solo IDENT) sigue intacta en el else.
        if self.ts.at("DOLLAR"):
            side_a, field_a = self.parse_join_key_ref()
            self.ts.expect("OP", "==", what="'==' entre los dos campos del join")
            side_b, field_b = self.parse_join_key_ref()
            if side_a == side_b:
                raise QuerySyntaxError(
                    f"join necesita un campo de '$left' y otro de '$right', "
                    f"no dos de '${side_a}'. Ejemplo: "
                    f"on $left.CampoA == $right.CampoB"
                )
            sides = {side_a: field_a, side_b: field_b}
            return Join(right_table, kind=kind, subquery=subquery,
                        on_left=sides["left"], on_right=sides["right"])

        on = self.ts.expect("IDENT", what="el campo de unión").value
        return Join(right_table, on, kind, subquery)

    def parse_join_key_ref(self):
        """Parsea '$left.Campo' o '$right.Campo'. Devuelve (lado, campo)."""
        self.ts.expect("DOLLAR", what="'$left.Campo' o '$right.Campo'")
        tok = self.ts.expect(
            "IDENT", what="'left.Campo' o 'right.Campo' después de '$'"
        )
        side, dot, field_name = tok.value.partition(".")
        side = side.lower()
        if not dot or side not in ("left", "right"):
            raise QuerySyntaxError(
                f"Se esperaba '$left.Campo' o '$right.Campo', se encontró "
                f"'${tok.value}'",
                position=tok.pos, query=self.text,
            )
        return side, field_name

    # ── extend ────────────────────────────────────────────────────────

    def parse_extend(self):
        name_tok = self.ts.expect("IDENT", what="el nombre de la columna nueva")
        self.ts.expect("OP", "=", what="'=' después del nombre de columna en extend")
        func_tok = self.ts.expect("IDENT", what="una función, ej: tostring(...)")
        func = func_tok.value.lower()
        if func not in EXTEND_FUNCS:
            raise UnsupportedError(f"extend {func_tok.value}()", stack="kql")
        self.ts.expect("LPAREN", what=f"'(' después de {func_tok.value}")
        path_tok = self.ts.expect(
            "IDENT", what="una ruta de campo, ej: Campo.subcampo"
        )
        self.ts.expect("RPAREN", what="')'")
        return Extend(name_tok.value, func, path_tok.value)


def parse_kql(text):
    if not text or not text.strip():
        raise QuerySyntaxError("Query vacía")
    return KQLParser(text).parse()
