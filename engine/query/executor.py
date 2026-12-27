"""
Ejecutor del AST sobre un dataset de eventos.

SPEC §4.2.3 / riesgo #2b — este módulo es la frontera de aislamiento:
los eventos entran con su clave de corrección (`attck`, `noise`, `chain_step`)
y NINGUNA fila sale con esos campos. Ver strip_answer_key() en el renderizador
y las verificaciones de test_engine.py.
"""

import json
import re
from datetime import datetime, timezone

from qast import (
    Aggregation, Between, BoolOp, Comparison, Distinct, Extend, Join, Not,
    Project, Rename, Sort, Summarize, TimeBucket, Top, Where,
)
from errors import SchemaError, bil

ANSWER_KEY_FIELDS = {"attck", "noise", "chain_step"}


# ── Utilidades ────────────────────────────────────────────────────────

def parse_time(value):
    """Acepta ISO 8601 con o sin Z, con o sin T."""
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace("Z", "+00:00")
    if " " in text and "T" not in text:
        text = text.replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def looks_like_time(value):
    return isinstance(value, str) and len(value) >= 8 and value[:4].isdigit()


def norm(value):
    """Comparación de strings case-insensitive, como KQL == y SPL =.

    Un campo multivalor (lista, SC-004 Task 4: `Parameters{}.Value`) no es
    hasheable — y termina usado como clave de un set/dict en `distinct`,
    `summarize ... by`, `dcount` y `join` (hallazgo 2, revisión final del
    branch: `TypeError: unhashable type: 'list'` sin manejar en
    `api_query`). Una tupla preserva la igualdad de contenido y SÍ es
    hasheable, así que una lista se normaliza a tupla (recursivo, por si
    hay listas anidadas) antes de usarse como clave. No implementa la
    semántica completa de "un grupo por cada valor" de Splunk real —
    agrupa por la lista entera, que alcanza para no explotar.
    """
    if isinstance(value, list):
        return tuple(norm(v) for v in value)
    return value.lower() if isinstance(value, str) else value


# ── Evaluación de condiciones ─────────────────────────────────────────

def evaluate(condition, row):
    if isinstance(condition, BoolOp):
        if condition.op == "and":
            return all(evaluate(o, row) for o in condition.operands)
        return any(evaluate(o, row) for o in condition.operands)

    if isinstance(condition, Not):
        return not evaluate(condition.operand, row)

    if isinstance(condition, Between):
        raw = row.get(condition.field)
        if raw is None:
            return False
        value, start, end = (parse_time(raw), parse_time(condition.start),
                             parse_time(condition.end))
        if value is None or start is None or end is None:
            return False
        return start <= value <= end

    if isinstance(condition, Comparison):
        return evaluate_comparison(condition, row)

    raise SchemaError(bil(f"Condición no reconocida: {type(condition).__name__}",
                           f"Unrecognized condition: {type(condition).__name__}"))


