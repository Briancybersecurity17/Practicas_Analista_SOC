"""
Newsletter: boletín interno de la organización ACME, filtrable por
categoría y texto libre (docs/superpowers/specs/
2026-10-14-comms-newsletter-design.md).

POR QUÉ ESTO NO CRUZA LA FRONTERA DE AISLAMIENTO
──────────────────────────────────────────────────
Mismo argumento que engine/threat_intel.py / engine/email_security.py:
news.yaml es contenido de organización, no el dataset de ningún caso.
No hay QueryEngine de por medio, no hay ANSWER_KEY_FIELDS que proteger.

POR QUÉ SIN public_view
─────────────────────────
A diferencia de email_security.py, acá no hay ningún campo que excluir:
el Newsletter es puramente ambiental, sin ninguna "respuesta correcta"
que ocultar (confirmado en el diseño). Todo el dict viaja tal cual.

POR QUÉ SIN CACHÉ
───────────────────
7 entradas, releídas en cada búsqueda -- mismo patrón que
threat_intel.load_iocs / email_security.load_inbox.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEWS_FILE = ROOT / "detection" / "newsletter" / "news.yaml"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402


def load_news():
    data = yaml.safe_load(NEWS_FILE.read_text(encoding="utf-8"))
    return data or []


def filter_news(news, category=None, q=None):
    result = news
    if category:
        result = [n for n in result if n["category"] == category]
    if q:
        needle = q.strip().lower()
        result = [n for n in result
                  if needle in n["title"].lower() or needle in n["body"].lower()]
    return result
