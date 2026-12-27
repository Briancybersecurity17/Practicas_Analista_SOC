"""
Compilador Sigma → AST del motor de queries.

SPEC §10.1 — la simetría que hace esto barato:

    escenario.yaml  (eventos neutrales)   ──▶ renderer ──▶  KQL / SPL
    regla.sigma     (detección neutral)   ──▶ backend  ──▶  KQL / SPL

El `logsource.category` de Sigma y nuestro `type` del formato neutral son el
MISMO vocabulario. Por eso la pista de detección se monta casi gratis sobre
la infraestructura de los escenarios.

Subconjunto soportado (riesgo #10): modificadores `contains`, `startswith`,
`endswith`, `all`, `re`, y condiciones con `and`/`or`/`not`/`1 of`/`all of`.
"""

import re as _re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "query"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import i18n_msg  # noqa: E402  (errores de la regla en el idioma del pedido)

from qast import BoolOp, Comparison, Not, Query, Where  # noqa: E402

SUPPORTED_MODIFIERS = {"contains", "startswith", "endswith", "all", "re"}

UNSUPPORTED_HINTS = {
    "base64": "Los modificadores de base64 no están soportados en este lab.",
    "base64offset": "Los modificadores de base64 no están soportados.",
    "cidr": "El modificador |cidr no está soportado. Usá startswith sobre la IP.",
    "windash": "El modificador |windash no está soportado.",
    "utf16": "Los modificadores de encoding no están soportados.",
    "wide": "Los modificadores de encoding no están soportados.",
}


class SigmaError(Exception):
    """La regla no se puede compilar."""


def parse_rule(text):
    """Lee una regla Sigma desde YAML y valida su estructura mínima."""
    try:
        rule = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise SigmaError(i18n_msg.tr("srv.sigma.rule.yaml", e=e))

    if not isinstance(rule, dict):
        raise SigmaError(i18n_msg.tr("srv.sigma.rule.not.map"))

    for required in ("title", "logsource", "detection"):
        if required not in rule:
            raise SigmaError(i18n_msg.tr("srv.sigma.rule.missing.field",
                                         field=required))

    detection = rule["detection"]
    if "condition" not in detection:
        raise SigmaError(i18n_msg.tr("srv.sigma.rule.no.condition"))

    logsource = rule["logsource"]
    category = logsource.get("category")
    product = logsource.get("product")
    service = logsource.get("service")
    if not category and not (product and service):
        raise SigmaError(i18n_msg.tr("srv.sigma.rule.no.category"))

    return rule


def split_field(key):
    """'CommandLine|contains|all' → ('CommandLine', ['contains', 'all'])"""
    parts = key.split("|")
    field = parts[0]
    modifiers = [m.strip().lower() for m in parts[1:]]

    for m in modifiers:
        if m in UNSUPPORTED_HINTS:
            raise SigmaError(i18n_msg.tr(
                "srv.sigma.rule.mod.unsupported", m=m,
                hint=i18n_msg.tr(f"srv.sigma.rule.hint.{m}"),
                supported=", ".join(sorted(SUPPORTED_MODIFIERS))))
        if m not in SUPPORTED_MODIFIERS:
            raise SigmaError(i18n_msg.tr(
                "srv.sigma.rule.mod.unknown", m=m,
                supported=", ".join(sorted(SUPPORTED_MODIFIERS))))
    return field, modifiers


def _translate_initiated_value(column, value):
    """
    'Initiated' en Sigma es booleano (¿este host inició la conexión?),
    pero ninguno de los dos stacks lo representa como True/False real
    (R-30, mismo origen que R-09/R-11 del renderizador): ActionType usa
    un valor de evento, Initiated usa el string "true"/"false". Acepta
    YAML bool o string, sin distinguir mayúsculas.
    """
    outbound = str(value).strip().lower() in ("true", "1", "yes")
    if column == "ActionType":
        return "ConnectionSuccess" if outbound else "InboundConnectionAccepted"
    if column == "Initiated":
        return "true" if outbound else "false"
    return value


