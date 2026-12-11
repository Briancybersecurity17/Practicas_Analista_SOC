"""
El EDR: dispositivos de la organización ACME como entidad navegable
(SPEC-v2.5-EDR.md §4).

QUÉ PROBLEMA RESUELVE
──────────────────────
Hoy un host es un string suelto (`host: "FIN-PC-07"`) dentro de cada
evento — no existe como entidad con su propia vista. Esto agrega esa
entidad: una ficha por dispositivo con su evidencia agrupada.

LA FRONTERA DE AISLAMIENTO, APLICADA ACÁ (SPEC §4.2 / scenarios/ISOLATION.md)
──────────────────────────────────────────────────────────────────────────
Este módulo NUNCA lee events.yaml/noise.yaml directo. Recibe un
QueryEngine ya construido (por quien lo llama — server.py, igual que ya
hace con LAB.engine(stack)) y corre queries KQL/SPL reales sobre él, el
mismo mecanismo que usaría un analista escribiendo una query a mano. El
listado de hosts con eventos sale de `DeviceProcessEvents | distinct
DeviceName` (y equivalentes en las otras tablas), no de leer el YAML.
A ese listado, `list_devices()` le suma los hosts del inventario (ver
sección siguiente).

EXCEPCIÓN AUTORIZADA: detection/org/inventory.yaml (revocación 2026-11-17)
───────────────────────────────────────────────────────────────────────────
`list_devices()` sirve la unión inventario ∪ hosts con eventos (spec
§3.1): para que toda alerta de monitoring con hostname resuelva a un
dispositivo, el EDR tiene que conocer los 33 hosts de la organización,
no solo los que tuvieron eventos en el escenario activo. Para eso este
módulo lee `detection/org/inventory.yaml` — ÚNICO archivo que lee
directo, con caché a nivel módulo (una sola lectura por proceso).
El mismo caché alimenta además la rama baseline de `device_activity()`
(spec §3.3): un host del inventario sin eventos en el escenario activo
muestra la baseline benigna de `edr_baseline` en vez de las cuatro
pestañas vacías.

Esto REVOCÓ §3.2 del spec 2026-10-14
(docs/superpowers/specs/2026-10-14-catalogo-30-alertas-design.md,
"NO migra engine/edr.py"): ese spec pospuso la unificación "con su
propio spec" — este es ese spec. Fecha de la revocación: 2026-11-17
(plan 2026-11-17-hueco-edr-coherencia).

La frontera de scenarios/ queda intacta: NUNCA se lee events.yaml,
noise.yaml ni nada de scenarios/ — el inventario es organización
(detection/org/), no caso. Seguir aislado del escenario activo sigue
siendo trabajo del QueryEngine que el llamador construye.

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
Se infiere del prefijo del hostname — convención real que cualquier
analista usaría — o, para un host que entra por el inventario, sale de
su campo `department` (el prefijo viaja como fallback). No se agrega
"department" a ningún evento.
"""

from pathlib import Path

import yaml

from engine import QueryEngine

# Mismo directorio (engine/): quien puede importar edr.py puede
# importar edr_baseline. Sin ciclo — edr_baseline.py no importa nada
# de este módulo (solo hashlib, cero I/O).
import edr_baseline

ROOT = Path(__file__).resolve().parent.parent
INVENTORY_FILE = ROOT / "detection" / "org" / "inventory.yaml"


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
    # Prefijos reales del inventario (detection/org/inventory.yaml,
    # edificio 3D). Los prefijos legacy WS-FIN-/WS-HR-/WS-IT- se
    # revocaron en M5 (2026-12-06, cierre del sello SC-006): ningún
    # dataset del repo emite ya ese naming, y el pin M5-5 de
    # engine/test_edr.py verifica que no vuelvan.
    "FIN-PC-": "Finanzas",
    "RRHH-PC-": "RRHH",
    "IT-PC-": "IT",
    "SRV-": "Servidores",
    # M7 (2026-12-07, aprobación de Brian): mail-gw01 (gateway de
    # correo, SC-006) ahora SÍ es endpoint del edificio 3D (rack
    # SRV-04, reversión de la spec SC-006 D-C3). Sin este prefijo, con
    # eventos en el escenario activo caía en "Otros": ficha mal
    # etiquetada y rack 4 VACÍO justo en SC-006. OJO: duplica la
    # etiqueta "Servidores" — el orden de UI es PRIMERA ocurrencia
    # (department_order); con última, "Servidores" empataría con "Otros"
    # en len(order) y el tie por hostname rompería "Otros al final".
    "MAIL-": "Servidores",
}


