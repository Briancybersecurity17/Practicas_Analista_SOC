/* Consola SOC — SPEC §15
 *
 * Este archivo no sabe nada del dataset. Pide `/api/state` para pintarse y
 * manda cada query a `/api/query`; los eventos se quedan en el proceso de
 * Python (§15.3, último punto). Si algo de la clave estuviera acá, estaría
 * filtrado — y hay un test que lo verifica contra las respuestas HTTP.
 *
 * Sin framework a propósito: una sola página, cero build (riesgo #11).
 */

"use strict";

const S = {
  state: null,          // lo que devolvió /api/state
  stack: "kql",
  lastResult: null,
  assets: new Map(),    // valor → tipo, descubiertos en tus propios resultados
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
};

/* i18n (spec 2026-12-21): alias propio con fallback a la clave. Se llama
 * i18nC y no i18nT porque i18nT ya es el global de shell.js y dos `const`
 * en scripts clásicos chocan. */
const i18nC = (key, params) =>
  window.SOCi18n ? window.SOCi18n.t(key, params) : key;

async function api(path, payload) {
  // X-Lang: el servidor traduce sus mensajes (spec i18n Fase 3).
  const lang = window.SOCi18n ? window.SOCi18n.getLang() : "es";
  const headers = { "X-Lang": lang };
  if (payload !== undefined) headers["Content-Type"] = "application/json";
  const opts = payload === undefined
    ? { headers }
    : { method: "POST",
        headers, body: JSON.stringify(payload) };
  try {
    const res = await fetch(path, opts);
    return await res.json();
  } catch (e) {
    return { ok: false,
             error: i18nC("console.api.error", { msg: e.message }) };
  }
}

let toastTimer = null;
function toast(msg, isError) {
  const prev = $(".toast");
  if (prev) prev.remove();
  clearTimeout(toastTimer);
  const t = el("div", "toast" + (isError ? " err" : ""), msg);
  t.setAttribute("role", "status");
  document.body.appendChild(t);
  toastTimer = setTimeout(() => t.remove(), 4200);
}

/* ── Barra superior ──────────────────────────────────────────────────── */

function renderChips() {
  const L = S.state.lab;
  const chips = [
    [i18nC("console.chip.k.lab"), L.profile],
    [i18nC("console.chip.k.stack"), L.stack.toUpperCase()],
    [i18nC("console.chip.k.mode"), L.mode],
    [i18nC("console.chip.k.level"), L.level],
  ];
  const box = $("#lab-chips");
  box.textContent = "";

  for (const [k, v] of chips) {
    const c = el("span", "chip");
    c.append(document.createTextNode(k + " "), el("b", null, v));
    box.appendChild(c);
  }

  // El andamiaje es visible siempre (§15.3, primer punto).
  const sc = el("span", "chip scaffold");
  sc.append(el("b", null, `${L.tool_track}/${L.scaffold}`));
  sc.title = `${L.scaffold}: ${L.scaffold_help}\n(${L.scaffold_origin})`;
  box.appendChild(sc);

  $("#stack-chip").textContent = L.stack.toUpperCase();
  $("#scaffold-help").textContent = `${L.scaffold} · ${L.scaffold_help}`;
}

/* ── Cola de alertas ─────────────────────────────────────────────────── */

function renderQueue() {
  const a = S.state.alert;

  // SC-001 trae una sola alerta. Los contadores reflejan eso con honestidad:
  // inventar "Crit 3 / Alta 7" sería decorar con datos falsos.
  const counts = $("#sev-counts");
  counts.textContent = "";
  const row = el("span");
  row.append(el("span", "dot " + a.severity.toLowerCase()),
             document.createTextNode(` ${a.severity} 1`));
  counts.appendChild(row);

  const q = $("#queue");
  q.textContent = "";
  const card = el("button", `alert-card sev-${a.severity}`);
  card.setAttribute("aria-current", "true");
  card.appendChild(el("div", "alert-id", `${a.id} · ${a.severity}`));
  card.appendChild(el("div", "alert-title", a.title));
  const ind = a.initial_indicators || {};
  card.appendChild(el("div", "alert-meta",
    [ind.host, ind.user, a.source].filter(Boolean).join(" · ")));
  card.addEventListener("click", () => showTab("brief"));
  q.appendChild(card);

  // Los indicadores de la alerta son los primeros activos conocidos.
  if (ind.host) S.assets.set(ind.host, "console.asset.t.host");
  if (ind.user) S.assets.set(ind.user, "console.asset.t.cuenta");
  if (ind.process) S.assets.set(ind.process, "console.asset.t.proceso");
  renderAssets();
}

function renderAssets() {
  const box = $("#assets");
  box.textContent = "";
  if (!S.assets.size) {
    box.appendChild(el("p", "queue-note", i18nC("console.assets.empty")));
    return;
  }
  for (const [value, kind] of S.assets) {
    const b = el("button", "asset");
    b.appendChild(el("span", "warn", "▸"));
    b.appendChild(document.createTextNode(value));
    b.appendChild(el("span", "asset-kind", i18nC(kind)));
    b.title = i18nC("console.asset.pivot", { v: value });
    b.addEventListener("click", () => pivot(null, value));
    box.appendChild(b);
  }
}

/* ── Pestaña Caso ────────────────────────────────────────────────────── */

function renderBrief() {
  const sc = S.state.scenario, a = S.state.alert;

  const d = $("#alert-detail");
  d.textContent = "";
  d.appendChild(el("div", "alert-id", `${a.id} · ${a.severity} · ${a.ts}`));
  d.appendChild(el("div", "alert-title", a.title));
  d.appendChild(el("div", "alert-meta",
                   i18nC("console.brief.src", { v: a.source })));
  const desc = el("div", "prose");
  desc.style.marginTop = "9px";
  desc.style.whiteSpace = "pre-wrap";
  desc.textContent = (a.description || "").trim();
  d.appendChild(desc);

  const e = S.state.scenario.environment;
  const ed = $("#env-detail");
  ed.textContent = "";
  const head = el("p");
  head.append(el("b", null, e.org),
              document.createTextNode(
                " " + i18nC("console.brief.env.line",
                            { sector: e.sector, n: e.endpoints })));
  ed.appendChild(head);
  const p = el("p");
  p.style.whiteSpace = "pre-wrap";
  p.textContent = (e.description || "").trim();
  ed.appendChild(p);
  ed.appendChild(el("p", null,
    i18nC("console.brief.window",
          { start: sc.time_range.start, end: sc.time_range.end })));

  const ob = $("#objectives");
  ob.textContent = "";
  const ul = el("ul");
  for (const o of sc.objectives) ul.appendChild(el("li", null, o));
  ob.appendChild(ul);
  ob.appendChild(el("p", null,
    i18nC("console.brief.level",
          { level: sc.level, min: sc.estimated_minutes })));

  const s = $("#sources");
  s.textContent = "";
  for (const src of sc.sources) {
    const line = el("div");
    const link = el("a", null, src.title);
    link.href = src.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    line.appendChild(link);
    line.appendChild(document.createTextNode(` — ${src.publisher}`));
    s.appendChild(line);
  }
  const note = el("p", "prose",
    i18nC("console.brief.src.note1") + " " + i18nC("console.brief.src.note2"));
  s.appendChild(note);

  const av = $("#sources-avail");
  av.textContent = "";
  for (const src of S.state.sources_list) {
    av.appendChild(el("div", null, src));
  }
}

