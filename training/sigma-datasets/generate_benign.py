# -*- coding: utf-8 -*-
"""
Genera los 3 corpus benignos de la pista Sigma (semilla fija — no
editar a mano; re-generar si hace falta):

    sigma-datasets/benign-oficina/events.yaml    (168 eventos)
    sigma-datasets/benign-servidor/events.yaml   (156 eventos)
    sigma-datasets/benign-ruido/events.yaml      (152 eventos)

Formato directorio que exige engine/sigma/measure.py: events.yaml con
lista de dicts y noise: true en cada fila. Son el suelo de Falsos
Positivos de los ejercicios SX-01..SX-15 — incluyen los señuelos
clásicos (rundll32 legítimo, scripts de IT lanzados por Office,
actualizadores) para que una regla vaga mida caro.

Correr:  python training/sigma-datasets/generate_benign.py
"""

import random
from pathlib import Path

import yaml

SEED = 20261212
HERE = Path(__file__).resolve().parent

BASE_TS = "2026-04-06T08:%02d:%02dZ"


def _ts(r, start_min=0):
    """Timestamp determinista repartiendo eventos en la jornada."""
    minute = (start_min + r.randrange(0, 60)) % 60
    hour = 7 + (start_min // 60) % 12
    return BASE_TS % (hour, minute)


def _row(r, seq, prefix, typ, host, user, extra, start_min=0):
    row = {
        "id": f"{prefix}-{seq:04d}",
        "ts": _ts(r, start_min + seq),
        "type": typ,
        "host": host,
        "user": user,
    }
    row.update(extra)
    row["noise"] = True
    return row


# ── Oficina: Office normal, scripts diarios de IT, add-ins firmados ────
def eventos_oficina(r):
    rows, seq = [], 0
    pcs = ["OFF-PC-11", "OFF-PC-12", "OFF-PC-14", "OFF-PC-15"]
    users = [r"ACME\l.ferreyra", r"ACME\m.torres", r"ACME\p.gomez"]
    office = [r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
              r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE",
              r"C:\Program Files\Microsoft Office\root\Office16\OUTLOOK.EXE"]
    scripts = [
        r"powershell.exe -NoProfile -File C:\IT\scripts\Get-InventoryReport.ps1",
        r"powershell.exe -NoProfile -File C:\IT\scripts\MailMergeHelper.ps1",
        r"powershell.exe -NoProfile -File C:\IT\scripts\Sync-Mailboxes.ps1",
    ]
    for _ in range(26):                       # Outlook/Word/Excel abriendo
        seq += 1
        parent = r"C:\Program Files\Microsoft Office\root\Office16\OUTLOOK.EXE"
        child = r.choice([office[0], office[1]])
        rows.append(_row(r, seq, "bofi", "process_creation",
                         r.choice(pcs), r.choice(users),
                         {"parent": {"image": parent, "pid": 3000 + seq},
                          "process": {"image": child, "pid": 4000 + seq,
                                      "cmdline": f'"{child}" /n "C:\\Users\\'
                                      f'docs\\Informe_{seq}.docx"'},
                          "integrity": "Medium"}, start_min=seq * 2))
    for _ in range(22):                       # scripts de IT por Office
        seq += 1
        parent = r.choice(office[:2])
        script = r.choice(scripts)
        rows.append(_row(r, seq, "bofi", "process_creation",
                         r.choice(pcs), r.choice(users),
                         {"parent": {"image": parent, "pid": 3000 + seq},
                          "process": {"image": r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                                      "pid": 5000 + seq,
                                      "cmdline": script},
                          "integrity": "Medium"}, start_min=seq * 2))
    for _ in range(18):                       # rundll32 legítimo
        seq += 1
        modo = r.randrange(3)
        if modo == 0:
            parent = r"C:\Windows\explorer.exe"
            cmd = (r"rundll32.exe C:\Windows\System32\shell32.dll,"
                   r"Control_RunDLL")
        elif modo == 1:
            parent = r.choice(office[:2])
            cmd = (r"rundll32.exe \"C:\Program Files\Common Files\Microsoft "
                   r"Shared\OFFICE16\MSOXMLMF.DLL\",Entry")
        else:
            parent = r"C:\Windows\explorer.exe"
            cmd = (r"rundll32.exe C:\Windows\System32\mshtml.dll,PrintHTML")
        rows.append(_row(r, seq, "bofi", "process_creation",
                         r.choice(pcs), r.choice(users),
                         {"parent": {"image": parent, "pid": 2000 + seq},
                          "process": {"image": r"C:\Windows\System32\rundll32.exe",
                                      "pid": 6000 + seq, "cmdline": cmd},
                          "integrity": "Medium"}, start_min=seq * 2))
    for _ in range(30):                       # archivos de Office en Temp
        seq += 1
        name = r.choice(["~DF", "WRS", "MSFT"]) + f"{seq:04d}.tmp"
        rows.append(_row(r, seq, "bofi", "file_create",
                         r.choice(pcs), r.choice(users),
                         {"process": {"image": r.choice(office)},
                          "file": {"path": r"C:\Users\docs\AppData\Local\Temp\\"
                                  + name,
                                   "name": name}}, start_min=seq * 2))
    for _ in range(24):                       # red de correo/navegación
        seq += 1
        rows.append(_row(r, seq, "bofi", "network_connection",
                         r.choice(pcs), r.choice(users),
                         {"process": {"image": r.choice(office)},
                          "dst": {"ip": r.choice(["52.96.14.17", "104.18.32.47",
                                                  "13.107.42.14"]),
                                  "port": 443,
                                  "hostname": r.choice(["outlook.office365.com",
                                                        "login.microsoftonline.com",
                                                        "cdn.office.net"])},
                          "protocol": "tcp", "direction": "outbound"},
                         start_min=seq * 2))
    for _ in range(26):                       # registros de Office
        seq += 1
        rows.append(_row(r, seq, "bofi", "registry_set",
                         r.choice(pcs), r.choice(users),
                         {"process": {"image": r.choice(office)},
                          "registry": {"key": "HKCU\\Software\\Microsoft\\Office\\" +
                                       r.choice(["16.0\\Word", "16.0\\Excel",
                                                 "16.0\\Outlook"]),
                                       "value": r.choice(["MRUList",
                                                          "LastSavePath",
                                                          "DefaultPath"]),
                                       "data": f"C:\\Users\\docs\\Documents\\" +
                                               f"Doc_{seq}.docx"}},
                         start_min=seq * 2))
    for _ in range(22):                       # descargas y adjuntos
        seq += 1
        name = r.choice(["Presupuesto", "Acta", "Factura", "Informe"]) + \
            f"_{seq}.xlsx"
        rows.append(_row(r, seq, "bofi", "file_create",
                         r.choice(pcs), r.choice(users),
                         {"process": {"image": r"C:\Program Files\Google\Chrome\Application\chrome.exe"},
                          "file": {"path": r"C:\Users\docs\Downloads\\" + name,
                                   "name": name}}, start_min=seq * 2))
    return rows


# ── Servidor: backup 3am, deploys, WMI administrativo, PsExec ──────────
def eventos_servidor(r):
    rows, seq = [], 0
    srvs = ["SRV-FILE-01", "SRV-DB-02", "SRV-WEB-01"]
    admin = r"ACME\svc_deploy"
    backup = r"ACME\svc_backup"
    for _ in range(30):                       # robocopy de backup
        seq += 1
        rows.append(_row(r, seq, "bserv", "network_connection",
                         "SRV-FILE-01", backup,
                         {"process": {"image": r"C:\Windows\System32\robocopy.exe",
                                      "pid": 7900},
                          "dst": {"ip": "10.0.5.20", "port": 445,
                                  "hostname": "SRV-BACKUP-01"},
                          "protocol": "tcp", "direction": "outbound",
                          "bytes_sent": 879109169}, start_min=seq * 3))
    for _ in range(18):                       # registro del backup
        seq += 1
        rows.append(_row(r, seq, "bserv", "registry_set",
                         "SRV-FILE-01", backup,
                         {"process": {"image": r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"},
                          "registry": {"key": r"HKLM\SOFTWARE\ACME\Backup",
                                       "value": "LastRun",
                                       "data": "2026-04-06T03:00:00Z"}},
                         start_min=seq * 3))
    for _ in range(24):                       # deploys con PowerShell
        seq += 1
        host = r.choice(srvs)
        rows.append(_row(r, seq, "bserv", "process_creation",
                         host, admin,
                         {"parent": {"image": r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                                     "pid": 1500 + seq},
                          "process": {"image": r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                                      "pid": 1600 + seq,
                                      "cmdline": r"powershell.exe -NoProfile "
                                      r"-File \\srv-artifacts\deploy\Rollout-"
                                      f"Service{seq}.ps1"},
                          "integrity": "High"}, start_min=seq * 3))
    for _ in range(16):                       # WMI administrativo
        seq += 1
        host = r.choice(srvs)
        rows.append(_row(r, seq, "bserv", "process_creation",
                         host, admin,
                         {"parent": {"image": r"C:\Windows\System32\wbem\wmiprvse.exe",
                                     "pid": 900 + seq},
                          "process": {"image": r"C:\Windows\System32\wbem\wmic.exe",
                                      "pid": 1700 + seq,
                                      "cmdline": r"wmic.exe /node:" + host +
                                      r" process list brief"},
                          "integrity": "High"}, start_min=seq * 3))
    for _ in range(14):                       # PsExec entre servidores
        seq += 1
        rows.append(_row(r, seq, "bserv", "process_creation",
                         r.choice(srvs), admin,
                         {"parent": {"image": r"C:\Windows\System32\PSEXESVC.exe",
                                     "pid": 1800 + seq},
                          "process": {"image": r"C:\Windows\System32\cmd.exe",
                                      "pid": 1900 + seq,
                                      "cmdline": r"cmd.exe /c sc query ACME-"
                                      + f"Agent{seq % 5}"},
                          "integrity": "High"}, start_min=seq * 3))
    for _ in range(16):                       # servicios instalados
        seq += 1
        rows.append(_row(r, seq, "bserv", "service_install",
                         r.choice(srvs), admin,
                         {"process": {"image": r"C:\Windows\System32\services.exe"},
                          "service": {"name": f"ACME-Agent{seq % 5}",
                                      "path": r"C:\Program Files\ACME\Agent"
                                              f"\agent{seq % 5}.exe"}},
                         start_min=seq * 3))
    for _ in range(20):                       # tareas programadas
        seq += 1
        rows.append(_row(r, seq, "bserv", "scheduled_task",
                         r.choice(srvs), admin,
                         {"process": {"image": r"C:\Windows\System32\taskschd.exe"},
                          "task": {"name": r.choice(["ACME-Nightly-Maint",
                                                     "ACME-LogRotate",
                                                     "ACME-Index-Refresh"]),
                                   "action": r"powershell.exe -File "
                                   r"C:\IT\tasks\maint.ps1"}},
                         start_min=seq * 3))
    for _ in range(18):                       # acceso a bases de datos
        seq += 1
        rows.append(_row(r, seq, "bserv", "network_connection",
                         r.choice(srvs), admin,
                         {"process": {"image": r"C:\Program Files\Microsoft SQL Server\160\Tools\Binn\sqlcmd.exe"},
                          "dst": {"ip": "10.0.8.14", "port": 1433,
                                  "hostname": "SRV-DB-02"},
                          "protocol": "tcp", "direction": "outbound"},
                         start_min=seq * 3))
    return rows


# ── Ruido: EDR, escáneres de vulnerabilidades, actualizadores ──────────
def eventos_ruido(r):
    rows, seq = [], 0
    hosts = ["OFF-PC-11", "OFF-PC-14", "SRV-FILE-01", "SRV-WEB-01",
             "SRV-DB-02"]
    users = [r"ACME\l.ferreyra", r"ACME\svc_edr", r"NT AUTHORITY\SYSTEM"]
    for _ in range(34):                       # agente EDR barriendo
        seq += 1
        rows.append(_row(r, seq, "bruido", "process_creation",
                         r.choice(hosts), r"ACME\svc_edr",
                         {"parent": {"image": r"C:\Program Files\ACME-EDR\sensor.exe",
                                     "pid": 1000 + seq},
                          "process": {"image": r"C:\Program Files\ACME-EDR\scanner.exe",
                                      "pid": 1100 + seq,
                                      "cmdline": r"scanner.exe --scan --quarantine "
                                      f"--pass {seq}"},
                          "integrity": "System"}, start_min=seq))
    for _ in range(28):                       # actualizadores
        seq += 1
        upd = r.choice([
            r"C:\Program Files\Google\Update\GoogleUpdate.exe",
            r"C:\Program Files (x86)\Google\Update\GoogleUpdate.exe",
            r"C:\Windows\SoftwareDistribution\Download\setupact.log",
        ])
        rows.append(_row(r, seq, "bruido", "process_creation",
                         r.choice(hosts), r"NT AUTHORITY\SYSTEM",
                         {"parent": {"image": r"C:\Windows\System32\svchost.exe",
                                     "pid": 1200 + seq},
                          "process": {"image": upd, "pid": 1300 + seq,
                                      "cmdline": upd + " /ua /install"},
                          "integrity": "System"}, start_min=seq))
    for _ in range(26):                       # escáner de vulnerabilidades
        seq += 1
        rows.append(_row(r, seq, "bruido", "network_connection",
                         r.choice(hosts), r"NT AUTHORITY\SYSTEM",
                         {"process": {"image": r"C:\Program Files\VulnScan\agent.exe"},
                          "dst": {"ip": r.choice(["10.0.9.31", "10.0.9.32"]),
                                  "port": 443,
                                  "hostname": "vulnscan.acme.local"},
                          "protocol": "tcp", "direction": "outbound"},
                         start_min=seq))
    for _ in range(24):                       # Windows Update instalando
        seq += 1
        rows.append(_row(r, seq, "bruido", "process_creation",
                         r.choice(hosts), r"NT AUTHORITY\SYSTEM",
                         {"parent": {"image": r"C:\Windows\System32\svchost.exe",
                                     "pid": 1400 + seq},
                          "process": {"image": r"C:\Windows\System32\wuauclt.exe",
                                      "pid": 1500 + seq,
                                      "cmdline": "wuauclt.exe /detectnow /updatenow"},
                          "integrity": "System"}, start_min=seq))
    for _ in range(22):                       # registros de telemetría
        seq += 1
        rows.append(_row(r, seq, "bruido", "registry_set",
                         r.choice(hosts), r"NT AUTHORITY\SYSTEM",
                         {"process": {"image": r"C:\Program Files\ACME-EDR\sensor.exe"},
                          "registry": {"key": r"HKLM\SOFTWARE\ACME-EDR\State",
                                       "value": "LastHeartbeat",
                                       "data": f"2026-04-06T09:{seq % 60:02d}:00Z"}},
                         start_min=seq))
    for _ in range(18):                       # limpieza y mantenimiento
        seq += 1
        tool = r.choice([r"C:\Windows\System32\defrag.exe",
                         r"C:\Windows\System32\cleanmgr.exe",
                         r"C:\Windows\System32\DiskCleanup.exe"])
        rows.append(_row(r, seq, "bruido", "process_creation",
                         r.choice(hosts), r"NT AUTHORITY\SYSTEM",
                         {"parent": {"image": r"C:\Windows\System32\svchost.exe",
                                     "pid": 1600 + seq},
                          "process": {"image": tool, "pid": 1700 + seq,
                                      "cmdline": tool + " C: /A /X"},
                          "integrity": "System"}, start_min=seq))
    return rows


# ── Señuelos ─────────────────────────────────────────────────────────
# Actividad legítima del mismo tipo que lo que cada ejercicio busca: sin
# ella, una regla de una sola condición medía 0 FP y aprobaba. Van con
# valores fijos (no consumen el azar: las filas de arriba no se mueven).

SYS = "C:\\Windows\\System32\\"
PS = SYS + "WindowsPowerShell\\v1.0\\powershell.exe"
EXPLORER = "C:\\Windows\\explorer.exe"
CMD = SYS + "cmd.exe"


def _fijos(prefix, host, user, specs):
    rows = []
    for n, (typ, extra) in enumerate(specs, 1):
        row = {"id": f"{prefix}-s{n:03d}",
               "ts": f"2026-04-06T1{n % 8}:{n * 7 % 60:02d}:00Z",
               "type": typ, "host": host, "user": user}
        row.update(extra)
        row["noise"] = True
        rows.append(row)
    return rows


def _proc(parent, image, cmdline):
    return ("process_creation", {"parent": {"image": parent, "pid": 2100},
                                 "process": {"image": image, "pid": 2200,
                                             "cmdline": cmdline},
                                 "integrity": "Medium"})


def _file(image, path):
    return ("file_create", {"process": {"image": image},
                            "file": {"path": path,
                                     "name": path.rsplit("\\", 1)[-1]}})


def _reg(image, key, value, data):
    return ("registry_set", {"process": {"image": image},
                             "registry": {"key": key, "value": value,
                                          "data": data}})


def senuelos_oficina():
    appdata = r"C:\Users\docs\AppData\Roaming\Microsoft"
    chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    word = r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE"
    return _fijos("bofi", "OFF-PC-12", r"ACME\m.torres", [
        _file(chrome, appdata + r"\Windows\Start Menu\Programs\Chrome Apps\Correo.lnk"),
        _file(SYS + "msiexec.exe", appdata + r"\Windows\Start Menu\Programs\ACME\Portal.lnk"),
        _file(word, appdata + r"\Templates\Normal.dotm"),
        _file(EXPLORER, r"C:\Users\docs\Desktop\Planilla.lnk"),
        _file(SYS + "robocopy.exe", r"C:\IT\scripts\mapear_unidades.vbs"),
        _proc(CMD, SYS + "bitsadmin.exe", "bitsadmin.exe /list /allusers"),
        _proc(EXPLORER, r"C:\Program Files\ACME\Sync\acmesync.exe",
              r"acmesync.exe /transfer C:\Users\docs\Documents"),
    ])


def senuelos_servidor():
    appdata = r"C:\Users\svc_deploy\AppData"
    agent = r"C:\Program Files\ACME\Agent\agent1.exe"
    reg = SYS + "reg.exe"
    return _fijos("bserv", "SRV-FILE-01", r"ACME\svc_deploy", [
        _proc(CMD, SYS + "findstr.exe",
              r'findstr.exe /s /i "DownloadString DownloadFile" \\srv-artifacts\deploy\*.ps1'),
        _proc(CMD, SYS + "net.exe", r"net.exe use \\SRV-FILE-01\deploy"),
        _proc(CMD, SYS + "findstr.exe", r'findstr.exe /i "admin$" C:\IT\logs\accesos.log'),
        _proc(SYS + "services.exe", agent, "agent1.exe --service"),
        _proc(PS, CMD, r"cmd.exe /c del /q C:\ProgramData\ACME\logs\*.tmp"),
        _proc(PS, appdata + r"\Local\Programs\AzCopy\azcopy.exe",
              r"azcopy.exe sync D:\datos https://respaldo.acme.local/datos"),
        _proc(PS, SYS + "robocopy.exe",
              "robocopy.exe " + appdata + r"\Roaming \\SRV-BACKUP-01\perfiles /MIR"),
        _reg(PS, r"HKLM\SOFTWARE\ACME\Backup\RunHistory", "LastResult", "0"),
        _reg(agent, r"HKLM\SYSTEM\CurrentControlSet\Services\ACME-Agent1\Parameters",
             "RunIntervalMinutes", "15"),
        _reg(SYS + "msiexec.exe",
             r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\ACME-Agent",
             "DisplayVersion", "4.2.1"),
        _proc(CMD, reg,
              r'reg.exe query "HKLM\SOFTWARE\Policies\Microsoft\Windows Defender" /s'),
        _proc(CMD, reg,
              r"reg.exe add HKLM\SOFTWARE\ACME\Backup /v Retention /t REG_DWORD /d 30 /f"),
    ])


def senuelos_ruido():
    local = r"C:\Users\l.ferreyra\AppData\Local"
    sensor = r"C:\Program Files\ACME-EDR\sensor.exe"
    scanner = r"C:\Program Files\ACME-EDR\scanner.exe"
    schtasks = SYS + "schtasks.exe"
    return _fijos("bruido", "OFF-PC-11", r"ACME\l.ferreyra", [
        _proc(CMD, r"C:\Tools\Soporte\procdump64.exe",
              r"procdump64.exe -ma w3wp.exe D:\diag\w3wp.dmp"),
        _proc(sensor, SYS + "tasklist.exe", 'tasklist.exe /fi "imagename eq lsass.exe"'),
        _proc(CMD, schtasks, 'schtasks.exe /query /tn "ACME-Nightly-Maint" /v'),
        _proc(sensor, scanner, "scanner.exe /create-baseline /quiet"),
        _proc(EXPLORER, local + r"\Microsoft\Teams\current\Teams.exe",
              "Teams.exe --system-initiated"),
        _proc(EXPLORER, CMD, r"cmd.exe /c del /q " + local + r"\Temp\*.tmp"),
        _proc(CMD, SYS + "net.exe", "net.exe user l.ferreyra /domain"),
        _proc(sensor, scanner, r"scanner.exe /add-exclusion D:\backup"),
    ])


def escribir(nombre, rows):
    out = HERE / nombre / "events.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    head = (f"# Corpus benigno {nombre} — pista Sigma (spec B6 §5)\n"
            "#\n"
            "# 🔒 Lo lee el motor, no el orquestador. Contra esto se miden\n"
            "# los FALSOS POSITIVOS de los ejercicios SX-01..SX-15.\n"
            "#\n"
            f"# Generado por generate_benign.py (semilla {SEED}). "
            "No editar a mano.\n\n")
    # Como Sysmon (Event 13): la ruta del registro termina en el nombre del
    # valor, que es lo que miran las reglas de SigmaHQ.
    for row in rows:
        if row["type"] == "registry_set":
            reg = row["registry"]
            reg["key"] = reg["key"] + "\\" + reg["value"]
    body = yaml.safe_dump(rows, allow_unicode=True, sort_keys=False,
                          default_flow_style=False, width=100)
    out.write_text(head + body, encoding="utf-8", newline="\n")
    print(f"  {out.relative_to(HERE.parent)}: {len(rows)} eventos")


def main():
    r = random.Random(SEED)
    escribir("benign-oficina", eventos_oficina(r) + senuelos_oficina())
    escribir("benign-servidor", eventos_servidor(r) + senuelos_servidor())
    escribir("benign-ruido", eventos_ruido(r) + senuelos_ruido())


if __name__ == "__main__":
    main()
