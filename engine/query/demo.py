"""
Demo del motor: una investigación de ejemplo con datos de prueba (fixture
ficticia, ver fixtures.py — no es un escenario real del proyecto).

    python engine/query/demo.py          # KQL
    python engine/query/demo.py spl      # SPL
"""

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine import QueryEngine  # noqa: E402
from errors import QueryError  # noqa: E402
from fixtures import EVENTS  # noqa: E402

stack = sys.argv[1] if len(sys.argv) > 1 else "kql"
engine = QueryEngine(EVENTS, stack=stack)

QUERIES = {
    "kql": [
        ("Triage: ¿qué lanzó Word?",
         'DeviceProcessEvents\n| where InitiatingProcessFileName == "WINWORD.EXE"\n'
         "| project Timestamp, DeviceName, FileName, ProcessCommandLine"),
        ("¿A dónde se conectó rundll32?",
         'DeviceNetworkEvents\n| where InitiatingProcessFileName == "rundll32.exe"\n'
         "| where RemotePort == 443\n"
         "| summarize Conexiones = count(), Primera = min(Timestamp), "
         "Ultima = max(Timestamp) by RemoteIP, RemoteUrl"),
        ("¿Hay patrón de beaconing?",
         'DeviceNetworkEvents\n| where RemoteIP == "203.0.113.77"\n'
         "| where RemotePort == 443\n| summarize count() by bin(Timestamp, 1m)"),
        ("¿Dejó persistencia?",
         'DeviceRegistryEvents\n| where RegistryKey contains "CurrentVersion\\\\Run"\n'
         "| project Timestamp, DeviceName, RegistryValueName, RegistryValueData"),
    ],
    "spl": [
        ("Triage: ¿qué lanzó Word?",
         'index=endpoint sourcetype="Sysmon:ProcessCreate" ParentImage="*WINWORD.EXE"\n'
         "| table _time, host, Image, CommandLine"),
        ("¿A dónde se conectó rundll32?",
         'index=endpoint sourcetype="Sysmon:NetworkConnect" Image="*rundll32.exe"\n'
         "| stats count, min(_time), max(_time) by DestinationIp, DestinationHostname"),
        ("¿Hay patrón de beaconing?",
         'index=endpoint sourcetype="Sysmon:NetworkConnect" DestinationIp="203.0.113.77"\n'
         "| timechart span=1m count"),
        ("¿Dejó persistencia?",
         'index=endpoint sourcetype="Sysmon:RegistryEvent" TargetObject="*CurrentVersion*"\n'
         "| table _time, host, Details"),
    ],
}

print(f"\n{'=' * 72}")
print(f"  Investigación de un caso de ejemplo (fixture de prueba) — stack: {stack.upper()}")
print(f"{'=' * 72}")

for title, query in QUERIES[stack]:
    print(f"\n\n### {title}\n")
    for line in query.splitlines():
        print(f"    {line}")
    print()
    try:
        result = engine.run(query)
        print("    " + result.format_table().replace("\n", "\n    "))
    except QueryError as e:
        print("    " + str(e).replace("\n", "\n    "))

print(f"\n\n{'=' * 72}")
print("  Y así se ve un operador fuera de alcance (SPEC §9bis.4):")
print(f"{'=' * 72}\n")
try:
    engine.run("DeviceProcessEvents | mv-expand Algo"
               if stack == "kql"
               else 'index=endpoint sourcetype="Sysmon:ProcessCreate" | rex field=x "(.*)"')
except QueryError as e:
    print("    " + str(e).replace("\n", "\n    "))
print()