/* ── Ticket ──────────────────────────────────────────────────────────────
 * Ciclo de vida: new → in_progress (al tomarla) → closed (con veredicto).
 * El servidor NUNCA juzga si el veredicto es correcto — solo lo registra.
 * Eso lo evalúa el subagente evaluador, que es el único que lee la clave.
 * ──────────────────────────────────────────────────────────────────── */

const STATUS_LABEL = {
  new: "console.status.new",
  in_progress: "console.status.investigating",
  closed: "console.status.closed",
};

function renderTicket() {
  const t = S.state.ticket;
  $("#ticket-status").textContent =
    STATUS_LABEL[t.status] ? i18nC(STATUS_LABEL[t.status]) : t.status;

  $("#ticket-new").hidden = t.status !== "new";
  $("#ticket-progress").hidden = t.status !== "in_progress";
  $("#ticket-closed").hidden = t.status !== "closed";

  if (t.status === "closed") {
    const label = t.verdict === "TP" ? i18nC("console.ticket.label.tp") : i18nC("console.ticket.label.fp");
    $("#ticket-closed-summary").textContent =
      i18nC("console.ticket.closed", { label, reason: t.verdict_reason });
  }

  renderReportLock();
}

function renderReportLock() {
  const unlocked = S.state.ticket.status === "closed" && S.state.ticket.verdict === "TP";
  $("#report-locked-block").hidden = unlocked;
  $("#report-unlocked-block").hidden = !unlocked;
  $("#report-unlocked-block-2").hidden = !unlocked;
  $("#report-unlocked-block-3").hidden = !unlocked;

  if (!unlocked) {
    const t = S.state.ticket;
    $("#report-locked-msg").textContent =
      t.status === "closed" && t.verdict === "FP"
        ? i18nC("console.report.lock.fp")
        : i18nC("console.report.lock.pending");
    // Si se reabre el ticket, la evaluación mostrada queda vieja -- se
    // oculta para no mostrar una nota de un informe que puede cambiar;
    // re-finalizar la recalcula de nuevo cuando corresponda. El botón de
    // export vuelve a deshabilitarse por el mismo motivo: exportar un
    // bundle de una evaluación vieja sería engañoso.
    $("#eval-result").hidden = true;
    $("#btn-report-export").disabled = true;
  }
}

async function takeTicket() {
  const r = await api("/api/alert/take", {});
  if (!r.ok) { toast(r.error, true); return; }
  S.state.ticket = r.ticket;
  renderTicket();
  toast(i18nC("console.toast.take"));
}

async function submitVerdict() {
  const chosen = document.querySelector('input[name="verdict"]:checked');
  if (!chosen) { toast(i18nC("console.toast.verdict.first"), true); return; }

  const r = await api("/api/alert/verdict", {
    verdict: chosen.value,
    reason: $("#verdict-reason").value,
  });
  if (!r.ok) { $("#verdict-meta").textContent = r.error; toast(r.error, true); return; }

  S.state.ticket = r.ticket;
  renderTicket();
  toast(r.ticket.verdict === "TP"
    ? i18nC("console.toast.verdict.ok")
    : i18nC("console.toast.verdict.fp"));
}

/* ── Queries ─────────────────────────────────────────────────────────── */

async function runQuery() {
  const text = $("#query").value.trim();
  if (!text) { toast(i18nC("console.run.empty"), true); return; }

  const btn = $("#btn-run");
  btn.disabled = true;
  btn.textContent = i18nC("console.run.running");
  $("#result-meta").textContent = "";

  const t0 = performance.now();
  const r = await api("/api/query", { query: text, stack: S.stack });
  const ms = Math.round(performance.now() - t0);

  btn.disabled = false;
  btn.textContent = i18nC("console.run");

  const box = $("#results");
  box.textContent = "";

  if (!r.ok) {
    // El error del motor trae su HINT: es material didáctico, se muestra entero.
    const wrap = el("div");
    wrap.style.padding = "11px";
    wrap.appendChild(el("div", "qerror", r.error));

    // Puente escenario → herramienta (§9.4). Solo aparece cuando el error
    // revela un operador que falta, no ante cualquier typo.
    if (r.bridge) renderBridge(wrap, r.bridge);

    box.appendChild(wrap);
    S.metaError = true;
    renderResultMeta();
    await refreshSession();
    return;
  }

  S.lastResult = r;
  S.lastMs = ms;
  S.metaError = false;
  renderTable(r);
  harvestAssets(r);
  renderResultMeta();
  await refreshSession();
}

/* Meta bajo la tabla (filas · ms · mostrando). Vive en su propia
 * función para que repaint() la vuelva a pintar al cambiar el idioma:
 * el texto sale de JS y applyI18n no lo alcanza (Fase 2). */
function renderResultMeta() {
  // Todo lo que viene del motor se escribe con textContent /
  // createTextNode: las cmdlines del dataset contienen comillas y
  // barras, y nada de eso debe poder interpretarse como HTML.
  const meta = $("#result-meta");
  meta.textContent = "";
  if (S.metaError) { meta.textContent = i18nC("console.results.qerror"); return; }
  const r = S.lastResult;
  if (!r) return;
  meta.append(el("b", null, String(r.count)),
              document.createTextNode(
                " " + i18nC(r.count === 1
                  ? "console.results.meta.rows.one"
                  : "console.results.meta.rows.many", { n: r.count }) +
                " " + i18nC("console.results.meta.ms", { ms: S.lastMs || 0 }) +
                (r.shown < r.count
                  ? " " + i18nC("console.results.meta.shown", { n: r.shown })
                  : "")));
}

/* El Instructor es ciego (§4.2.4): lo que llega acá habla del dataset de
 * juguete, nunca del escenario activo. */
const BRIDGE_LABELS = {
  _orientacion: "console.bridge.orientacion",
  _orden_pipeline: "console.bridge.orden",
  _sin_ejercicio: "console.bridge.sinejercicio",
};

function renderBridge(parent, bridge) {
  const box = el("div", "bridge");
  const op = BRIDGE_LABELS[bridge.operator]
    ? i18nC(BRIDGE_LABELS[bridge.operator]) : bridge.operator;

  const head = el("div", "bridge-h");
  head.append(document.createTextNode(
    bridge.kind === "capacidad"
      ? i18nC("console.bridge.missing") + " "
      : i18nC("console.bridge.writeerr") + " "));
  head.appendChild(el("b", null, op));
  box.appendChild(head);

  box.appendChild(el("p", "bridge-why", bridge.why));

  for (const ex of bridge.exercises) {
    const card = el("div", "bridge-ex");
    const t = el("div", "bridge-ex-h");
    t.append(el("b", null, ex.id), document.createTextNode(` · ${ex.track}`));
    card.appendChild(t);
    card.appendChild(el("div", "bridge-task", ex.task));
    if (ex.teaches) {
      const d = el("details");
      d.appendChild(el("summary", null, i18nC("console.bridge.teaches")));
      const p = el("div", "bridge-teaches", ex.teaches);
      d.appendChild(p);
      card.appendChild(d);
    }
    card.appendChild(el("code", "bridge-cmd",
      `python training/practice.py ${ex.id}`));
    box.appendChild(card);
  }

  const note = el("p", "bridge-note", i18nC("console.bridge.note"));
  box.appendChild(note);
  parent.appendChild(box);
}