def evaluate_comparison(cmp, row):
    present = cmp.field in row
    actual = row.get(cmp.field)
    op = cmp.op

    # Campo multivalor de Splunk (SC-004, Task 4): `Parameters{}.Value`
    # puede llegar como una lista de valores en vez de un string plano
    # (lo decide el renderer de Task 5, no esta función). Semántica real
    # de Splunk: `campo{} = "valor"` matchea si CUALQUIER elemento de la
    # lista coincide — se evalúa la MISMA comparación una vez por
    # elemento y se combina con `any`. Un campo con valor plano (el caso
    # común: no todo evento trae varios parámetros) no entra por acá.
    if isinstance(actual, list):
        # Una NEGACIÓN de valor (`campo{} != "x"`, deuda técnica
        # pendiente de la revisión final de SC-004) necesita `all()`, no
        # `any()`: "x" ausente de TODOS los elementos, no solo de uno.
        # Con `any()`, una lista que SÍ contiene "x" igual matcheaba la
        # negación en cuanto CUALQUIER otro elemento difería de "x" --
        # una negación que no excluía de verdad. No toca el caso
        # `campo{} = *` (cmp.value is None, chequeo de existencia más
        # abajo): ahí `any()` sigue siendo la semántica correcta.
        combine = all if (cmp.op == "!=" and cmp.value is not None) else any
        return combine(
            evaluate_comparison(cmp, {**row, cmp.field: element})
            for element in actual
        )

    if op == "in":
        return any(norm(actual) == norm(v) for v in cmp.value)

    if op in ("contains", "startswith", "endswith"):
        if actual is None:
            return False
        text, needle = str(actual).lower(), str(cmp.value).lower()
        return {
            "contains": text.find(needle) >= 0,
            "startswith": text.startswith(needle),
            "endswith": text.endswith(needle),
        }[op]

    # Solo lo usa el compilador Sigma (modificador |re). El motor de queries
    # no expone regex al usuario (SPEC §9bis.3).
    if op == "re":
        if actual is None:
            return False
        try:
            return re.search(str(cmp.value), str(actual), re.IGNORECASE) is not None
        except re.error:
            return False

    # Comodines de una regla Sigma: el compilador ya armó la regex.
    if op == "glob":
        if actual is None:
            return False
        return re.search(cmp.value[0], str(actual), re.IGNORECASE | re.DOTALL) is not None

    if op == "!=" and cmp.value is None:
        return present and actual is not None       # SPL Campo=*

    if actual is None:
        return False

    # Comparación temporal si ambos lados parecen fechas
    if looks_like_time(actual) and looks_like_time(cmp.value):
        a, b = parse_time(actual), parse_time(cmp.value)
        if a and b:
            actual, expected = a, b
        else:
            actual, expected = norm(actual), norm(cmp.value)
    elif isinstance(actual, (int, float)) and isinstance(cmp.value, str):
        try:
            expected = type(actual)(cmp.value)
        except ValueError:
            expected = cmp.value
    elif isinstance(cmp.value, (int, float)) and isinstance(actual, str):
        try:
            actual = type(cmp.value)(actual)
            expected = cmp.value
        except ValueError:
            expected = cmp.value
    else:
        actual, expected = norm(actual), norm(cmp.value)

    try:
        return {
            "==": lambda: actual == expected,
            "!=": lambda: actual != expected,
            "<": lambda: actual < expected,
            ">": lambda: actual > expected,
            "<=": lambda: actual <= expected,
            ">=": lambda: actual >= expected,
        }[op]()
    except TypeError:
        return False


# ── Etapas ────────────────────────────────────────────────────────────

def apply_summarize(rows, stage, time_field="Timestamp"):
    groups = {}

    for row in rows:
        key = []
        labels = {}
        for by in stage.by:
            if isinstance(by, TimeBucket):
                dt = parse_time(row.get(by.field))
                if dt is None:
                    bucket = None
                else:
                    epoch = int(dt.timestamp())
                    floored = epoch - (epoch % by.span_seconds)
                    bucket = datetime.fromtimestamp(floored, tz=timezone.utc)
                    bucket = bucket.strftime("%Y-%m-%dT%H:%M:%SZ")
                key.append(bucket)
                labels[by.output_name()] = bucket
            else:
                value = row.get(by)
                key.append(norm(value))
                labels[by] = value
        groups.setdefault(tuple(key), (labels, []))[1].append(row)

    out = []
    for _, (labels, members) in groups.items():
        record = dict(labels)
        for agg in stage.aggregations:
            record[agg.output_name()] = compute_aggregation(agg, members)
        out.append(record)

    # Orden estable: por el primer bucket de tiempo si lo hay, si no por la 1ª clave
    if stage.by:
        first = stage.by[0]
        name = first.output_name() if isinstance(first, TimeBucket) else first
        out.sort(key=lambda r: (r.get(name) is None, str(r.get(name))))
    return out


def compute_aggregation(agg, rows):
    if agg.func == "count":
        return len(rows)

    values = [r.get(agg.field) for r in rows if r.get(agg.field) is not None]
    if not values:
        return None
    if agg.func == "dcount":
        return len({norm(v) for v in values})
    if agg.func in ("min", "max"):
        if all(looks_like_time(v) for v in values):
            parsed = [p for p in (parse_time(v) for v in values) if p]
            if parsed:
                chosen = min(parsed) if agg.func == "min" else max(parsed)
                return chosen.strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            return min(values) if agg.func == "min" else max(values)
        except TypeError:
            strs = [str(v) for v in values]
            return min(strs) if agg.func == "min" else max(strs)
    return None


def sort_key(rows, field):
    def key(row):
        value = row.get(field)
        if value is None:
            return (2, "")
        if looks_like_time(value):
            dt = parse_time(value)
            if dt:
                return (0, dt.timestamp())
        if isinstance(value, (int, float)):
            return (0, value)
        return (1, str(value).lower())
    return key


