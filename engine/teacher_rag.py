"""
Retrieval del RAG del profesor de IA (docs/superpowers/plans/
2026-11-04-profesor-ia-chat-en-vivo-slice1.md, Task 1).

POR QUÉ ESTO NO CRUZA LA FRONTERA DE AISLAMIENTO
──────────────────────────────────────────────────
Este módulo solo lee `training/teacher-knowledge.yaml` -- contenido
público de conocimiento SOC, no el dataset de ningún caso. Nunca abre
`scenarios/*`, ni `answer-key.yaml`, ni `events.yaml`/`noise.yaml`.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_FILE = ROOT / "training" / "teacher-knowledge.yaml"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402


def load_knowledge() -> list[dict]:
    with open(KNOWLEDGE_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


# Conectores sin valor temático -- sin filtrarlos, preguntas sin ningún
# overlap real de contenido (ej. "cuál es la capital de Francia") igual
# matchean por "de"/"la"/"es" contra cualquier doc del corpus.
STOPWORDS = {
    "de", "la", "el", "los", "las", "un", "una", "unos", "unas", "y", "o",
    "a", "en", "es", "son", "que", "por", "para", "con", "sin", "al",
    "del", "se", "su", "sus", "lo", "le", "les", "mi", "tu", "cuál",
    "cual", "cómo", "como", "qué", "que", "cuándo", "cuando",
}


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower())) - STOPWORDS


def retrieve(question: str, knowledge: list[dict], top_k: int = 4) -> list[dict]:
    q_tokens = _tokens(question)
    scored = []
    for doc in knowledge:
        pool = doc["title"] + " " + " ".join(doc.get("tags", [])) + " " + doc["body"]
        score = len(q_tokens & _tokens(pool))
        if score > 0:
            scored.append((score, doc))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [doc for _score, doc in scored[:top_k]]
