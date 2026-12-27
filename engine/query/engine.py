"""
Fachada del motor de queries: la única entrada pública.

    from engine import QueryEngine
    engine = QueryEngine(events, stack="kql")
    result = engine.run('DeviceProcessEvents | where FileName == "rundll32.exe"')

SPEC §4.2.3 — el orquestador usa SOLO esta clase. Nunca lee `events.yaml`
directamente: le pasa la ruta al motor y recibe filas ya filtradas.
"""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "renderer"))

from errors import QueryError, QuerySyntaxError, SchemaError, UnsupportedError, bil  # noqa: E402,F401
from executor import execute  # noqa: E402
from kql_parser import parse_kql  # noqa: E402
from qast import Join  # noqa: E402
from render import load_mapping, load_schema, render_event  # noqa: E402
from spl_parser import parse_spl  # noqa: E402


class QueryResult:
    def __init__(self, rows, truncated=False, query_text="", stack="kql",
                 joined=False):
        self.joined = joined            # la query cruzó tablas con `join`
        self.rows = rows
        self.truncated = truncated
        self.query_text = query_text
        self.stack = stack

    @property
    def count(self):
        return len(self.rows)

    @property
    def columns(self):
        if not self.rows:
            return []
        cols = []
        for row in self.rows:
            for key in row:
                if key not in cols:
                    cols.append(key)
        return cols

    def format_table(self, max_rows=20, max_width=60):
        if not self.rows:
            return "Sin resultados (0 filas)."

        cols = self.columns
        shown = self.rows[:max_rows]

        def cell(value):
            text = "" if value is None else str(value)
            return text[: max_width - 1] + "…" if len(text) > max_width else text

        widths = {
            c: min(max_width, max(len(c), *(len(cell(r.get(c))) for r in shown)))
            for c in cols
        }

        head = " | ".join(c.ljust(widths[c]) for c in cols)
        rule = "-+-".join("-" * widths[c] for c in cols)
        body = [
            " | ".join(cell(r.get(c)).ljust(widths[c]) for c in cols) for r in shown
        ]

        out = [head, rule] + body
        if len(self.rows) > max_rows:
            out.append(f"... {len(self.rows) - max_rows} filas más")
        out.append("")
        out.append(f"{self.count} fila{'s' if self.count != 1 else ''}")
        if self.truncated:
            out.append("(resultado truncado por el límite del motor)")
        return "\n".join(out)

    def __repr__(self):
        return f"<QueryResult {self.count} filas>"