function renderTable(r) {
  const box = $("#results");
  box.textContent = "";

  if (!r.count) {
    const p = el("p", "empty");
    p.append(document.createTextNode(i18nC("console.results.none")));
    p.appendChild(el("br"));
    p.append(document.createTextNode(i18nC("console.results.zero")));
    box.appendChild(p);
    return;
  }

  const wrap = el("div", "table-wrap");
  // Clase propia: sin selector, esta tabla hereda el td GLOBAL de los
  // temas (max-width: 460px + overflow-wrap: anywhere) y se partía el
  // timestamp en 10 de 10 filas. Ver .res-table en shell.css.
  const table = el("table", "res-table");

  const thead = el("thead");
  const htr = el("tr");
  for (const c of r.columns) htr.appendChild(el("th", null, c));
  thead.appendChild(htr);
  table.appendChild(thead);

  const tbody = el("tbody");
  for (const row of r.rows) {
    const tr = el("tr");
    for (const c of r.columns) {
      const v = row[c];
      const td = el("td", null, v === null || v === undefined ? "" : String(v));
      // Pivoteo por clic (§15.3): solo tiene sentido en valores cortos.
      // Una cmdline de 200 caracteres no es un valor por el que filtrar.
      if (v !== null && v !== undefined && String(v).length <= 64) {
        td.className = "pivotable";
        td.title = i18nC("console.pivot.cell", { c, v });
        td.tabIndex = 0;
        td.addEventListener("click", () => pivot(c, v));
        td.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pivot(c, v); }
        });
      }
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  wrap.appendChild(table);
  box.appendChild(wrap);
}

/* Columnas que nombran activos: lo que aparezca ahí entra al panel lateral. */
const ASSET_COLUMNS = {
  DeviceName: "console.asset.t.host", host: "console.asset.t.host",
  Computer: "console.asset.t.host",
  AccountName: "console.asset.t.cuenta", User: "console.asset.t.cuenta",
  RemoteUrl: "console.asset.t.dominio", QueryName: "console.asset.t.dominio",
  query: "console.asset.t.dominio",
  RemoteIP: "console.asset.t.ip", DestinationIp: "console.asset.t.ip",
};

function harvestAssets(r) {
  let added = 0;
  for (const row of r.rows) {
    for (const [col, kind] of Object.entries(ASSET_COLUMNS)) {
      const v = row[col];
      if (v && String(v).length <= 64 && !S.assets.has(String(v))) {
        S.assets.set(String(v), kind);
        added++;
      }
    }
  }
  if (added) renderAssets();
}

/* ── Pivoteo ─────────────────────────────────────────────────────────── */

/*
 * El pivoteo tiene que producir una query VÁLIDA del stack elegido.
 *
 * v2.0 — esto estaba mal y trabó al usuario ocho clics seguidos. La versión
 * anterior, cuando no conocía la columna, insertaba `| where ____ == "x"`
 * con el comentario "se deja el hueco para que el analista elija, enseña
 * más que adivinar". No enseñaba nada: acumulaba líneas inválidas que el
 * motor rechazaba sin explicar de dónde salían. Ocho clics = ocho líneas
 * rotas.
 *
 * Ahora: si no sabemos la columna, se PREGUNTA cuál (con las que de verdad
 * están en el resultado). Nunca se inserta un hueco.
 */
