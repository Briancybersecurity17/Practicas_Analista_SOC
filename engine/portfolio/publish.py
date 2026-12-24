"""
Generador de artefactos publicables (SPEC §14bis.1).

    from publish import build_writeup, build_notebook

Principio de §14bis.1: **nada se construye aparte para el portfolio.** Lo que
ya producís entrenando se guarda, además, en formato publicable.

Y el principio de §14bis.1 que decide el diseño de este módulo:

    "Dos salidas por cada cierre de caso: la evaluación privada (tu
     progreso, tus huecos, tu brecha de auto-evaluación) y el artefacto
     público (tu trabajo, sin las notas)."

Por eso este módulo **no inventa contenido**. Transforma lo que el analista
ya escribió:

    informe-SC-001.md  ──▶  writeup publicable   (su assessment, sin notas)
    session-SC-001.json ──▶ notebook de hunting  (sus queries, en orden)

Lo que queda FUERA del artefacto público, a propósito:
  · el score de la evaluación        (es privado, y §14bis.2 explica por qué)
  · la brecha de auto-evaluación     (dato de aprendizaje, no de portfolio)
  · los comentarios de la plantilla  (son instrucciones, no su trabajo)
  · todo lo de answer-key.yaml       (nunca se lee acá)

FRONTERA DE AISLAMIENTO: este módulo no abre `answer-key.yaml` ni
`events.yaml`. Lee el informe del analista, su sesión, y el metadato público
del escenario.
"""

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]


# ── Limpieza de la plantilla ───────────────────────────────────────────

def strip_template_notes(text):
    """
    Saca los comentarios HTML de la plantilla y el bloque de instrucciones
    del encabezado.

    Son instrucciones para el analista, no su trabajo. Dejarlos en el
    artefacto público haría obvio que es un ejercicio con andamiaje — y lo
    que se publica es el razonamiento, no el molde.
    """
    # Comentarios <!-- ... --> incluso multilínea
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)

    # El H1 de la plantilla ("# Informe de incidente — SOC"). El writeup pone
    # su propio título con el nombre del caso; dejar los dos da un documento
    # con dos encabezados de nivel 1, que además rompe el índice en GitHub.
    text = re.sub(r"^#\s+[^\n#]*\n", "", text, count=1)

    # El blockquote de instrucciones del encabezado de la plantilla
    lines = text.splitlines()
    kept, in_quote = [], False
    for line in lines:
        if line.startswith(">"):
            in_quote = True
            continue
        if in_quote and not line.strip():
            in_quote = False
            continue
        in_quote = False
        kept.append(line)

    # Colapsar los huecos que dejó la limpieza
    out, blanks = [], 0
    for line in kept:
        if line.strip():
            blanks = 0
            out.append(line.rstrip())
        else:
            blanks += 1
            if blanks <= 1:
                out.append("")
    return "\n".join(out).strip() + "\n"


def parse_sections(text):
    """
    Informe → {título de sección: cuerpo}.

    Se usa para detectar secciones vacías: un writeup con "Gaps" en blanco
    no está listo para publicar, y es mejor decirlo que publicar un hueco.
    """
    sections, current, body = {}, None, []
    for line in text.splitlines():
        if line.startswith("## "):
            if current:
                sections[current] = "\n".join(body).strip()
            current = line[3:].strip()
            body = []
        elif current:
            body.append(line)
    if current:
        sections[current] = "\n".join(body).strip()
    return sections


def _row_cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_separator(line):
    return all(c and not c.strip(" -:") for c in _row_cells(line))


