"""
Genera el corpus benigno de ACME: 7 días de actividad normal de empresa.

SPEC §10.5 — es contra esto que se miden los falsos positivos de una regla
Sigma. Sin corpus benigno, el ciclo de §10.2 no mide nada: una regla probada
solo contra el ataque siempre parece perfecta.

Contiene deliberadamente lo que genera FP en la vida real:
  · Admins usando PsExec, PowerShell remoto, WMI legítimamente
  · Scripts programados corriendo de madrugada
  · Software que se comporta raro siendo legítimo
  · Escáner de vulnerabilidades disparando patrones de ataque

    python benign-corpus/acme-7d/generate.py
"""

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
random.seed(7007)

START = datetime(2026, 3, 7, tzinfo=timezone.utc)   # 7 días antes de SC-001
DAYS = 7

WINWORD = r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE"
EXCEL = r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE"
OUTLOOK = r"C:\Program Files\Microsoft Office\root\Office16\OUTLOOK.EXE"
POWERPNT = r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE"
RUNDLL = r"C:\Windows\System32\rundll32.exe"
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
CMD = r"C:\Windows\System32\cmd.exe"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
EXPLORER = r"C:\Windows\explorer.exe"
SVCHOST = r"C:\Windows\System32\svchost.exe"
WMIPRVSE = r"C:\Windows\System32\wbem\WmiPrvSE.exe"
PSEXESVC = r"C:\Windows\PSEXESVC.exe"
TEAMS = r"C:\Users\user\AppData\Local\Microsoft\Teams\Teams.exe"

WORKSTATIONS = ([f"FIN-PC-{i:02d}" for i in range(1, 15)]
                + [f"RRHH-PC-{i:02d}" for i in range(1, 9)]
                + [f"IT-PC-{i:02d}" for i in range(1, 5)]
                + [f"WS-VEN-{i:02d}" for i in range(1, 11)])
SERVERS = ["SRV-FILE-01", "SRV-APP-02", "SRV-DC-01", "SRV-HR-01", "SRV-BACKUP-01"]
ALL_HOSTS = WORKSTATIONS + SERVERS

USERS = ["ACME\\a.lopez", "ACME\\r.diaz", "ACME\\m.gomez", "ACME\\c.ruiz",
         "ACME\\p.silva", "ACME\\l.castro", "ACME\\j.morales",
         "ACME\\f.vega", "ACME\\n.rojas", "ACME\\d.paz"]
ADMINS = ["ACME\\t.admin", "ACME\\s.admin"]

events = []


def ts(day, hour, minute=None, second=None):
    dt = START + timedelta(
        days=day, hours=hour,
        minutes=minute if minute is not None else random.randint(0, 59),
        seconds=second if second is not None else random.randint(0, 59),
    )
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def ev(**kw):
    kw["noise"] = True
    events.append(kw)


counter = [0]


def nid(prefix):
    counter[0] += 1
    return f"{prefix}-{counter[0]:05d}"


