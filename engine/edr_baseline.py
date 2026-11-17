"""
Baseline benigna determinística del EDR (spec 2026-11-17 §3.2).

QUÉ PROBLEMA RESUELVE
─────────────────────
Toda alerta de monitoring con hostname debe poder mostrarse en el EDR.
Si el escenario activo no tiene eventos para un host del inventario,
la ficha del dispositivo quedaría con las cuatro pestañas vacías y el
pivote alerta → Endpoint Security caería en un hueco. Este módulo
genera actividad benigna de relleno para esos hosts: la baseline que
llena la ficha cuando no hay evidencia real que mostrar.

POR QUÉ ES DETERMINISTA (sha256 → índices de catálogo, nunca azar)
───────────────────────────────────────────────────────────────────
`hashlib.sha256(entry["id"])` se corta en índices que entran a catálogos
fijos por categoría y por SO: mismo entry + misma categoría ⇒ mismas
filas, para siempre. No hay aleatoriedad sin semilla en ninguna parte
(muros en test_edr_baseline.py §1 y §5). El determinismo es contrato,
no detalle: la ficha no puede cambiar de contenido entre dos requests
del mismo host, y el test puede comparar listas con `==`.

POR QUÉ RECIBE EL entry Y NO EL HOSTNAME (frontera engine/ ⇄ console/)
───────────────────────────────────────────────────────────────────────
La capa `engine/` no puede depender de `console/` (ahí vive
Lab.host_os()). Quien llama (edr.py) ya cargó el inventario para
list_devices y pasa el dict completo del host
(`{id, department, os, ip?, primary_user?}`): de ahí salen el SO, la IP
local y el usuario sin ninguna lectura extra ni ningún import cruzado
hacia la consola.

NO LEE NINGÚN ARCHIVO (ISOLATION intacto)
──────────────────────────────────────────
Cero I/O: el módulo se ejecuta por request y arma las filas solo con
estos catálogos. No toca scenarios/ (la frontera de
scenarios/ISOLATION.md queda intacta: la baseline no sabe qué caso
está activo) ni inventory.yaml — el SO, la IP y el usuario llegan en
el `entry`. Nada de esto se persiste: se genera, se sirve y se descarta.

FORMATO DE FILA
───────────────
Claves idénticas a las columnas de CATS en console/shell.js (las
mismas que traen los eventos reales): la UI no distingue baseline de
evento real, y a propósito no hay flag "esto es baseline" en la fila.
"""

import hashlib

# Las cuatro pestañas de la ficha del dispositivo (CATS de shell.js).
CATEGORIES = ("processes", "network", "terminal", "browser")

# Usuario de respaldo cuando el inventario no le asignó persona al
# puesto (spec §3.2): documentado, fijo, determinista.
FALLBACK_USER = "j.morales"

# ── Catálogos benignos ─────────────────────────────────────────────
# Tuplas (FileName, InitiatingProcessFileName, ProcessCommandLine) —
# procesos de sistema/uso corriente, jamás sospechosos. Se ELIGEN por
# índice del hash, nunca al azar.

WINDOWS_PROCESSES = (
    ("svchost.exe", "services.exe",
     "C:\\Windows\\System32\\svchost.exe -k netsvcs -p"),
    ("explorer.exe", "userinit.exe", "C:\\Windows\\explorer.exe"),
    ("RuntimeBroker.exe", "svchost.exe",
     "C:\\Windows\\System32\\RuntimeBroker.exe -Embedding"),
    ("SearchIndexer.exe", "svchost.exe",
     "C:\\Windows\\System32\\SearchIndexer.exe"),
    ("MsMpEng.exe", "services.exe",
     "C:\\Program Files\\Windows Defender\\MsMpEng.exe"),
    ("taskhostw.exe", "svchost.exe",
     "C:\\Windows\\System32\\taskhostw.exe"),
    ("notepad.exe", "explorer.exe", "C:\\Windows\\System32\\notepad.exe"),
    ("OneDrive.exe", "explorer.exe",
     "C:\\Users\\Public\\OneDrive\\OneDrive.exe /background"),
)