def _drop_empty_tables(text):
    """
    Borra las tablas que solo tienen encabezado y separador.

    Si la tabla tiene al menos una fila de datos con contenido, se deja
    entera: ahí el analista escribió algo.
    """
    lines = text.splitlines()
    out, i = [], 0
    while i < len(lines):
        if lines[i].strip().startswith("|"):
            start = i
            while i < len(lines) and lines[i].strip().startswith("|"):
                i += 1
            block = lines[start:i]
            data = [ln for ln in block[1:]
                    if not _is_separator(ln) and any(_row_cells(ln))]
            if data:
                out.extend(block)
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def is_filled(body):
    """
    ¿La sección tiene contenido real, o solo quedó el esqueleto?

    Funciona por eliminación: se borra todo lo que es andamiaje de la
    plantilla y se mira si queda algo. La primera versión de esto era
    demasiado permisiva y daba por completas cuatro secciones vacías —
    el encabezado de una tabla, un `---`, un `[Sí / No]` sin elegir y un
    `**IOCs** *(artefactos)*` le alcanzaban para parecer contenido.

    Importa que sea estricto: el costo de un falso "está completo" es
    publicar un writeup con un hueco, que es justo lo que §14bis.2 dice
    que un entrevistador va a mirar.
    """
    if not body:
        return False

    cleaned = body

    # Placeholders sin elegir. Dos formas en la plantilla: una lista de
    # opciones (`[Alta | Media]`, `[Sí / No]`) y una descripción del hueco
    # (`[host(s) principal(es)]`). Las dos significan "no completado".
    # El `(?!\()` deja vivos los links markdown `[texto](url)`, que sí son
    # contenido que el analista escribió.
    cleaned = re.sub(r"\[[^\]\n]{2,}\](?!\()", "", cleaned)
    # Checkboxes sin texto
    cleaned = re.sub(r"^\s*-\s*\[[ xX]\]\s*$", "", cleaned, flags=re.MULTILINE)
    # Las tablas se evalúan enteras: una tabla cuenta como contenido solo si
    # tiene al menos una fila de DATOS con algo escrito. El encabezado
    # `| Hora | Qué pasó |` viene de la plantilla, así que tenerlo no prueba
    # que el analista haya puesto nada.
    cleaned = _drop_empty_tables(cleaned)
    # Separadores horizontales y cercas de bloque de código vacías
    cleaned = re.sub(r"^\s*(-{3,}|\*{3,}|`{3,}\w*)\s*$", "", cleaned,
                     flags=re.MULTILINE)
    # Rótulos sin cuerpo: "**Hosts afectados:**", "**IOCs** *(caducan)*"
    cleaned = re.sub(r"^\s*\*\*[^*\n]+\*\*\s*(\*[^*\n]*\*)?\s*:?\s*$", "",
                     cleaned, flags=re.MULTILINE)
    # Etiquetas sueltas de bloque de código: "SEVERIDAD:" sin valor
    cleaned = re.sub(r"^\s*[A-ZÁÉÍÓÚÑ ]{3,}:\s*$", "", cleaned,
                     flags=re.MULTILINE)

    return len(cleaned.strip()) >= 15


# ── Writeup ────────────────────────────────────────────────────────────

def build_writeup(scenario_meta, report_text, session, profile="analista"):
    """
    Informe privado → writeup publicable.

    El encabezado declara las dos cosas que un lector externo necesita
    saber y que el informe no dice: que el entorno es ficticio y que la
    cadena de ataque es real, con las fuentes citadas. Sin eso, el writeup
    parece un incidente inventado o —peor— uno real filtrado.
    """
    sc = scenario_meta
    body = strip_template_notes(report_text)
    sections = parse_sections(body)

    queries = session.get("queries", [])
    ok_queries = [q for q in queries if not q.get("error")]
    stacks = sorted({q.get("stack", "kql") for q in queries})

    out = []
    out.append(f"# {sc['title']} — writeup de incidente")
    out.append("")
    out.append(f"**Analista:** {profile}  ")
    out.append(f"**Caso:** {sc['id']} · nivel {sc['level']}  ")
    out.append(f"**Fecha de cierre:** "
               f"{datetime.now(timezone.utc).strftime('%Y-%m-%d')}  ")
    out.append(f"**Stack:** {', '.join(s.upper() for s in stacks) or 'KQL'}  ")
    out.append(f"**Investigación:** {len(ok_queries)} consultas ejecutadas")
    out.append("")
    out.append("---")
    out.append("")

    # La procedencia es obligatoria: sin esto el writeup es ambiguo.
    out.append("## Sobre este caso")
    out.append("")
    out.append("Investigación realizada en un entorno de simulación. "
               "**La organización, los usuarios y los hosts son ficticios; "
               "la cadena de ataque es real**, modelada sobre informes "
               "públicos de incidentes:")
    out.append("")
    for src in sc.get("sources", []):
        out.append(f"- [{src['title']}]({src['url']}) — {src['publisher']}")
    out.append("")
    env = sc.get("environment", {})
    if env:
        out.append(f"Entorno simulado: {env.get('sector', 'corporativo')}, "
                   f"{env.get('endpoints', '?')} endpoints.")
        out.append("")
    out.append("---")
    out.append("")
    out.append(body)

    # Metodología: convierte el writeup en algo verificable.
    out.append("")
    out.append("---")
    out.append("")
    out.append("## Metodología")
    out.append("")
    out.append(f"Investigación sobre un SIEM con "
               f"{', '.join(sc.get('available_data', []))}.")
    out.append("")
    out.append(f"- Consultas ejecutadas: **{len(ok_queries)}**")
    if len(queries) != len(ok_queries):
        out.append(f"- Consultas con error de sintaxis corregidas: "
                   f"{len(queries) - len(ok_queries)}")
    # El notebook vive en hunting-notebooks/, el writeup en writeups/:
    # el link tiene que subir un nivel o queda roto en GitHub.
    out.append(f"- Las consultas completas están en el "
               f"[notebook de hunting]"
               f"(../hunting-notebooks/{sc['id']}-hunting.md) de este caso.")
    out.append("")

    return "\n".join(out), sections


