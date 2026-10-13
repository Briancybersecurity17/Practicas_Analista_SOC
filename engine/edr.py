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
