"""
Dataset de prueba compartido: la cadena de SC-001 + ruido benigno.

Lo usan test_engine.py y demo.py. Los eventos conservan su clave de corrección
(`attck`, `chain_step`, `noise`) a propósito: es lo que permite verificar que
el motor la filtra (SPEC §4.2.3, riesgo #2b).
"""

EVENTS = [
    # --- cadena de ataque ---
    {
        "id": "evt-0041", "ts": "2026-03-14T09:22:17Z", "type": "process_creation",
        "host": "WS-FIN-07", "user": "ACME\\j.morales",
        "parent": {"image": "C:\\Program Files\\Microsoft Office\\root\\Office16\\WINWORD.EXE", "pid": 4120},
        "process": {"image": "C:\\Windows\\System32\\rundll32.exe", "pid": 7332,
                    "cmdline": "rundll32.exe C:\\Users\\j.morales\\AppData\\Local\\Temp\\inv_4471.dll,DllRegisterServer"},
        "integrity": "Medium",
        "attck": ["T1204.002", "T1218.011"], "chain_step": 2,
    },
    {
        "id": "evt-0045", "ts": "2026-03-14T09:22:19Z", "type": "file_create",
        "host": "WS-FIN-07", "user": "ACME\\j.morales",
        "process": {"image": "C:\\Windows\\System32\\rundll32.exe"},
        "file": {"path": "C:\\Users\\j.morales\\AppData\\Roaming\\svchost.dll"},
        "attck": ["T1105"], "chain_step": 3,
    },
    {
        "id": "evt-0048", "ts": "2026-03-14T09:23:02Z", "type": "registry_set",
        "host": "WS-FIN-07", "user": "ACME\\j.morales",
        "process": {"image": "C:\\Windows\\System32\\rundll32.exe"},
        "registry": {"key": "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run",
                     "value": "OfficeUpdater",
                     "data": "rundll32.exe C:\\Users\\j.morales\\AppData\\Roaming\\svchost.dll,Start"},
        "attck": ["T1547.001"], "chain_step": 4,
    },
    {
        "id": "evt-0050", "ts": "2026-03-14T09:23:40Z", "type": "dns_query",
        "host": "WS-FIN-07",
        "process": {"image": "C:\\Windows\\System32\\rundll32.exe"},
        "query": "cdn.inv-acme.net", "answer": "185.220.101.44", "record_type": "A",
        "attck": ["T1071.001"], "chain_step": 5,
    },
    # beaconing: cada 60s exactos — solo visible con bin()
    *[
        {
            "id": f"evt-01{i:02d}", "ts": f"2026-03-14T09:{24 + i}:05Z",
            "type": "network_connection", "host": "WS-FIN-07",
            "process": {"image": "C:\\Windows\\System32\\rundll32.exe", "pid": 7332},
            "dst": {"ip": "185.220.101.44", "port": 443, "hostname": "cdn.inv-acme.net"},
            "protocol": "tcp", "direction": "outbound", "bytes_sent": 1024 + i,
            "attck": ["T1071.001"], "chain_step": 6,
        }
        for i in range(8)
    ],
    # --- ruido benigno ---
    {
        "id": "evt-0901", "ts": "2026-03-14T07:00:11Z", "type": "process_creation",
        "host": "WS-FIN-12", "user": "ACME\\svc_inventory",
        "parent": {"image": "C:\\Program Files\\Microsoft Office\\root\\Office16\\EXCEL.EXE"},
        "process": {"image": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
                    "cmdline": "powershell.exe -File C:\\Scripts\\Get-InventoryReport.ps1"},
        "noise": True,
    },
    {
        "id": "evt-0902", "ts": "2026-03-14T08:15:00Z", "type": "process_creation",
        "host": "WS-HR-03", "user": "ACME\\m.gomez",
        "parent": {"image": "C:\\Program Files\\Microsoft Office\\root\\Office16\\WINWORD.EXE"},
        "process": {"image": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
                    "cmdline": "powershell.exe -File C:\\Templates\\MailMergeHelper.ps1"},
        "noise": True,
    },
    {
        "id": "evt-0903", "ts": "2026-03-14T09:30:00Z", "type": "dns_query",
        "host": "WS-FIN-12",
        "process": {"image": "C:\\Program Files\\Google\\Chrome\\chrome.exe"},
        "query": "www.google.com", "answer": "142.250.0.1", "record_type": "A",
        "noise": True,
    },
]
