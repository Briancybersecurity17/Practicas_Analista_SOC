"""
Parser de SPL -> el mismo AST que KQL.

Subconjunto implementado (SPEC §9bis.2):
  index=endpoint sourcetype="Sysmon:ProcessCreate" Campo="valor*"
  | table a, b
  | sort -_time
  | stats count by host
  | timechart span=1m count
  | dedup a
  | head 10
  | join Campo [search index=... ]

Diferencias con KQL que el parser absorbe:
  - El filtro va en la búsqueda base, sin operador `where`.
  - Los wildcards reemplazan contains/startswith/endswith:
      "*x*" -> contains · "x*" -> startswith · "*x" -> endswith
  - El rango de tiempo es earliest=/latest=, no between.
"""

from qast import (
    Aggregation, Between, BoolOp, Comparison, Distinct, Join, Not,
    Project, Query, Rename, Sort, Summarize, TimeBucket, Top, Where,
)
from errors import QuerySyntaxError, UnsupportedError
from lexer import TokenStream, tokenize

SPL_OPERATORS = {
    "table", "fields", "sort", "stats", "timechart", "dedup", "head", "join",
    "search", "where", "bin", "rename",
}

AGG_FUNCS = {"count", "min", "max", "dc", "distinct_count", "sum", "avg", "values"}
SUPPORTED_AGGS = {"count", "min", "max", "dc", "distinct_count"}

SPAN_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

# Claves de la búsqueda base que seleccionan la fuente, no filtran filas
SOURCE_KEYS = {"index", "sourcetype", "source"}


def parse_span(text):
    raw = text.strip().lower()
    unit = raw[-1]
    if unit not in SPAN_UNITS or not raw[:-1].replace(".", "").isdigit():
        raise QuerySyntaxError(
            f"Intervalo inválido: '{text}'. Formato: span=1m, span=5m, span=1h"
        )
    return int(float(raw[:-1]) * SPAN_UNITS[unit]), raw


def wildcard_to_comparison(field, value, negated=False):
    """
    SPL usa wildcards donde KQL usa operadores con nombre.
      "*x*" -> contains · "x*" -> startswith · "*x" -> endswith
    """
    op = "!=" if negated else "=="
    if not isinstance(value, str) or "*" not in value:
        return Comparison(field, op, value)

    starts, ends = value.startswith("*"), value.endswith("*")
    core = value.strip("*")

    if value == "*":
        return Comparison(field, "!=", None)      # el campo existe
    if starts and ends:
        cmp = Comparison(field, "contains", core)
    elif ends:
        cmp = Comparison(field, "startswith", core)
    elif starts:
        cmp = Comparison(field, "endswith", core)
    else:
        return Comparison(field, op, value)       # wildcard en el medio: literal

    return Not(cmp) if negated else cmp