function pivotClause(column, value) {
  const v = String(value).replace(/\\/g, "\\\\").replace(/"/g, '\\"');
  return S.stack === "kql"
    ? `| where ${column} == "${v}"`
    : `| search ${column}="${v}"`;
}

/* Las columnas que el último resultado realmente trajo. Si el analista hizo
 * `project` y la columna quedó afuera, filtrar por ella falla — así que el
 * pivoteo lo avisa ANTES de insertar nada. */
function columnsInPlay() {
  return (S.lastResult && S.lastResult.columns) || [];
}

function insertPivot(column, value) {
  const ta = $("#query");
  const current = ta.value.trim();

  if (!current) {
    toast(i18nC("console.pivot.needbase"),
          true);
    return;
  }

  // El pipeline corre de arriba hacia abajo: una cláusula al final solo ve
  // las columnas que quedaron. Si la columna no está, avisamos y ofrecemos
  // la salida en vez de insertar algo que va a fallar.
  const cols = columnsInPlay();
  if (cols.length && !cols.includes(column)) {
    toast(i18nC("console.pivot.nocol", { col: column }), true);
    return;
  }

  ta.value = current + "\n" + pivotClause(column, value);
  ta.focus();
  ta.setSelectionRange(ta.value.length, ta.value.length);
  toast(i18nC("console.pivot.done", { col: column, val: value }));
}

/* Pivoteo sin columna conocida (panel de activos): se elige de una lista,
 * nunca se inserta un hueco. */
function askColumnThenPivot(value) {
  const cols = columnsInPlay();
  if (!cols.length) {
    toast(i18nC("console.pivot.needcols"), true);
    return;
  }

  const existing = $("#pivot-picker");
  if (existing) existing.remove();

  const box = el("div", "pivot-picker");
  box.id = "pivot-picker";
  box.appendChild(el("div", "pivot-picker-h",
                     i18nC("console.pivot.by", { v: value })));
  box.appendChild(el("p", "pivot-picker-sub", i18nC("console.pivot.where")));

  const list = el("div", "pivot-picker-list");
  for (const c of cols) {
    const b = el("button", "small", c);
    b.addEventListener("click", () => {
      box.remove();
      insertPivot(c, value);
    });
    list.appendChild(b);
  }
  box.appendChild(list);

  const cancel = el("button", "small ghost", i18nC("console.cancel"));
  cancel.addEventListener("click", () => box.remove());
  box.appendChild(cancel);

  document.body.appendChild(box);
  const first = box.querySelector("button");
  if (first) first.focus();

  box.addEventListener("keydown", (e) => {
    if (e.key === "Escape") box.remove();
  });
}

function pivot(column, value) {
  if (column) insertPivot(column, value);
  else askColumnThenPivot(value);
}

/* ── Timeline ────────────────────────────────────────────────────────── */

function renderTimeline(items) {
  const box = $("#timeline");
  box.textContent = "";
  $("#tl-count").textContent = items.length
    ? i18nC(items.length === 1
        ? "console.tl.count.one" : "console.tl.count.many",
        { n: items.length }) : "";

  if (!items.length) {
    box.appendChild(el("p", "empty", i18nC("console.tl.empty")));
    return;
  }

  items.forEach((it, i) => {
    const row = el("div", "tl-item");
    row.appendChild(el("div", "tl-when", it.when || i18nC("console.tl.nohour")));
    const body = el("div", "tl-body");
    body.appendChild(el("div", "tl-fact", it.fact));
    if (it.evidence) body.appendChild(el("div", "tl-ev", it.evidence));
    row.appendChild(body);
    row.appendChild(el("span",
                       i18nC("console.tl.basis") + " " + it.basis, it.basis));
    const del = el("button", "small ghost", "✕");
    del.title = i18nC("console.tl.remove");
    del.addEventListener("click", async () => {
      const r = await api("/api/timeline/remove", { index: i });
      if (r.ok) renderTimeline(r.timeline);
      else toast(r.error, true);
    });
    row.appendChild(del);
    box.appendChild(row);
  });
}

/* ── Historial ───────────────────────────────────────────────────────── */

function renderHistory(queries) {
  const box = $("#history");
  box.textContent = "";
  const errors = queries.filter((q) => q.error).length;
  $("#hist-meta").textContent = queries.length
    ? i18nC("console.hist.meta", { q: queries.length, err: errors }) : "";

  if (!queries.length) {
    box.appendChild(el("p", "empty", i18nC("console.hist.empty")));
    return;
  }

  queries.slice().reverse().forEach((q, idx) => {
    const n = queries.length - idx;
    const row = el("div", "hist-row");
    row.appendChild(el("span", "hist-n", String(n)));
    row.appendChild(el("span", "hist-rows" + (q.error ? " err" : ""),
      q.error ? "error" : i18nC("console.hist.rows", { n: q.rows })));

    // Una entrada de Log Management (point-and-click) SÍ trae `.query`
    // (server.py le pone el texto KQL equivalente, para que
    // build_notebook/query_fluency/show_history no revienten), pero en
    // el historial de la consola conviene mostrar la etiqueta propia en
    // vez del texto KQL -- deja claro que no se puede "volver a cargar"
    // en el editor de queries, porque no se tipeó a mano.
    const label = q.built_via === "point_and_click"
      ? `[Log Management] ${q.source} · ` + i18nC(q.filters.length === 1
          ? "console.hist.filters.one" : "console.hist.filters.many",
          { n: q.filters.length })
      : (q.query || "").replace(/\s+/g, " ");
    row.appendChild(el("span", "hist-q", label));

    row.title = q.built_via === "point_and_click"
      ? i18nC("console.hist.noloop")
      : i18nC("console.hist.reload");
    row.addEventListener("click", () => {
      if (q.built_via === "point_and_click") return;
      $("#query").value = q.query;
      $("#query").focus();
    });
    box.appendChild(row);
  });
}

function renderHints(hints) {
  const box = $("#hints-shown");
  box.textContent = "";
  for (const h of hints) {
    const d = el("div", "block");
    d.style.margin = "0 0 7px";
    const hd = el("div", "block-h", i18nC("console.hint.pista", { n: h.level }));
    d.appendChild(hd);
    const b = el("div", "block-b prose");
    b.style.whiteSpace = "pre-wrap";
    b.textContent = h.text.trim();
    d.appendChild(b);
    box.appendChild(d);
  }
  const total = S.state.scenario.hints_total;
  $("#btn-hint").disabled = hints.length >= total;
  $("#btn-hint").textContent = hints.length >= total
    ? i18nC("console.hint.none")
    : i18nC("console.hint.ask", { used: hints.length, total });
}

/* ── Informe ─────────────────────────────────────────────────────────── */

async function loadReport() {
  // El gate real vive en el servidor (ver renderReportLock para la UI); acá
  // solo evitamos pedir un informe que sabemos que va a rechazar.
  if (!(S.state.ticket.status === "closed" && S.state.ticket.verdict === "TP")) return;

  const r = await api("/api/report/load");
  if (r.ok) {
    $("#report").value = r.text;
    // Marca "lo que hay en disco": mobile.js la usa para saber si Atrás de
    // Android tiraría texto sin guardar.
    $("#report").dataset.saved = r.text;
    $("#report-meta").textContent = r.source;
  } else {
    $("#report-meta").textContent = r.error;
  }
}

async function saveReport() {
  const sent = $("#report").value;
  const r = await api("/api/report/save", { text: sent });
  if (r.ok) {
    $("#report").dataset.saved = sent;
    toast(i18nC("console.report.saved", { path: r.path, chars: r.chars }));
    $("#report-meta").textContent = r.path;
  } else {
    toast(r.error, true);
  }
}

/* ── Evaluación automática L2 ("Finalizar y evaluar") ────────────────────
 * Task 5 del plan 2026-11-05-evaluador-l2-automatico.md. Las dos llamadas
 * que arma son síncronas-en-apariencia pero asimétricas:
 *   - /api/report/finalize: reglas determinísticas, instantáneo, trae las
 *     8 dimensiones + total + banda -- eso ya es "feedback completo" sin
 *     ningún LLM (Review Focus del plan: los 3 proveedores pueden fallar
 *     y el alumno igual recibe una nota completa).
 *   - /api/report/evaluation-narrative: opcional, fire-and-forget, mismo
 *     patrón de guard de reentrada que TEACHER.noticePending en
 *     shell.js:openTeacherChat -- solo mejora la PROSA guardada en disco
 *     (evaluacion-<SC>.md), nunca los números ya mostrados. Devuelve esa
 *     prosa en `markdown` (igual que /api/report/finalize) -- cuando
 *     `updated` es true se reemplaza el texto ya mostrado por el
 *     refinado, nunca antes.
 *
 * Nombres/pesos: los 8 públicos de rubrics/L2.yaml (nunca un campo de
 * answer-key.yaml) -- se hardcodean porque no cambian sin tocar la
 * rúbrica misma, y evitan una ida y vuelta al server solo por etiquetas. */
const EVAL_DIMENSIONS = [
  ["chain_completeness", "Completitud de la cadena"],
  ["real_scope", "Alcance real"],
  ["investigation_quality", "Calidad de la investigación"],
  ["decision_escalation", "Decisión y escalado"],
  ["false_negatives", "Falsos negativos"],
  ["documentation", "Documentación"],
  ["epistemic_rigor", "Rigor epistémico"],
  ["process_fidelity", "Fidelidad de proceso"],
];

const EVAL = { finalizing: false, narrativePending: false };

function _evalLevel(pct) {
  if (pct >= 70) return "alta";
  if (pct >= 40) return "media";
  return "baja";
}

function renderEvalDims(scores) {
  const host = $("#eval-dims");
  host.textContent = "";
  for (const [dimId, name] of EVAL_DIMENSIONS) {
    const pair = scores[dimId];
    if (!pair) continue;
    const [score, weight] = pair;
    const pct = weight > 0 ? Math.round((score / weight) * 100) : 0;

    const row = el("div", "prog-dim-row");
    row.append(el("span", "prog-dim-name", name));
    const track = el("span", "prog-bar");
    const fill = el("span", "prog-bar-fill");
    fill.style.width = `${pct}%`;
    fill.dataset.level = _evalLevel(pct);
    track.append(fill);
    row.append(track);
    const pctEl = el("span", "prog-dim-pct", `${pct}%`);
    pctEl.title = `${score}/${weight}`;
    row.append(pctEl);
    host.append(row);
  }
}

async function finalizeEvaluation() {
  if (EVAL.finalizing) return;
  EVAL.finalizing = true;
  const btn = $("#btn-report-finalize");
  btn.disabled = true;
  try {
    const r = await api("/api/report/finalize", {});
    if (!r.ok) { toast(r.error, true); return; }

    renderEvalDims(r.scores);
    $("#eval-summary").textContent =
      i18nC("console.eval.total", { total: r.total, band: r.band });
    const feedbackEl = $("#eval-feedback-text");
    feedbackEl.style.whiteSpace = "pre-wrap";
    feedbackEl.textContent = r.markdown || "";
    $("#eval-narrative-status").textContent =
      i18nC("console.eval.autosaved") + " " + i18nC("console.eval.looking");
    $("#eval-result").hidden = false;
    // Se habilita recién acá, no antes -- mismo gate que el endpoint
    // (`evaluacion-<SC>.json` tiene que existir ya en disco).
    $("#btn-report-export").disabled = false;
    toast(i18nC("console.eval.saved"));

    // Auto-open del modo post-cierre (spec §13.2): con finalize ok el
    // panel del profesor se abre SOLO con el resumen del caso. Un FP no
    // tiene informe — este guard es el que lo filtra. CustomEvent no
    // crea ningún global compartido: el evento es el único contrato
    // entre esta pestaña y shell.js (allá se llama openTeacherChat).
    window.dispatchEvent(
      new CustomEvent("soc:report-finalized", { detail: { ok: true } }));

    // Fire-and-forget, mismo guard de reentrada que TEACHER.noticePending
    // -- si se clickea "Finalizar y evaluar" de nuevo mientras esta sigue
    // en vuelo, no dispara una segunda llamada al LLM en paralelo.
    if (!EVAL.narrativePending) {
      EVAL.narrativePending = true;
      // Preferencia por área `report` (sub-proyecto A): el selector de
      // Opciones lo expone shell.js en window.SOCConsole.aiPref. null =
      // auto (orden gratuito de siempre); el server la valida igual.
      api("/api/report/evaluation-narrative",
          { ai_pref: window.SOCConsole.aiPref("report") }).then((nr) => {
        EVAL.narrativePending = false;
        if (!nr.ok) return;
        if (nr.updated && nr.markdown) {
          feedbackEl.textContent = nr.markdown;
        }
        $("#eval-narrative-status").textContent = nr.updated
          ? i18nC("console.eval.ai.ok")
          : i18nC("console.eval.ai.no");
      });
    }
  } finally {
    EVAL.finalizing = false;
    btn.disabled = false;
  }
}

/* ── "Exportar para evaluación" (Task 6 del mismo plan) ──────────────────
 * Arma el mismo paquete (informe + clave del caso + rúbrica + instrucciones
 * del evaluador) que ya resuelve `agents/evaluator.md` a mano, pero
 * descargable como .md para pegar en el chat web gratis de claude.ai --
 * sin API, sin Claude Code. Habilitado solo después de "Finalizar y
 * evaluar" (mismo gate que el endpoint: la evaluación automática ya
 * corrió). */
async function exportEvaluation() {
  const btn = $("#btn-report-export");
  btn.disabled = true;
  try {
    const r = await api("/api/report/export-evaluation", {});
    if (!r.ok) { toast(r.error, true); return; }

    const sid = (S.state && S.state.scenario && S.state.scenario.id) || "caso";
    const blob = new Blob([r.bundle], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = el("a");
    a.href = url;
    a.download = `evaluacion-${sid}-para-claude.md`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    toast(i18nC("console.report.exported"));
  } finally {
    btn.disabled = false;
  }
}

async function loadChecklist() {
  const r = await api("/api/checklist");
  const box = $("#checklist");
  box.textContent = "";
  if (!r.ok) { box.appendChild(el("p", "empty", r.error)); return; }

  for (const item of r.items) {
    const row = el("label", "check-item");
    const cb = el("input");
    cb.type = "checkbox";
    // Marcar el checklist es un ejercicio de honestidad personal; no se
    // persiste ni se reporta. Lo que se evalúa es el informe.
    row.appendChild(cb);
    row.appendChild(document.createTextNode(`${item.n}. ${item.question}`));
    box.appendChild(row);
  }
}

/* ── Pestaña Matriz de acción (§11) ──────────────────────────────────── */

const M = { index: 0, total: 0, model: null, matrix: null, answered: false };

async function loadDrill(index) {
  const r = await api("/api/drill/get", { index });
  if (!r.ok) { toast(r.error, true); return; }

  M.index = r.index;
  M.total = r.total;
  M.model = r.model;
  M.answered = false;

  $("#drill-pos").textContent =
    i18nC("console.drill.pos", { i: r.index + 1, total: r.total });
  $("#btn-drill-prev").disabled = r.index === 0;
  $("#btn-drill-next").disabled = r.index === r.total - 1;

  const box = $("#drill-signal");
  box.textContent = "";
  box.appendChild(el("div", "alert-id", r.drill.id));
  const sig = el("div", "prose");
  sig.style.whiteSpace = "pre-wrap";
  sig.style.marginTop = "7px";
  sig.textContent = r.drill.signal;
  box.appendChild(sig);
  const ctx = el("div", "prose");
  ctx.style.whiteSpace = "pre-wrap";
  ctx.style.marginTop = "9px";
  ctx.style.color = "var(--fg-faint)";
  ctx.textContent = i18nC("console.drill.context") + " " + r.drill.context;
  box.appendChild(ctx);

  // Las preguntas que define la rúbrica, no etiquetas inventadas.
  $("#lbl-conf").textContent =
    i18nC("console.drill.conf") + " " + r.model.confidence.asks;
  $("#lbl-prec").textContent =
    i18nC("console.drill.prec") + " " + r.model.precision.asks;

  fillSelect($("#d-confidence"), r.model.confidence.levels);
  fillSelect($("#d-precision"), r.model.precision.levels);
  fillSelect($("#d-action"), r.actions);

  $("#d-cost").value = "";
  $("#drill-result").textContent = "";
  $("#drill-form-block").hidden = false;
  updateCoherent();
}

function fillSelect(sel, options) {
  sel.textContent = "";
  for (const o of options) {
    const opt = el("option", null, o);
    opt.value = o;
    sel.appendChild(opt);
  }
}

/* Muestra qué acción sale de la matriz con las estimaciones actuales. Es
 * deliberado: la matriz no es un secreto, es una herramienta de decisión.
 * Lo que se evalúa es si tu lectura de la señal fue buena, no si memorizaste
 * la tabla. */
function updateCoherent() {
  if (!M.matrix) return;
  const c = $("#d-confidence").value, p = $("#d-precision").value;
  const coherent = (M.matrix[c] || {})[p];
  $("#d-coherent").textContent = coherent
    ? i18nC("console.drill.coherent", { c, p, res: coherent })
    : "";
}

async function loadMatrix() {
  const r = await api("/api/matrix");
  if (!r.ok) return;
  M.matrix = r.matrix;

  const box = $("#matrix-ref");
  box.textContent = "";

  const levels = r.model.confidence.levels;
  // Clase propia: sin selector, la matriz hereda el td GLOBAL de los
  // temas y su celda corta "ESCALATE" en un panel angosto. Ver
  // .mx-table en shell.css.
  const table = el("table", "mx-table");
  const thead = el("thead");
  const htr = el("tr");
  htr.appendChild(el("th", null, i18nC("console.drill.axis")));
  for (const p of levels) htr.appendChild(el("th", null, p));
  thead.appendChild(htr);
  table.appendChild(thead);

  const tbody = el("tbody");
  for (const c of [...levels].reverse()) {
    const tr = el("tr");
    tr.appendChild(el("th", null, c));
    for (const p of levels) {
      tr.appendChild(el("td", null, (r.matrix[c] || {})[p] || "—"));
    }
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  const wrap = el("div", "table-wrap");
  wrap.appendChild(table);
  box.appendChild(wrap);

  if (r.governing_rule) {
    const p = el("p", "prose");
    p.style.marginTop = "11px";
    p.textContent = r.governing_rule;
    box.appendChild(p);
  }

  // Los modificadores: la matriz dice cuán fuerte, el modificador quién decide.
  const mods = r.modifiers || {};
  const names = Object.keys(mods);
  if (names.length) {
    box.appendChild(el("div", "side-h", i18nC("console.matrix.modifiers")));
    for (const name of names) {
      const m = mods[name];
      const d = el("div", "bridge-ex");
      d.appendChild(el("div", "bridge-ex-h", name));
      d.appendChild(el("div", "bridge-task",
        typeof m === "string" ? m : (m.effect || m.why || JSON.stringify(m))));
      if (typeof m === "object" && m.why && m.effect) {
        d.appendChild(el("div", "bridge-teaches", m.why));
      }
      box.appendChild(d);
    }
  }
  updateCoherent();
}

async function answerDrill(ev) {
  ev.preventDefault();
  const r = await api("/api/drill/answer", {
    index: M.index,
    confidence: $("#d-confidence").value,
    precision: $("#d-precision").value,
    action: $("#d-action").value,
    error_cost: $("#d-cost").value,
  });
  if (!r.ok) { toast(r.error, true); return; }

  M.answered = true;
  const box = $("#drill-result");
  box.textContent = "";

  const block = el("div", "block");
  const h = el("div", "block-h");
  h.append(document.createTextNode(i18nC("console.drill.correct") + " "));
  h.appendChild(el("b", null, `${r.score}/100`));
  block.appendChild(h);

  const body = el("div", "block-b");
  for (const n of r.notes) {
    const row = el("div", "drill-note " + n.verdict);
    row.appendChild(el("span", "drill-area", n.area));
    row.appendChild(el("span", null, n.text));
    body.appendChild(row);
  }

  // La clave, ahora sí.
  const key = el("div", "block");
  key.style.margin = "11px 0 0";
  key.appendChild(el("div", "block-h", i18nC("console.drill.ref")));
  const kb = el("div", "block-b prose");
  const kl = el("p");
  kl.append(el("b", null, r.key.action),
    document.createTextNode(" " + i18nC("console.drill.key",
      { c: r.key.confidence, p: r.key.precision })));
  kb.appendChild(kl);
  for (const [label, text] of [[i18nC("console.matrix.reasoning"), r.key.reasoning],
                               [i18nC("console.drill.cost"), r.key.error_cost]]) {
    if (!text) continue;
    const p = el("p");
    p.appendChild(el("b", null, label + ": "));
    p.appendChild(document.createTextNode(text.trim()));
    kb.appendChild(p);
  }
  key.appendChild(kb);
  body.appendChild(key);
  block.appendChild(body);
  box.appendChild(block);
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

/* ── Pestaña Regla Sigma (§10) ───────────────────────────────────────── */

const RULE_TEMPLATE = `title: Mi detección
status: experimental
description: Qué detecta y por qué importa
references:
  - https://ejemplo.com/referencia
logsource:
  category: process_creation
  product: windows
detection:
  selection:
    Image|endswith: '\\\\ejemplo.exe'
  filter_legitimo:
    ProcessCommandLine|contains: 'C:\\\\Program Files'
  condition: selection and not 1 of filter_*
falsepositives:
  - Describí acá qué actividad legítima podría coincidir
level: medium
`;

async function measureRule() {
  const text = $("#rule").value.trim();
  if (!text) { toast(i18nC("console.rule.need"), true); return; }

  const btn = $("#btn-rule-measure");
  btn.disabled = true;
  btn.textContent = i18nC("console.rule.measuring");

  const r = await api("/api/rule/measure", { rule: text, stack: S.stack });

  btn.disabled = false;
  btn.textContent = i18nC("console.rule.measure.btn");

  const box = $("#rule-result");
  box.textContent = "";

  if (!r.ok) {
    const b = el("div", "block");
    b.appendChild(el("div", "block-h", i18nC("console.rule.nocompile")));
    const bb = el("div", "block-b");
    bb.appendChild(el("div", "qerror", r.error));
    b.appendChild(bb);
    box.appendChild(b);
    return;
  }

  const block = el("div", "block");
  const h = el("div", "block-h");
  h.textContent = i18nC("console.rule.medicion");
  const right = el("span", "right");
  const verdict = el("span", "verdict " + (r.deployable ? "ok" : "bad"),
    r.deployable ? i18nC("console.rule.deployable") : (r.tp === 0 ? i18nC("console.rule.verdict") : i18nC("console.rule.undeployable")));
  right.appendChild(verdict);
  h.appendChild(right);
  block.appendChild(h);

  const body = el("div", "block-b");

  // Panel TP/FP lado a lado: es el requisito de §15.3.
  const pair = el("div", "tpfp");
  for (const [label, value, hint, cls] of [
    [i18nC("console.rule.tp"), r.tp, i18nC("console.rule.tp.src"), r.tp > 0 ? "good" : "bad"],
    [i18nC("console.rule.fp"), r.fp, i18nC("console.rule.fp.src"),
      r.fp <= r.fp_limit ? "good" : "bad"],
  ]) {
    const card = el("div", "tpfp-card " + cls);
    card.appendChild(el("div", "tpfp-n", String(value)));
    card.appendChild(el("div", "tpfp-label", label));
    card.appendChild(el("div", "tpfp-hint", hint));
    pair.appendChild(card);
  }
  body.appendChild(pair);

  if (r.fp > 0) {
    body.appendChild(el("div", "side-h", i18nC("console.rule.fpwhere")));
    const wrap = el("div", "table-wrap");
    const kerberos = r.fp_source_kind === "kerberos";
    // Clase propia: la columna "línea de comandos" trae rutas y flags
    // largos que el anywhere global del tema parte. Ver .fp-table en
    // shell.css.
    const t = el("table", "fp-table");
    const th = el("tr");
    const headers = kerberos
      ? ["n", i18nC("console.rule.fp.f.service"), i18nC("console.rule.fp.f.ip")]
      : ["n", i18nC("console.rule.fp.f.parent"), i18nC("console.rule.fp.f.cmd")];
    for (const c of headers) {
      th.appendChild(el("th", null, c));
    }
    const head = el("thead"); head.appendChild(th); t.appendChild(head);
    const tb = el("tbody");
    for (const s of r.fp_sources) {
      const tr = el("tr");
      tr.appendChild(el("td", null, String(s.count)));
      tr.appendChild(el("td", null, s.parent || ""));
      tr.appendChild(el("td", null, s.cmdline || ""));
      tb.appendChild(tr);
    }
    t.appendChild(tb);
    wrap.appendChild(t);
    body.appendChild(wrap);
    const p = el("p", "prose");
    p.textContent = i18nC("console.rule.fp.map");
    body.appendChild(p);
  }

  if (r.compiled) {
    const det = el("details");
    det.appendChild(el("summary", null,
      i18nC("console.rule.compiled", { stack: S.stack.toUpperCase() })));
    const pre = el("pre", "compiled", r.compiled);
    det.appendChild(pre);
    body.appendChild(det);
  }

  block.appendChild(body);
  box.appendChild(block);
}

/* Qué se pide y las pistas, de a una (revisión didáctica, ola 3, X1).
   La consigna y las pistas viven en el ejercicio de detección del caso
   activo; ninguna trae la regla de referencia (esa va por "Ver referencia")). */
const RULE_TASK = { task: null, total: 0, shown: 0 };

function renderRuleHintButton() {
  const btn = $("#btn-rule-hint");
  const left = RULE_TASK.total - RULE_TASK.shown;
  $("#rule-hints-chip").textContent =
    i18nC("console.rule.hint.btn.p1",
          { shown: RULE_TASK.shown, total: RULE_TASK.total });
  btn.hidden = RULE_TASK.total === 0;
  btn.disabled = left <= 0;
  btn.textContent = left > 0
    ? i18nC("console.rule.hint.btn.p2",
        { n: RULE_TASK.shown + 1, total: RULE_TASK.total })
    : i18nC("console.rule.hint.btn.p3");
}

async function loadRuleTask() {
  const block = $("#rule-task-block");
  const r = await api("/api/rule/task");
  if (!r.ok) { block.hidden = true; return; }
  // Otro caso: las pistas ya mostradas eran del anterior.
  if (r.task !== RULE_TASK.task) {
    RULE_TASK.task = r.task;
    RULE_TASK.total = r.hints_total;
    RULE_TASK.shown = 0;
    $("#rule-hints").textContent = "";
  }
  $("#rule-task").textContent = r.task;
  renderRuleHintButton();
  block.hidden = false;
}

async function askRuleTaskHint() {
  const level = RULE_TASK.shown + 1;
  if (level > RULE_TASK.total) {
    toast(i18nC("console.toast.hint.done"));
    return;
  }
  const r = await api("/api/rule/hint", { level });
  if (!r.ok) { toast(r.error, true); return; }
  RULE_TASK.shown = r.level;
  const card = el("div", "bridge-ex");
  card.appendChild(el("div", "bridge-ex-h",
    i18nC("console.rule.hint.pista", { n: r.level, total: r.total })));
  card.appendChild(el("div", "bridge-task", r.text));
  $("#rule-hints").appendChild(card);
  renderRuleHintButton();
}

async function loadRuleReference() {
  const block = $("#rule-ref-block");
  if (!block.hidden) { block.hidden = true; return; }

  const r = await api("/api/rule/reference");
  if (!r.ok) { toast(r.error, true); return; }

  const box = $("#rule-ref");
  box.textContent = "";

  box.appendChild(el("div", "side-h", i18nC("console.rule.ref.title")));
  box.appendChild(el("pre", "compiled", r.reference_rule.trim()));

  const d = r.durability || {};
  for (const [title, items, note] of [
    [i18nC("console.rule.fragile"), d.fragile_patterns, i18nC("console.rule.fragile.note")],
    [i18nC("console.rule.durable"), d.durable_patterns, i18nC("console.rule.durable.note")],
  ]) {
    if (!items) continue;
    box.appendChild(el("div", "side-h", `${title} — ${note}`));
    for (const it of items) {
      const card = el("div", "bridge-ex");
      card.appendChild(el("div", "bridge-task",
        typeof it === "string" ? it : (it.pattern || it.name || "")));
      if (it.why) card.appendChild(el("div", "bridge-teaches", it.why));
      box.appendChild(card);
    }
  }

  if (r.evasion) {
    box.appendChild(el("div", "side-h", i18nC("console.rule.evade")));
    for (const e of r.evasion) {
      const card = el("div", "bridge-ex");
      card.appendChild(el("div", "bridge-task",
        e.technique || e.name || String(e)));
      if (e.defeats) {
        const p = el("div", "bridge-teaches",
                     i18nC("console.rule.defeat") + " " + e.defeats);
        card.appendChild(p);
      }
      if (e.survives) {
        const p = el("div", "bridge-teaches",
                     i18nC("console.rule.survive") + " " + e.survives);
        card.appendChild(p);
      }
      if (e.note) {
        card.appendChild(el("div", "bridge-teaches", e.note));
      }
      box.appendChild(card);
    }
  }

  if (r.hardening_lesson) {
    box.appendChild(el("div", "side-h", i18nC("console.rule.lesson")));
    const p = el("p", "prose");
    p.style.whiteSpace = "pre-wrap";
    p.textContent = r.hardening_lesson.trim();
    box.appendChild(p);
  }

  block.hidden = false;
}

/* ── Pestañas ────────────────────────────────────────────────────────── */

const loaded = new Set();

function showTab(name) {
  $$(".tab").forEach((t) =>
    t.setAttribute("aria-selected", String(t.dataset.panel === name)));
  $$(".panel").forEach((p) =>
    p.dataset.active = String(p.dataset.panel === name));

  if (name === "report") loadReport();

  // Las pestañas pesadas se cargan al abrirlas, no al arrancar: medir una
  // regla lee 4833 eventos del corpus benigno.
  if (name === "matrix" && !loaded.has("matrix")) {
    loaded.add("matrix");
    loadMatrix().then(() => loadDrill(0));
  }
  if (name === "rule" && !loaded.has("rule")) {
    loaded.add("rule");
    if (!$("#rule").value.trim()) $("#rule").value = RULE_TEMPLATE;
    $("#rule-stack-chip").textContent = S.stack.toUpperCase();
  }
  // La consigna se pide cada vez: el caso activo puede haber cambiado.
  if (name === "rule") loadRuleTask();
}

/* ── Arranque ────────────────────────────────────────────────────────── */

async function refreshSession() {
  const st = await api("/api/state");
  if (!st.session) return;
  S.state.session = st.session;
  renderTimeline(st.session.timeline);
  renderHistory(st.session.queries);
  renderHints(st.session.hints_revealed);
}

function wire() {
  $$(".tab").forEach((t) => {
    if (!t.disabled) t.addEventListener("click", () => showTab(t.dataset.panel));
  });

  $("#btn-run").addEventListener("click", runQuery);
  $("#btn-clear").addEventListener("click", () => {
    $("#query").value = "";
    $("#query").focus();
  });

  // Ctrl+Enter ejecuta: es el atajo de Sentinel y de Splunk.
  $("#query").addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); runQuery(); }
  });

  $("#btn-hint").addEventListener("click", async () => {
    const r = await api("/api/hint", {});
    if (r.ok) {
      await refreshSession();
      toast(i18nC("console.rule.hint.pista", { n: r.used, total: r.total }));
    }
    else toast(r.error, true);
  });

  $("#btn-tl-toggle").addEventListener("click", () => {
    const f = $("#tl-form");
    f.hidden = !f.hidden;
    if (!f.hidden) $("#tl-fact").focus();
  });
  $("#btn-tl-cancel").addEventListener("click", () => { $("#tl-form").hidden = true; });

  $("#tl-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = await api("/api/timeline/add", {
      fact: $("#tl-fact").value,
      when: $("#tl-when").value,
      evidence: $("#tl-ev").value,
      basis: $("#tl-basis").value,
    });
    if (!r.ok) { toast(r.error, true); return; }
    renderTimeline(r.timeline);
    $("#tl-fact").value = ""; $("#tl-when").value = ""; $("#tl-ev").value = "";
    $("#tl-form").hidden = true;
    toast(i18nC("console.toast.tl.added"));
  });

  $("#btn-ticket-take").addEventListener("click", takeTicket);
  $("#btn-ticket-verdict").addEventListener("click", submitVerdict);

  $("#btn-report-save").addEventListener("click", saveReport);
  $("#btn-report-finalize").addEventListener("click", finalizeEvaluation);
  $("#btn-report-export").addEventListener("click", exportEvaluation);

  $("#btn-report-publish").addEventListener("click", async () => {
    await saveReport();
    const r = await api("/api/report/publish", {});
    if (!r.ok) { toast(r.error, true); return; }
    toast(r.draft
      ? i18nC("console.report.draft", { falta: r.missing.join(", ") })
      : i18nC("console.report.published", { paths: r.paths.join(" · ") }),
      r.draft);
  });

  // ── Matriz de acción ──
  $("#btn-drill-prev").addEventListener("click", () => loadDrill(M.index - 1));
  $("#btn-drill-next").addEventListener("click", () => loadDrill(M.index + 1));
  $("#drill-form").addEventListener("submit", answerDrill);
  $("#d-confidence").addEventListener("change", updateCoherent);
  $("#d-precision").addEventListener("change", updateCoherent);

  // ── Regla Sigma ──
  $("#btn-rule-measure").addEventListener("click", measureRule);
  $("#btn-rule-reset").addEventListener("click", () => {
    $("#rule").value = RULE_TEMPLATE;
    $("#rule").focus();
  });
  $("#btn-rule-ref").addEventListener("click", loadRuleReference);
  $("#btn-rule-hint").addEventListener("click", askRuleTaskHint);
  $("#rule").addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      measureRule();
    }
  });

  $("#btn-theme").addEventListener("click", () => {
    const now = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = now;
    try { localStorage.setItem("soc-theme", now); } catch (e) { /* modo privado */ }
  });

  $("#btn-skin").addEventListener("click", () => {
    applySkin(currentSkin() === "hud" ? "sobrio" : "hud");
  });
}