class QueryEngine:
    """
    Ejecuta KQL o SPL sobre un conjunto de eventos en formato neutral.

    Los eventos conservan su clave de corrección internamente; el motor la
    filtra de toda salida (SPEC §4.2.3, riesgo #2b).
    """

    MAX_ROWS = 1000

    def __init__(self, events, stack="kql", mapping_override=None, host_os=None,
                 schema_override=None):
        if stack not in ("kql", "spl"):
            raise ValueError(bil(f"Stack no soportado: {stack!r}. Usá 'kql' o 'spl'.",
                                 f"Unsupported stack: {stack!r}. Use 'kql' or 'spl'."))
        self.stack = stack
        self.events = events
        self.schema = schema_override if schema_override is not None else load_schema()
        self.mapping = mapping_override if mapping_override is not None else load_mapping(stack)
        self.host_os = host_os
        self._cache = {}
        self._source_index = self._build_source_index()

    @classmethod
    def from_files(cls, paths, stack="kql"):
        """Carga eventos desde YAML. El orquestador llama a esto sin leer el archivo."""
        events = []
        for path in [paths] if isinstance(paths, (str, Path)) else paths:
            p = Path(path)
            if not p.exists():
                continue
            with open(p, encoding="utf-8") as f:
                data = yaml.safe_load(f) or []
            events.extend(data if isinstance(data, list) else data.get("events", []))
        return cls(events, stack)

    def _build_source_index(self):
        """Cómo se llama cada tipo de evento en este stack."""
        index = {}
        for etype, spec in self.mapping["tables"].items():
            if self.stack == "kql":
                names = [spec["table"]]
            else:
                names = [spec["sourcetype"], spec["index"], spec["sourcetype"].lower()]
                # Variantes por OS (ej. sysmon:linux) también tienen que
                # poder consultarse por su propio nombre.
                names += list(spec.get("os_sourcetypes", {}).values())
                # Una tabla puede declarar "source" (ej. SecurityEvent:
                # source="XmlWinEventLog:Security") para que una búsqueda
                # que solo filtra por source=, sin sourcetype= ni index=
                # (como la macro real de Splunk ESCU), resuelva igual.
                if "source" in spec:
                    names.append(spec["source"])
            for name in names:
                index.setdefault(name.lower(), set()).add(etype)
        return index

    def available_sources(self):
        """
        Todas las fuentes del mapping GLOBAL, no solo las del dataset
        activo (ej. SC-001 no tiene datos cloud, pero las tablas cloud
        de SC-004 están igual en el mapping). Orden alfabético puro
        podía mostrar primero una fuente sin ninguna fila para este
        dataset en el dropdown de Log Management — deuda técnica
        pendiente de la revisión final de SC-004. Las fuentes CON datos
        van primero (alfabético dentro de cada grupo); el conjunto
        devuelto no cambia, solo el orden.
        """
        if self.stack == "kql":
            all_sources = {s["table"] for s in self.mapping["tables"].values()}
        else:
            all_sources = {s["sourcetype"] for s in self.mapping["tables"].values()}

        # "Tiene datos" tiene que pasar por el mismo camino que una query
        # real (`rows_for_source`), no reimplementar su filtro -- cruzar
        # solo contra `_source_index` (mapping puro) decía "con datos"
        # para un sourcetype Sysmon de Windows aunque `rows_for_source`
        # excluya sus filas por `host_os` (ej. SC-002/SPL: todo el
        # dataset es Linux, así que "Sysmon:ProcessCreate" aparecía antes
        # que "access_combined" pese a no devolver ninguna fila real).
        # Bug real encontrado por bug-hunter en la revisión final de
        # deuda técnica.
        def has_data(source):
            try:
                return bool(self.rows_for_source(source))
            except SchemaError:
                return False

        with_data = sorted(s for s in all_sources if has_data(s))
        without_data = sorted(s for s in all_sources if not has_data(s))
        return with_data + without_data

    def rows_for_source(self, source):
        key = str(source).lower()
        if key in self._cache:
            return self._cache[key]

        types = self._source_index.get(key)
        if not types:
            raise SchemaError(
                bil(f"Fuente desconocida: '{source}'\n"
                    f"   Disponibles: {', '.join(self.available_sources())}",
                    f"Unknown source: '{source}'\n"
                    f"   Available: {', '.join(self.available_sources())}")
            )

        rows = []
        for event in self.events:
            if event.get("type") not in types:
                continue
            spec = self.mapping["tables"][event["type"]]
            # host_os (opcional): en SPL, un sourcetype Sysmon (tiene
            # event_id) que no declara una variante Linux para este tipo
            # es Windows-only por convención real (Sysmon:* no existe
            # para Linux) — un host Linux no debe aparecer ahí. Un
            # sourcetype que NO es Sysmon (ej. access_combined, un log
            # de aplicación sin distinción de OS) nunca se filtra —
            # corregido tras el review final: filtraba access_combined
            # igual que un sourcetype Windows-only, sin serlo. KQL no se
            # filtra: MDE unifica tablas por OS (R-13). Sin host_os, nada
            # cambia (trampa #16: el campo nuevo es opt-in).
            if (self.host_os is not None and self.stack == "spl"
                    and self.host_os.get(event.get("host")) == "linux"
                    and "event_id" in spec
                    and spec.get("os_sourcetypes", {}).get("linux", "").lower() != key):
                continue
            _, rendered = render_event(event, self.stack, self.schema, self.mapping)
            # SHA256 en SPL para un host Linux: Sysmon for Linux real NO
            # reporta el hash, emite "-" (D-3, spec SC-002 §4). En KQL el
            # mismo host SÍ trae el hash real (MDE lo reporta) — no se
            # toca. Sin host_os, nada cambia (mismo opt-in que el filtro
            # de arriba, trampa #16).
            sha_column = spec["fields"].get("hashes.sha256")
            if (self.host_os is not None and self.stack == "spl"
                    and sha_column and sha_column in rendered
                    and self.host_os.get(event.get("host")) == "linux"):
                rendered[sha_column] = "-"
            # Tipos que comparten tabla y se distinguen por un filtro fijo
            # (ej. dns_query vive en DeviceNetworkEvents con ActionType)
            if "filter" in spec and self.stack == "kql" and len(types) > 1:
                rendered.setdefault("ActionType", spec["filter"].split('"')[1])
            # Mismo mecanismo, lado SPL: varios tipos comparten un
            # sourcetype (ej. sysmon:linux) y se distinguen por EventID.
            # event_id_column es opcional (default "EventID", el nombre
            # real de Sysmon); XmlWinEventLog:Security usa "EventCode"
            # (D-T5, el nombre real de Splunk ESCU) — hallado por el
            # reviewer final.
            if "event_id" in spec and self.stack == "spl" and len(types) > 1:
                rendered.setdefault(spec.get("event_id_column", "EventID"), spec["event_id"])
            # Mismo mecanismo, lado KQL (SC-003): varios tipos comparten
            # una tabla (ej. SecurityEvent, kerberos_service_ticket +
            # kerberos_tgt_request) y se distinguen por EventID.
            if "event_id" in spec and self.stack == "kql" and len(types) > 1:
                rendered.setdefault("EventID", spec["event_id"])
            rows.append((event.get("ts") or "", rendered))

        # Orden cronológico, nunca el de carga (trampa #17 de CLAUDE.md):
        # Lab.engine() concatena events.yaml (la cadena) antes de
        # noise.yaml, así que sin esto una query sin `sort`/`order by`
        # mostraría la cadena entera primero — la POSICIÓN delataría el
        # ataque, sin que ningún campo lo nombre. También importa para
        # MAX_ROWS: lo que sobrevive a un recorte tiene que ser lo más
        # antiguo, no "lo que se cargó primero".
        rows.sort(key=lambda pair: pair[0])
        rows = [rendered for _, rendered in rows]

        self._cache[key] = rows
        return rows

    def parse(self, query_text):
        return (parse_kql if self.stack == "kql" else parse_spl)(query_text)

    def run(self, query_text, limit=None):
        query = self.parse(query_text)
        rows, truncated = execute(
            query, self.rows_for_source, limit=limit or self.MAX_ROWS
        )
        return QueryResult(rows, truncated, query_text, self.stack,
                           joined=any(isinstance(s, Join) for s in query.stages))

    def run_ast(self, query, limit=None):
        """
        Como run(), pero el caller ya construyó el AST (ej. el
        point-and-click de Log Management) — se salta parse().
        """
        rows, truncated = execute(
            query, self.rows_for_source, limit=limit or self.MAX_ROWS
        )
        return QueryResult(rows, truncated, repr(query), self.stack)