def missing_sections(sections):
    """
    Secciones que un writeup publicable no debería tener vacías.

    "Gaps y siguientes pasos" está acá a propósito: es el 15% de la nota y
    lo que §14bis.2 señala como más valioso para un entrevistador. Un
    writeup sin gaps declarados no se publica.
    """
    required = [
        ("Resumen ejecutivo", "Executive summary"),
        ("Assessment técnico", "Technical assessment"),
        ("Alcance / impacto conocido", "Known scope / impact"),
        ("Timeline", "Timeline"),
        ("IOCs, IOAs y TTPs", "IOCs, IOAs and TTPs"),
        ("Gaps y siguientes pasos", "Gaps and next steps"),
    ]
    # Vale el encabezado de cualquiera de las dos plantillas; lo que falta se
    # nombra en el idioma en que está escrito el informe.
    english = any(en in sections for es, en in required if es != en)
    return [en if english else es for es, en in required
            if not is_filled(sections.get(es) or sections.get(en, ""))]


# ── Notebook de hunting ────────────────────────────────────────────────

def build_notebook(scenario_meta, session, profile="analista"):
    """
    Sesión de queries → notebook de hunting (§14bis.1, fila 3).

    El formato que pide el spec es "hipótesis → queries → hallazgos →
    conclusión". La sesión tiene las queries y sus conteos, pero **no** la
    hipótesis: eso no se puede inferir sin inventar. Así que el notebook
    agrupa por fuente de datos y deja el hueco de hipótesis marcado,
    porque un hueco honesto vale más que una hipótesis fabricada.
    """
    sc = scenario_meta
    queries = session.get("queries", [])

    out = []
    out.append(f"# {sc['id']} — notebook de hunting")
    out.append("")
    out.append(f"**Analista:** {profile}  ")
    out.append(f"**Caso:** {sc['title']}  ")
    out.append(f"**Consultas:** {len(queries)}")
    out.append("")
    out.append("Registro de la investigación en orden cronológico: cada "
               "consulta con las filas que devolvió. Los errores de sintaxis "
               "se dejan a propósito — muestran el proceso real, no una "
               "versión pulida.")
    out.append("")
    out.append("---")
    out.append("")

    if not queries:
        out.append("*Sin consultas registradas.*")
        out.append("")
        return "\n".join(out)

    for i, q in enumerate(queries, 1):
        stack = q.get("stack", "kql")
        out.append(f"### {i}. {q.get('ts', '')}")
        out.append("")
        out.append(f"```{'kusto' if stack == 'kql' else 'splunk-spl'}")
        out.append(q["query"].strip())
        out.append("```")
        out.append("")
        if q.get("error"):
            out.append(f"**Error de sintaxis:** {q['error']}")
        else:
            n = q.get("rows", 0)
            out.append(f"**Resultado:** {n} fila{'s' if n != 1 else ''}"
                       + ("  — *cero filas también descarta una hipótesis*"
                          if n == 0 else ""))
        out.append("")

    ok = [q for q in queries if not q.get("error")]
    hits = [q for q in ok if q.get("rows", 0) > 0]
    out.append("---")
    out.append("")
    out.append("## Resumen de la investigación")
    out.append("")
    out.append(f"- Consultas ejecutadas: {len(queries)}")
    out.append(f"- Con resultados: {len(hits)}")
    out.append(f"- Sin resultados (hipótesis descartadas): "
               f"{len(ok) - len(hits)}")
    out.append(f"- Con error de sintaxis: {len(queries) - len(ok)}")
    out.append("")

    return "\n".join(out)


