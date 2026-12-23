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
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from teacher_client import chat_with_fallback  # noqa: E402
import teacher_rag  # noqa: E402
import i18n_msg  # noqa: E402  (engine/: tr() de los mensajes, spec i18n Fase 3)

GENERIC_UNAVAILABLE = "El profesor no está disponible ahora mismo."

# Presupuesto del chat EN VIVO (hallazgo de la revisión final del
# branch): `console/server.py` usa `HTTPServer` sin `ThreadingMixIn` --
# UNA llamada lenta a un proveedor bloquea TODO el simulador, no solo el
# chat (ninguna query, veredicto ni informe responde mientras tanto).
# Con los defaults de `chat_with_fallback` (retries=2, timeout=30), el
# peor caso son 3 proveedores x 3 intentos x 30s = varios minutos. Acá
# se prioriza pasar rápido al siguiente proveedor sobre reintentar el
# mismo (retries=0: si un proveedor da 429/503, mejor probar otro ya
# mismo que esperar un backoff) y un timeout más corto, acorde a una
# interacción conversacional. Pasar a `ThreadingHTTPServer` resolvería
# esto de raíz, pero exige evaluar escrituras concurrentes de
# `session-*.json` -- decisión de diseño, fuera de este slice.
LIVE_CHAT_RETRIES = 0
LIVE_CHAT_TIMEOUT = 15


# Hallazgo diferido de la revisión final del branch: sin cap, este log
# crecía sin límite; sin escritura atómica, un corte a mitad de escritura
# dejaba el JSON corrupto. Mismo patrón tmp+os.replace que
# `console/ai_credentials.py` (sin los permisos 0600 -- esto no es un
# secreto, es diagnóstico).
TEACHER_SUSPICIOUS_LOG_CAP = 200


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
    entries = entries[-TEACHER_SUSPICIOUS_LOG_CAP:]
    progress_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = log_path.with_name(log_path.name + ".tmp")
    tmp_path.write_text(json.dumps(entries), encoding="utf-8")
    os.replace(str(tmp_path), str(log_path))


def answer_live(question: str, credentials: dict,
                 progress_dir: Path | None = None,
                 history: list[dict] | None = None,
                 user_profile: dict | None = None,
                 seed: dict | None = None,
                 case_report: str | None = None,
                 preference: dict | None = None) -> dict:
    question = question.strip()
    if not question:
        return {"ok": False,
                "error": i18n_msg.tr("srv.teacher.ask.escribi.una.pregunta")}

    if teacher_rag.looks_like_meta_instruction(question):
        if progress_dir is not None:
            _log_suspicious(progress_dir, question)
        return {"ok": False, "error": teacher_rag.META_INSTRUCTION_REPLY}

    context = teacher_rag.build_context(question)
    messages = teacher_rag.build_messages(question, context, history=history,
                                           user_profile=user_profile,
                                           seed=seed,
                                           case_report=case_report)
    try:
        text, provider, _errors = chat_with_fallback(
            credentials, messages,
            retries=LIVE_CHAT_RETRIES, timeout=LIVE_CHAT_TIMEOUT,
            preference=preference)
    except Exception:  # noqa: BLE001
        # Defensa en profundidad (hallazgo de la revisión final del
        # branch): `chat_with_fallback`/`chat` ya no deberían levantar
        # excepción, pero el contrato de este módulo es "nunca", no
        # "casi nunca" -- un bug nuevo en el cliente HTTP no debe tumbar
        # el servidor ni mostrarle al alumno un detalle técnico.
        return {"ok": False,
                "error": i18n_msg.tr("srv.teacher.unavailable")}
    if text is None:
        return {"ok": False,
                "error": i18n_msg.tr("srv.teacher.unavailable")}
    return {"ok": True, "answer": text, "provider": provider}