def condition_fields(condition):
    """Campos que menciona una condición, recursivamente."""
    fields = set()
    stack = [condition]
    while stack:
        node = stack.pop()
        if isinstance(node, Comparison):
            fields.add(node.field)
        elif isinstance(node, Not):
            stack.append(node.operand)
        elif isinstance(node, BoolOp):
            stack.extend(node.operands)
    return fields


PLACEHOLDERS = ("_", "__", "___", "____", "_____", "______", "_______",
                "________", "campo", "field", "columna", "column")


def missing_column_error(missing, available, table_schema=None, operator=None):
    """
    Error de columna inexistente, didáctico según la CAUSA real.

    Tres causas distintas que el mismo mensaje confundía (v2.0):

    1. **Un hueco de plantilla sin rellenar.** El andamiaje S2 entrega
       `| where ______ == "x"` y el pivoteo por clic deja `| where ____`.
       Si eso llega al motor, el analista no se dio cuenta de que había
       que completarlo — decirle "columna no encontrada: ____" no ayuda.

    2. **La columna existe en la tabla, pero una etapa anterior la
       descartó.** Es el caso que trabó al usuario cinco queries seguidas:
       un `project` antes del `where` deja fuera la columna que el `where`
       necesita. El error decía "no encontrada" y listaba 3 columnas, sin
       mencionar que la columna sí existe y el problema es el ORDEN.

    3. **La columna no existe en ningún lado.** Typo o confusión de stack.
       Ahí sí corresponde listar las disponibles, que es lo que hacía.
    """
    missing = sorted(missing)
    available = sorted(available)
    schema = set(table_schema or ())

    # (1) Huecos de plantilla
    holes = [m for m in missing if m.lower() in PLACEHOLDERS]
    if holes:
        return SchemaError(bil(
            f"Hay un hueco sin completar: {', '.join(holes)}\n"
            f"\n"
            f"   Eso no es un nombre de columna — es un espacio que te dejó\n"
            f"   el andamiaje (o el pivoteo por clic) para que lo llenes vos.\n"
            f"\n"
            f"   Reemplazalo por una de estas:\n"
            f"   {', '.join(available) or '(sin columnas)'}",
            f"There's an unfilled placeholder: {', '.join(holes)}\n"
            f"\n"
            f"   That isn't a column name — it's a blank the scaffolding\n"
            f"   (or click-to-pivot) left for you to fill in.\n"
            f"\n"
            f"   Replace it with one of these:\n"
            f"   {', '.join(available) or '(no columns)'}"
        ))

    # (2) Existía en la tabla y una etapa anterior la descartó
    dropped = [m for m in missing if m in schema]
    if dropped:
        names = ", ".join(dropped)
        n = len(available)
        return SchemaError(bil(
            f"La columna {names} existe en la tabla, pero ya no está acá.\n"
            f"\n"
            f"   Una etapa anterior del pipeline la descartó. Lo que llega a\n"
            f"   este `{operator or 'operador'}` son solo estas columnas:\n"
            f"   {', '.join(available)}\n"
            f"\n"
            f"   El pipeline corre de arriba hacia abajo, y cada etapa solo ve\n"
            f"   lo que le pasó la anterior. Si un `project` se queda con\n"
            f"   {len(available)} columna{'s' if len(available) != 1 else ''}, "
            f"para las etapas siguientes las demás no existen.\n"
            f"\n"
            f"   Dos formas de arreglarlo:\n"
            f"     · mové el filtro ARRIBA del `project`\n"
            f"     · o agregá {names} a la lista del `project`",
            f"The column {names} exists in the table, but it's no longer here.\n"
            f"\n"
            f"   An earlier stage of the pipeline dropped it. All that reaches\n"
            f"   this `{operator or 'operator'}` are these columns:\n"
            f"   {', '.join(available)}\n"
            f"\n"
            f"   The pipeline runs top to bottom, and each stage only sees\n"
            f"   what the previous one passed on. If a `project` keeps\n"
            f"   {n} column{'s' if n != 1 else ''}, "
            f"the rest don't exist for the stages after it.\n"
            f"\n"
            f"   Two ways to fix it:\n"
            f"     · move the filter ABOVE the `project`\n"
            f"     · or add {names} to the `project` list"
        ))

    # (3) No existe en ninguna parte
    return SchemaError(bil(
        f"Columna no encontrada: {', '.join(missing)}\n"
        f"   Columnas disponibles: {', '.join(available)}",
        f"Column not found: {', '.join(missing)}\n"
        f"   Available columns: {', '.join(available)}"
    ))