def _translate_activitydetails_value(value):
    """
    'ActivityDetails' en reglas Sigma reales de Entra ID distingue
    sign-in interactivo ("Sign-ins") de no interactivo ("Non-interactive
    user sign-ins"), pero el motor representa ese mismo eje con el
    string "true"/"false" de is_interactive (ver schema/event-types.yaml
    y el toy dataset de SC-004) -- mismo patrón que
    _translate_initiated_value para 'Initiated'. Deuda técnica pendiente
    de la revisión final de SC-004: sin esto, el literal "Sign-ins"
    nunca matcheaba el valor real ("true"), dando 0 TP siempre.
    """
    return "true" if str(value).strip().lower() == "sign-ins" else "false"


# `*` (cualquier tira) y `?` (un carácter) son comodines en Sigma; `\\*`,
# `\\?` y `\\\\` son el carácter literal. Una barra sola antes de otra cosa
# queda literal (`C:\\Windows`), como en la especificación.
def _wildcard_parts(value):
    """[("lit", c) | ("*",) | ("?",)] — None si el valor no tiene comodines."""
    parts, i, wild = [], 0, False
    while i < len(value):
        c = value[i]
        if c == "\\" and i + 1 < len(value) and value[i + 1] in "*?\\":
            parts.append(("lit", value[i + 1]))
            i += 2
            continue
        if c in "*?":
            parts.append((c,))
            wild = True
        else:
            parts.append(("lit", c))
        i += 1
    return parts if wild else None


def _literal(value):
    if not isinstance(value, str):
        return value
    return value.replace("\\*", "*").replace("\\?", "?")


def _glob(column, parts, modifier):
    """
    Comparación con comodines: `(regex, patrón SPL)`. El motor evalúa la
    regex; la query mostrada usa el `*` nativo de SPL, que no tiene comodín
    de un carácter (`?` se muestra como `*`, lo mismo que hace el backend
    Splunk de pySigma). Para KQL van los tramos literales entre comodines
    (`segs`): el primero ancla el principio y el último el final, y la query
    se arma con startswith/contains/endswith, que la consola del lab sí
    corre (no tiene regex). `?` se aproxima como `*`, igual que en SPL.
    """
    regex = "".join(_re.escape(p[1]) if p[0] == "lit" else
                    (".*" if p[0] == "*" else ".") for p in parts)
    spl = "".join(p[1] if p[0] == "lit" else "*" for p in parts)
    segs = [""]
    for p in parts:
        if p[0] == "lit":
            segs[-1] += p[1]
        else:
            segs.append("")
    if modifier in (None, "startswith"):
        regex = "^" + regex
    else:
        spl = "*" + spl
        segs.insert(0, "")
    if modifier in (None, "endswith"):
        regex += "$"
    else:
        spl += "*"
        segs.append("")
    return Comparison(column, "glob", (regex, spl, tuple(segs)))


def build_comparison(field, modifiers, value, column_for):
    """Un par campo/valor de Sigma → una condición del AST."""
    column = column_for(field)

    if field.lower() == "initiated":
        value = _translate_initiated_value(column, value)
    elif field.lower() == "activitydetails":
        value = _translate_activitydetails_value(value)

    if "re" in modifiers:
        return Comparison(column, "re", value)
    parts = _wildcard_parts(value) if isinstance(value, str) else None
    if parts:
        modifier = next((m for m in ("contains", "startswith", "endswith")
                         if m in modifiers), None)
        return _glob(column, parts, modifier)
    value = _literal(value)
    if "contains" in modifiers:
        return Comparison(column, "contains", value)
    if "startswith" in modifiers:
        return Comparison(column, "startswith", value)
    if "endswith" in modifiers:
        return Comparison(column, "endswith", value)
    return Comparison(column, "==", value)


