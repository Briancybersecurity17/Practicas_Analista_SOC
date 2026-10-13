"""
Log Management: la vista point-and-click sobre el mismo dataset que ya
consulta KQL/SPL (SPEC-v2.5-EDR.md §3).

LA DECISIÓN TÉCNICA CENTRAL
─────────────────────────────
Point-and-click NO es un segundo motor. Cada filtro (campo, operador,
valor) se convierte en el MISMO AST (`Comparison`/`Where`/`BoolOp`) que ya
produce el parser de KQL/SPL, y se corre con `QueryEngine.run_ast()` —
nunca se arma texto KQL para después volver a parsearlo.

LA FRONTERA DE AISLAMIENTO, APLICADA ACÁ
──────────────────────────────────────────
Este módulo recibe un QueryEngine ya construido (por quien lo llama,
server.py) y nunca lee events.yaml/noise.yaml directo. El filtrado de
attck/noise/chain_step lo hace executor.execute(), el mismo camino que ya
usa run() — run_ast() (Task 1) llama a ese mismo execute().
"""

from qast import BoolOp, Comparison, Query, Where

# Los únicos operadores que el parser KQL ya acepta (kql_parser.py). Un
# filtro con cualquier otro valor se rechaza ACÁ, antes de llegar al
# ejecutor — que no valida operadores y fallaría con un KeyError sin
# mensaje útil si uno inválido se le escapara.
VALID_OPS = ("==", "!=", "<", ">", "<=", ">=", "contains", "startswith",
             "endswith", "in")


def _comparison_value(op, value):
    """
    El ejecutor espera que `in` traiga una LISTA de valores discretos
    (`for v in cmp.value` en executor.py) — nunca un string crudo, que
    iteraría sus caracteres uno por uno y daría resultados incorrectos
    sin ningún error. La UI de Log Management solo tiene un <input> de
    texto por filtro, así que para `in` ese texto se interpreta como
    valores separados por comas.
    """
    if op == "in" and isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return value


def build_query(source, filters):
    """
    `filters`: [{"field": str, "op": str, "value": Any}, ...]

    Todos los filtros combinan con AND (BoolOp), igual que dos `where`
    seguidos en KQL/SPL. Sin filtros, el Query no lleva stage Where —
    devuelve la tabla completa, igual que un nombre de tabla solo en KQL.
    """
    comparisons = []
    for f in filters:
        op = f["op"]
        if op not in VALID_OPS:
            raise ValueError(
                f"Operador de Log Management desconocido: {op!r}. "
                f"Válidos: {', '.join(VALID_OPS)}.")
        comparisons.append(
            Comparison(f["field"], op, _comparison_value(op, f["value"])))

    stages = []
    if len(comparisons) == 1:
        stages = [Where(comparisons[0])]
    elif len(comparisons) > 1:
        stages = [Where(BoolOp("and", comparisons))]

    return Query(source=source, source_display=source, stages=stages)


def describe(source, filters):
    """
    El texto KQL equivalente, legible, para lo que armó el point-and-click.

    Se usa en dos lugares: el preview en vivo del frontend (que ya lo
    recalculaba en JS, por su cuenta) y el campo "query" que guarda
    session["queries"] (Task 3) — sin este texto, cualquier consumidor de
    esa lista (publish_case/build_notebook, tracker.query_fluency,
    play.show_history) que hace `entry["query"]` directo revienta con un
    punto-y-click adentro, porque ninguno de esos tres sabe de
    "built_via" (hallado en la revisión final de este plan).
    """
    parts = [f'{f["field"]} {f["op"]} "{f["value"]}"'
              for f in filters if f.get("field") and f.get("value") not in (None, "")]
    return f"{source} | where {' and '.join(parts)}" if parts else source


def run(engine, source, filters):
    """Arma el Query vía build_query() y lo corre con engine.run_ast()."""
    query = build_query(source, filters)
    return engine.run_ast(query)