# ── Reglas Sigma ───────────────────────────────────────────────────────

def build_rule_artifact(rule_text, measurement, scenario_meta,
                        profile="analista"):
    """
    Regla Sigma + su medición → artefacto publicable (§14bis.1, fila 1).

    Lo que distingue esto de "una regla en un repo": la **medición que la
    justifica**. Una regla sin TP/FP medidos es una opinión; con la medición
    es ingeniería de detección, y es exactamente lo que §14bis.2 dice que un
    entrevistador quiere ver.
    """
    sc = scenario_meta
    out = []
    out.append(f"# Regla de detección — {sc['id']}")
    out.append("")
    out.append(f"**Autor:** {profile}  ")
    out.append(f"**Fecha:** {datetime.now(timezone.utc).strftime('%Y-%m-%d')}")
    out.append("")
    out.append("## Medición")
    out.append("")
    out.append("| | |")
    out.append("|---|---:|")
    out.append(f"| Verdaderos positivos (dataset del ataque) | "
               f"{measurement.get('tp', '?')} |")
    out.append(f"| Falsos positivos (corpus benigno de 7 días) | "
               f"{measurement.get('fp', '?')} |")
    out.append(f"| Desplegable | "
               f"{'sí' if measurement.get('deployable') else 'no'} |")
    out.append("")
    out.append("La regla se mide con **ejecución doble**: contra el dataset "
               "del incidente para contar detecciones, y contra un corpus "
               "benigno independiente para contar falsos positivos. Una regla "
               "que detecta pero genera cientos de FP no es desplegable.")
    out.append("")
    out.append("## Regla")
    out.append("")
    out.append("```yaml")
    out.append(rule_text.strip())
    out.append("```")
    out.append("")
    return "\n".join(out)


# ── Escritura ──────────────────────────────────────────────────────────

def publish_case(scenario_meta, report_text, session, profile="brian",
                 out_dir=None):
    """
    Emite los dos artefactos del cierre y devuelve qué escribió y qué falta.

    Devuelve (paths, missing). Si `missing` no está vacío, los archivos se
    escriben igual pero con un aviso arriba: el analista decide si publica.
    Bloquear la escritura sería peor — perdería el trabajo hecho.
    """
    sc = scenario_meta
    base = out_dir or (ROOT / "portfolio" / profile)
    writeups = base / "writeups"
    notebooks = base / "hunting-notebooks"
    writeups.mkdir(parents=True, exist_ok=True)
    notebooks.mkdir(parents=True, exist_ok=True)

    writeup, sections = build_writeup(sc, report_text, session, profile)
    missing = missing_sections(sections)

    if missing:
        warning = (
            "> ⚠ **Borrador — no publicar todavía.** Estas secciones están "
            "vacías: " + ", ".join(missing) + ".\n>\n"
            "> Una sección vacía en un writeup público es peor que no "
            "publicarlo: sugiere que no la trabajaste.\n\n"
        )
        writeup = writeup.split("\n---\n", 1)
        writeup = writeup[0] + "\n---\n\n" + warning + writeup[1].lstrip("\n")

    w_path = writeups / f"{sc['id']}-writeup.md"
    n_path = notebooks / f"{sc['id']}-hunting.md"
    w_path.write_text(writeup, encoding="utf-8")
    n_path.write_text(build_notebook(sc, session, profile), encoding="utf-8")

    return [w_path, n_path], missing
