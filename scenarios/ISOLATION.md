# Frontera de aislamiento — SPEC §4.2

**Esto no es una convención de organización. Es una frontera de seguridad.**

Si se viola, el entrenamiento pierde su valor: quien te guía conocería la
respuesta y la filtraría por sesgo, sin siquiera decidirlo.

## Quién puede leer qué

| Archivo | Orquestador (Claude) | Motor (código) | Subagente evaluador |
|---|:---:|:---:|:---:|
| `scenario.yaml` | ✅ | ✅ | ✅ |
| `events.yaml` | ❌ | ✅ | ✅ |
| `noise.yaml` | ❌ | ✅ | ✅ |
| `answer-key.yaml` | ❌ | ❌ | ✅ |

## Reglas

1. **El orquestador nunca abre `events.yaml`, `noise.yaml` ni `answer-key.yaml`.**
   No por disciplina — porque leerlos lo contamina de forma irreversible
   para el resto de la sesión. Ver SPEC §4.2.2.

2. **El motor filtra los campos de clave de toda fila que devuelve:**
   `attck`, `noise`, `chain_step`. Implementado en
   `engine/renderer/render.py::strip_answer_key()`, con test en
   `test_render.py`. Una sola fuga anula el aislamiento entero (riesgo #2b).

3. **`answer-key.yaml` lo lee únicamente el subagente evaluador**, que se
   lanza al cerrar el caso y cuyo contexto muere con él.

4. **Si tenés que debatir una nota**, el debate pasa por ese subagente.
   El orquestador no tiene con qué defenderla ni con qué cedértela.

## Qué NO garantiza esto

El aislamiento es del *dataset*, no del conocimiento general de seguridad.
Si describís lo que encontraste y el patrón es Qakbot, el orquestador lo va
a reconocer. Eso es inevitable y además deseable: es lo que le permite
enseñar. La garantía es que **no tiene la clave**, no que sea ignorante.