LINUX_PROCESSES = (
    ("systemd-journald", "systemd", "/lib/systemd/systemd-journald"),
    ("sshd", "systemd", "/usr/sbin/sshd -D"),
    ("nginx", "systemd",
     "nginx: master process /usr/sbin/nginx -g daemon on;"),
    ("cron", "systemd", "/usr/sbin/cron -f -P"),
    ("bash", "sshd", "-bash"),
    ("systemd-udevd", "systemd", "/lib/systemd/systemd-udevd"),
    ("chronyd", "systemd", "/usr/sbin/chronyd -F 1"),
    ("unattended-upgr", "systemd",
     "/usr/bin/python3 /usr/share/unattended-upgrades/"
     "unattended-upgrade-shutdown --update"),
)

# Shells de la pestaña Terminal, por SO — las mismas que la UI ya
# muestra en eventos reales (SHELL_IMAGES de edr.py: cmd/powershell en
# Windows, sh/bash en Linux).
WINDOWS_SHELLS = (
    "cmd.exe /c whoami",
    "powershell.exe -NoProfile -Command Get-Date",
    "cmd.exe /c ipconfig /all",
    "powershell.exe -NoProfile -Command Get-Process | "
    "Select-Object -First 10",
    "cmd.exe /c dir C:\\Windows\\Temp",
)

LINUX_SHELLS = (
    "bash -lc 'df -h'",
    "sh -c 'uptime'",
    "bash -lc 'whoami'",
    "sh -c 'ls -la /var/log'",
)

# Destinos de red SOLO en los rangos internos del inventario
# (network.internal_ranges: 10.10.0.0/16, 172.16.0.0/16) — tráfico
# benigno de oficina: DC, file server, portal interno, DNS/NTP local.
NETWORK_DESTINATIONS = (
    ("10.10.5.3", 445, "TCP"),    # file server (SRV-03)
    ("10.10.5.2", 389, "TCP"),    # controlador de dominio (SRV-02)
    ("172.16.17.10", 443, "TCP"),  # portal web interno (SRV-01)
    ("10.10.0.53", 53, "UDP"),    # DNS interno
    ("10.10.0.15", 123, "UDP"),   # NTP interno
    ("172.16.17.10", 80, "TCP"),  # portal web por HTTP
    ("10.10.0.20", 161, "UDP"),   # SNMP del switch de piso
    ("10.10.5.3", 1433, "TCP"),   # SQL del ERP
)

# Visitas benignas para la pestaña Browser: intranet y webmail
# interno (spec §3.2), nada de dominios externos raros.
BROWSER_VISITS = (
    ("https://intranet.acme.local/", "Intranet ACME"),
    ("https://webmail.acme.local/owa/", "Webmail interno"),
    ("https://rrhh.acme.local/beneficios", "Beneficios RRHH"),
    ("https://soporte.acme.local/", "Mesa de ayuda de TI"),
    ("https://wiki.acme.local/", "Wiki interna"),
    ("https://intranet.acme.local/ausencias", "Ausencias"),
)

# Filas por categoría — conteo fijo, también derivado del contrato de
# determinismo (la cantidad no puede fluctuar entre requests).
ROWS_PER_CATEGORY = {"processes": 3, "network": 3, "terminal": 2,
                     "browser": 3}


def _digest(entry):
    """sha256 del id del host, en hex — la única semilla del módulo."""
    return hashlib.sha256(
        str(entry.get("id", "")).encode("utf-8")).hexdigest()


def _slot(digest, offset):
    """Entero sin signo tomado de una rebanada hex del digest.

    Empieza en `offset` y toma hasta 8 caracteres, pero la rebanada es
    de longitud variable: si el digest termina antes (los offsets altos
    caen en la cola de los 64 hexadécimales, p. ej. `digest[60:64]`
    con 4 caracteres) se devuelve solo lo que queda. La rebanada nunca
    queda vacía con los offsets que usan los callers, por lo que
    `int(..., 16)` siempre recibe un hex no vacío.
    """
    return int(digest[offset:offset + 8], 16)


