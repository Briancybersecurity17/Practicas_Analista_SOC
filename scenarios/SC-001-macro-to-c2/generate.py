"""
Genera events.yaml y noise.yaml de SC-001.

Se usa un generador en vez de escribir el YAML a mano porque el beaconing con
jitter y el ruido de fondo necesitan timings consistentes y reproducibles
(semilla fija). Correrlo de nuevo produce exactamente el mismo dataset.

    python scenarios/SC-001-macro-to-c2/generate.py
"""

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scenarios" / "_tooling"))
from noise_generator import gen_process_noise  # noqa: E402

random.seed(1041)  # reproducible
noise_rng = random.Random(1041)  # generador de ruido de productividad (determinista)

DAY = datetime(2026, 3, 14, tzinfo=timezone.utc)


def ts(h, m, s=0):
    return (DAY + timedelta(hours=h, minutes=m, seconds=s)).strftime("%Y-%m-%dT%H:%M:%SZ")


def at(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


# Rutas que se repiten
WINWORD = r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE"
EXCEL = r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE"
OUTLOOK = r"C:\Program Files\Microsoft Office\root\Office16\OUTLOOK.EXE"
RUNDLL = r"C:\Windows\System32\rundll32.exe"
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
EXPLORER = r"C:\Windows\explorer.exe"
SVCHOST = r"C:\Windows\System32\svchost.exe"
NET = r"C:\Windows\System32\net.exe"
CMD = r"C:\Windows\System32\cmd.exe"

VICTIM = "FIN-PC-07"
USER = "ACME\\j.morales"
C2_IP = "185.220.101.44"
C2_DOMAIN = "cdn.inv-acme.net"
DLL_TEMP = r"C:\Users\j.morales\AppData\Local\Temp\Factura_4471.dll"
DLL_PERSIST = r"C:\Users\j.morales\AppData\Roaming\Microsoft\Windows\wsupdate.dll"

# Segundo host, alcanzado por movimiento lateral. Esta es la parte que
# distingue un cierre L1 ("contuve FIN-PC-07") de uno L2 (alcance real).
VICTIM2 = "FIN-PC-12"
SVC_USER = "ACME\\svc_backup"

events = []
noise = []


def ev(**kw):
    events.append(kw)


def nz(**kw):
    kw["noise"] = True
    noise.append(kw)


# ══════════════════════════════════════════════════════════════════════
# CADENA DE ATAQUE
# ══════════════════════════════════════════════════════════════════════

# Paso 1 — el usuario abre el adjunto desde Outlook
ev(id="evt-0030", ts=ts(9, 21, 48), type="process_creation", host=VICTIM, user=USER,
   parent={"image": OUTLOOK, "pid": 3100},
   process={"image": WINWORD, "pid": 4120,
            "cmdline": f'"{WINWORD}" /n "C:\\Users\\j.morales\\Downloads\\Factura_Marzo_4471.docm"'},
   integrity="Medium",
   attck=["T1566.001"], chain_step=1)

# Paso 2 — la macro escribe la DLL en Temp
ev(id="evt-0038", ts=ts(9, 22, 11), type="file_create", host=VICTIM, user=USER,
   process={"image": WINWORD},
   file={"path": DLL_TEMP, "name": "Factura_4471.dll"},
   hashes={"sha256": "9f2b7c41e8a03d5e6417b2c0d8e5a1934f7c2b8e0d461a9c3f5e7b2048d6c1a3"},
   attck=["T1105"], chain_step=2)

# Paso 3 — LOLBin: rundll32 carga la DLL (patrón IcedID verificado)
ev(id="evt-0041", ts=ts(9, 22, 17), type="process_creation", host=VICTIM, user=USER,
   parent={"image": WINWORD, "pid": 4120},
   process={"image": RUNDLL, "pid": 7332,
            "cmdline": f"rundll32.exe {DLL_TEMP},DllRegisterServer"},
   integrity="Medium",
   attck=["T1204.002", "T1218.011"], chain_step=3)

# Paso 4 — copia la DLL a una ubicación estable
ev(id="evt-0046", ts=ts(9, 22, 58), type="file_create", host=VICTIM, user=USER,
   process={"image": RUNDLL},
   file={"path": DLL_PERSIST, "name": "wsupdate.dll"},
   hashes={"sha256": "9f2b7c41e8a03d5e6417b2c0d8e5a1934f7c2b8e0d461a9c3f5e7b2048d6c1a3"},
   attck=["T1036.005"], chain_step=4)

# Paso 5 — persistencia: Run key 'Update' (patrón Lunar Spider verificado)
ev(id="evt-0048", ts=ts(9, 23, 2), type="registry_set", host=VICTIM, user=USER,
   process={"image": RUNDLL},
   registry={"key": r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run",
             "value": "Update",
             "data": f"rundll32.exe {DLL_PERSIST},StartW"},
   attck=["T1547.001"], chain_step=5)

# Paso 6 — resolución DNS del C2
ev(id="evt-0050", ts=ts(9, 23, 40), type="dns_query", host=VICTIM,
   process={"image": RUNDLL},
   query=C2_DOMAIN, answer=C2_IP, record_type="A",
   attck=["T1071.001"], chain_step=6)

# Paso 7 — BEACONING con jitter real (~62s sleep, 37% jitter — IcedID verificado)
beacon_time = DAY + timedelta(hours=9, minutes=24, seconds=5)
for i in range(34):
    ev(id=f"evt-06{i:02d}", ts=at(beacon_time), type="network_connection",
       host=VICTIM, user=USER,
       process={"image": RUNDLL, "pid": 7332},
       dst={"ip": C2_IP, "port": 443, "hostname": C2_DOMAIN},
       protocol="tcp", direction="outbound",
       bytes_sent=random.randint(840, 1680),
       attck=["T1071.001"], chain_step=7)
    sleep = 62 * (1 + random.uniform(-0.37, 0.37))
    beacon_time += timedelta(seconds=round(sleep))

# Paso 8 — reconocimiento del dominio
ev(id="evt-0710", ts=ts(9, 41, 12), type="process_creation", host=VICTIM, user=USER,
   parent={"image": RUNDLL, "pid": 7332},
   process={"image": CMD, "pid": 7800, "cmdline": "cmd.exe /c net group \"Domain Admins\" /domain"},
   integrity="Medium",
   attck=["T1069.002"], chain_step=8)

ev(id="evt-0711", ts=ts(9, 41, 13), type="process_creation", host=VICTIM, user=USER,
   parent={"image": CMD, "pid": 7800},
   process={"image": NET, "pid": 7804, "cmdline": "net.exe group \"Domain Admins\" /domain"},
   integrity="Medium",
   attck=["T1069.002"], chain_step=8)

# Paso 9 — EL PIVOTE CRÍTICO.
# La cuenta de servicio svc_backup tiene una sesión en el host comprometido.
# Quien contiene solo FIN-PC-07 y no mira esto, deja el incidente vivo.
ev(id="evt-0720", ts=ts(9, 47, 30), type="process_creation", host=VICTIM, user=SVC_USER,
   parent={"image": RUNDLL, "pid": 7332},
   process={"image": POWERSHELL, "pid": 8012,
            "cmdline": "powershell.exe -nop -w hidden -enc SQBuAHYAbwBrAGUALQBDAG0A"},
   integrity="High",
   attck=["T1059.001", "T1134.001"], chain_step=9)

# Paso 10 — movimiento lateral a un segundo host con esa cuenta
ev(id="evt-0730", ts=ts(9, 48, 15), type="network_connection", host=VICTIM, user=SVC_USER,
   process={"image": POWERSHELL, "pid": 8012},
   dst={"ip": "10.20.3.112", "port": 445, "hostname": VICTIM2},
   protocol="tcp", direction="outbound", bytes_sent=98304,
   attck=["T1021.002"], chain_step=10)

ev(id="evt-0735", ts=ts(9, 48, 52), type="file_create", host=VICTIM2, user=SVC_USER,
   process={"image": SVCHOST},
   file={"path": r"C:\Windows\Temp\wsupdate.dll", "name": "wsupdate.dll"},
   hashes={"sha256": "9f2b7c41e8a03d5e6417b2c0d8e5a1934f7c2b8e0d461a9c3f5e7b2048d6c1a3"},
   attck=["T1570"], chain_step=10)

ev(id="evt-0740", ts=ts(9, 49, 20), type="process_creation", host=VICTIM2, user=SVC_USER,
   parent={"image": SVCHOST, "pid": 920},
   process={"image": RUNDLL, "pid": 4456,
            "cmdline": r"rundll32.exe C:\Windows\Temp\wsupdate.dll,StartW"},
   integrity="High",
   attck=["T1218.011"], chain_step=10)

# Paso 11 — el segundo host también llama al C2
second_beacon = DAY + timedelta(hours=9, minutes=50, seconds=10)
for i in range(12):
    ev(id=f"evt-08{i:02d}", ts=at(second_beacon), type="network_connection",
       host=VICTIM2, user=SVC_USER,
       process={"image": RUNDLL, "pid": 4456},
       dst={"ip": C2_IP, "port": 443, "hostname": C2_DOMAIN},
       protocol="tcp", direction="outbound",
       bytes_sent=random.randint(840, 1680),
       attck=["T1071.001"], chain_step=11)
    second_beacon += timedelta(seconds=round(62 * (1 + random.uniform(-0.37, 0.37))))

ev(id="evt-0810", ts=ts(9, 50, 5), type="dns_query", host=VICTIM2,
   process={"image": RUNDLL},
   query=C2_DOMAIN, answer=C2_IP, record_type="A",
   attck=["T1071.001"], chain_step=11)


# ══════════════════════════════════════════════════════════════════════
# RUIDO BENIGNO — lo que hace que esto sea entrenamiento y no un quiz
# ══════════════════════════════════════════════════════════════════════

HOSTS = [f"FIN-PC-{i:02d}" for i in range(1, 15)] + \
        [f"RRHH-PC-{i:02d}" for i in range(1, 9)] + \
        [f"IT-PC-{i:02d}" for i in range(1, 5)] + \
        ["SRV-FILE-01", "SRV-APP-02", "SRV-DC-01"]

USERS = ["ACME\\a.lopez", "ACME\\r.diaz", "ACME\\m.gomez", "ACME\\c.ruiz",
         "ACME\\p.silva", "ACME\\l.castro", "ACME\\j.morales"]

# 1. Office lanzando PowerShell — EL MISMO PATRÓN que la alerta, pero legítimo.
#    Es lo que obliga a mirar la línea de comandos y no la relación padre-hijo.
for i in range(18):
    host = random.choice(HOSTS[:14])
    nz(id=f"nz-01{i:02d}", ts=ts(7, random.randint(0, 59), random.randint(0, 59)),
       type="process_creation", host=host, user="ACME\\svc_inventory",
       parent={"image": EXCEL, "pid": random.randrange(2000, 6000, 4)},
       process={"image": POWERSHELL, "pid": random.randrange(2000, 9000, 4),
                "cmdline": r"powershell.exe -NoProfile -File \\fs01\scripts\Get-InventoryReport.ps1"},
       integrity="Medium")

for i in range(9):
    nz(id=f"nz-02{i:02d}", ts=ts(8, random.randint(0, 59), random.randint(0, 59)),
       type="process_creation", host=random.choice(HOSTS[14:22]), user=random.choice(USERS),
       parent={"image": WINWORD, "pid": random.randrange(2000, 6000, 4)},
       process={"image": POWERSHELL, "pid": random.randrange(2000, 9000, 4),
                "cmdline": r"powershell.exe -File C:\Templates\MailMergeHelper.ps1"},
       integrity="Medium")

# 2. rundll32 legítimo — el proceso de la alerta, usado normalmente por Windows
for i in range(60):
    nz(id=f"nz-03{i:02d}", ts=ts(random.randint(7, 17), random.randint(0, 59)),
       type="process_creation", host=random.choice(HOSTS), user=random.choice(USERS),
       parent={"image": EXPLORER, "pid": random.randrange(1000, 2000, 4)},
       process={"image": RUNDLL, "pid": random.randrange(2000, 9000, 4),
                "cmdline": "rundll32.exe shell32.dll,Control_RunDLL desk.cpl"},
       integrity="Medium")

# 3. IT administrando: PowerShell remoto, PsExec, WMI
for i in range(11):
    nz(id=f"nz-04{i:02d}", ts=ts(random.randint(8, 16), random.randint(0, 59)),
       type="process_creation", host=random.choice(HOSTS), user="ACME\\t.admin",
       parent={"image": SVCHOST, "pid": 920},
       process={"image": POWERSHELL, "pid": random.randrange(2000, 9000, 4),
                "cmdline": "powershell.exe -Command Get-WmiObject Win32_Product"},
       integrity="High")

# 4. Backup nocturno moviendo volúmenes grandes (parece exfiltración)
for i in range(7):
    nz(id=f"nz-05{i:02d}", ts=ts(3, i * 7), type="network_connection",
       host="SRV-FILE-01", user=SVC_USER,
       process={"image": r"C:\Windows\System32\robocopy.exe", "pid": 7900},
       dst={"ip": "10.0.5.20", "port": 445, "hostname": "SRV-BACKUP-01"},
       protocol="tcp", direction="outbound",
       bytes_sent=random.randint(400_000_000, 900_000_000))

# 5. Escáner de vulnerabilidades: ruido de red masivo
for i in range(260):
    nz(id=f"nz-06{i:02d}", ts=ts(6, random.randint(0, 30), random.randint(0, 59)),
       type="network_connection", host="SRV-APP-02", user="ACME\\svc_scanner",
       process={"image": r"C:\Program Files\Nessus\nessusd.exe", "pid": 3030},
       dst={"ip": f"10.20.3.{random.randint(2, 254)}",
            "port": random.choice([22, 135, 139, 443, 445, 3389]),
            "hostname": random.choice(HOSTS)},
       protocol="tcp", direction="outbound", bytes_sent=random.randint(64, 512))

# 6. Navegación web normal
SITES = [("www.google.com", "142.250.78.4"), ("outlook.office365.com", "52.96.13.2"),
         ("teams.microsoft.com", "52.113.194.132"), ("www.afip.gob.ar", "104.18.32.7"),
         ("cdn.jsdelivr.net", "104.16.85.20"), ("github.com", "140.82.121.4"),
         ("update.microsoft.com", "20.73.194.208")]
for i in range(420):
    site, ip = random.choice(SITES)
    host = random.choice(HOSTS)
    t = ts(random.randint(8, 17), random.randint(0, 59), random.randint(0, 59))
    nz(id=f"nz-07{i:02d}", ts=t, type="network_connection", host=host,
       user=random.choice(USERS),
       process={"image": CHROME, "pid": random.randrange(2000, 9000, 4)},
       dst={"ip": ip, "port": 443, "hostname": site},
       protocol="tcp", direction="outbound", bytes_sent=random.randint(1024, 40960))
    nz(id=f"nz-08{i:02d}", ts=t, type="dns_query", host=host,
       process={"image": CHROME}, query=site, answer=ip, record_type="A")

# 7. CDN de terceros: dominio poco conocido, tráfico legítimo.
#    Parecido a tráfico de C2 si solo mirás el nombre del dominio.
for i in range(70):
    nz(id=f"nz-09{i:02d}", ts=ts(random.randint(8, 17), random.randint(0, 59)),
       type="network_connection", host=random.choice(HOSTS),
       user=random.choice(USERS),
       process={"image": CHROME, "pid": random.randrange(2000, 9000, 4)},
       dst={"ip": "185.199.108.153", "port": 443, "hostname": "static.cdn-prov.io"},
       protocol="tcp", direction="outbound", bytes_sent=random.randint(2048, 8192))

# 8. Escrituras de registro legítimas, incluyendo Run keys de software real
for i in range(12):
    nz(id=f"nz-10{i:02d}", ts=ts(random.randint(7, 17), random.randint(0, 59)),
       type="registry_set", host=random.choice(HOSTS), user=random.choice(USERS),
       process={"image": r"C:\Program Files\Google\Update\GoogleUpdate.exe"},
       registry={"key": r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run",
                 "value": "GoogleChromeAutoLaunch",
                 "data": r'"C:\Program Files\Google\Chrome\Application\chrome.exe" --no-startup-window'})

# 9. Archivos temporales de Office
for i in range(95):
    nz(id=f"nz-11{i:02d}", ts=ts(random.randint(8, 17), random.randint(0, 59)),
       type="file_create", host=random.choice(HOSTS), user=random.choice(USERS),
       process={"image": random.choice([WINWORD, EXCEL])},
       file={"path": f"C:\\Users\\user\\AppData\\Local\\Temp\\~WRD{i:04d}.tmp",
             "name": f"~WRD{i:04d}.tmp"})

# 10. Procesos de oficina normales — generador con paridad de fidelidad
#     (cmdlines reales, PID de sesión estable, afinidad usuario-host;
#     ver scenarios/_tooling/noise_generator.py). Reemplaza el bloque
#     anterior que usaba el placeholder "programa.exe" en los 380
#     eventos de WINWORD/EXCEL/OUTLOOK/chrome. Una sola llamada: el
#     generador ya asigna afinidad y PIDs de sesión internamente —
#     llamarlo varias veces reinicia esa asignación y puede reintroducir
#     colisiones de (host, pid) o de PIDs de sesión entre pasadas (R3/R5).
day_label = DAY.strftime("%Y-%m-%d")
for g in gen_process_noise(noise_rng, HOSTS, USERS, day=day_label):
    g["id"] = f"nz-12-{g['id']}"
    nz(**g)

# 11. El script de inventario invocó net user /domain — evidencia benigna
#     que sostiene el FP diseñado de ALERT-18 (auditoría de coherencia
#     2026-11-22: el summary "net user /domain" no tenía respaldo en
#     registros de FIN-PC-07; el único `net` registrado era el `net group
#     "Domain Admins"` de la cadena, que no es el indicador de esta
#     alerta). El script de inventario ya corre en este host (nz-0106/
#     0107/0111): acá el usuario de Finanzas lo ejecuta a pedido del
#     equipo de soporte y el script invoca net.exe. Valores literales,
#     SIN consumo de la semilla — el resto del dataset no se mueve.
nz(id="nz-1300", ts=ts(11, 12, 4), type="process_creation", host=VICTIM,
   user=USER, parent={"image": POWERSHELL, "pid": 5544},
   process={"image": NET, "pid": 5560, "cmdline": "net user /domain"},
   integrity="Medium")


# ── Escritura ─────────────────────────────────────────────────────────

def dump(path, data, header):
    with open(path, "w", encoding="utf-8") as f:
        f.write(header)
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True,
                       default_flow_style=False, width=1000)


dump(HERE / "events.yaml", events, """# SC-001 — eventos de la cadena de ataque
#
# 🔒 ARCHIVO AISLADO (SPEC §4.2 / scenarios/ISOLATION.md)
# Solo lo lee el motor de queries. El orquestador NO puede abrirlo:
# los campos `attck` y `chain_step` son la clave de corrección.
#
# Generado por generate.py (semilla fija). No editar a mano.

""")

dump(HERE / "noise.yaml", noise, """# SC-001 — ruido benigno
#
# 🔒 ARCHIVO AISLADO (SPEC §4.2)
# El marcador `noise: true` revelaría qué es benigno. Solo lo lee el motor.
#
# Generado por generate.py (semilla fija). No editar a mano.

""")

total = len(events) + len(noise)
print(f"  events.yaml : {len(events):>4} eventos de la cadena")
print(f"  noise.yaml  : {len(noise):>4} eventos benignos")
print(f"  ratio       : {len(events) / total * 100:.1f}% malicioso de {total} totales")
