"""
Renderizador: formato neutral -> esquema del stack elegido.

SPEC §2: un escenario se escribe UNA vez en formato neutral; este modulo lo
proyecta a KQL o SPL. Todo el conocimiento de esquema vive en
schema/mappings/*.yaml, nunca aca.

SPEC §4.2.3 / riesgo #2b: strip_answer_key() elimina los campos de clave de
corrección de toda fila devuelta. Una sola fuga anula el aislamiento entero.
"""

from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "schema"

# Campos que NUNCA deben llegar al usuario ni al orquestador (SPEC §4.2.3)
ANSWER_KEY_FIELDS = {"attck", "noise", "chain_step"}


class RenderError(Exception):
    """El evento o el tipo no se pueden renderizar al stack pedido."""


def load_schema():
    with open(SCHEMA_DIR / "event-types.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_mapping(stack):
    path = SCHEMA_DIR / "mappings" / f"{stack}.yaml"
    if not path.exists():
        raise RenderError(f"Stack no soportado: {stack!r}. Disponibles: kql, spl")
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def implemented_types(schema):
    return {
        name
        for name, spec in schema["types"].items()
        if isinstance(spec, dict) and spec.get("status") == "implemented"
    }


def flatten(obj, prefix=""):
    """{'parent': {'image': 'x'}} -> {'parent.image': 'x'}"""
    out = {}
    for key, value in obj.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(flatten(value, f"{path}."))
        else:
            out[path] = value
    return out


def strip_answer_key(event):
    """Quita los campos de clave de corrección. SPEC §4.2.3, riesgo #2b."""
    return {k: v for k, v in event.items() if k not in ANSWER_KEY_FIELDS}


def basename(path):
    """C:\\Windows\\System32\\rundll32.exe -> rundll32.exe"""
    if not isinstance(path, str):
        return path
    return path.replace("/", "\\").rsplit("\\", 1)[-1]


def render_event(event, stack, schema=None, mapping=None):
    """
    Proyecta un evento neutral al esquema del stack.

    Devuelve (table_or_source, {columna: valor}) con los nombres de columna
    que el usuario veria en ese SIEM real.
    """
    schema = schema or load_schema()
    mapping = mapping or load_mapping(stack)

    event = strip_answer_key(event)

    etype = event.get("type")
    if etype is None:
        raise RenderError(f"Evento sin 'type': {event.get('id', '<sin id>')}")

    if etype not in implemented_types(schema):
        raise RenderError(
            f"Tipo de evento no implementado en Fase 0: {etype!r}. "
            f"Implementados: {', '.join(sorted(implemented_types(schema)))}"
        )

    table_spec = mapping["tables"][etype]
    flat = flatten(event)
    rendered = {}

    # Campos comunes (ts, host, user). Una tabla puede declarar
    # common_override para usar sus propios nombres de columna reales en
    # vez de los genéricos de mapping["common"] (SC-003: SecurityEvent
    # usa TimeGenerated/Computer, no Timestamp/DeviceName).
    common_override = table_spec.get("common_override", {})
    for neutral, column in mapping["common"].items():
        column = common_override.get(neutral, column)
        if neutral in flat:
            rendered[column] = flat[neutral]

    # Campos propios del tipo
    for neutral, column in table_spec["fields"].items():
        if neutral in flat:
            # file.path y file.name comparten columna en SPL
            # (TargetFilename). En Sysmon real TargetFilename es la RUTA
            # completa: el basename no puede pisarla (sin esto, en SPL se
            # perdía el directorio — docroot vs vendor/ indistinguibles).
            if neutral == "file.name" and column in rendered:
                continue
            rendered[column] = flat[neutral]
        elif neutral.endswith(".name"):
            # .name es derivado: basename de la ruta correspondiente
            source = neutral[: -len(".name")] + ".image"
            if source in flat:
                rendered.setdefault(column, basename(flat[source]))

    # network_connection: el mapeo genérico de arriba ya puso el literal
    # "outbound"/"inbound" en ActionType/Initiated (necesario para que
    # Sigma siga resolviendo el NOMBRE de esa columna vía
    # SIGMA_FIELD_TO_NEUTRAL — no se toca esa tabla). Lo que está mal es
    # el VALOR: ni "outbound" es un ActionType real de Defender, ni
    # Initiated es "true"/"false" en Sysmon. Se pisa acá con el valor
    # real de cada stack (R-09, R-11). LocalIP/RemoteIP también dependen
    # de quién inició la conexión, no solo de dst.ip (R-12): si no hay
    # con qué derivar un lado, se omite en vez de inventarlo.
    if etype == "network_connection" and "direction" in flat:
        direction = flat["direction"]
        dst_ip, dst_port = flat.get("dst.ip"), flat.get("dst.port")
        src_ip, src_port = flat.get("src.ip"), flat.get("src.port")
        # "Local"/"Remote" (KQL) y "Source"/"Destination" (SPL, hallado
        # en el review final: faltaba el lado SPL) significan lo mismo
        # en Sysmon/MDE real — el lado local/propio y el otro extremo,
        # SIEMPRE, sin importar quién inició la conexión. Por eso en
        # 'inbound' dst.* (el destino del paquete, este host) pasa a
        # Local/Source, y src.* (el origen, el atacante) pasa a
        # Remote/Destination — exactamente al revés que en 'outbound'.
        if direction == "inbound":
            local_ip, local_port, remote_ip, remote_port = dst_ip, dst_port, src_ip, src_port
        else:
            local_ip, local_port, remote_ip, remote_port = src_ip, src_port, dst_ip, dst_port
        if stack == "kql":
            rendered["ActionType"] = (
                "InboundConnectionAccepted" if direction == "inbound"
                else "ConnectionSuccess"
            )
            if local_ip is not None:
                rendered["LocalIP"] = local_ip
            if local_port is not None:
                rendered["LocalPort"] = local_port
            if remote_ip is not None:
                rendered["RemoteIP"] = remote_ip
            if remote_port is not None:
                rendered["RemotePort"] = remote_port
        else:
            rendered["Initiated"] = "false" if direction == "inbound" else "true"
            if local_ip is not None:
                rendered["SourceIp"] = local_ip
            if local_port is not None:
                rendered["SourcePort"] = local_port
            if remote_ip is not None:
                rendered["DestinationIp"] = remote_ip
            if remote_port is not None:
                rendered["DestinationPort"] = remote_port

    if stack == "kql":
        source = table_spec["table"]
    else:
        source = f'index={table_spec["index"]} sourcetype="{table_spec["sourcetype"]}"'

    return source, rendered