def department_for(hostname):
    """El departamento de un host, inferido de su prefijo. 'Otros' si no matchea ninguno."""
    upper = (hostname or "").upper()
    for prefix, label in DEPARTMENTS.items():
        if upper.startswith(prefix):
            return label
    return "Otros"


def department_order():
    """Orden de grupos para la UI: PRIMERA ocurrencia de cada etiqueta.

    "Otros" (que no está en DEPARTMENTS) queda al final vía
    len(order) en list_devices. La primera ocurrencia hace que el
    duplicado SRV-/MAIL- → "Servidores" conserve el índice 4 y no
    empate con "Otros".
    """
    return {label: i for i, label in enumerate(dict.fromkeys(DEPARTMENTS.values()))}


# Las tablas que pueden traer un DeviceName — se recorren todas porque un
# host puede aparecer solo en una (ej. un servidor que solo tuvo tráfico
# de red, sin creación de procesos capturada).
DEVICE_SOURCES = (
    "DeviceProcessEvents", "DeviceNetworkEvents",
    "DeviceFileEvents", "DeviceRegistryEvents",
)


# ¿Este host "tiene eventos"? La ÚNICA definición de esa condición en el
# proyecto (spec §3.3): la consumen list_devices (fuente 1) y
# device_activity (elegir entre la rama KQL y la rama baseline). No se
# duplica en server ni en UI — es un helper privado de este módulo.
def _hosts_con_eventos(kql_engine):
    """
    Los DeviceName distintos con al menos un evento en el escenario
    activo, vía KQL sobre los eventos que el engine ya tiene en memoria
    (nunca leyendo events.yaml/noise.yaml — ver frontera de aislamiento).
    """
    hosts = set()
    for source in DEVICE_SOURCES:
        result = kql_engine.run(f"{source} | distinct DeviceName")
        for row in result.rows:
            name = row.get("DeviceName")
            if name:
                hosts.add(name)
    return hosts


# ── Inventario de la organización (fuente 2 de list_devices, entries de
# la rama baseline de device_activity) ───────────────────────────────────
# detection/org/inventory.yaml: fuente de verdad de qué hosts existen
# (33 en la oficina). ÚNICO archivo que este módulo lee directo —
# excepción autorizada, ver docstring (revocación 2026-11-17); NUNCA
# scenarios/. Caché a nivel módulo: una sola lectura por proceso
# (precedente: caché de Threat Intel, commit cb7612e). La fusión se
# recalcula en cada llamada; el disco se toca una vez.
_INVENTORY_CACHE = None


def _inventory_hosts():
    """
    Los `hosts:` del inventario como lista de dicts ({id, department,
    os, ...}), o [] si el archivo no existe.

    Copias por llamada: quien lo reciba puede mutar una entrada sin
    corromper la caché para el resto del proceso (misma promesa de copia
    que load_iocs de threat_intel.py). Un YAML malformado PROPAGA el
    error a propósito — CLAUDE.md trampa #7: un inventario ilegible no
    puede degradar en silencio a "solo los hosts con eventos".
    """
    global _INVENTORY_CACHE
    if _INVENTORY_CACHE is None:
        try:
            data = yaml.safe_load(INVENTORY_FILE.read_text(encoding="utf-8"))
        except OSError:
            # Archivo ausente: degradación documentada — la fuente 1
            # (KQL) sigue sirviendo sola; los checks de fusión en
            # engine/test_edr.py fallan si el archivo desaparece.
            data = None
        hosts = data.get("hosts") if isinstance(data, dict) else None
        _INVENTORY_CACHE = [h for h in (hosts or []) if isinstance(h, dict)]
    return [dict(h) for h in _INVENTORY_CACHE]