/* Semilla del editor según el andamiaje (§9.3): S3 da la query completa,
 * S2 una plantilla con huecos, S1 solo la intención, S0 nada.
 *
 * v2.0 — la plantilla S2 entregaba `| where ______ == "WINWORD.EXE"` sin
 * decir en ninguna parte que los guiones se rellenan. Se ejecutó
 * literal. Ahora cada plantilla lleva su instrucción ARRIBA, en un
 * comentario que el motor ignora pero el analista lee primero. */
function seedQuery() {
  const L = S.state.lab;
  const kql = L.stack === "kql";

  const seeds = {
    S3: kql
      ? '// S3 — la query está completa. Ejecutala y leé el resultado.\n'
        + '// `where` filtra filas · `project` elige columnas.\n'
        + 'DeviceProcessEvents\n'
        + '| where InitiatingProcessFileName == "WINWORD.EXE"\n'
        + '| project Timestamp, DeviceName, AccountName, FileName, ProcessCommandLine'
      : '// S3 — la query está completa. Ejecutala y leé el resultado.\n'
        + '// el filtro va en la búsqueda base · `table` elige columnas.\n'
        + 'sourcetype="Sysmon:ProcessCreate" ParentImage="*WINWORD.EXE"\n'
        + '| table _time, host, User, Image, CommandLine',

    S2: kql
      ? '// S2 — REEMPLAZÁ los ______ por un nombre de columna.\n'
        + '// Buscás qué proceso lanzó Word: el proceso padre es\n'
        + '// InitiatingProcessFileName. Si ejecutás sin completar, falla.\n'
        + 'DeviceProcessEvents\n'
        + '| where ______ == "WINWORD.EXE"\n'
        + '| project Timestamp, DeviceName, ______'
      : '// S2 — REEMPLAZÁ los ______ por un nombre de campo.\n'
        + '// Buscás qué proceso lanzó Word: el padre es ParentImage.\n'
        + '// Si ejecutás sin completar, falla.\n'
        + 'sourcetype="Sysmon:ProcessCreate" ______="*WINWORD.EXE"\n'
        + '| table _time, host, ______',

    S1: '// S1 — la query es tuya.\n'
      + '// Intención: qué proceso lanzó WINWORD.EXE en FIN-PC-07, y con\n'
      + '// qué línea de comandos.\n'
      + (kql ? '// Tablas: ' : '// Sourcetypes: '),

    S0: "",
  };

  $("#query").value = seeds[L.scaffold] !== undefined ? seeds[L.scaffold] : "";

  // En S1 se completa la lista de fuentes reales del stack: saber dónde
  // vive el dato es T0, y no tenerlo a mano es fricción sin aprendizaje.
  if (L.scaffold === "S1" && S.state.sources_list) {
    $("#query").value += S.state.sources_list.join(", ") + "\n";
  }
}