def _timestamp(digest, fila):
    """
    Timestamp ISO con Z, como los eventos reales
    (ej. 2026-01-01T10:00:00Z). La hora del día y el día salen del
    hash; cada fila avanza 137 s (primo, para que las filas no
    compartan segundo sin importar el valor base).
    """
    segundos = (_slot(digest, 0) + fila * 137) % 86400
    dia = 1 + _slot(digest, 4) % 28
    hora, resto = divmod(segundos, 3600)
    minuto, segundo = divmod(resto, 60)
    return f"2026-01-{dia:02d}T{hora:02d}:{minuto:02d}:{segundo:02d}Z"


def _es_linux(entry):
    """SO del entry; sin `os` (o con otro valor) se asume Windows."""
    return str(entry.get("os", "windows")).strip().lower() == "linux"


def _filas_procesos(digest, entry):
    catalogo = LINUX_PROCESSES if _es_linux(entry) else WINDOWS_PROCESSES
    filas = []
    for i in range(ROWS_PER_CATEGORY["processes"]):
        nombre, padre, comando = catalogo[
            _slot(digest, 8 + i * 4) % len(catalogo)]
        pid = 1000 + _slot(digest, 20 + i * 4) % 30000
        filas.append({
            "Timestamp": _timestamp(digest, i),
            "ProcessId": pid,
            "FileName": nombre,
            "InitiatingProcessFileName": padre,
            "ProcessCommandLine": comando,
        })
    return filas


def _filas_red(digest, entry):
    # LocalIP = la IP real del inventario cuando existe; si el entry no
    # la trae, una IP interna derivada del mismo hash (nunca pública).
    local_ip = str(entry.get("ip") or (
        f"10.10.{_slot(digest, 20) % 254 + 1}."
        f"{_slot(digest, 24) % 254 + 1}"))
    filas = []
    for i in range(ROWS_PER_CATEGORY["network"]):
        remota, puerto_remoto, protocolo = NETWORK_DESTINATIONS[
            _slot(digest, 32 + i * 4) % len(NETWORK_DESTINATIONS)]
        puerto_local = 49152 + _slot(digest, 44 + i * 4) % 16384
        filas.append({
            "Timestamp": _timestamp(digest, i),
            "LocalIP": local_ip,
            "LocalPort": puerto_local,
            "RemoteIP": remota,
            "RemotePort": puerto_remoto,
            "Protocol": protocolo,
        })
    return filas


def _filas_terminal(digest, entry):
    usuario = str(entry.get("primary_user") or FALLBACK_USER)
    catalogo = LINUX_SHELLS if _es_linux(entry) else WINDOWS_SHELLS
    filas = []
    for i in range(ROWS_PER_CATEGORY["terminal"]):
        filas.append({
            "Timestamp": _timestamp(digest, i),
            "AccountName": usuario,
            "ProcessCommandLine": catalogo[
                _slot(digest, 56 + i * 4) % len(catalogo)],
        })
    return filas


def _filas_navegador(digest, entry):
    usuario = str(entry.get("primary_user") or FALLBACK_USER)
    filas = []
    for i in range(ROWS_PER_CATEGORY["browser"]):
        url, titulo = BROWSER_VISITS[
            _slot(digest, 32 + i * 4) % len(BROWSER_VISITS)]
        filas.append({
            "Timestamp": _timestamp(digest, i),
            "AccountName": usuario,
            "Url": url,
            "Title": titulo,
        })
    return filas


def baseline_activity(entry: dict, category: str) -> list[dict]:
    """
    Filas benignas y deterministas para UNA categoría de la ficha.

    `entry` es el dict del host en el inventario
    (`{id, department, os, ip?, primary_user?}`), no un hostname: ver
    el docstring del módulo (frontera engine/ no depende de console/).

    Categoría desconocida → `[]`: el caller no tiene que tirar un
    try/except por una clave que acaba de leer de la UI, y una lista
    vacía es además lo que la pestaña pinta como "Sin eventos".
    """
    if category not in CATEGORIES:
        return []

    digest = _digest(entry)

    if category == "processes":
        return _filas_procesos(digest, entry)
    if category == "network":
        return _filas_red(digest, entry)
    if category == "terminal":
        return _filas_terminal(digest, entry)
    return _filas_navegador(digest, entry)
