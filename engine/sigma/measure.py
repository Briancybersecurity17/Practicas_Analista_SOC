"""
Ejecución doble: medir una regla Sigma contra el ataque Y contra lo benigno.

SPEC §10.2 — acá está el valor del ciclo. Una regla probada solo contra el
ataque siempre parece perfecta. El corpus benigno es el que enseña.

    contra el dataset del escenario  →  True Positives
    contra el corpus benigno         →  False Positives
"""

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine" / "query"))

import yaml_load  # noqa: E402
from compiler import SigmaError, compile_rule, parse_rule, resolve_category  # noqa: E402
import i18n_msg  # noqa: E402  (compiler ya dejó engine/ en el path)
from engine import QueryEngine  # noqa: E402
from errors import SchemaError  # noqa: E402
from executor import execute  # noqa: E402

# Si la regla deja más FP que esto, no se despliega: nadie la mira al
# tercer día. El número sale de la realidad operativa, no es arbitrario.
DEPLOYABLE_FP_LIMIT = 5


class Measurement:
    def __init__(self, rule, tp_rows, fp_rows, chain_total):
        self.rule = rule
        self.tp_rows = tp_rows
        self.fp_rows = fp_rows
        self.chain_total = chain_total

    @property
    def tp(self):
        return len(self.tp_rows)

    @property
    def fp(self):
        return len(self.fp_rows)

    @property
    def deployable(self):
        return self.tp > 0 and self.fp <= DEPLOYABLE_FP_LIMIT

    @property
    def fp_source_kind(self):
        """'kerberos' o 'process' — qué forman las tuplas de fp_sources()

        (§10.4, lo que console.js necesita para rotular bien la tabla de
        FP — ver fp_sources() para el mismo criterio de fila).
        """
        if any("ServiceName" in row or "TargetUserName" in row
               for row in self.fp_rows):
            return "kerberos"
        return "process"

    def fp_sources(self, limit=5):
        """De dónde vienen los falsos positivos — lo que guía el hardening."""
        counter = Counter()
        for row in self.fp_rows:
            # Kerberos (SC-003, K-15): sin proceso/padre, el hardening se
            # guía por cuenta de servicio y quién pidió el ticket, no por
            # el bucket genérico "(?, )" reservado a filas de proceso.
            if "ServiceName" in row or "TargetUserName" in row:
                key = (
                    row.get("ServiceName") or row.get("TargetUserName") or "?",
                    row.get("IpAddress", ""),
                )
            else:
                key = (
                    row.get("InitiatingProcessFileName")
                    or row.get("ParentImage", "").split("\\")[-1]
                    or "?",
                    (row.get("ProcessCommandLine") or row.get("CommandLine")
                     or row.get("RegistryValueName") or row.get("RemoteUrl") or "")[:70],
                )
            counter[key] += 1
        return counter.most_common(limit)

    def report(self):
        lines = []
        status_tp = "✅" if self.tp > 0 else "❌"
        if self.fp == 0:
            status_fp = "✅"
        elif self.fp <= DEPLOYABLE_FP_LIMIT:
            status_fp = "⚠"
        else:
            status_fp = "❌"

        lines.append(f"  Dataset del escenario : {self.tp:>4} hits  →  "
                     f"{self.tp} TP  {status_tp}")
        lines.append(f"  Corpus benigno (7d)   : {self.fp:>4} hits  →  "
                     f"{self.fp} FP  {status_fp}")
        lines.append("")

        if self.tp == 0:
            lines.append("  ❌ NO DETECTA. Una regla con 0 TP es inútil por")
            lines.append("     perfecta que sea su tasa de falsos positivos.")
        elif self.fp > DEPLOYABLE_FP_LIMIT:
            lines.append(f"  ❌ INDESPLEGABLE con {self.fp} falsos positivos.")
            lines.append("     Nadie mira esta alerta al tercer día.")
        elif self.fp > 0:
            lines.append(f"  ⚠  Desplegable, pero {self.fp} FP generan ruido.")
        else:
            lines.append("  ✅ DESPLEGABLE.")

        if self.fp:
            lines.append("")
            lines.append("  Top fuentes de falsos positivos:")
            for (proc, cmd), count in self.fp_sources():
                lines.append(f"    {count:>4} × {proc:<16} {cmd}")

        return "\n".join(lines)


# Parseo memoizado por archivo. Los datasets son de solo lectura y no
# cambian en el transcurso de una corrida, pero `load_dataset()` se llamaba
# una vez por medición: tres archivos × 14.1s de `yaml.safe_load` por
# regla medida, contra 0.35s de QueryEngine+execute — el 97% del tiempo
# era releer lo mismo. El key lleva mtime_ns y size: si un generador
# reescribe el YAML, se vuelve a leer (lo prueba test_sigma.py).
_DATASET_CACHE = {}   # path resuelto -> ((mtime_ns, size), datos)


def load_dataset(path):
    """events.yaml parseado, cacheado mientras el archivo no cambie.

    Devuelve SIEMPRE una copia de la lista: el caller puede mutarla sin
    envenenar la caché (QueryEngine hoy solo lee `self.events`, pero ese
    no es el contrato que queremos exponer).
    """
    p = Path(path)
    st = p.stat()                      # si no existe, falla igual que antes
    key = (st.st_mtime_ns, st.st_size)
    resolved = str(p.resolve())
    entry = _DATASET_CACHE.get(resolved)
    if entry is None or entry[0] != key:
        # libyaml: el benigno de 1.6MB parsea 4.6x más rápido y da el
        # mismo árbol que yaml.safe_load (66/66 YAML del repo iguales).
        entry = (key, yaml_load.load_path(p) or [])
        _DATASET_CACHE[resolved] = entry
    return list(entry[1])