def build_selection(block, column_for):
    """
    Un bloque de detección → condición.

    Dentro de un bloque: los campos se combinan con AND.
    Una lista de valores en un campo: OR (salvo que lleve |all).
    """
    if isinstance(block, list):
        # Lista de mapas: OR entre ellos
        return BoolOp("or", [build_selection(b, column_for) for b in block])

    if not isinstance(block, dict):
        raise SigmaError(i18n_msg.tr("srv.sigma.rule.bad.block",
                                     block=repr(block)))

    conditions = []
    for key, value in block.items():
        field, modifiers = split_field(key)
        if isinstance(value, list):
            parts = [build_comparison(field, modifiers, v, column_for) for v in value]
            op = "and" if "all" in modifiers else "or"
            conditions.append(parts[0] if len(parts) == 1 else BoolOp(op, parts))
        else:
            conditions.append(build_comparison(field, modifiers, value, column_for))

    if not conditions:
        raise SigmaError(i18n_msg.tr("srv.sigma.rule.empty.block"))
    return conditions[0] if len(conditions) == 1 else BoolOp("and", conditions)


def resolve_condition(expr, blocks):
    """
    Evalúa la expresión `condition` de Sigma.

    Soporta: nombres de bloque, and/or/not, paréntesis, '1 of x*',
    'all of x*', 'them'.
    """
    # El `*` tiene que quedar pegado al nombre: "filter_*" es un token, no
    # "filter_" seguido de basura. Con \b el asterisco se perdía y
    # `not 1 of filter_*` — la construcción más común en reglas endurecidas —
    # no compilaba.
    tokens = _re.findall(r"\(|\)|[\w*]+", expr.lower())
    pos = [0]

    def peek():
        return tokens[pos[0]] if pos[0] < len(tokens) else None

    def take():
        tok = peek()
        if tok is not None:
            pos[0] += 1
        return tok

    def matching(pattern):
        if pattern == "them":
            names = list(blocks)
        elif pattern.endswith("*"):
            prefix = pattern[:-1]
            names = [n for n in blocks if n.lower().startswith(prefix)]
        else:
            names = [n for n in blocks if n.lower() == pattern]
        if not names:
            raise SigmaError(i18n_msg.tr(
                "srv.sigma.rule.cond.unknown", pattern=pattern,
                blocks=", ".join(n for n in blocks if n != "condition")))
        return [blocks[n] for n in names]

    def primary():
        tok = take()
        if tok is None:
            raise SigmaError(i18n_msg.tr("srv.sigma.rule.cond.end"))
        if tok == "(":
            inner = parse_or()
            if take() != ")":
                raise SigmaError(i18n_msg.tr("srv.sigma.rule.cond.paren"))
            return inner
        if tok == "not":
            return Not(primary())
        if tok in ("1", "all"):
            nxt = take()
            if nxt != "of":
                raise SigmaError(i18n_msg.tr("srv.sigma.rule.cond.of",
                                             tok=tok))
            pattern = take()
            parts = matching(pattern)
            if tok == "1":
                return parts[0] if len(parts) == 1 else BoolOp("or", parts)
            return parts[0] if len(parts) == 1 else BoolOp("and", parts)
        parts = matching(tok)
        return parts[0] if len(parts) == 1 else BoolOp("or", parts)

    def parse_and():
        operands = [primary()]
        while peek() == "and":
            take()
            operands.append(primary())
        return operands[0] if len(operands) == 1 else BoolOp("and", operands)

    def parse_or():
        operands = [parse_and()]
        while peek() == "or":
            take()
            operands.append(parse_and())
        return operands[0] if len(operands) == 1 else BoolOp("or", operands)

    result = parse_or()
    if pos[0] != len(tokens):
        raise SigmaError(i18n_msg.tr("srv.sigma.rule.cond.rest",
                                     rest=" ".join(tokens[pos[0]:])))
    return result