for day in range(DAYS):
    weekend = (START + timedelta(days=day)).weekday() >= 5
    load = 0.25 if weekend else 1.0

    # ── 1. Office lanzando PowerShell — EL patrón de la alerta, benigno ──
    # Script de inventario de IT, todas las mañanas a las 7.
    for i in range(int(14 * load)):
        ev(id=nid("bn"), ts=ts(day, 7, random.randint(0, 25)),
           type="process_creation", host=random.choice(WORKSTATIONS[:14]),
           user="ACME\\svc_inventory",
           parent={"image": EXCEL, "pid": random.randint(2000, 6000)},
           process={"image": POWERSHELL, "pid": random.randint(2000, 9000),
                    "cmdline": r"powershell.exe -NoProfile -ExecutionPolicy Bypass "
                               r"-File \\fs01\scripts\Get-InventoryReport.ps1"},
           integrity="Medium")

    # Mail merge de RRHH
    for i in range(int(6 * load)):
        ev(id=nid("bn"), ts=ts(day, random.randint(8, 16)),
           type="process_creation", host=random.choice(WORKSTATIONS[14:22]),
           user=random.choice(USERS),
           parent={"image": WINWORD, "pid": random.randint(2000, 6000)},
           process={"image": POWERSHELL, "pid": random.randint(2000, 9000),
                    "cmdline": r"powershell.exe -File C:\Templates\MailMergeHelper.ps1"},
           integrity="Medium")

    # Add-in firmado de Excel
    for i in range(int(4 * load)):
        ev(id=nid("bn"), ts=ts(day, random.randint(8, 17)),
           type="process_creation", host=random.choice(WORKSTATIONS),
           user=random.choice(USERS),
           parent={"image": EXCEL, "pid": random.randint(2000, 6000)},
           process={"image": POWERSHELL, "pid": random.randint(2000, 9000),
                    "cmdline": r"powershell.exe -NoProfile -File "
                               r"\\fs01\addins\FinanceReporting.ps1"},
           integrity="Medium")

    # ── 1b. Office lanzando RUNDLL32 legítimamente ──────────────────────
    # El señuelo más importante del corpus: es exactamente la relación
    # padre-hijo del ataque de SC-001, pero benigna. Sin esto, una regla
    # que solo mire "Office → rundll32" daría 0 FP y parecería buena —
    # cuando en realidad es frágil. El complemento de Office y el add-in
    # de firma digital hacen esto todos los días.
    for cmdline in [
        r"rundll32.exe C:\Program Files\Common Files\Microsoft Shared\OFFICE16\MSOXMLMF.DLL,Entry",
        r'rundll32.exe "C:\Program Files\Adobe\Acrobat\Acrobat\AcroPDF.dll",RegisterPDFHandler',
        r"rundll32.exe C:\Windows\System32\mshtml.dll,PrintHTML",
    ]:
        for i in range(int(random.randint(1, 3) * load)):
            ev(id=nid("bn"), ts=ts(day, random.randint(8, 17)),
               type="process_creation", host=random.choice(WORKSTATIONS),
               user=random.choice(USERS),
               parent={"image": random.choice([WINWORD, EXCEL, POWERPNT]),
                       "pid": random.randint(2000, 6000)},
               process={"image": RUNDLL, "pid": random.randint(2000, 9000),
                        "cmdline": cmdline},
               integrity="Medium")

    # ── 2. rundll32 legítimo ────────────────────────────────────────────
    for cmdline in [
        "rundll32.exe shell32.dll,Control_RunDLL desk.cpl",
        "rundll32.exe shell32.dll,Control_RunDLL main.cpl",
        "rundll32.exe printui.dll,PrintUIEntry /in /n \\\\fs01\\HP-Piso2",
        "rundll32.exe dfshim.dll,ShOpenVerbApplication",
    ]:
        for i in range(int(random.randint(2, 6) * load)):
            ev(id=nid("bn"), ts=ts(day, random.randint(8, 18)),
               type="process_creation", host=random.choice(ALL_HOSTS),
               user=random.choice(USERS),
               parent={"image": EXPLORER, "pid": random.randint(1000, 2000)},
               process={"image": RUNDLL, "pid": random.randint(2000, 9000),
                        "cmdline": cmdline},
               integrity="Medium")

    # ── 3. Administración de IT ─────────────────────────────────────────
    for i in range(int(8 * load)):
        ev(id=nid("bn"), ts=ts(day, random.randint(8, 18)),
           type="process_creation", host=random.choice(ALL_HOSTS),
           user=random.choice(ADMINS),
           parent={"image": WMIPRVSE, "pid": 1540},
           process={"image": POWERSHELL, "pid": random.randint(2000, 9000),
                    "cmdline": "powershell.exe -Command Get-WmiObject Win32_Product"},
           integrity="High")

    # PsExec: parece movimiento lateral, es IT desplegando
    for i in range(int(3 * load)):
        host = random.choice(WORKSTATIONS)
        ev(id=nid("bn"), ts=ts(day, random.randint(9, 17)),
           type="process_creation", host=host, user=random.choice(ADMINS),
           parent={"image": SVCHOST, "pid": 920},
           process={"image": PSEXESVC, "pid": random.randint(2000, 9000),
                    "cmdline": "PSEXESVC.exe"},
           integrity="System")
        ev(id=nid("bn"), ts=ts(day, random.randint(9, 17)),
           type="process_creation", host=host, user=random.choice(ADMINS),
           parent={"image": PSEXESVC, "pid": random.randint(2000, 9000)},
           process={"image": CMD, "pid": random.randint(2000, 9000),
                    "cmdline": r"cmd.exe /c C:\Deploy\install-agent.bat"},
           integrity="System")

    # PowerShell remoto con -enc legítimo (herramienta de gestión)
    for i in range(int(2 * load)):
        ev(id=nid("bn"), ts=ts(day, random.randint(2, 4)),
           type="process_creation", host=random.choice(SERVERS),
           user="ACME\\svc_monitoring",
           parent={"image": SVCHOST, "pid": 920},
           process={"image": POWERSHELL, "pid": random.randint(2000, 9000),
                    "cmdline": "powershell.exe -NoProfile -EncodedCommand "
                               "RwBlAHQALQBQAHIAbwBjAGUAcwBzAA=="},
           integrity="High")

    # ── 4. Backup nocturno — volumen alto, parece exfiltración ──────────
    for i in range(6):
        ev(id=nid("bn"), ts=ts(day, 3, i * 8),
           type="network_connection", host="SRV-FILE-01",
           user="ACME\\svc_backup",
           process={"image": r"C:\Windows\System32\robocopy.exe", "pid": 7900},
           dst={"ip": "10.0.5.20", "port": 445, "hostname": "SRV-BACKUP-01"},
           protocol="tcp", direction="outbound",
           bytes_sent=random.randint(400_000_000, 900_000_000))

    ev(id=nid("bn"), ts=ts(day, 3, 2), type="registry_set",
       host="SRV-FILE-01", user="ACME\\svc_backup",
       process={"image": POWERSHELL},
       registry={"key": r"HKLM\SOFTWARE\ACME\Backup", "value": "LastRun",
                 "data": ts(day, 3, 0, 0)})

    # ── 5. Escáner de vulnerabilidades (martes) ─────────────────────────
    if (START + timedelta(days=day)).weekday() == 1:
        for i in range(180):
            ev(id=nid("bn"), ts=ts(day, 6, random.randint(0, 45)),
               type="network_connection", host="SRV-APP-02",
               user="ACME\\svc_scanner",
               process={"image": r"C:\Program Files\Nessus\nessusd.exe", "pid": 3030},
               dst={"ip": f"10.20.3.{random.randint(2, 254)}",
                    "port": random.choice([22, 135, 139, 443, 445, 3389, 5985]),
                    "hostname": random.choice(ALL_HOSTS)},
               protocol="tcp", direction="outbound",
               bytes_sent=random.randint(64, 512))

    # ── 6. Navegación web ───────────────────────────────────────────────
    SITES = [("www.google.com", "142.250.78.4"),
             ("outlook.office365.com", "52.96.13.2"),
             ("teams.microsoft.com", "52.113.194.132"),
             ("www.afip.gob.ar", "104.18.32.7"),
             ("cdn.jsdelivr.net", "104.16.85.20"),
             ("github.com", "140.82.121.4"),
             ("update.microsoft.com", "20.73.194.208"),
             ("static.cdn-prov.io", "185.199.108.153"),
             ("api.slack.com", "99.86.4.12"),
             ("login.microsoftonline.com", "20.190.159.4")]

    for i in range(int(260 * load)):
        site, ip = random.choice(SITES)
        host = random.choice(WORKSTATIONS)
        user = random.choice(USERS)
        t = ts(day, random.randint(8, 18))
        ev(id=nid("bn"), ts=t, type="network_connection", host=host, user=user,
           process={"image": random.choice([CHROME, TEAMS, OUTLOOK]),
                    "pid": random.randint(2000, 9000)},
           dst={"ip": ip, "port": 443, "hostname": site},
           protocol="tcp", direction="outbound",
           bytes_sent=random.randint(1024, 80000))
        if random.random() < 0.6:
            ev(id=nid("bn"), ts=t, type="dns_query", host=host,
               process={"image": CHROME}, query=site, answer=ip, record_type="A")

    # Agente APM: beaconing legítimo cada 60s. El mismo patrón que el C2.
    for i in range(int(90 * load)):
        ev(id=nid("bn"), ts=ts(day, 8 + i // 8, (i * 7) % 60),
           type="network_connection", host="SRV-APP-02",
           user="ACME\\svc_monitoring",
           process={"image": r"C:\Program Files\APM\apm-agent.exe", "pid": 4040},
           dst={"ip": "52.14.201.33", "port": 443, "hostname": "ingest.apm-saas.com"},
           protocol="tcp", direction="outbound",
           bytes_sent=random.randint(900, 1500))

    # ── 7. Registro: Run keys legítimas ─────────────────────────────────
    for value, data, image in [
        ("GoogleChromeAutoLaunch",
         r'"C:\Program Files\Google\Chrome\Application\chrome.exe" --no-startup-window',
         r"C:\Program Files\Google\Update\GoogleUpdate.exe"),
        ("OneDrive", r'"C:\Program Files\Microsoft OneDrive\OneDrive.exe" /background',
         r"C:\Program Files\Microsoft OneDrive\OneDriveSetup.exe"),
        ("Teams", r'"C:\Users\user\AppData\Local\Microsoft\Teams\Update.exe" --processStart',
         TEAMS),
        ("SecurityHealth", r"%windir%\system32\SecurityHealthSystray.exe", SVCHOST),
    ]:
        for i in range(int(random.randint(1, 4) * load)):
            ev(id=nid("bn"), ts=ts(day, random.randint(8, 18)),
               type="registry_set", host=random.choice(WORKSTATIONS),
               user=random.choice(USERS),
               process={"image": image},
               registry={"key": r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run",
                         "value": value, "data": data})

    # ── 8. Archivos ─────────────────────────────────────────────────────
    for i in range(int(50 * load)):
        n = random.randint(1, 9999)
        ev(id=nid("bn"), ts=ts(day, random.randint(8, 18)),
           type="file_create", host=random.choice(WORKSTATIONS),
           user=random.choice(USERS),
           process={"image": random.choice([WINWORD, EXCEL, POWERPNT])},
           file={"path": f"C:\\Users\\user\\AppData\\Local\\Temp\\~WRD{n:04d}.tmp",
                 "name": f"~WRD{n:04d}.tmp"})

    # Actualizador que escribe DLLs en AppData — legítimo, parece dropper
    for i in range(int(3 * load)):
        ev(id=nid("bn"), ts=ts(day, random.randint(2, 5)),
           type="file_create", host=random.choice(WORKSTATIONS),
           user=random.choice(USERS),
           process={"image": r"C:\Program Files\Google\Update\GoogleUpdate.exe"},
           file={"path": r"C:\Users\user\AppData\Local\Google\Update\1.3.36\goopdate.dll",
                 "name": "goopdate.dll"})

    # ── 9. Procesos de oficina ──────────────────────────────────────────
    for i in range(int(200 * load)):
        ev(id=nid("bn"), ts=ts(day, random.randint(7, 19)),
           type="process_creation", host=random.choice(WORKSTATIONS),
           user=random.choice(USERS),
           parent={"image": EXPLORER, "pid": random.randint(1000, 2000)},
           process={"image": random.choice([WINWORD, EXCEL, OUTLOOK, CHROME,
                                            POWERPNT, TEAMS]),
                    "pid": random.randint(2000, 9000),
                    "cmdline": '"aplicacion.exe"'},
           integrity="Medium")


events.sort(key=lambda e: e["ts"])

out = HERE / "events.yaml"
with open(out, "w", encoding="utf-8") as f:
    f.write("""# Corpus benigno ACME — 7 días de actividad normal (SPEC §10.5)
#
# 🔒 Lo lee el motor, no el orquestador.
#
# Contra esto se miden los FALSOS POSITIVOS de una regla Sigma. Una regla
# probada solo contra el ataque siempre parece perfecta.
#
# Generado por generate.py (semilla fija). No editar a mano.

""")
    yaml.safe_dump(events, f, sort_keys=False, allow_unicode=True,
                   default_flow_style=False, width=1000)

by_type = {}
for e in events:
    by_type[e["type"]] = by_type.get(e["type"], 0) + 1

print(f"  {len(events)} eventos benignos en {DAYS} días\n")
for t, n in sorted(by_type.items(), key=lambda x: -x[1]):
    print(f"    {t:<22} {n:>5}")