/* ── Tema visual ─────────────────────────────────────────────────────── */

/* Dos skins con las MISMAS clases: cambiar de tema es cambiar una hoja de
 * estilo, no re-renderizar. El HUD no tiene variante clara (sería otro
 * diseño), así que el toggle claro/oscuro solo aplica al sobrio. */
const SKINS = { hud: "hud.css", sobrio: "console.css" };

function currentSkin() {
  const href = $("#theme-css").getAttribute("href");
  return href === SKINS.sobrio ? "sobrio" : "hud";
}

function applySkin(skin) {
  if (!SKINS[skin]) return;
  $("#theme-css").setAttribute("href", SKINS[skin]);
  $("#btn-skin").textContent = skin === "hud"
    ? "HUD" : i18nC("options.skin.sobrio").toUpperCase();
  $("#btn-skin").title = skin === "hud"
    ? i18nC("console.skin.to.hud")
    : i18nC("console.skin.to.sober");
  try { localStorage.setItem("soc-skin", skin); } catch (e) { /* privado */ }
}

/* v2.1 — `boot()` ya no corre al cargar la página.
 *
 * Antes la consola ERA la aplicación, así que arrancar al cargar era
 * correcto. Ahora es una de varias pantallas detrás del splash y el menú:
 * si arrancara sola, pediría /api/state y pintaría la cola de alertas
 * mientras el analista todavía está en el splash — y el error se escribía
 * con `document.body.textContent`, que borraba el shell entero.
 *
 * Lo llama `shell.js` al entrar al modo análisis, una sola vez.
 */