# Etapas que cambian la FORMA de las filas: después de una de estas, una
# columna que no llega ya no existe para el resto del pipeline (hay que
# avisar "una etapa anterior la descartó"). Antes de cualquiera de ellas,
# una columna de la tabla que no trae valor en las filas actuales es un
# campo OPCIONAL vacío (ej. Parameters de OfficeActivity, que solo trae
# valor en las operaciones de reglas) — en Kusto/Splunk real eso no es
# un error, da vacío.
SHAPING_STAGES = (Project, Summarize, Distinct)


def apply_stage(rows, stage, dataset=None, renderer=None, table_schema=None,
                shaped=True):
    if isinstance(stage, Where):
        # Un campo inexistente en el `where` tiene que fallar, no devolver
        # cero filas en silencio. El silencio es peor que el error: el
        # analista concluye "no hay actividad" cuando lo que hizo fue
        # escribir mal el nombre del campo, y actúa sobre una conclusión
        # falsa. Sentinel y Splunk también fallan acá.
        if rows:
            known = set()
            for r in rows:
                known.update(r.keys())
            if not shaped and table_schema:
                known |= set(table_schema)
            missing = [f for f in condition_fields(stage.condition)
                       if f not in known]
            if missing:
                raise missing_column_error(missing, known, table_schema,
                                           "where")
        return [r for r in rows if evaluate(stage.condition, r)]

    if isinstance(stage, Project):
        missing = [c for c in stage.columns
                   if rows and not any(c in r for r in rows)
                   and (shaped or c not in (table_schema or ()))]
        if missing and rows:
            raise missing_column_error(missing, rows[0].keys(), table_schema,
                                       "project")
        return [{c: r.get(c) for c in stage.columns} for r in rows]

    if isinstance(stage, Rename):
        # `rename A AS B[, C AS D...]` (SPL, Task 4). Los pares se
        # aplican EN ORDEN sobre las filas, así que `rename A AS B,
        # B AS C` encadena como se espera (A termina en C). La
        # existencia de cada `old` se valida contra el estado ACTUAL,
        # no contra las filas originales -- si no fuera así, el `old`
        # de un par encadenado (p. ej. `tmp` en `A AS tmp, tmp AS B`)
        # saldría como "no encontrado" aunque el par anterior ya lo creó.
        current = [dict(r) for r in rows]
        for old, new in stage.pairs:
            if current and not any(old in r for r in current):
                raise missing_column_error([old], current[0].keys(),
                                           table_schema, "rename")
            for row in current:
                if old in row:
                    row[new] = row.pop(old)
        return current

    if isinstance(stage, Sort):
        return sorted(rows, key=sort_key(rows, stage.field), reverse=stage.descending)

    if isinstance(stage, Summarize):
        return apply_summarize(rows, stage)

    if isinstance(stage, Distinct):
        seen, out = set(), []
        for row in rows:
            key = tuple(norm(row.get(c)) for c in stage.columns)
            if key not in seen:
                seen.add(key)
                out.append({c: row.get(c) for c in stage.columns})
        return out

    if isinstance(stage, Top):
        if stage.by_field:
            rows = sorted(rows, key=sort_key(rows, stage.by_field),
                          reverse=stage.descending)
        return rows[: stage.count]

    if isinstance(stage, Join):
        return apply_join(rows, stage, dataset, renderer)

    if isinstance(stage, TimeBucket):
        # Comando SPL real `bin <campo> span=<intervalo>` (K-11, SC-003):
        # redondea el campo de tiempo de cada fila a su intervalo, in
        # place, para que el `stats ... by` que sigue agrupe por ese
        # campo como uno más. Corregido tras el reviewer final: la
        # primera versión inventaba `bin(campo, span)` como función
        # dentro de `by`, sintaxis que SPL real no tiene.
        out = []
        for row in rows:
            dt = parse_time(row.get(stage.field))
            if dt is None:
                bucket = None
            else:
                epoch = int(dt.timestamp())
                floored = epoch - (epoch % stage.span_seconds)
                bucket = datetime.fromtimestamp(floored, tz=timezone.utc)
                bucket = bucket.strftime("%Y-%m-%dT%H:%M:%SZ")
            new_row = dict(row)
            new_row[stage.field] = bucket
            out.append(new_row)
        return out

    if isinstance(stage, Extend):
        # Mismo guard que Project/Rename (trampa #7: el error tiene que
        # nombrar la causa, no el síntoma) -- sin esto, `extend X =
        # tostring(Campo)` sobre un typo da X=None en silencio para
        # todas las filas, y el alumno debuggea por qué X está vacío en
        # vez de ver de entrada que el campo no existe.
        #
        # El chequeo original solo miraba las filas que llegan a esta
        # etapa (ya filtradas por un `where` anterior), no `table_schema`
        # (la tabla completa, antes de cualquier etapa). Un campo
        # OPCIONAL que existe en el esquema pero no aparece en ninguna de
        # las filas que sobrevivieron al `where` -- ej. `Parameters` de
        # `mailbox_audit`, que solo trae valor en `New-InboxRule` -- caía
        # en la rama de "columna no encontrada" con un mensaje que
        # acusaba a un `project` que no existe. En Kusto real, `extend`
        # sobre una columna del esquema sin valor da vacío, no error.
        # Bug real encontrado por bug-hunter (revisión final de deuda
        # técnica), confirmado ejecutando la query sobre el toy dataset
        # de SC-004. Solo es "no encontrada" si falta de los DOS lados:
        # ni en table_schema (la tabla completa) ni en las filas actuales
        # (cubre un campo agregado recién por un `join` anterior, que
        # table_schema -- tomado antes de cualquier etapa -- no conoce).
        if (rows and stage.path not in table_schema
                and not any(stage.path in r for r in rows)):
            raise missing_column_error([stage.path], rows[0].keys(),
                                       table_schema, "extend")
        return [extend_row(row, stage) for row in rows]

    raise SchemaError(bil(f"Etapa no reconocida: {type(stage).__name__}",
                           f"Unrecognized stage: {type(stage).__name__}"))


