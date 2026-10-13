"""
Email Security: bandeja de correos de organización, filtrable, con
triage simple de phishing (SPEC-v2.5-EDR.md §6).

POR QUÉ ESTO NO CRUZA LA FRONTERA DE AISLAMIENTO
──────────────────────────────────────────────────
Mismo argumento que engine/threat_intel.py: inbox.yaml es contenido de
organización, no el dataset de SC-001. No hay QueryEngine de por medio,
no hay ANSWER_KEY_FIELDS que proteger.

POR QUÉ 'phishing' NUNCA VIAJA AL FRONTEND
────────────────────────────────────────────
No es una clave de corrección formal (nadie evalúa el acierto del
analista en esta etapa) -- es documentación interna de quien curó el
contenido, análogo al `report` de cada IOC de threat_intel. Pero
mostrarla sería regalar la respuesta del único ejercicio real que esta
pieza ofrece hoy: mirar remitente/asunto/cuerpo/URL/adjunto y decidir.
public_view() la excluye explícitamente -- nunca por accidente de qué
claves tiene el dict.

POR QUÉ SIN CACHÉ
───────────────────
7 entradas, releídas en cada búsqueda -- mismo patrón que
threat_intel.load_iocs y training/track.py's load_exercises.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INBOX_FILE = ROOT / "detection" / "email-security" / "inbox.yaml"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402


def load_inbox():
    data = yaml.safe_load(INBOX_FILE.read_text(encoding="utf-8"))
    return data or []


def public_view(email):
    return {k: v for k, v in email.items() if k != "phishing"}


def filter_inbox(inbox, sender=None, recipient=None):
    result = inbox
    if sender:
        needle = sender.strip().lower()
        result = [e for e in result if needle in e["from"].lower()]
    if recipient:
        needle = recipient.strip().lower()
        result = [e for e in result if needle in e["to"].lower()]
    return result