let booted = false;

async function boot() {
  if (booted) return true;

  const st = await api("/api/state");
  if (st.error) {
    const host = document.querySelector("#app");
    if (host) host.textContent =
      i18nC("console.boot.error") + " " + st.error;
    return false;
  }

  booted = true;
  S.state = st;
  S.stack = st.lab.stack;

  renderChips();
  renderQueue();
  renderBrief();
  renderTicket();
  renderTimeline(st.session.timeline);
  renderHistory(st.session.queries);
  renderHints(st.session.hints_revealed);
  loadChecklist();
  seedQuery();
  wire();
  return true;
}

/* El shell necesita estas tres cosas de acá: arrancar la consola, aplicar
 * el skin (que vive en este archivo porque intercambia el <link> del tema)
 * y leer el skin guardado. No se exporta nada más. */
/* Repinta todo lo que se pinta desde JS con los datos ya cargados. Lo
 * llama shell.js al cambiar el idioma (spec 2026-12-21): el markup lo
 * hace applyI18n, esto cubre los textos que salen de acá. */
async function repaint() {
  if (!S.state) return;
  // El escenario (título, descripción, pistas) viene en el idioma del
  // pedido: se vuelve a pedir antes de repintar.
  const st = await api("/api/state");
  if (st && !st.error && st.session) S.state = st;
  renderChips();
  renderQueue();
  renderAssets();
  renderBrief();
  renderTicket();
  renderTimeline(S.state.session.timeline);
  renderHistory(S.state.session.queries);
  renderHints(S.state.session.hints_revealed);
  if (S.lastResult) renderTable(S.lastResult);
  renderResultMeta();
}

window.SOCConsole = { boot, applySkin, currentSkin, SKINS, api, toast, repaint };