def _spl_sourcetype(spec, category, host_os, events):
    """
    El sourcetype SPL real para los datos de este escenario.

    `os_sourcetypes` (ej. "sysmon:linux") es la variante que usan los hosts
    Linux — sin esto, mostrar siempre el sourcetype Windows por defecto
    significa que pegar la query compilada en la consola real (que sí
    filtra por host_os, a diferencia de measure()) da 0 filas para un
    escenario íntegramente Linux como SC-002.
    """
    default = spec["sourcetype"]
    overrides = spec.get("os_sourcetypes")
    if not overrides or not host_os or not events:
        return default
    for event in events:
        if event.get("type") != category:
            continue
        os_name = host_os.get(event.get("host"))
        if os_name in overrides:
            return overrides[os_name]
    return default


def _spl_sourcetype_names(spec):
    """
    Todo nombre de sourcetype bajo el que esta tabla puede aparecer en SPL
    -- el default MÁS cualquier variante de `os_sourcetypes` -- sin
    depender de qué eventos están cargados. Mismo criterio ESTÁTICO que
    usa `engine._build_source_index()` (de ahí sale el `len(types) > 1`
    que dispara la inyección de EventID/EventCode en el motor): si el
    mapping declara que una tabla puede compartir un sourcetype, el motor
    la trata como colisión siempre, exista o no ese otro tipo en el
    dataset cargado.

    Antes de este fix, la colisión se decidía con `_spl_sourcetype(
    other_spec, ..., events)`: solo detectaba la colisión si el dataset
    de ESTA compilación traía al menos un evento Linux de la otra
    categoría. Una regla de `process_creation` sobre un dataset sin
    eventos `network_connection`/`file_create` en host Linux no veía la
    colisión con "sysmon:linux", aunque el motor SIEMPRE la trata como
    tal al renderizar (hallazgo real de bug-hunter, revisión final de
    deuda técnica).
    """
    names = {spec["sourcetype"].lower()}
    names.update(v.lower() for v in spec.get("os_sourcetypes", {}).values())
    return names


def resolve_category(rule):
    """
    `logsource.category` si la regla lo trae, o resuelto vía
    `PRODUCT_SERVICE_TO_NEUTRAL` para reglas de nube sin category (Entra
    ID/M365 — R-20 del diseño de SC-004, verificado contra
    azure_legacy_authentication_protocols.yml real de SigmaHQ:
    logsource: {product: azure, service: signinlogs}, sin category).

    Extraído de `compile_rule` (hallazgo 1, revisión final del branch
    SC-004): `measure.compile_to_query_text` indexaba
    `rule["logsource"]["category"]` directo, dando un KeyError sin
    manejar para una regla product/service. Ahora los dos reusan esta
    misma resolución.
    """
    category = rule["logsource"].get("category")
    if category:
        # El nombre de SigmaHQ es `file_event`; el del formato neutral,
        # `file_create`. Valen los dos.
        return CATEGORY_ALIASES.get(category, category)

    product = (rule["logsource"].get("product") or "").lower()
    service = (rule["logsource"].get("service") or "").lower()
    category = PRODUCT_SERVICE_TO_NEUTRAL.get((product, service))
    if not category:
        raise SigmaError(i18n_msg.tr(
            "srv.sigma.rule.bad.product", product=product, service=service,
            available=", ".join(sorted(
                p + "/" + s for p, s in PRODUCT_SERVICE_TO_NEUTRAL))))
    return category


