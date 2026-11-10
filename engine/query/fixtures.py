"""
Dataset de prueba: una cadena de ataque FICTICIA + ruido benigno.

Lo usan test_engine.py y demo.py. Los eventos conservan su clave de corrección
(`attck`, `chain_step`, `noise`) a propósito: es lo que permite verificar que
el motor la filtra (SPEC §4.2.3, riesgo #2b).

Todos los hosts, cuentas, dominio e IP de este archivo son ficticios y NO
corresponden a ningún escenario real del proyecto (dominio TLD `.test` —
RFC 2606 — e IP del bloque TEST-NET-3 203.0.113.0/24 — RFC 5737 — mismo
criterio que `engine/test-fixtures/adversario-toy.yaml`). Este archivo no
está sellado por SPEC §4.2 — cualquiera puede leerlo — así que nunca debe
copiar valores literales de la clave real de ningún escenario (hallazgo
propio, 2026-11-10: una versión anterior sí lo hacía — dominio e IP de C2
idénticos a los de SC-001, además de la fecha exacta del incidente).
"""

EVENTS = [
    # --- cadena de ataque (ficticia) ---
    {
        "id": "evt-0041", "ts": "2027-06-01T09:22:17Z", "type": "process_creation",
        "host": "TOY-HOST-A", "user": "TOYCORP\\a.reyes",
        "parent": {"image": "C:\\Program Files\\Microsoft Office\\root\\Office16\\WINWORD.EXE", "pid": 4120},
        "process": {"image": "C:\\Windows\\System32\\rundll32.exe", "pid": 7332,
                    "cmdline": "rundll32.exe C:\\Users\\a.reyes\\AppData\\Local\\Temp\\update_7733.dll,DllRegisterServer"},
        "integrity": "Medium",
        "attck": ["T1204.002", "T1218.011"], "chain_step": 2,
    },
    {
        "id": "evt-0045", "ts": "2027-06-01T09:22:19Z", "type": "file_create",
        "host": "TOY-HOST-A", "user": "TOYCORP\\a.reyes",
        "process": {"image": "C:\\Windows\\System32\\rundll32.exe"},
        "file": {"path": "C:\\Users\\a.reyes\\AppData\\Roaming\\toyhelper.dll"},
        "attck": ["T1105"], "chain_step": 3,
    },
    {
        "id": "evt-0048", "ts": "2027-06-01T09:23:02Z", "type": "registry_set",
        "host": "TOY-HOST-A", "user": "TOYCORP\\a.reyes",
        "process": {"image": "C:\\Windows\\System32\\rundll32.exe"},
        "registry": {"key": "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run",
                     "value": "ToyUpdater",
                     "data": "rundll32.exe C:\\Users\\a.reyes\\AppData\\Roaming\\toyhelper.dll,Start"},
        "attck": ["T1547.001"], "chain_step": 4,
    },
    {
        "id": "evt-0050", "ts": "2027-06-01T09:23:40Z", "type": "dns_query",
        "host": "TOY-HOST-A",
        "process": {"image": "C:\\Windows\\System32\\rundll32.exe"},
        "query": "cdn.toy-upd.test", "answer": "203.0.113.77", "record_type": "A",
        "attck": ["T1071.001"], "chain_step": 5,
    },
    # beaconing: cada 60s exactos — solo visible con bin()
    *[
        {
            "id": f"evt-01{i:02d}", "ts": f"2027-06-01T09:{24 + i}:05Z",
            "type": "network_connection", "host": "TOY-HOST-A",
            "process": {"image": "C:\\Windows\\System32\\rundll32.exe", "pid": 7332},
            "dst": {"ip": "203.0.113.77", "port": 443, "hostname": "cdn.toy-upd.test"},
            "protocol": "tcp", "direction": "outbound", "bytes_sent": 1024 + i,
            "attck": ["T1071.001"], "chain_step": 6,
        }
        for i in range(8)
    ],
    # --- ruido benigno ---
    {
        "id": "evt-0901", "ts": "2027-06-01T07:00:11Z", "type": "process_creation",
        "host": "TOY-HOST-B", "user": "TOYCORP\\svc_sync",
        "parent": {"image": "C:\\Program Files\\Microsoft Office\\root\\Office16\\EXCEL.EXE"},
        "process": {"image": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
                    "cmdline": "powershell.exe -File C:\\Scripts\\Get-InventoryReport.ps1"},
        "noise": True,
    },
    {
        "id": "evt-0902", "ts": "2027-06-01T08:15:00Z", "type": "process_creation",
        "host": "TOY-HOST-C", "user": "TOYCORP\\m.lopez",
        "parent": {"image": "C:\\Program Files\\Microsoft Office\\root\\Office16\\WINWORD.EXE"},
        "process": {"image": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
                    "cmdline": "powershell.exe -File C:\\Templates\\MailMergeHelper.ps1"},
        "noise": True,
    },
    {
        "id": "evt-0903", "ts": "2027-06-01T09:30:00Z", "type": "dns_query",
        "host": "TOY-HOST-B",
        "process": {"image": "C:\\Program Files\\Google\\Chrome\\chrome.exe"},
        "query": "www.google.com", "answer": "142.250.0.1", "record_type": "A",
        "noise": True,
    },
]
