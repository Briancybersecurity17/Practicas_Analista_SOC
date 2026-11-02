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

POR QUÉ SIEMPRE CONSULTA EN KQL, SIN IMPORTAR EL STACK DEL ENGINE RECIBIDO
───────────────────────────────────────────────────────────────────────
El EDR es una vista de producto (como Endpoint Security en LetsDefend/
Defender), no la pila de queries que el analista elige en Opciones. Las
queries de este módulo (`"DeviceProcessEvents | distinct DeviceName"`)
están escritas en KQL fijo. Si Brian cambia el stack a SPL, el `engine`
que `server.py` pasa viene en modo SPL y esa misma query no es SPL válido
(SPL usa `dedup`, no `distinct`, y fuentes `index=... sourcetype="..."`,
no nombres de tabla sueltos) — fallaría al parsear. En vez de tragarse ese
error (que dejaba la lista de dispositivos vacía en silencio, sin decir
por qué — CLAUDE.md trampa #7), este módulo reconstruye un QueryEngine en
KQL a partir de los mismos eventos ya cargados en memoria que el `engine`
recibido expone (`engine.events`). Nunca lee un archivo: solo cambia el
dialecto con el que interpreta datos que el llamador ya cargó.

DEPARTAMENTOS: NO ES UN CAMPO NUEVO
─────────────────────────────────────
Se infiere del prefijo del hostname que ya existe en el dataset —
convención real que cualquier analista usaría. No se agrega "department"
a ningún evento.
"""

from engine import QueryEngine


def _as_kql(engine):
    """
    El `engine` que recibe este módulo puede venir en cualquier stack
    (lo decide Opciones). Las queries de edr.py son KQL fijo, así que
    siempre se ejecutan contra una vista en KQL de los MISMOS eventos ya
    en memoria — nunca se relee ningún archivo.
    """
    if engine.stack == "kql":
        return engine
    return QueryEngine(engine.events, stack="kql")

# Orden importa para list_devices(): es el orden en que los departamentos
# aparecen agrupados en la UI.
DEPARTMENTS = {
    # "REC-" primero: es el piso 0 del edificio de la consola (Recepción).
    # Hoy ningún host del dataset lo usa; el prefijo existe para cuando los
    # datos de escenario agreguen los 3 endpoints de recepción y la UI los
    # agrupe arriba de todo, igual que en el modelo de 5 niveles.
    "REC-": "Recepción",
    "WS-FIN-": "Finanzas",
    "WS-HR-": "RRHH",
    "WS-IT-": "IT",
    # Prefijos reales del inventario (detection/org/inventory.yaml,
    # edificio 3D) — no reemplazan a los de arriba, WS-FIN-07 de SC-001
    # los sigue necesitando (R-20).
    "FIN-PC-": "Finanzas",
    "RRHH-PC-": "RRHH",
    "IT-PC-": "IT",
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
    kql_engine = _as_kql(engine)
    hosts = set()
    for source in DEVICE_SOURCES:
        result = kql_engine.run(f"{source} | distinct DeviceName")
        for row in result.rows:
            name = row.get("DeviceName")
            if name:
                hosts.add(name)

    devices = [{"hostname": h, "department": department_for(h)} for h in hosts]
    # "Otros" siempre al final, el resto en el orden en que aparece en
    # DEPARTMENTS (el orden en que se agrupan en la UI) — no alfabético,
    # que pondría "Otros" en el medio de la lista.
    order = {label: i for i, label in enumerate(DEPARTMENTS.values())}
    devices.sort(key=lambda d: (order.get(d["department"], len(order)), d["hostname"]))
    return devices


SHELL_IMAGES = ("cmd.exe", "powershell.exe", "sh", "bash", "dash", "jailshell")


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

    kql_engine = _as_kql(engine)
    escaped = hostname.replace('"', '\\"')

    if category == "processes":
        result = kql_engine.run(
            f'DeviceProcessEvents | where DeviceName == "{escaped}"')
        return result.rows

    if category == "network":
        # Excluye las DNS queries: comparten tabla (DeviceNetworkEvents)
        # pero ActionType las distingue — el motor las marca como
        # "DnsQueryResponse" (schema/mappings/kql.yaml, dns_query.filter),
        # no "DnsQuery".
        result = kql_engine.run(
            f'DeviceNetworkEvents | where DeviceName == "{escaped}"')
        return [r for r in result.rows if r.get("ActionType") != "DnsQueryResponse"]

    if category == "terminal":
        # Un proceso lanzado DESDE una shell (ej. cmd.exe -> whoami.exe)
        # es tan "historial de terminal" como la apertura de la shell en
        # sí. Filtrar solo por FileName (el proceso que se abre) se
        # perdía esos hijos; se matchea también InitiatingProcessFileName
        # (el padre que lo lanzó).
        result = kql_engine.run(
            f'DeviceProcessEvents | where DeviceName == "{escaped}"')
        return [r for r in result.rows
                if str(r.get("FileName", "")).lower() in SHELL_IMAGES
                or str(r.get("InitiatingProcessFileName", "")).lower() in SHELL_IMAGES]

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