def compile_rule(rule, stack, mapping, host_os=None, events=None):
    """
    Regla Sigma → Query del motor.

    `mapping` es schema/mappings/{stack}.yaml: el mismo que usa el
    renderizador de escenarios. Esa es la simetría de §10.1.

    `host_os`/`events` son opcionales (§10.4, texto mostrado al alumno):
    con ellos, el sourcetype SPL resuelve a la variante real que usan los
    datos del escenario (ver `_spl_sourcetype`). Sin ellos, el
    comportamiento es el de siempre.
    """
    category = resolve_category(rule)

    if category not in mapping["tables"]:
        raise SigmaError(i18n_msg.tr(
            "srv.sigma.rule.bad.category", category=category,
            available=", ".join(sorted(
                "file_event" if t == "file_create" else t
                for t in mapping["tables"]))))

    spec = mapping["tables"][category]
    source = (spec["table"] if stack == "kql"
              else _spl_sourcetype(spec, category, host_os, events))

    # Sigma usa nombres de campo de Sysmon; hay que traducirlos al stack.
    # El mapeo neutral ya tiene la correspondencia en los dos sentidos.
    sysmon_to_neutral = {}
    spl_tables = mapping if stack == "spl" else None
    for neutral, column in spec["fields"].items():
        sysmon_to_neutral.setdefault(column.lower(), neutral)

    def column_for(sigma_field):
        """Nombre de campo de Sigma → columna del stack elegido."""
        key = sigma_field.lower()
        # Si ya es una columna de este stack, se usa tal cual
        for neutral, column in spec["fields"].items():
            if column.lower() == key:
                return column
        # Si es un nombre de Sysmon, se traduce por el neutral equivalente
        neutral = SIGMA_FIELD_TO_NEUTRAL.get(key)
        if neutral and neutral in spec["fields"]:
            return spec["fields"][neutral]
        # Vocabulario de campo propio de las reglas Sigma de Entra/M365
        # (ActivityDetails/ClientApp/Username — no son columnas de
        # Sentinel, Task 7). Tabla separada de SIGMA_FIELD_TO_NEUTRAL:
        # no es convención Sysmon, es la de las reglas reales de Azure AD.
        neutral = ENTRA_SIGMA_FIELD_TO_NEUTRAL.get(key)
        if neutral and neutral in spec["fields"]:
            return spec["fields"][neutral]
        # El nombre de campo NEUTRAL de la tabla (SC-004, mailbox_audit):
        # `Parameters` es columna en KQL (OfficeActivity) pero en SPL la
        # columna real es el multivalor `Parameters{}.Value` — sin esto,
        # la misma regla compilaba en un stack y no en el otro.
        if key in spec["fields"]:
            return spec["fields"][key]
        # Columnas comunes (ts/host/user) — una tabla con common_override
        # (SC-003: SecurityEvent) usa SU columna, no la genérica del
        # mapping (hallado por el reviewer final, ya lo marcaba el
        # diseño: "revisar también sigma/compiler.py:280").
        common_override = spec.get("common_override", {})
        for common_neutral, common_col in mapping["common"].items():
            common_col = common_override.get(common_neutral, common_col)
            if common_col.lower() == key or common_neutral == key:
                return common_col
        # EventID/EventCode: la columna constante que distingue tipos que
        # comparten tabla (Task 2/4) — no es un campo de `fields`, es
        # inyectada por el motor.
        if key in ("eventid", "eventcode") and "event_id" in spec:
            return spec.get("event_id_column", "EventID") if stack == "spl" else "EventID"
        raise SigmaError(i18n_msg.tr(
            "srv.sigma.rule.bad.field", field=sigma_field,
            available=", ".join(sorted(set(spec["fields"].values())))))

    detection = rule["detection"]
    blocks = {}
    for name, block in detection.items():
        if name == "condition":
            continue
        blocks[name] = build_selection(block, column_for)

    if not blocks:
        raise SigmaError(i18n_msg.tr("srv.sigma.rule.no.blocks"))

    condition = resolve_condition(str(detection["condition"]), blocks)

    # Hallazgo 4 (revisión final del branch SC-004): cloud_signin y
    # cloud_signin_noninteractive comparten sourcetype+index en SPL
    # (azure:monitor:aad) y se distinguen solo por `event_id_column`
    # (Task 2/4). Sin un filtro explícito, una regla sin selección propia
    # sobre esa columna cuela el OTRO tipo que comparte sourcetype — el
    # TP/FP medido difiere según el stack, que es justo lo que una regla
    # de detección nunca debería hacer. Las búsquedas reales de Splunk
    # ESCU agregan `category=SignInLogs` explícito por este motivo; acá
    # se agrega automáticamente al compilar, para no depender de que cada
    # regla Sigma lo declare.
    #
    # La colisión también existe entre process_creation/network_connection/
    # file_create de SC-002 (los 3 comparten "sysmon:linux" vía
    # os_sourcetypes). Se decide por MAPPING (`_spl_sourcetype_names`),
    # no por qué eventos trae el dataset de esta compilación -- ver el
    # docstring de ese helper. El caso cloud (sin os_sourcetypes, `source`
    # == default siempre) sigue comportándose exactamente igual.
    if stack == "spl":
        event_id_column = spec.get("event_id_column")
        if event_id_column and source and any(
            other_category != category
            and source.lower() in _spl_sourcetype_names(other_spec)
            for other_category, other_spec in mapping["tables"].items()
        ):
            condition = BoolOp("and", [
                condition,
                Comparison(event_id_column, "==", spec["event_id"]),
            ])

    return Query(source=source, source_display=source, stages=[Where(condition)])