class SPLParser:
    def __init__(self, text):
        self.text = text
        self.ts = TokenStream(tokenize(text), text)

    # ── Entrada ───────────────────────────────────────────────────────

    def parse(self):
        source, base_filters, time_range = self.parse_base_search()
        stages = []
        if base_filters:
            cond = base_filters[0] if len(base_filters) == 1 else BoolOp("and", base_filters)
            stages.append(Where(cond))
        if time_range:
            stages.append(Where(time_range))

        while self.ts.accept("PIPE"):
            stage = self.parse_stage()
            if stage is not None:
                stages.append(stage)

        if not self.ts.at_end():
            tok = self.ts.peek()
            raise QuerySyntaxError(
                f"Se esperaba '|' entre comandos, se encontró '{tok.value}'",
                position=tok.pos, query=self.text,
            )
        return Query(source=source, source_display=source, stages=stages)

    def parse_base_search(self):
        """index=X sourcetype=Y Campo=valor ... hasta el primer pipe."""
        source_parts = {}
        filters = []
        time_range = None
        earliest = latest = None

        if self.ts.at_keyword("search"):
            self.ts.next()

        while not self.ts.at_end() and not self.ts.at("PIPE"):
            negated = False
            if self.ts.at_keyword("not"):
                self.ts.next()
                negated = True

            if self.ts.at_keyword("and"):
                self.ts.next()
                continue
            if self.ts.at_keyword("or"):
                raise UnsupportedError(
                    "OR en la búsqueda base", stack="spl"
                )

            tok = self.ts.peek()
            if tok.kind != "IDENT":
                raise QuerySyntaxError(
                    f"Se esperaba 'campo=valor', se encontró '{tok.value}'",
                    position=tok.pos, query=self.text,
                )
            field = self.ts.next().value

            op_tok = self.ts.peek()
            if op_tok.kind != "OP":
                raise QuerySyntaxError(
                    f"Se esperaba '=' después de '{field}'. "
                    f"En SPL la búsqueda base filtra con campo=valor.",
                    position=op_tok.pos, query=self.text,
                )
            self.ts.next()
            op = op_tok.value
            value = self.parse_value()

            key = field.lower()
            if key in SOURCE_KEYS:
                source_parts[key] = value
            elif key == "earliest":
                earliest = value
            elif key == "latest":
                latest = value
            elif op == "=":
                filters.append(wildcard_to_comparison(field, value, negated))
            elif op == "!=":
                filters.append(wildcard_to_comparison(field, value, not negated))
            else:
                cmp = Comparison(field, op, value)
                filters.append(Not(cmp) if negated else cmp)

        if earliest or latest:
            time_range = Between("_time", earliest or "1970-01-01", latest or "2999-01-01")

        if not source_parts:
            raise QuerySyntaxError(
                "La búsqueda base necesita al menos un index o sourcetype. "
                'Ejemplo: index=endpoint sourcetype="Sysmon:ProcessCreate"'
            )

        source = (source_parts.get("sourcetype") or source_parts.get("source")
                  or source_parts.get("index"))
        return source, filters, time_range

    # ── Comandos ──────────────────────────────────────────────────────

    def parse_stage(self):
        tok = self.ts.peek()
        if tok.kind != "IDENT":
            raise QuerySyntaxError(
                f"Se esperaba un comando después de '|', se encontró '{tok.value}'",
                position=tok.pos, query=self.text,
            )

        name = tok.value.lower()
        if name not in SPL_OPERATORS:
            raise UnsupportedError(tok.value, stack="spl")

        self.ts.next()
        return {
            "table": self.parse_table,
            "fields": self.parse_table,
            "sort": self.parse_sort,
            "stats": self.parse_stats,
            "timechart": self.parse_timechart,
            "dedup": self.parse_dedup,
            "head": self.parse_head,
            "join": self.parse_join,
            "search": self.parse_search_cmd,
            "where": self.parse_where_cmd,
            "bin": self.parse_bin,
            "rename": self.parse_rename,
        }[name]()

    def parse_value(self):
        tok = self.ts.peek()
        if tok.kind == "STRING":
            self.ts.next()
            return tok.value
        if tok.kind == "NUMBER":
            self.ts.next()
            value = tok.value
            # 10m / 5h sin comillas (span, earliest)
            if self.ts.at("IDENT") and len(self.ts.peek().value) == 1:
                if self.ts.peek().value.lower() in SPAN_UNITS:
                    return value + self.ts.next().value
            return float(value) if "." in value else int(value)
        if tok.kind == "STAR":
            self.ts.next()
            return "*"
        if tok.kind == "IDENT":
            self.ts.next()
            value = tok.value
            # Valores sin comillas con wildcards: Image=*rundll32.exe
            while self.ts.at("STAR"):
                self.ts.next()
                value += "*"
            return value
        if tok.kind == "OP" and tok.value == "-":
            self.ts.next()
            nxt = self.ts.next()
            return f"-{nxt.value}"
        raise QuerySyntaxError(
            f"Se esperaba un valor, se encontró '{tok.value}'",
            position=tok.pos, query=self.text,
        )

    def parse_column_list(self, command):
        cols = [self.ts.expect("IDENT", what=f"un campo en {command}").value]
        while True:
            if self.ts.accept("COMMA"):
                cols.append(self.ts.expect("IDENT", what="un campo").value)
            elif self.ts.at("IDENT") and not self.ts.at_keyword(*SPL_OPERATORS):
                cols.append(self.ts.next().value)       # SPL permite separar por espacios
            else:
                break
        return cols

    def parse_table(self):
        return Project(self.parse_column_list("table"))

    def parse_dedup(self):
        return Distinct(self.parse_column_list("dedup"))

    def parse_sort(self):
        descending = False
        if self.ts.at("OP", "-"):
            self.ts.next()
            descending = True
        elif self.ts.at("OP", "+"):
            self.ts.next()
        field = self.ts.expect("IDENT", what="un campo para ordenar").value
        return Sort(field, descending)

    def parse_head(self):
        tok = self.ts.peek()
        count = 10
        if tok.kind == "NUMBER":
            self.ts.next()
            count = int(float(tok.value))
        return Top(count, None, True)

    def parse_stats(self):
        aggs = [self.parse_aggregation()]
        while self.ts.accept("COMMA") or (
            self.ts.at("IDENT") and not self.ts.at_keyword("by")
            and self.ts.peek(1).kind == "LPAREN"
        ):
            aggs.append(self.parse_aggregation())

        by = []
        if self.ts.at_keyword("by"):
            self.ts.next()
            by = self.parse_column_list("by")
        return Summarize(aggs, by)

    def parse_bin(self):
        """`bin <campo> span=<intervalo>` — comando real de Splunk
        (también `bucket`), no una función dentro de `by`. Redondea el
        campo de tiempo en cada fila a su intervalo; el `stats ... by`
        que sigue agrupa por ese campo como uno más (paridad SC-003,
        K-11, corregido tras el reviewer final: la primera versión
        inventaba `bin(campo, span)` dentro de `by`, sintaxis que SPL
        real no tiene)."""
        field = self.ts.expect("IDENT", what="un campo de tiempo (ej. _time)").value
        if not self.ts.at_keyword("span"):
            raise QuerySyntaxError(
                "bin necesita 'span=', ej.: bin _time span=5m",
                position=self.ts.peek().pos, query=self.text,
            )
        self.ts.next()
        self.ts.expect("OP", "=", what="'=' después de span")
        seconds, text = parse_span(str(self.parse_value()))
        return TimeBucket(field, seconds, text)

    def parse_rename(self):
        """`rename A AS B[, C AS D...]` — comando real de Splunk, renombra
        columnas (Task 4, SC-004). Hace falta para poder mostrar
        `Parameters{}.Value` (mapping SPL de `mailbox_audit`, Task 2)
        con un nombre legible en `table`."""
        pairs = [self.parse_rename_pair()]
        while self.ts.accept("COMMA"):
            pairs.append(self.parse_rename_pair())
        return Rename(pairs)

    def parse_rename_pair(self):
        old = self.ts.expect("IDENT", what="un campo para renombrar").value
        if not self.ts.at_keyword("as"):
            raise QuerySyntaxError(
                f"rename necesita 'AS' después de '{old}'. "
                f"Ejemplo: rename {old} AS nuevo_nombre",
                position=self.ts.peek().pos, query=self.text,
            )
        self.ts.next()
        new = self.ts.expect("IDENT", what="el nombre nuevo después de 'AS'").value
        return (old, new)

    def parse_aggregation(self):
        tok = self.ts.expect("IDENT", what="una función de agregación")
        func = tok.value.lower()

        if func not in AGG_FUNCS:
            raise UnsupportedError(tok.value, stack="spl")
        if func not in SUPPORTED_AGGS:
            raise UnsupportedError(f"{func}()", stack="spl")

        canonical = "dcount" if func in ("dc", "distinct_count") else func

        arg = None
        if self.ts.accept("LPAREN"):
            if not self.ts.at("RPAREN"):
                arg = self.ts.expect("IDENT", what="un campo").value
            self.ts.expect("RPAREN", what="')'")

        alias = None
        if self.ts.at_keyword("as"):
            self.ts.next()
            alias = self.ts.expect("IDENT", what="un alias después de 'as'").value

        if canonical != "count" and not arg:
            raise QuerySyntaxError(f"{func}() necesita un campo. Ejemplo: {func}(host)")

        return Aggregation(canonical, arg, alias)

    def parse_timechart(self):
        span_seconds, span_text = 60, "1m"
        if self.ts.at_keyword("span"):
            self.ts.next()
            self.ts.expect("OP", "=", what="'=' después de span")
            span_seconds, span_text = parse_span(str(self.parse_value()))

        aggs = [self.parse_aggregation()]
        by = [TimeBucket("_time", span_seconds, span_text)]
        if self.ts.at_keyword("by"):
            self.ts.next()
            by += self.parse_column_list("by")
        return Summarize(aggs, by)

    def parse_search_cmd(self):
        """| search Campo=valor — filtro después del pipe."""
        filters = []
        while not self.ts.at_end() and not self.ts.at("PIPE"):
            if self.ts.at_keyword("and"):
                self.ts.next()
                continue
            field = self.ts.expect("IDENT", what="un campo").value
            self.ts.expect("OP", what="'=' después del campo")
            filters.append(wildcard_to_comparison(field, self.parse_value()))
        if not filters:
            raise QuerySyntaxError("| search necesita al menos un filtro campo=valor")
        return Where(filters[0] if len(filters) == 1 else BoolOp("and", filters))

    def parse_where_cmd(self):
        """| where campo>N — comparaciones numéricas, que la base no permite."""
        field = self.ts.expect("IDENT", what="un campo").value
        op_tok = self.ts.peek()
        if op_tok.kind != "OP":
            raise QuerySyntaxError(
                f"Se esperaba un comparador después de '{field}'",
                position=op_tok.pos, query=self.text,
            )
        self.ts.next()
        op = "==" if op_tok.value == "=" else op_tok.value
        return Where(Comparison(field, op, self.parse_value()))

    def parse_join(self):
        on = self.ts.expect("IDENT", what="el campo de unión").value
        self.ts.expect("LBRACKET", what="'[' con la subbúsqueda del join")

        depth = 1
        start = self.ts.pos
        while depth > 0:
            tok = self.ts.peek()
            if tok.kind == "EOF":
                raise QuerySyntaxError("Falta cerrar ']' en el join")
            if tok.kind == "LBRACKET":
                depth += 1
            elif tok.kind == "RBRACKET":
                depth -= 1
                if depth == 0:
                    break
            self.ts.next()
        end = self.ts.pos
        self.ts.expect("RBRACKET", what="']'")

        sub_tokens = self.ts.tokens[start:end]
        sub_text = " ".join(t.value for t in sub_tokens)
        sub_parser = SPLParser.__new__(SPLParser)
        sub_parser.text = self.text
        sub_parser.ts = TokenStream(sub_tokens + [self.ts.tokens[-1]], self.text)
        right = sub_parser.parse()

        return Join(right.source, on, "inner", right.stages)


def parse_spl(text):
    if not text or not text.strip():
        raise QuerySyntaxError("Query vacía")
    return SPLParser(text).parse()