def measure(rule_text, stack, scenario_dir, benign_dir):
    """Compila la regla y la corre contra los dos datasets."""
    rule = parse_rule(rule_text)

    chain = load_dataset(Path(scenario_dir) / "events.yaml")
    noise = load_dataset(Path(scenario_dir) / "noise.yaml")
    benign = load_dataset(Path(benign_dir) / "events.yaml")

    # El dataset del escenario incluye su ruido: una regla tiene que
    # distinguir el ataque del ruido que lo rodea, no solo encontrarlo.
    attack_engine = QueryEngine(chain + noise, stack=stack)
    benign_engine = QueryEngine(benign, stack=stack)

    query = compile_rule(rule, stack, attack_engine.mapping)

    try:
        tp_rows, _ = execute(query, attack_engine.rows_for_source, limit=5000)
        fp_rows, _ = execute(query, benign_engine.rows_for_source, limit=5000)
    except SchemaError as e:
        # El motor nombra la columna del stack (SHA256); el alumno escribió
        # el campo de la regla (Hashes). Se le dicen los dos.
        fields = sorted({key.split("|")[0]
                         for name, block in rule["detection"].items()
                         if name != "condition" and isinstance(block, dict)
                         for key in block})
        raise SigmaError(i18n_msg.tr("srv.sigma.rule.field.nodata",
                                     fields=", ".join(fields), e=e))

    # Un hit sobre el ruido del propio escenario también es un FP
    chain_ids = {e["id"] for e in chain}
    chain_engine = QueryEngine(chain, stack=stack)
    chain_only, _ = execute(query, chain_engine.rows_for_source, limit=5000)

    true_positives = chain_only
    false_positives = fp_rows + [r for r in tp_rows if r not in chain_only]

    return Measurement(rule, true_positives, false_positives, len(chain))


def compile_to_query_text(rule_text, stack, mapping, host_os=None, events=None):
    """
    El KQL/SPL que la regla produce — se le muestra al alumno (§10.4).

    `host_os`/`events` (opcionales): para que el SPL mostrado use el
    sourcetype real de los datos del escenario activo (ver
    `compile_rule`/`_spl_sourcetype` en compiler.py) — sin esto, pegar la
    query en la consola real puede dar 0 filas para un escenario Linux.
    """
    rule = parse_rule(rule_text)
    query = compile_rule(rule, stack, mapping, host_os=host_os, events=events)
    where = query.stages[0].condition

    def esc(value):
        # Escapar backslashes ANTES que comillas: `"\Temp\"` se come la
        # comilla de cierre al re-lexear (lexer.py:73) y la query mostrada
        # no se puede pegar en la consola. Con `\\` el lexer colapsa a la
        # barra única que el dato tiene (lexer.py:71).
        return str(value).replace("\\", "\\\\").replace('"', '\\"')

    def render(cond, depth=0):
        from qast import BoolOp, Comparison, Not
        if isinstance(cond, BoolOp):
            parts = [render(o, depth + 1) for o in cond.operands]
            joined = f" {cond.op} ".join(parts)
            return f"({joined})" if depth else joined
        if isinstance(cond, Not):
            return f"not ({render(cond.operand, depth + 1)})"
        if isinstance(cond, Comparison) and cond.op == "glob":
            _regex, pattern, segs = cond.value
            if stack != "kql":
                return f'{cond.field}="{esc(pattern)}"'
            # Sin regex en la consola del lab: principio, tramos del medio y
            # final del patrón. Exacto con un solo tramo literal (lo común:
            # `C:\Windows\*`, `*-enc *`); con varios no exige el orden.
            first, *middle, last = segs
            conds = ([f'{cond.field} startswith "{esc(first)}"'] if first else []) \
                + [f'{cond.field} contains "{esc(s)}"' for s in middle if s] \
                + ([f'{cond.field} endswith "{esc(last)}"'] if last else [])
            if not conds:
                conds = [f'{cond.field} contains ""']
            joined = " and ".join(conds)
            return f"({joined})" if depth and len(conds) > 1 else joined
        if isinstance(cond, Comparison):
            value = esc(cond.value)
            if stack == "kql":
                if cond.op in ("contains", "startswith", "endswith"):
                    return f'{cond.field} {cond.op} "{value}"'
                return f'{cond.field} == "{value}"'
            if cond.op == "contains":
                return f'{cond.field}="*{value}*"'
            if cond.op == "startswith":
                return f'{cond.field}="{value}*"'
            if cond.op == "endswith":
                return f'{cond.field}="*{value}"'
            return f'{cond.field}="{value}"'
        return str(cond)

    if stack == "kql":
        return f"{query.source}\n| where {render(where)}"
    # Hallazgo 1 (revisión final del branch SC-004): indexar
    # rule["logsource"]["category"] directo daba KeyError sin manejar
    # para una regla product/service (sin 'category') — reusa la misma
    # resolución que ya usa compile_rule.
    category = resolve_category(rule)
    index = mapping["tables"][category].get("index", "endpoint")
    return f'index={index} sourcetype="{query.source}"\n| search {render(where)}'
