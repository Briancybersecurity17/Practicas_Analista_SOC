"""
El EDR: dispositivos de la organización ACME como entidad navegable
(SPEC-v2.5-EDR.md §4).

QUÉ PROBLEMA RESUELVE
──────────────────────
Hoy un host es un string suelto (`host: "WS-FIN-07"`) dentro de cada
evento — no existe como entidad con su propia vista. Esto agrega esa
entidad: una ficha por dispositivo con su evidencia agrupada.

LA FRONTERA DE AISLAMIENTO, APLICADA ACÁ (SPEC §4.2 / scenarios/ISOLATION.md)
──────────────────────────────────────────────────────────────────────────
Este módulo NUNCA lee events.yaml/noise.yaml directo. Recibe un
QueryEngine ya construido (por quien lo llama — server.py, igual que ya
hace con LAB.engine(stack)) y corre queries KQL/SPL reales sobre él, el
mismo mecanismo que usaría un analista escribiendo una query a mano. El
listado de "todos los hosts" sale de `DeviceProcessEvents | distinct
DeviceName` (y equivalentes en las otras tablas), no de leer el YAML.

DEPARTAMENTOS: NO ES UN CAMPO NUEVO
─────────────────────────────────────
Se infiere del prefijo del hostname que ya existe en el dataset —
convención real que cualquier analista usaría. No se agrega "department"
a ningún evento.
"""

# Orden importa para list_devices(): es el orden en que los departamentos
# aparecen agrupados en la UI.
DEPARTMENTS = {
    "WS-FIN-": "Finanzas",
    "WS-HR-": "RRHH",
    "WS-IT-": "IT",
    "SRV-": "Servidores",
}


def department_for(hostname):
    """El departamento de un host, inferido de su prefijo. 'Otros' si no matchea ninguno."""
    upper = (hostname or "").upper()
    for prefix, label in DEPARTMENTS.items():
        if upper.startswith(prefix):
            return label
    return "Otros"


# Las tablas que pueden traer un DeviceName — se recorren todas porque un
# host puede aparecer solo en una (ej. un servidor que solo tuvo tráfico
# de red, sin creación de procesos capturada).
DEVICE_SOURCES = (
    "DeviceProcessEvents", "DeviceNetworkEvents",
    "DeviceFileEvents", "DeviceRegistryEvents",
)


def list_devices(engine):
    """
    Todos los hosts distintos que aparecen en el dataset, con su
    departamento. Vía el motor — nunca lee events.yaml/noise.yaml directo.
    """
    hosts = set()
    for source in DEVICE_SOURCES:
        try:
            result = engine.run(f"{source} | distinct DeviceName")
        except Exception:
            # Una tabla sin filas para este stack no es un error del EDR.
            continue
        for row in result.rows:
            name = row.get("DeviceName")
            if name:
                hosts.add(name)

    devices = [{"hostname": h, "department": department_for(h)} for h in hosts]
    devices.sort(key=lambda d: (d["department"], d["hostname"]))
    return devices


SHELL_IMAGES = ("cmd.exe", "powershell.exe")


def _host_exists(engine, hostname):
    return any(d["hostname"] == hostname for d in list_devices(engine))


def device_activity(engine, hostname, category):
    """
    La actividad de UN dispositivo para una de las cuatro pestañas.

    None si el host no existe en el dataset (distinto de [] = existe pero
    sin eventos en esta categoría — ver Review Focus del plan).
    """
    if not _host_exists(engine, hostname):
        return None

    escaped = hostname.replace('"', '\\"')

    if category == "processes":
        result = engine.run(
            f'DeviceProcessEvents | where DeviceName == "{escaped}"')
        return result.rows

    if category == "network":
        # Excluye las DNS queries: comparten tabla (DeviceNetworkEvents)
        # pero ActionType las distingue — el motor las marca como
        # "DnsQueryResponse" (schema/mappings/kql.yaml, dns_query.filter),
        # no "DnsQuery".
        result = engine.run(
            f'DeviceNetworkEvents | where DeviceName == "{escaped}"')
        return [r for r in result.rows if r.get("ActionType") != "DnsQueryResponse"]

    if category == "terminal":
        result = engine.run(
            f'DeviceProcessEvents | where DeviceName == "{escaped}"')
        return [r for r in result.rows
                if str(r.get("FileName", "")).lower() in SHELL_IMAGES]

    if category == "browser":
        # Ningún tipo de evento del schema actual cubre historial de
        # navegador (no hay tabla de visitas a URL). Vacío a propósito,
        # no un bug: no se inventa una fuente que no existe.
        return []

    raise ValueError(
        f"Categoría de actividad desconocida: {category!r}. "
        f"Válidas: processes, network, terminal, browser.")


def ensure_containment(session):
    """
    El mapa {hostname: bool} de qué hosts están aislados, con su default.

    Mismo patrón que ticket.ensure_ticket: setdefault, no migración. Una
    sesión de antes de esta función sigue cargando sin romperse.
    """
    session.setdefault("containment", {})
    return session["containment"]


def is_contained(session, hostname):
    return ensure_containment(session).get(hostname, False)


def set_containment(session, hostname, contained):
    """
    Marca o desmarca un host como contenido. Idempotente: llamarlo con el
    mismo valor dos veces no es un error (igual que tomar un ticket dos
    veces — alguien revisando que el click prendió, no un bug).
    """
    c = ensure_containment(session)
    c[hostname] = bool(contained)
    return c