def list_devices(engine):
    """
    Todos los hosts distintos de la organización, con su departamento:
    los que aparecen en el dataset (fuente 1, vía el motor — nunca lee
    events.yaml/noise.yaml directo) ∪ los del inventario que no
    tuvieron eventos en el escenario activo (fuente 2,
    detection/org/inventory.yaml).
    """
    kql_engine = _as_kql(engine)
    # Fuente 1: hosts con eventos (la condición central, definida una
    # sola vez en _hosts_con_eventos).
    hosts = _hosts_con_eventos(kql_engine)

    devices = [{"hostname": h, "department": department_for(h)} for h in hosts]

    # Fuente 2: hosts del inventario que NO trajeron eventos en el
    # escenario activo. Un host en ambas fuentes (p.ej. FIN-PC-07) no
    # se repite: solo entra si todavía no está en el set.
    for entry in _inventory_hosts():
        hostname = entry.get("id")
        if hostname and hostname not in hosts:
            hosts.add(hostname)
            devices.append({
                "hostname": hostname,
                # Campo `department` del inventario; el prefijo vía
                # DEPARTMENTS es el fallback si el campo falta.
                "department": entry.get("department") or department_for(hostname),
            })
    # "Otros" siempre al final, el resto en el orden en que aparece en
    # DEPARTMENTS (el orden en que se agrupan en la UI) — no alfabético,
    # que pondría "Otros" en el medio de la lista. Primera ocurrencia
    # (M7): MAIL- duplica "Servidores" y la última rompería el final.
    order = department_order()
    devices.sort(key=lambda d: (order.get(d["department"], len(order)), d["hostname"]))
    return devices


SHELL_IMAGES = ("cmd.exe", "powershell.exe", "sh", "bash", "dash", "jailshell")


def device_activity(engine, hostname, category):
    """
    La actividad de UN dispositivo para una de las cuatro pestañas.

    Tres ramas decididas por UNA sola condición — "¿este host tiene
    eventos?" — evaluada una única vez en este módulo (spec §3.3: no se
    duplica en server ni en UI):

    - Host CON eventos en el escenario activo → el KQL de siempre, sin
      cambio. La rama de eventos SIEMPRE gana: un host que además está
      en el inventario (p.ej. FIN-PC-07) jamás ve filas de baseline
      (invariante 1, no mezcla). Su pestaña browser sigue siendo [].
    - Host SIN eventos pero presente en el inventario → la baseline
      benigna y determinista de edr_baseline, con el entry del
      inventario (spec §3.2) — también en browser, que ahí sí hay
      historial que mostrar.
    - Host en ninguno de los dos → None, fantasma (distinto de [] =
      existe pero no tiene eventos en esta categoría).
    """
    kql_engine = _as_kql(engine)

    # ── La única evaluación de "¿tiene eventos?" (spec §3.3) ──────────
    if hostname not in _hosts_con_eventos(kql_engine):
        # Sin eventos en el escenario activo: baseline si el host está
        # en el inventario cacheado; fantasma (None) si no está en
        # ninguno de los dos.
        entry = next((e for e in _inventory_hosts()
                      if e.get("id") == hostname), None)
        if entry is None:
            return None
        return edr_baseline.baseline_activity(entry, category)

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

    Al aislar, registra CON QUÉ ALERTA ACTIVA se hizo (Reiniciar alerta,
    2026-12-11): al reiniciar esa alerta, el host vuelve a su estado
    original — ver release_containment_for_alert. Al des-aislar a mano,
    el registro se borra (no queda un rastro huérfano).
    """
    c = ensure_containment(session)
    c[hostname] = bool(contained)
    tracked = session.setdefault("containment_alert", {})
    if contained:
        tracked[hostname] = (session.get("ticket") or {}).get("alert_id")
    else:
        tracked.pop(hostname, None)
    return c


def release_containment_for_alert(session, alert_id, hostname=None):
    """
    Libera los hosts aislados DURANTE la investigación de `alert_id`.

    - los que set_containment registró con esa alerta activa (el caso
      de Brian: una alerta cuya investigación exigió aislar 3
      dispositivos → al reiniciar, los 3 vuelven a su estado original);
    - `hostname`, el de la propia alerta, si estaba aislado sin alerta
      activa (fallback: se aisló antes de tomarla).

    Los aislados con OTRA alerta no se tocan. Devuelve la lista de hosts
    liberados, para que la consola los repinte.
    """
    c = ensure_containment(session)
    tracked = session.setdefault("containment_alert", {})
    released = []
    for host in sorted(c):
        if not c[host]:
            continue
        owner = tracked.get(host)
        if owner == alert_id or (host == hostname and owner is None):
            c[host] = False
            tracked.pop(host, None)
            released.append(host)
    return released
