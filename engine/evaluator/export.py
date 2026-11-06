"""
"Exportar para evaluación" (SPEC §8.1, plan `docs/superpowers/plans/
2026-11-05-evaluador-l2-automatico.md`, Task 6).

QUÉ PROBLEMA RESUELVE
──────────────────────
El evaluador automático (`scoring.py`/`narrative.py`) y el evaluador manual
(`agents/evaluator.md`, un subagente de Claude Code) necesitan Claude Code
para correr. Este módulo arma un único documento de texto -- informe del
alumno + clave de corrección del caso + rúbrica L2 + instrucciones del
evaluador -- para que cualquiera lo pegue en el chat web GRATIS de
`claude.ai` (sin cuenta de API, sin Claude Code) y reciba una evaluación de
calidad Claude igual de completa.

FRONTERA DE AISLAMIENTO (SPEC §4.2)
────────────────────────────────────
Este módulo es puro ensamblado de strings -- nunca abre ningún archivo.
Quien SÍ lee `answer-key.yaml` del escenario activo es el endpoint HTTP que
llama a `build_export_bundle` (`console/server.py:api_report_export_evaluation`),
gateado por "evaluación ya finalizada" -- la misma excepción ya documentada
para `_score_current_report` (código de motor, no el orquestador leyendo con
sus propias herramientas). Acá el texto de la clave entra como parámetro
igual que cualquier otro: `build_export_bundle` no distingue su contenido
del resto, solo lo concatena en su sección.
"""

_HOWTO = (
    "## Cómo usar este documento\n\n"
    "1. Copiá este documento completo (o descargá el archivo y subilo).\n"
    "2. Abrí una conversación NUEVA en **claude.ai** -- alcanza con una "
    "cuenta gratis, no hace falta API ni Claude Code.\n"
    "3. Pegá el documento y pedile a Claude que evalúe el informe del "
    "alumno contra la clave de corrección y la rúbrica L2, siguiendo las "
    "instrucciones del evaluador que ya están incluidas abajo.\n\n"
    "Las cuatro piezas que necesita la evaluación ya están en este mismo "
    "texto -- no hace falta pegar ni subir ningún otro archivo.\n\n"
)


def build_export_bundle(scenario_meta, rubric_text, evaluator_instructions,
                         answer_key_text, report_text):
    """
    Arma el documento completo como un único string Markdown.

    `scenario_meta`: dict público del escenario (al menos `id`, `title` --
    el mismo shape que ya expone `/api/state`). Los otros 4 parámetros son
    texto crudo, tal cual están en disco.
    """
    sid = scenario_meta.get("id", "")
    title = scenario_meta.get("title", "")

    parts = [
        f"# Paquete de evaluación L2 -- {sid}: {title}\n\n",
        _HOWTO,
        "## Instrucciones del evaluador\n\n",
        evaluator_instructions.strip(), "\n\n",
        "## Rúbrica L2\n\n",
        rubric_text.strip(), "\n\n",
        "## Clave de corrección del caso\n\n",
        answer_key_text.strip(), "\n\n",
        "## Informe del alumno\n\n",
        report_text.strip(), "\n",
    ]
    return "".join(parts)
