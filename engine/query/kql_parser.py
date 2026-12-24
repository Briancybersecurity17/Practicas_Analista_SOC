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
from errors import QuerySyntaxError, UnsupportedError, bil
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
            bil(f"Intervalo de tiempo inválido: '{text}'. Formato: 1m, 5m, 1h, 1d",
                f"Invalid time interval: '{text}'. Format: 1m, 5m, 1h, 1d")
        )
    return int(float(raw[:-1]) * SPAN_UNITS[unit]), raw


class KQLParser:
    def __init__(self, text):
        self.text = text
        self.ts = TokenStream(tokenize(text), text)

    # ── Entrada ───────────────────────────────────────────────────────

    def parse(self):
        table = self.ts.expect("IDENT", what=bil("un nombre de tabla", "a table name")).value
        if self.ts.accept("LPAREN"):
            # Sintaxis de función ASIM real: _Im_WebSession(). No soportamos
            # parámetros — cualquier cosa antes del ')' es un error normal.
            self.ts.expect("RPAREN", what=bil("')' (no se soportan parámetros)", "')' (parameters aren't supported)"))
        stages = []
        while self.ts.accept("PIPE"):
            stages.append(self.parse_stage())
        if not self.ts.at_end():
            tok = self.ts.peek()
            raise QuerySyntaxError(
                bil(f"Se esperaba '|' entre operadores, se encontró '{tok.value}'",
                    f"Expected '|' between operators, found '{tok.value}'"),
                position=tok.pos, query=self.text,
            )
        return Query(source=table, source_display=table, stages=stages)

    def parse_stage(self):
        tok = self.ts.peek()
        if tok.kind != "IDENT":
            raise QuerySyntaxError(
                bil(f"Se esperaba un operador después de '|', se encontró '{tok.value}'",
                    f"Expected an operator after '|', found '{tok.value}'"),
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

        field_tok = self.ts.expect("IDENT", what=bil("un nombre de campo", "a field name"))
        field = field_tok.value

        # between (datetime(..) .. datetime(..))
        if self.ts.at_keyword("between"):
            self.ts.next()
            self.ts.expect("LPAREN", what=bil("'(' después de between", "'(' after between"))
            start = self.parse_value()
            self.ts.expect("DOTDOT", what=bil("'..' entre las dos fechas", "'..' between the two dates"))
            end = self.parse_value()
            self.ts.expect("RPAREN", what="')'")
            return Between(field, start, end)

        # in (a, b, c)
        if self.ts.at_keyword("in"):
            self.ts.next()
            self.ts.expect("LPAREN", what=bil("'(' después de in", "'(' after in"))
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
                bil(f"Operador de comparación desconocido: '{op_tok.value}'. "
                    f"Soportados: == != < > <= >= contains startswith endswith in between",
                    f"Unknown comparison operator: '{op_tok.value}'. "
                    f"Supported: == != < > <= >= contains startswith endswith in between"),
                position=op_tok.pos, query=self.text,
            )

        # Comparadores simbólicos
        op_tok = self.ts.peek()
        if op_tok.kind != "OP":
            raise QuerySyntaxError(
                bil(f"Se esperaba un operador de comparación después de '{field}'",
                    f"Expected a comparison operator after '{field}'"),
                position=op_tok.pos, query=self.text,
            )
        self.ts.next()
        op = op_tok.value
        if op == "=":
            raise QuerySyntaxError(
                bil("En KQL la igualdad se escribe '==', no '='",
                    "In KQL equality is written '==', not '='"),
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
            bil(f"Se esperaba un valor, se encontró '{tok.value}'",
                f"Expected a value, found '{tok.value}'"),
            position=tok.pos, query=self.text,
        )

    # ── project / distinct ────────────────────────────────────────────

    def parse_column_list(self, operator):
        cols = [self.ts.expect("IDENT", what=bil(f"un nombre de columna en {operator}", f"a column name in {operator}")).value]
        while self.ts.accept("COMMA"):
            cols.append(self.ts.expect("IDENT", what=bil("un nombre de columna", "a column name")).value)
        return cols

    def parse_project(self):
        return Project(self.parse_column_list("project"))

    def parse_distinct(self):
        return Distinct(self.parse_column_list("distinct"))

    # ── order by ──────────────────────────────────────────────────────

    def parse_order(self):
        if self.ts.at_keyword("by"):
            self.ts.next()
        field = self.ts.expect("IDENT", what=bil("un campo para ordenar", "a field to sort by")).value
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
                bil("summarize necesita al menos una agregación o un 'by'. "
                    "Ejemplo: summarize count() by DeviceName",
                    "summarize needs at least one aggregation or a 'by'. "
                    "Example: summarize count() by DeviceName")
            )
        return Summarize(aggs, by)

    def parse_aggregation(self):
        first = self.ts.expect("IDENT", what=bil("una función de agregación", "an aggregation function"))

        # alias = func(...)
        alias = None
        if self.ts.at("OP", "="):
            self.ts.next()
            alias = first.value
            first = self.ts.expect("IDENT", what=bil("una función de agregación", "an aggregation function"))

        func = first.value.lower()
        if func not in AGG_FUNCS:
            raise UnsupportedError(first.value, stack="kql")
        if func not in SUPPORTED_AGGS:
            raise UnsupportedError(f"{func}()", stack="kql")

        self.ts.expect("LPAREN", what=bil(f"'(' después de {func}", f"'(' after {func}"))
        arg = None
        if not self.ts.at("RPAREN"):
            arg = self.ts.expect("IDENT", what=bil("un nombre de campo", "a field name")).value
        self.ts.expect("RPAREN", what="')'")

        if func == "count" and arg:
            raise QuerySyntaxError(bil("count() no lleva argumentos. Usá dcount(campo).",
                                      "count() takes no arguments. Use dcount(field)."))
        if func != "count" and not arg:
            raise QuerySyntaxError(bil(f"{func}() necesita un campo. Ejemplo: {func}(Timestamp)",
                                      f"{func}() needs a field. Example: {func}(Timestamp)"))

        return Aggregation(func, arg, alias)

    def parse_group_key(self):
        tok = self.ts.peek()
        if tok.kind == "IDENT" and tok.value.lower() == "bin":
            self.ts.next()
            self.ts.expect("LPAREN", what=bil("'(' después de bin", "'(' after bin"))
            field = self.ts.expect("IDENT", what=bil("un campo de tiempo", "a time field")).value
            self.ts.expect("COMMA", what=bil("',' entre el campo y el intervalo", "',' between the field and the interval"))
            span_tok = self.ts.next()
            if span_tok.kind == "NUMBER":
                unit = self.ts.expect("IDENT", what=bil("una unidad de tiempo (m, h, d)", "a time unit (m, h, d)")).value
                span_text = f"{span_tok.value}{unit}"
            else:
                span_text = span_tok.value
            seconds, text = parse_span(span_text)
            self.ts.expect("RPAREN", what="')'")
            return TimeBucket(field, seconds, text)
        return self.ts.expect("IDENT", what=bil("un campo para agrupar", "a field to group by")).value

    # ── top ───────────────────────────────────────────────────────────

    def parse_top(self):
        count_tok = self.ts.expect("NUMBER", what=bil("un número después de top", "a number after top"))
        count = int(float(count_tok.value))
        by_field = None
        descending = True
        if self.ts.at_keyword("by"):
            self.ts.next()
            by_field = self.ts.expect("IDENT", what=bil("un campo después de by", "a field after by")).value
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
            self.ts.expect("OP", "=", what=bil("'=' después de kind", "'=' after kind"))
            kind_tok = self.ts.expect("IDENT", what=bil("inner o leftouter", "inner or leftouter"))
            kind = kind_tok.value.lower()
            if kind not in ("inner", "leftouter"):
                raise UnsupportedError(f"join kind={kind}", stack="kql")

        self.ts.expect("LPAREN", what=bil("'(' con la tabla a unir", "'(' with the table to join"))
        right_table = self.ts.expect("IDENT", what=bil("el nombre de la tabla a unir", "the name of the table to join")).value

        subquery = []
        while self.ts.accept("PIPE"):
            subquery.append(self.parse_stage())
        self.ts.expect("RPAREN", what=bil("')' cerrando la subconsulta del join", "')' closing the join subquery"))

        if not self.ts.at_keyword("on"):
            raise QuerySyntaxError(
                bil("join necesita 'on' con la clave de unión. "
                    "Ejemplo: | join (DeviceLogonEvents) on DeviceName",
                    "join needs 'on' with the join key. "
                    "Example: | join (DeviceLogonEvents) on DeviceName")
            )
        self.ts.next()

        # Sintaxis nueva (SC-004): `$left.CampoA == $right.CampoB`, para
        # cuando el campo de unión se llama distinto en cada tabla. Se
        # detecta por el primer token después de 'on' siendo '$' — la
        # sintaxis vieja (un solo IDENT) sigue intacta en el else.
        if self.ts.at("DOLLAR"):
            side_a, field_a = self.parse_join_key_ref()
            self.ts.expect("OP", "==", what=bil("'==' entre los dos campos del join", "'==' between the two join fields"))
            side_b, field_b = self.parse_join_key_ref()
            if side_a == side_b:
                raise QuerySyntaxError(
                    bil(f"join necesita un campo de '$left' y otro de '$right', "
                        f"no dos de '${side_a}'. Ejemplo: "
                        f"on $left.CampoA == $right.CampoB",
                        f"join needs one field from '$left' and one from '$right', "
                        f"not two from '${side_a}'. Example: "
                        f"on $left.FieldA == $right.FieldB")
                )
            sides = {side_a: field_a, side_b: field_b}
            return Join(right_table, kind=kind, subquery=subquery,
                        on_left=sides["left"], on_right=sides["right"])

        on = self.ts.expect("IDENT", what=bil("el campo de unión", "the join field")).value
        return Join(right_table, on, kind, subquery)

    def parse_join_key_ref(self):
        """Parsea '$left.Campo' o '$right.Campo'. Devuelve (lado, campo)."""
        self.ts.expect("DOLLAR", what=bil("'$left.Campo' o '$right.Campo'", "'$left.Field' or '$right.Field'"))
        tok = self.ts.expect(
            "IDENT", what=bil("'left.Campo' o 'right.Campo' después de '$'", "'left.Field' or 'right.Field' after '$'")
        )
        side, dot, field_name = tok.value.partition(".")
        side = side.lower()
        if not dot or side not in ("left", "right"):
            raise QuerySyntaxError(
                bil(f"Se esperaba '$left.Campo' o '$right.Campo', se encontró "
                    f"'${tok.value}'",
                    f"Expected '$left.Field' or '$right.Field', found "
                    f"'${tok.value}'"),
                position=tok.pos, query=self.text,
            )
        return side, field_name

    # ── extend ────────────────────────────────────────────────────────

    def parse_extend(self):
        name_tok = self.ts.expect("IDENT", what=bil("el nombre de la columna nueva", "the new column name"))
        self.ts.expect("OP", "=", what=bil("'=' después del nombre de columna en extend", "'=' after the column name in extend"))
        func_tok = self.ts.expect("IDENT", what=bil("una función, ej: tostring(...)", "a function, e.g. tostring(...)"))
        func = func_tok.value.lower()
        if func not in EXTEND_FUNCS:
            raise UnsupportedError(f"extend {func_tok.value}()", stack="kql")
        self.ts.expect("LPAREN", what=bil(f"'(' después de {func_tok.value}", f"'(' after {func_tok.value}"))
        path_tok = self.ts.expect(
            "IDENT", what=bil("una ruta de campo, ej: Campo.subcampo", "a field path, e.g. Field.subfield")
        )
        self.ts.expect("RPAREN", what="')'")
        return Extend(name_tok.value, func, path_tok.value)


def parse_kql(text):
    if not text or not text.strip():
        raise QuerySyntaxError(bil("Query vacía", "Empty query"))
    return KQLParser(text).parse()