def tostring_value(value):
    """`tostring()` de KQL (SC-004, Task 3).

    Toda ruta plana (string u otro escalar) es, en la práctica, un no-op
    explícito o un cast a texto. Un campo multivalor SÍ es alcanzable
    hoy sin pasar por el renderer de dinámicas (ej. `parameters` de
    mailbox_audit, una lista real -- ver schema/event-types.yaml y el
    toy dataset de SC-004): deuda técnica pendiente de la revisión final
    de SC-004, `str(lista)` daba el repr de Python (comillas simples),
    no la serialización dynamic→string real de Kusto (JSON, comillas
    dobles). `json.dumps` no es idéntico al serializador real de Kusto
    en todos los casos, pero es la aproximación correcta para listas de
    strings -- el único caso que el motor produce hoy.
    """
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, (list, dict)):
        return json.dumps(value)
    return str(value)


def extend_row(row, stage):
    new_row = dict(row)
    new_row[stage.name] = tostring_value(row.get(stage.path))
    return new_row


def apply_join(left_rows, stage, dataset, renderer):
    if dataset is None or renderer is None:
        raise SchemaError(bil("join necesita acceso al dataset completo",
                               "join needs access to the full dataset"))

    right_rows = renderer(stage.table)
    # El subquery es una query completa sobre OTRA tabla: necesita su
    # propio esquema (ronda sellada de SC-004 — sin esto, un `extend`
    # dentro del subquery, el pivote real `(OfficeActivity | extend
    # AADSessionId = tostring(AppAccessContext.AADSessionId))`, explotaba
    # con TypeError en vez de correr o dar un error que nombre la causa).
    right_schema = set()
    for r in right_rows:
        right_schema.update(r.keys())
    right_schema -= set(ANSWER_KEY_FIELDS)
    shaped = False
    for sub in stage.subquery:
        right_rows = apply_stage(right_rows, sub, dataset, renderer,
                                 table_schema=right_schema, shaped=shaped)
        shaped = shaped or isinstance(sub, SHAPING_STAGES)

    # Splunk con `max=N` se queda con las PRIMERAS N de la subbúsqueda, que
    # sin un `sort`/`top` llega de lo más nuevo a lo más viejo.
    if stage.max_matches and not any(isinstance(s, (Sort, Top))
                                     for s in stage.subquery):
        right_rows = sorted(right_rows, key=lambda r: str(r.get("_time") or ""),
                            reverse=True)

    if stage.on_left is not None:
        # Sintaxis nueva (SC-004): `$left.CampoA == $right.CampoB` — los
        # dos lados pueden llamarse distinto. Si el campo no existe en
        # una fila (típicamente un nombre mal escrito), esa fila no
        # matchea nada — a diferencia de usar norm(row.get(campo)) a
        # secas, que normalizaría la ausencia a None y haría que TODAS
        # las filas sin el campo matchearan entre sí (join cruzado
        # falso, no lo que pide el test de "columna inexistente").
        #
        # Hallazgo 3 (Review Focus del plan, revisión final del branch):
        # un `project` ANTERIOR al join materializa la columna faltante
        # con valor None EXPLÍCITO (la clave está presente, no ausente)
        # — el guard de arriba (`right_key in row`) no lo detecta, así
        # que esas filas terminaban indexadas bajo la clave `None` y se
        # fusionaban entre sí como si `None == None` fuera un match
        # válido (producto cruzado falso). Tratamos None como ausente,
        # igual que un campo directamente faltante.
        left_key, right_key = stage.on_left, stage.on_right
        index = {}
        for row in right_rows:
            if right_key in row and row.get(right_key) is not None:
                index.setdefault(norm(row.get(right_key)), []).append(row)

        def left_key_fn(left):
            if left_key not in left or left.get(left_key) is None:
                return object()
            return norm(left[left_key])

        return merge_join_matches(
            left_rows, index, key_fn=left_key_fn, kind=stage.kind,
        )

    # Sintaxis vieja (retrocompat, SC-003 ya la usa): mismo nombre de
    # campo en ambos lados. Mismo bug que $left/$right (arriba): un
    # campo ausente o None explícito no debe contar como match contra
    # otro campo ausente/None -- sin este guard, "None == None" produce
    # un producto cruzado falso igual que pasaba en la sintaxis nueva
    # antes del fix de la revisión final de SC-004 (deuda técnica
    # pendiente, afecta a SC-003).
    index = {}
    for row in right_rows:
        if stage.on in row and row.get(stage.on) is not None:
            index.setdefault(norm(row.get(stage.on)), []).append(row)

    def old_key_fn(left):
        if stage.on not in left or left.get(stage.on) is None:
            return object()
        return norm(left[stage.on])

    return merge_join_matches(
        left_rows, index, key_fn=old_key_fn, kind=stage.kind,
        max_matches=stage.max_matches, overwrite=stage.overwrite,
    )