# Nombres de campo de Sigma (convención Sysmon) → nuestro formato neutral.
# Es la tabla que permite escribir reglas Sigma estándar y correrlas en
# cualquiera de los dos stacks.
SIGMA_FIELD_TO_NEUTRAL = {
    "parentimage": "parent.image",
    "parentcommandline": "parent.cmdline",
    "parentprocessid": "parent.pid",
    "image": "process.image",
    "commandline": "process.cmdline",
    "processid": "process.pid",
    "integritylevel": "integrity",
    "sha256": "hashes.sha256",
    "hashes": "hashes.sha256",
    "destinationip": "dst.ip",
    "destinationport": "dst.port",
    "destinationhostname": "dst.hostname",
    "protocol": "protocol",
    "initiated": "direction",
    "queryname": "query",
    "queryresults": "answer",
    "querytype": "record_type",
    "targetfilename": "file.path",
    "targetobject": "registry.key",
    "details": "registry.data",
    "eventtype": "registry.value",
    # Kerberos (SC-003, K-08) — convención real de Event 4769/4768.
    "targetusername": "requester",
    "servicename": "service_account",
    "ipaddress": "src.ip",
    "ticketencryptiontype": "ticket_encryption_type",
}

# Categoría de la taxonomía Sigma → tipo neutral, donde se llaman distinto.
CATEGORY_ALIASES = {"file_event": "file_create"}

# (product, service) de logsource → tipo neutral. Camino alternativo a
# 'category' para reglas de nube (Task 7, SC-004). "azure"/"signinlogs"
# es el valor real verificado en una regla pública de SigmaHQ
# (azure_legacy_authentication_protocols.yml). No hay una regla pública
# de referencia equivalente para el sign-in NO interactivo —
# "signinlogsnoninteractive" es convención propia de este lab (igual
# criterio que los campos marcados "extrapolado" en
# schema/mappings/spl.yaml: documentado, no una cita verificada).
PRODUCT_SERVICE_TO_NEUTRAL = {
    ("azure", "signinlogs"): "cloud_signin",
    ("azure", "signinlogsnoninteractive"): "cloud_signin_noninteractive",
}

# Vocabulario de campo de las reglas Sigma reales de Entra ID/M365 (ej.
# azure_legacy_authentication_protocols.yml: selection sobre
# ActivityDetails/ClientApp/Username) → campo neutral de
# schema/event-types.yaml (Task 1). Estos NO son columnas de Sentinel
# (SigninLogs no tiene una columna "Username" ni "ClientApp" con ese
# nombre exacto) ni convención Sysmon — es su propia tabla, separada de
# SIGMA_FIELD_TO_NEUTRAL.
ENTRA_SIGMA_FIELD_TO_NEUTRAL = {
    "username": "user_principal_name",
    "clientapp": "client_app_used",
    # "ActivityDetails" distingue sign-in interactivo ("Sign-ins") de no
    # interactivo en el esquema real de Microsoft -- el mismo eje que
    # nuestro campo neutral booleano is_interactive. A diferencia de
    # 'Initiated' (_translate_initiated_value), el VALOR de la
    # comparación no se traduce acá: compila literal (ej.
    # "IsInteractive" == "Sign-ins"), que es lo que la regla real trae.
    "activitydetails": "is_interactive",
}
