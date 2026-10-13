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
        comparisons.append(Comparison(f["field"], op, f["value"]))

    stages = []
    if len(comparisons) == 1:
        stages = [Where(comparisons[0])]
    elif len(comparisons) > 1:
        stages = [Where(BoolOp("and", comparisons))]

    return Query(source=source, source_display=source, stages=stages)


def run(engine, source, filters):
    """Arma el Query vía build_query() y lo corre con engine.run_ast()."""
    query = build_query(source, filters)
    return engine.run_ast(query)
