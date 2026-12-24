"""
Capa opcional de IA en la entrevista técnica (spec
docs/superpowers/specs/2026-12-08-entrevista-ia-feedback-design.md,
opción B aprobada en revisión 2026-12-08).

REUSA, NO REESCRIBE
───────────────────
Mismo stack que el profesor: `teacher_rag.looks_like_meta_instruction`
como guard y `teacher_client.chat_with_fallback()` como transporte,
con el mismo presupuesto acotado del chat EN VIVO (retries=0,
timeout=15 — ver `teacher.LIVE_CHAT_*`): el server es single-threaded
y una llamada lenta bloquea TODO el simulador.

LA REGLA DE ESTA CAPA
─────────────────────
`feedback()` es OPCIONAL: si algo falla (sin key, proveedores caídos,
bug del cliente, meta-instrucción), devuelve `{"ok": False, ...}` y
el llamador sigue entregando el camino estático de siempre — la
respuesta modelo, los puntos y el auto-chequeo no dependen de esto
en ningún caso. Nunca levanta excepción, igual que
`teacher.answer_live()`.

Lo que NO entra al prompt: `interview.REVEAL_FIELDS` (strong_answer,
expected_points, tell, spec_ref). El coach juzga las palabras del
alumno contra la rúbrica; pasarle la respuesta modelo la convertiría
en una segunda respuesta para copiar.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from teacher_client import chat_with_fallback  # noqa: E402
import teacher_rag  # noqa: E402
import i18n_msg  # noqa: E402  (engine/: tr() de los mensajes, spec i18n Fase 3)
# Mismo presupuesto que el chat EN VIVO del profesor: el server es
# HTTPServer simple (sin threading) y el cuello de botella ya está
# documentado en teacher.py.
from teacher import (GENERIC_UNAVAILABLE, LIVE_CHAT_RETRIES,  # noqa: E402
                     LIVE_CHAT_TIMEOUT)

CHAT_RETRIES = LIVE_CHAT_RETRIES
CHAT_TIMEOUT = LIVE_CHAT_TIMEOUT

# Otra voz que la del chat del profesor: acá no se responde la
# pregunta de entrevista, se comenta CÓMO se comunicó — los 4
# criterios textuales de SPEC §14bis.3.
SYSTEM_PROMPT = (
    "Sos un entrevistador técnico de un equipo SOC. El candidato "
    "acaba de responder a una pregunta de entrevista y querés un "
    "comentario corto sobre CÓMO SE COMUNICÓ, no sobre si acertó: "
    "evaluá los criterios que te damos (estructura, huecos de "
    "información declarados, audibilidad para alguien que no vio la "
    "alerta, y honestidad sobre lo que no sabe). Respondé en 2-4 "
    "oraciones, en español, con tono de entrevistador: una observación "
    "concreta de lo que hizo bien o lo que le costó, y una sugerencia "
    "accionable. No inventes conocimiento técnico que la pregunta no "
    "pida, no repitas la respuesta del candidato y no des una respuesta "
    "modelo a la pregunta: tu comentario es sobre su comunicación."
)


def build_messages(question: str, answer: str, rubric: list) -> list:
    """System (coach) + user (pregunta, criterios, respuesta).

    Sólo recibe el TEXTO de la pregunta: los campos de la respuesta
    modelo no se pasan, no se filtran — no existen en esta interfaz.
    """
    criterios = "\n".join(
        f"- {r['asks']} (lo que está bien: {r.get('good', '').strip()})"
        for r in rubric)
    user = (f"Pregunta de la entrevista:\n{question}\n"
            f"\nCriterios del entrevistador:\n{criterios}\n"
            f"\nRespuesta del candidato:\n{answer}\n"
            "\nComentá su comunicación en 2-4 oraciones.")
    return [{"role": "system",
             "content": SYSTEM_PROMPT + i18n_msg.reply_language_note()},
            {"role": "user", "content": user}]


def feedback(q: dict, answer: str, rubric: list, credentials: dict,
             preference: dict | None = None, _call=None) -> dict:
    """Comentario del coach sobre la respuesta del alumno.

    Devuelve `{"ok": True, "text", "provider"}` o `{"ok": False,
    "error"}` con un error GENÉRICO — el detalle de qué proveedor
    falló nunca llega al alumno (misma regla que el chat del
    profesor, spec §11.2). Nunca levanta excepción.

    `preference` (sub-proyecto A, spec §8) es la preferencia del
    selector de Opciones para el área `interview`, ya sanitizada en el
    endpoint; `None` = camino actual.

    `_call` es inyectable para testear sin red (ver
    `engine/test_interview_ai.py`); default: `chat_with_fallback`.
    """
    answer = (answer or "").strip()
    if not answer:
        return {"ok": False,
                "error": i18n_msg.tr("srv.interview.answer.respuesta.esta.vacia")}
    # La respuesta es texto NO confiado que entra a un prompt (misma
    # trampa #15 que el chat del profesor): el guard corre ANTES de
    # armar mensajes y sin gastar cuota.
    if teacher_rag.looks_like_meta_instruction(answer):
        return {"ok": False, "error": teacher_rag.META_INSTRUCTION_REPLY}
    # Sin ninguna key configurada no hay red que probar: corta acá
    # con el mismo mensaje genérico de "no disponible".
    if not any(str(k or "").strip() for k in (credentials or {}).values()):
        return {"ok": False, "error": i18n_msg.tr("srv.teacher.unavailable")}

    messages = build_messages(q["question"], answer, rubric)
    call = _call or chat_with_fallback
    try:
        text, provider, _errors = call(credentials, messages,
                                       retries=CHAT_RETRIES,
                                       timeout=CHAT_TIMEOUT,
                                       preference=preference)
    except Exception:  # noqa: BLE001
        # Defensa en profundidad: el contrato de esta capa es
        # "nunca levanta excepción" — un bug nuevo en el cliente no
        # debe tumbar el server ni perder la respuesta ya guardada.
        return {"ok": False,
                "error": i18n_msg.tr("srv.teacher.unavailable")}
    if text is None:
        return {"ok": False,
                "error": i18n_msg.tr("srv.teacher.unavailable")}
    return {"ok": True, "text": text, "provider": provider}
