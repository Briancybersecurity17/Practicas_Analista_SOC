"""
Orquestación del profesor de IA (docs/superpowers/plans/
2026-11-04-profesor-ia-chat-en-vivo-slice1.md, Task 3): guard de
meta-instrucciones → RAG → `teacher_client.chat_with_fallback()`. Nunca
levanta excepción -- el llamador HTTP siempre recibe un dict con `ok`.

El spec original (§4) nombraba este módulo con una función `ask()`
como el cliente HTTP. Ese cliente ya existe como `engine/teacher_client.py`
(`chat()`/`chat_with_fallback()`, escrito en la ronda de verificación en
vivo de proveedores, antes de este plan). Este módulo es la capa de
orquestación por encima de ese cliente, no el cliente en sí.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from teacher_client import chat_with_fallback  # noqa: E402
import teacher_rag  # noqa: E402

GENERIC_UNAVAILABLE = "El profesor no está disponible ahora mismo."


def _log_suspicious(progress_dir: Path, question: str) -> None:
    log_path = progress_dir / "teacher-suspicious.json"
    if log_path.exists():
        entries = json.loads(log_path.read_text(encoding="utf-8"))
    else:
        entries = []
    entries.append({
        "ts": datetime.now(timezone.utc).isoformat(),
        "question": question[:500],
    })
    progress_dir.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(entries), encoding="utf-8")


def answer_live(question: str, credentials: dict,
                 progress_dir: Path | None = None) -> dict:
    question = question.strip()
    if not question:
        return {"ok": False, "error": "Escribí una pregunta antes de enviar."}

    if teacher_rag.looks_like_meta_instruction(question):
        if progress_dir is not None:
            _log_suspicious(progress_dir, question)
        return {"ok": False, "error": teacher_rag.META_INSTRUCTION_REPLY}

    context = teacher_rag.build_context(question)
    messages = teacher_rag.build_messages(question, context)
    text, provider, _errors = chat_with_fallback(credentials, messages)
    if text is None:
        return {"ok": False, "error": GENERIC_UNAVAILABLE}
    return {"ok": True, "answer": text, "provider": provider}