def merge_join_matches(left_rows, index, key_fn, kind, max_matches=0,
                       overwrite=None):
    """KQL: la columna repetida de la derecha sale con sufijo `1`. SPL
    (`overwrite`): no hay sufijos, el valor de la derecha pisa al otro."""
    out = []
    for left in left_rows:
        matches = index.get(key_fn(left), [])
        if max_matches:
            matches = matches[:max_matches]
        if matches:
            for right in matches:
                merged = dict(left)
                for k, v in right.items():
                    if k not in left:
                        merged[k] = v
                    elif overwrite is None:
                        merged[f"{k}1"] = v
                    elif overwrite and v is not None:
                        merged[k] = v
                out.append(merged)
        elif kind == "leftouter":
            out.append(dict(left))
    return out


# ── Entrada principal ─────────────────────────────────────────────────

def strip_answer_key(rows):
    """Red de seguridad final. SPEC §4.2.3, riesgo #2b."""
    return [{k: v for k, v in r.items() if k not in ANSWER_KEY_FIELDS} for r in rows]


def execute(query, rows_for_source, limit=None):
    """
    query          : AST de parse_kql/parse_spl
    rows_for_source: callable(nombre_fuente) -> filas ya renderizadas al stack
    """
    rows = rows_for_source(query.source)

    # El esquema de la tabla ANTES de cualquier etapa. Sin esto, un error
    # de columna no puede distinguir "no existe" de "existe pero un
    # `project` anterior la descartó" — y esa diferencia es la que trabó a
    # cinco queries seguidas (v2.0).
    # Todas las filas, no una muestra: un campo opcional de la tabla
    # (ItemName, Parameters, AppAccessContext.AADSessionId en
    # OfficeActivity) puede no aparecer en las primeras N filas y el
    # guard de `extend` lo daría por inexistente.
    table_schema = set()
    for r in rows:
        table_schema.update(r.keys())
    table_schema -= set(ANSWER_KEY_FIELDS)

    shaped = False
    for stage in query.stages:
        rows = apply_stage(rows, stage, dataset=True,
                           renderer=rows_for_source,
                           table_schema=table_schema, shaped=shaped)
        shaped = shaped or isinstance(stage, SHAPING_STAGES)

    rows = strip_answer_key(rows)
    truncated = False
    if limit and len(rows) > limit:
        rows, truncated = rows[:limit], True
    return rows, truncated
