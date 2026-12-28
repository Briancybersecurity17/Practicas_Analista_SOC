/* ============================================================
   SHELL — splash, menú, opciones y entrenamiento
   ============================================================

   POR QUÉ ESTE ARCHIVO EXISTE Y NO ESTÁ DENTRO DE console.js
   ─────────────────────────────────────────────────────────────
   `console.js` es el modo de análisis: cola de alertas, timeline, editor,
   matriz, informe. Son 1166 líneas con su propio estado (`S`) y 155 tests
   que lo cubren. Meter el shell ahí significaba tocar ese archivo para algo
   que no es su responsabilidad.

   El shell depende de `console.js` en tres puntos y nada más, vía
   `window.SOCConsole`: arrancar la consola, aplicar el skin y hablar con el
   la API. La dependencia va en una sola dirección.

   EL ORDEN DE LAS PANTALLAS ES EL PUNTO DEL EJERCICIO
   ───────────────────────────────────────────────────
   Antes la consola abría directo sobre la alerta de SC-001, y ese fue el
   fallo de onboarding: "me sentí perdido, no sabía usar KQL". Acá la regla
   de SPEC-v2 §8 se vuelve navegación:

       nadie debería ver una alerta antes de poder responderla

   El modo análisis existe desde el principio y se puede entrar — pero si
   la puerta está cerrada, la pantalla dice QUÉ falta en vez de mostrar un
   candado. Un candado sin explicación es el mismo problema con otra cara.
   ============================================================ */

/* TODO EL ARCHIVO VA DENTRO DE ESTE IIFE, y la razón importa.
 *
 * `console.js` y `shell.js` son dos <script> clásicos, no módulos: todo lo
 * que declaran en el nivel superior cae en el MISMO scope global. Este
 * archivo declaraba `const api` y `console.js` ya tenía `function api`, así
 * que el navegador tiraba
 *
 *     Identifier 'api' has already been declared
 *
 * y `shell.js` no ejecutaba NI UNA LÍNEA: moría al parsearse. Resultado:
 * `bootShell()` nunca corría, ningún listener quedaba registrado y el
 * splash no respondía a ninguna tecla. La pantalla se veía perfecta y
 * estaba muerta.
 *
 * Renombrar `api` habría arreglado este caso y dejado la trampa armada para
 * el próximo nombre en común. Con el IIFE, nada de acá adentro puede
 * colisionar con `console.js`, ahora ni después.
 */
(function () {
"use strict";

const api = (path, payload) => window.SOCConsole.api(path, payload);
const q = (sel) => document.querySelector(sel);
const qq = (sel) => Array.from(document.querySelectorAll(sel));
/* i18n (spec 2026-12-21): t() con fallback a la clave. i18n.js carga
   antes que shell.js, pero el alias cubre el arranque temprano. Sin
   `t` global porque `t` ya es variable en todo el archivo. */
const i18nT = (key, params) =>
  window.SOCi18n ? window.SOCi18n.t(key, params) : key;
/* En táctil, enfocar un campo de texto abre el teclado y tapa lo que hay que
   leer: ahí el foco automático no se pone (lo decide el toque). */
const focusText = (el, opts) => {
  if (!document.documentElement.classList.contains("is-touch")) el.focus(opts);
};

function node(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

/* Markdown mínimo: **negrita**, `código` y párrafos. Los textos de
 * `teaches` y `explain` en exercises.yaml lo usan.
 *
 * SE USA CON innerHTML, así que el orden importa: **primero** se escapan
 * `&`, `<` y `>`, y solo **después** se generan las etiquetas. Por eso lo
 * único que puede llegar al DOM como HTML es <p>, <strong>, <code> y <br>;
 * cualquier marcado en el texto de entrada queda como texto visible.
 * Verificado contra payloads de inyección (ver test_shell.py). Si alguna
 * vez se invierte ese orden, esto se vuelve un XSS. */
function mdLite(text) {
  const esc = (text || "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return esc
    .split(/\n{2,}/)
    .map((p) => "<p>" + p
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\n/g, "<br>") + "</p>")
    .join("");
}

/* Markdown de bloque: lo mismo que `mdLite` más tablas, listas y bloques de
 * código con triple backtick.
 *
 * POR QUÉ HAY DOS. `mdLite` cubre los textos cortos de los ejercicios —
 * `teaches`, `explain`— donde todo es un párrafo. El cuerpo de una ficha y el
 * `detail` de un Event ID traen tablas de pipes y listas con guiones: pasarlos
 * por `mdLite` los pinta como un muro de `|`, que es exactamente lo contrario
 * de material de lectura de 30 segundos.
 *
 * MISMA DISCIPLINA DE ESCAPADO, y no es negociable: se escapan `&`, `<` y `>`
 * del texto de entrada ANTES de generar una sola etiqueta. Todo lo que este
 * archivo mete en el DOM como HTML lo genera él; del texto de entrada no
 * sobrevive ningún marcado. Invertir ese orden lo vuelve un XSS. Eso incluye
 * el interior de un fence: sale ya escapado y sin `inline()`.
 *
 * SALTOS DE RENGLÓN. El texto fuente vive en block scalars de YAML con
 * renglones de ~70 caracteres: un salto simple dentro de un párrafo es
 * formato del archivo, no del contenido (markdown estándar: soft wrap), y
 * convertirlo en `<br>` partía las frases a mitad en una columna angosta.
 * Se unen con un espacio. La única excepción es el renglón que es SOLO un
 * código inline (`` `| where x` ``): esos son las líneas de una query, una
 * por renglón, y se conservan. */
function mdBlock(text) {
  const esc = (text || "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

  const inline = (s) => s
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");

  // `\|` es un pipe literal dentro de una celda (GFM): el de una query
  // como `join (⟨tabla⟩ \| where …)`. Se corta sólo en los no escapados.
  const cells = (line) => line.replace(/^\s*\|/, "").replace(/\|\s*$/, "")
    .split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
  // La fila de separación de una tabla markdown: |---|---|
  const isRule = (line) => /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(line)
    && line.includes("-");

  const lines = esc.split("\n");
  const out = [];
  let i = 0;

  const isFence = (l) => /^\s*```/.test(l);
  const isBullet = (l) => /^\s*[-*]\s+/.test(l);
  const isOrdered = (l) => /^\s*\d+[.)]\s+/.test(l);
  // Renglón que es SOLO un código inline: línea de query, no prosa.
  const isCodeLine = (l) => /^\s*`[^`]+`\s*$/.test(l);
  const startsBlock = (l) => isBullet(l) || isOrdered(l) || isFence(l)
    || l.trim().startsWith("|");

  while (i < lines.length) {
    const line = lines[i];

    if (!line.trim()) { i++; continue; }

    // Bloque de código: de un fence al siguiente. Sin cerrar, el resto del
    // texto es el bloque (no se pierde nada). El contenido ya está escapado
    // y no pasa por `inline()`: `**` y `` ` `` quedan literales.
    if (isFence(line)) {
      const indent = line.match(/^\s*/)[0].length;
      const code = [];
      i++;
      while (i < lines.length && !isFence(lines[i])) {
        code.push(lines[i].replace(new RegExp("^\\s{0," + indent + "}"), ""));
        i++;
      }
      i++; // el fence de cierre (o el fin del texto)
      out.push("<pre class=\"md-pre\"><code>" + code.join("\n")
        + "</code></pre>");
      continue;
    }

    // Tabla: una fila de pipes seguida de la fila de separación.
    if (line.trim().startsWith("|") && isRule(lines[i + 1] || "")) {
      const head = cells(line);
      i += 2;
      const body = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        body.push(cells(lines[i])); i++;
      }
      out.push("<table class=\"md-table\"><thead><tr>"
        + head.map((c) => "<th>" + inline(c) + "</th>").join("")
        + "</tr></thead><tbody>"
        + body.map((row) => "<tr>"
            + row.map((c) => "<td>" + inline(c) + "</td>").join("")
            + "</tr>").join("")
        + "</tbody></table>");
      continue;
    }

    // Lista: `- `/`* ` (viñetas) o `1.`/`1)` (numerada), con continuación
    // indentada en las líneas siguientes.
    if (isBullet(line) || isOrdered(line)) {
      const ordered = isOrdered(line);
      const isItem = ordered ? isOrdered : isBullet;
      const itemRe = ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*]\s+/;
      const items = [];
      while (i < lines.length && (isItem(lines[i])
                                  || (items.length && /^\s{2,}\S/.test(lines[i])))) {
        if (isItem(lines[i])) {
          items.push(lines[i].replace(itemRe, ""));
        } else {
          items[items.length - 1] += " " + lines[i].trim();
        }
        i++;
      }
      const tag = ordered ? "ol" : "ul";
      out.push("<" + tag + " class=\"md-list\">"
        + items.map((t) => "<li>" + inline(t) + "</li>").join("")
        + "</" + tag + ">");
      continue;
    }

    // Párrafo: hasta la próxima línea en blanco o el próximo bloque. Los
    // renglones se unen con un espacio (soft wrap); el `<br>` queda sólo
    // junto a un renglón que es código inline.
    // La primera línea se consume siempre: una fila de pipes sin separación
    // no es tabla ni lista, y sin esto el bucle no avanzaría.
    const para = [line.trim()];
    i++;
    while (i < lines.length && lines[i].trim() && !startsBlock(lines[i])) {
      para.push(lines[i].trim()); i++;
    }
    if (para.length) {
      let txt = para[0];
      for (let k = 1; k < para.length; k++) {
        txt += (isCodeLine(para[k - 1]) || isCodeLine(para[k]) ? "<br>" : " ")
          + para[k];
      }
      out.push("<p>" + inline(txt) + "</p>");
    }
  }

  return out.join("");
}

/* ── Estado del shell ────────────────────────────────────────────────── */

const SH = {
  screen: "splash",
  stack: "kql",
  scaffold: "S2",
  path: null,       // el camino de seis bloques
  step: null,       // el paso abierto: {kind, id, ...}
  stepDirty: false, // el alumno tecleó en un campo del paso abierto (solo táctil)
  exercise: null,   // el ejercicio abierto, si el paso es un ejercicio
  judge: null,      // la respuesta en curso de un drill / escalado
  ref: null,        // la referencia de Event IDs, cacheada
  refBack: null,    // a qué elemento devolver el foco al cerrarla
  academia: null,   // catálogo de ◆ Academia (GET /api/academy), cacheado
  academiaBack: null, // foco a devolver al cerrar el overlay de Academia
  sel: 0,           // ítem seleccionado del menú, para las flechas
  bootGen: 0,       // generación del tipeo del splash: cada arranque
                    // invalida los timers de la anterior (ESC → replay)
  // Acordeón del mapa de Entrenamiento: qué bloque está abierto. null = aún no
  // decidido (renderPath calcula el primero); "" = el usuario lo cerró a
  // propósito y no hay que reabrirlo; "B0".."B5" = ese bloque expandido.
  openBlock: null,
  // Examen en curso (spec 2026-12-10): {block, phase, questions,
  // index, answers, result} con phase en "portada" | "tomando" |
  // "corrigiendo" | "resultado". null = no hay examen abierto.
  exam: null,
};

/* Los cuatro tipos de paso, con su etiqueta y su marca. Están acá y no
 * repartidos por el render porque "¿qué es este paso?" se responde en un solo
 * lugar: el mapa, el encabezado de la vista y el botón de avanzar usan todos
 * esta tabla. */
const KINDS = {
  // `short` es para la etiqueta del mapa, donde la columna mide 54px y
  // "escalado" entero lo rompería; `label` es para el encabezado de la vista,
  // donde hay lugar y la palabra completa se lee mejor. Los textos se piden
  // al diccionario en el momento del acceso: cambiar el idioma no re-renderiza
  // esta tabla.
  card:       { get label() { return i18nT("tr.kind.card"); },
                get short() { return i18nT("tr.kind.card"); }, mark: "▤" },
  exercise:   { get label() { return i18nT("tr.kind.exercise"); },
                get short() { return i18nT("tr.kind.exercise.short"); }, mark: "▸" },
  drill:      { label: "drill", short: "drill", mark: "◆" },   // «drill» se usa igual en los dos idiomas
  escalation: { get label() { return i18nT("tr.kind.escalation"); },
                get short() { return i18nT("tr.kind.escalation.short"); }, mark: "▲" },
  simulation: { get label() { return i18nT("tr.kind.sim"); }, short: "sim.", mark: "⇅" },
  rule:       { get label() { return i18nT("tr.kind.rule.label"); },
                get short() { return i18nT("tr.kind.rule.label"); }, mark: "✎" },
  decision:   { get label() { return i18nT("tr.kind.dec"); }, short: "dec.", mark: "◇" },
};

const SCREENS = {
  splash:      "#screen-splash",
  menu:        "#screen-menu",
  options:     "#screen-options",
  training:    "#screen-training",
  org:         "#screen-org",
  monitoring:  "#screen-monitoring",
  case:        "#screen-case",
  interview:   "#screen-interview",
  exam:        "#screen-exam",
  analyze:     "#app",
};

/* ── Navegación ──────────────────────────────────────────────────────── */

async function go(name) {
  // Academia es un OVERLAY, no una pantalla: no hay SCREENS.academia.
  // Se abre encima del menú (que queda debajo) y Esc/✕ devuelve el
  // foco al ítem — por eso el return antes del chequeo de SCREENS:
  // no se cambia de pantalla ni se toca SH.screen/saveNav.
  if (name === "academia") { await openAcademia(); return; }

  // El examen vive en SH.exam: sin estado no hay nada que pintar (F5
  // deja el objeto vacío, porque los borradores quedan fuera de alcance
  // — diseño F8). En vez de una pantalla en blanco, se vuelve al camino.
  if (name === "exam" && !SH.exam) name = "training";

  // Gate del modo análisis (umbral de L2): con el gate cerrado no se
  // entra — el candado del menú y la acción dicen lo mismo.
  if (name === "monitoring") {
    if (!SH.path) await loadPath(true);
    const g = (SH.path || {}).gate;
    if (g && !g.open) {
      window.SOCConsole.toast(gateLacks(SH.path), true);
      return;
    }
  }

  if (!SCREENS[name]) return;

  // El modo análisis arranca su propia máquina la primera vez. Si falla,
  // no dejamos al analista en una pantalla vacía: vuelve al menú.
  if (name === "analyze") {
    const ok = await window.SOCConsole.boot();
    if (!ok) return;
  }

  if (name === "training") await loadPath();
  if (name === "menu") await refreshMenu();
  if (name === "options") renderOptions();
  if (name === "org") await openOrg();
  if (name === "monitoring") await openMonitoring();
  if (name === "interview") await openInterview();

  for (const [key, sel] of Object.entries(SCREENS)) {
    const el = q(sel);
    if (!el) continue;
    if (key === name) {
      el.hidden = false;
      el.dataset.entering = "1";
      // Quitar el flag deja la animación lista para la próxima entrada.
      setTimeout(() => delete el.dataset.entering, 420);
    } else {
      el.hidden = true;
    }
  }

  SH.screen = name;
  document.body.dataset.screen = name;
  saveNav();

  // Volver al splash re-correr la animación (2026-12-09): el hook va
  // DESPUÉS de mostrar la pantalla y setear SH.screen -- runSplashBoot
  // sale si el splash sigue oculto y typeLine corta si no está en el
  // splash.
  if (name === "splash") replaySplashBoot();

  if (name === "menu") selectMenu(SH.sel);
  updateTick();
}

/* ── Ubicación: recordar dónde quedó (F8) ──────────────────────────────── */

/* Recargar perdía todo: pantalla, paso abierto, bloque del acordeón y
 * scroll — "al recargar vuelvo al principio de todo". `soc-nav` guarda
 * los cuatro en localStorage y `restoreNav` los vuelve a poner al
 * arrancar. Es solo UI: el progreso real vive en el server, y el
 * borrador de una respuesta a medio responder queda fuera de alcance
 * (diseño F8 aprobado 2026-11-14). */

/* El menú ya no scrollea la pantalla: su scroller es la lista (recorta
 * en la línea del cartel, 3ª vuelta). Desde 2026-12-08 lo mismo vale
 * para Entrenamiento, Opciones y Entrevista (header fijo): sus bodies
 * son los scrollers. saveNav/restoreNav tienen que leer y escribir el
 * scroller REAL o F5 perdería el lugar — screen.scrollTop en estas
 * pantallas da siempre 0. */
function scrollHost(name) {
  if (name === "menu") return q("#menu-list");
  if (name === "training") return q("#screen-training .tr-body");
  if (name === "options") return q("#screen-options .opt-grid");
  if (name === "interview") return q("#screen-interview .iv-body");
  // La pantalla del examen tiene el mismo patrón: header quieto, el
  // body es el único scroller (ver .sub-wrap/.iv-body en shell.css).
  if (name === "exam") return q("#screen-exam .exam-body");
  return q(SCREENS[name]);
}

function saveNav() {
  // En el splash no hay ubicación que guardar: la primera visita no
  // escribe nada, así `soc-nav` sigue significando "ya navegaste".
  if (SH.screen === "splash") return;
  const host = scrollHost(SH.screen);
  try {
    localStorage.setItem("soc-nav", JSON.stringify({
      screen: SH.screen,
      step: SH.step,
      openBlock: SH.openBlock,
      scroll: host ? host.scrollTop : 0,
    }));
  } catch (e) { /* modo privado */ }
}

function readNav() {
  try {
    const raw = localStorage.getItem("soc-nav");
    if (!raw) return null;
    const nav = JSON.parse(raw);
    return nav && typeof nav === "object" ? nav : null;
  } catch (e) { return null; }
}

/* Sin estado guardado no se toca nada: el splash queda exactamente como
 * hoy (la primera visita no cambia). Con estado, se restaura encima. */
async function restoreNav() {
  const nav = readNav();
  if (!nav || !SCREENS[nav.screen] || nav.screen === "splash") {
    // El inline de F8c pudo ocultar el splash con un estado que no se
    // puede restaurar (soc-nav corrupto o de una pantalla que ya no
    // existe): sin esto sería una pantalla vacía irrecuperable.
    if (nav) {
      const s = q("#screen-splash");
      if (s) s.hidden = false;
    }
    return;
  }

  // La vista de caso la puebla el alert que se abrió: restaurarla vacía
  // no tiene sentido, y monitoring es de donde salió.
  if (nav.screen === "case") nav.screen = "monitoring";

  // El splash se oculta ACÁ, de forma síncronica y antes del primer
  // re-fetch: los scripts son clásicos y bloquean el primer paint, así
  // que si recién se oculta después de la respuesta del mapa, el
  // navegador llega a pintar el "press any key" un instante en cada
  // recarga (F8b). Sin estado guardado este método ni se ejecuta: la
  // primera visita conserva su splash.
  const splash = q("#screen-splash");
  if (splash) splash.hidden = true;

  const restoreScroll = () => {
    const host = scrollHost(nav.screen);
    if (host && nav.scroll) host.scrollTop = nav.scroll;
  };

  try {
    if (nav.screen !== "training") {
      await go(nav.screen);
      restoreScroll();
    } else {
      // Entrenamiento: primero el bloque del acordeón (renderPath lo
      // respeta si no es null), después el paso — misma ruta que un
      // clic, con el mismo re-fetch del server. `quiet`: si el paso ya
      // no existe no se suelta un toast en el arranque; se queda el
      // mapa con su bloque abierto.
      if (nav.openBlock !== undefined) SH.openBlock = nav.openBlock;
      await go("training");
      if (nav.step && nav.step.kind && nav.step.id) {
        await openStep(nav.step.kind, nav.step.id, nav.step.block, true);
      }
      restoreScroll();
    }
  } catch (e) { /* el fallback de abajo devuelve el splash */ }

  // Si la restauración no pudo llevar a la pantalla (analyze no arrancó,
  // un loader lanzó), no dejamos al alumno en un hueco: el splash vuelve.
  if (SH.screen === "splash" && splash) splash.hidden = false;
}

/* ── Onboarding del profesor (spec 2026-10-14 §5/§13.1) ─────────────────
   Intro → 5 preguntas → agradecimiento, UNA sola vez y sin Saltar. El
   server valida todo (POST /api/teacher/seed); si el chequeo inicial
   falla, el arranque sigue igual — el onboarding nunca rompe el boot. */

function obShow(step) {
  document.querySelectorAll("#onboarding-overlay .ob-step").forEach((s) => {
    s.hidden = s.dataset.obStep !== step;
  });
  q("#onboarding-overlay").hidden = false;
}

function obAnswers() {
  return {
    name: q("#ob-name").value.trim(),
    soc_experience: q("#ob-exp").value,
    siem_stack: q("#ob-siem").value,
    insecurity: q("#ob-fear").value.trim(),
    goal: q("#ob-goal").value.trim(),
  };
}

async function runOnboarding() {
  let existing = null;
  try {
    existing = await api("/api/teacher/seed", {});
  } catch (e) {
    existing = null;   // sin server no hay onboarding, pero sí consola
  }
  if (existing && existing.exists) return;   // ya lo hizo: una sola vez

  const overlay = q("#onboarding-overlay");
  // Paso 0, idioma: viene marcado el que detectó la app (el guardado o el
  // del navegador); un toque lo elige, lo guarda como Opciones y sigue a
  // la intro, que ya se pinta en ese idioma.
  obShow("idioma");
  const actual = window.SOCi18n.getLang();
  overlay.querySelectorAll(".ob-lang [data-lang]").forEach((b) => {
    const marcado = b.dataset.lang === actual;
    b.setAttribute("aria-pressed", String(marcado));
    b.classList.toggle("primary", marcado);
    b.addEventListener("click", () => {
      window.SOCi18n.setLang(b.dataset.lang);
      obShow("intro");
      q("#ob-btn-intro").focus();
    });
  });
  const marcado = overlay.querySelector('.ob-lang [aria-pressed="true"]');
  if (marcado) marcado.focus();

  await new Promise((resolve) => {
    overlay.querySelector("#ob-btn-intro").addEventListener("click", () => {
      obShow("preguntas");
      focusText(q("#ob-name"));
    });

    // Las 5 respuestas son obligatorias: el botón se habilita recién
    // con todo lleno (el server igual valida — esto es sólo UX).
    const refresh = () => {
      const a = obAnswers();
      q("#ob-btn-send").disabled = !(a.name && a.soc_experience
        && a.siem_stack && a.insecurity && a.goal);
    };
    overlay.querySelectorAll(".ob-step[data-ob-step=preguntas] input,"
      + ".ob-step[data-ob-step=preguntas] select")
      .forEach((el) => el.addEventListener("input", refresh));

    overlay.querySelector("#ob-btn-send").addEventListener("click",
      async () => {
        const err = q("#ob-error");
        err.hidden = true;
        const r = await api("/api/teacher/seed", { answers: obAnswers() });
        if (!r || !r.ok) {
          err.textContent = (r && r.error)
            || i18nT("ob.error.save");
          err.hidden = false;
          return;
        }
        q("#ob-thanks-name").textContent = obAnswers().name;
        obShow("gracias");
        overlay.querySelector("#ob-btn-done").addEventListener("click", () => {
          overlay.hidden = true;
          resolve();
        });
      });
  });
}

/* ── Splash ──────────────────────────────────────────────────────────── */

function wireSplash() {
  // "Cualquier tecla" no incluye las que el navegador usa para otra cosa:
  // F5, Ctrl+R o Alt+Tab no deberían entrar al menú.
  const enter = (ev) => {
    if (SH.screen !== "splash") return;
    if (!q("#onboarding-overlay").hidden) return;
    if (ev.type === "keydown") {
      if (ev.ctrlKey || ev.altKey || ev.metaKey) return;
      if (ev.key && ev.key.startsWith("F") && ev.key.length > 1) return;
    }
    ev.preventDefault();
    go("menu");
  };

  document.addEventListener("keydown", enter);
  q("#screen-splash").addEventListener("click", enter);
}

/* ── Intro animada: boot sequence + glitch (2026-12-01) ──────────────
 * Primera visita: el splash tipea 5 líneas de arranque (~3s), el logo
 * entra con glitch one-shot y recién entonces queda el "press". El
 * markup nace con `.is-booting` (sin destello del estado final) y acá
 * sólo se revela. Cualquier tecla/click durante la animación entra al
 * menú por el handler de wireSplash — este driver sólo deja de
 * escribir. Sin red ni assets: el texto ya está en el HTML. */
/* Texto de una línea del boot en el idioma activo: `data-boot` (no
 * data-i18n, porque applyI18n pisaría el tipeo a mitad); sin dict,
 * queda el español del markup. */
function bootText(typed) {
  const k = typed.dataset.boot;
  if (k) {
    const s = i18nT(k);
    if (s !== k) return s;
  }
  return typed.dataset.full !== undefined ? typed.dataset.full : typed.textContent;
}

function runSplashBoot() {
  const splash = q("#screen-splash");
  if (!splash || splash.hidden) return;
  const boot = q("#splash-boot");
  const lines = boot ? [...boot.querySelectorAll(".boot-line")] : [];
  if (!lines.length) return;

  // Texto original de cada línea: typeLine vacía .boot-typed para
  // tipear, y si el boot se corta a mitad (el alumno entró al menú)
  // el texto se pierde -- replaySplashBoot lo restaura desde acá al
  // volver al splash (ESC, 2026-12-09).
  for (const line of lines) {
    const typed = line.querySelector(".boot-typed");
    if (typed && typed.dataset.full === undefined) {
      typed.dataset.full = typed.textContent;
    }
  }

  // Guardia de generación: cada arranque invalida los timers del
  // anterior. Si el alumno vuelve al splash muy rápido (ESC tras una
  // tecla), un tick viejo por vencer retomaría a mitad de línea y
  // competiría con la cadena nueva.
  SH.bootGen += 1;
  const gen = SH.bootGen;

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduced) {
    // Estado final de una: sin tipeo ni glitch, sólo se retira el modo.
    lines.forEach((l) => {
      const ty = l.querySelector(".boot-typed");
      if (ty) ty.textContent = bootText(ty);
      l.classList.add("line-ok");
    });
    splash.classList.remove("is-booting");
    return;
  }

  const CHAR_MS = 13;

  const typeLine = (i) => {
    if (gen !== SH.bootGen) return; // otro arranque lo reemplazó
    if (SH.screen !== "splash") return; // entró al menú: no escribimos más
    if (i >= lines.length) {
      splash.classList.remove("is-booting");
      splash.classList.add("is-glitch");
      return;
    }
    const line = lines[i];
    const typed = line.querySelector(".boot-typed");
    const full = bootText(typed);
    typed.textContent = "";
    line.classList.add("line-live");
    let c = 0;
    const tick = () => {
      if (gen !== SH.bootGen) return;
      if (SH.screen !== "splash") return;
      c += 1;
      typed.textContent = full.slice(0, c);
      if (c < full.length) {
        setTimeout(tick, CHAR_MS + Math.floor(Math.random() * 13) - 6);
      } else {
        // si el dict llegó a mitad de la línea, cierra en el idioma activo
        typed.textContent = bootText(typed);
        line.classList.add("line-ok");
        setTimeout(() => typeLine(i + 1), 150);
      }
    };
    setTimeout(tick, i === 0 ? 260 : 40);
  };

  typeLine(0);
}

/* Re-correr la animación al volver del menú con ESC (2026-12-09,
 * pedido en revisión: "estaria bueno que muestre la animacion" --
 * cambio del diseño inicial "sin re-animar"). Resetea el splash al
 * estado de arranque: texto completo desde dataset.full, sin
 * line-ok/line-live/is-glitch, con is-booting (press oculto), y
 * arranca runSplashBoot otra vez -- tipea las ~3 s y termina con el
 * glitch del logo. Con prefers-reduced-motion, runSplashBoot salta al
 * estado final sin tipear. Los timers de una pasada anterior mueren
 * solos: o los mata SH.screen al salir, o la guardia SH.bootGen. */
function replaySplashBoot() {
  const splash = q("#screen-splash");
  if (!splash) return;
  const boot = q("#splash-boot");
  const lines = boot ? [...boot.querySelectorAll(".boot-line")] : [];
  for (const line of lines) {
    const typed = line.querySelector(".boot-typed");
    if (typed) typed.textContent = bootText(typed);
    line.classList.remove("line-ok");
    line.classList.remove("line-live");
  }
  splash.classList.remove("is-glitch");
  splash.classList.add("is-booting");
  runSplashBoot();
}

/* ── Menú ────────────────────────────────────────────────────────────── */

/* El título de un paso es su enunciado (hasta 90 caracteres). En la
   meta del menú se recorta con "…": la línea ya lleva pasos, bloques
   y bloque actual, y sin recorte un título largo la desborda. */
function clipTitle(text) {
  return text.length > 40 ? text.slice(0, 39) + "…" : text;
}

/* ── Gate de "Analizar alertas" (2026-11-23) ──────────────────────────
 * El candado bloquea de verdad: con el gate cerrado, go("monitoring")
 * no cambia de pantalla y el toast dice qué falta — mismo texto que el
 * meta del menú (gateLacks recibe el payload COMPLETO para que
 * §7veintiseis siga pineando el literal `${t.gate.…}`). El modo admin
 * TEMPORARIO que existía para revisar el módulo con el candado puesto
 * se quitó el 2026-12-13: el repo no ofrece un bypass de los gates. */

function gateLacks(t) {
  // El gate ya no cuenta PASOS: cuenta EXÁMENES (spec 2026-12-10 §6).
  // `missing` llega en texto legible desde el server ("examen de B2 sin
  // aprobar (mejor 50%, falta 70%)"), así que acá sólo se redacta para
  // el menú y para el toast: "Falta + dónde", el formato que eligió
  // §7veintiseis. El número NO se computa acá — ya viene contado.
  const missing = t.gate.missing || [];
  // Fase 1b i18n: hasta la fase 3 el server manda `missing` en
  // español, así que en inglés el candado resume por conteo — meter el
  // fragmento del server en una frase inglesa saldría mezclado. En
  // español sigue el detalle "Falta + dónde" byte a byte.
  if (missing.length && window.SOCi18n.getLang() === "en") {
    return i18nT(missing.length === 1
      ? "menu.analyze.gate.locked.one" : "menu.analyze.gate.locked.many",
      { n: missing.length });
  }
  const faltas = missing.map((m) => {
    const hit = /^(.*?) sin (rendir|aprobar)\s*(.*)$/.exec(m);
    if (!hit) return m;
    // "examen de B2 sin aprobar (mejor 50%, falta 70%)" →
    // "Falta aprobar el examen de B2 (mejor 50%, falta 70%)".
    return i18nT("menu.analyze.gate.item", {
      verb: hit[2], what: hit[1], extra: hit[3] ? ` ${hit[3]}` : "",
    });
  });
  if (!faltas.length) return i18nT("menu.analyze.gate.none");
  const mas = faltas.length > 1
    ? " " + i18nT("menu.analyze.gate.more", { n: faltas.length - 1 }) : "";
  return faltas[0] + mas + " — " + i18nT("menu.analyze.gate.dest");
}

async function refreshMenu() {
  const t = await loadPath(true);

  // Sin await: el historial de entrevista no debe demorar el menú.
  api("/api/interview/history", {}).then((h) => {
    const m = q("#menu-interview-meta");
    if (!m || !h || !h.ok) return;
    const n = h.rounds.reduce((acc, r) => acc + r.answers.length, 0);
    if (!n) {
      m.textContent = i18nT("menu.interview.meta.empty");
      return;
    }
    const rounds = h.rounds.length;
    const ans = i18nT(n === 1 ? "menu.interview.meta.answers.one"
      : "menu.interview.meta.answers.many");
    const ronda = i18nT(rounds === 1 ? "menu.interview.meta.rounds.one"
      : "menu.interview.meta.rounds.many");
    const text = i18nT("menu.interview.meta.count", {
      answers: `${n} ${ans}`, rounds: `${rounds} ${ronda}`,
    });
    // El auto-chequeo de la ÚLTIMA ronda. `progression` da 0 tanto
    // para "0%" como para "sin marcas" (self_check vacío): si la
    // ronda no se auto-chequeó, se dice "pendiente" — enseñar un 0
    // sería mentir con un número.
    const last = h.progression[h.progression.length - 1];
    const marked = h.rounds[rounds - 1].answers.some(
      (a) => a.self_check && Object.keys(a.self_check).length);
    m.textContent = text + " · " + (marked && last
      ? i18nT("menu.interview.meta.selfcheck", { rate: last.rate })
      : i18nT("menu.interview.meta.selfcheck.pending"));
  });

  // Sin await: el recuento de la organización tampoco debe demorar el
  // menú. Mismo origen que la pantalla (el motor, vía /api/edr/devices):
  // el número del menú y el de la pantalla salen de la misma query.
  api("/api/edr/devices", {}).then((r) => {
    const m = q("#menu-org-meta");
    if (!m || !r || !r.ok) return;
    const depts = new Set(r.devices.map((d) => d.department));
    const contained = r.devices.filter((d) => d.contained).length;
    m.textContent = i18nT("menu.org.meta", {
      devices: r.devices.length, depts: depts.size, contained,
    });
  });

  // Sin await: el progreso de Academia tampoco debe demorar el menú.
  // Mismo origen que el overlay (SH.academia, GET /api/academy): el
  // número del menú y el conteo de la lista salen de la misma query,
  // y cachear en SH deja el ítem 03 listo para abrir al instante.
  api("/api/academy", {}).then((r) => {
    const m = q("#menu-academia-meta");
    if (!m || !r || !r.ok || !(r.attacks || []).length) return;
    SH.academia = r;
    const c = academiaCounts();
    m.textContent = i18nT("menu.academia.meta", {
      j: c.junior, u: c.units, a: c.advanced,
    });
  });

  // Piel y tema ACTUALES. El stack y el andamiaje ya no se muestran en
  // el cartel (es sólo "SOC SIMULATOR"): viven en Opciones y en el
  // topbar de la consola. El HUD es oscuro por definición: su tema
  // efectivo es oscuro aunque la pref diga light, así que "claro" sólo
  // se muestra con el sobrio encendido.
  const oMeta = q("#menu-options-meta");
  if (oMeta) {
    const skin = window.SOCConsole.currentSkin();
    const light = skin === "sobrio"
      && document.documentElement.dataset.theme === "light";
    oMeta.textContent = `${skin === "hud" ? "Operator HUD" : i18nT("options.skin.sobrio")} · `
      + i18nT(light ? "menu.options.meta.light" : "menu.options.meta.dark");
  }

  if (!t) return;

  // El avance del menú cuenta PASOS del camino, no ejercicios: una ficha de
  // lectura y un drill de criterio también son camino recorrido.
  const meta = q("#menu-training-meta");
  const blocksDone = t.blocks.filter((b) => b.complete).length;
  const blocksReal = t.blocks.filter((b) => !b.pending).length;
  // Los exámenes de cierre entran en el meta (spec 2026-12-10 §6): es
  // el otro conteo que el alumno tiene que ver de un vistazo, porque es
  // lo que abre el modo análisis. `exams` viaja en el mismo payload.
  const exDone = (t.exams && t.exams.passed_modules) || 0;
  // El id "T0-5" no le dice nada a nadie: el título del paso (qué se
  // está por hacer), recortado para que la línea no desborde.
  meta.textContent = i18nT("menu.training.meta", {
    done: t.done, total: t.total, blocksDone, blocksReal, exDone,
  }) + (t.resume
    ? " · " + i18nT("menu.training.meta.resume", {
        block: t.resume.block, title: clipTitle(t.resume.title),
      })
    : " · " + i18nT("menu.training.meta.done"));
  if (t.done === t.total) meta.dataset.done = "1";
  else delete meta.dataset.done;

  // Distinción del examen final (>= 90%): el único badge del menú, y
  // sólo cuando está ganada — un badge apagado es ruido (mismo criterio
  // con que el resto de los metas se pinta o no).
  const badge = q("#menu-training-badge");
  const fin = t.exams && t.exams.final;
  if (badge) {
    if (fin && fin.distinction) {
      badge.hidden = false;
      badge.textContent = i18nT("menu.training.badge", { best: fin.best });
    } else {
      badge.hidden = true;
      badge.textContent = "";
    }
  }

  const item = q('.menu-item[data-go="monitoring"]');
  const aMeta = q("#menu-analyze-meta");
  if (t.gate.open) {
    delete item.dataset.locked;
    delete aMeta.dataset.locked;
    aMeta.textContent = i18nT("menu.analyze.meta.ready");
  } else {
    item.dataset.locked = "1";
    aMeta.dataset.locked = "1";
    // "Falta + dónde" (7veintiseis): el número primero, computado del
    // payload — el alumno no tiene que restar. El rango del gate (B0–B3)
    // en vez de la cadena de "y" de los cuatro títulos, y el destino:
    // el modo donde se completa está arriba, en el ítem 01. El texto es
    // gateLacks(t) para que el toast del guard diga exactamente lo mismo.
    aMeta.textContent = gateLacks(t);
  }
}

function selectMenu(index) {
  const items = qq("#menu-list .menu-item");
  if (!items.length) return;
  SH.sel = (index + items.length) % items.length;
  items.forEach((el, i) => {
    if (i === SH.sel) el.dataset.sel = "1";
    else delete el.dataset.sel;
  });
  items[SH.sel].focus({ preventScroll: true });
  // La lista es el scroller: nearest la trae a la vista si falta.
  items[SH.sel].scrollIntoView({ block: "nearest" });
}

function wireMenu() {
  // Un solo listener para todos los `data-go` del documento, incluido el
  // botón "◂" del topbar de la consola.
  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-go]");
    if (btn) go(btn.dataset.go);
  });

  // La lista es el scroller (3ª vuelta): la rueda sobre el cartel, el
  // pie o la escena no cae en ella (no es su ancestor) y no haría
  // nada. Se redirige a la lista; preventDefault evita además que la
  // pantalla intente scrollear. Sólo cuando el menú es la pantalla
  // activa (los overlays viven fuera de #screen-menu).
  q("#screen-menu").addEventListener("wheel", (ev) => {
    const list = q("#menu-list");
    if (list && !list.contains(ev.target)) {
      ev.preventDefault();
      list.scrollTop += ev.deltaY;
    }
  }, { passive: false });

  document.addEventListener("keydown", (ev) => {
    if (SH.screen === "menu") {
      // Esc vuelve al splash (2026-12-09, pedido en revisión): el cartel
      // del menú dice "ESC PARA VOLVER" y hasta acá no se cumplía --
      // el bloque hacía return antes del handler general de Escape.
      // Los overlays (chat del profesor, Academia) cortan el Escape en
      // capture phase con stopImmediatePropagation, así que con uno
      // abierto se cierra el overlay y esto nunca se entera.
      if (ev.key === "Escape") { ev.preventDefault(); go("splash"); }
      if (ev.key === "ArrowDown") { ev.preventDefault(); selectMenu(SH.sel + 1); }
      if (ev.key === "ArrowUp")   { ev.preventDefault(); selectMenu(SH.sel - 1); }
      if (ev.key === "Enter") {
        const items = qq("#menu-list .menu-item");
        if (items[SH.sel]) { ev.preventDefault(); go(items[SH.sel].dataset.go); }
      }
      return;
    }

    // Esc vuelve al menú, salvo mientras se escribe: ahí cancelaría trabajo.
    if (ev.key === "Escape" && SH.screen !== "splash") {
      const tag = (document.activeElement || {}).tagName;
      if (tag === "TEXTAREA" || tag === "INPUT") return;
      go("menu");
    }
  });
}

/* ── Opciones ────────────────────────────────────────────────────────── */

/* El stack y el andamiaje son preferencias de la UI, no del laboratorio:
 * `lab.config.yaml` sigue siendo la fuente de verdad del modo análisis.
 * Cambiar el stack acá afecta los ejercicios, que existen en los dos. */
function loadPrefs() {
  try {
    SH.stack = localStorage.getItem("soc-stack") || SH.stack;
    SH.scaffold = localStorage.getItem("soc-scaffold") || SH.scaffold;
  } catch (e) { /* navegación privada: quedan los defaults */ }
}

function savePref(key, value) {
  try { localStorage.setItem(key, value); } catch (e) { /* ídem */ }
}

/* ── Corrección con IA del examen (spec 2026-12-19 §6) ────────────────
 * Off por default: quien no la prende manda el request de siempre y el
 * server ni arma la capa. Vive en localStorage como el resto de
 * Opciones; la key sigue sólo en el disco del server. */
function examAiOn() {
  try { return localStorage.getItem("soc-exam-ai") === "on"; }
  catch (e) { return false; }
}

function choiceRow(host, options, current, onPick) {
  host.replaceChildren();
  for (const [value, label] of options) {
    const b = node("button", "opt-btn", label);
    b.type = "button";
    b.setAttribute("aria-pressed", String(value === current));
    b.addEventListener("click", () => { onPick(value); renderOptions(); });
    host.append(b);
  }
}

/* Cambió el idioma (selector de Opciones): lo pintado con i18nT en JS
 * no lo cubre applyI18n, así que la pantalla abierta se re-renderiza.
 * Se escucha en document porque el evento se despacha AHÍ sin bubbles:
 * en window nunca corría (bug de fase 1a, verificado en vivo). */
document.addEventListener("soc-lang", () => {
  if (SH.screen === "options") renderOptions();
  if (SH.screen === "menu") refreshMenu();
  // Splash: las líneas ya tipeadas (o por tipear) pasan al idioma nuevo;
  // la que se está tipeando termina en el que empezó.
  for (const ty of qq("#splash-boot .boot-typed")) {
    const line = ty.closest(".boot-line");
    if (!line.classList.contains("line-live") || line.classList.contains("line-ok")) {
      ty.textContent = bootText(ty);
    }
  }
  // Fase 2: las pantallas de analista se re-pintan con los datos ya
  // cargados (el markup lo hace applyI18n; esto es lo que sale de JS).
  if (SH.screen === "analyze") window.SOCConsole.repaint();
  // Las alertas traen contenido traducido: se vuelven a pedir con X-Lang.
  if (SH.screen === "monitoring") openMonitoring();
  if (!q("#playbook-overlay").hidden && PB.current) loadPlaybookNode(PB.current.id);
  // Fase 3.5: Entrevista y selector «Revisar:» se repintan con los
  // datos ya cargados. Una ronda en curso NO se re-renderiza: perder
  // lo escrito en el textarea es peor que esperar al próximo render.
  // El panel lateral se llena una sola vez por pantalla, así que el
  // reset va SIEMPRE (aunque la Entrevista no esté abierta: al volver,
  // openInterview vuelve a pedirlo).
  IV.sideDone = false;
  if (SH.screen === "interview") {
    ivFillSide();
    const active = q(".iv-nav-item[aria-current]");
    const t = active ? active.dataset.iv : "single";
    if (t === "review") ivRenderReview();
    if (t === "rubric") ivRenderRubric();
  }
  if (TEACHER.reviewListLoaded) fillTeacherReviewSelect();
  // Fase 5: con el diccionario nuevo, la pantalla abierta se re-renderiza
  // (applyI18n cubre el markup; esto es lo que sale de JS).
  if (SH.screen === "org") repaintOrg();
  if (SH.screen === "training") {
    if (SH.step) openStep(SH.step.kind, SH.step.id, SH.step.block, true);
    // re-pide el camino con X-Lang: el motivo del candado viene del server
    else loadPath(true);
  }
  if (SH.screen === "exam") renderExam();
  // Fichas y rúbrica de entrevista vienen traducidas del server y quedan
  // en caché: se vuelven a pedir (abiertas) o se olvidan (cerradas).
  if (refOpen()) loadReference().then((ok) => { if (ok) renderReference(); });
  else SH.ref = null;
  IV.rubric = null;
  // El catálogo de la Academia trae contenido traducido (academy.en.yaml):
  // abierto, se vuelve a pedir con el idioma nuevo; cerrado, se olvida y
  // la próxima apertura lo pide.
  if (!q("#academia-overlay").hidden) {
    api("/api/academy").then(async (r) => {
      if (r && r.ok) SH.academia = r;
      if (SH.mixed) {
        const m = await api("/api/academy/mixed", {});
        if (m && m.ok) SH.mixed = m;
      }
      if (q("#academia-overlay").hidden) return;
      if (ACADEMIA.id) renderAcademiaDetail(ACADEMIA.id);
      else if (MIXED.kind) renderMixed(MIXED.kind, MIXED.idx);
      else renderAcademiaList();
    });
  } else {
    SH.academia = null;
  }
  if (q("#ac-notes") && !q("#ac-notes").hidden) {
    const ataque = (((SH.academia || {}).attacks) || [])
      .find((a) => a.id === ACADEMIA.id);
    if (ataque) renderAcademiaNotesPager(ataque);
  }
  if (UPDING.opts && q("#updating-msg") && !q("#updating-overlay").hidden) {
    setUpdating(UPDING.opts);
  }
});

function renderOptions() {
  /* Idioma de la interfaz (spec i18n 2026-12-21): setLang repinta todo
   * lo marcado con data-i18n y persiste en localStorage (soc-lang). */
  choiceRow(q("#opt-lang"),
    [["es", "Español"], ["en", "English"]],   // i18n-ok: cada idioma en su nombre
    window.SOCi18n.getLang(),
    (v) => window.SOCi18n.setLang(v));

  choiceRow(q("#opt-stack"),
    [["kql", "KQL · Defender"], ["spl", "SPL · Splunk"]],
    SH.stack,
    (v) => { SH.stack = v; savePref("soc-stack", v); SH.track = null; });

  choiceRow(q("#opt-skin"),
    [["hud", "Operator HUD"], ["sobrio", i18nT("options.skin.sobrio")]],
    window.SOCConsole.currentSkin(),
    (v) => window.SOCConsole.applySkin(v));

  const theme = document.documentElement.dataset.theme || "dark";
  choiceRow(q("#opt-theme"),
    [["dark", i18nT("options.theme.dark")], ["light", i18nT("options.theme.light")]],
    theme,
    (v) => {
      document.documentElement.dataset.theme = v;
      savePref("soc-theme", v);
    });

  choiceRow(q("#opt-scaffold"),
    [["S3", i18nT("options.scaffold.s3")], ["S2", i18nT("options.scaffold.s2")],
     ["S1", i18nT("options.scaffold.s1")], ["S0", i18nT("options.scaffold.s0")]],
    SH.scaffold,
    (v) => { SH.scaffold = v; savePref("soc-scaffold", v); });

  /* Gráficos de la organización: solo táctil, y por dispositivo (localStorage,
   * nunca progress/: el export del progreso no se lleva la elección de la PC al
   * celular). Default «Ahorro». org-building.js lee la misma clave al crear el
   * edificio y escucha `soc-org-gfx` para cambiarlo en vivo. */
  const gfxSec = q("#opt-gfx-section");
  const touch = document.documentElement.classList.contains("is-touch");
  gfxSec.hidden = !touch;
  if (touch) {
    let gfx = "ahorro";
    try { gfx = localStorage.getItem("soc-org-gfx") === "alto" ? "alto" : "ahorro"; } catch (e) { /* default */ }
    choiceRow(q("#opt-gfx"),
      [["alto", i18nT("options.gfx.alto")], ["ahorro", i18nT("options.gfx.ahorro")]],
      gfx,
      (v) => {
        savePref("soc-org-gfx", v);
        document.dispatchEvent(new CustomEvent("soc-org-gfx", { detail: v }));
      });
  }

  const note = q("#opt-note");
  note.textContent = window.SOCConsole.currentSkin() === "hud"
    ? i18nT("options.note.hud")
    : i18nT("options.note.sobrio");

  /* Corrección con IA del examen: off por default (spec 2026-12-19 §6).
   * Al prenderla se avisa que usa la key configurada y que el piso sin
   * IA sigue vigente. */
  choiceRow(q("#opt-exam-ai"),
    [["off", i18nT("options.examai.off")], ["on", i18nT("options.examai.on")]],
    examAiOn() ? "on" : "off",
    (v) => {
      savePref("soc-exam-ai", v);
      if (v === "on") {
        window.SOCConsole.toast(i18nT("options.examai.toast"));
      }
    });

  renderAICredentials();
  renderAIPrefs();
  renderProgressProfile();
}

/* Las API keys del profesor de IA viven en disco (progress/<usuario>/),
 * no en localStorage como el resto de Opciones -- las necesita el
 * BACKEND para llamar al proveedor, no el navegador. Por eso esto pega
 * contra el servidor en vez de leer una preferencia local, y por eso
 * `status()` nunca devuelve la key completa: el input se limpia después
 * de guardar y el placeholder muestra, como mucho, la versión enmascarada. */
const AI_PROVIDERS = [
  ["groq", "Groq"],
  ["gemini", "Google Gemini"],
  ["openrouter", "OpenRouter"],
  ["anthropic", "Anthropic Claude"],
];

async function renderAICredentials() {
  const host = q("#cred-list");
  if (!host) return;
  const r = await api("/api/options/ai-status", {});
  const providers = r.ok ? r.providers : {};
  host.replaceChildren();
  for (const [id, label] of AI_PROVIDERS) {
    const info = providers[id] || { configured: false, preview: null };
    const row = node("div", "cred-row");
    row.append(node("span", "cred-label", label));

    const input = document.createElement("input");
    input.type = "password";
    input.className = "cred-input";
    input.autocomplete = "off";
    input.placeholder = info.configured ? info.preview
      : i18nT("options.cred.placeholder");
    input.dataset.provider = id;
    row.append(input);

    const save = node("button", "small ghost cred-save",
                      i18nT("options.cred.save"));
    save.type = "button";
    save.dataset.provider = id;
    row.append(save);

    // Quitar sólo donde ya hay una key guardada (pedido en revisión,
    // 2026-12-09): sin key no hay nada que quitar, así que el botón
    // ni siquiera se crea -- no es un botón deshabilitado. Va DESPUÉS
    // del status: .cred-row es un grid y el status vive en la columna
    // fija de 180px (ver sync JS<->CSS en test_options_ai_http.py).
    row.append(node("span", "cred-status",
      info.configured
        ? i18nT("options.cred.configured", { preview: info.preview })
        : i18nT("options.cred.unconfigured")));

    if (info.configured) {
      const rm = node("button", "small ghost cred-remove",
                      i18nT("options.cred.remove"));
      rm.type = "button";
      rm.dataset.provider = id;
      row.append(rm);
    }
    host.append(row);
  }
}

/* Perfil de aprendizaje -- sección "Progreso" de Opciones (docs/
 * superpowers/specs/2026-11-05-perfil-aprendizaje-design.md §6). Solo
 * lectura: se reconstruye entera en cada apertura de Opciones, no hay
 * nada que el usuario configure acá. */
function _progLevel(pct) {
  if (pct >= 70) return "alta";
  if (pct >= 40) return "media";
  return "baja";
}

const PROG_TREND_ARROW = { up: "↑", down: "↓", flat: "·" };

async function renderProgressProfile() {
  const host = q("#progress-profile");
  if (!host) return;
  const r = await api("/api/progress/profile", {});
  host.replaceChildren();
  if (!r.ok) {
    // Hallazgo Important #6 de la revisión final: antes esto caía en el
    // mismo mensaje que "cero casos cerrados" -- un error de verdad se
    // disfrazaba de estado vacío normal.
    host.append(node("p", "prog-empty",
      i18nT("options.progress.load.error")));
    return;
  }

  // El estado vacío de "ningún caso cerrado" es solo de la Señal A (las
  // barras) -- la Señal B (temas del chat) puede tener datos aunque
  // todavía no se haya cerrado ningún caso, que es justo el estado real
  // de alguien recién empezando (hallazgo Important #6).
  if (r.summary && r.summary.cases_closed === 0) {
    host.append(node("p", "prog-empty", i18nT("options.progress.empty")));
  } else {
    const dimsTitle = node("p", "prog-section-title",
                           i18nT("options.progress.dims"));
    host.append(dimsTitle);
    const dims = node("div", "prog-dims");
    for (const d of (r.dimensions || [])) {
      const row = node("div", "prog-dim-row");
      row.append(node("span", "prog-dim-name", d.name));
      const track = node("span", "prog-bar");
      const fill = node("span", "prog-bar-fill");
      if (d.pct === null) {
        fill.style.width = "0%";
      } else {
        fill.style.width = `${d.pct}%`;
        fill.dataset.level = _progLevel(d.pct);
      }
      track.append(fill);
      row.append(track);
      row.append(node("span", "prog-dim-pct", d.pct === null ? "—" : `${d.pct}%`));
      const trend = node("span", "prog-dim-trend",
        d.trend ? PROG_TREND_ARROW[d.trend] : "");
      if (d.trend) trend.dataset.trend = d.trend;
      row.append(trend);
      dims.append(row);
    }
    host.append(dims);
  }

  // Señal B (temas del chat): independiente del estado de la Señal A --
  // alguien puede estar chateando con el profesor sin haber cerrado
  // ningún caso todavía (hallazgo Important #6).
  const topics = r.topics || {};
  const topicLabels = r.topic_labels || {};
  const topicEntries = Object.entries(topics).sort((a, b) => b[1] - a[1]);
  if (topicEntries.length) {
    host.append(node("p", "prog-section-title",
      i18nT("options.progress.topics")));
    const topicsHost = node("div", "prog-topics");
    const maxN = topicEntries[0][1];
    for (const [cat, n] of topicEntries) {
      const row = node("div", "prog-topic-row");
      row.append(node("span", "prog-topic-name", topicLabels[cat] || cat));
      const track = node("span", "prog-topic-track");
      const fill = node("span", "prog-topic-fill");
      fill.style.width = `${Math.round((n / maxN) * 100)}%`;
      track.append(fill);
      row.append(track);
      row.append(node("span", "prog-topic-n", String(n)));
      topicsHost.append(row);
    }
    host.append(topicsHost);
  }
}

function wireAICredentials() {
  const host = q("#cred-list");
  if (!host) return;
  host.addEventListener("click", async (ev) => {
    const rm = ev.target.closest(".cred-remove");
    if (rm) {
      await removeAICredential(rm.dataset.provider);
      return;
    }
    const btn = ev.target.closest(".cred-save");
    if (!btn) return;
    const provider = btn.dataset.provider;
    const input = host.querySelector(`input[data-provider="${provider}"]`);
    const key = input.value;
    const r = await api("/api/options/ai-save", { provider, key });
    if (!r.ok) {
      window.SOCConsole.toast(r.error || i18nT("options.cred.save.error"),
                              true);
      return;
    }
    window.SOCConsole.toast(key ? i18nT("options.cred.saved")
                            : i18nT("options.cred.deleted"));
    renderAICredentials();
  });
}

/* ── Progreso entre dispositivos (versión móvil, 2026-12-14) ────────────
 * Exportar baja un .zip con el progreso; Importar lo reemplaza tras un
 * diálogo que dice qué se va a pisar. Las API keys no viajan (lo
 * garantiza el server, acá solo se avisa).
 *
 * Los mensajes del server pueden traer nombres de archivo elegidos por
 * quien armó el zip (`<`, `>`): TODO texto que viene del server va con
 * textContent, jamás por innerHTML. hudConfirm ya hace lo mismo con su
 * `message` (textContent), así que el cuerpo del diálogo es texto plano. */

const PLATFORM_LABELS = {
  windows: "PC (Windows)",
  // Android es clave del diccionario: se traduce con i18nT abajo.
  // "PC (Windows)" no lo es, y el fallback del motor lo devuelve tal
  // cual (último recurso = la clave, que acá es el propio texto).
  android: "options.transfer.platform.android",
};

function setProgressStatus(text, isError) {
  const el = q("#opt-progress-status");
  if (!el) return;
  el.textContent = text || "";
  if (isError) el.dataset.state = "error";
  else if (text) el.dataset.state = "ok";
  else delete el.dataset.state;
}

function setProgressBusy(busy) {
  for (const id of ["#opt-progress-export", "#opt-progress-import"]) {
    const b = q(id);
    if (b) b.disabled = !!busy;
  }
}

/* `readAsDataURL` devuelve "data:<mime>;base64,<datos>": el server espera
 * solo los datos, en base64 plano y sin saltos de línea (b64decode con
 * validate=True). */
function readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onerror = () => reject(fr.error || new Error("lectura fallida"));
    fr.onload = () => {
      const url = String(fr.result || "");
      resolve(url.slice(url.indexOf(",") + 1));
    };
    fr.readAsDataURL(file);
  });
}

function b64ToBlob(b64, mime) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], { type: mime });
}

async function exportProgress() {
  setProgressBusy(true);
  setProgressStatus(i18nT("options.transfer.preparing"));
  try {
    const r = await api("/api/progress/export", {});
    if (!r.ok) {
      setProgressStatus(r.error || i18nT("options.transfer.export.error"),
                        true);
      return;
    }
    const url = URL.createObjectURL(b64ToBlob(r.zip_b64, "application/zip"));
    const a = document.createElement("a");
    a.href = url;
    a.download = r.filename;
    a.hidden = true;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    setProgressStatus(i18nT("options.transfer.exported",
                            { file: r.filename }));
  } catch (e) {
    setProgressStatus(i18nT("options.transfer.export.fail",
                            { msg: e.message }), true);
  } finally {
    setProgressBusy(false);
  }
}

let progressTransferBusy = false;
let progressReloading = false;
const IMPORT_MSG_KEY = "soc-import-msg";

async function importProgress(file) {
  // Un solo import a la vez: los botones se deshabilitan, pero un
  // `change` del input puede llegar igual (arrastre, automatización).
  if (progressTransferBusy) return;
  progressTransferBusy = true;
  setProgressBusy(true);
  setProgressStatus(i18nT("options.transfer.reading"));
  try {
    const zip_b64 = await readFileAsBase64(file);

    const info = await api("/api/progress/inspect", { zip_b64 });
    if (!info.ok) {
      setProgressStatus(info.error || i18nT("options.transfer.invalid.file"),
                        true);
      return;
    }

    // El server anida el resumen en `summary` y manda `cases` como la
    // LISTA de ids de caso (no un conteo): se cuenta acá.
    const sum = info.summary || info;
    const nCases = Array.isArray(sum.cases) ? sum.cases.length
      : (Number(sum.cases) || 0);
    const nExams = Number(sum.exams_passed) || 0;
    // created_at y platform pueden venir vacíos en el manifest: lo que falta
    // se omite (sin "(, PC)" ni "(undefined)").
    const created = String(sum.created_at || "");
    const when = new Date(created);
    const whenText = !created ? ""
      : (Number.isNaN(when.getTime())
        ? created : when.toLocaleString(window.SOCi18n.getLang()));
    const platText = sum.platform
      ? i18nT(PLATFORM_LABELS[sum.platform] || String(sum.platform)) : "";
    const origin = [whenText, platText].filter(Boolean).join(", ");
    // Plurales según el idioma: el mismo patrón que el resto de la UI.
    const casos = i18nT(nCases === 1
      ? "options.transfer.case.one" : "options.transfer.case.many");
    const exams = i18nT(nExams === 1
      ? "options.transfer.exam.one" : "options.transfer.exam.many");
    const aprob = i18nT(nExams === 1
      ? "options.transfer.aprob.one" : "options.transfer.aprob.many");
    let message = i18nT("options.transfer.confirm.msg", {
      origin: origin ? ` (${origin})` : "",
      n: nCases, casos, examsN: nExams, exams, aprob,
    });
    if (!nCases && !nExams) {
      // Espacio y no "\n": .hud-confirm-msg colapsa los saltos de línea.
      message += " " + i18nT("options.transfer.empty.warn");
    }
    const ok = await hudConfirm({
      eyebrow: i18nT("ui.confirm.eyebrow"),
      title: i18nT("options.transfer.confirm.title"),
      subtitle: i18nT("options.transfer.confirm.subtitle"),
      message,
      confirmLabel: i18nT("options.transfer.confirm.ok"),
      cancelLabel: i18nT("ui.cancel"),
    });
    if (!ok) {
      setProgressStatus(i18nT("options.transfer.cancelled"));
      return;
    }

    setProgressStatus(i18nT("options.transfer.importing"));
    const r = await api("/api/progress/import", { zip_b64, confirm: true });
    if (!r.ok) {
      setProgressStatus(r.error || i18nT("options.transfer.import.error"),
                        true);
      return;
    }

    // Desde acá el server ya respondió ok:true: NINGÚN camino puede
    // reportar un fallo (el progreso YA se reemplazó). Se recarga la
    // página entera: console.js arranca una sola vez y cachea su estado
    // y su DOM, así que un informe abierto en el modo análisis podría
    // pisar con su texto viejo el informe recién importado al guardar.
    // El mensaje sobrevive al reload vía sessionStorage (ver
    // showImportMessage, que lo lee en bootShell).
    progressReloading = true;
    try {
      sessionStorage.setItem(IMPORT_MSG_KEY,
        i18nT("options.transfer.done", { backup: r.backup }));
    } catch (e) { /* sin sessionStorage: igual se recarga */ }
    location.reload();
    return;
  } catch (e) {
    setProgressStatus(i18nT("options.transfer.import.fail",
                            { msg: e.message }), true);
  } finally {
    // Con el reload en curso los botones quedan bloqueados.
    if (!progressReloading) {
      progressTransferBusy = false;
      setProgressBusy(false);
    }
  }
}

/* Mensaje de un import exitoso: se guarda antes del reload y se muestra
 * al arrancar. Texto del propio cliente (el nombre del backup lo genera
 * el server con fecha), va con textContent igual. */
function showImportMessage() {
  let msg = null;
  try {
    msg = sessionStorage.getItem(IMPORT_MSG_KEY);
    sessionStorage.removeItem(IMPORT_MSG_KEY);
  } catch (e) { return; }
  if (!msg) return;
  setProgressStatus(msg);
  window.SOCConsole.toast(msg);
}

function wireProgressTransfer() {
  const exp = q("#opt-progress-export");
  const imp = q("#opt-progress-import");
  const file = q("#opt-progress-file");
  if (!exp || !imp || !file) return;
  exp.addEventListener("click", exportProgress);
  imp.addEventListener("click", () => file.click());
  file.addEventListener("change", async () => {
    const f = file.files && file.files[0];
    // Se limpia ya, no al final: elegir el MISMO archivo dos veces tiene
    // que volver a disparar `change`.
    file.value = "";
    if (!f) return;
    await importProgress(f);
  });
}

/* Quitar una API key guardada (pedido en revisión, 2026-12-09). El borrado
 * del lado servidor YA existía: /api/options/ai-save con `key: ""` hace
 * `ai_credentials.save_key` → `data.pop(provider)` (verificado en la
 * sección 5 de test_options_ai_http.py). Todo lo nuevo es lo que rodea
 * al click:
 *
 *  - confirmación con hudConfirm (mismo componente que "Eliminar
 *    correo"): borrar una key es irreversible hasta volver a pegarla;
 *  - el reseteo de las áreas que usaban ese proveedor: si no, el
 *    selector seguiría mostrando "Claude" mientras `chat_with_fallback`
 *    se saltea al proveedor sin key y responde la cadena gratuita --
 *    una mentira visual. Vuelven a "Automático (gratis)";
 *  - el aviso en el toast, para que el reseteo no pase inadvertido. */
async function removeAICredential(provider) {
  const label = (AI_PROVIDERS.find((p) => p[0] === provider)
                 || [provider, provider])[1];
  // Se cuentan ANTES del diálogo: el mensaje tiene que decirle al
  // usuario cuántas áreas se van a resetear.
  const areas = AI_PREF_AREAS.filter(([area]) => {
    const p = aiPref(area);
    return !!(p && p.provider === provider);
  });

  const ok = await hudConfirm({
    eyebrow: i18nT("ui.confirm.eyebrow"),
    title: i18nT("options.cred.remove.title"),
    subtitle: label,
    message: areas.length
      ? i18nT("options.cred.remove.msg1", { auto: i18nT("options.ai.auto") })
      : i18nT("options.cred.remove.msg2"),
    rows: [[i18nT("options.cred.provider"), label],
           [i18nT("options.cred.areas"),
            areas.length ? String(areas.length) : i18nT("options.cred.none")]],
    confirmLabel: i18nT("options.cred.remove"),
    cancelLabel: i18nT("ui.cancel"),
  });
  if (!ok) return;

  const r = await api("/api/options/ai-save", { provider, key: "" });
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("options.cred.remove.error"),
                            true);
    return;
  }

  for (const [area] of areas) saveAiPref(area, null);

  let msg = i18nT("options.cred.removed", { provider: label });
  if (areas.length) {
    msg += " " + i18nT("options.cred.reset", { n: areas.length });
  }
  window.SOCConsole.toast(msg);
  renderAICredentials();
  renderAIPrefs(); // los selectores de Personalización también cambian
}

/* ── Personalización de modelos (sub-proyecto A, spec 2026-12-08-
 * proveedor-anthropic-por-area-design.md §7) ─────────────────────────
 * Un selector POR ÁREA en Opciones: "Claude como mi profesor, lo otro
 * con la versión gratuita". Tres áreas independientes, todas arrancan
 * en `auto` (orden gratuito actual) -- quien no toca nada no cambia
 * nada. La preferencia vive en localStorage (patrón "el resto de
 * Opciones"), viaja por request como `ai_pref` y el SERVER la valida
 * con `teacher_client.sanitize_ai_pref`: acá sólo se serializa. */
const AI_PREF_KEY = "soc-ai-pref";

const AI_PREF_AREAS = [
  ["teacher", "options.aipref.area.teacher"],
  ["interview", "options.aipref.area.interview"],
  ["report", "options.aipref.area.report"],
];

const AI_PREF_PROVIDER_OPTS = [
  ["auto", "options.ai.auto"],   // se pinta con i18nT (ver abajo)
  ["groq", "Groq"],
  ["gemini", "Google Gemini"],
  ["openrouter", "OpenRouter"],
  ["anthropic", "Anthropic Claude"],
];

/* Los 4 modelos oficiales de la skill `claude-api` (tabla cacheada
 * 2026-11-03): [id, clave i18n de la etiqueta con precios, effort
 * default, clave i18n de la nota]. Los precios van a la vista en cada
 * opción -- pedido en revisión: "que cada uno especifique que gasta
 * más tokens en caso de opus". `Recomendado` es Opus 5.5 (default del
 * proveedor), sin degradar al resto por costo: la decisión es del
 * usuario. Las etiquetas se traducen con i18nT en renderAIPrefs. */
const ANTHROPIC_MODELS = [
  ["claude-opus-5-5", "options.model.opus", "medium",
    "options.model.opus.note"],
  ["claude-sonnet-5-5", "options.model.sonnet55", "high",
    "options.model.sonnet55.note"],
  ["claude-sonnet-5", "options.model.sonnet5", "high",
    "options.model.sonnet5.note"],
  ["claude-haiku-5-5", "options.model.haiku", "medium",
    "options.model.haiku.note"],
];

/* output_config.effort (GA): low..max, con etiqueta i18n. */
const ANTHROPIC_EFFORTS = [
  ["low", "options.effort.low"],
  ["medium", "options.effort.medium"],
  ["high", "options.effort.high"],
  ["xhigh", "options.effort.xhigh"],
  ["max", "options.effort.max"],
];

/* Lee la preferencia de un área. Devuelve null (auto) ante cualquier
 * cosa rara: localStorage corrupto o de otra versión -- el request
 * manda `ai_pref: null` y el server degrada a default igual. */
function aiPref(area) {
  try {
    const all = JSON.parse(localStorage.getItem(AI_PREF_KEY) || "{}");
    const p = all && all[area];
    return (p && typeof p === "object" && p.provider) ? p : null;
  } catch (e) { return null; }
}

function saveAiPref(area, value) {
  try {
    const all = JSON.parse(localStorage.getItem(AI_PREF_KEY) || "{}");
    if (value) all[area] = value; else delete all[area];
    localStorage.setItem(AI_PREF_KEY, JSON.stringify(all));
  } catch (e) { /* navegación privada: queda en memoria, sin persistir */ }
}

/* console.js carga ANTES que shell.js (index.html), así que el objeto
 * SOCConsole ya existe acá y le sumamos el lector de preferencias: el
 * refinamiento de prosa del informe (área `report`) vive en el otro
 * archivo y lee la suya con window.SOCConsole.aiPref("report"). */
window.SOCConsole.aiPref = aiPref;

/* Reconstruye el bloque entero en cada cambio (mismo patrón que
 * renderOptions): así los sub-controles de Anthropic no necesitan
 * togglear `hidden` -- la trampa #20 (una clase con `display` pisa al
 * [hidden] del UA) queda fuera de escena. */
async function renderAIPrefs() {
  const host = q("#aipref-list");
  if (!host) return;
  const r = await api("/api/options/ai-status", {});
  const providers = r.ok ? r.providers : {};
  const anthropicReady = !!((providers.anthropic || {}).configured);
  host.replaceChildren();

  for (const [area, label] of AI_PREF_AREAS) {
    const pref = aiPref(area) || { provider: "auto" };
    const wrap = node("div", "aipref-area");
    const row = node("div", "aipref-row");
    row.append(node("span", "aipref-label", i18nT(label)));

    const sel = document.createElement("select");
    sel.className = "aipref-select";
    for (const [v, l] of AI_PREF_PROVIDER_OPTS) {
      const o = document.createElement("option");
      o.value = v;
      // "Automático (gratis)" es el único label traducido: el resto
      // son marcas (Groq, Gemini…), idénticas en ambos idiomas.
      o.textContent = v === "auto" ? i18nT("options.ai.auto") : l;
      sel.append(o);
    }
    sel.value = pref.provider || "auto";
    sel.addEventListener("change", () => {
      const provider = sel.value;
      if (provider === "auto") saveAiPref(area, null);
      else if (provider === "anthropic") {
        const m = ANTHROPIC_MODELS[0];
        saveAiPref(area, { provider, model: m[0], effort: m[2] });
      } else saveAiPref(area, { provider });
      renderAIPrefs();
    });
    row.append(sel);
    wrap.append(row);

    if ((pref.provider) === "anthropic") {
      const sub = node("div", "aipref-sub");

      const mRow = node("div", "aipref-row");
      mRow.append(node("span", "aipref-label", i18nT("options.aipref.model")));
      const mSel = document.createElement("select");
      mSel.className = "aipref-select";
      for (const [id, mLabel] of ANTHROPIC_MODELS) {
        const o = document.createElement("option");
        o.value = id;
        o.textContent = i18nT(mLabel);
        mSel.append(o);
      }
      mSel.value = ANTHROPIC_MODELS.some((m) => m[0] === pref.model)
        ? pref.model : ANTHROPIC_MODELS[0][0];
      mSel.addEventListener("change", () => {
        const def = ANTHROPIC_MODELS.find((m) => m[0] === mSel.value);
        saveAiPref(area, { provider: "anthropic", model: mSel.value,
                           effort: def ? def[2] : "medium" });
        renderAIPrefs();
      });
      mRow.append(mSel);
      sub.append(mRow);

      const eRow = node("div", "aipref-row");
      eRow.append(node("span", "aipref-label", i18nT("options.aipref.effort")));
      const eSel = document.createElement("select");
      eSel.className = "aipref-select";
      for (const [v, l] of ANTHROPIC_EFFORTS) {
        const o = document.createElement("option");
        o.value = v;
        o.textContent = i18nT(l);
        eSel.append(o);
      }
      eSel.value = ANTHROPIC_EFFORTS.some((e2) => e2[0] === pref.effort)
        ? pref.effort : "medium";
      eSel.addEventListener("change", () => {
        saveAiPref(area, { provider: "anthropic",
                           model: mSel.value, effort: eSel.value });
      });
      eRow.append(eSel);
      sub.append(eRow);

      const cur = ANTHROPIC_MODELS.find((m) => m[0] === mSel.value)
        || ANTHROPIC_MODELS[0];
      sub.append(node("p", "aipref-note", i18nT(cur[3])));
      if (!anthropicReady) {
        sub.append(node("p", "aipref-warn", i18nT("options.aipref.warn")));
      }
      wrap.append(sub);
    }
    host.append(wrap);
  }
}

/* ── Entrenamiento: el mapa del camino ───────────────────────────────── */

/* EL CAMINO NO SON LOS NIVELES, y la distinción tiene consecuencias en la
 * pantalla. T0/T1/T2 siguen existiendo —son la dificultad del ejercicio, y es
 * lo que el motor y el puente de errores entienden— pero lo que se NAVEGA son
 * seis bloques, cada uno con una pregunta que responde.
 *
 * Un bloque mezcla cosas de distinta naturaleza a propósito: el bloque 4
 * arranca con una ficha de lectura, sigue con tres drills de criterio y
 * termina con casos de escalado. Por eso el mapa tiene que decir de un
 * vistazo QUÉ ES cada paso: leer una ficha y decidir un escalado no se
 * preparan igual. */

async function loadPath(quiet) {
  const t = await api("/api/training/blocks", { stack: SH.stack });
  if (!t.ok) {
    if (!quiet) {
      window.SOCConsole.toast(t.error || i18nT("tr.load.fail"), true);
    }
    return null;
  }
  SH.path = t;
  renderPath();
  return t;
}

function renderPath() {
  const t = SH.path;
  if (!t) return;

  const blocksDone = t.blocks.filter((b) => b.complete).length;
  const blocksReal = t.blocks.filter((b) => !b.pending).length;
  q("#tr-progress").textContent =
    i18nT("tr.progress", { done: t.done, total: t.total, bd: blocksDone, br: blocksReal });

  const map = q("#tr-map");
  map.replaceChildren();
  // El acordeón necesita saber qué bloque abrir antes de dibujar los boxes,
  // porque blockBox lo consulta. Si openBlock es null (primera carga de la
  // pantalla), se decide acá: el bloque del paso activo, o el primer bloque
  // incompleto — así el alumno no arranca con los seis colapsados y tiene que
  // adivinar dónde sigue.
  if (SH.openBlock === null) {
    SH.openBlock = (SH.step && SH.step.block)
      || (SH.path.resume && SH.path.resume.block)
      || (t.blocks.find((b) => !b.complete && !b.pending) || t.blocks[0] || {}).id
      || "";
  }
  for (const block of t.blocks) map.append(blockBox(block));

  // El examen final no es un bloque (no tiene ítems ni acordeón), pero
  // es lo que abre Analizar alertas: se pinta al FINAL del mapa, como el
  // cierre del camino. Sin `final_exam` en el payload no hay nada que
  // mostrar y no se pinta nada (mismo criterio que examRow).
  const finalRow = examRow({ id: "final", exam: t.final_exam });
  if (finalRow) map.append(finalRow);
}

function blockBox(block) {
  const box = node("div", "tr-block");
  if (block.complete) box.dataset.complete = "1";
  if (block.pending) box.dataset.pending = "1";
  // El acordeón: solo el bloque abierto muestra su cuerpo. Los demás quedan
  // colapsados en su encabezado, que es lo que baja el mapa de una lista
  // interminable a un vistazo de seis tramos.
  const isOpen = SH.openBlock === block.id;
  if (isOpen) box.dataset.open = "1";

  // El encabezado es un botón: abrir/cerrar el bloque es una acción, y tiene
  // que ser clicable y navegable por teclado como tal.
  const head = node("button", "tr-block-h");
  head.type = "button";
  head.setAttribute("aria-expanded", String(isOpen));
  head.append(node("span", "tr-block-k", block.id));
  head.append(node("span", "tr-block-t", block.title));

  // Mini-barra de avance en el encabezado: es lo que convierte a los seis
  // bloques colapsados en un camino escaneable de un vistazo, no una lista
  // de títulos sueltos.
  const bar = node("span", "tr-bar-mini");
  const fill = node("span", "tr-bar-mini-fill");
  fill.style.width = block.total
    ? `${Math.round((block.done / block.total) * 100)}%` : "0%";
  bar.append(fill);
  head.append(bar);

  head.append(node("span", "tr-block-n",
    block.pending ? i18nT("tr.block.unbuilt") : `${block.done}/${block.total}`));

  // Gate A (spec 2026-12-10 §6): un bloque encadenado viaja con candado
  // y con el MOTIVO — el alumno tiene que poder leer qué falta, no
  // adivinarlo.
  if (block.locked) {
    head.setAttribute("data-locked", "1");
    head.append(node("span", "tr-block-lock", "🔒"));
  }
  // El chevron gira al abrir: sin él, no hay señal de que el header es
  // expandible más allá del cursor.
  head.append(node("span", "tr-block-chev"));
  head.addEventListener("click", () => {
    if (block.locked) {
      window.SOCConsole.toast(block.reason || i18nT("tr.block.chained"), true);
      return;
    }
    toggleBlock(block.id);
  });
  box.append(head);

  // Cerrado: el bloque es solo su encabezado. Devolvemos ya, sin construir
  // el cuerpo — no se paga el costo de 13 botones que nadie ve.
  if (!isOpen) return box;

  // La pregunta que responde el bloque. Es lo que lo vuelve un tramo del
  // camino y no una carpeta de ejercicios.
  box.append(node("p", "tr-block-q", block.question));

  if (block.pending) {
    // Un bloque pendiente se MUESTRA, apagado y con su nota. Esconderlo haría
    // creer que el camino termina antes de donde termina.
    const note = node("p", "tr-block-note");
    note.innerHTML = mdLite(block.note || i18nT("tr.note.unbuilt"));
    box.append(note);
    return box;
  }

  const items = node("div", "tr-items");
  for (const it of block.items) items.append(stepButton(it, block));
  box.append(items);

  if (block.note) {
    const note = node("p", "tr-block-note");
    note.innerHTML = mdLite(block.note);
    box.append(note);
  }

  // La fila de examen va DESPUÉS de todo el contenido del bloque: es el
  // cierre del tramo, no un paso más del camino. Bloques `pending` no
  // llegan acá (ya salieron arriba) — no tienen examen ni gatean.
  const fila = examRow(block);
  if (fila) box.append(fila);
  return box;
}

/* La fila de examen dentro del bloque (spec 2026-12-10 §5). Cuatro
 * estados, todos legibles en texto — el color nunca es la única señal:
 *   aprobado    → verde, "aprobado · mejor N%"
 *   desaprobado → ámbar, "desaprobado · mejor N%" + reintento activo
 *   pendiente   → botón activo "rendir"
 *   no habilitado → apagado con el `reason` del gate (un bloque
 *                   incompleto no rinde examen)
 * `block.exam` es None sólo si el server no mandó notas: sin datos no
 * se pinta nada, porque cualquier estado que se muestre sería mentira. */
function examRow(block) {
  const st = block.exam;
  if (!st) return null;

  const final = block.id === "final";
  const row = node("div", "tr-exam-row");
  const label = node("span", "tr-exam-label",
    final ? i18nT("tr.exam.final.label") : i18nT("tr.exam.of", { id: block.id }));

  const btn = node("button", "tr-exam-btn");
  btn.type = "button";
  let estado = "rendir";
  if (!st.available) {
    estado = "bloqueado";
    btn.disabled = true;
    btn.textContent = st.reason || i18nT("tr.exam.locked.short");
    row.title = st.reason || "";
  } else if (st.passed) {
    estado = "aprobado";
    btn.textContent = i18nT("tr.exam.pass", { n: st.best });
  } else if (st.attempts > 0) {
    estado = "desaprobado";
    btn.textContent = i18nT("tr.exam.fail", { n: st.best });
  } else {
    btn.textContent = i18nT("tr.exam.take.short");
  }
  row.dataset.estado = estado;

  if (st.attempts > 0) {
    row.append(node("span", "tr-exam-attempts",
      `${st.attempts} ${st.attempts === 1 ? i18nT("tr.attempts.one") : i18nT("tr.attempts.many")}`));
  }
  row.append(label);
  row.append(btn);

  if (estado !== "bloqueado") {
    btn.addEventListener("click", () => openExam(block.id));
  }
  return row;
}

/* ── La pantalla del examen (spec 2026-12-10 §5) ─────────────────────────
 *
 * Cuatro fases en un solo contenedor: portada → tomando → corrigiendo →
 * resultado. Una pregunta por pantalla, navegación libre (Atrás/Siguiente
 * no bloquean) y Entregar siempre disponible. Sin reloj (spec §9): el
 * alumno cuánto tiempo se toma es su problema, no del examen. */

/* Corrección con mínimo deliberado: correr las queries tarda
 * milisegundos y el resultado saltaría antes de que el alumno pueda
 * releer lo último que escribió. NO es un límite de tiempo del examen
 * — sólo cubre el request de corrección. */
const MIN_GRADE_MS = 2000;

const sleep = (ms) => new Promise((res) => setTimeout(res, ms));

/* Abre un examen: pide las preguntas al server (YA sin claves — ver
 * `public_question`) y recién entonces cambia de pantalla. Si no está
 * habilitado el server responde con el motivo y se sigue en el camino:
 * el candado de la fila ya lo decía, pero un admin forzando la fila
 * merece el mismo toast. */
async function openExam(blockId) {
  const r = await api("/api/exam/start", { block: blockId });
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("srv.exam.not.ready"), true);
    return;
  }
  SH.exam = {
    block: blockId,
    phase: "portada",
    questions: r.questions || [],
    best: (r.best === undefined) ? null : r.best,
    // `summary()` manda attempts como ENTERO (la cantidad); leerlo como
    // lista dejaba la portada en "intentos: 0" para siempre.
    intentos: typeof r.attempts === "number" ? r.attempts : 0,
    index: 0,
    answers: {},
    result: null,
  };
  await go("exam");
  renderExam();
}

/* Pinta la fase que sea. Un solo punto de entrada: cambiar de fase es
 * cambiar `SH.exam.phase` y volver a llamar — así no puede quedar una
 * pantalla a medias. */
function renderExam() {
  const st = SH.exam;
  const host = q("#exam-body");
  if (!st || !host) return;
  host.replaceChildren();
  if (st.phase === "portada") host.append(examPortada(st));
  else if (st.phase === "tomando") host.append(examTomando(st));
  else if (st.phase === "corrigiendo") host.append(examCorrigiendo(st));
  else host.append(examResultado(st));
}

/* PORTADA: qué examen es, cómo vino la última vez, y arrancar. */
function examPortada(st) {
  const box = node("div", "exam-card");
  const final = st.block === "final";
  // El título del bloque ("Agregar y ordenar") vive en el mapa, que ya
  // está cargado: se llegó desde la fila de un bloque del camino.
  const bl = final ? null
    : ((SH.path && SH.path.blocks) || []).find((b) => b.id === st.block);
  box.append(node("h3", "exam-title",
    final ? i18nT("tr.exam.final")
          : i18nT("tr.exam.head", { block: st.block, title: bl ? bl.title : "" }).trim()));

  const mejor = (st.best === null || st.best === undefined)
    ? i18nT("tr.exam.never") : `${st.best}%`;
  box.append(node("p", "exam-meta",
    i18nT("tr.exam.meta", { n: st.questions.length, best: mejor })
    + " · " + i18nT("tr.exam.attempts", { n: st.intentos })));

  const arrancar = node("button", "primary exam-start", i18nT("tr.exam.take"));
  arrancar.type = "button";
  // Sin preguntas no hay examen que rendir: el server sólo manda la
  // lista si el examen está habilitado, así que esto es defensa.
  arrancar.disabled = !st.questions.length;
  arrancar.addEventListener("click", () => {
    st.phase = "tomando";
    st.index = 0;
    st.answers = {};
    renderExam();
  });
  box.append(arrancar);
  return box;
}

/* RENDIR: una pregunta por pantalla. El control depende del tipo
 * (radios / textarea) y la respuesta queda en `st.answers` mientras se
 * escribe, así que Atrás y Siguiente no pierden nada. */
function examTomando(st) {
  const box = node("div", "exam-card");
  const total = st.questions.length;
  const i = st.index;
  const preg = st.questions[i];
  if (!preg) return box;

  const head = node("div", "exam-count");
  head.append(node("span", "exam-count-n", `${i + 1} / ${total}`));
  const bar = node("div", "exam-bar");
  const fill = node("div", "exam-bar-fill");
  fill.style.width = `${Math.round((100 * (i + 1)) / total)}%`;
  bar.append(fill);
  head.append(bar);
  box.append(head);

  const tipo = preg.type === "mc" ? i18nT("tr.type.mc")
    : preg.type === "query" ? i18nT("tr.type.query")
      : preg.type === "rule" ? i18nT("tr.kind.rule") : i18nT("tr.type.free");
  box.append(node("span", "exam-tag", `${preg.id} · ${tipo} · ${preg.module}`));
  box.append(node("p", "exam-q",
    preg.type === "mc" ? preg.question : preg.task));

  if (preg.type === "mc") {
    const group = node("div", "exam-opts");
    (preg.options || []).forEach((opt, idx) => {
      const lab = node("label", "exam-opt");
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = `exam-${preg.id}`;
      radio.checked = st.answers[preg.id] === idx;
      radio.addEventListener("change", () => { st.answers[preg.id] = idx; });
      lab.append(radio);
      lab.append(node("span", "exam-opt-t", opt));
      group.append(lab);
    });
    box.append(group);
  } else {
    const ta = document.createElement("textarea");
    ta.className = "exam-input";
    ta.rows = preg.type === "query" ? 5 : preg.type === "rule" ? 12 : 6;
    ta.placeholder = preg.type === "query"
      ? i18nT("tr.ph.query")
      : preg.type === "rule"
        ? i18nT("tr.ph.rule")
        : i18nT("tr.ph.answer");
    ta.value = st.answers[preg.id] || "";
    ta.addEventListener("input", () => { st.answers[preg.id] = ta.value; });
    box.append(ta);
  }

  // Navegación LIBRE: Atrás/Siguiente sólo mueven el índice; no hay
  // pregunta bloqueada ni orden que respetar (spec §9).
  const nav = node("div", "exam-nav");
  const atras = node("button", "small", i18nT("pb.back"));
  atras.type = "button";
  atras.disabled = i === 0;
  atras.addEventListener("click", () => { st.index -= 1; renderExam(); });
  const sig = node("button", "small", i18nT("tr.exam.next"));
  sig.type = "button";
  sig.disabled = i === total - 1;
  sig.addEventListener("click", () => { st.index += 1; renderExam(); });
  nav.append(atras, sig);
  box.append(nav);

  // Entregar SIEMPRE disponible: lo no respondido cuenta mal, y eso es
  // exactamente lo que dice el enunciado (sin responder = mal).
  const entregar = node("button", "primary exam-deliver", i18nT("tr.exam.deliver"));
  entregar.type = "button";
  entregar.addEventListener("click", entregarExam);
  box.append(entregar);
  return box;
}

/* AGUARDANDO: el mínimo de 2 s + el request real de corrección. */
function examCorrigiendo(st) {
  const box = node("div", "exam-card exam-wait");
  box.append(node("h3", "exam-title", i18nT("tr.exam.grading")));
  box.append(node("p", "exam-meta",
    i18nT("tr.exam.intro")));
  return box;
}

/* Entrega: corrige en el server (nunca en el navegador — la clave está
 * allá) y espera el mínimo declarado. La nota llega calculada: en el
 * cliente no se decide nada. */
async function entregarExam() {
  const st = SH.exam;
  if (!st || st.phase !== "tomando") return;
  st.phase = "corrigiendo";
  renderExam();

  const answers = Object.entries(st.answers)
    .map(([id, value]) => ({ id, value }));
  try {
    const [r] = await Promise.all([
      api("/api/exam/answer",
          { block: st.block, answers, stack: SH.stack, ai: examAiOn() }),
      sleep(MIN_GRADE_MS),
    ]);
    if (!r.ok) throw new Error(r.error || i18nT("tr.exam.grade.fail"));

    st.result = r.result;
    // El resumen post-intento trae la MEJOR nota actualizada: es lo que
    // se pinta en la portada y en la fila del camino (la UI muestra la
    // mejor, nunca la última — spec §7).
    const resumen = r.exams || {};
    const reg = resumen.exams
      ? (st.block === "final" ? resumen.final : resumen.exams[st.block])
      : null;
    if (reg) {
      st.best = reg.best;
      st.intentos = reg.attempts;
    }
    st.phase = "resultado";
    renderExam();
    loadPath(true);   // el mapa, atrás, con la nota nueva
  } catch (e) {
    // Vuelve a RENDIR con las respuestas intactas: un error de red no
    // puede costarle el examen al alumno.
    st.phase = "tomando";
    renderExam();
    window.SOCConsole.toast(e.message || i18nT("ac.grade.fail"), true);
  }
}

/* RESULTADO: la nota primero, la corrección recién acá (spec §9: sin
 * retroalimentación durante el examen). El tag [Bn] de cada ítem es lo
 * que muestra de qué módulo venís flojo en el final. */
function examResultado(st) {
  const box = node("div", "exam-card");
  const r = st.result;
  if (!r) return box;

  const score = st.result.score;
  const head = node("div", "exam-score");
  head.append(node("span", "exam-score-n", `${r.right}/${r.total} · ${score}%`));
  const verdict = node("span", "exam-verdict",
    r.passed ? i18nT("tr.exam.passed") : i18nT("tr.exam.failed"));
  verdict.dataset.ok = r.passed ? "1" : "0";
  head.append(verdict);
  // La distinción es del EXAMEN FINAL (>= 90%): en un módulo no existe.
  if (st.block === "final" && r.distinction) {
    head.append(node("span", "exam-verdict exam-dist", i18nT("tr.exam.distinction")));
  }
  box.append(head);

  const bar = node("div", "exam-bar exam-bar-big");
  const fill = node("div", "exam-bar-fill");
  fill.style.width = `${score}%`;
  bar.append(fill);
  box.append(bar);

  // Corrección por ítem, en orden del examen.
  const byId = {};
  for (const p of st.questions) byId[p.id] = p;
  const lista = node("div", "exam-items");
  for (const q of r.items) {
    const preg = byId[q.id] || {};
    // ✓ correcta · ~ escritura libre a medias (algún grupo alcanzado)
    // ·✗ mal. El color nunca es la única señal: el mark está en texto.
    const mark = q.ok ? "✓"
      : (q.type === "text" && q.hits > 0 ? "~" : "✗");
    const fila = node("div", "exam-item");
    fila.dataset.ok = q.ok ? "1" : "0";
    fila.append(node("div", "exam-item-h", `${mark} ${q.id} [${q.module}]`));
    // El enunciado vuelve a la vista al corregir: era lo único que no
    // quedaba en pantalla y "tu respuesta" de una query no se entiende
    // sin la pregunta (19/12). `task` en query/text/rule,
    // `question` en el MC — ya viajaba en public_question.
    const enun = preg.task || preg.question;
    if (enun) fila.append(node("p", "exam-item-task", `enunciado: ${enun}`));

    if (q.type === "mc") {
      const ops = preg.options || [];
      const tuyo = (q.your === null || q.your === undefined)
        ? i18nT("tr.badge.unanswered") : (ops[q.your] !== undefined ? ops[q.your] : q.your);
      fila.append(node("p", "exam-item-your", i18nT("tr.exam.your", { v: tuyo })));
      // Anti-fuga (ola 5): lo no intentado llega con model vacío y la
      // línea no se pinta. Es contra "" y no con truthiness: el índice
      // 0 es una respuesta válida.
      if (q.model !== "" && q.model !== null && q.model !== undefined) {
        fila.append(node("p", "exam-item-model",
          i18nT("tr.exam.model", { v: ops[q.model] !== undefined ? ops[q.model] : q.model })));
      }
    } else if (q.type === "query") {
      fila.append(node("pre", "exam-item-code", q.your || i18nT("tr.exam.unanswered")));
      for (const p of (q.problems || [])) {
        fila.append(node("p", "exam-item-prob", `· ${p}`));
      }
      // Una solución en el lenguaje que rindió (KQL o SPL): recién acá,
      // post-respuesta, igual que el `why`. Otra query puede llegar al
      // mismo resultado: se corrige el resultado, no el texto.
      if (q.model) {
        fila.append(node("p", "exam-item-model", i18nT("tr.exam.solution")));
        fila.append(node("pre", "exam-item-code", q.model));
      }
    } else if (q.type === "rule") {
      // La regla se MIDIO (TP/FP contra el par del banco), no se
      // compara el texto: el pre conserva el YAML tal cual lo escribió.
      fila.append(node("pre", "exam-item-code", q.your || i18nT("tr.exam.unanswered")));
      if (q.tp === undefined || q.fp === undefined) {
        // No se pudo medir (una regla que no compila): el motivo entero.
        for (const p of (q.problems || [])) {
          fila.append(node("p", "exam-item-prob", `· ${p}`));
        }
      } else {
        fila.append(node("p", "exam-item-hits",
          i18nT("tr.score.tpfp", { tp: q.tp, fp: q.fp, limit: q.fp_limit })));
      }
    } else {
      fila.append(node("p", "exam-item-your", q.your || i18nT("tr.exam.unanswered")));
      fila.append(node("p", "exam-item-hits",
        i18nT("tr.exam.ideas", { hits: q.hits, min: q.min_hits })));
      // Badge (spec 2026-12-19 §6): la idea que la IA confirmó con tu
      // cita textual. Sólo puede sumar al veredicto, por eso aparece
      // sólo en lo aprobado.
      for (const ide of (q.ai && q.ai.ideas) || []) {
        fila.append(node("p", "exam-item-ai",
          i18nT("tr.exam.ai.reviewed", { id: ide.id, cita: ide.cita })));
      }
      // Qué idea faltó, una frase por grupo: señala hacia dónde pensar,
      // sin dar la respuesta palabra por palabra. Sólo si no aprobó.
      if (!q.ok && (q.missing || []).length) {
        fila.append(node("p", "exam-item-your", i18nT("tr.exam.missing")));
        for (const m of q.missing) {
          fila.append(node("p", "exam-item-prob", `· ${m}`));
        }
      }
      fila.append(...referenceNodes(q.confusion, q.model));
    }
    // En texto libre, la respuesta de referencia ya explica lo mismo que
    // `why`: mostrar las dos repetía la idea dos veces seguidas.
    const refShown = q.type === "text" && typeof q.model === "string" && q.model;
    if (q.why && !refShown) fila.append(node("p", "exam-item-why", q.why));
    // A-38: qué fichas repasar, por TÍTULO (el id interno no dice nada).
    // Sólo si FALLÓ: el que acertó no tiene nada que repasar, y el
    // mensaje al lado de un ítem bien respondido se lee como una falla
    // (ola 5: le salió en un examen de orientación ya rendido).
    if (!q.ok && (q.review || []).length) {
      fila.append(node("p", "exam-item-why exam-item-review",
        i18nT("tr.exam.review", { v: q.review.map((t) => `«${t}»`).join(" · ") })));
    }
    lista.append(fila);
  }
  box.append(lista);

  const nav = node("div", "exam-nav");
  const otra = node("button", "small", i18nT("tr.exam.retry"));
  otra.type = "button";
  otra.addEventListener("click", () => {
    st.phase = "portada";
    st.index = 0;
    st.answers = {};
    st.result = null;
    renderExam();
  });
  const volver = node("button", "small", i18nT("leave.step.title"));
  volver.type = "button";
  volver.addEventListener("click", async () => {
    SH.exam = null;
    await go("training");
  });
  nav.append(otra, volver);
  box.append(nav);
  return box;
}

/* El acordeón: abrir un bloque cierra los demás. Si el clic cae sobre el que
 * ya estaba abierto, se cierra él (openBlock = "") — el usuario a veces
 * quiere mirar solo los encabezados, y no hay razón para atarlo a uno abierto. */
function toggleBlock(id) {
  SH.openBlock = (SH.openBlock === id) ? "" : id;
  renderPath();
  saveNav();
}

function stepButton(it, block) {
  const meta = KINDS[it.kind] || { label: it.kind, mark: "·" };
  const b = node("button", "tr-item");
  b.type = "button";
  b.dataset.kind = it.kind;
  if (it.done) b.dataset.done = "1";
  if (SH.step && SH.step.kind === it.kind && SH.step.id === it.id) {
    b.setAttribute("aria-current", "true");
  }

  // El tooltip dice de qué tipo es. El tipo también está en la marca y en
  // la etiqueta: nunca solo en el color. `teaches` NO entra acá ni
  // siquiera resuelto: `it.done` es estado histórico, y el mapa nunca
  // imprime el "por qué" en pantalla en ningún momento (a diferencia del
  // header del ejercicio, que sí lo hace tras responder/revelar) — no hay
  // ningún lugar "ya visible" que justifique mostrarlo acá. Para un
  // ejercicio con trampa (ej. T0-2), `teaches` ES la respuesta completa.
  b.title = `${meta.label} · ${it.id}`
    + (it.level ? ` · ${it.level}` : "")
    + `\n${it.title}`;

  b.append(node("span", "tr-item-mark", it.done ? "✓" : meta.mark));
  b.append(node("span", "tr-item-id", it.id));

  const tag = node("span", "tr-item-kind", it.level || meta.short || meta.label);
  tag.dataset.kind = it.kind;
  b.append(tag);
  b.append(node("span", "tr-item-sum", it.title));

  b.addEventListener("click", () => openStep(it.kind, it.id, block.id));
  return b;
}

/* ── Entrenamiento: abrir un paso, de cualquiera de los cuatro tipos ─── */

/* Las cuatro vistas del panel derecho. Solo una visible a la vez: mostrar la
 * siguiente es ocultar las otras tres, y hacerlo en un solo lugar evita el
 * clásico "quedaron dos abiertas" cuando se agrega la quinta. */
const STEP_VIEWS = {
  empty:      "#tr-empty",
  card:       "#tr-doc",
  exercise:   "#tr-card",
  drill:      "#tr-drill",
  escalation: "#tr-esc",
  simulation: "#tr-sim",
  rule:       "#tr-rule",
  decision:   "#tr-decision",
};

function showView(which) {
  for (const [key, sel] of Object.entries(STEP_VIEWS)) {
    const el = q(sel);
    if (el) el.hidden = key !== which;
  }
  SH.stepDirty = false;   // vista nueva: lo escrito en la anterior ya no cuenta
}

/* Volver a la lista del camino (vista vacía) desde un paso abierto. Solo lo
 * llama la capa táctil (mobile.js, «◂ Camino»): en vertical la lista cabe y el
 * paso abierto pide girar. Cerrar el paso lo olvida (SH.step = null): reabrirlo
 * rearma los campos desde cero (renderDrill/renderRule/renderDecision/
 * renderExercise reescriben `.value`), así que lo escrito se perdería — de ahí
 * `stepWork()`, que mobile.js consulta para pedir confirmación antes. */
const STEP_FIELDS = "#tr-query, #tr-rule-text, #tr-dec-why, #tr-d-cost";
function closeStep() {
  if (SH.screen !== "training") return;
  SH.step = null;
  SH.exercise = null;
  SH.judge = null;
  showView("empty");
  saveNav();
  renderPath();                    // el "estás acá" del mapa se apaga
  const body = q("#screen-training .tr-body");
  if (body) body.scrollTop = 0;
}

/* ¿Hay texto que el alumno tecleó en el paso abierto y que cerrarlo tiraría?
 * Se activa al teclear (input) y solo se apaga al cambiar de vista (showView):
 * evaluar, pedir una pista o ver la respuesta no lo apagan, porque reabrir el
 * paso igual reescribe los campos. Con los campos vacíos no hay nada que
 * perder. Devuelve "step" o null. */
function stepWork() {
  if (SH.screen !== "training" || !SH.stepDirty) return null;
  for (const f of qq(STEP_FIELDS)) {
    if (!f.closest("[hidden]") && f.value.trim()) return "step";
  }
  return null;
}

/* El router del camino. Un paso se identifica por `{kind, id}`: el id solo no
 * alcanza, porque un drill y un ejercicio pueden no compartir espacio de
 * nombres y el endpoint necesita saber a qué archivo ir. */
async function openStep(kind, id, blockId, quiet) {
  if (kind === "exercise") return openExercise(id, null, blockId, quiet);

  const r = await api("/api/training/step", { kind, id, stack: SH.stack });
  if (!r.ok) {
    // `quiet` es restoreNav (F8): un paso que ya no existe no debe
    // soltar un toast en el primer paint del arranque.
    if (!quiet) window.SOCConsole.toast(r.error, true);
    return;
  }

  SH.step = { kind, id, block: blockId || stepBlock(kind, id) };
  SH.exercise = null;
  SH.judge = null;
  // El mapa es un acordeón: abrir un paso abre su bloque, si no el alumno
  // clickea un paso colapsado y no ve dónde está parado.
  if (SH.step.block) SH.openBlock = SH.step.block;
  saveNav();

  if (kind === "card")       renderCard(r);
  if (kind === "drill")      renderDrill(r);
  if (kind === "escalation") renderEscalation(r);
  if (kind === "simulation") renderSimulation(r);
  if (kind === "rule")       renderRule(r);
  if (kind === "decision")   renderDecision(r);

  showView(kind);
  // Abrir una ficha ya la marca leída, así que el mapa tiene que recargarse
  // del server: el avance sube solo y verlo subir es parte del punto.
  if (kind === "card") loadPath(true);
  else renderPath();
  q("#tr-ex").scrollIntoView({ block: "nearest" });
}

/* En qué bloque vive un paso. Se usa para saber cuál es el siguiente cuando
 * el paso se abrió desde el puente de errores y no desde el mapa. */
function stepBlock(kind, id) {
  const t = SH.path;
  if (!t) return null;
  for (const b of t.blocks) {
    if (b.items.some((i) => i.kind === kind && i.id === id)) return b.id;
  }
  return null;
}

/* El próximo paso del camino: el siguiente ítem del bloque y, si el bloque se
 * terminó, el primero del bloque siguiente. Salta los bloques pendientes —no
 * se puede avanzar a lo que no existe— y devuelve null si no queda nada. */
function nextStep() {
  const t = SH.path;
  const cur = SH.step;
  if (!t || !cur) return null;

  const flat = [];
  for (const b of t.blocks) {
    if (b.pending) continue;
    for (const i of b.items) flat.push({ ...i, block: b.id });
  }

  const at = flat.findIndex((i) => i.kind === cur.kind && i.id === cur.id);
  if (at === -1) return flat.find((i) => !i.done) || null;

  // El de al lado, esté hecho o no: "siguiente" es el orden del camino, no
  // "el próximo sin hacer". Saltear pasos hechos haría que repasar sea
  // imposible.
  return flat[at + 1] || null;
}

function goNextStep() {
  const n = nextStep();
  if (!n) {
    window.SOCConsole.toast(i18nT("tr.end"));
    return;
  }
  // Gate A: "Siguiente" cruza de bloque, y el bloque de al lado puede estar
  // encadenado al examen del actual (T1-18 → C-agregar). El mapa ya lo
  // rechazaba en el encabezado con el MOTIVO; el botón tenía que decir lo
  // mismo, o el gate era salteable con un click (bug encontrado en
  // 2026-12-17).
  const b = ((SH.path || {}).blocks || []).find((x) => x.id === n.block);
  if (b && b.locked) {
    window.SOCConsole.toast(b.reason || i18nT("tr.block.chained"), true);
    return;
  }
  openStep(n.kind, n.id, n.block);
}

/* El botón de avanzar, con el nombre de lo que viene. "Siguiente paso ▸" solo
 * no dice si lo que sigue es leer dos párrafos o escribir una query. */
function labelNext(btn) {
  const n = nextStep();
  if (!n) { btn.hidden = true; return; }
  const meta = KINDS[n.kind] || { label: n.kind };
  btn.hidden = false;
  // Si lo que viene está encadenado al examen del bloque actual, el botón
  // lo dice ANTES del click (🔒 + el motivo en el tooltip): el gate no se
  // entera recién cuando el toast lo frena.
  const b = ((SH.path || {}).blocks || []).find((x) => x.id === n.block);
  const lock = b && b.locked ? "🔒 " : "";
  btn.textContent = `${lock}${i18nT("tr.next", { id: n.id, label: meta.label })} ▸`;
  btn.title = b && b.locked ? (b.reason || i18nT("tr.block.chained")) : (n.title || "");
}

/* ── Paso tipo ficha: lectura de 30 segundos ─────────────────────────── */

function renderCard(r) {
  const c = r.card;
  const st = r.state || {};

  q("#tr-doc-id").textContent = c.id;
  q("#tr-doc-title").textContent = c.title;
  // "Para saber más" colapsable (A-32): el cuerpo se lee entero en 30
  // segundos y el detalle queda a un click. NO se pide markdown con
  // `<details>` adentro: mdBlock escapa `<`/`>` (contrato anti-XSS) y
  // bien — el `<details>` lo genera este archivo, del YAML sale texto.
  q("#tr-doc-body").innerHTML = mdBlock(c.body)
    + (c.more ? '<details class="md-more"><summary>' + i18nT("tr.md.more") + '</summary>'
      + mdBlock(c.more) + "</details>" : "");

  const take = q("#tr-doc-takeaway");
  if (c.takeaway) {
    take.hidden = false;
    q("#tr-doc-takeaway-v").textContent = c.takeaway;
  } else {
    take.hidden = true;
  }

  const badge = q("#tr-doc-badge");
  badge.dataset.state = "solved";
  badge.textContent = (st.reads || 1) > 1 ? i18nT("tr.doc.read.many", { n: st.reads }) : i18nT("tr.doc.read.one");

  // «Ver ejemplo»: sólo las fichas que traen `example` (C-join, partes 1 y 2).
  const exBtn = q("#btn-tr-doc-example");
  JX.card = c.example || null;
  exBtn.hidden = !JX.card;

  labelNext(q("#btn-tr-doc-next"));
}

/* ── «Ver ejemplo» de una ficha (2026-12-24) ────────────────────────────
 * Un join con datos inventados que se arma paso a paso: la query crece
 * (las líneas nuevas se encienden), las filas que el filtro descarta se
 * apagan, las parejas que calzan llevan el mismo número y el resultado
 * entra fila por fila. Todo sale de card.example (blocks.yaml) y se
 * escribe con textContent: el YAML nunca llega como HTML. Las queries y
 * el resultado los verifica test_blocks contra el motor. */
const JX = { card: null, ex: null, i: 0, stack: "kql", timer: null };
const JX_PLAY_MS = 3600;

function jxTable(t, side, st) {
  const box = node("div", "jx-t");
  box.append(node("div", "jx-t-name", `${t.name}  ·  ${i18nT(side === "left" ? "tr.ex.left" : "tr.ex.right")}`));
  const tbl = node("table", "jx-grid");
  const hr = node("tr");
  for (const c of t.cols) hr.append(node("th", null, c));
  tbl.append(node("thead"));
  tbl.tHead.append(hr);
  const tb = tbl.appendChild(node("tbody"));
  const keep = (st.keep || {})[side];
  // Número de pareja por fila: la fila 2 de la izquierda puede calzar con
  // dos de la derecha y lleva los dos números.
  const pairs = (st.match || []).map((m, k) => ({ row: side === "left" ? m[0] : m[1], k: k + 1 }));
  t.rows.forEach((r, idx) => {
    const tr = node("tr", "jx-row");
    if (keep && !keep.includes(idx)) tr.classList.add("is-dim");
    const mine = pairs.filter((p) => p.row === idx);
    if (mine.length) tr.classList.add("is-match");
    r.forEach((v, ci) => {
      const td = node("td", null, String(v));
      if (ci === 0 && mine.length) {
        // prepend invierte el orden: se recorren de atrás para adelante.
        for (const p of [...mine].reverse()) td.prepend(node("span", "jx-chip", String(p.k)));
      }
      tr.append(td);
    });
    tb.append(tr);
  });
  box.append(tbl);
  return box;
}

function renderJx() {
  const ex = JX.ex;
  const st = ex.steps[JX.i];
  const prev = JX.i > 0 ? ex.steps[JX.i - 1] : null;
  q("#jx-caption").textContent = st.caption || "";

  // La query: las líneas que no estaban en el paso anterior se encienden.
  const qbox = q("#jx-query");
  qbox.replaceChildren();
  qbox.classList.toggle("is-bad", !!st.bad);
  const before = new Set(((prev && prev[JX.stack]) || "").split("\n").map((l) => l.trim()));
  for (const line of (st[JX.stack] || "").replace(/\n+$/, "").split("\n")) {
    const span = node("span", "jx-q-line" + (prev && !before.has(line.trim()) ? " is-new" : ""), line);
    qbox.append(span, document.createTextNode("\n"));
  }
  if (st.bad) qbox.append(node("span", "jx-q-bad", i18nT("tr.ex.bad")));

  q("#jx-left").replaceChildren(jxTable(ex.tables.left, "left", st));
  q("#jx-right").replaceChildren(jxTable(ex.tables.right, "right", st));

  const res = st.result ? (st.result[JX.stack] || st.result) : null;
  const rbox = q("#jx-result");
  rbox.hidden = !res;
  if (res) {
    const tbl = node("table", "jx-grid");
    const hr = node("tr");
    for (const c of res.cols) hr.append(node("th", null, c));
    tbl.append(node("thead"));
    tbl.tHead.append(hr);
    const tb = tbl.appendChild(node("tbody"));
    res.rows.forEach((r, k) => {
      const tr = node("tr", "jx-row jx-in");
      tr.style.animationDelay = `${k * 260}ms`;
      r.forEach((v, ci) => {
        const td = node("td", null, String(v));
        if (ci === 0) td.prepend(node("span", "jx-chip", String(k + 1)));
        tr.append(td);
      });
      tb.append(tr);
    });
    q("#jx-result-t").replaceChildren(tbl);
  }

  const dots = q("#jx-dots");
  dots.replaceChildren();
  ex.steps.forEach((_, k) => {
    const d = node("button", "jx-dot");
    d.type = "button";
    d.setAttribute("aria-label", i18nT("tr.ex.step", { n: k + 1, total: ex.steps.length }));
    if (k === JX.i) d.setAttribute("aria-current", "step");
    d.addEventListener("click", () => { stopJx(); JX.i = k; renderJx(); });
    dots.append(d);
  });
  q("#btn-jx-prev").disabled = JX.i === 0;
  q("#btn-jx-next").disabled = JX.i === ex.steps.length - 1;
  for (const b of qq("[data-jx-stack]")) {
    b.setAttribute("aria-pressed", String(b.dataset.jxStack === JX.stack));
  }
}

function stopJx() {
  if (JX.timer) clearInterval(JX.timer);
  JX.timer = null;
  q("#btn-jx-play").textContent = i18nT("tr.ex.play");
}

function playJx() {
  if (JX.timer) { stopJx(); return; }
  if (JX.i === JX.ex.steps.length - 1) { JX.i = 0; renderJx(); }
  q("#btn-jx-play").textContent = i18nT("tr.ex.pause");
  JX.timer = setInterval(() => {
    if (JX.i >= JX.ex.steps.length - 1) { stopJx(); return; }
    JX.i += 1;
    renderJx();
  }, JX_PLAY_MS);
}

function openCardExample() {
  if (!JX.card) return;
  JX.ex = JX.card;
  JX.i = 0;
  JX.stack = SH.stack === "spl" ? "spl" : "kql";
  q("#jx-title").textContent = JX.ex.title || "";
  q("#jx-overlay").hidden = false;
  renderJx();
  q("#btn-jx-next").focus();
}

function closeCardExample() {
  stopJx();
  q("#jx-overlay").hidden = true;
  q("#btn-tr-doc-example").focus();
}

function wireCardExample() {
  q("#btn-tr-doc-example").addEventListener("click", openCardExample);
  q("#btn-jx-close").addEventListener("click", closeCardExample);
  q("#btn-jx-prev").addEventListener("click", () => {
    stopJx();
    if (JX.i > 0) { JX.i -= 1; renderJx(); }
  });
  q("#btn-jx-next").addEventListener("click", () => {
    stopJx();
    if (JX.i < JX.ex.steps.length - 1) { JX.i += 1; renderJx(); }
  });
  q("#btn-jx-play").addEventListener("click", playJx);
  for (const b of qq("[data-jx-stack]")) {
    b.addEventListener("click", () => { JX.stack = b.dataset.jxStack; renderJx(); });
  }
  q("#jx-overlay").addEventListener("click", (ev) => {
    if (ev.target === q("#jx-overlay")) closeCardExample();
  });
  // Esc cierra el ejemplo y no sigue al handler global (que navega al
  // menú): capture phase + stopImmediatePropagation, como el profesor.
  document.addEventListener("keydown", (ev) => {
    if (q("#jx-overlay").hidden) return;
    if (ev.key === "Escape") {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      closeCardExample();
    } else if (ev.key === "ArrowRight" && !q("#btn-jx-next").disabled) {
      q("#btn-jx-next").click();
    } else if (ev.key === "ArrowLeft" && !q("#btn-jx-prev").disabled) {
      q("#btn-jx-prev").click();
    }
  }, true);
}

/* ── Paso tipo drill: la matriz de acción ────────────────────────────── */

/* El selector de un nivel o de una acción. Botones, no un <select>: las
 * opciones son 4 y hay que poder comparar la que elegís con la clave cuando
 * se corrige, y para eso tienen que estar todas a la vista. */
function pickRow(host, values, onPick, labelOf) {
  host.replaceChildren();
  host.dataset.value = "";
  for (const v of values) {
    const b = node("button", "opt-btn", labelOf ? labelOf(v) : v);
    b.type = "button";
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", "false");
    b.dataset.value = v;
    b.addEventListener("click", () => {
      host.dataset.value = v;
      for (const other of host.children) {
        other.setAttribute("aria-checked", String(other === b));
        other.setAttribute("aria-pressed", String(other === b));
      }
      if (onPick) onPick(v);
    });
    host.append(b);
  }
}

function renderDrill(r) {
  const d = r.drill;
  const st = r.state || {};
  SH.judge = { kind: "drill", id: d.id, model: r.model,
               actions: r.actions, modifiers: r.modifiers };

  q("#tr-drill-id").textContent = d.id;
  q("#tr-drill-signal").textContent = d.signal;
  q("#tr-drill-context").textContent = d.context;

  const badge = q("#tr-drill-badge");
  if (st.passed) {
    badge.dataset.state = "solved";
    badge.textContent = i18nT("tr.badge.pass", { best: st.best, max: st.max });
  } else if (st.attempts) {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.compound", { n: st.attempts, best: st.best, max: st.max });
  } else {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.unanswered");
  }

  q("#tr-d-conf-asks").textContent = r.model.confidence.asks;
  q("#tr-d-prec-asks").textContent = r.model.precision.asks;
  // D1: qué es ALTA y qué es BAJA en cada eje, con un ejemplo por extremo.
  renderScale(q("#tr-d-conf-scale"), r.model.confidence.scale);
  renderScale(q("#tr-d-prec-scale"), r.model.precision.scale);
  pickRow(q("#tr-d-conf"), r.model.confidence.levels);
  pickRow(q("#tr-d-prec"), r.model.precision.levels);
  pickRow(q("#tr-d-act"), r.actions);
  // D2: qué significa cada acción, en castellano y con el código técnico.
  renderActionGuide(q("#tr-d-act-guide"), r.action_guide, r.actions);
  // S3: los dos criterios compartidos (autoridad y verificación previa).
  ruleBox(q("#tr-drill-rules"), r.decision_rules);

  q("#tr-d-cost").value = "";
  costCounter();
  q("#tr-drill-feedback").replaceChildren();
  q("#tr-drill-form").hidden = false;
  q("#btn-tr-drill-next").hidden = true;

  // Ya respondido: la mejor respuesta y su corrección, no un formulario
  // vacío al lado de «APROBADO». Se puede cambiar y responder de nuevo.
  if (r.last) {
    const a = r.last.answer || {};
    for (const [host, v] of [["#tr-d-conf", a.confidence],
                             ["#tr-d-prec", a.precision],
                             ["#tr-d-act", a.action]]) {
      const b = [...q(host).children].find((x) => x.dataset.value === v);
      if (b) b.click();
    }
    q("#tr-d-cost").value = a.error_cost || "";
    costCounter();
    renderJudgeResult(q("#tr-drill-feedback"), restoredResult(r.last), drillKeyBox);
    q("#tr-drill-feedback").prepend(node("p", "tr-note", i18nT("tr.fb.last")));
    labelNext(q("#btn-tr-drill-next"));
  }
}

/* D1 (ola 3): el sentido de cada extremo de la escala. Sin esto, "precisión
 * alta" admitía dos lecturas (¿arrastra mucho benigno o poco?) y vale el 30%
 * de la nota. El texto sale de rubrics/action-matrix.yaml → model.*.scale. */
function renderScale(host, scale) {
  host.replaceChildren();
  host.hidden = !scale;
  if (!scale) return;
  for (const [label, key] of [[i18nT("mon.f.sev.high"), "alta"], [i18nT("mon.f.sev.low"), "baja"]]) {
    const line = node("span");
    line.style.display = "block";
    line.append(node("strong", null, label + ": "),
                document.createTextNode(String(scale[key] || "").trim()));
    host.append(line);
  }
}

/* D2 (ola 3): una línea por acción — nombre en castellano, el código técnico
 * en `código`, qué significa y un ejemplo. El orden es el de los botones. */
function renderActionGuide(host, guide, order) {
  host.replaceChildren();
  for (const a of order || []) {
    const g = (guide || {})[a];
    if (!g) continue;
    const row = node("p", "tr-asks");
    row.append(node("strong", null, g.name), document.createTextNode(" ("),
               node("code", null, a),
               document.createTextNode("). " + g.means + " "),
               node("em", null, "Ej.: " + g.example));
    host.append(row);
  }
}

/* S3/S5 (ola 3): los dos criterios que repiten simulaciones, drills y casos
 * de escalado — autoridad y verificación previa. Una sola redacción, de
 * rubrics/escalation.yaml → decision_rules; cerrado por defecto para no
 * empujar la consigna fuera de la pantalla del celular. */
function ruleBox(host, rules) {
  host.replaceChildren();
  if (!rules || !rules.length) return;
  const d = node("details", "mx-hint tr-help");
  d.append(node("summary", null, i18nT("tr.help.two")));
  const body = node("div");
  for (const r of rules) {
    const p = node("p", "tr-asks");
    p.append(node("strong", null, r.name + ". "),
             document.createTextNode(r.rule + " "),
             node("em", null, "Ej.: " + r.example));
    body.append(p);
  }
  d.append(body);
  host.append(d);
}

/* El mínimo de 20 caracteres se dice ANTES de que el server lo rechace. Un
 * rechazo por una regla que no estaba escrita es la misma clase de fallo que
 * el andamiaje S2 que no avisaba que había huecos. */
function costCounter() {
  const n = q("#tr-d-cost").value.trim().length;
  const req = q("#tr-d-cost-req");
  req.textContent = n >= 20
    ? i18nT("tr.chars.ok", { n })
    : i18nT("tr.chars.min", { n });
  req.dataset.ok = String(n >= 20);
}

async function answerMatrixDrill() {
  const j = SH.judge;
  if (!j || j.kind !== "drill") return;

  const payload = {
    kind: "drill",
    id: j.id,
    confidence: q("#tr-d-conf").dataset.value || "",
    precision: q("#tr-d-prec").dataset.value || "",
    action: q("#tr-d-act").dataset.value || "",
    error_cost: q("#tr-d-cost").value,
  };

  // Validación local de lo que el server también valida. No es duplicar la
  // regla: es no gastar un viaje para decir "elegí una opción".
  if (!payload.confidence || !payload.precision) {
    window.SOCConsole.toast(i18nT("tr.help.estimate"), true);
    return;
  }
  if (!payload.action) {
    window.SOCConsole.toast(i18nT("tr.drill.pick"), true);
    return;
  }

  const r = await api("/api/training/judge", payload);
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }

  renderJudgeResult(q("#tr-drill-feedback"), r, drillKeyBox);
  updateJudgeBadge(q("#tr-drill-badge"), r);
  labelNext(q("#btn-tr-drill-next"));
  loadPath(true);
}

function drillKeyBox(key) {
  const box = node("div", "tr-reveal");
  box.append(node("p", "tr-reveal-h", i18nT("tr.key")));

  const grid = node("div", "tr-key-grid");
  const row = (k, v) => {
    grid.append(node("span", "tr-key-k", k));
    grid.append(node("span", "tr-key-v", v));
  };
  if (key.confidence) row(i18nT("tr.key.conf"), key.confidence);
  if (key.precision)  row(i18nT("tr.key.prec"), key.precision);
  if (key.action)     row(i18nT("tr.key.act"), key.action);
  box.append(grid);

  // D1: el sentido de la escala, repetido donde se compara tu estimación con
  // la clave (la diferencia que más se confunde es la de precisión).
  const model = SH.judge && SH.judge.model;
  const scale = model && model.precision && model.precision.scale;
  if (scale) {
    const cut = (s) => String(s || "").split(" Ej.")[0].trim();
    box.append(node("p", "tr-asks",
    i18nT("tr.scale.remember", { alta: cut(scale.alta), baja: cut(scale.baja) })));
  }

  // D14: si la señal solo se resolvía con un modificador, se nombra acá.
  const mods = (SH.judge && SH.judge.modifiers) || [];
  const mod = (Array.isArray(mods) ? mods : Object.values(mods))
    .find((m) => key.modifier && m.id === key.modifier);
  if (mod) {
    box.append(node("p", "tr-reveal-h", i18nT("tr.fb.modifier")));
    const mw = node("div", "tr-reveal-why");
    mw.innerHTML = mdBlock(`${mod.when}. ${mod.effect || ""}`);
    box.append(mw);
  }

  // La clave de un drill trae `reasoning` y `teaches` (no `why`): leer
  // ese campo inexistente dejaba la explicación sin mostrar.
  if (key.reasoning) {
    box.append(node("p", "tr-reveal-h", i18nT("tr.fb.why")));
    const why = node("div", "tr-reveal-why");
    why.innerHTML = mdBlock(key.reasoning);
    box.append(why);
  }
  if (key.error_cost) {
    box.append(node("p", "tr-reveal-h", i18nT("tr.fb.cost")));
    const ec = node("div", "tr-reveal-why");
    ec.innerHTML = mdBlock(key.error_cost);
    box.append(ec);
  }
  if (key.teaches) {
    box.append(node("p", "tr-reveal-h", i18nT("tr.fb.lesson")));
    const te = node("div", "tr-reveal-why");
    te.innerHTML = mdBlock(key.teaches);
    box.append(te);
  }
  return box;
}

function showModifiers() {
  const j = SH.judge;
  if (!j || !j.modifiers) return;
  const mods = Array.isArray(j.modifiers) ? j.modifiers
    : Object.values(j.modifiers);
  if (!mods.length) {
    window.SOCConsole.toast(i18nT("tr.fb.nomods"));
    return;
  }

  const fb = q("#tr-drill-feedback");
  const box = node("div", "tr-bridge");
  box.append(node("p", "tr-bridge-h",
    i18nT("tr.fb.mods")));
  for (const m of mods) {
    const item = node("div", "tr-mod");
    item.append(node("p", "tr-mod-when", m.when || m.id || ""));
    if (m.effect) item.append(node("p", "tr-mod-eff", m.effect));
    if (m.why) {
      const why = node("div", "tr-mod-why");
      why.innerHTML = mdBlock(m.why);
      item.append(why);
    }
    if (m.examples && m.examples.length) {
      const ul = node("ul", "md-list");
      for (const e of m.examples) ul.append(node("li", null, e));
      item.append(ul);
    }
    box.append(item);
  }
  fb.replaceChildren(box);
}

/* ── Paso tipo escalado ──────────────────────────────────────────────── */

function renderEscalation(r) {
  const c = r.case;
  const st = r.state || {};
  SH.judge = { kind: "escalation", id: c.id, triggers: r.triggers };

  ruleBox(q("#tr-esc-rules"), r.decision_rules);
  q("#tr-esc-id").textContent = c.id;
  q("#tr-esc-case").textContent = c.case;
  updateJudgeBadge(q("#tr-esc-badge"), { state: st });

  pickRow(q("#tr-e-dec"), ["si", "no"],
    null,
    (v) => (v === "si" ? i18nT("tr.esc.yes") : i18nT("tr.esc.no")));

  const host = q("#tr-e-trig");
  host.replaceChildren();
  for (const t of r.triggers) {
    const b = node("button", "tr-trig");
    b.type = "button";
    b.setAttribute("aria-pressed", "false");
    b.dataset.id = t.id;
    b.append(node("span", "tr-trig-box", "·"),
             node("span", "tr-trig-t", t.text));
    b.addEventListener("click", () => {
      const on = b.getAttribute("aria-pressed") !== "true";
      b.setAttribute("aria-pressed", String(on));
      b.querySelector(".tr-trig-box").textContent = on ? "✓" : "·";
    });
    host.append(b);
  }

  q("#tr-esc-feedback").replaceChildren();
  q("#tr-esc-form").hidden = false;
  q("#btn-tr-esc-next").hidden = true;

  // Ya respondido: la mejor respuesta y su corrección (ver renderDrill).
  if (r.last) {
    const a = r.last.answer || {};
    const dec = [...q("#tr-e-dec").children]
      .find((b) => b.dataset.value === (a.escalate ? "si" : "no"));
    if (dec) dec.click();
    for (const b of qq("#tr-e-trig .tr-trig")) {
      if ((a.triggers || []).includes(b.dataset.id)) b.click();
    }
    showEscResult(restoredResult(r.last));
    q("#tr-esc-feedback").prepend(node("p", "tr-note", i18nT("tr.fb.last")));
  }
}

/* Una corrección guardada se muestra como la del intento: si el paso está
 * aprobado, el veredicto dice aprobado (no "debajo del umbral"). */
function restoredResult(last) {
  const st = last.state || {};
  return { ...last, state: { ...st, passed_now: !!st.passed } };
}

function showEscResult(r) {
  renderJudgeResult(q("#tr-esc-feedback"), r, escKeyBox);
  updateJudgeBadge(q("#tr-esc-badge"), r);
  labelNext(q("#btn-tr-esc-next"));
}

async function answerEscalation() {
  const j = SH.judge;
  if (!j || j.kind !== "escalation") return;

  const dec = q("#tr-e-dec").dataset.value;
  if (!dec) { window.SOCConsole.toast(i18nT("tr.valid.decision"), true); return; }

  const triggers = qq("#tr-e-trig .tr-trig")
    .filter((b) => b.getAttribute("aria-pressed") === "true")
    .map((b) => b.dataset.id);

  const r = await api("/api/training/judge", {
    kind: "escalation", id: j.id, escalate: dec === "si", triggers,
  });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }

  showEscResult(r);
  loadPath(true);
}

function escKeyBox(key) {
  const box = node("div", "tr-reveal");
  box.append(node("p", "tr-reveal-h", i18nT("tr.key")));

  const grid = node("div", "tr-key-grid");
  grid.append(node("span", "tr-key-k", i18nT("tr.key.escalate")));
  grid.append(node("span", "tr-key-v", key.escalate ? i18nT("tr.key.yes") : i18nT("tr.key.no")));
  if (key.triggers && key.triggers.length) {
    // El texto del disparador, no su id interno (`privileged_credentials`).
    const all = (SH.judge && SH.judge.triggers) || [];
    const textOf = (id) => {
      const f = all.find((t) => t.id === id);
      return f ? f.text : id;
    };
    grid.append(node("span", "tr-key-k", i18nT("tr.key.triggers")));
    grid.append(node("span", "tr-key-v", key.triggers.map(textOf).join(", ")));
  }
  box.append(grid);

  // La clave trae `reasoning` y `teaches` (no `why`): el escalado es el
  // ejercicio que mejor explica, y leer un `why` que no existe no mostraba nada.
  if (key.reasoning) {
    box.append(node("p", "tr-reveal-h", i18nT("tr.fb.why")));
    const why = node("div", "tr-reveal-why");
    why.innerHTML = mdBlock(key.reasoning);
    box.append(why);
  }
  if (key.teaches) {
    box.append(node("p", "tr-reveal-h", i18nT("tr.fb.lesson")));
    const te = node("div", "tr-reveal-why");
    te.innerHTML = mdBlock(key.teaches);
    box.append(te);
  }
  return box;
}

/* ── Paso tipo simulación: arrastrar la secuencia ───────────────────────
 *
 * Estado local de la pantalla: qué opciones quedan en el pool y qué id
 * (o null) ocupa cada uno de los 4 slots. No vive en SH.judge porque
 * SH.judge es el contrato que ya usan drill/escalation (model/actions/
 * modifiers) y una simulación no tiene nada de eso — forzarlo ahí
 * mezclaría dos formas que no se parecen.
 */
let SIM_BOARD = { options: [], slots: [null, null, null, null] };

function renderSimulation(r) {
  const s = r.simulation;
  const st = r.state || {};
  SH.judge = { kind: "simulation", id: s.id, options: s.options };

  q("#tr-sim-id").textContent = s.id;
  q("#tr-sim-situation").textContent = s.situation;
  // S1: "Hay N opciones" — el N sale de la situación, no del HTML.
  q("#tr-sim-n").textContent = String(s.options.length);
  ruleBox(q("#tr-sim-rules"), r.decision_rules);

  const badge = q("#tr-sim-badge");
  if (st.passed) {
    badge.dataset.state = "solved";
    badge.textContent = i18nT("tr.badge.pass", { best: st.best, max: st.max });
  } else if (st.attempts) {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.compound", { n: st.attempts, best: st.best, max: st.max });
  } else {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.unanswered");
  }

  SIM_BOARD = { options: s.options.slice(), slots: [null, null, null, null] };
  // Ya respondida: el mejor orden en los casilleros y su corrección.
  const order = (r.last && r.last.answer && r.last.answer.order) || [];
  const ids = new Set(s.options.map((o) => o.id));
  if (order.length === 4 && order.every((id) => ids.has(id))) {
    SIM_BOARD.slots = order.slice();
  }
  renderSimBoard();
  q("#tr-sim-feedback").replaceChildren();
  q("#btn-tr-sim-next").hidden = true;
  if (r.last && SIM_BOARD.slots.every(Boolean)) {
    showSimResult(restoredResult(r.last));
    q("#tr-sim-feedback").prepend(node("p", "tr-note", i18nT("tr.fb.last")));
  }
}

/* Pinta el pool y los 4 slots a partir de SIM_BOARD. Se llama entera
 * después de cualquier cambio en vez de parchear el DOM a mano: con 8-10
 * fichas arrastrables, redibujar todo es más simple que llevar la cuenta
 * de qué nodo mover, y el costo es insignificante a este tamaño. */
function renderSimBoard() {
  const pool = q("#tr-sim-pool");
  pool.replaceChildren();
  const placed = new Set(SIM_BOARD.slots.filter(Boolean));
  for (const opt of SIM_BOARD.options) {
    if (placed.has(opt.id)) continue;
    pool.append(simChip(opt));
  }

  const slotsEl = q("#tr-sim-slots");
  for (const li of slotsEl.children) {
    const idx = Number(li.dataset.slot);
    const optId = SIM_BOARD.slots[idx];
    li.replaceChildren();
    li.removeAttribute("data-filled");
    if (optId) {
      const opt = SIM_BOARD.options.find((o) => o.id === optId);
      li.dataset.filled = "1";
      li.append(simChip(opt, idx));
    } else {
      li.append(node("span", "tr-sim-slot-hint", `${idx + 1}`));
    }
  }

  const complete = SIM_BOARD.slots.every(Boolean);
  q("#btn-tr-sim-answer").disabled = !complete;
}

function simChip(opt, fromSlot) {
  const chip = node("button", "tr-sim-chip", opt.label);
  chip.type = "button";
  chip.draggable = true;
  chip.dataset.optId = opt.id;
  if (fromSlot !== undefined) chip.dataset.fromSlot = String(fromSlot);

  chip.addEventListener("dragstart", (ev) => {
    ev.dataTransfer.setData("text/plain", opt.id);
    ev.dataTransfer.effectAllowed = "move";
  });

  // Click también mueve la ficha al primer slot libre — drag-and-drop
  // real, pero sin dejar a quien no puede arrastrar (teclado, táctil
  // torpe) sin forma de avanzar.
  chip.addEventListener("click", () => {
    if (fromSlot !== undefined) {
      SIM_BOARD.slots[fromSlot] = null;
    } else {
      const free = SIM_BOARD.slots.findIndex((v) => v === null);
      if (free === -1) return;
      SIM_BOARD.slots[free] = opt.id;
    }
    renderSimBoard();
  });

  return chip;
}

/* Un drop con un `optId` que no es una opción de ESTA situación (texto
 * seleccionado en la página, un link, una ficha arrastrada desde otra
 * vista) no puede tocar el tablero: `simChip(undefined)` revienta en
 * `opt.label` y deja el render a mitad de camino, con el id basura
 * atascado en SIM_BOARD.slots para siempre (hallazgo de la revisión
 * final — el tablero quedaba inutilizable hasta reabrir el paso). */
function isValidSimOption(optId) {
  return SIM_BOARD.options.some((o) => o.id === optId);
}

function wireSimDragTargets() {
  const pool = q("#tr-sim-pool");
  pool.addEventListener("dragover", (ev) => ev.preventDefault());
  pool.addEventListener("drop", (ev) => {
    ev.preventDefault();
    const optId = ev.dataTransfer.getData("text/plain");
    if (!isValidSimOption(optId)) return;
    removeFromSlots(optId);
    renderSimBoard();
  });

  for (const li of q("#tr-sim-slots").children) {
    li.addEventListener("dragover", (ev) => ev.preventDefault());
    li.addEventListener("drop", (ev) => {
      ev.preventDefault();
      const optId = ev.dataTransfer.getData("text/plain");
      if (!isValidSimOption(optId)) return;
      const idx = Number(li.dataset.slot);
      // Soltar sobre un slot ocupado desplaza esa ficha de vuelta al
      // pool: nunca dos ids en el mismo slot, nunca el mismo id en dos
      // slots a la vez.
      removeFromSlots(optId);
      SIM_BOARD.slots[idx] = optId;
      renderSimBoard();
    });
  }
}

/* Saca `optId` de cualquier slot que lo tenga. Se llama ANTES de
 * colocarlo en el destino — es lo que evita el bug de la Review Focus
 * #4: arrastrar una ficha ya colocada a otro slot la mueve, no la
 * duplica. */
function removeFromSlots(optId) {
  const at = SIM_BOARD.slots.indexOf(optId);
  if (at !== -1) SIM_BOARD.slots[at] = null;
}

async function answerSimulation() {
  const j = SH.judge;
  if (!j || j.kind !== "simulation") return;
  if (!SIM_BOARD.slots.every(Boolean)) {
    window.SOCConsole.toast(i18nT("tr.valid.steps"), true);
    return;
  }

  const r = await api("/api/training/judge", {
    kind: "simulation", id: j.id, order: SIM_BOARD.slots,
  });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }

  showSimResult(r);
  loadPath(true);
}

function showSimResult(r) {
  // Lo de cada paso elegido va en simPicksBox; lo que faltó o falló, en
  // simImproveBox (una línea por paso, sin repetir "faltó" y "orden"). El
  // resto de la clave queda plegado en simKeyBox. Las notas sueltas no se
  // pintan: todas están dichas en uno de esos tres bloques.
  renderJudgeResult(q("#tr-sim-feedback"), { ...r, notes: [] }, simKeyBox);
  const picks = simPicksBox(r);
  q("#tr-sim-feedback").firstChild.after(picks);
  const improve = simImproveBox(r);
  if (improve) picks.after(improve);
  updateJudgeBadge(q("#tr-sim-badge"), r);
  labelNext(q("#btn-tr-sim-next"));
}

function simLabel(id) {
  const found = ((SH.judge && SH.judge.options) || []).find((o) => o.id === id);
  return found ? found.label : id;
}

/* El desglose de la nota y, paso por paso, qué hizo cada uno de los elegidos. */
function simPicksBox(r) {
  const box = node("div", "tr-reveal");
  if (r.breakdown) {
    const groups = ((r.key && r.key.relevant) || []).map((g) => [].concat(g));
    const chosen = new Set(SIM_BOARD.slots.filter(Boolean));
    const got = groups.filter((g) => g.some((id) => chosen.has(id))).length;
    const covn = groups.length
      ? i18nT("tr.fb.coverage.n", { got, n: groups.length }) : "";
    box.append(node("p", "tr-note", i18nT("tr.fb.breakdown", { ...r.breakdown, covn })));
    if (r.breakdown.capped) box.append(node("p", "tr-note", i18nT("tr.fb.cap")));
  }
  const PICK = { counts: i18nT("tr.fb.pick.counts"), valid: i18nT("tr.fb.pick.valid"),
                 late: i18nT("tr.fb.pick.late"), irrelevant: i18nT("tr.fb.pick.irrelevant"),
                 bad: i18nT("tr.fb.pick.bad"), extra: i18nT("tr.fb.pick.extra") };
  box.append(node("p", "tr-reveal-h", i18nT("tr.fb.picks")));
  const ul = node("ul", "md-list");
  for (const p of r.picks || []) {
    const li = node("li");
    li.append(node("strong", null, simLabel(p.id)),
              document.createTextNode(` — ${PICK[p.status] || p.status}.`
                + (p.why ? ` ${String(p.why).replace(/^\([^)]*\)\s*/, "")}` : "")));
    ul.append(li);
  }
  box.append(ul);
  return box;
}

/* Para mejorar: los pasos pedidos que no elegiste, cada uno con el orden
 * en que iba, y los pares que pusiste al revés. Una línea por paso: antes
 * "te faltó X" salía dos veces, una como nota de orden y otra de cobertura. */
function simImproveBox(r) {
  const key = r.key || {};
  const chosen = new Set(SIM_BOARD.slots.filter(Boolean));
  const groups = (key.relevant || []).map((g) => [].concat(g));
  const shown = new Set([...groups.flat(), ...chosen]);
  const pairs = key.required_before || [];
  const lines = [];
  for (const g of groups) {
    if (g.some((id) => chosen.has(id))) continue;
    let text = i18nT("tr.fb.missed.item",
      { item: g.map(simLabel).join(i18nT("tr.fb.either")) });
    for (const [a, b] of pairs) {
      if (g.includes(b) && shown.has(a)) text += i18nT("tr.fb.missed.after", { other: simLabel(a) });
      else if (g.includes(a) && shown.has(b)) text += i18nT("tr.fb.missed.before", { other: simLabel(b) });
    }
    lines.push(text);
  }
  for (const n of r.notes || []) {
    if (n.area === "orden" && n.verdict === "violated") lines.push(n.text);
  }
  if (!lines.length) return null;
  const box = node("div", "tr-reveal");
  box.append(node("p", "tr-reveal-h", i18nT("tr.fb.improve")));
  const ul = node("ul", "md-list");
  for (const t of lines) ul.append(node("li", null, t));
  box.append(ul);
  return box;
}

function simKeyBox(key) {
  const box = node("div", "tr-reveal");
  // Abierto, el razonamiento: es la lección. La clave entera y el costo del
  // error, plegados: lo que es de tu intento ya está arriba.
  box.append(node("p", "tr-reveal-h", i18nT("tr.fb.reasoning")));
  const why = node("div", "tr-reveal-why");
  why.innerHTML = mdBlock(key.reasoning || "");
  box.append(why);

  const full = node("details", "mx-hint tr-help");
  full.append(node("summary", null, i18nT("tr.fb.fullkey")));
  full.append(simKeyDetail(key));
  box.append(full);

  if (key.error_cost) {
    const cost = node("details", "mx-hint tr-help");
    cost.append(node("summary", null, i18nT("tr.fb.costshort")));
    const ec = node("div", "tr-reveal-why");
    ec.innerHTML = mdBlock(key.error_cost);
    cost.append(ec);
    box.append(cost);
  }
  return box;
}

/* Lo que va plegado: pasos pedidos, pares y el porqué de las no elegidas. */
function simKeyDetail(key) {
  const box = node("div");
  const labelOf = simLabel;
  const opts = (SH.judge && SH.judge.options) || [];
  const chosen = new Set(SIM_BOARD.slots.filter(Boolean));

  // Los pasos que se pedían, con su label. Una entrada puede ser una lista
  // de equivalentes: vale cualquiera.
  const slots = (key.relevant || []).map((r) => [].concat(r));
  if (slots.length) {
    box.append(node("p", "tr-reveal-h", i18nT("tr.fb.steps")));
    const ul = node("ul", "md-list");
    for (const group of slots) {
      ul.append(node("li", null, group.map(labelOf).join(i18nT("tr.fb.either"))
        + (group.length > 1 ? i18nT("tr.fb.either.note") : "")));
    }
    box.append(ul);
  }

  // S1: qué pares del orden contaban. Solo los de pasos pedidos o elegidos:
  // un par con un descarte que no se tocó se leería como contradicción.
  const shown = new Set([...slots.flat(), ...chosen]);
  const pairs = (key.required_before || []).filter(([a, b]) => shown.has(a) && shown.has(b));
  if (pairs.length) {
    box.append(node("p", "tr-reveal-h", i18nT("tr.fb.pairs")));
    const list = node("ul", "md-list");
    for (const [a, b] of pairs) list.append(node("li", null, `${labelOf(a)}  →  ${labelOf(b)}`));
    box.append(list);
  }

  // S2: las que no elegiste, con su "por qué". Las aceptables van aparte.
  const KIND = { irrelevant: i18nT("tr.fb.irrelevant"), late: i18nT("tr.fb.late"),
                 bad: i18nT("tr.fb.bad"), valid: i18nT("tr.fb.valid") };
  const rest = opts.filter((o) => key.why_not && key.why_not[o.id] && !chosen.has(o.id));
  const groups = [["tr.fb.also", rest.filter((o) => key.why_not[o.id].kind === "valid")],
                  ["tr.fb.whynot", rest.filter((o) => key.why_not[o.id].kind !== "valid")]];
  for (const [title, items] of groups) {
    if (!items.length) continue;
    box.append(node("p", "tr-reveal-h", i18nT(title)));
    const wl = node("ul", "md-list");
    for (const o of items) {
      const w = key.why_not[o.id];
      const li = node("li");
      li.append(node("strong", null, o.label),
                document.createTextNode(` — ${KIND[w.kind] || w.kind}. ${String(w.text || "").trim()}`));
      wl.append(li);
    }
    box.append(wl);
  }
  return box;
}

/* ── Corrección de un paso de criterio, compartida ───────────────────── */

/* EL VEREDICTO ES DEL INTENTO, NO DEL PASO. `state.passed_now` es si ESTE
 * intento aprobó; `state.passed` es el acumulado (se guarda el mejor). Mostrar
 * `passed` acá haría que quien acierta un drill y después lo repite mal vea
 * "aprobado" sobre una respuesta equivocada. El mapa mira `passed`; esta
 * pantalla mira `passed_now`. */
/* ── Paso tipo regla: escribir → medir → endurecer (B6) ─────────────── */

/* Los cuatro controles del cierre de CTI (spec §10.6). Es vocabulario
 * público del producto, no clave: la clave es qué control corresponde en
 * CADA escenario, y esa sale del server recién al responder. */
const DECISION_ACTIONS = ["detection", "block", "hunt", "monitor"];

/* Qué significa cada control, con un ejemplo, y a qué nivel se pregunta
 * (revisión didáctica C-53/C-45). Vocabulario público: los ejemplos son
 * genéricos y no corresponden a ningún ejercicio ni caso. Una sola guía
 * para el camino (B6) y para Práctica Sigma: lo que se define acá vale en
 * los dos lugares. */
const DECISION_GUIDE = [
  { code: "detection" }, { code: "block" }, { code: "hunt" }, { code: "monitor" },
];

// Textos en el diccionario: dec.<code>.name / .what / .ex (es y en).
function decisionGuideHtml() {
  const filas = DECISION_GUIDE.map(({ code }) =>
    `<dt>${acEsc(i18nT(`dec.${code}.name`))} <code>${acEsc(code)}</code></dt>`
    + `<dd>${acEsc(i18nT(`dec.${code}.what`))} <span class="dec-ex">`
    + `${acEsc(i18nT("dec.ex"))} ${acEsc(i18nT(`dec.${code}.ex`))}`
    + `</span></dd>`).join("");
  return '<details class="dec-guide" data-dec-guide open>'
    + `<summary>${acEsc(i18nT("dec.summary"))}</summary>`
    + `<dl>${filas}</dl>`
    + `<p>${i18nT("dec.level.html")}</p>`
    + "</details>";
}

/* El «por qué» de una solución, después de responder (C-64): el mismo
 * recuadro para la regla aprobada y para la decisión. */
function teachBox(text, titulo) {
  const box = node("div", "tr-bridge");
  box.dataset.teach = "1";
  box.append(node("p", "tr-bridge-h", titulo));
  const body = node("div", "tr-bridge-why");
  body.innerHTML = mdBlock(text);
  box.append(body);
  return box;
}

function renderRule(r) {
  const ex = r.exercise;
  const st = r.state || {};
  SH.judge = { kind: "rule", id: ex.id, available: ex.available || {} };

  q("#tr-rule-id").textContent = ex.id;
  q("#tr-rule-task-k").textContent =
    i18nT(ex.mode === "fix" ? "tr.ui.rule.broken" : "tr.ui.rule.task");
  q("#tr-rule-brief").textContent = ex.brief;

  // En un fix la regla rota ES el enunciado: sin verla no hay nada que
  // corregir. La reference_rule jamás llega al cliente (server-side).
  const broken = q("#tr-rule-broken");
  broken.hidden = !ex.broken_rule;
  if (ex.broken_rule) q("#tr-rule-broken-code").textContent = ex.broken_rule;

  // Se arranca desde la rota (fix) o en blanco (write): el ciclo es
  // editar → medir → endurecer, y el botón mide lo que hay.
  q("#tr-rule-text").value = ex.broken_rule || "";

  const badge = q("#tr-rule-badge");
  if (st.passed) {
    badge.dataset.state = "solved";
    badge.textContent = i18nT("tr.badge.measured", { best: st.best, max: st.max });
  } else if (st.attempts) {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.measures", { n: st.attempts, best: st.best, max: st.max });
  } else {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.none");
  }

  // El andamiaje sólo se ofrece si existe: los `decision` no tienen
  // scaffold (la decisión se razona, no se plantilla).
  q("#btn-tr-rule-s1").hidden = !SH.judge.available.S1;
  q("#btn-tr-rule-s2").hidden = !SH.judge.available.S2;

  q("#tr-rule-feedback").replaceChildren();
  q("#btn-tr-rule-next").hidden = true;
  loadRuleEvents(ex.id);
}

/* Muestra de eventos del ejercicio: una tabla por categoría, con los
 * nombres de campo de Sigma. El server los manda mezclados y sin marcas;
 * acá solo se dibujan. */
async function loadRuleEvents(id) {
  const panel = q("#tr-rule-events");
  const host = q("#tr-rule-events-body");
  panel.hidden = true;
  host.replaceChildren();

  const r = await api("/api/training/events", { id });
  // El alumno pudo cambiar de paso mientras llegaba la respuesta.
  if (!r.ok || !SH.judge || SH.judge.kind !== "rule" || SH.judge.id !== id) return;

  for (const group of r.groups || []) {
    const t = node("table", "tr-table");
    const head = node("tr");
    for (const col of group.columns) head.append(node("th", null, col));
    t.append(head);
    for (const row of group.rows) {
      const tr = node("tr");
      for (const col of group.columns) tr.append(node("td", null, row[col] || ""));
      t.append(tr);
    }
    const wrap = node("div", "tr-table-wrap");
    wrap.append(t);
    host.append(node("div", "tr-side-h", group.category), wrap);
  }
  panel.hidden = !(r.groups || []).length;
}

/* El veredicto es el mismo texto que la pestaña Regla: DESPLEGABLE /
 * INDESPLEGABLE / NO DETECTA. Lo que cambia es el umbral — acá manda
 * `max_fp` DEL EJERCICIO, no el límite global de despliegue. */
async function measureStepRule() {
  const j = SH.judge;
  if (!j || j.kind !== "rule") return;

  const text = q("#tr-rule-text").value;
  if (!text.trim()) {
    window.SOCConsole.toast(i18nT("tr.rule.first"), true);
    return;
  }

  const btn = q("#btn-tr-rule-measure");
  btn.disabled = true;
  btn.textContent = i18nT("console.rule.measuring");

  const r = await api("/api/training/rule",
                      { id: j.id, rule: text, stack: SH.stack });

  btn.disabled = false;
  btn.textContent = i18nT("console.rule.measure");

  const host = q("#tr-rule-feedback");
  host.replaceChildren();

  if (!r.ok) {
    // `kind: sigma`: error de formato del compilador. El mensaje ya
    // nombra el problema y hasta sugiere la alternativa.
    const box = node("div", "tr-bridge");
    box.append(node("p", "tr-bridge-h", i18nT("tr.bridge.nocompile")));
    const err = node("div", "tr-bridge-why");
    err.innerHTML = mdBlock(r.error);
    box.append(err);
    host.append(box);
    return;
  }

  const res = r.result || {};
  const ok = !!res.passed;
  host.append(verdict(ok, ok
    ? i18nT("tr.verdict.ok", { tp: res.tp, fp: res.fp, limit: res.fp_limit })
    : res.tp === 0
      ? i18nT("tr.verdict.tp0")
      : i18nT("tr.verdict.over", { tp: res.tp, fp: res.fp, limit: res.fp_limit })));

  // Panel TP/FP lado a lado: es el requisito de §15.3, y el mismo
  // lenguaje visual que la pestaña Regla del modo análisis.
  const pair = node("div", "tr-tpfp");
  for (const [label, value, hint, cls] of [
    [i18nT("console.rule.tp"), res.tp, i18nT("tr.tp.hint"),
     res.tp > 0 ? "good" : "bad"],
    [i18nT("console.rule.fp"), res.fp, i18nT("tr.fp.hint", { n: res.fp_limit }),
     res.fp <= res.fp_limit ? "good" : "bad"],
  ]) {
    const card = node("div", "tr-tpfp-card " + cls);
    card.append(node("div", "tr-tpfp-n", String(value)),
                node("div", "tr-tpfp-label", label),
                node("div", "tr-tpfp-hint", hint));
    pair.append(card);
  }
  host.append(pair);

  if (res.fp > 0 && (res.fp_sources || []).length) {
    host.append(...fpSourcesNodes(res));
  }

  // El porqué sólo viaja si la regla pasó (el server no lo manda si no):
  // explica la solución, y no hay otro escalón que la pista y la plantilla.
  if (r.teach) {
    host.append(teachBox(r.teach, i18nT("tr.fb.condition")));
  }

  updateJudgeBadge(q("#tr-rule-badge"), r);
  labelNext(q("#btn-tr-rule-next"));
  loadPath(true);
}

/* Tabla «De dónde vienen los FP»: compartida por la pestaña Regla y
 * Práctica Sigma (spec B6 §7 — mismo mapa de hardening, misma fila).
 * Devuelve los nodos para que cada llamada los agregue a SU panel. */
function fpSourcesNodes(res) {
  if (!(res.fp > 0 && (res.fp_sources || []).length)) return [];
  const out = [node("div", "tr-side-h", i18nT("console.rule.fpwhere"))];
  const t = node("table", "fp-table");
  const tr = node("tr");
  for (const c of ["n", i18nT("console.rule.fp.f.parent"), i18nT("console.rule.fp.f.cmd")]) {
    tr.append(node("th", null, c));
  }
  const head = node("thead");
  head.append(tr);
  t.append(head);
  const tb = node("tbody");
  for (const s of res.fp_sources) {
    const row = node("tr");
    row.append(node("td", null, String(s.count)),
               node("td", null, s.parent || ""),
               node("td", null, s.cmdline || ""));
    tb.append(row);
  }
  t.append(tb);
  const wrap = node("div", "tr-table-wrap");
  wrap.append(t);
  out.push(wrap);
  out.push(node("p", "tr-note",
    i18nT("console.rule.fp.map")));
  return out;
}

/* S1 = la intención, S2 = la plantilla. No es reveal: es el escalón
 * intermedio que evita el salto de "no tengo idea" a "mostrame la
 * respuesta", y se apila aparte de la medición para no borrarla. */
async function askRuleHint(level) {
  const j = SH.judge;
  if (!j || j.kind !== "rule") return;

  const r = await api("/api/training/hint",
                      { kind: "rule", id: j.id, scaffold: level });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }

  const host = q("#tr-rule-feedback");
  host.querySelectorAll("[data-hint]").forEach((n) => n.remove());
  const box = node("div", "tr-bridge");
  box.dataset.hint = level;
  box.append(node("p", "tr-bridge-h", level === "S1" ? "pista" : "plantilla"));
  const body = node("div", "tr-bridge-why");
  body.innerHTML = mdBlock(level === "S1" ? r.hint : r.template);
  box.append(body);
  host.append(box);
}

/* ── Paso tipo decisión: ¿detection, block, hunt o monitor? ──────────── */

function renderDecision(r) {
  const ex = r.exercise;
  const st = r.state || {};
  SH.judge = { kind: "decision", id: ex.id };

  q("#tr-dec-id").textContent = ex.id;
  q("#tr-dec-brief").textContent = ex.brief;

  // Las cuatro a la vista, como en el drill: elegir y después comparar
  // con la clave es el punto — un <select> escondría las alternativas.
  // La guía va ENTRE la consigna y los botones: antes de elegir hay que
  // saber qué significa cada control (C-53).
  const filaAcciones = q("#tr-dec-act");
  filaAcciones.parentElement.querySelectorAll("[data-dec-guide]")
    .forEach((n) => n.remove());
  filaAcciones.insertAdjacentHTML("beforebegin", decisionGuideHtml());
  pickRow(filaAcciones, DECISION_ACTIONS);

  const badge = q("#tr-dec-badge");
  if (st.passed) {
    badge.dataset.state = "solved";
    badge.textContent = i18nT("tr.badge.pass", { best: st.best, max: st.max });
  } else if (st.attempts) {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.compound", { n: st.attempts, best: st.best, max: st.max });
  } else {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.unanswered");
  }

  q("#tr-dec-why").value = "";
  decCounter();
  q("#tr-dec-feedback").replaceChildren();
  q("#btn-tr-dec-next").hidden = true;
}

/* El mínimo de 20 caracteres se dice ANTES de que el server lo rechace,
 * igual que en el drill: un rechazo por una regla que no estaba escrita
 * es la misma clase de fallo. */
function decCounter() {
  const n = q("#tr-dec-why").value.trim().length;
  const req = q("#tr-dec-why-req");
  req.textContent = n >= 20
    ? i18nT("tr.chars.ok", { n })
    : i18nT("tr.chars.min", { n });
  req.dataset.ok = String(n >= 20);
}

async function answerStepDecision() {
  const j = SH.judge;
  if (!j || j.kind !== "decision") return;

  const payload = {
    id: j.id,
    action: q("#tr-dec-act").dataset.value || "",
    justification: q("#tr-dec-why").value,
  };

  if (!payload.action) {
    window.SOCConsole.toast(i18nT("tr.valid.control"), true);
    return;
  }
  if (payload.justification.trim().length < 20) {
    window.SOCConsole.toast(i18nT("tr.valid.why"),
                            true);
    return;
  }

  const r = await api("/api/training/decision", payload);
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }

  renderJudgeResult(q("#tr-dec-feedback"), r, decisionKeyBox);
  if (r.teach) {
    q("#tr-dec-feedback").append(
      teachBox(r.teach, i18nT("tr.fb.control")));
  }
  updateJudgeBadge(q("#tr-dec-badge"), r);
  labelNext(q("#btn-tr-dec-next"));
  loadPath(true);
}

/* La clave de una decisión: la acción correcta y los grupos de
 * sinónimos que la justificación tenía que tocar. Es la corrección
 * post-respuesta, igual que `drillKeyBox`. */
function decisionKeyBox(key) {
  const box = node("div", "tr-reveal");
  box.append(node("p", "tr-reveal-h", i18nT("tr.key")));
  box.append(node("p", "tr-note", `${i18nT("tr.key.action")} ${key.action}`));
  if ((key.keywords || []).length) {
    box.append(node("p", "tr-reveal-h",
      i18nT("tr.fb.groups")));
    for (const grupo of key.keywords) {
      box.append(node("p", "tr-note",
        Array.isArray(grupo) ? grupo.join(" · ") : String(grupo)));
    }
  }
  return box;
}

/* Después de corregir texto libre: la confusión de concepto (si hubo)
 * como motivo, y debajo la respuesta de referencia. */
function referenceNodes(confusion, model) {
  const out = [];
  for (const c of confusion || []) {
    out.push(node("p", "ref-confusion", i18nT("tr.ref.confusion", { v: c })));
  }
  if (typeof model === "string" && model) {
    const box = node("div", "ref-answer");
    box.append(node("p", "ref-answer-h", i18nT("tr.ref.label")),
               node("p", "ref-answer-t", model));
    out.push(box);
  }
  return out;
}

/* El server nombra cada criterio con su código interno (`confidence`, `why`,
 * `accion`…): acá se muestra en el idioma elegido. Un código sin traducción
 * se ve tal cual, mejor que una fila sin nombre. */
function areaLabel(area) {
  const key = "tr.area." + area;
  const label = i18nT(key);
  return label && label !== key ? label : area;
}

function renderJudgeResult(host, r, keyBox) {
  host.replaceChildren();
  const st = r.state || {};
  const now = !!st.passed_now;

  host.append(verdict(now,
    `${r.score}/${r.max} — ` + (now
      ? i18nT("tr.fb.pass")
      : i18nT("tr.fb.below", { n: Math.ceil(r.max * 0.6), m: r.max }))));

  if (!now && st.passed) {
    host.append(node("p", "tr-note",
      i18nT("tr.fb.best", { best: st.best, max: st.max })));
  }

  if (r.notes && r.notes.length) {
    const list = node("div", "tr-notes");
    for (const n of r.notes) {
      const item = node("div", "tr-note-row");
      item.dataset.verdict = n.verdict || "partial";
      item.append(node("span", "tr-note-area", areaLabel(n.area)));
      const txt = node("div", "tr-note-text");
      txt.innerHTML = mdBlock(n.text);
      item.append(txt);
      list.append(item);
    }
    host.append(list);
  }

  host.append(...referenceNodes(r.confusion, r.model));
  if (r.key) host.append(keyBox(r.key));
}

function updateJudgeBadge(badge, r) {
  const st = r.state || {};
  if (st.passed) {
    badge.dataset.state = "solved";
    badge.textContent = i18nT("tr.badge.pass", { best: st.best, max: st.max });
  } else if (st.attempts) {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.compound", { n: st.attempts, best: st.best, max: st.max });
  } else {
    badge.dataset.state = "new";
    badge.textContent = i18nT("tr.badge.unanswered");
  }
}

/* ── Entrenamiento: un ejercicio ─────────────────────────────────────── */

async function openExercise(id, scaffold, blockId, quiet) {
  const r = await api("/api/training/exercise",
    { id, stack: SH.stack, scaffold: scaffold || SH.scaffold });
  if (!r.ok) {
    if (!quiet) window.SOCConsole.toast(r.error, true);   // ver openStep
    return;
  }

  SH.exercise = r.exercise;
  SH.exercise.state = r.state;
  SH.exercise.next = r.next;
  SH.step = { kind: "exercise", id, block: blockId || stepBlock("exercise", id) };
  SH.judge = null;
  // Acordeón: abrir un ejercicio abre su bloque, como en openStep.
  if (SH.step.block) SH.openBlock = SH.step.block;
  saveNav();

  showView("exercise");
  renderExercise();
  renderPath();   // para mover el "estás acá" del mapa
  q("#tr-ex").scrollIntoView({ block: "nearest" });

  // S3 como default (2026-12-07): la solución nunca viaja con
  // /exercise (invariante de la sección 1), pero elegir "S3 · respuesta"
  // en Opciones ES pedirla — se pide acá con la misma función del botón
  // "Ver respuesta" (queda registrada como reveal; record_reveal es
  // idempotente). El guard: sólo si el ejercicio trae S3 disponible —
  // los T0 no tienen `available` y algún T1/T2 puede no traerlo.
  if (SH.exercise.scaffold === "S3"
      && SH.exercise.available && SH.exercise.available.S3) revealAnswer();
}

/* ── El slot del encabezado del ejercicio: "requiere" / "enseña" ────────
 * Dos caras, el mismo lugar (diseño aprobado 2026-11-13, boceto B0→B1):
 *
 *   ANTES de responder → `requiere:` con los operadores que el ejercicio
 *     necesita (campo `requires:` en exercises.yaml). Solo sintaxis —
 *     NUNCA nombres de tabla ni de columna, que es lo que se evalúa.
 *   DESPUÉS → `enseña:` con el resumen corto del ejercicio. Los 9 T0 de
 *     B0 traen `summary:` escrito a mano (≤30 chars) porque su primera
 *     oración de `teaches` es una frase entera que el slot corta a la
 *     mitad; el resto cae a la primera oración de `teaches`. El texto
 *     completo vive en el "por qué" de abajo (y en el tooltip, recién
 *     cuando ya está impreso en pantalla).
 *
 * Los T0 (opción múltiple) no llevan `requires:`: muestran el framing de
 * `enseña:` desde el inicio. `answered` se apoya en solved/revealed, el
 * mismo estado que pinta el badge — abrir un ejercicio ya resuelto de una
 * sesión anterior muestra `enseña:`, como corresponde. */
function headerSlotText(ex, st) {
  const answered = !!(st && (st.solved || st.revealed));
  if (!answered && ex.requires) return i18nT("tr.requires") + " " + ex.requires;
  // `summary` es un resumen escrito a mano, corto y sin respuesta: el
  // slot lo pinta entero (y, si no entra en la fila, CSS lo baja a su
  // propia línea — ver .tr-teaches[data-summary]). Sin él, la 1ª oración
  // de `teaches` — que en los T0 mide 48-125 chars y se cortaba.
  const s = ex.summary || firstSentence(ex.teaches);
  return s ? i18nT("tr.teaches") + " " + s : "";
}

/* Primera ORACIÓN del `teaches`, no su primera línea física.
 *
 * El YAML está hard-wrappeado a ~78 caracteres: `split("\n")[0]` cortaba a
 * mitad de frase ("…Antes de escribir una") y, en el T0-2, la primera
 * línea contenía la trampa entera con `**` literales, visible ANTES de
 * responder. Se colapsan los saltos, se corta en el primer cierre de
 * oración y se limpia el marcado (`**`, backtick), porque el slot es
 * textContent y lo pinta literal. Sin oración (labels cortos como
 * "where + igualdad"), se vuelve a la primera línea. */
function firstSentence(text) {
  const t = (text || "").trim();
  if (!t) return "";
  const one = t.replace(/\s+/g, " ");
  const m = one.match(/^[^.!?]*[.!?](?=\s|$)/);
  const sentence = m ? m[0] : t.split("\n")[0];
  return sentence.replace(/[`*]/g, "").trim();
}

function renderExercise() {
  const ex = SH.exercise;
  const st = ex.state || {};

  q("#tr-id").textContent = ex.id;
  const teaches = q("#tr-teaches");
  teaches.textContent = headerSlotText(ex, st);
  // `data-summary` es la señal de CSS: los T0 (con `summary` corto) pueden
  // bajar el slot a su propia línea antes de cortarse; los T1/T2, no.
  teaches.dataset.summary = ex.summary ? "1" : "";
  // El tooltip con el texto completo NUNCA se arma acá a partir de
  // `st.solved`/`st.revealed` — ese estado es histórico (persiste de una
  // sesión anterior) y, al re-abrir el ejercicio, `#tr-feedback` se vacía
  // igual (ver más abajo), así que el "por qué" no está visible en
  // pantalla todavía. Un ejercicio con trampa (T0-2) ya mostró esto: un
  // hover acá serviría la respuesta entera antes de responder/revelar DE
  // NUEVO en esta vista. `answerChoice()`/`revealAnswer()` habilitan el
  // tooltip ellos mismos, recién cuando el mismo texto ya está impreso en
  // la pantalla.
  q("#tr-teaches").title = "";

  // El nivel (T0/T1/T2) sigue siendo la dificultad del ejercicio y se muestra
  // como tal — pero ya no es lo que se navega.
  const kindTag = q("#tr-kind");
  kindTag.textContent = ex.level
  kindTag.textContent = ex.level
    ? i18nT("tr.kind.tag", { level: ex.level })
    : (ex.kind === "choice" ? i18nT("tr.kind.tag.mc") : i18nT("tr.kind.exercise"));

  const badge = q("#tr-badge");
  if (st.solved)        { badge.dataset.state = "solved";   badge.textContent = i18nT("tr.badge.solved"); }
  else if (st.revealed) { badge.dataset.state = "revealed"; badge.textContent = i18nT("tr.badge.revealed"); }
  else                  { badge.dataset.state = "new";      badge.textContent = st.attempts ? i18nT("tr.badge.attempts", { n: st.attempts }) : i18nT("tr.badge.unsolved"); }

  q("#tr-task").innerHTML = mdLite(ex.task || ex.question || "");
  q("#tr-feedback").replaceChildren();
  if (st.solved) labelNext(q("#btn-tr-next"));
  else q("#btn-tr-next").hidden = true;

  // El criterio, antes de responder.
  const expect = q("#tr-expect");
  expect.replaceChildren();
  if (ex.expect && ex.expect.length) {
    expect.hidden = false;
    expect.append(node("span", "tr-expect-k", i18nT("tr.expect")));
    for (const e of ex.expect) expect.append(node("span", "tr-expect-v", e));
  } else {
    expect.hidden = true;
  }

  const isChoice = ex.kind === "choice";
  q("#tr-choices").hidden = !isChoice;
  q("#tr-query-block").hidden = isChoice;

  if (isChoice) { renderChoices(); return; }

  q("#tr-stack-chip").textContent = ex.stack.toUpperCase();
  q("#tr-scaffold-tag").textContent = `${ex.scaffold} — ${ex.scaffold_help}`;

  const ta = q("#tr-query");
  // La plantilla se carga sola cuando el andamiaje es S2. Es el escalón que
  // faltaba: una query a medio escribir enseña más que un cuadro vacío.
  ta.value = ex.template || "";
  ta.placeholder = ex.hint
    ? ex.hint
    : (ex.scaffold === "S0" ? i18nT("tr.scaffold.nohelp")
                            : i18nT("tr.ph.query"));

  // Los botones de ayuda solo aparecen si el ejercicio tiene esa ayuda.
  const av = ex.available || {};
  q("#btn-tr-s1").hidden = !av.S1;
  q("#btn-tr-s2").hidden = !av.S2;
  q("#btn-tr-s3").hidden = !av.S3;
}

function renderChoices(result) {
  const ex = SH.exercise;
  const host = q("#tr-choices");
  host.replaceChildren();

  ex.options.forEach((text, i) => {
    const b = node("button", "tr-choice");
    b.type = "button";
    b.append(node("span", "tr-choice-k", String.fromCharCode(97 + i) + ")"),
             node("span", "tr-choice-t", text));

    if (result) {
      b.disabled = true;
      if (i === result.correct) b.dataset.pick = "right";
      else if (i === result.chosen) b.dataset.pick = "wrong";
    } else {
      b.addEventListener("click", () => answerChoice(i));
    }
    host.append(b);
  });
}

async function answerChoice(index) {
  const ex = SH.exercise;
  const r = await api("/api/training/check",
    { id: ex.id, stack: SH.stack, choice: index });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }

  ex.state = r.state;
  // El slot cambia de cara recién acá: "requiere" → "enseña" (o sigue en
  // "enseña:" si era un T0, que no tiene `requires`).
  q("#tr-teaches").textContent = headerSlotText(ex, ex.state);
  renderChoices(r.result);
  q("#tr-badge").textContent = r.state.solved ? i18nT("tr.badge.solved") : i18nT("tr.badge.attempts", { n: r.state.attempts });
  q("#tr-badge").dataset.state = r.state.solved ? "solved" : "new";

  const fb = q("#tr-feedback");
  fb.replaceChildren();
  fb.append(verdict(r.result.ok,
    r.result.ok ? i18nT("tr.answer.correct") : i18nT("tr.answer.wrong")));

  // La explicación va SIEMPRE, acertando o no: el T0-2 (DNS) enseña algo
  // que no se deduce de haber elegido bien.
  if (r.result.explain) {
    const why = node("div", "tr-reveal");
    why.append(node("p", "tr-reveal-h", i18nT("tr.reveal.why")));
    const body = node("div", "tr-reveal-why");
    body.innerHTML = mdLite(r.result.explain);
    why.append(body);
    fb.append(why);
    // Recién acá el tooltip del header es seguro: el mismo texto ya está
    // impreso arriba, en el "por qué" que se acaba de appendear.
    q("#tr-teaches").title = r.result.explain;
  }

  afterAnswer(r);
}

async function runExercise() {
  const ex = SH.exercise;
  const r = await api("/api/training/check",
    { id: ex.id, stack: SH.stack, query: q("#tr-query").value });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }

  ex.state = r.state;
  // "requiere" → "enseña" al resolver. Un intento fallido mantiene
  // "requiere:": sigue necesitando los operadores para reintentar.
  q("#tr-teaches").textContent = headerSlotText(ex, ex.state);
  const res = r.result;
  const fb = q("#tr-feedback");
  fb.replaceChildren();

  if (res.ok) {
    fb.append(verdict(true, i18nT("tr.answer.rows", { count: res.count, cols: res.columns.length })));
    fb.append(resultTable(res));
  } else if (res.stage === "checked") {
    fb.append(verdict(false, i18nT("tr.answer.notrequested")));
    const ul = node("ul", "tr-problems");
    for (const p of res.problems) ul.append(node("li", null, p));
    fb.append(ul, resultTable(res));
  } else {
    fb.append(verdict(false, res.stage === "hole"
      ? i18nT("tr.answer.gaps")
      : i18nT("tr.answer.rejected")));
    fb.append(node("div", "tr-msg", res.message));
    if (res.bridge) fb.append(bridgeBox(res.bridge));
  }

  // El badge refleja el estado nuevo sin recargar el ejercicio entero.
  const badge = q("#tr-badge");
  if (ex.state.solved) { badge.dataset.state = "solved"; badge.textContent = i18nT("tr.badge.solved"); }
  else { badge.dataset.state = "new"; badge.textContent = `${ex.state.attempts} intento(s)`; }

  afterAnswer(r);
}

/* Después de responder: el mapa y la puerta se recargan, y recién entonces
 * se arma el botón de avanzar. El orden importa — `labelNext()` lee `SH.path`
 * para saber qué viene, así que etiquetarlo antes de refrescar mostraría el
 * paso recién resuelto como pendiente. */
async function afterAnswer(r) {
  SH.exercise.next = r.next;
  await loadPath(true);
  if (r.state.solved) labelNext(q("#btn-tr-next"));
  else q("#btn-tr-next").hidden = true;
}

function verdict(ok, text) {
  const v = node("div", "tr-verdict");
  v.dataset.ok = String(!!ok);
  v.append(node("span", "tr-verdict-mark", ok ? "✓" : "✗"),
           node("span", null, text));
  return v;
}

function resultTable(res) {
  const wrap = node("div", "tr-table-wrap");
  if (!res.columns || !res.columns.length || !res.rows || !res.rows.length) {
    wrap.append(node("div", "tr-table-meta", i18nT("tr.answer.norows")));
    return wrap;
  }

  const table = node("table", "tr-table");
  const thead = node("thead");
  const hr = node("tr");
  for (const c of res.columns) hr.append(node("th", null, c));
  thead.append(hr);

  const tbody = node("tbody");
  for (const row of res.rows.slice(0, 20)) {
    const tr = node("tr");
    for (const c of res.columns) {
      const v = row[c];
      tr.append(node("td", null, v === null || v === undefined ? "—" : String(v)));
    }
    tbody.append(tr);
  }
  table.append(thead, tbody);
  wrap.append(table);

  const shown = Math.min(res.rows.length, 20);
  wrap.append(node("div", "tr-table-meta",
    i18nT("tr.rows", { shown: shown, count: res.count }) + (res.truncated ? " " + i18nT("tr.truncated") : "")));
  return wrap;
}

function bridgeBox(bridge) {
  const box = node("div", "tr-bridge");
  box.append(node("p", "tr-bridge-h", i18nT("tr.bridge.h")));
  const why = node("p", "tr-bridge-why");
  why.innerHTML = mdLite(bridge.why || "");
  box.append(why);

  const links = node("div", "tr-bridge-links");
  for (const ex of (bridge.exercises || []).slice(0, 4)) {
    const id = typeof ex === "string" ? ex : ex.id;
    if (!id) continue;
    const b = node("button", "opt-btn", id);
    b.type = "button";
    b.addEventListener("click", () => openExercise(id));
    links.append(b);
  }
  if (links.childElementCount) box.append(links);
  return box;
}

/* ── Entrenamiento: ayudas ───────────────────────────────────────────── */

async function askHint(level) {
  const ex = SH.exercise;
  const r = await api("/api/training/hint",
    { id: ex.id, stack: SH.stack, scaffold: level });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }

  const ta = q("#tr-query");
  if (r.scaffold === "S2" && r.template) {
    // Pisar lo escrito sería perder trabajo. La plantilla entra solo si el
    // editor está vacío o ya contiene una plantilla sin completar.
    const cur = ta.value.trim();
    if (!cur || /_{2,}/.test(cur)) {
      ta.value = r.template;
      window.SOCConsole.toast(i18nT("tr.template.loaded"));
    } else {
      window.SOCConsole.toast(i18nT("tr.template.something"));
      const fb = q("#tr-feedback");
      const box = node("div", "tr-reveal");
      box.append(node("p", "tr-reveal-h", i18nT("tr.s2.header")));
      const pre = node("pre", null, r.template);
      box.append(pre);
      fb.replaceChildren(box);
    }
    q("#tr-scaffold-tag").textContent = i18nT("tr.s2.tag");
    return;
  }

  if (r.scaffold === "S1") {
    const fb = q("#tr-feedback");
    const box = node("div", "tr-bridge");
    box.append(node("p", "tr-bridge-h", i18nT("tr.bridge.hint")));
    const p = node("p", "tr-bridge-why");
    p.innerHTML = mdLite(r.hint);
    box.append(p);
    fb.replaceChildren(box);
  }
}

async function revealAnswer() {
  const ex = SH.exercise;
  const r = await api("/api/training/reveal", { id: ex.id, stack: SH.stack });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }

  ex.state = r.state;
  // Ver la respuesta también cambia la cara del slot (st.revealed).
  q("#tr-teaches").textContent = headerSlotText(ex, ex.state);
  const rv = r.reveal;
  const fb = q("#tr-feedback");
  fb.replaceChildren();

  const box = node("div", "tr-reveal");
  box.append(node("p", "tr-reveal-h", i18nT("tr.reveal.answer")));

  if (rv.query) {
    box.append(node("pre", null, rv.query));
    const ta = q("#tr-query");
    if (!ta.value.trim() || /_{2,}/.test(ta.value)) ta.value = rv.query;
  } else if (rv.answer_text) {
    box.append(node("pre", null, rv.answer_text));
  }

  if (rv.explain) {
    const why = node("div", "tr-reveal-why");
    why.innerHTML = mdLite(rv.explain);
    box.append(why);
    // Mismo criterio que `answerChoice()`: recién acá es seguro, con el
    // mismo texto ya impreso en pantalla.
    q("#tr-teaches").title = rv.explain;
  }
  fb.append(box);

  const badge = q("#tr-badge");
  if (!ex.state.solved) { badge.dataset.state = "revealed"; badge.textContent = i18nT("tr.badge.revealed"); }
  loadPath(true);
}

function wireTraining() {
  // Seguimiento de "texto tecleado en el paso abierto" (stepWork, solo lo usa
  // la capa táctil: en escritorio no se registra nada). Teclear lo marca y NADA
  // lo apaga salvo cambiar de vista (showView): evaluar, pedir una pista o ver
  // la respuesta no cambian que reabrir el paso rearma los campos y tira el texto.
  if (document.documentElement.classList.contains("is-touch")) {
    q("#tr-ex").addEventListener("input", (ev) => {
      if (ev.isTrusted && ev.target.matches(STEP_FIELDS)) SH.stepDirty = true;
    });
  }
  q("#btn-tr-run").addEventListener("click", runExercise);
  q("#btn-tr-s1").addEventListener("click", () => askHint("S1"));
  q("#btn-tr-s2").addEventListener("click", () => askHint("S2"));
  q("#btn-tr-s3").addEventListener("click", revealAnswer);

  // "Continuar" abre el primer paso sin hacer. Si el camino está completo, el
  // primero del todo: repasar tiene que seguir siendo posible.
  //
  // Están los dos botones —el del estado vacío y el del encabezado— porque el
  // estado vacío deja de verse en cuanto abrís un paso, y al volver al
  // entrenamiento el paso sigue abierto (eso es lo correcto: no se pierde el
  // lugar). Sin el del encabezado, "dónde quedé" se vuelve inalcanzable.
  const resume = () => {
    const t = SH.path;
    if (!t) return;
    if (t.resume) { openStep(t.resume.kind, t.resume.id, t.resume.block); return; }
    const first = t.blocks.find((b) => !b.pending && b.items.length);
    if (first) openStep(first.items[0].kind, first.items[0].id, first.id);
    else window.SOCConsole.toast(i18nT("tr.path.complete"));
  };
  q("#btn-tr-resume").addEventListener("click", resume);
  q("#btn-tr-resume-top").addEventListener("click", resume);

  // Los cuatro botones de avanzar van al mismo lugar: el próximo paso del
  // camino. "Siguiente" no es "el próximo ejercicio del nivel" — es el ítem
  // que sigue en el bloque, y al terminarlo, el primero del bloque siguiente.
  wireCardExample();

  for (const id of ["#btn-tr-next", "#btn-tr-doc-next",
                    "#btn-tr-drill-next", "#btn-tr-esc-next",
                    "#btn-tr-sim-next", "#btn-tr-rule-next",
                    "#btn-tr-dec-next"]) {
    q(id).addEventListener("click", goNextStep);
  }

  // "console.matrix.submit.hint" vive en el markup (data-i18n en index.html).
  q("#tr-drill-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    answerMatrixDrill();
  });
  q("#tr-esc-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    answerEscalation();
  });
  q("#btn-tr-drill-mods").addEventListener("click", showModifiers);
  q("#tr-d-cost").addEventListener("input", costCounter);

  q("#btn-tr-sim-answer").addEventListener("click", answerSimulation);
  wireSimDragTargets();

  // B6 — detección (Sigma): medir la regla con ejecución doble y
  // responder la decisión. El andamiaje S1/S2 va por el mismo hint
  // que los ejercicios, con `kind` para que el server sepa a qué
  // archivo ir.
  q("#btn-tr-rule-measure").addEventListener("click", measureStepRule);
  q("#btn-tr-rule-s1").addEventListener("click", () => askRuleHint("S1"));
  q("#btn-tr-rule-s2").addEventListener("click", () => askRuleHint("S2"));
  q("#tr-dec-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    answerStepDecision();
  });
  q("#tr-dec-why").addEventListener("input", decCounter);

  // Ctrl+Enter ejecuta, como en el editor del modo análisis.
  q("#tr-query").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) {
      ev.preventDefault();
      runExercise();
    }
  });
}

/* ── Referencia de Event IDs (SPEC-v2 §3.5) ──────────────────────────── */

/* Se abre con `?` desde CUALQUIER pantalla y se cierra con Esc, sin perder el
 * paso en el que estabas. Vive fuera de las pantallas por eso mismo: si fuera
 * un panel del entrenamiento, consultar un Event ID en medio de una query del
 * modo análisis significaría salir del caso.
 *
 * `trap` es lo más valioso de cada ficha —es lo que hace que el dato no se
 * aplique mal— así que va destacado, no al final en letra chica. */

/* La sección "Event IDs de Windows" vive en dos vistas dentro del mismo
 * overlay: grilla de tarjetas colapsadas (default) y detalle de UNA tarjeta
 * a pantalla completa (reemplaza la grilla, no la tapa). `REF_EVENTS.back`
 * es la función que vuelve a la grilla desde el detalle actual, o `null` si
 * ya se está en la grilla — así el handler de Esc de `wireReference` sabe
 * si debe volver un nivel o cerrar el overlay entero (dos niveles de Esc,
 * igual que RiskClassification.tsx del otro proyecto del autor). */
const REF_EVENTS = { back: null };

function prefersReducedMotion() {
  return !!(window.matchMedia
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

async function loadReference() {
  const [r, ra, rt, rf, rs, rp, rfl] = await Promise.all([
    api("/api/training/reference", {}),
    api("/api/training/atomics", {}),
    api("/api/training/telemetry", {}),
    api("/api/training/forensics", {}),
    api("/api/training/sysmon", {}),
    api("/api/training/powershell", {}),
    api("/api/training/fields", {}),
  ]);
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("ref.load.fail"), true);
    return false;
  }
  SH.ref = r.reference;
  SH.atomics = ra.ok ? ra.reference : null;
  SH.telemetry = rt.ok ? rt.reference : null;
  SH.forensics = rf.ok ? rf.reference : null;
  SH.sysmon = rs.ok ? rs.reference : null;
  SH.powershell = rp.ok ? rp.reference : null;
  // Catálogo "Campos del lab" (blocks.load_lab_fields). Si el endpoint
  // fallara, la tarjeta no aparece en el carrusel — Referencias entera
  // sigue andando.
  SH.fields = rfl.ok ? rfl.fields : null;
  return true;
}

async function openReference() {
  if (!SH.ref || !SH.atomics || !SH.telemetry || !SH.forensics || !SH.sysmon
      || !SH.powershell || !SH.fields) {
    if (!await loadReference()) return;
  }
  // `renderReference()` SIEMPRE (no solo cuando recién se fetchea): el
  // picker Windows/Linux tiene que aparecer en CADA apertura, nunca
  // recordar la elección anterior (pedido en revisión). Reconstruir el DOM
  // desde los datos ya cacheados en `SH.*` es barato y, de paso, resetea
  // cualquier tarjeta que hubiera quedado en detalle de una apertura
  // previa — exactamente lo que el comentario de `buildEventsSection` ya
  // asumía que pasaba.
  const l1 = renderReference();
  SH.refBack = document.activeElement;
  q("#ref-overlay").hidden = false;
  l1.focus();
}

function closeReference() {
  q("#ref-overlay").hidden = true;
  if (SH.refBack && SH.refBack.focus) SH.refBack.focus({ preventScroll: true });
  SH.refBack = null;
  // El botón "✕" cierra el overlay ENTERO sin importar si había una
  // tarjeta de Event ID en detalle — limpiar el estado acá evita que la
  // próxima apertura herede un "volver" de una sesión anterior.
  REF_EVENTS.back = null;
}

function refOpen() { return !q("#ref-overlay").hidden; }

/* ── Profesor de IA (overlay) — chat EN VIVO, mismo molde que
   wireReference/closeReference/refOpen (docs/superpowers/plans/
   2026-11-04-profesor-ia-chat-en-vivo-slice1.md, Task 5). */

const TEACHER = { sending: false, back: null, noticePending: false,
                  reviewSid: null, reviewListLoaded: false };

/* Estado de revisión (spec 2026-12-13 §4/§5): `reviewSid` es el caso
   elegido en el selector "Revisar:" — null = chat normal. La selección
   es estado de UI, se pierde al cerrar el panel: cerrar y el ✕ del
   banner corren el mismo reset (`focusInput` distingue al segundo,
   que devuelve el cursor al input). */
function resetTeacherReview(focusInput) {
  q("#teacher-review-select").value = "";
  TEACHER.reviewSid = null;
  q("#teacher-review-banner").hidden = true;
  q("#teacher-review-sid").textContent = "";
  if (focusInput) focusText(q("#teacher-input"), { preventScroll: true });
}

async function openTeacherChat() {
  TEACHER.back = document.activeElement;
  // Si hay una pregunta en vuelo (`TEACHER.sending`), NO pisar el DOM --
  // `sendTeacherQuestion` todavía tiene la referencia a la burbuja
  // "Pensando…" en el `#teacher-messages` actual. Si se reabre el panel
  // mientras tanto y se vuelve a pedir `/api/state` + `replaceChildren`,
  // esa referencia queda huérfana (removerla es un no-op) y la
  // respuesta, cuando llega, se agrega sin su pregunta -- la historia
  // recién fetcheada tampoco la tiene todavía (no se persistió hasta que
  // esa llamada termina).
  if (!TEACHER.sending) {
    const r = await api("/api/state", {});
    // `/api/state` no sigue el shape {ok, ...} de los endpoints de escritura
    // -- es público y siempre disponible, nunca reporta error (mismo
    // criterio que `refreshSession()` en console.js:1072, que chequea
    // `st.session` directo). Chequear `r.ok` acá (undefined siempre)
    // vaciaba el historial en CADA reapertura del panel.
    renderTeacherMessages(r.session ? (r.session.teacher_chat || []) : []);
  }
  q("#teacher-overlay").hidden = false;
  focusText(q("#teacher-input"), { preventScroll: true });

  // Aviso proactivo post-cierre (docs/superpowers/specs/
  // 2026-11-05-perfil-aprendizaje-design.md §4) -- se entrega UNA sola
  // vez por caso (el server marca notified), así que pedirlo en cada
  // apertura del panel es seguro: una segunda vez da notice: null.
  //
  // Hallazgo Important #4 de la revisión final del plan: esto antes se
  // esperaba (`await`) ANTES de mostrar el panel -- si el LLM tardaba
  // (hasta ~45s con los 3 proveedores fallando, servidor mono-hilo), el
  // panel no aparecía y el alumno probablemente hacía doble clic. Ahora
  // el panel se muestra al toque y el aviso se agrega cuando llega, sin
  // bloquear nada. `noticePending` evita pedirlo dos veces si se reabre
  // rápido mientras el primer pedido sigue en vuelo.
  if (!TEACHER.sending && !TEACHER.noticePending) {
    TEACHER.noticePending = true;
    api("/api/teacher/pending-notice", {}).then((notice) => {
      TEACHER.noticePending = false;
      if (notice.ok && notice.notice) {
        // "teacher-msg-notice", no "teacher-msg-a": es un aviso del
        // profesor sin que el alumno haya preguntado nada, no la
        // respuesta a un Q&A (hallazgo Minor #4 -- mismo estilo que
        // renderTeacherMessages le da a un entry con kind "notice").
        appendTeacherBubble("teacher-msg-notice", notice.notice);
      }
    });
  }

  // Selector "Revisar:" (spec 2026-12-13 §4): lista de casos ya
  // evaluados, pedida una sola vez y SIN await -- mismo patrón perezoso
  // del aviso de arriba, el panel no espera por ella. Si el endpoint
  // falla, el selector se queda sólo con «chat normal» y el chat sigue
  // funcionando (Review Focus 5): un fallo acá no rompe el panel.
  if (!TEACHER.reviewListLoaded) {
    api("/api/teacher/reviewable", {}).then((r) => {
      if (!r.ok) return;
      TEACHER.reviewListLoaded = true;
      // Sólo ids y números (el server jamás manda texto de informe).
      // La lista queda cacheada: al cambiar de idioma el listener
      // soc-lang la repinta con fillTeacherReviewSelect sin volver a
      // pedirla (Fase 3.5).
      TEACHER.reviewable = r.reviewable || [];
      fillTeacherReviewSelect();
    });
  }
}

// Repinta el select «Revisar:» desde la lista cacheada. Borra todo
// menos la opción «— chat normal —» (siempre la primera, no se vuelve
// a tocar) y conserva la selección actual si el caso sigue en la lista.
function fillTeacherReviewSelect() {
  const sel = q("#teacher-review-select");
  while (sel.options.length > 1) sel.remove(1);
  for (const c of (TEACHER.reviewable || [])) {
    const opt = document.createElement("option");
    const nota = c.total == null ? i18nT("teacher.note.none")
                                 : i18nT("teacher.note.score",
                                         { total: c.total });
    opt.value = c.sid;
    opt.textContent = c.band ? `${c.sid} · ${nota} · ${c.band}`
                             : `${c.sid} · ${nota}`;
    sel.append(opt);
  }
  if (TEACHER.reviewSid) sel.value = TEACHER.reviewSid;
}

function closeTeacherChat() {
  q("#teacher-overlay").hidden = true;
  // Spec §5: la selección de revisión es estado de UI — se pierde al
  // cerrar (mismo reset que el ✕ del banner, sin foco extra).
  resetTeacherReview(false);
  if (TEACHER.back && TEACHER.back.focus) TEACHER.back.focus({ preventScroll: true });
  TEACHER.back = null;
}

function teacherOpen() { return !q("#teacher-overlay").hidden; }

function appendTeacherBubble(cls, text) {
  const host = q("#teacher-messages");
  host.append(node("p", `teacher-msg ${cls}`, text));
  host.scrollTop = host.scrollHeight;
  return host.lastElementChild;
}

function renderTeacherMessages(history) {
  const host = q("#teacher-messages");
  host.replaceChildren();
  for (const entry of history) {
    // El aviso post-cierre (hallazgo Minor #4) no es un Q&A: una sola
    // burbuja, sin la "pregunta" literal que el server guarda solo para
    // identificarlo internamente -- mostrarla confundía al alumno, que
    // nunca la escribió.
    if (entry.kind === "notice") {
      host.append(node("p", "teacher-msg teacher-msg-notice", entry.answer));
      continue;
    }
    host.append(node("p", "teacher-msg teacher-msg-q", entry.question));
    host.append(node("p", "teacher-msg teacher-msg-a", entry.answer));
  }
  host.scrollTop = host.scrollHeight;
}

async function sendTeacherQuestion() {
  if (TEACHER.sending) return;
  const input = q("#teacher-input");
  const question = input.value.trim();
  if (!question) return;
  TEACHER.sending = true;
  q("#btn-teacher-send").disabled = true;
  appendTeacherBubble("teacher-msg-q", question);
  input.value = "";
  const pending = appendTeacherBubble("teacher-msg-pending",
                                      i18nT("teacher.thinking"));
  // Preferencia por área `teacher` (sub-proyecto A): null = auto, el
  // orden gratuito de siempre. El server la valida con sanitize_ai_pref.
  // Revisión de un caso cerrado (spec 2026-12-13 §4): con un caso
  // elegido en el selector, la pregunta lleva `review_sid` y el server
  // le da al profesor el contexto de ESE caso (precede a post_close).
  const payload = { question, ai_pref: aiPref("teacher") };
  if (TEACHER.reviewSid) payload.review_sid = TEACHER.reviewSid;
  const r = await api("/api/teacher/ask", payload);
  pending.remove();
  TEACHER.sending = false;
  q("#btn-teacher-send").disabled = false;
  if (!r.ok) {
    // Hallazgo diferido de la revisión final: antes de este fix, un
    // fallo de red hacía perder la pregunta del input (ya se había
    // vaciado arriba) -- el alumno tenía que volver a escribirla.
    input.value = question;
    window.SOCConsole.toast(r.error || i18nT("teacher.toast.offline"), true);
    return;
  }
  appendTeacherBubble("teacher-msg-a", r.answer);
}

function wireTeacherChat() {
  q("#btn-teacher-close").addEventListener("click", closeTeacherChat);
  q("#teacher-overlay").addEventListener("click", (ev) => {
    if (ev.target === q("#teacher-overlay")) closeTeacherChat();
  });
  document.addEventListener("click", (ev) => {
    if (ev.target.closest("#btn-teacher-open")) openTeacherChat();
  });
  q("#teacher-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    sendTeacherQuestion();
  });
  // Selector "Revisar:" (spec 2026-12-13 §4): elegir un caso levanta el
  // banner REVISANDO: <sid>; el ✕ vuelve al chat normal (reset
  // completo con foco en el input — el mismo que cierra el panel).
  q("#teacher-review-select").addEventListener("change", (ev) => {
    TEACHER.reviewSid = ev.target.value || null;
    q("#teacher-review-banner").hidden = !TEACHER.reviewSid;
    q("#teacher-review-sid").textContent = TEACHER.reviewSid || "";
  });
  q("#btn-review-clear").addEventListener("click", () => {
    resetTeacherReview(true);
  });
  document.addEventListener("keydown", (ev) => {
    if (teacherOpen() && ev.key === "Escape") {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      closeTeacherChat();
    }
  }, true);

  // Auto-open al cerrar el ticket (spec §13.2): console.js despacha
  // soc:report-finalized SÓLO con finalize ok (un FP no tiene informe y
  // no entra). Mismo camino que el botón de arriba: openTeacherChat
  // pide el aviso enriquecido (ya con informe + evaluación) y deja el
  // panel libre para seguir preguntando con ese caso como contexto.
  window.addEventListener("soc:report-finalized", () => {
    openTeacherChat();
  });
}

/* La sección "Event IDs de Windows" (y su hermana Linux, más abajo) como
 * grilla de tarjetas colapsadas + detalle a pantalla completa (pedido en
 * revisión, inspirado en RiskClassification.tsx de otro proyecto: grilla
 * SIEMPRE colapsada — nunca un acordeón que crece y empuja a las demás— y
 * un panel de detalle que REEMPLAZA la grilla, nunca convive con ella).
 *
 * Dato-driven: no asume ningún número de eventos (hoy son 13, el código no
 * lo sabe). Cada apertura de `renderReference()` reconstruye grilla y
 * detalle desde cero, así que el estado siempre arranca en la grilla.
 *
 * Animación: "salir antes de entrar" como `AnimatePresence mode="wait"` del
 * ejemplo, pero sin esa librería — `.ref-view-leave` se agrega a la vista
 * saliente, un `setTimeout` (0 si `prefers-reduced-motion`) espera a que
 * termine antes de ocultarla y mostrar la otra. La entrada de la grilla no
 * necesita clase propia: alternar `hidden` reinicia la animación por
 * tarjeta (`.ref-card`) sola, porque `display:none → block` reinicia
 * cualquier animación CSS del subárbol.
 *
 * `onBackToPicker`: tercer nivel nuevo (carrusel de Referencias → grilla →
 * detalle). Cuando la grilla vuelve a mostrarse (desde el detalle, o al
 * entrar por primera vez desde el carrusel) `REF_EVENTS.back` pasa a ser
 * ESTA función — así Esc en la grilla vuelve al nivel superior en vez de
 * cerrar el overlay entero. `null` (sin nivel superior) preserva el
 * comportamiento viejo para quien llame a esto sin ese tercer nivel.
 *
 * `hooks` (opcional, rediseño 2026-11-11): { onGrid, onDetail }, dos
 * callbacks que reescriben el breadcrumb del header. La grilla y el
 * detalle son niveles distintos del breadcrumb ("REFERENCIAS / WINDOWS"
 * vs. "... / EVENT IDS"), y este módulo es el único que sabe en cuál de
 * los dos está. Solo la sección de Event IDs los pasa: Linux usa el mismo
 * patrón sin breadcrumb propio. */
function buildEventsSection(events, onBackToPicker, hooks) {
  const wrap = node("div", "ref-events");
  const grid = node("div", "ref-grid");
  const detail = node("div", "ref-detail");
  detail.hidden = true;

  function renderDetailContent(ev) {
    const back = node("button", "ref-detail-back small ghost");
    back.type = "button";
    back.textContent = i18nT("ref.back.events", { n: events.length });
    back.addEventListener("click", () => { if (REF_EVENTS.back) REF_EVENTS.back(); });

    const card = node("article", "ref-ev");

    const head = node("header", "ref-ev-h");
    head.append(node("span", "ref-ev-id", String(ev.id)));
    head.append(node("span", "ref-ev-n", ev.name));
    card.append(head);

    card.append(node("p", "ref-ev-q", ev.question));

    if (ev.key_fields && ev.key_fields.length) {
      const fields = node("div", "ref-fields");
      for (const f of ev.key_fields) {
        const row = node("div", "ref-field");
        row.append(node("code", "ref-field-n", f.name));
        row.append(node("span", "ref-field-w", f.why));
        fields.append(row);
      }
      card.append(fields);
    }

    if (ev.detail) {
      const d = node("div", "ref-ev-d prose");
      d.innerHTML = mdBlock(ev.detail);
      card.append(d);
    }

    if (ev.trap) {
      const trap = node("div", "ref-trap");
      trap.append(node("span", "ref-trap-k", i18nT("ref.trap")));
      const t = node("div", "ref-trap-v");
      t.innerHTML = mdBlock(ev.trap);
      trap.append(t);
      card.append(trap);
    }

    // Los comandos reales para ver/habilitar el log (What2Log, 2026-10-12).
    // Mismo estilo que .ref-fields: es la pieza que antes faltaba —
    // explicábamos el campo, no cómo activarlo.
    if (ev.how_to_enable) {
      const h = ev.how_to_enable;
      const box = node("div", "ref-enable");
      box.append(node("span", "ref-trap-k", i18nT("ref.enable")));
      const cmds = node("div", "ref-fields");
      if (h.check) {
        const row = node("div", "ref-field");
        row.append(node("code", "ref-field-n", "ver estado"));
        row.append(node("code", "ref-cmd", h.check));
        cmds.append(row);
      }
      if (h.enable) {
        const row = node("div", "ref-field");
        row.append(node("code", "ref-field-n", "habilitar"));
        row.append(node("code", "ref-cmd", h.enable));
        cmds.append(row);
      }
      if (h.view) {
        const row = node("div", "ref-field");
        row.append(node("code", "ref-field-n", "ver el log"));
        row.append(node("code", "ref-cmd", h.view));
        cmds.append(row);
      }
      box.append(cmds);
      if (h.note) {
        const note = node("p", "ref-enable-note");
        note.textContent = h.note;
        box.append(note);
      }
      card.append(box);
    }

    if (ev.source) {
      const a = node("a", "ref-src", "fuente: Microsoft Learn");
      a.href = ev.source;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      card.append(a);
    }

    detail.replaceChildren(back, card);
  }

  function showDetail(ev, cardEl) {
    REF_EVENTS.back = () => showGrid(cardEl);
    if (hooks && hooks.onDetail) hooks.onDetail();
    const delay = prefersReducedMotion() ? 0 : 160;
    grid.classList.add("ref-view-leave");
    setTimeout(() => {
      grid.hidden = true;
      grid.classList.remove("ref-view-leave");
      renderDetailContent(ev);
      detail.hidden = false;
      const back = detail.querySelector(".ref-detail-back");
      if (back) back.focus({ preventScroll: true });
    }, delay);
  }

  function showGrid(focusEl) {
    // Antes del picker esto cerraba el overlay (Esc en la grilla = tope).
    // Ahora la grilla es un nivel intermedio: Esc vuelve al nivel superior
    // (el carrusel de Referencias, para la sección de Event IDs).
    REF_EVENTS.back = onBackToPicker || null;
    if (hooks && hooks.onGrid) hooks.onGrid();
    const delay = prefersReducedMotion() ? 0 : 160;
    detail.classList.add("ref-view-leave");
    setTimeout(() => {
      detail.hidden = true;
      detail.classList.remove("ref-view-leave");
      detail.replaceChildren();
      grid.hidden = false;
      const target = focusEl || grid.querySelector(".ref-card");
      if (target && target.focus) target.focus({ preventScroll: true });
    }, delay);
  }

  for (const ev of events) {
    const cardBtn = node("button", "ref-card");
    cardBtn.type = "button";
    const head = node("div", "ref-card-h");
    head.append(node("span", "ref-card-id", String(ev.id)));
    head.append(node("span", "ref-card-n", ev.name));
    cardBtn.append(head);
    if (ev.question) cardBtn.append(node("p", "ref-card-q", ev.question));
    cardBtn.addEventListener("click", () => showDetail(ev, cardBtn));
    grid.append(cardBtn);
  }

  wrap.append(grid, detail);

  // Reset a grilla sin animación y sin mover el foco — lo usa
  // `buildTabs` al cambiar de pestaña. Si el detalle estaba abierto, el
  // breadcrumb y `REF_EVENTS.back` vuelven a la grilla aunque el panel
  // quede oculto: sin esto, volver a la pestaña Event IDs mostraría un
  // detalle "colgado" de un nivel que ya no es el vigente.
  wrap.reset = function () {
    detail.hidden = true;
    detail.replaceChildren();
    grid.hidden = false;
    REF_EVENTS.back = onBackToPicker || null;
    if (hooks && hooks.onGrid) hooks.onGrid();
  };

  return wrap;
}

/* Hermana de `buildEventsSection`, para los logs de Linux (What2Log,
 * 2026-10-12 — ver comentario de `renderReference`). Mismo patrón
 * grilla+detalle y mismas clases CSS (`.ref-grid`/`.ref-card`/
 * `.ref-detail`/`.ref-ev`/...), adaptado a los campos de Linux: no hay
 * Event ID numérico (`log_file` en vez de `id`), y `grep` puede ser un
 * string o un objeto con variantes (login/grupo con varios patrones).
 * Dato-driven: no asume 7 logs, usa `logs.length`. */
function buildLinuxSection(logs, onBackToPicker) {
  const wrap = node("div", "ref-events");
  const grid = node("div", "ref-grid");
  const detail = node("div", "ref-detail");
  detail.hidden = true;

  function renderDetailContent(l) {
    const back = node("button", "ref-detail-back small ghost");
    back.type = "button";
    back.textContent = i18nT("ref.back.logs", { n: logs.length });
    back.addEventListener("click", () => { if (REF_EVENTS.back) REF_EVENTS.back(); });

    const card = node("article", "ref-ev");

    const head = node("header", "ref-ev-h");
    head.append(node("span", "ref-ev-id", l.log_file || ""));
    head.append(node("span", "ref-ev-n", l.name));
    card.append(head);

    card.append(node("p", "ref-ev-q", l.question));

    if (l.grep) {
      const cmds = node("div", "ref-fields");
      if (typeof l.grep === "string") {
        const row = node("div", "ref-field");
        row.append(node("code", "ref-field-n", "grep"));
        row.append(node("code", "ref-cmd", l.grep));
        cmds.append(row);
      } else if (typeof l.grep === "object") {
        // Varias variantes (ej. grupo creado / miembro agregado / ...).
        for (const [label, cmd] of Object.entries(l.grep)) {
          const row = node("div", "ref-field");
          // La variante es rótulo para el alumno: va por el diccionario
          // (ref.grep.<variante>); una nueva sin clave queda tal cual.
          const lk = `ref.grep.${label.replace(/ /g, "")}`, lt = i18nT(lk);
          row.append(node("code", "ref-field-n", lt === lk ? label : lt));
          row.append(node("code", "ref-cmd", cmd));
          cmds.append(row);
        }
      }
      card.append(cmds);
    }

    if (l.detail) {
      const d = node("div", "ref-ev-d prose");
      d.innerHTML = mdBlock(l.detail);
      card.append(d);
    }

    if (l.trap) {
      const trap = node("div", "ref-trap");
      trap.append(node("span", "ref-trap-k", i18nT("ref.trap")));
      const t = node("div", "ref-trap-v");
      t.innerHTML = mdBlock(l.trap);
      trap.append(t);
      card.append(trap);
    }

    detail.replaceChildren(back, card);
  }

  function showDetail(l, cardEl) {
    REF_EVENTS.back = () => showGrid(cardEl);
    const delay = prefersReducedMotion() ? 0 : 160;
    grid.classList.add("ref-view-leave");
    setTimeout(() => {
      grid.hidden = true;
      grid.classList.remove("ref-view-leave");
      renderDetailContent(l);
      detail.hidden = false;
      const back = detail.querySelector(".ref-detail-back");
      if (back) back.focus({ preventScroll: true });
    }, delay);
  }

  function showGrid(focusEl) {
    REF_EVENTS.back = onBackToPicker || null;
    const delay = prefersReducedMotion() ? 0 : 160;
    detail.classList.add("ref-view-leave");
    setTimeout(() => {
      detail.hidden = true;
      detail.classList.remove("ref-view-leave");
      detail.replaceChildren();
      grid.hidden = false;
      const target = focusEl || grid.querySelector(".ref-card");
      if (target && target.focus) target.focus({ preventScroll: true });
    }, delay);
  }

  for (const l of logs) {
    const cardBtn = node("button", "ref-card");
    cardBtn.type = "button";
    const head = node("div", "ref-card-h");
    // El path completo ("/var/log/auth.log") desborda una tarjeta chica
    // dos logs lo comparten (auth.log) así que el nombre completo se ve
    // igual en el detalle, donde sí hay lugar. En la tarjeta alcanza el
    // nombre de archivo.
    const shortFile = (l.log_file || "").split("/").filter(Boolean).pop() || l.log_file || "";
    head.append(node("span", "ref-card-id", shortFile));
    head.append(node("span", "ref-card-n", l.name));
    cardBtn.append(head);
    if (l.question) cardBtn.append(node("p", "ref-card-q", l.question));
    cardBtn.addEventListener("click", () => showDetail(l, cardBtn));
    grid.append(cardBtn);
  }

  wrap.append(grid, detail);
  return wrap;
}

/* Carrusel navegable estilo "selección de personaje" (pedido en revisión:
 * "quiero un buen diseño... nada de cosas simples y planas"). Desde el
 * rediseño de 2026-11-11 es el ÚNICO carrusel de Referencias: el
 * sub-carrusel de Windows se reemplazó por pestañas (4 niveles → 3), así
 * que esta función solo arma el nivel 1 (5 secciones).
 *
 * items: [{ img?, label, labelInImage?, desc?, onSelect }]
 *   - img: retrato de la tarjeta. Los PNG tienen fondo transparente, así
 *     que la imagen FLOTA sobre la tarjeta (sin recuadro) — el halo de
 *     acento atrás es del CSS.
 *   - desc: una línea de descripción. Solo se muestra en la tarjeta
 *     central: en las laterales no hay lugar y distrae del nombre.
 *   - labelInImage: true cuando el PNG ya trae el nombre escrito adentro
 *     (Atomic Red Team, Telemetría, Triage forense) — evita un <span> de
 *     label aparte que duplicaría el texto. En falso (Windows/Linux, cuyos
 *     íconos son solo el símbolo) sí se agrega.
 *
 * Sin título propio: el breadcrumb del header (#ref-title) es el único
 * título de la hoja — un <h3> acá competía con el del header y era el
 * "desorden de títulos" que se señaló.
 *
 * Teclado (foco en el carrusel): ←/→ rota con wrap-around (de la última
 * vuelve a la primera y viceversa); Enter/Space confirma el ítem CENTRAL.
 * Click: cada tarjeta es su propio <button> con su propio handler — un
 * click en CUALQUIER tarjeta visible (central o lateral, aunque esté más
 * chica/tenue) selecciona Y confirma de una, sin pasar primero por el
 * centro con las flechas.
 *
 * Devuelve { el, focus() }: `el` es lo que hay que appendear al DOM,
 * `focus()` pone el foco en el carrusel (mismo uso que `target.focus()` en
 * `showGrid`/`showDetail` de `buildEventsSection`, más abajo). */
function buildCarousel(items, title) {
  const wrap = node("div", "ref-carousel");

  // El rail contiene las flechas Y el stage: las flechas quedan fuera de
  // la máscara del stage (que desvanece los bordes) para que no se pinten
  // fantasma en los costados.
  const rail = node("div", "ref-carousel-rail");

  const stage = node("div", "ref-carousel-stage");
  stage.tabIndex = 0;
  stage.setAttribute("role", "listbox");
  stage.setAttribute("aria-label", title);

  const prevBtn = node("button", "ref-carousel-arrow ref-carousel-arrow-prev", "‹");
  prevBtn.type = "button";
  prevBtn.setAttribute("aria-label", i18nT("ref.prev.aria"));

  const nextBtn = node("button", "ref-carousel-arrow ref-carousel-arrow-next", "›");
  nextBtn.type = "button";
  nextBtn.setAttribute("aria-label", i18nT("ref.next.aria"));

  const track = node("div", "ref-carousel-track");

  const n = items.length;
  let current = 0;

  const cards = items.map((it) => {
    const card = node("button", "ref-carousel-card");
    card.type = "button";
    // La navegación de teclado vive en `stage` (las flechas rotan, Enter/
    // Space confirma el centro) — sacar las tarjetas del tab order evita
    // 3-5 paradas de Tab para llegar a donde ya llegan las flechas. El
    // click sigue andando: no depende del foco.
    card.tabIndex = -1;
    card.setAttribute("role", "option");

    if (it.img) {
      const img = node("img", "ref-carousel-img");
      img.src = it.img;
      img.alt = it.labelInImage ? (it.label || "") : "";
      card.append(img);
    }

    if (it.label && !it.labelInImage) {
      card.append(node("span", "ref-carousel-label", it.label));
    }

    if (it.desc) {
      card.append(node("span", "ref-carousel-desc", it.desc));
    }

    // "Entrar": un cuadradito chaflanado con ↵ (pedido en revisión,
    // 2026-11-11 — antes era el texto "Entrar" con la tecla al lado). Es
    // un <span>, no un <button>: la tarjeta YA es un botón y anidar bots
    // es HTML inválido. El CSS lo muestra solo en la central (`.is-center`)
    // y el click de la tarjeta es el que efectivamente entra.
    card.append(node("span", "ref-go", "↵"));

    card.addEventListener("click", () => select(items.indexOf(it), true));
    track.append(card);
    return card;
  });

  // Pie: contador "02 / 05" + puntos romboidales (una posición por
  // tarjeta) + pista de teclado. Es lo que antes resolvía el título
  // gigante, ahora que el breadcrumb es el único título de la hoja.
  const counter = node("span", "ref-counter");
  const counterNow = node("span", "ref-counter-now");
  counter.append(counterNow, node("em", null, " / " + String(n).padStart(2, "0")));
  const dots = node("div", "ref-dots");
  const dotEls = items.map(() => {
    const dot = node("span", "ref-dot");
    dots.append(dot);
    return dot;
  });

  function render() {
    cards.forEach((card, i) => {
      let d = i - current;
      if (d > n / 2) d -= n;
      if (d < -n / 2) d += n;
      card.style.setProperty("--d", String(d));
      card.classList.remove("is-center", "is-near", "is-far", "is-hidden");
      if (d === 0) card.classList.add("is-center");
      else if (Math.abs(d) === 1) card.classList.add("is-near");
      else if (Math.abs(d) === 2) card.classList.add("is-far");
      else card.classList.add("is-hidden");
      card.setAttribute("aria-selected", d === 0 ? "true" : "false");
    });
    counterNow.textContent = String(current + 1).padStart(2, "0");
    dotEls.forEach((dot, i) => dot.classList.toggle("is-on", i === current));
  }

  function select(i, confirmToo) {
    current = ((i % n) + n) % n;
    render();
    if (confirmToo) confirm();
  }

  function confirm() {
    const it = items[current];
    if (it && typeof it.onSelect === "function") it.onSelect();
  }

  prevBtn.addEventListener("click", () => select(current - 1));
  nextBtn.addEventListener("click", () => select(current + 1));

  stage.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowLeft") { ev.preventDefault(); select(current - 1); }
    else if (ev.key === "ArrowRight") { ev.preventDefault(); select(current + 1); }
    else if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); confirm(); }
  });

  rail.append(prevBtn, stage, nextBtn);
  stage.append(track);

  const foot = node("div", "ref-carousel-foot");
  foot.append(counter, dots);
  const kbd = node("div", "ref-carousel-kbd",
    i18nT("ref.kbd"));

  wrap.append(rail, foot, kbd);
  render();

  return {
    el: wrap,
    focus() { stage.focus({ preventScroll: true }); },
  };
}

/* Barra de pestañas (rediseño 2026-11-11): reemplaza al sub-carrusel de
 * Windows. Mismo contrato que `buildCarousel` — devuelve { el, focus() } —
 * pero la navegación es por click/flechas, no por rotación: las opciones
 * están siempre a la vista, sin un nivel de ida y vuelta para elegir una
 * de tres.
 *
 * items: [{ label, count?, title?, panel }] — `count` (si existe) se muestra en la
 * pestaña como el "13" de "Event IDs 13"; `title` (si existe) va como
 * tooltip de la pestaña (el "para qué es" de Campos del lab); `panel` es
 * el bloque que se muestra/oculta. El primer ítem queda activo.
 *
 * Al cambiar de pestaña se resetea la sección de Event IDs si estaba en
 * detalle (`.reset()` que `buildEventsSection` cuelga de su wrap): un
 * detalle abierto en una pestaña que no se está viendo dejaría el
 * breadcrumb y `REF_EVENTS.back` apuntando a un nivel que no corresponde. */
function buildTabs(items) {
  const bar = node("div", "ref-tabs");
  bar.setAttribute("role", "tablist");

  let current = 0;
  const tabs = items.map((it, i) => {
    const tab = node("button", "ref-tab");
    tab.type = "button";
    tab.setAttribute("role", "tab");
    tab.append(document.createTextNode(it.label));
    if (it.count != null) tab.append(node("span", "ref-tab-n", String(it.count)));
    // `title` = el "para qué es" (Campos del lab): el tooltip deja
    // elegir la tabla sin tener que abrirla una por una.
    if (it.title) tab.title = it.title;
    tab.addEventListener("click", () => select(i));
    bar.append(tab);
    return tab;
  });

  // Navegación por flechas dentro de la barra (convención ARIA de tabs).
  // Se corta la burbuja: si no, la flecha también movería el foco de la
  // pantalla de menú que sigue escuchando en `document`.
  bar.addEventListener("keydown", (ev) => {
    if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
    ev.preventDefault();
    ev.stopPropagation();
    const step = ev.key === "ArrowRight" ? 1 : -1;
    select(((current + step) % items.length + items.length) % items.length);
    tabs[current].focus();
  });

  // `silent` en la activación inicial: `buildTabs` corre DENTRO de
  // `renderReference`, antes de que se abra el overlay — sin `silent`,
  // el hook de la grilla de Event IDs reescribiría el breadcrumb a
  // "REFERENCIAS / WINDOWS" y el overlay abriría en el nivel 1 ya
  // mostrando el nivel 2.
  function select(i, silent) {
    current = i;
    items.forEach((it, j) => {
      const on = i === j;
      const tab = tabs[j];
      tab.classList.toggle("is-on", on);
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.tabIndex = on ? 0 : -1;
      it.panel.hidden = !on;
      if (!silent) {
        const sec = it.panel.querySelector(".ref-events");
        if (sec && sec.reset) sec.reset();
      }
    });
  }

  select(0, true);

  return {
    el: bar,
    focus() { tabs[current].focus({ preventScroll: true }); },
  };
}

/* ── "Campos del lab": catálogo de columnas por tabla ──────────────────
 * Derivado en el servidor desde schema/mappings/*.yaml
 * (blocks.load_lab_fields): una pestaña por tabla KQL y, en cada una, la
 * base de búsqueda SPL, lo que distingue al tipo (event id / filtro KQL /
 * sourcetype Linux) y las columnas en los dos stacks con su glosa.
 *
 * Es el "antes de los ejercicios" del camino B0→B1: los nombres de
 * columna son el conocimiento que T1/T2 evalúan, así que no pueden vivir
 * dentro del ejercicio — se publican acá, como referencia abrible desde
 * cualquier pantalla. */
function buildFieldsSection(doc) {
  const wrap = node("div", "ref-fields-catalog");

  const intro = node("div", "ref-intro prose");
  intro.innerHTML = mdBlock(
    i18nT("ref.fields.intro"));
  wrap.append(intro);

  const items = (doc.tables || []).map((t) => {
    const panel = node("div", "ref-tab-panel");
    panel.hidden = true;

    // El "para qué es" de la pestaña (kql.yaml `table_docs`): elegir la
    // tabla sin tener que abrirla. En T1-16 no se distinguía SigninLogs
    // de AADNonInteractiveUserSignInLogs — las dos traen
    // UserPrincipalName, y hasta acá no había una frase que las separe.
    if (t.desc) {
      panel.append(node("p", "ref-tab-desc", t.desc));
    }

    // Una línea por tipo que vive en esta tabla: base SPL + lo que la
    // distingue de las demás (event id, filtro KQL, sourcetype Linux).
    for (const s of t.sources) {
      const line = node("div", "lab-src");
      line.append(node("span", "lab-src-t", s.type));
      line.append(node("code", "lab-src-base", s.spl));
      if (s.spl_event) {
        line.append(node("code", "lab-src-k", "SPL · " + s.spl_event));
      }
      if (s.kql_event) {
        line.append(node("code", "lab-src-k", "KQL · " + s.kql_event));
      }
      if (s.kql_filter) {
        line.append(node("code", "lab-src-k", "KQL · " + s.kql_filter));
      }
      if (s.os && s.os.linux) {
        line.append(node("code", "lab-src-k", "Linux · " + s.os.linux));
      }
      panel.append(line);
    }

    const tbl = node("table", "md-table lab-cols");
    const hr = node("tr");
    for (const h of [i18nT("ref.fields.col.kql"), "SPL", i18nT("ref.fields.col.what")]) {
      hr.append(node("th", null, h));
    }
    const head = node("thead");
    head.append(hr);
    tbl.append(head);

    const body = node("tbody");
    for (const r of t.rows) {
      const tr = node("tr");
      const k = node("td");
      k.append(node("code", null, r.kql || "—"));
      const s = node("td");
      s.append(node("code", null, r.spl || "—"));
      tr.append(k, s, node("td", null, r.gloss));
      body.append(tr);
    }
    tbl.append(body);
    panel.append(tbl);

    return { label: t.kql, count: t.rows.length, title: t.desc, panel };
  });

  // Los paneles se crean arriba pero hay que INSERTARLOS: `buildTabs`
  // solo alterna `panel.hidden`, y un panel huérfano nunca aparece (bug
  // visto en la verificación en browser 2026-11-13: las pestañas se
  // pintaban con su conteo y el cuerpo quedaba vacío).
  if (items.length) {
    wrap.append(buildTabs(items).el);
    for (const it of items) wrap.append(it.panel);
  }

  const legend = node("div", "lab-legend");
  legend.append(node("span", null,
    i18nT("ref.fields.legend.src")));
  legend.append(node("span", null,
    i18nT("ref.fields.legend.nodata")));
  wrap.append(legend);
  return wrap;
}

/* ── Referencias — carrusel de nivel 1 + pestañas de Windows ──────────────
 * Reemplaza al picker diagonal de 2 opciones (split por `clip-path`) que
 * había antes: en revisión gustó la idea pero se pidió un carrusel de
 * verdad ("como una pantalla de selección de personaje"), y de paso notó
 * que el overlay tiene 7 secciones, no 2.
 *
 * Nivel 1 (5 opciones): Windows, Linux, Atomic Red Team, Telemetría,
 * Triage forense. DENTRO de Windows, sus 3 contenidos (Event IDs, Sysmon,
 * PowerShell) son PESTAÑAS desde el rediseño de 2026-11-11 — antes eran
 * un sub-carrusel, que sumaba un nivel entero de ida y vuelta para
 * mostrar 3 opciones fijas (4 niveles → 3). Decisión de diseño sobre
 * Sysmon/PowerShell: son telemetría específica de Windows, no secciones
 * hermanas de nivel 1.
 *
 * Se muestra SIEMPRE al abrir el overlay — no se recuerda la elección
 * entre aperturas (igual que el picker viejo).
 *
 * Esc sube un nivel por vez (mecanismo sin cambios, `REF_EVENTS.back`):
 * detalle → grilla (dentro de la pestaña Event IDs) → vista de Windows →
 * carrusel de nivel 1 → overlay entero. */
function renderReference() {
  const ref = SH.ref;

  // Breadcrumb del header: UN solo título para toda la hoja (el h3
  // "REFERENCIAS" gigante del carrusel se eliminó en este rediseño —
  // competía con el título de la vista y era el "desorden de títulos").
  // Cada salto de nivel lo reescribe desde el punto de la navegación.
  function setCrumb(parts) {
    const el = q("#ref-title");
    el.replaceChildren();
    parts.forEach((p, i) => {
      if (i) el.append(node("span", "ref-crumb-sep", "/"));
      // El último tramo se resalta en blanco solo cuando hay más de uno:
      // con un solo tramo ("REFERENCIAS") el chip entero va en acento.
      const last = i === parts.length - 1 && parts.length > 1;
      el.append(node("span", last ? "ref-crumb-here" : "ref-crumb-root", p));
    });
  }
  setCrumb([i18nT("ref.title")]);

  const body = q("#ref-body");
  body.replaceChildren();
  REF_EVENTS.back = null;

  const hasWindowsEvents = !!(ref.events && ref.events.length);
  const hasLinux = !!(ref.linux && ref.linux.logs && ref.linux.logs.length);
  // Sysmon/PowerShell viven en bloques más abajo en este archivo (sin
  // cambios de contenido), pero hace falta saber de antemano si alguno de
  // los 3 existe para decidir si Windows aparece en el carrusel de nivel 1.
  const sysmon = SH.sysmon;
  const pwsh = SH.powershell;
  const hasSysmon = !!(sysmon && sysmon.full_catalog);
  const hasPwsh = !!(pwsh && (pwsh.triage_cmdlets || pwsh.obfuscation));
  const hasWindows = hasWindowsEvents || hasSysmon || hasPwsh;

  // Transición compartida entre vistas top-level (carrusel de nivel 1 y
  // las vistas de Windows/Linux/Atomic/Telemetría/Triage) — mismo
  // "salida, esperar, entrada" que el picker viejo tenía hardcodeado dos
  // veces (`showPicker`/`showView`).
  function switchView(fromEl, toEl, focusFn) {
    if (!fromEl || fromEl === toEl) {
      if (toEl) toEl.hidden = false;
      if (focusFn) focusFn();
      return;
    }
    const delay = prefersReducedMotion() ? 0 : 160;
    fromEl.classList.add("ref-view-leave");
    setTimeout(() => {
      fromEl.hidden = true;
      fromEl.classList.remove("ref-view-leave");
      if (toEl) toEl.hidden = false;
      if (focusFn) focusFn();
    }, delay);
  }

  function focusFirstIn(view) {
    const target = view.querySelector(".ref-card") || view.querySelector(".ref-detail-back") || view;
    if (target && target.focus) target.focus({ preventScroll: true });
  }

  const l1Items = [];
  let activeTop = null; // pasa a ser `l1Node` una vez armado el carrusel

  function showLevel1() {
    REF_EVENTS.back = null;
    setCrumb([i18nT("ref.title")]);
    switchView(activeTop, l1Node, () => l1.focus());
    activeTop = l1Node;
  }
  function goTop(view, focusFn, crumb) {
    REF_EVENTS.back = showLevel1;
    setCrumb(crumb || [i18nT("ref.title")]);
    switchView(activeTop, view, focusFn);
    activeTop = view;
  }

  // Pestañas de Windows: declarado ACÁ (no dentro de un solo `if`)
  // porque Sysmon y PowerShell son bloques que están físicamente más abajo
  // en este archivo — necesitan poder sumarse a `winItems` sin que todo
  // ese código tenga que mudarse de lugar. Reemplazan al sub-carrusel de
  // 3 opciones (rediseño 2026-11-11, 4 niveles → 3): al entrar a Windows
  // ya se ve todo lo que hay adentro, sin un ida y vuelta más.
  const winArea = node("div", "ref-win-area");
  const winItems = [];
  let winTabs = null;

  let windowsView = null;
  if (hasWindows) {
    windowsView = node("div", "ref-os-view");
    windowsView.hidden = true;
    const topBack = node("button", "ref-detail-back small ghost", i18nT("ref.back"));
    topBack.type = "button";
    topBack.addEventListener("click", showLevel1);
    windowsView.append(topBack, winArea);
  }

  if (hasWindowsEvents) {
    // Panel de la pestaña "Event IDs". Sin botón "← Windows" propio: ya
    // están las pestañas arriba y el breadcrumb en el header. El
    // `onBackToPicker` es showLevel1 — Esc en la grilla vuelve a las
    // Referencias (boceto v3: "Esc vuelve a referencias"); solo el
    // detalle tiene un nivel más, hasta la grilla.
    const panel = node("div", "ref-tab-panel");
    panel.hidden = true;

    const intro = node("div", "ref-intro prose");
    intro.innerHTML = mdBlock(ref.intro);
    panel.append(intro);
    panel.append(buildEventsSection(ref.events, showLevel1, {
      onGrid: () => setCrumb([i18nT("ref.title"), "Windows"]),
      onDetail: () => setCrumb([i18nT("ref.title"), "Windows", "Event IDs"]),
    }));
    winArea.append(panel);

    winItems.push({
      label: "Event IDs",
      count: ref.events.length,
      panel,
    });
  }

  // Linux Ubuntu (What2Log, 2026-10-12). Mismo tratamiento grilla+detalle
  // que Windows, ahora elegido desde el carrusel de nivel 1 en vez del
  // picker — forma distinta de dato (no hay Event ID, hay un patrón de
  // texto en un archivo plano), misma experiencia de consulta.
  if (hasLinux) {
    const linuxView = node("div", "ref-os-view");
    linuxView.hidden = true;
    const back = node("button", "ref-detail-back small ghost", i18nT("ref.back"));
    back.type = "button";
    back.addEventListener("click", showLevel1);
    linuxView.append(back);

    linuxView.append(node("h3", null, `Linux ${ref.linux.distro || ""}`.trim()));
    if (ref.linux.note) {
      const note = node("div", "ref-intro prose");
      note.innerHTML = mdBlock(ref.linux.note);
      linuxView.append(note);
    }
    linuxView.append(buildLinuxSection(ref.linux.logs, showLevel1));
    body.append(linuxView);

    const distroLabel = ref.linux.distro ? `Linux (${ref.linux.distro})` : "Linux";
    l1Items.push({
      img: "img/os-linux.png",
      label: distroLabel,
      desc: i18nT("ref.desc.linux"),
      onSelect: () => goTop(linuxView, () => focusFirstIn(linuxView),
                            [i18nT("ref.title"), "Linux"]),
    });
  }

  // Atomic Red Team: de la técnica al comando real (2026-10-12). Sección
  // hermana de Linux, mismo motivo — es material complementario, no parte
  // de los Event IDs de Windows.
  const atomics = SH.atomics;
  if (atomics && atomics.tests && atomics.tests.length) {
    const ax = node("div", "ref-atomics");
    ax.append(node("h3", null, atomics.title || "Atomic Red Team"));
    if (atomics.intro) {
      const note = node("div", "ref-intro prose");
      note.innerHTML = mdBlock(atomics.intro);
      ax.append(note);
    }

    for (const t of atomics.tests) {
      const card = node("article", "ref-ev");
      const head = node("header", "ref-ev-h");
      head.append(node("span", "ref-ev-id", t.id));
      head.append(node("span", "ref-ev-n", t.name));
      card.append(head);
      card.append(node("p", "ref-ev-q", t.technique));

      if (t.connects_to) {
        const link = node("p", "ref-atomic-link");
        const target = t.connects_to.scenario || t.connects_to.adversary || "";
        link.textContent = i18nT("ref.connects", { target, desc: t.connects_to.describe || "" }).trim();
        card.append(link);
      }

      if (t.atomic_command) {
        const box = node("div", "ref-enable");
        box.append(node("span", "ref-trap-k", i18nT("ref.atomic.cmd")));
        const pre = node("pre", "ref-cmd ref-cmd-block", t.atomic_command.trim());
        box.append(pre);
        card.append(box);
      }

      if (t.what_it_does) {
        const d = node("div", "ref-ev-d prose");
        d.innerHTML = mdBlock(t.what_it_does);
        card.append(d);
      }

      if (t.what_gets_logged) {
        const d = node("div", "ref-ev-d prose");
        d.append(node("strong", null, i18nT("ref.lbl.logged")));
        const inner = node("div");
        inner.innerHTML = mdBlock(t.what_gets_logged);
        d.append(inner);
        card.append(d);
      }

      if (t.the_trap) {
        const trap = node("div", "ref-trap");
        trap.append(node("span", "ref-trap-k", i18nT("ref.trap")));
        const v = node("div", "ref-trap-v");
        v.innerHTML = mdBlock(t.the_trap);
        trap.append(v);
        card.append(trap);
      }

      if (t.distinguishing_fields && t.distinguishing_fields.length) {
        const fields = node("div", "ref-fields");
        for (const f of t.distinguishing_fields) {
          const row = node("div", "ref-field");
          row.append(node("code", "ref-cmd", f));
          fields.append(row);
        }
        card.append(fields);
      }

      if (t.source) {
        const a = node("a", "ref-src", i18nT("ref.atomic.src"));
        a.href = t.source;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        card.append(a);
      }

      ax.append(card);
    }

    if (atomics.further_reading && atomics.further_reading.length) {
      for (const l of atomics.further_reading) {
        const row = node("div", "ref-more-row");
        const a = node("a", "ref-more-l", l.label);
        a.href = l.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        row.append(a);
        if (l.note) row.append(node("p", "ref-more-n", l.note));
        ax.append(row);
      }
    }

    const atomicsView = node("div", "ref-os-view");
    atomicsView.hidden = true;
    const back = node("button", "ref-detail-back small ghost", i18nT("ref.back"));
    back.type = "button";
    back.addEventListener("click", showLevel1);
    atomicsView.append(back, ax);
    body.append(atomicsView);

    l1Items.push({
      img: "img/ref-atomic.png",
      label: atomics.title || "Atomic Red Team",
      labelInImage: true,
      desc: i18nT("ref.desc.atomic"),
      onSelect: () => goTop(atomicsView, () => focusFirstIn(atomicsView),
                            [i18nT("ref.title"), "Atomic Red Team"]),
    });
  }

  // DetectionLab: de dónde sale cada log (2026-10-12). Hermana de nivel 1
  // del carrusel de Referencias — antes sección siempre visible debajo del
  // picker, ahora detrás de su propia tarjeta.
  const telemetry = SH.telemetry;
  if (telemetry && telemetry.sources && telemetry.sources.length) {
    const tx = node("div", "ref-atomics");
    tx.append(node("h3", null, telemetry.title || i18nT("ref.telemetry.title")));
    if (telemetry.intro) {
      const note = node("div", "ref-intro prose");
      note.innerHTML = mdBlock(telemetry.intro);
      tx.append(note);
    }

    for (const s of telemetry.sources) {
      const card = node("article", "ref-ev");
      const head = node("header", "ref-ev-h");
      head.append(node("span", "ref-ev-n", s.name));
      card.append(head);
      card.append(node("p", "ref-ev-q", s.question));

      if (s.what_it_adds) {
        const d = node("div", "ref-ev-d prose");
        d.append(node("strong", null, i18nT("ref.lbl.adds")));
        const inner = node("div");
        inner.innerHTML = mdBlock(s.what_it_adds);
        d.append(inner);
        card.append(d);
      }

      if (s.why_it_is_missing) {
        const d = node("div", "ref-ev-d prose");
        d.append(node("strong", null, i18nT("ref.lbl.missing")));
        const inner = node("div");
        inner.innerHTML = mdBlock(s.why_it_is_missing);
        d.append(inner);
        card.append(d);
      }

      if (s.connects_to && s.connects_to.length) {
        const fields = node("div", "ref-fields");
        for (const c of s.connects_to) {
          const row = node("div", "ref-field");
          row.append(node("code", "ref-field-n", c.ref));
          row.append(node("span", "ref-field-w", c.why));
          fields.append(row);
        }
        card.append(fields);
      }

      if (s.trap) {
        const trap = node("div", "ref-trap");
        trap.append(node("span", "ref-trap-k", i18nT("ref.trap")));
        const v = node("div", "ref-trap-v");
        v.innerHTML = mdBlock(s.trap);
        trap.append(v);
        card.append(trap);
      }

      tx.append(card);
    }

    if (telemetry.further_reading && telemetry.further_reading.length) {
      for (const l of telemetry.further_reading) {
        const row = node("div", "ref-more-row");
        const a = node("a", "ref-more-l", l.label);
        a.href = l.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        row.append(a);
        if (l.note) row.append(node("p", "ref-more-n", l.note));
        tx.append(row);
      }
    }

    const telemetryView = node("div", "ref-os-view");
    telemetryView.hidden = true;
    const back = node("button", "ref-detail-back small ghost", i18nT("ref.back"));
    back.type = "button";
    back.addEventListener("click", showLevel1);
    telemetryView.append(back, tx);
    body.append(telemetryView);

    l1Items.push({
      img: "img/ref-telemetry.png",
      label: telemetry.title || i18nT("ref.telemetry.title"),
      labelInImage: true,
      desc: i18nT("ref.desc.telemetry"),
      onSelect: () => goTop(telemetryView, () => focusFirstIn(telemetryView),
                            [i18nT("ref.title"), i18nT("ref.crumb.telemetry")]),
    });
  }

  // Velociraptor: cuando el log no alcanza (2026-10-12). Hermana de nivel 1.
  const forensics = SH.forensics;
  if (forensics && forensics.artifacts && forensics.artifacts.length) {
    const fx = node("div", "ref-atomics");
    fx.append(node("h3", null, forensics.title || i18nT("ref.crumb.forensic")));
    if (forensics.intro) {
      const note = node("div", "ref-intro prose");
      note.innerHTML = mdBlock(forensics.intro);
      fx.append(note);
    }

    for (const a of forensics.artifacts) {
      const card = node("article", "ref-ev");
      const head = node("header", "ref-ev-h");
      head.append(node("span", "ref-ev-n", a.name));
      card.append(head);
      card.append(node("p", "ref-ev-q", a.question));

      if (a.velociraptor_artifact) {
        const row = node("div", "ref-field");
        row.append(node("code", "ref-field-n", "artifact"));
        row.append(node("code", "ref-cmd", a.velociraptor_artifact));
        card.append(row);
      }

      if (a.what_it_gives) {
        const d = node("div", "ref-ev-d prose");
        d.append(node("strong", null, i18nT("ref.lbl.gives")));
        const inner = node("div");
        inner.innerHTML = mdBlock(a.what_it_gives);
        d.append(inner);
        card.append(d);
      }

      if (a.why_a_log_is_not_enough) {
        const d = node("div", "ref-ev-d prose");
        d.append(node("strong", null, i18nT("ref.lbl.notenough")));
        const inner = node("div");
        inner.innerHTML = mdBlock(a.why_a_log_is_not_enough);
        d.append(inner);
        card.append(d);
      }

      if (a.connects_to && a.connects_to.length) {
        const fields = node("div", "ref-fields");
        for (const c of a.connects_to) {
          const row = node("div", "ref-field");
          row.append(node("code", "ref-field-n", c.ref));
          row.append(node("span", "ref-field-w", c.why));
          fields.append(row);
        }
        card.append(fields);
      }

      if (a.trap) {
        const trap = node("div", "ref-trap");
        trap.append(node("span", "ref-trap-k", i18nT("ref.trap")));
        const v = node("div", "ref-trap-v");
        v.innerHTML = mdBlock(a.trap);
        trap.append(v);
        card.append(trap);
      }

      fx.append(card);
    }

    if (forensics.further_reading && forensics.further_reading.length) {
      for (const l of forensics.further_reading) {
        const row = node("div", "ref-more-row");
        const a = node("a", "ref-more-l", l.label);
        a.href = l.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        row.append(a);
        if (l.note) row.append(node("p", "ref-more-n", l.note));
        fx.append(row);
      }
    }

    const forensicsView = node("div", "ref-os-view");
    forensicsView.hidden = true;
    const back = node("button", "ref-detail-back small ghost", i18nT("ref.back"));
    back.type = "button";
    back.addEventListener("click", showLevel1);
    forensicsView.append(back, fx);
    body.append(forensicsView);

    l1Items.push({
      // El PNG trae el subtítulo escrito: copia .en.png con el de inglés.
      img: i18nT("ref.img.forensic"),
      label: forensics.title || i18nT("ref.crumb.forensic"),
      labelInImage: true,
      desc: i18nT("ref.desc.forensic"),
      onSelect: () => goTop(forensicsView, () => focusFirstIn(forensicsView),
                            [i18nT("ref.title"), i18nT("ref.crumb.forensic")]),
    });
  }

  // Sysmon explicado en sí mismo (2026-10-12). Ahora vive DENTRO de
  // Windows (decisión de diseño: es telemetría específica de Windows, no
  // una sección hermana de nivel 1) — catálogo completo (compacto) +
  // filosofía de diseño + fichas en profundidad, sin cambios de contenido.
  // `sysmon` ya está declarado arriba (hace falta desde el principio de
  // la función para decidir si Windows aparece en el carrusel).
  if (sysmon && sysmon.full_catalog) {
    const sx = node("div", "ref-atomics");
    sx.append(node("h3", null, sysmon.title || "Sysmon"));
    if (sysmon.intro) {
      const note = node("div", "ref-intro prose");
      note.innerHTML = mdBlock(sysmon.intro);
      sx.append(note);
    }

    if (sysmon.full_catalog.events && sysmon.full_catalog.events.length) {
      const cat = node("article", "ref-ev");
      cat.append(node("header", "ref-ev-h", i18nT("ref.sysmon.catalog", { n: sysmon.full_catalog.events.length })));
      if (sysmon.full_catalog.note) {
        const note = node("p", "ref-ev-q", sysmon.full_catalog.note.trim());
        cat.append(note);
      }
      const fields = node("div", "ref-fields");
      for (const ev of sysmon.full_catalog.events) {
        const row = node("div", "ref-field");
        row.append(node("code", "ref-field-n", `${ev.id} ${ev.name}`));
        row.append(node("span", "ref-field-w", ev.what));
        fields.append(row);
      }
      cat.append(fields);
      sx.append(cat);
    }

    if (sysmon.design) {
      const d = node("article", "ref-ev");
      d.append(node("header", "ref-ev-h", sysmon.design.title || i18nT("ref.sysmon.config")));
      if (sysmon.design.body) {
        const body2 = node("div", "ref-ev-d prose");
        body2.innerHTML = mdBlock(sysmon.design.body);
        d.append(body2);
      }
      if (sysmon.design.example) {
        const pre = node("pre", "ref-cmd ref-cmd-block", sysmon.design.example.trim());
        d.append(pre);
      }
      sx.append(d);
    }

    for (const dd of (sysmon.deep_dives || [])) {
      const card = node("article", "ref-ev");
      const head = node("header", "ref-ev-h");
      head.append(node("span", "ref-ev-id", String(dd.event_id)));
      head.append(node("span", "ref-ev-n", dd.name));
      card.append(head);
      card.append(node("p", "ref-ev-q", dd.question));

      if (dd.why_it_matters) {
        const d = node("div", "ref-ev-d prose");
        d.innerHTML = mdBlock(dd.why_it_matters);
        card.append(d);
      }

      if (dd.connects_to && dd.connects_to.length) {
        const fields = node("div", "ref-fields");
        for (const c of dd.connects_to) {
          const row = node("div", "ref-field");
          row.append(node("code", "ref-field-n", c.ref));
          row.append(node("span", "ref-field-w", c.why));
          fields.append(row);
        }
        card.append(fields);
      }

      if (dd.trap) {
        const trap = node("div", "ref-trap");
        trap.append(node("span", "ref-trap-k", i18nT("ref.trap")));
        const v = node("div", "ref-trap-v");
        v.innerHTML = mdBlock(dd.trap);
        trap.append(v);
        card.append(trap);
      }

      sx.append(card);
    }

    if (sysmon.further_reading && sysmon.further_reading.length) {
      for (const l of sysmon.further_reading) {
        const row = node("div", "ref-more-row");
        const a = node("a", "ref-more-l", l.label);
        a.href = l.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        row.append(a);
        if (l.note) row.append(node("p", "ref-more-n", l.note));
        sx.append(row);
      }
    }

    const sysmonPanel = node("div", "ref-tab-panel");
    sysmonPanel.hidden = true;
    sysmonPanel.append(sx);
    winArea.append(sysmonPanel);

    winItems.push({ label: "Sysmon", panel: sysmonPanel });
  }

  // PowerShell para SOC (2026-10-12). Mismo motivo que Sysmon: telemetría
  // de Windows, ahora adentro. `pwsh` ya está declarado arriba (mismo
  // motivo que `sysmon`).
  if (pwsh && (pwsh.triage_cmdlets || pwsh.obfuscation)) {
    const px = node("div", "ref-atomics");
    px.append(node("h3", null, pwsh.title || "PowerShell"));
    if (pwsh.intro) {
      const note = node("div", "ref-intro prose");
      note.innerHTML = mdBlock(pwsh.intro);
      px.append(note);
    }

    for (const c of (pwsh.triage_cmdlets || [])) {
      const card = node("article", "ref-ev");
      const head = node("header", "ref-ev-h");
      head.append(node("span", "ref-ev-n", c.cmdlet));
      card.append(head);
      card.append(node("p", "ref-ev-q", c.question));

      if (c.example) {
        const pre = node("pre", "ref-cmd ref-cmd-block", c.example.trim());
        card.append(pre);
      }

      if (c.connects_to) {
        const row = node("div", "ref-field");
        row.append(node("code", "ref-field-n", c.connects_to.ref));
        row.append(node("span", "ref-field-w", c.connects_to.why));
        const fields = node("div", "ref-fields");
        fields.append(row);
        card.append(fields);
      }

      if (c.trap) {
        const trap = node("div", "ref-trap");
        trap.append(node("span", "ref-trap-k", i18nT("ref.trap")));
        const v = node("div", "ref-trap-v");
        v.innerHTML = mdBlock(c.trap);
        trap.append(v);
        card.append(trap);
      }

      px.append(card);
    }

    if (pwsh.obfuscation) {
      const ob = pwsh.obfuscation;
      const card = node("article", "ref-ev");
      card.append(node("header", "ref-ev-h", ob.title || i18nT("ref.ps.obf")));
      if (ob.body) {
        const d = node("div", "ref-ev-d prose");
        d.innerHTML = mdBlock(ob.body);
        card.append(d);
      }
      if (ob.how_to_decode) {
        const d = node("div", "ref-ev-d prose");
        d.append(node("strong", null, i18nT("ref.lbl.decode")));
        const inner = node("div");
        inner.innerHTML = mdBlock(ob.how_to_decode);
        d.append(inner);
        card.append(d);
      }
      if (ob.trap) {
        const trap = node("div", "ref-trap");
        trap.append(node("span", "ref-trap-k", i18nT("ref.trap")));
        const v = node("div", "ref-trap-v");
        v.innerHTML = mdBlock(ob.trap);
        trap.append(v);
        card.append(trap);
      }
      px.append(card);
    }

    if (pwsh.further_reading && pwsh.further_reading.length) {
      for (const l of pwsh.further_reading) {
        const row = node("div", "ref-more-row");
        const a = node("a", "ref-more-l", l.label);
        a.href = l.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        row.append(a);
        if (l.note) row.append(node("p", "ref-more-n", l.note));
        px.append(row);
      }
    }

    const pwshPanel = node("div", "ref-tab-panel");
    pwshPanel.hidden = true;
    pwshPanel.append(px);
    winArea.append(pwshPanel);

    winItems.push({ label: "PowerShell", panel: pwshPanel });
  }

  // Con los paneles de Windows ya completos (Event IDs puede faltar,
  // Sysmon/PowerShell también — lo que sí haya), se arma la barra de
  // pestañas y se cierra la tarjeta "Windows" del nivel 1.
  if (windowsView) {
    winTabs = buildTabs(winItems);
    windowsView.insertBefore(winTabs.el, winArea);

    // Lecturas de ampliación del propio `ref` (event-ids.yaml): son
    // específicas de Windows (Microsoft Learn / Ultimate Windows Security),
    // así que viven DENTRO de windowsView, no sueltas en el carrusel de
    // nivel 1 — antes del carrusel este bloque se veía siempre al pie de
    // la página; con el carrusel gateando el contenido, dejarlo fuera de
    // windowsView lo mostraba en la pantalla de elección, antes de elegir
    // nada (hallazgo propio, 2026-11-10, mientras verificaba el carrusel).
    if (ref.further_reading && ref.further_reading.length) {
      const more = node("div", "ref-more");
      more.append(node("h3", null, i18nT("ref.more")));
      for (const l of ref.further_reading) {
        const row = node("div", "ref-more-row");
        const a = node("a", "ref-more-l", l.label);
        a.href = l.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        row.append(a);
        if (l.note) row.append(node("p", "ref-more-n", l.note));
        more.append(row);
      }
      windowsView.append(more);
    }

    body.append(windowsView);

    // Windows va PRIMERO en el carrusel (boceto v3 aprobado: es la tarjeta
    // central al abrir — la telemetría que se consulta todos los días). Se
    // construye al final porque sus pestañas dependen de todo lo demás, así
    // que en vez de un `push` al final de la lista se antepone con
    // `unshift`: Linux, Atomic, Telemetría y Triage quedan 02..05.
    l1Items.unshift({
      img: "img/os-windows.png",
      label: "Windows",
      desc: i18nT("ref.desc.windows"),
      onSelect: () => goTop(windowsView, () => winTabs.focus(),
                            [i18nT("ref.title"), "Windows"]),
    });
  }

  // ── Campos del lab (catálogo derivado de schema/mappings) ──────────
  // Segunda tarjeta del carrusel (boceto aprobado 2026-11-13): después
  // de Windows, antes de Linux. Sin catálogo no hay tarjeta: si el
  // endpoint falló, Referencias entera sigue funcionando sin ella.
  const fieldsDoc = SH.fields;
  if (fieldsDoc && fieldsDoc.tables && fieldsDoc.tables.length) {
    const fieldsView = node("div", "ref-os-view");
    fieldsView.hidden = true;
    const back = node("button", "ref-detail-back small ghost", i18nT("ref.back"));
    back.type = "button";
    back.addEventListener("click", showLevel1);
    fieldsView.append(back);
    fieldsView.append(buildFieldsSection(fieldsDoc));
    body.append(fieldsView);

    l1Items.splice(1, 0, {
      img: "img/ref-fields.svg",
      label: i18nT("ref.fields.title"),
      desc: i18nT("ref.desc.fields"),
      onSelect: () => goTop(fieldsView, () => focusFirstIn(fieldsView),
                            [i18nT("ref.title"), i18nT("ref.fields.title")]),
    });
  }

  // El carrusel de nivel 1 se arma AL FINAL (con `l1Items` ya completo,
  // incluida la tarjeta de Windows recién agregada arriba) y se antepone
  // al resto del contenido del overlay — es lo primero que se ve.
  const l1 = buildCarousel(l1Items, i18nT("ref.title"));
  const l1Node = l1.el;
  body.prepend(l1Node);
  activeTop = l1Node;
  // Se devuelve para que `openReference()` le dé foco DESPUÉS de sacar
  // `hidden` del overlay — acá todavía está oculto, y un elemento dentro
  // de un ancestro `hidden` no es focusable (hallazgo propio, 2026-11-10,
  // verificando el carrusel recién construido: sin esto, las flechas no
  // hacían nada hasta que el usuario tabulara o clickeara algo primero).
  return l1;
}

function wireReference() {
  q("#btn-ref-close").addEventListener("click", closeReference);

  document.addEventListener("click", (ev) => {
    if (ev.target.closest("[data-ref-open]")) openReference();
  });

  document.addEventListener("keydown", (ev) => {
    if (refOpen()) {
      // Con la referencia abierta, Esc la cierra y NO vuelve al menú: el
      // listener del menú escucha en burbuja, así que hay que cortarle el
      // evento acá. Sin esto, consultar un Event ID y cerrarlo te saca del
      // paso en el que estabas.
      //
      // Hasta 3 niveles (carrusel de Referencias → vista de Windows con
      // pestañas → grilla → detalle; grilla y pestañas comparten nivel):
      // mientras `REF_EVENTS.back` tenga una función, Esc sube un nivel.
      // Solo cierra el overlay entero cuando ya se está en el carrusel de
      // nivel 1 (`REF_EVENTS.back === null`).
      if (ev.key === "Escape") {
        ev.preventDefault();
        ev.stopImmediatePropagation();
        if (REF_EVENTS.back) { REF_EVENTS.back(); return; }
        closeReference();
      }
      // Sin atajo para ABRIR (rediseño 2026-11-11): se abre con click en
      // el botón "◆ Referencias" (`[data-ref-open]`, en la topbar de
      // Entrenamiento). El `?` viejo se sacó a pedido en revisión — chocaba
      // con el editor de queries, donde `?` es un carácter que se escribe
      // todo el tiempo.
      return;
    }
  }, true);
}

/* ── ◆ Academia (spec Academia §3.3, plan Task 7) ─────────────────────────
   Mismo molde que Referencias: overlay .ref-* reutilizado, estado en SH,
   `ACADEMIA_EVENTS.back` para el Esc jerárquico (lista ← detalle) y
   teardown con innerHTML = "" al cerrar (§3.5.1: el diagrama montado se
   descarta, no queda memoria del SVG ni del <img> del personaje).
   El catálogo GET viene SANITIZADO (sin answer/suspicious/teach): la
   única verdad de corrección llega en la respuesta del juez. */
const ACADEMIA_EVENTS = { back: null };
const ACADEMIA = { id: null, unit: null, sel: null, judged: null };

function academiaMode() {
  let m = null;
  try { m = localStorage.getItem("soc-academia-mode"); } catch (e) { m = null; }
  return (m === "junior" || m === "advanced") ? m : "junior";
}

function academiaOpen() { return !q("#academia-overlay").hidden; }

/* Escape del texto hacia innerHTML: misma disciplina que mdBlock — el
 * texto del currículo entra como texto, nunca como marcado. */
function acEsc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

// Progreso con la forma de spec §3.4:
// `progress = {"<ataque>": {"junior"|"advanced": {attempts, …}}}`.
function acSolved(id, mode) {
  const p = (SH.academia || {}).progress || {};
  const m = p[id];
  return !!(m && m[mode] && m[mode].solved);
}

function academiaCounts() {
  const attacks = ((SH.academia || {}).attacks) || [];
  const prog = ((SH.academia || {}).progress) || {};
  const out = { junior: 0, advanced: 0, units: 0 };
  for (const a of attacks) {
    const n = a.practice ? a.practice.length : 0;
    out.units += n;
    for (const mode of ["junior", "advanced"]) {
      const m = (prog[a.id] || {})[mode];
      if (!m) continue;
      if (m.units) {
        // Cuenta UNIDADES resueltas, no fichas: con 3 por ficha el
        // contador de la lista pasa a X/30.
        for (let i = 0; i < n; i++) {
          const u = m.units[String(i)];
          if (u && u.solved) out[mode]++;
        }
      } else if (m.solved) {
        out[mode] += 1;   // academia.json v1 (sin units): 1 resuelta
      }
    }
  }
  return out;
}

function acCountHtml() {
  const c = academiaCounts();
  // Barras de progreso (pulido 2026-12-06, M1-C): el texto plano no
  // transmitía avance. El porcentaje sale de los MISMOS números que ya
  // calculaba academiaCounts — acá sólo se pinta. units=0 no divide.
  const pct = (n) => Math.round(100 * n / (c.units || 1));
  return `<span class="m-prog"><span>${i18nT("ac.mode.junior")}</span>`
    + `<span class="m-bar"><i style="width:${pct(c.junior)}%"></i></span>`
    + `<b>${c.junior}/${c.units}</b></span>`
    + `<span class="m-prog"><span>${i18nT("ac.mode.adv")}</span>`
    + `<span class="m-bar"><i style="width:${pct(c.advanced)}%"></i></span>`
    + `<b>${c.advanced}/${c.units}</b></span>`;
}

function setAcademiaCrumb(parts) {
  const el = q("#academia-title");
  el.replaceChildren();
  parts.forEach((p, i) => {
    if (i) el.append(node("span", "ref-crumb-sep", "▸"));
    const last = i === parts.length - 1 && parts.length > 1;
    el.append(node("span", last ? "ref-crumb-here" : "ref-crumb-root", p));
  });
}

async function openAcademia() {
  if (!SH.academia) {
    const r = await api("/api/academy");
    if (!r.ok) {
      window.SOCConsole.toast(r.error || i18nT("ac.load.fail"), true);
      return;
    }
    SH.academia = r;
  }
  // El radio del modo persistido se setea en CADA apertura (el HTML sale
  // sin checked: la fuente de verdad es localStorage).
  const radio = q(`input[name="ac-mode"][value="${academiaMode()}"]`);
  if (radio) radio.checked = true;
  SH.academiaBack = document.activeElement;
  renderAcademiaList();
  q("#academia-overlay").hidden = false;
  const first = q("#academia-body .ac-card") || q("#btn-academia-close");
  if (first && first.focus) first.focus({ preventScroll: true });
}

function closeAcademia() {
  closeAcademiaNotes();
  q("#academia-overlay").hidden = true;
  // Teardown (§3.5.1): el diagrama y el <img> del personaje se
  // descartan; reabrir vuelve a renderizar desde el cacheado en SH.
  q("#academia-body").innerHTML = "";
  ACADEMIA.id = null;
  ACADEMIA.unit = null;
  ACADEMIA.sel = null;
  ACADEMIA.judged = null;
  MIXED.kind = null;
  MIXED.idx = 0;
  MIXED.sel = null;
  MIXED.judged = null;
  MIXED.hist = [];
  MIXED.levelId = null;
  // El botón "✕" cierra el overlay ENTERO sin importar si había un
  // detalle abierto — limpiar acá evita heredar un "volver" viejo.
  ACADEMIA_EVENTS.back = null;
  // Primero se suelta la referencia y DESPUÉS se devuelve el foco: si
  // focus() lanzara (nodo ya desprendido del DOM), el ref stale no
  // queda colgado hasta la próxima apertura (fix review final).
  const back = SH.academiaBack;
  SH.academiaBack = null;
  if (back && back.focus) back.focus({ preventScroll: true });
}

function renderAcademiaList() {
  const attacks = ((SH.academia || {}).attacks) || [];
  // Volver a la lista = cambiar de pantalla: la ventana de Notas se
  // cierra y el botón desaparece (vuelve en el detalle).
  closeAcademiaNotes();
  const notesBtn = q("[data-ac-notes]");
  if (notesBtn) notesBtn.hidden = true;
  ACADEMIA_EVENTS.back = null;
  ACADEMIA.id = null;
  ACADEMIA.unit = null;
  ACADEMIA.sel = null;
  ACADEMIA.judged = null;
  setAcademiaCrumb([i18nT("menu.academia.title")]);

  const cards = attacks.map((a) => {
    const j = acSolved(a.id, "junior");
    const v = acSolved(a.id, "advanced");
    return `<button class="ac-card" data-ac="${acEsc(a.id)}">`
      + `<h3>${acEsc(a.name)}</h3>`
      + `<p class="ac-full">${acEsc(a.full)}</p>`
      + `<p class="ac-tag">${acEsc(a.tagline)}</p>`
      + `<div class="ac-badges">`
      + (a.mitre ? `<span class="ac-mitr">${acEsc(a.mitre)}</span>` : "")
      + `<span class="ac-done${j ? " on" : ""}">${j ? "✓ " : ""}${i18nT("ac.mode.junior")}</span>`
      + `<span class="ac-done${v ? " on" : ""}">${v ? "✓ " : ""}${i18nT("ac.mode.adv")}</span>`
      + `</div></button>`;
  }).join("");

  q("#academia-body").innerHTML =
    `<div class="ac-count">${acCountHtml()}</div>`
    + `<div class="ac-list">${cards}${mixedCardHtml()}</div>`;
}

/* ── ◆ Ejercicios mixtos (tarjeta 11, spec mixtos §3.4/§3.5) ──────────
   Estado propio (MIXED) para no pisar el detalle de fichas. Navegación
   jerárquica con ACADEMIA_EVENTS.back: ejercicio → lista mixta →
   lista de fichas → cierra (Esc en wireAcademia). El catálogo GET
   llega STRIPPADO (sin answer/suspicious/teach): la única verdad de
   corrección es la respuesta del juez. La terminal guarda sólo la
   historia visible — el FS vive en el servidor (§3.5). */

/* `ruleText`/`decWhy` guardan lo ESCrito en Práctica Sigma y
 * `ruleFor`/`whyFor` de QUÉ ejercicio es cada borrador: un re-render
 * (cambio de modo junior/advanced, volver a la lista) no puede perder
 * lo que el alumno venía escribiendo, pero el borrador tampoco puede
 * colarse en otro ejercicio ni en la cara Avanzado como si fuera
 * andamiaje.
 *
 * Se capturan en cada `input` (no al pintar: pintar capturaría la
 * plantilla junior como si fuera texto del alumno). Los `*For`
 * deciden al pintar si cada borrador corresponde a este ejercicio. */
const MIXED = { kind: null, idx: 0, sel: null, judged: null, hist: [],
                levelId: null, ruleText: null, ruleFor: null,
                decWhy: null, whyFor: null };

function mixedEx(kind) {
  return (((SH.mixed || {}).exercises) || {})[kind] || [];
}

/* Clave de la sección de correos del catálogo: NO se escribe como
 * literal en este archivo (regla de casa, test_shell §6 — en código
 * esa palabra cuenta como fuga; en comentarios, no). Se toma de las
 * claves REALES que devuelve el GET, así que el YAML manda.
 *
 * `fijas` son las secciones que sí tienen nombre propio: sin la 5ª
 * (Práctica Sigma) en la lista, derivar por descarte devolvería esa
 * sección si el YAML la moviera antes que la de correos. */
function mixedMailSec() {
  const ex = ((SH.mixed || {}).exercises) || {};
  const fijas = ["scenarios", "records", "terminal", "rules"];
  return Object.keys(ex).find(
    (k) => k !== "title" && fijas.indexOf(k) < 0) || "";
}

/* Progreso: academia.json del perfil, claves `mixed` y `mixed_chain`
 * (spec §5) — mismo origen que los ✓ de las fichas. */
function mixedSolved(id, modo) {
  const p = ((((SH.mixed || {}).progress) || {}).mixed) || {};
  return !!((p[id] || {})[modo] || {}).solved;
}

/* Práctica Sigma lleva SU clave `mixed_rules` (spec B6 §7): sin
 * división junior/advanced — ese modo es andamiaje, no nivel, así que
 * un ejercicio se resuelve una sola vez. */
function mixedRuleSolved(id) {
  const p = ((((SH.mixed || {}).progress) || {}).mixed_rules) || {};
  return !!(p[id] || {}).solved;
}

function mixedName(kind, i) {
  // Las secciones con nombre propio están en el mapa; la de correos NO
  // (su clave no se escribe acá — ver mixedMailSec()).
  const rotulo = { scenarios: i18nT("ac.col.kind"), records: i18nT("ac.col.record"),
                   terminal: i18nT("iv.label.level"), rules: i18nT("ac.col.practice") };
  const base = `${rotulo[kind] || i18nT("ac.col.mail")} ${i + 1}`;
  // «SITUACIÓN 1: <title>» — el rótulo en mayúsculas más el título del
  // item (lo que ya trae el catálogo). Sin title se queda el rótulo.
  const it = mixedEx(kind)[i];
  return it && it.title ? `${base.toUpperCase()}: ${it.title}` : base;
}

function mixedCounts() {
  const c = {};
  for (const k of ["scenarios", "records", mixedMailSec()]) {
    const items = mixedEx(k);
    c[k] = { n: items.length,
             j: items.filter((it) => mixedSolved(it.id, "junior")).length,
             a: items.filter((it) => mixedSolved(it.id, "advanced")).length };
  }
  const term = mixedEx("terminal");
  c.terminal = { n: term.length,
                 done: term.filter((it) => mixedSolved(it.id, "terminal")).length,
                 unlocked: (((SH.mixed || {}).chain) || {}).unlocked || 1 };
  // Práctica Sigma: un solo contador (sin J/A) porque el progreso vive
  // en `mixed_rules`, sin dividir por el modo de andamiaje.
  const rul = mixedEx("rules");
  c.rules = { n: rul.length,
              done: rul.filter((it) => mixedRuleSolved(it.id)).length };
  return c;
}

/* Mamushka (2026-12-05): el listado NO apila las secciones (eran
 * 2817px con 60 tarjetas). Nivel 1 = tarjetas-resumen con SU
 * progreso; el click abre sólo esa sección (15 tarjetas). La 5ª
 * (Práctica Sigma) se sumó en el Task 12 del plan B6. */
function mixedSecs() {
  return [{ kind: "scenarios", name: i18nT("ac.unit.situations"),
            art: "banner-situaciones" },
          { kind: "records", name: i18nT("ac.unit.records"),
            art: "banner-registros" },
          { kind: mixedMailSec(), name: i18nT("ac.unit.emails"),
            art: "banner-correo" },
          { kind: "terminal", name: i18nT("ac.unit.term"),
            art: "banner-terminal" },
          // Arte REUTILIZADO de la Academia mientras no se exporte
          // uno propio: es la sección madre de estas prácticas (los 4
          // banners anteriores son ilustraciones hechas a medida).
          { kind: "rules", name: i18nT("ac.unit.sigma"),
            art: "banner-aprende" }];
}

function mixedSecName(kind) {
  const s = mixedSecs().find((x) => x.kind === kind);
  return s ? s.name : i18nT("ac.unit.mixed");
}

/* Cabecera de la sección: el conteo de ESTA sección, con el molde de
 * la barra vieja (J/A) y el de terminal aparte (resueltos/desbloqueados). */
function mixedSecCountHtml(kind) {
  const c = mixedCounts();
  const name = mixedSecName(kind);
  // Barras del MISMO componente que la lista global (M2-2): el
  // contador de la sección seguia en texto plano. total=0 no divide.
  const bar = (label, n, total, txt) => {
    const pct = Math.round(100 * n / (total || 1));
    return `<span class="m-prog"><span>${label}</span>`
      + `<span class="m-bar"><i style="width:${pct}%"></i></span>`
      + `<b>${txt}</b></span>`;
  };
  if (kind === "terminal") {
    return bar(i18nT("ac.filter.solved"), c.terminal.done, c.terminal.n,
               `${c.terminal.done}/${c.terminal.n}`)
      + bar(i18nT("ac.filter.unlocked"), c.terminal.unlocked, c.terminal.n,
            `${c.terminal.unlocked}`);
  }
  if (kind === "rules") {
    // Un solo contador: sin nivel junior/advanced que separar.
    const s = c.rules || { n: 0, done: 0 };
    return bar(i18nT("ac.filter.solved"), s.done, s.n, `${s.done}/${s.n}`);
  }
  const s = c[kind] || { n: 0, j: 0, a: 0 };
  return bar(name, s.j, s.n, `${s.j}/${s.n} J`)
    + bar("", s.a, s.n, `${s.a}/${s.n} A`);
}

function mixedCardHtml() {
  return `<button class="ac-card ac-card-mixed" data-ac-mixed`
    + ` aria-label="${i18nT("ac.unit.mixed")}">`
    + `<h3>${i18nT("ac.unit.mixed")}</h3>`
    + `<p class="ac-full">${i18nT("ac.mixed.counts")}</p>`
    + `<p class="ac-tag">${i18nT("ac.mixed.tag")}</p>`
    + `</button>`;
}

async function openMixed() {
  const r = await api("/api/academy/mixed", {});
  if (!r || !r.ok) {
    window.SOCConsole.toast((r && r.error) || i18nT("ac.load.short"), true);
    return;
  }
  SH.mixed = r;
  renderMixedList();
}

function renderMixedList() {
  const doc = SH.mixed;
  if (!doc || !doc.ok) return;
  closeAcademiaNotes();
  const notesBtn = q("[data-ac-notes]");
  if (notesBtn) notesBtn.hidden = true;
  ACADEMIA_EVENTS.back = renderAcademiaList;   // Esc sube a las fichas
  ACADEMIA.id = null;
  ACADEMIA.unit = null;
  ACADEMIA.sel = null;
  ACADEMIA.judged = null;
  MIXED.kind = null;
  MIXED.idx = 0;
  MIXED.sel = null;
  MIXED.judged = null;
  setAcademiaCrumb([i18nT("menu.academia.title"), i18nT("ac.unit.mixed")]);

  const c = mixedCounts();
  const card = (sec) => {
    const s = c[sec.kind] || { n: 0, j: 0, a: 0, done: 0, unlocked: 0 };
    // Meta en 2 líneas (pedido en revisión 2026-12-05): un contador por
    // línea con <br> — con el « · » de una sola línea el ancho del
    // meta cortaba «…AVANZADO / 0/15» a mitad de palabra.
    const meta = sec.kind === "terminal"
      ? `<p class="ac-meta">${i18nT("ac.filter.solved")} ${s.done}/${s.n}`
        + `<br>${i18nT("ac.filter.unlocked")} ${s.unlocked}</p>`
      : sec.kind === "rules"
        ? `<p class="ac-meta">${i18nT("ac.filter.solved")} ${s.done}/${s.n}</p>`
        : `<p class="ac-meta">${i18nT("ac.mode.junior")} ${s.j}/${s.n}`
          + `<br>${i18nT("ac.mode.adv")} ${s.a}/${s.n}</p>`;
    // Arte del autor a la derecha: JPG opaco que LLENA la tarjeta
    // (cover + right center) con la izquierda disuelta en máscara,
    // igual que el banner del menú. Sin animación: no hay still que
    // servir en reduced-motion.
    return `<button class="ac-card ac-card-art" data-mx-sec="${sec.kind}"`
      + ` aria-label="${acEsc(sec.name)}">`
      + `<img class="ac-art" src="img/${sec.art}.jpg" alt=""`
      + ` loading="lazy" decoding="async">`
      + `<h3>${acEsc(sec.name)}</h3>${meta}</button>`;
  };

  q("#academia-body").innerHTML =
    `<div class="ac-actions"><button class="small ghost" data-ac-back>`
    + `${acEsc(i18nT("ac.back"))}</button></div>`
    + `<div class="ac-list">${mixedSecs().map(card).join("")}</div>`;
}

/* Nivel 2 del mamushka: UNA sección con sus 15 ejercicios. Esc (o el
 * botón ←) vuelve a las tarjetas del nivel 1. */
function renderMixedSection(kind) {
  const doc = SH.mixed;
  if (!doc || !doc.ok) return;
  closeAcademiaNotes();
  const notesBtn = q("[data-ac-notes]");
  if (notesBtn) notesBtn.hidden = true;
  ACADEMIA_EVENTS.back = renderMixedList;   // Esc: sección → tarjetas
  ACADEMIA.id = null;
  ACADEMIA.unit = null;
  ACADEMIA.sel = null;
  ACADEMIA.judged = null;
  MIXED.kind = null;
  MIXED.idx = 0;
  MIXED.sel = null;
  MIXED.judged = null;
  const name = mixedSecName(kind);
  setAcademiaCrumb([i18nT("menu.academia.title"), i18nT("ac.unit.mixed"), name]);

  const c = mixedCounts();
  const tarjetas = kind === "terminal"
    ? mixedEx("terminal").map((it, i) => {
        const bloqueado = i >= c.terminal.unlocked;
        const resuelto = mixedSolved(it.id, "terminal");
        return `<button class="ac-card${bloqueado ? " ac-lock" : ""}"`
          + ` data-mx-kind="terminal" data-mx-idx="${i}">`
          + `<h3>${acEsc(mixedName("terminal", i))}</h3>`
          + `<div class="ac-badges">`
          + (bloqueado
            ? `<span class="ac-done">${i18nT("ac.card.locked")}</span>`
            : `<span class="ac-done${resuelto ? " on" : ""}">`
              + `${resuelto ? i18nT("ac.card.solved") : i18nT("ac.card.available")}</span>`)
          + `</div></button>`;
      }).join("")
    : kind === "rules"
      // Práctica Sigma: UN badge (resuelto/no) desde `mixed_rules` —
      // no hay par junior/advanced que mostrar.
      ? mixedEx("rules").map((it, i) => {
          const ok = mixedRuleSolved(it.id);
          return `<button class="ac-card" data-mx-kind="rules"`
            + ` data-mx-idx="${i}">`
            + `<h3>${acEsc(mixedName("rules", i))}</h3>`
            + `<div class="ac-badges">`
            + `<span class="ac-done${ok ? " on" : ""}">`
            + `${ok ? i18nT("ac.card.solved") : i18nT("ac.card.unsolved")}</span></div>`
            + `</button>`;
        }).join("")
      : mixedEx(kind).map((it, i) => {
        const j = mixedSolved(it.id, "junior");
        const v = mixedSolved(it.id, "advanced");
        return `<button class="ac-card" data-mx-kind="${kind}"`
          + ` data-mx-idx="${i}">`
          + `<h3>${acEsc(mixedName(kind, i))}</h3>`
          + `<div class="ac-badges">`
          + `<span class="ac-done${j ? " on" : ""}">${j ? "✓ " : ""}${i18nT("ac.mode.junior")}</span>`
          + `<span class="ac-done${v ? " on" : ""}">${v ? "✓ " : ""}${i18nT("ac.mode.adv")}</span>`
          + `</div></button>`;
      }).join("");

  q("#academia-body").innerHTML =
    `<div class="ac-count">${mixedSecCountHtml(kind)}</div>`
    + `<div class="ac-actions"><button class="small ghost" data-mx-back>`
    + `← ${i18nT("ac.unit.mixed")}</button></div>`
    + `<div class="mx-list">${tarjetas}</div>`;
}

function renderMixed(kind, idx) {
  const item = mixedEx(kind)[idx];
  if (!item) { renderMixedSection(kind); return; }
  MIXED.kind = kind;
  MIXED.idx = idx;
  // Historia visible POR NIVEL (spec §3.5): entrar a otro ejercicio no
  // hereda las líneas del anterior (bug visto en el smoke en vivo).
  if (MIXED.levelId !== item.id) {
    MIXED.hist = [];
    MIXED.levelId = item.id;
  }
  // Esc jerárquico (mamushka): del ejercicio se vuelve a SU sección.
  ACADEMIA_EVENTS.back = () => renderMixedSection(MIXED.kind);
  closeAcademiaNotes();
  const notesBtn = q("[data-ac-notes]");
  if (notesBtn) notesBtn.hidden = true;
  setAcademiaCrumb([i18nT("menu.academia.title"), i18nT("ac.unit.mixed"),
                    mixedName(kind, idx)]);
  if (kind === "terminal") renderMixedTerm(item);
  else if (kind === "rules") renderMixedRule(item);
  else renderMixedExercise(kind, item);
}

function renderMixedExercise(kind, item) {
  const mode = academiaMode();
  const judged = MIXED.judged;
  const parts = [];

  if (kind === "records") {
    // Mismo mecanismo que acSnippetHtml: numeración a la izquierda y
    // fila clicable sólo en Avanzado (el correo/log NO se pre-resalta).
    const pick = mode === "advanced" && !judged;
    parts.push(`<div class="ac-snip${pick ? " pick" : ""}">`);
    (item.log || []).forEach((linea, i) => {
      parts.push(`<div class="ac-row${MIXED.sel === i ? " sel" : ""}"`
        + ` data-line="${i}">`
        + `<span class="ac-ln">${i + 1}</span>`
        + `<span>${acEsc(linea)}</span></div>`);
    });
    parts.push("</div>");
  } else if (item.email) {
    // Tarjeta-co: cabecera De:/Para:/Asunto: al estilo de la bandeja
    // de Email Security. El correo NO se resalta: el alumno decide.
    // Un renglón por campo, como en un cliente de correo.
    parts.push(`<div class="ac-mail"><div class="ac-mail-head">`
      + `<div><b>${acEsc(i18nT("mail.de"))}:</b> ${acEsc(item.email.from)}</div>`
      + `<div><b>${acEsc(i18nT("mail.to"))}:</b> ${acEsc(item.email.to)}</div>`
      + `<div><b>${acEsc(i18nT("mail.subj"))}:</b> ${acEsc(item.email.subject)}</div></div>`
      + `<div class="ac-mail-body">${acEsc(item.email.body)}</div>`);
    parts.push("</div>");
  } else if (item.context) {
    parts.push(`<div class="ac-teach">${mdBlock(item.context)}</div>`);
  }

  if (judged) {
    const txt = judged.correct
      ? i18nT("ac.judge.ok")
      : i18nT("ac.judge.close");
    parts.push(`<div class="ac-verdict ${judged.correct ? "ok" : "bad"}">`
      + `${txt}</div>`);
    parts.push(referenceNodes(judged.confusion, judged.model)
      .map((n) => n.outerHTML).join(""));
    parts.push(`<div class="ac-teach">${mdBlock(judged.teach)}</div>`);
  } else if (mode === "junior") {
    const junior = item.junior || {};
    parts.push('<p class="ac-sec">' + i18nT("ac.sec.question") + '</p>');
    parts.push(`<div class="ac-teach">${acEsc(junior.question || "")}</div>`);
    parts.push('<div class="ac-opts">'
      + (junior.options || []).map((o, i) =>
        `<label><input type="radio" name="mx-jun" value="${i}">`
        + `<span>${acEsc(o)}</span></label>`).join("")
      + "</div>");
    parts.push('<div class="ac-actions">'
      + '<button class="small" data-mx-judge>' + i18nT("btn.respond") + '</button></div>');
  } else if (kind === "records") {
    parts.push('<p class="ac-jun-invite">' + i18nT("ac.invite.judge") + '</p>');
    parts.push(`<div class="ac-actions"><button class="small" data-mx-judge`
    + (MIXED.sel === null ? " disabled" : "") + `>${i18nT("btn.verify")}</button></div>`);
  } else {
    const av = item.advanced || {};
    parts.push('<p class="ac-sec">' + i18nT("ac.sec.question") + '</p>');
    parts.push(`<div class="ac-teach">${acEsc(av.question || "")}</div>`);
    parts.push('<input class="ac-answer" id="mx-answer" type="text" '
      + 'autocomplete="off" placeholder="' + i18nT("ac.answer.ph") + '">');
    parts.push('<div class="ac-actions">'
      + '<button class="small" data-mx-judge>' + i18nT("btn.verify") + '</button></div>');
  }

  parts.push('<div class="ac-actions"><button class="small ghost" '
    + `data-mx-sec-back>← ${acEsc(mixedSecName(MIXED.kind))}</button></div>`);
  q("#academia-body").innerHTML = parts.join("");
}

function renderMixedTerm(item) {
  const parts = [];
  parts.push('<p class="ac-sec">' + i18nT("ac.sec.goal") + '</p>');
  parts.push(`<div class="ac-teach">${mdBlock(item.goal || "")}</div>`);
  // La pista de comandos es de JUNIOR (spec §2.3): en Avanzado el
  // alumno arma el comando solo.
  if (academiaMode() === "junior" && (item.commands || []).length) {
    parts.push('<p class="ac-jun-invite">' + i18nT("ac.hints") + '</p>'
      + '<div class="ac-cmds">'
      + item.commands.map((c) => `<code>${acEsc(c)}</code>`).join("")
      + "</div>");
  }
  parts.push('<div class="ac-term">'
    + '<div class="ac-term-out" aria-live="polite"></div>'
    + '<div class="ac-term-line">'
    + '<span class="ac-term-ps1">analista@soc:~$</span>'
    + '<input class="ac-term-in" id="mx-term-in" type="text" '
    + 'autocomplete="off" spellcheck="false" '
    + 'aria-label="' + i18nT("ac.term.aria") + '">'
    + "</div></div>");
  parts.push('<div class="ac-actions">'
    + '<button class="small" data-mx-run>' + i18nT("console.run") + '</button></div>');
  if (MIXED.judged && MIXED.judged.correct) {
    // teach + ✓ recién cuando se cumple el objetivo (spec §3.4):
    // un comando que no cumple es exploración, no error.
    parts.push('<div class="ac-verdict ok">' + i18nT("ac.obj.done") + '</div>');
    parts.push(`<div class="ac-teach">${mdBlock(MIXED.judged.teach)}</div>`);
  }
  parts.push('<div class="ac-actions"><button class="small ghost" '
    + `data-mx-sec-back>← ${acEsc(mixedSecName(MIXED.kind))}</button></div>`);
  q("#academia-body").innerHTML = parts.join("");
  const out = q(".ac-term-out");
  if (out) out.textContent = MIXED.hist.join("\n");
  const input = q("#mx-term-in");
  if (input) focusText(input, { preventScroll: true });
}

/* ── Práctica Sigma: la vista (spec B6 §7 · Task 12) ───────────────────
 *
 * Molde de la pestaña Regla (Task 9): editor monoespaciado + Medir +
 * panel TP/FP lado a lado. El alumno que ya midió una regla ahí lee
 * este resultado sin aprender nada nuevo.
 *
 * Junior precarga la plantilla S2 y muestra la pista S1 (ambas son
 * andamiaje PÚBLICO: `public_view` las incluye — no es reveal);
 * avanzado arranca en blanco. El veredicto entra EN EL PANEL sin
 * re-renderizar, así que el texto escrito queda en el textarea para
 * corregir y volver a medir. */

/* El enunciado de un `fix` trae la regla rota indentada (bloque de
 * código markdown) y mdBlock no los soporta: pintarla en proporcional
 * la vuelve ilegible. Se separa el bloque (4+ espacios) como <pre> con
 * la MISMA clase de la pestaña Regla, y el resto va como marcado. */
function mxBriefHtml(text) {
  const ls = String(text == null ? "" : text).split("\n");
  const ind = (s) => /^\s{4,}\S/.test(s);
  const out = [];
  let i = 0;
  while (i < ls.length) {
    if (ind(ls[i])) {
      const blk = [];
      while (i < ls.length && (ind(ls[i]) || !ls[i].trim())) {
        if (!ls[i].trim()) {
          // Un blanco sólo continúa el bloque si lo que viene sigue
          // indentado; si no, cerró el código y sigue la prosa.
          let j = i;
          while (j < ls.length && !ls[j].trim()) j++;
          if (j >= ls.length || !ind(ls[j])) break;
          blk.push("");
          i++;
          continue;
        }
        blk.push(ls[i].replace(/^\s{4}/, ""));
        i++;
      }
      out.push(`<pre class="tr-code">`
        + `${acEsc(blk.join("\n").replace(/\s+$/, ""))}</pre>`);
      continue;
    }
    const para = [];
    while (i < ls.length && !ind(ls[i])) { para.push(ls[i]); i++; }
    const html = mdBlock(para.join("\n"));
    if (html) out.push(html);
  }
  return out.join("");
}

function renderMixedRule(item) {
  const mode = academiaMode();
  const junior = mode === "junior";
  const scaffold = item.scaffold || {};
  const plantilla = junior && scaffold.S2
    ? String(scaffold.S2.template || "") : "";
  // El borrador sólo se usa si es DE ESTE ejercicio (`ruleFor`/
  // `whyFor`): sin esa guardia, lo escrito en uno aparecería en el
  // siguiente, y la plantilla junior —capturada como borrador—
  // viajaría a Avanzado, que tiene que arrancar en blanco. Lo
  // escrito se guarda en cada `input`, no acá.
  const borrador = (txt, forId) => (forId === item.id && txt != null
    ? txt : plantilla);
  const esDecision = item.mode === "decision";
  const parts = [];

  parts.push('<p class="ac-sec">' + i18nT("ac.sec.statement") + '</p>');
  parts.push(`<div class="ac-teach">${mxBriefHtml(item.brief)}</div>`);

  if (esDecision) {
    // Las cuatro a la vista (molde del drill): un <select> escondería
    // las alternativas.
    parts.push('<p class="ac-sec">' + i18nT("ac.sec.control") + '</p>');
    parts.push(decisionGuideHtml());
    parts.push('<div class="opt-choices" id="mx-rule-act" '
      + 'role="radiogroup" aria-label="' + i18nT("ac.aria.action") + '"></div>');
    parts.push('<p class="ac-sec">' + i18nT("dec.why.label") + ' <span class="tr-req" '
      + 'id="mx-rule-req">' + i18nT("req.min20") + '</span></p>');
    parts.push(`<textarea class="mx-rule mx-rule-why" id="mx-dec-why" `
      + `rows="4" spellcheck="false" `
      + `placeholder="${i18nT("tr.ph.rule.why")}">`
      + `${acEsc(borrador(MIXED.decWhy, MIXED.whyFor))}</textarea>`);
  } else {
    parts.push('<p class="ac-sec">' + i18nT("tr.your.rule") + '</p>');
    parts.push(`<textarea class="mx-rule" id="mx-rule-text" rows="14" `
      + `spellcheck="false" autocomplete="off" `
      + `placeholder="title: ...">`
      + `${acEsc(borrador(MIXED.ruleText, MIXED.ruleFor))}</textarea>`);
  }

  parts.push('<div class="ac-actions"><button class="small" '
    + 'data-mx-judge>'
    + (esDecision ? i18nT("console.matrix.submit") : i18nT("console.rule.measure"))
    + '</button></div>');

  if (junior && scaffold.S1) {
    parts.push(`<details class="mx-hint"><summary>${i18nT("tr.hint")}</summary>`
      + `<div>${mdBlock(String(scaffold.S1))}</div></details>`);
  }

  parts.push('<div class="mx-fb" id="mx-rule-fb"></div>');
  parts.push('<div class="ac-actions"><button class="small ghost" '
    + `data-mx-sec-back>← ${acEsc(mixedSecName(MIXED.kind))}</button></div>`);

  q("#academia-body").innerHTML = parts.join("");

  if (esDecision) pickRow(q("#mx-rule-act"), DECISION_ACTIONS);
  if (MIXED.judged) mxRuleFeedback(q("#mx-rule-fb"), item, MIXED.judged);
}

/* Veredicto de Práctica Sigma: el MISMO panel TP/FP de la pestaña
 * Regla y las mismas notas que la decisión del camino — el lenguaje
 * visual ya lo conoce. `notes` llega como arreglo [area, ok/mal, texto]
 * (el server la serializa como lista, no como objeto). */
function mxRuleFeedback(host, item, j) {
  if (!host) return;
  host.replaceChildren();
  if (!j) return;

  if (item.mode === "decision") {
    host.append(verdict(j.correct,
      `${j.score}/100 — ` + (j.correct
        ? i18nT("tr.fb.pass")
        : i18nT("tr.fb.below", { n: 60, m: 100 }))));
    const notas = j.notes || [];
    if (notas.length) {
      const list = node("div", "tr-notes");
      for (const n of notas) {
        const row = node("div", "tr-note-row");
        row.dataset.verdict = n[1] === "ok" ? "ok" : "wrong";
        row.append(node("span", "tr-note-area", n[0] || ""));
        row.append(node("div", "tr-note-text", n[2] || ""));
        list.append(row);
      }
      host.append(list);
    }
    host.append(...referenceNodes(j.confusion, j.model));
  } else {
    host.append(verdict(j.correct, j.correct
      ? i18nT("tr.verdict.ok", { tp: j.tp, fp: j.fp, limit: j.fp_limit })
      : j.tp === 0
        ? i18nT("tr.verdict.tp0")
        : i18nT("tr.verdict.over", { tp: j.tp, fp: j.fp, limit: j.fp_limit })));
    const pair = node("div", "tr-tpfp");
    for (const [label, value, hint, cls] of [
      [i18nT("console.rule.tp"), j.tp, i18nT("tr.tp.hint"),
       j.tp > 0 ? "good" : "bad"],
      [i18nT("console.rule.fp"), j.fp, i18nT("tr.fp.hint", { n: j.fp_limit }),
       j.fp <= j.fp_limit ? "good" : "bad"],
    ]) {
      const card = node("div", "tr-tpfp-card " + cls);
      card.append(node("div", "tr-tpfp-n", String(value)),
                  node("div", "tr-tpfp-label", label),
                  node("div", "tr-tpfp-hint", hint));
      pair.append(card);
    }
    host.append(pair);
    host.append(...fpSourcesNodes(j));
  }

  if (j.teach) {
    const t = node("div", "ac-teach");
    t.innerHTML = mdBlock(j.teach);
    host.append(t);
  }
}

async function judgeMixed() {
  const kind = MIXED.kind;
  const item = mixedEx(kind)[MIXED.idx];
  if (!item) return;
  const mode = academiaMode();
  const payload = { id: item.id, mode };
  if (kind === "rules") {
    // Práctica Sigma (spec B6 §7): el juez pide `rule` (write/fix) o
    // `action`+`justification` (decisión) — mandar `text` sería 400.
    payload.kind = "rules";
    if (item.mode === "decision") {
      const act = q("#mx-rule-act");
      const elegida = (act && act.dataset.value) || "";
      if (!elegida) {
        window.SOCConsole.toast(i18nT("dec.first.action"), true);
        return;
      }
      const why = ((q("#mx-dec-why") || {}).value || "").trim();
      if (why.length < 20) {
        // El mínimo se dice ANTES de que el server lo rechace, nombrando
        // la causa: una respuesta de una palabra no es justificación.
        window.SOCConsole.toast(
          i18nT("ac.why.min", { n: why.length }), true);
        return;
      }
      payload.action = elegida;
      payload.justification = why;
    } else {
      const texto = ((q("#mx-rule-text") || {}).value || "").trim();
      if (!texto) {
        window.SOCConsole.toast(i18nT("tr.rule.first"), true);
        return;
      }
      payload.rule = texto;
    }
  } else if (mode === "junior") {
    const checked = q('input[name="mx-jun"]:checked');
    if (!checked) {
      window.SOCConsole.toast(i18nT("ac.option.first"), true);
      return;
    }
    payload.choice = parseInt(checked.value, 10);
  } else if (kind === "records") {
    if (MIXED.sel === null) return;          // sin línea no juzga
    payload.line = MIXED.sel;
  } else {
    const campo = q("#mx-answer");
    const texto = ((campo || {}).value || "").trim();
    if (!texto) return;                      // vacío: no dispara el POST
    payload.text = texto;
  }
  // Doble click en Medir = dos intentos registrados: el botón se
  // bloquea mientras el server mide (sólo en Práctica Sigma — en las
  // demás secciones la vista se re-renderiza y el botón es nuevo).
  const btn = kind === "rules" ? q("#academia-body [data-mx-judge]") : null;
  const btnTxt = btn ? btn.textContent : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = item.mode === "decision" ? i18nT("ac.grading")
      : i18nT("console.rule.measuring");
  }

  const r = await api("/api/academy/mixed/judge", payload);

  if (btn) { btn.disabled = false; btn.textContent = btnTxt; }

  if (!r || !r.ok) {
    window.SOCConsole.toast((r && r.error) || i18nT("ac.grade.fail"), true);
    return;
  }

  if (kind === "rules") {
    // Sin re-render: el veredicto entra en el panel y el texto escrito
    // queda en el textarea para corregir y volver a medir.
    MIXED.judged = { correct: !!r.correct, teach: r.teach || "",
                     score: r.score, notes: r.notes || [],
                     confusion: r.confusion, model: r.model,
                     tp: r.tp, fp: r.fp, fp_limit: r.fp_limit,
                     fp_sources: r.fp_sources || [] };
    if (SH.mixed) {
      SH.mixed.progress = r.progress;
      SH.mixed.chain = r.chain;
    }
    mxRuleFeedback(q("#mx-rule-fb"), item, MIXED.judged);
    return;
  }

  MIXED.judged = { correct: !!r.correct, teach: r.teach || "",
                   confusion: r.confusion, model: r.model };
  if (SH.mixed) {
    SH.mixed.progress = r.progress;
    SH.mixed.chain = r.chain;
  }
  renderMixed(kind, MIXED.idx);
}

async function mixedTermRun() {
  const input = q("#mx-term-in");
  const cmd = ((input || {}).value || "").trim();
  if (!cmd) return;                          // línea vacía: no hace nada
  if (MIXED.kind !== "terminal") return;
  const item = mixedEx("terminal")[MIXED.idx];
  if (!item) return;
  input.value = "";
  const r = await api("/api/academy/mixed/judge",
                      { id: item.id, mode: academiaMode(), command: cmd });
  if (!r || !r.ok) {
    window.SOCConsole.toast((r && r.error) || i18nT("ac.run.fail"), true);
    return;
  }
  MIXED.hist.push(`analista@soc:~$ ${cmd}`);
  if (r.output) MIXED.hist.push(r.output);
  if (SH.mixed) {
    SH.mixed.progress = r.progress;
    SH.mixed.chain = r.chain;
  }
  if (r.correct) {
    MIXED.judged = { correct: true, teach: r.teach || "" };
    renderMixedTerm(item);                   // teach + ✓ al cumplir
    return;
  }
  // Sin cumplir: sólo se pinta el output — exploración, no error.
  const out = q(".ac-term-out");
  if (out) out.textContent = MIXED.hist.join("\n");
  const campo = q("#mx-term-in");
  if (campo) campo.focus({ preventScroll: true });
}

function renderAcademiaDetail(id) {
  const doc = SH.academia;
  const ataque = (((doc || {}).attacks) || []).find((a) => a.id === id);
  if (!ataque) return;
  ACADEMIA.id = id;
  ACADEMIA.unit = 0;
  ACADEMIA.sel = null;
  ACADEMIA.judged = null;
  ACADEMIA_EVENTS.back = renderAcademiaList;
  setAcademiaCrumb([i18nT("menu.academia.title"), ataque.name]);
  // El botón de Notas es sólo del detalle de la ficha; el rótulo es
  // el nombre de la sección ("Notas - LFI") — con el genérico, las
  // 10 fichas parecían tener la misma ventana de Notas de LFI.
  const notesBtn = q("[data-ac-notes]");
  if (notesBtn) {
    // Sólo LFI conserva la ventana (limpieza 2026-11-24): sin notes
    // no hay botón — en las 9 fichas restantes se abriría una
    // ventana vacía.
    const hasNotes = Array.isArray(ataque.notes) && ataque.notes.length > 0;
    notesBtn.hidden = !hasNotes;
    notesBtn.textContent = i18nT("notes.for", { name: ataque.name });
  }

  // Personaje: <img> HTML hermano del SVG (§4.3). Con
  // prefers-reduced-motion el JS elige el PNG estático hermano.
  let hackerImg = "";
  const hacker = (doc || {}).hacker;
  if (hacker) {
    const src = prefersReducedMotion() ? hacker.png : hacker.gif;
    if (src) {
      hackerImg = `<img class="ac-hacker" src="${src}" `
        + `loading="lazy" decoding="async" alt="">`;
    }
  }

  q("#academia-body").innerHTML =
    `<div class="ac-count">${acCountHtml()}</div>`
    + `<div class="ac-actions"><button class="small ghost" data-ac-back>`
    + `${acEsc(i18nT("ac.back"))}</button></div>`
    + `<div class="ac-detail">`
    + `<h3>${acEsc(ataque.name)}</h3>`
    + `<p class="ac-sub">${acEsc(ataque.full)}`
    + (ataque.mitre
      ? ` · <span class="ac-mitr">${acEsc(ataque.mitre)}</span>` : "")
    + `</p>`
    + `<p class="ac-sec">${i18nT("ac.sec.what")}</p><div>${mdBlock(ataque.what_it_is)}</div>`
    + `<p class="ac-sec">${i18nT("ac.sec.looks")}</p><div>${mdBlock(ataque.how_it_looks)}</div>`
    + `<p class="ac-sec">${i18nT("ac.sec.search")}</p><div>${mdBlock(ataque.what_to_search)}</div>`
    + `<p class="ac-plain"><span class="lblp">${i18nT("ac.plain.label")}</span>`
    + `${acEsc(ataque.plain)}</p>`
    + `<div class="ac-diagram">${ataque.diagram}${hackerImg}</div>`
    + `<div id="ac-practice"></div>`
    + `</div>`;
  renderPractice();
}

function acSnippetHtml(unit, mode) {
  const judged = ACADEMIA.judged;
  // Snippet PROPIO del avanzado (enmienda 2026-11-19): el que ya
  // identificó la línea en junior no la ve repetida acá. Sin
  // adv_snippet (las 9 fichas aún sin replicar) cae al del junior.
  const snip = (mode === "advanced" && unit.adv_snippet)
    || unit.snippet;
  const rows = snip.map((line, i) => {
    let cls = "ac-row";
    if (!judged && mode === "advanced" && ACADEMIA.sel === i) cls += " sel";
    if (judged && (judged.suspicious || []).indexOf(i) !== -1) cls += " hit";
    return `<div class="${cls}" data-line="${i}">`
      + `<span class="ac-ln">${i + 1}</span>`
      + `<span>${acEsc(line)}</span></div>`;
  }).join("");
  const pick = (!judged && mode === "advanced") ? " pick" : "";
  return `<div class="ac-snip${pick}">${rows}</div>`;
}

function acNavHtml(ataque) {
  const n = ataque.practice ? ataque.practice.length : 0;
  if (n < 2) return "";
  const i = ACADEMIA.unit || 0;
  const prev = i > 0 ? "" : " disabled";
  const next = i < n - 1 ? "" : " disabled";
  return `<div class="ac-nav">`
    + `<button class="small ghost" data-ac-unit-prev${prev}`
    + ` aria-label="${i18nT("ac.prev")}">◀</button>`
    + `<span class="ac-unit">${i18nT("ac.unit.exercise", { i: i + 1, n })}</span>`
    + `<button class="small ghost" data-ac-unit-next${next}`
    + ` aria-label="${i18nT("ac.next")}">▶</button>`
    + `</div>`;
}

function goAcademiaUnit(delta) {
  const ataque = (((SH.academia || {}).attacks) || [])
    .find((a) => a.id === ACADEMIA.id);
  if (!ataque) return;
  const n = ataque.practice ? ataque.practice.length : 0;
  const next = (ACADEMIA.unit || 0) + delta;
  if (next < 0 || next > n - 1) return;   // sin wrap-around
  ACADEMIA.unit = next;
  // Cada unidad es una práctica independiente: la selección de línea y
  // el veredicto de la anterior no se trasladan.
  ACADEMIA.sel = null;
  ACADEMIA.judged = null;
  renderPractice();
}

function renderPractice() {
  const ataque = (((SH.academia || {}).attacks) || [])
    .find((a) => a.id === ACADEMIA.id);
  const box = q("#ac-practice");
  if (!ataque || !box) return;
  const unit = ataque.practice[ACADEMIA.unit] || ataque.practice[0];
  const mode = academiaMode();
  const judged = ACADEMIA.judged;
  const parts = [];

  parts.push(acNavHtml(ataque));
  // Situación del árbol de procesos (2026-11-24): sin decir qué
  // pasó, las líneas genéricas de Sysmon no se enhebran. Va antes
  // del snippet, sólo antes de responder — tras el juicio, el teach
  // hace ese trabajo. El avanzado usa su propio context si lo trae.
  if (!judged) {
    const ctx = mode === "advanced"
      ? (unit.adv_context || unit.context) : unit.context;
    if (ctx) parts.push(`<p class="ac-jun-invite">${acEsc(ctx)}</p>`);
  }
  parts.push(acSnippetHtml(unit, mode));

  if (!judged && mode === "junior") {
    parts.push(`<p class="ac-sec">${i18nT("ac.sec.question")}</p>`);
    parts.push(`<div class="ac-teach">${acEsc(unit.junior.question)}</div>`);
    parts.push('<div class="ac-opts">'
      + unit.junior.options.map((o, i) =>
        `<label><input type="radio" name="ac-jun" value="${i}">`
        + `<span>${acEsc(o)}</span></label>`).join("")
      + "</div>");
    parts.push('<div class="ac-actions">'
      + '<button class="small" data-ac-judge>' + i18nT("btn.respond") + '</button></div>');
  } else if (!judged) {
    if (unit.adv_question) {
      parts.push(`<p class="ac-sec">${i18nT("ac.sec.question")}</p>`);
      parts.push(`<div class="ac-teach">${mdBlock(unit.adv_question)}</div>`);
    }
    parts.push('<p class="ac-jun-invite">' + i18nT(unit.adv_question
      ? "ac.invite.line" : "ac.invite.judge") + '</p>');
    parts.push(`<div class="ac-actions"><button class="small" data-ac-judge`
      + (ACADEMIA.sel === null ? " disabled" : "") + `>${i18nT("btn.verify")}</button>`);
    parts.push("</div>");
  } else {
    parts.push(`<div class="ac-verdict ${judged.correct ? "ok" : "bad"}">`
      + `${mode === "advanced"
        ? i18nT(judged.correct ? "ac.adv.ok" : "ac.adv.close")
        : i18nT(judged.correct ? "ac.jun.ok" : "ac.jun.close")}</div>`);
    parts.push(`<div class="ac-teach">${mdBlock(judged.teach)}</div>`);
    if (judged.more) {
      parts.push('<details class="md-more"><summary>' + i18nT("tr.md.more")
        + "</summary>" + mdBlock(judged.more) + "</details>");
    }
    if (mode === "junior") {
      // El avanzado trae SU snippet (enmienda 2026-11-19): "marcarla"
      // (esa misma línea) ya no aplica — la invitación no promete
      // el mismo caso.
      parts.push('<p class="ac-jun-invite">' + i18nT("ac.invite.adv") + '</p>');
    }
  }

  box.innerHTML = parts.join("");
  // Los contadores globales viven también en el detalle: el juez los
  // re-renderiza con la práctica (spec §3.4).
  const counts = document.querySelectorAll(".ac-count");
  for (const el2 of counts) el2.innerHTML = acCountHtml();
}

async function judgeAcademia() {
  const mode = academiaMode();
  const payload = { id: ACADEMIA.id, unit: ACADEMIA.unit, mode };
  if (mode === "junior") {
    const checked = q('input[name="ac-jun"]:checked');
    if (!checked) {
      window.SOCConsole.toast(i18nT("ac.option.first"), true);
      return;
    }
    payload.choice = parseInt(checked.value, 10);
  } else {
    if (ACADEMIA.sel === null) return;
    payload.line = ACADEMIA.sel;
  }
  const r = await api("/api/academy/judge", payload);
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("ac.grade.fail"), true);
    return;
  }
  ACADEMIA.judged = { correct: !!r.correct, teach: r.teach || "",
                      more: r.more || "", suspicious: r.suspicious || [] };
  if (SH.academia) SH.academia.progress = r.progress;
  renderPractice();
}

// ── Notas de la ficha (enmienda 2026-11-19) ─────────────────────────
// Ventana flotante arrastrable con la tabla de códigos: teoría
// pública para consultar sin salir del ejercicio. Vive FUERA de
// #academia-body, así que cambiar unidad/modo no la toca; se cierra
// al volver a la lista o al cerrar el overlay entero.

// Paginación (ronda 3c): 12 filas por página para sumar codificaciones
// SIN agrandar la ventana. El estado vive acá; el pie está en el HTML.
const AC_NOTES_PAGE_SIZE = 12;
let acNotesPage = 0;

function acNotesHtml(ataque, page) {
  const all = (((ataque || {}).notes) || []);
  const pages = Math.max(1, Math.ceil(all.length / AC_NOTES_PAGE_SIZE));
  const pg = Math.min(Math.max(page || 0, 0), pages - 1);
  const rows = all.slice(pg * AC_NOTES_PAGE_SIZE, (pg + 1) * AC_NOTES_PAGE_SIZE)
    .map((p) =>
      `<tr><td class="ac-notes-ch">${acEsc(String(p.char || ""))}</td>`
      + `<td><code>${acEsc(String(p.enc || ""))}</code></td>`
      + `<td>${acEsc(String(p.why || ""))}</td></tr>`).join("");
  if (!rows) return "";
  return `<table class="ac-notes-table">`
    + `<thead><tr><th>${i18nT("notes.col.element")}</th><th>${i18nT("ac.sec.looks")}</th>`
    + `<th>${i18nT("notes.col.meaning")}</th></tr></thead>`
    + `<tbody>${rows}</tbody></table>`;
}

// Pie del paginador: pinta la página actual y actualiza el estado del
// pie (etiqueta N/M, oculto si hay una sola página, botones al tope).
function renderAcademiaNotesPager(ataque) {
  const win = q("#ac-notes");
  if (!win) return;
  const all = (((ataque || {}).notes) || []);
  const pages = Math.max(1, Math.ceil(all.length / AC_NOTES_PAGE_SIZE));
  if (acNotesPage > pages - 1) acNotesPage = pages - 1;
  win.querySelector(".ac-notes-body").innerHTML =
    acNotesHtml(ataque, acNotesPage);
  const foot = win.querySelector(".ac-notes-foot");
  foot.hidden = pages <= 1;
  win.querySelector(".ac-notes-page").textContent =
    i18nT("notes.page", { n: acNotesPage + 1, m: pages });
  win.querySelector("[data-ac-notes-prev]").disabled = acNotesPage === 0;
  win.querySelector("[data-ac-notes-next]").disabled =
    acNotesPage >= pages - 1;
}

function closeAcademiaNotes() {
  const win = q("#ac-notes");
  if (win) win.hidden = true;
  const btn = q("[data-ac-notes]");
  if (btn) btn.setAttribute("aria-expanded", "false");
}

function toggleAcademiaNotes() {
  const win = q("#ac-notes");
  if (!win) return;
  const ataque = (((SH.academia || {}).attacks) || [])
    .find((a) => a.id === ACADEMIA.id);
  if (!ataque) return;
  if (win.hidden) {
    if (!(((ataque || {}).notes) || []).length) {
      window.SOCConsole.toast(i18nT("notes.none"), true);
      return;
    }
    acNotesPage = 0; // al abrir la ventana, siempre página 1
    renderAcademiaNotesPager(ataque);
    // La cabecera replica el rótulo: el nombre de la sección.
    const title = win.querySelector(".ac-notes-title");
    if (title) title.textContent = i18nT("notes.for", { name: ataque.name });
    win.hidden = false;
    const btn = q("[data-ac-notes]");
    if (btn) btn.setAttribute("aria-expanded", "true");
  } else {
    closeAcademiaNotes();
  }
}

// Arrastre por la cabecera con pointer events (sin librerías).
// Ojo (bug 2026-11-19): el posicionamiento absoluto de la ventana es
// contra .ref-sheet (offsetParent), NO contra el viewport — usar
// getBoundingClientRect directo como left/top hace saltar la ventana
// al agarrarla, porque se le suma el offset de la hoja.
function wireAcademiaNotesDrag() {
  const win = q("#ac-notes");
  const head = win && win.querySelector(".ac-notes-head");
  if (!head) return;
  head.addEventListener("pointerdown", (ev) => {
    if (ev.target.closest("button")) return; // el ✕ no arrastra
    const sheet = win.offsetParent || document.body;
    const sr = sheet.getBoundingClientRect();
    const ox = sr.left + sheet.clientLeft; // origen del padding box
    const oy = sr.top + sheet.clientTop;
    const r = win.getBoundingClientRect();
    win.style.right = "auto";
    win.style.left = `${r.left - ox}px`;
    win.style.top = `${r.top - oy}px`;
    const dx = ev.clientX - r.left;
    const dy = ev.clientY - r.top;
    head.setPointerCapture(ev.pointerId);
    const move = (e2) => {
      // Clamp dentro de la hoja (misma referencia: ox/oy).
      const x = Math.min(Math.max(e2.clientX - dx - ox, 0),
                         Math.max(sheet.clientWidth - win.offsetWidth, 0));
      const y = Math.min(Math.max(e2.clientY - dy - oy, 0),
                         Math.max(sheet.clientHeight - win.offsetHeight, 0));
      win.style.left = `${x}px`;
      win.style.top = `${y}px`;
    };
    const up = () => {
      head.removeEventListener("pointermove", move);
      head.removeEventListener("pointerup", up);
      head.removeEventListener("pointercancel", up);
    };
    head.addEventListener("pointermove", move);
    head.addEventListener("pointerup", up);
    head.addEventListener("pointercancel", up);
  });
}

// Paginador del pie: los botones viven en el HTML (nunca se
// reemplazan), así que se conectan una sola vez al arrancar.
function wireAcademiaNotesPager() {
  const win = q("#ac-notes");
  if (!win) return;
  const actual = () => (((SH.academia || {}).attacks) || [])
    .find((a) => a.id === ACADEMIA.id);
  win.querySelector("[data-ac-notes-prev]").addEventListener("click", () => {
    if (acNotesPage > 0) acNotesPage -= 1;
    const a = actual();
    if (a) renderAcademiaNotesPager(a);
  });
  win.querySelector("[data-ac-notes-next]").addEventListener("click", () => {
    acNotesPage += 1;
    const a = actual();
    if (a) renderAcademiaNotesPager(a);
  });
}

function wireAcademia() {
  q("#btn-academia-close").addEventListener("click", closeAcademia);

  // Notas: botón de la cabecera, ✕ de la ventana, arrastre y paginador.
  q("[data-ac-notes]").addEventListener("click", toggleAcademiaNotes);
  q("[data-ac-notes-close]").addEventListener("click", closeAcademiaNotes);
  wireAcademiaNotesDrag();
  wireAcademiaNotesPager();

  // Delegación sobre el body: lista (tarjeta → detalle), detalle
  // (← Academia), filas del snippet (selección en Avanzado) y juez.
  q("#academia-body").addEventListener("click", (ev) => {
    const t = ev.target;
    if (!t) return;
    if (t.closest("[data-ac-back]")) { renderAcademiaList(); return; }
    if (t.closest("[data-ac-unit-prev]")) { goAcademiaUnit(-1); return; }
    if (t.closest("[data-ac-unit-next]")) { goAcademiaUnit(1); return; }
    if (t.closest("[data-ac-mixed]")) { openMixed(); return; }
    if (t.closest("[data-mx-back]")) { renderMixedList(); return; }
    if (t.closest("[data-mx-sec-back]")) {
      renderMixedSection(MIXED.kind);
      return;
    }
    // Mamushka: la tarjeta-resumen del nivel 1 abre SU sección.
    const secCard = t.closest("[data-mx-sec]");
    if (secCard) { renderMixedSection(secCard.dataset.mxSec); return; }
    const mx = t.closest("[data-mx-kind]");
    if (mx) {
      const kind = mx.dataset.mxKind;
      const idx = parseInt(mx.dataset.mxIdx, 10);
      // Candado también en el cliente (el server lo valida igual): el
      // feedback es inmediato y no se gasta un POST.
      if (kind === "terminal"
          && idx >= (((SH.mixed || {}).chain) || {}).unlocked) {
        window.SOCConsole.toast(i18nT("ac.level.locked"), true);
        return;
      }
      MIXED.sel = null;
      MIXED.judged = null;
      // El borrador de Práctica Sigma NO se limpia acá: los `*For`
      // (en renderMixedRule) deciden si el texto es de ESTE ejercicio,
      // así que volver a la lista y reabrir el mismo lo conserva,
      // mientras que abrir otro arranca con su plantilla/borrador
      // propio.
      renderMixed(kind, idx);
      return;
    }
    if (MIXED.kind && MIXED.kind !== "terminal") {
      // Filas de registros en Avanzado: MISMA mecánica que las fichas
      // (ac-snip.pick + data-line), estado aparte en MIXED.
      const mxrow = t.closest(".ac-row");
      if (mxrow && q("#academia-body .ac-snip.pick")) {
        MIXED.sel = parseInt(mxrow.dataset.line, 10);
        renderMixed(MIXED.kind, MIXED.idx);
        return;
      }
    }
    const card = t.closest(".ac-card");
    if (card && card.dataset.ac) { renderAcademiaDetail(card.dataset.ac); return; }
    const row = t.closest(".ac-row");
    if (row && q("#academia-body .ac-snip.pick")) {
      ACADEMIA.sel = parseInt(row.dataset.line, 10);
      renderPractice();
      return;
    }
    if (t.closest("[data-ac-judge]")) judgeAcademia();
    if (t.closest("[data-mx-judge]")) judgeMixed();
    if (t.closest("[data-mx-run]")) mixedTermRun();
  });

  // Terminal: Enter ejecuta el comando (la línea vacía no hace nada —
  // mixedTermRun corta antes del POST).
  q("#academia-body").addEventListener("keydown", (ev) => {
    const t = ev.target;
    if (!t || t.id !== "mx-term-in") return;
    if (ev.key === "Enter") { ev.preventDefault(); mixedTermRun(); }
  });

  // Práctica Sigma: el borrador se guarda en cada `input` (así
  // sobrevive a volver a la lista o cambiar de modo, y la plantilla
  // junior no se cuela como si fuera texto del alumno) y el contador
  // de la justificación corre en vivo con el MISMO umbral de 20
  // caracteres que rechaza el server. Delegado porque los textarea se
  // repintan en cada render.
  q("#academia-body").addEventListener("input", (ev) => {
    const t = ev.target;
    if (!t) return;
    if (t.id === "mx-rule-text" || t.id === "mx-dec-why") {
      const item = mixedEx(MIXED.kind)[MIXED.idx];
      if (!item) return;
      if (t.id === "mx-rule-text") {
        MIXED.ruleFor = item.id;
        MIXED.ruleText = t.value;
      } else {
        MIXED.whyFor = item.id;
        MIXED.decWhy = t.value;
      }
    }
    if (t.id !== "mx-dec-why") return;
    const n = t.value.trim().length;
    const req = q("#mx-rule-req");
    if (!req) return;
    req.textContent = n >= 20
      ? i18nT("tr.chars.ok", { n })
      : i18nT("tr.chars.min", { n });
    req.dataset.ok = n >= 20 ? "true" : "false";
  });

  // Toggle de modo: persiste en localStorage y cambia la cara de la
  // MISMA práctica (la pertenecía a la cara anterior → se limpia).
  q("#academia-overlay").addEventListener("change", (ev) => {
    const t = ev.target;
    if (!t || t.name !== "ac-mode") return;
    try { localStorage.setItem("soc-academia-mode", t.value); }
    catch (e) { /* modo sin persistencia: el default "junior" sigue */ }
    ACADEMIA.sel = null;
    ACADEMIA.judged = null;
    if (ACADEMIA.id) renderPractice();
    if (MIXED.kind) {
      MIXED.sel = null;
      MIXED.judged = null;
      renderMixed(MIXED.kind, MIXED.idx);
    }
  });

  document.addEventListener("keydown", (ev) => {
    if (academiaOpen()) {
      // Con Academia abierta, Esc NO vuelve al menú: el listener del
      // menú escucha en burbuja, así que hay que cortarle el evento
      // acá (mismo motivo de captura que wireReference). Mientras
      // ACADEMIA_EVENTS.back tenga función, Esc sube un nivel (detalle
      // → lista); sólo cierra el overlay entero en la lista.
      if (ev.key === "Escape") {
        ev.preventDefault();
        ev.stopImmediatePropagation();
        if (ACADEMIA_EVENTS.back) { ACADEMIA_EVENTS.back(); return; }
        closeAcademia();
      }
      return;
    }
  }, true);
}

/* ── Organización ACME: Endpoint Security (SPEC-v2.5-EDR.md §4) ────────
 * Vive fuera de cualquier caso — se abre desde el menú principal, no
 * desde "Analizar alertas". El EDR es la primera sub-sección del mapa;
 * las otras tres (Log Management §3, Threat Intel §5, Email Security §6)
 * están construidas más abajo en este mismo archivo.
 */

/* ── Organización ACME (SPEC-v2.5-EDR.md §4) ────────────────────────
   * Configuración global de la organización.
   */
const ORG_NAME = "ACME"; 
const ORG = { devices: null, selected: null, building: null };

async function openOrg() {
  if (!ORG.devices) {
    const r = await api("/api/edr/devices", {});
    if (!r.ok) {
      window.SOCConsole.toast(r.error || i18nT("org.devices.fail"), true);
      return;
    }
    ORG.devices = r.devices;
  }
  if (!ORG.building) {
    ORG.building = await import("./org-building.js");
    ORG.building.initBuilding({
      stage: q("#org-3d-stage"),
      panel: q("#org-3d-panel"),
      devices: ORG.devices,
      onDeviceOpen: (h) => openDeviceDetail(h),
      // Navegar (depto u overview) deja la ficha vieja: cerrarla. Es el
      // reemplazo del botón ◂ Dispositivos quitado el 2026-11-12.
      onNavigate: () => showBuildingView(),
    });
  }
}

function showBuildingView() {
  q("#org-edr-detail").hidden = true;
  q("#org-edr-3d").hidden = false;
  if (ORG.building) ORG.building.setDeviceSelection(null); // monitor del elegido → apagado
  ORG.selected = null;
}

async function openDeviceDetail(hostname) {
  const r = await api("/api/edr/device", { hostname });
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("org.device.fail"), true);
    return;
  }
  ORG.selected = r.device;
  renderDeviceDetail();
  // Monitor del equipo elegido queda ENCENDIDO en la escena 3D (2026-11-12):
  // el hover se apaga al mover el mouse y el "elegido" necesita estado propio.
  if (ORG.building) ORG.building.setDeviceSelection(hostname);
}

function createEventTable(data, columns) {
  const table = node("table", "org-ev-table");
  const thead = node("thead", "org-ev-head");
  const headerRow = node("tr");
  columns.forEach(([key, label]) => {
    headerRow.append(node("th", null, label));
  });
  thead.append(headerRow);
  table.append(thead);

  const tbody = node("tbody", "org-ev-body");
  data.forEach(row => {
    const tr = node("tr", "org-ev-main");
    const firstCol = columns[0];
    const firstTd = node("td", null, "");
    firstTd.append(document.createTextNode(row[firstCol[0]] || "-"));
    tr.append(firstTd);
    for (let i = 1; i < columns.length; i++) {
      const [key] = columns[i];
      const td = node("td", null,
        key === "RemoteIP" ? (row.RemoteIP || row.RemoteUrl || "-") : (row[key] || "-"));
      // Pivote a Threat Intel: SOLO cuando la fila trae un remoto real
      // (mismo guard que el render viejo — test_shell.py lo congela).
      if (key === "RemoteIP" && (row.RemoteIP || row.RemoteUrl)) {
        td.style.maxWidth = "none";
        td.style.overflow = "visible";
        const btn = node("button", "small ghost ti-jump", i18nT("mon.detail.ti"));
        btn.style.marginLeft = "8px";
        btn.addEventListener("click", ev => {
          ev.stopPropagation(); // el clic no debe abrir/cerrar el detalle
          openTIFromNetworkRow(row.RemoteIP || row.RemoteUrl);
        });
        td.append(btn);
      }
      tr.append(td);
    }
    tbody.append(tr);

    // El detalle se mide ANTES de decidir si hay ▾ que pintar (bug
    // 2026-11-21: "el desplegable no sale nada"): el panel sólo
    // lista las claves de la fila que NO están entre las columnas
    // visibles, y en los hosts baseline (edr_baseline) y en TODA la
    // pestaña Navegador las claves son exactamente esas columnas — 0
    // hijos. Ahí la fila no promete lo que no existe: sin toggle, sin
    // detalle y sin handler. Las filas con extras (DeviceName,
    // AccountName, SHA256…) siguen desplegando igual.
    const detailContent = node("div", "org-ev-content");
    const mainKeys = columns.map(c => c[0]);
    Object.entries(row).forEach(([key, val]) => {
      if (!mainKeys.includes(key) && typeof val === "string") {
        const rowDiv = node("div", "org-ev-detail-row");
        rowDiv.style.display = "flex";
        rowDiv.style.marginBottom = "4px";
        rowDiv.style.alignItems = "baseline";

        const label = node("span", "org-ev-detail-label", key.replace(/([A-Z])/g, ' $1').trim());
        label.style.width = "160px";
        label.style.flexShrink = "0";
        label.style.fontWeight = "bold";
        label.style.color = "var(--accent, #4da3ff)";
        label.style.fontSize = "10px";
        label.style.textTransform = "uppercase";

        const valDiv = node("span", "org-ev-detail-val", val);
        valDiv.style.fontFamily = "var(--mono, monospace)";
        valDiv.style.wordBreak = "break-all";

        rowDiv.append(label);
        rowDiv.append(valDiv);
        detailContent.append(rowDiv);
      }
    });

    if (detailContent.childElementCount > 0) {
      const toggle = node("span", "org-ev-toggle", "▾");
      firstTd.prepend(toggle);

      const detailTr = node("tr", "org-ev-detail");
      detailTr.hidden = true;
      const detailTd = node("td", null, "");
      detailTd.colSpan = columns.length;
      detailTd.append(detailContent);
      detailTr.append(detailTd);
      tbody.append(detailTr);

      tr.addEventListener("click", () => {
        const isOpen = !detailTr.hidden;
        detailTr.hidden = isOpen;
        toggle.classList.toggle("open", !isOpen);
      });
    }
  });
  table.append(tbody);
  return table;
}

function renderDeviceDetail() {
  const d = ORG.selected;
  if (!d) return;

  q("#org-edr-3d").hidden = true;
  const detail = q("#org-edr-detail");
  detail.hidden = false;
  detail.replaceChildren();

  // Sin botón de vuelta (2026-11-12: "ese retorno es inútil"):
  // la lista de endpoints sigue viva arriba —display:grid le gana a
  // [hidden]— y el clic en otra fila cambia de ficha directamente. La
  // vuelta útil es "Vista general" (o Esc, jerárquico abajo en wireOrg).
  const head = node("header", "org-dev-head");
  head.append(node("h3", null, d.hostname));
  head.append(node("span", "org-dev-dept", d.department));
  detail.append(head);

  const action = node("div", "org-dev-action");
  const toggle = node("button",
    d.contained ? "org-containment on" : "org-containment",
    d.contained ? i18nT("org.contained") : i18nT("org.isolate"));
  toggle.dataset.hostname = d.hostname;
  toggle.dataset.contained = d.contained ? "1" : "0";
  action.append(toggle);

  const jumpToLogs = node("button", "small ghost", i18nT("org.open.lm"));
  jumpToLogs.addEventListener("click", () => openLMFromDevice(d.hostname));
  action.append(jumpToLogs);

  detail.append(action);

  const tabs = node("div", "org-dev-tabs");
  const panels = node("div", "org-dev-panels");
  const CATS = [
    ["processes", i18nT("org.tab.processes"), [["Timestamp", "Event Time"], ["ProcessId", "Process ID"], ["FileName", "Process Name"], ["InitiatingProcessFileName", "Parent Process"], ["ProcessCommandLine", "Command Line"]]],
    ["network", i18nT("org.tab.network"), [["Timestamp", "Event Time"], ["LocalIP", "Local IP"], ["LocalPort", "Local Port"], ["RemoteIP", "Remote IP/URL"], ["RemotePort", "Remote Port"], ["Protocol", "Protocol"]]],
    ["terminal", i18nT("org.tab.terminal"), [["Timestamp", "Event Time"], ["AccountName", i18nT("mon.detail.user")], ["ProcessCommandLine", "Command Line"]]],
    ["browser", i18nT("org.tab.browser"), [["Timestamp", "Event Time"], ["AccountName", i18nT("mon.detail.user")], ["Url", "URL"], ["Title", "Page Title"]]],
  ];
  CATS.forEach(([key, label, cols], i) => {
    const tab = node("button", i === 0 ? "org-tab active" : "org-tab", label);
    tab.dataset.cat = key;
    tabs.append(tab);

    const panel = node("div", i === 0 ? "org-panel active" : "org-panel");
    panel.dataset.catPanel = key;
    const rows = d[key] || [];
    if (!rows.length) {
      panel.append(node("p", "org-empty", i18nT("org.empty.category")));
    } else {
      panel.append(createEventTable(rows, cols));
    }
    panels.append(panel);
  });
  detail.append(tabs);
  detail.append(panels);
}

async function toggleContainment(hostname, nextState) {
  const r = await api("/api/edr/containment",
    { hostname, contained: nextState });
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("org.isolate.fail"), true);
    return;
  }
  if (ORG.selected && ORG.selected.hostname === hostname) {
    ORG.selected.contained = r.contained;
    renderDeviceDetail();
  }
}

/* Repinta Organización al cambiar el idioma: applyI18n cubre el markup,
 * pero lo que pinta JS (fichas, listas, titulares) necesita un render
 * nuevo con el diccionario activo. `tiLast` guarda el último resultado
 * de Threat Intel para no disparar una búsqueda nueva. */
let tiLast = null;

function repaintOrg() {
  const detail = q("#org-edr-detail");
  if (detail && !detail.hidden) { renderDeviceDetail(); return; }
  const sec = document.querySelector(".org-section:not([hidden])");
  if (!sec) return;
  const which = sec.dataset.orgSection;
  if (which === "logmgmt") { openLogMgmt(); return; }
  if (which === "threat-intel") {
    if (tiLast) renderTIResult(tiLast); else openThreatIntel();
    return;
  }
  if (which === "comms") {
    const sub = document.querySelector(".comms-nav-item[aria-current]");
    if (sub && sub.dataset.comms === "news") openNewsletter();
    else { renderEmailList(); if (EMAIL.selectedId) renderEmailDetail(); }
  }
}
function wireOrg() {
  q("#screen-org .sub-head h2").textContent = i18nT("menu.org.title");
  document.querySelector('[data-go="org"] .menu-item-t').textContent = i18nT("menu.org.title");

  // Esc jerárquico (2026-11-12): con la ficha de un equipo
  // abierta, Esc la cierra y se queda en el depto — en vez de saltar
  // directo a vista general/menú (el Esc de org-building mandaría a
  // overview, y el del menú al menú). Va en CAPTURA y se registra en
  // el boot, ANTES que el de org-building (initBuilding corre al
  // primer ingreso a Org): en el mismo target y fase, el orden es el
  // de registro, así que éste corta con stopImmediatePropagation y
  // nunca llegan los otros. Sin ficha → no toca nada y deja correr la
  // jerarquía depto → vista general → menú.
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape" || SH.screen !== "org") return;
    const det = q("#org-edr-detail");
    if (det.hidden || q("#org-edr").hidden) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    showBuildingView(); // cierra la ficha + apaga el monitor; sigue en el depto
  }, true);

  q("#org-nav").addEventListener("click", (ev) => {
    const item = ev.target.closest(".org-nav-item");
    if (!item) return;
    const target = item.dataset.org;

    for (const btn of document.querySelectorAll(".org-nav-item")) {
      btn.toggleAttribute("aria-current", btn === item);
    }
    for (const sec of document.querySelectorAll(".org-section")) {
      sec.hidden = sec.dataset.orgSection !== target;
    }
    if (target === "logmgmt") openLogMgmt();
    if (target === "threat-intel") openThreatIntel();
    if (target === "comms") openComms();
  });

  q("#org-edr-detail").addEventListener("click", (ev) => {
    const toggle = ev.target.closest(".org-containment");
    if (toggle) {
      const nextState = toggle.dataset.contained !== "1";
      toggleContainment(toggle.dataset.hostname, nextState);
      if (ORG.building) ORG.building.updateContainment(toggle.dataset.hostname, nextState);
      return;
    }
    const tab = ev.target.closest(".org-tab");
    if (tab) {
      const activeTab = document.querySelector(".org-dev-tabs .org-tab.active");
      if (activeTab) activeTab.classList.remove("active");
      tab.classList.add("active");
      const cat = tab.dataset.cat;
      for (const p of document.querySelectorAll("[data-cat-panel]")) {
        p.classList.toggle("active", p.dataset.catPanel === cat);
      }
    }
  });
}

/* ── Monitoring: Main / Investigation / Closed ──────────────────────────
 * Reemplaza la entrada directa a "analyze" del menú (spec
 * 2026-10-14-monitoring-casos-playbook-design.md §6.1): el analista
 * elige una alerta de una cola antes de investigarla, en vez de entrar
 * directo a SC-001 como hacía hasta ahora. */

const MON = {
  alerts: [],
  // Filtros por canal (pase 3, 2026-11-17): un estado por canal, en la
  // fila .mon-flt del thead de cada tabla. Cambiar un filtro repinta la
  // lista (replaceChildren pliega el detalle abierto, a propósito).
  filters: {
    main:          { sev: "", rule: "", type: "" },
    investigation: { sev: "", rule: "", type: "" },
    closed:        { sev: "", rule: "", type: "" },
  },
};

async function openMonitoring() {
  const r = await api("/api/monitoring/alerts", {});
  if (!r.ok) { window.SOCConsole.toast(r.error || i18nT("mon.toast.load"), true); return; }
  MON.alerts = r.alerts;
  fillMonTypeFilters();
  renderMonitoringLists();
}

/* Opciones del select de tipo: valores únicos de los datos, no
   hardcodeados — si el catálogo crece, el filtro crece solo. */
function fillMonTypeFilters() {
  const types = [...new Set(MON.alerts.map((a) => a.alert_type))].sort();
  for (const sel of document.querySelectorAll(".mon-f-type")) {
    const keep = sel.value;
    sel.replaceChildren();
    const all = document.createElement("option");
    all.value = "";
    all.textContent = i18nT("mon.f.type.all");
    sel.append(all);
    for (const t of types) {
      const opt = document.createElement("option");
      opt.textContent = t;
      sel.append(opt);
    }
    sel.value = types.includes(keep) ? keep : "";
  }
}

function renderMonitoringLists() {
  const byStatus = { main: [], investigation: [], closed: [] };
  for (const a of MON.alerts) byStatus[a.status].push(a);

  for (const [status, all] of Object.entries(byStatus)) {
    const f = MON.filters[status];
    const list = all.filter((a) =>
      (!f.sev || a.severity === f.sev)
      && (!f.type || a.alert_type === f.type)
      && (!f.rule || a.rule.toLowerCase().includes(f.rule.toLowerCase())));
    const host = q(`#mon-list-${status}`);
    host.replaceChildren();
    for (const a of list) host.append(...monitoringRow(a, status));
    if (!list.length) {
      // Un <td> con colspan, no un <p>: adentro de <tbody> el HTML sería
      // inválido y el navegador lo levantaría fuera de la tabla. Dos
      // vacíos distintos (pase 3): el canal no tiene alertas, o las
      // tiene pero el filtro descartó todas.
      const tr = node("tr");
      const td = node("td", "mon-empty",
        all.length ? i18nT("mon.empty.filtered")
                   : i18nT("mon.empty"));
      td.colSpan = 5;
      tr.append(td);
      host.append(tr);
    }
  }
}

/* La severidad viaja en castellano en los datos (es el valor del filtro y
 * del data-severity que pinta el tinte); en pantalla va en el idioma
 * elegido, con los mismos rótulos que las opciones del filtro. */
const MON_SEV_KEYS = { "Crítica": "mon.f.sev.crit", "Alta": "mon.f.sev.high",  // i18n-ok: valor del dato
                       "Media": "mon.f.sev.med", "Baja": "mon.f.sev.low" };
function monSeverityLabel(sev) {
  const key = MON_SEV_KEYS[sev];
  return key ? i18nT(key) : sev;
}

/* Fila de la tabla SOC (rework 2026-11-12, opción A aprobada): devuelve
 * [fila, detalle] — la fila es clicable y alterna su <tr class="mon-detail">
 * de al lado. Pase 3 (2026-11-17): 5 columnas — se fueron Target y MITRE
 * (ya están en el detalle) y vuelve Action EN la fila: la acción del
 * canal + botón corto "Endpoint →" solo cuando la alerta trae hostname. */
function monitoringRow(alert, status) {
  const row = node("tr", "mon-row");
  row.dataset.severity = alert.severity.toLowerCase();

  row.append(node("td", "mon-chev", "▸"));

  const sevTd = node("td", "mon-cell-sev");
  sevTd.append(node("span", "mon-sev", monSeverityLabel(alert.severity)));
  row.append(sevTd);

  // Regla + línea de meta: id de la alerta, badge CASO REAL si tiene
  // escenario, y el botón de historia (2026-12-03, idea de diseño): el
  // texto vive en alert.case_story (catálogo curado) y se lee en un
  // popover, no en la fila — la celda ya está llena con la regla.
  const ruleTd = node("td", "mon-cell-rule");
  ruleTd.append(node("span", "mon-rule", alert.rule));
  const meta = node("span", "mon-id", alert.id);
  if (alert.is_case) {
    meta.append(node("span", "mon-caso", i18nT("mon.caso.real")));
    if (alert.case_story) {
      const info = node("button", "small ghost", i18nT("mon.caso.info"));
      info.classList.add("mon-info");
      info.type = "button";
      info.setAttribute("aria-label", i18nT("mon.caso.tag"));
      info.addEventListener("click", (ev) => {
        ev.stopPropagation(); // el clic no debe plegar el detalle
        openCaseStory(alert, info);
      });
      meta.append(info);
    }
  }
  ruleTd.append(meta);
  row.append(ruleTd);

  row.append(node("td", "mon-type", alert.alert_type));

  // Pase 3: acciones en la celda Action de la fila — antes vivían en el
  // pie del detalle, duplicadas con el CREATE TICKET de la fila. Hueco
  // EDR (spec 2026-11-17 §3.5): el pivote a Endpoint Security es una
  // ACCIÓN, no un campo — por eso NO entra en TI_FIELDS/LABELS (los
  // muros F12 siguen intactos). Solo se renderiza si la alerta trae
  // hostname: sin hostname no hay dispositivo al que llegar, igual que
  // en LetsDefend. El guard va en la MISMA línea que el botón.
  const actTd = node("td", "mon-act");
  for (const btn of monitoringActions(alert, status)) actTd.append(btn);
  if (alert.hostname) { const edrBtn = node("button", "small ghost edr-jump", i18nT("mon.action.endpoint"));
    edrBtn.type = "button";
    edrBtn.addEventListener("click", (ev) => {
      ev.stopPropagation(); // el clic no debe plegar el detalle
      openEDRFromAlertDetail(alert.hostname);
    });
    actTd.append(edrBtn);
  }
  row.append(actTd);

  const detail = monitoringDetail(alert, status);
  row.addEventListener("click", (ev) => {
    if (ev.target.closest("button")) return;
    toggleMonDetail(row, detail);
  });

  return [row, detail];
}

/* Solo una fila expandida a la vez (como en un SIEM): abrir una cierra
 * la anterior, sin importar en qué canal esté. */
/* ── Historia real del caso (2026-12-03, idea de diseño) ────────────────
 * El tag "INFO" del chip "CASO REAL" abre un popover con la historia
 * verdadera detrás del caso (alert.case_story, catálogo curado — sin
 * spoilers: cuenta el caso de afuera, no la clave). Se cierra con Esc
 * — cortando el listener global de wireMenu en capture, mismo criterio
 * que wireHudConfirm/wireReference — con mousedown afuera y con el ✕
 * del header (que devuelve el foco al tag, como closeReference). */
const CASE_STORY = { el: null, onDown: null, onKey: null, back: null };

function closeCaseStory() {
  if (CASE_STORY.onDown) {
    document.removeEventListener("mousedown", CASE_STORY.onDown, true);
    CASE_STORY.onDown = null;
  }
  if (CASE_STORY.onKey) {
    document.removeEventListener("keydown", CASE_STORY.onKey, true);
    CASE_STORY.onKey = null;
  }
  if (CASE_STORY.el) { CASE_STORY.el.remove(); CASE_STORY.el = null; }
  // El ✕ (o Esc/afuera) deja el foco en el tag que lo abrió: sin esto
  // el teclado queda huérfano en <body> y Tab sigue de cualquier lado.
  if (CASE_STORY.back && CASE_STORY.back.focus) {
    CASE_STORY.back.focus({ preventScroll: true });
  }
  CASE_STORY.back = null;
}

function openCaseStory(alert, anchor) {
  closeCaseStory();                       // uno a la vez: reabre limpio
  if (!alert.case_story) return;
  CASE_STORY.back = anchor;
  const pop = node("div", "mon-story");
  // Header: kicker + ✕ (mismo patrón que el ✕ de #ref-overlay).
  const head = node("div", "mon-story-head");
  head.append(node("div", "mon-story-h", i18nT("mon.story.title")));
  const x = node("button", "small ghost mon-story-x", "✕");
  x.type = "button";
  x.setAttribute("aria-label", i18nT("mon.story.close"));
  x.addEventListener("click", (ev) => {
    ev.stopPropagation();
    closeCaseStory();
  });
  head.append(x);
  pop.append(head);
  pop.append(node("p", "mon-story-p", alert.case_story));
  pop.append(node("div", "mon-story-f", i18nT("mon.story.note")));
  document.body.append(pop);
  // Anclada al tag INFO, con el borde adentro de la pantalla; si no
  // entra abajo, sube sobre el botón.
  const r = anchor.getBoundingClientRect();
  const w = pop.offsetWidth;
  let left = Math.min(Math.max(8, r.right - w), window.innerWidth - w - 8);
  let top = r.bottom + 8;
  if (top + pop.offsetHeight > window.innerHeight - 8)
    top = Math.max(8, r.top - pop.offsetHeight - 8);
  pop.style.left = left + "px";
  pop.style.top = top + "px";
  CASE_STORY.el = pop;
  // Foco al ✕ al abrir: con teclado, Tab parte del popover y al cerrar
  // (✕/Esc/afuera) closeCaseStory lo devuelve al tag INFO — el cursor
  // nunca queda huérfano en <body>.
  x.focus();

  CASE_STORY.onKey = (ev) => {
    if (ev.key !== "Escape") return;
    ev.preventDefault();
    ev.stopImmediatePropagation();        // wireMenu no navega al menú
    closeCaseStory();
  };
  document.addEventListener("keydown", CASE_STORY.onKey, true);
  CASE_STORY.onDown = (ev) => {
    if (pop.contains(ev.target) || anchor.contains(ev.target)) return;
    closeCaseStory();
  };
  document.addEventListener("mousedown", CASE_STORY.onDown, true);
}

function toggleMonDetail(row, detail) {
  const willOpen = detail.hidden;
  for (const open of document.querySelectorAll("tr.mon-detail:not([hidden])")) {
    open.hidden = true;
    const prev = open.previousElementSibling;
    if (prev) {
      prev.classList.remove("open");
      const chev = prev.querySelector(".mon-chev");
      if (chev) chev.textContent = "▸";
    }
  }
  detail.hidden = !willOpen;
  row.classList.toggle("open", willOpen);
  const chev = row.querySelector(".mon-chev");
  if (chev) chev.textContent = willOpen ? "▾" : "▸";
}

/* Detalle expandible bajo la fila: cabecera fija (Event ID · Rule ·
 * Alert Type — F11) → MITRE → grid label:value con los campos libres y
 * QUÉ PASÓ como ÚLTIMA fila (pase 2, 2026-11-17: era callout de ancho
 * completo) → acción. Un solo detalle abierto a la vez
 * (toggleMonDetail). */
function monitoringDetail(alert, status) {
  const tr = node("tr", "mon-detail");
  tr.hidden = true;
  // Pase 3: el detalle toma el color de SU severidad — el CSS lee el
  // --tint de este data-severity (mismo mapa que la fila).
  tr.dataset.severity = alert.severity.toLowerCase();
  const td = node("td");
  td.colSpan = 5;

  const dt = node("div", "mon-dt");

  // Cabecera fija estilo SIEM: los tres campos que toda alerta repite,
  // aunque la fila ya los muestre — es el ancla de lectura del detalle.
  // Sin Event Time (el catálogo no trae timestamps) ni Role/Difficulty
  // (metadata de la plataforma, no de la alerta).
  const head = node("div", "mon-dt-grid");
  for (const [k, v] of [[i18nT("mon.detail.eventid"), alert.id],
                        [i18nT("mon.th.rule"), alert.rule],
                        [i18nT("mon.detail.type"), alert.alert_type]]) {
    head.append(node("span", "mon-dt-k", k));
    head.append(node("span", "mon-dt-v", v == null || v === "" ? "—" : String(v)));
  }
  dt.append(head);

  // MITRE antes del resumen (antes iba al pie, mezclado con los
  // botones). Fila alineada a la plantilla del grid desde 2026-11-17:
  // con flex propio el label quedaba desviado de la columna de labels.
  // 2026-11-18 (pedido en revisión): el valor se NORMALIZA como el resto
  // del detalle — texto plano con las técnicas unidas por coma, sin
  // encerrar en chips (era la única caja del grid).
  if (alert.mitre && alert.mitre.length) {
    const mitre = node("div", "mon-dt-grid mon-dt-mitre");
    mitre.append(node("span", "mon-dt-k", i18nT("mon.detail.mitre")));
    mitre.append(node("span", "mon-dt-v", alert.mitre.join(", ")));
    dt.append(mitre);
  }

  const LABELS = {
    hostname: i18nT("mon.detail.hostname"), source_ip: i18nT("mon.detail.srcip"),
    destination_ip: i18nT("mon.detail.dstip"), requested_url: i18nT("mon.detail.url"),
    user: i18nT("mon.detail.user"), service_account: i18nT("mon.detail.svcacct"),
    filename: i18nT("mon.detail.filename"), sha256: i18nT("mon.detail.sha256"), domain: i18nT("mon.detail.domain"),
  };
  // Campos indicador: solo estos llevan el pivot a Threat Intel (F12).
  // hostname/user/service_account NO son IOC consultables — sin botón.
  // `domain` entra en F15 (ALERT-23 pasa a ser pivotable).
  const TI_FIELDS = ["source_ip", "destination_ip", "requested_url",
                     "filename", "sha256", "domain"];
  const grid = node("div", "mon-dt-grid");
  for (const [k, label] of Object.entries(LABELS)) {
    const v = alert[k];
    if (v === undefined || v === null || v === "") continue;
    grid.append(node("span", "mon-dt-k", label));
    const val = node("span", "mon-dt-v", String(v));
    if (TI_FIELDS.includes(k)) {
      const btn = node("button", "small ghost ti-jump", i18nT("mon.detail.ti"));
      btn.type = "button";
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation(); // el clic no debe plegar el detalle
        openTIFromAlertDetail(v);
      });
      val.append(btn);
    }
    grid.append(val);
  }
  // QUÉ PASÓ como última fila del grid (pase 2, 2026-11-17): antes era
  // un callout de ancho completo con ::before; ahora es una fila más de
  // los datos — label alineado con el resto y valor que envuelve el
  // texto largo (ver test_shell F11).
  grid.append(node("span", "mon-dt-k", i18nT("mon.detail.what")));
  grid.append(node("span", "mon-dt-v mon-dt-summary", alert.summary));
  dt.append(grid);

  // Pase 3 (2026-11-17): SIN pie de acciones — el detalle cierra con
  // QUÉ PASÓ y los botones (canal + Endpoint →) viven en la celda
  // Action de la fila.
  td.append(dt);
  tr.append(td);
  return tr;
}

/* Acción por canal, siempre con texto: Main crea ticket; Investigation
 * abre el caso; Closed reabri. "Abrir consola" solo para is_case (la
 * entrada directa a #app sin rehacer el playbook). */
function monitoringActions(alert, status) {
  const out = [];
  if (status === "main") {
    const btn = node("button", "small primary", i18nT("mon.action.ticket"));
    btn.type = "button";
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      confirmCreateTicket(alert);
    });
    out.push(btn);
  } else if (status === "investigation") {
    const btn = node("button", "small", i18nT("mon.action.open"));
    btn.type = "button";
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      openCaseManagement(alert.id);
    });
    out.push(btn);
    if (alert.is_case) out.push(monConsoleBtn(alert));
  } else if (status === "closed") {
    if (alert.is_case) out.push(monConsoleBtn(alert));
    const btn = node("button", "small ghost", i18nT("mon.action.restart"));
    btn.type = "button";
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      confirmRestart(alert);
    });
    out.push(btn);
  }
  return out;
}

function monConsoleBtn(alert) {
  // Un caso real ya tomado no tiene por qué rehacer el playbook cada
  // vez que se vuelve — ir directo a la consola (hallazgo de la
  // revisión final: sin esto, la única entrada a #app era terminar el
  // wizard de nuevo, y eso reescribía playbook_progress en cada visita).
  const open = node("button", "small ghost", i18nT("mon.action.console"));
  open.type = "button";
  open.addEventListener("click", async (ev) => {
    ev.stopPropagation();
    CASE.alert = alert;
    const ok = await window.SOCConsole.boot();
    if (!ok) return;
    go("analyze");
  });
  return open;
}

/* ── Confirmación HUD (2026-11-12) ──────────────────────────────────────
 * Reemplaza al window.confirm nativo (la cajita gris del navegador,
 * "127.0.0.1:8099 dice") que rompía la estética. Componente
 * REUTILIZABLE: el mismo diálogo sirve para cualquier acción que pida
 * confirmación (podrá reemplazar también el confirm nativo de
 * "Eliminar correo").
 *
 * hudConfirm(opts) → Promise<bool>: se resuelve true con el botón
 * primario; false con Cancelar, Esc o clic en el fondo.
 */
const HCONF = { open: false, resolve: null, prevFocus: null };

function hudConfirm(opts) {
  opts = opts || {};
  if (HCONF.open) closeHudConfirm(false); // un diálogo a la vez

  q("#hud-confirm-eyebrow").textContent = opts.eyebrow || i18nT("hud.confirm.default");
  q("#hud-confirm-title").textContent = opts.title || i18nT("hud.confirm.ok");

  const sub = q("#hud-confirm-sub");
  sub.textContent = opts.subtitle || "";
  sub.hidden = !opts.subtitle;

  const msg = q("#hud-confirm-msg");
  msg.textContent = opts.message || "";
  msg.hidden = !opts.message;

  const grid = q("#hud-confirm-grid");
  grid.replaceChildren();
  for (const row of (opts.rows || [])) {
    grid.append(node("span", "hud-confirm-k", row[0]));
    const v = node("span", "hud-confirm-v", row[1]);
    if (row[2]) v.dataset.sev = row[2];
    grid.append(v);
  }
  grid.hidden = !grid.childElementCount;

  // `items`: viñetas de texto plano (las notas de una actualización).
  const list = q("#hud-confirm-list");
  list.replaceChildren();
  for (const it of (opts.items || [])) {
    list.append(node("li", opts.itemsCode ? "hud-confirm-code" : "", it));
  }
  if (opts.moreLine) list.append(node("li", "hud-confirm-more", opts.moreLine));
  list.hidden = !list.childElementCount;

  q("#hud-confirm-ok").textContent = opts.confirmLabel || i18nT("hud.confirm.ok");
  q("#hud-confirm-cancel").textContent = opts.cancelLabel || i18nT("hud.confirm.cancel");
  // `single`: un aviso sin alternativa (sólo el botón primario).
  q("#hud-confirm-cancel").hidden = !!opts.single;
  // `wide`: botones largos («Actualizar igual») no entran con el hint de teclas
  // en los 470 px de la placa común.
  q("#hud-confirm-overlay .hud-confirm-sheet").classList.toggle("is-wide", !!opts.wide);

  HCONF.prevFocus = document.activeElement;
  HCONF.open = true;
  q("#hud-confirm-overlay").hidden = false;
  // Foco inicial en el primario: Enter confirma, como en el confirm
  // nativo que reemplaza. Al cerrar vuelve al botón de origen.
  // `focusCancel`: para un aviso que aparece solo (sin que el usuario lo
  // pida), el foco arranca en Cancelar: un Enter que iba a otra cosa no lo
  // acepta. Con `single` no hay Cancelar y el foco va al único botón.
  // preventScroll: con una lista larga en una pantalla baja, enfocar el botón
  // scrolleaba la placa y dejaba el título fuera de vista.
  const firstFocus = opts.focusCancel && !opts.single ? "#hud-confirm-cancel" : "#hud-confirm-ok";
  q(firstFocus).focus({ preventScroll: true });

  return new Promise((resolve) => { HCONF.resolve = resolve; });
}

function closeHudConfirm(result) {
  if (!HCONF.open) return;
  HCONF.open = false;
  q("#hud-confirm-overlay").hidden = true;
  const resolve = HCONF.resolve;
  HCONF.resolve = null;
  const prev = HCONF.prevFocus;
  HCONF.prevFocus = null;
  if (resolve) resolve(result);
  if (prev && prev.isConnected && typeof prev.focus === "function") prev.focus();
}

function wireHudConfirm() {
  const overlay = q("#hud-confirm-overlay");
  q("#hud-confirm-ok").addEventListener("click", () => closeHudConfirm(true));
  q("#hud-confirm-cancel").addEventListener("click", () => closeHudConfirm(false));
  // Clic en el fondo (no en la placa) = cancelar.
  overlay.addEventListener("click", (ev) => {
    if (ev.target === overlay) closeHudConfirm(false);
  });
  // EN CAPTURA: el listener global de Esc (wireMenu) escucha en burbuja
  // y navega al menú — cortar acá evita que se entere. Mismo criterio
  // que wireReference/wireTeacherChat (ver comentario en bootShell).
  document.addEventListener("keydown", (ev) => {
    if (!HCONF.open) return;
    if (ev.key === "Escape") {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      closeHudConfirm(false);
      return;
    }
    // aria-modal: el Tab queda atrapado en los dos botones del diálogo.
    if (ev.key === "Tab") {
      const cancel = q("#hud-confirm-cancel");
      const ok = q("#hud-confirm-ok");
      const at = document.activeElement;
      if (cancel.hidden) { ev.preventDefault(); ok.focus(); return; }
      if (ev.shiftKey && at === cancel) { ev.preventDefault(); ok.focus(); }
      else if (!ev.shiftKey && at === ok) { ev.preventDefault(); cancel.focus(); }
      else if (at !== cancel && at !== ok) { ev.preventDefault(); cancel.focus(); }
      return;
    }
    // Enter / flechas no llegan a lo de abajo (el menú y el splash escuchan
    // el documento en burbuja: un Enter sobre «Actualizar» entraba además
    // al ítem del menú). Sin preventDefault: el botón sigue recibiendo su clic.
    ev.stopPropagation();
  }, true);
}

/* ── Actualizar desde la app (spec 2026-12-15) ───────────────────────────
 * Una consulta por apertura (`sessionStorage` soc-update-checked) a
 * /api/update/status. El resultado se MUESTRA solo en el splash o el menú:
 * nunca a mitad de un examen, un caso o una entrevista; si llega en otra
 * pantalla, espera al próximo `go()` que caiga en una de las dos.
 *
 *   1. «Novedades» (notas de parche pendientes) — antes que cualquier aviso.
 *   2. `disponible` -> «Hay una actualización» (Actualizar / Más tarde);
 *      `bloqueado` -> aviso con el motivo; `sin_conexion` -> una línea
 *      discreta en el menú; `al_dia` / `no_aplica` -> nada.
 *
 * «Actualizar» abre la capa «Actualizando…» (bloquea la UI, Esc/Atrás no la
 * cierran). Con reinicio automático se sondea /api/update/status (sin red)
 * una vez por segundo, hasta 60 s, y recién cuando el server contesta con
 * la versión nueva se recarga: nunca una recarga a ciegas (el service worker
 * serviría offline.html). */
const UPD = {
  result: null,        // respuesta de /api/update/status, hasta que se consume
  running: false,      // mostrando Novedades / aviso / actualizando
  retry: null,
};
const UPD_CHECKED = "soc-update-checked";
const UPD_POLL_MAX_MS = 60000;
const UPD_MANUAL_MAX_MS = 600000;  // reinicio a mano: da tiempo a cerrar y reabrir
const UPD_CHECK_EVERY_MS = 2500;   // re-pregunta mientras el server chequea la red
const UPD_CHECK_MAX_TRIES = 40;    // ~100 s: más que el timeout del fetch (60 s)
const UPD_CMD = "python console/server.py";

function updateStart() {
  let checked = false;
  try {
    checked = !!sessionStorage.getItem(UPD_CHECKED);
    sessionStorage.setItem(UPD_CHECKED, "1");
  } catch (e) { /* navegación privada: se consulta igual, una vez por carga */ }
  // Con la apertura ya consultada (F5), solo se leen las notas pendientes del
  // disco: sin red y sin volver a ofrecer lo que el usuario dejó para «Más tarde».
  const deliver = (res) => {
    UPD.result = res;
    if (res.state === "sin_conexion") {
      const note = q("#menu-update-note");
      note.textContent = i18nT("upd.check.fail");
      note.hidden = false;
    }
    updateTick();
  };
  // El server chequea la red en segundo plano: mientras `checking` sea true
  // responde con el estado local y se vuelve a preguntar cada pocos segundos
  // (con tope: si nunca termina, queda en silencio). Las notas pendientes ya
  // se pueden mostrar sin esperar a la red.
  const ask = (tries, notesShown) => {
    api("/api/update/status", checked ? { fetch: false } : {}).then((res) => {
      if (!res || typeof res.state !== "string") return;
      if (checked) res = { ...res, state: "al_dia" };
      if (res.checking) {
        res = { ...res, state: "al_dia" };
        if (tries < UPD_CHECK_MAX_TRIES) {
          if (!notesShown && res.pending_notes && res.pending_notes.length) {
            deliver(res);
            notesShown = true;
          }
          setTimeout(() => ask(tries + 1, notesShown), UPD_CHECK_EVERY_MS);
          return;
        }
      }
      if (notesShown) res = { ...res, pending_notes: [] };
      deliver(res);
    });
  };
  ask(0, false);
}

function updateLayerOpen() {
  return !!document.querySelector('[role="dialog"]:not([hidden])');
}

function updateTick() {
  const res = UPD.result;
  if (!res || UPD.running) return;
  const wants = (res.pending_notes && res.pending_notes.length)
    || res.state === "disponible" || res.state === "bloqueado";
  if (!wants) { UPD.result = null; return; }
  const screen = document.body.dataset.screen;
  if (screen !== "splash" && screen !== "menu") return;   // espera al próximo go()
  if (updateLayerOpen()) {
    // Onboarding, chat del profesor, otro diálogo: sin evento al cerrarse,
    // se reintenta (acotado: termina cuando el resultado se consume).
    clearTimeout(UPD.retry);
    UPD.retry = setTimeout(updateTick, 1500);
    return;
  }
  UPD.result = null;
  UPD.running = true;
  updateSequence(res).finally(() => { UPD.running = false; updateTick(); });
}

/* Números de actualización en pantalla: la app está en fase de pruebas y
 * se muestra como 0.N ("Versión 0.15"), no como el entero crudo de
 * novedades.yaml ("Versión 15"). El entero sigue siendo el contador
 * interno que comparan status/seen — sólo cambia el rótulo. */
const updVer = (v) => `0.${v}`;

async function updateSequence(res) {
  if (res.pending_notes && res.pending_notes.length) {
    await showNovedades(res.pending_notes);
  }
  if (res.state === "disponible") {
    const notes = [];
    for (const e of (res.notes || [])) for (const n of (e.notas || [])) notes.push(n);
    const items = notes.slice(0, 5);
    if (notes.length > 5) items.push(i18nT("upd.more", { n: notes.length - 5 }));
    const ok = await hudConfirm({
      eyebrow: i18nT("upd.eyebrow"),
      title: i18nT("upd.available.title"),
      subtitle: res.remote_version ? i18nT("upd.version", { a: updVer(res.version), b: updVer(res.remote_version) }) : "",
      message: i18nT("upd.available.msg"),
      items,
      confirmLabel: i18nT("upd.btn.update"),
      cancelLabel: i18nT("upd.btn.later"),
      focusCancel: true,    // aparece solo: un Enter perdido no debe actualizar
    });
    if (ok) await runUpdate(res);
  } else if (res.state === "bloqueado") {
    // El repo oficial manda: se avisa qué archivos se reemplazan y, si el
    // usuario insiste, se actualiza igual (los cambios quedan en un git stash).
    const files = res.changed || [];
    const ok = await hudConfirm({
      eyebrow: i18nT("upd.eyebrow"),
      title: i18nT("upd.available.title"),
      subtitle: res.remote_version ? i18nT("upd.version", { a: updVer(res.version), b: updVer(res.remote_version) }) : "",
      message: res.why || "",
      items: files,
      itemsCode: true,
      moreLine: res.changed_more > 0 ? i18nT("upd.more", { n: res.changed_more }) : "",
      wide: true,
      confirmLabel: i18nT("upd.btn.anyway"),
      cancelLabel: i18nT("upd.btn.later"),
      focusCancel: true,    // aparece solo: un Enter perdido no debe actualizar
    });
    if (ok) await runUpdate(res, true);
  }
}

/* Novedades: una sección por versión (la más nueva arriba). `Entendido` o Esc
 * la dan por vista: se marca la mayor versión y no vuelve a aparecer. */
function showNovedades(entries) {
  const overlay = q("#novedades-overlay");
  const host = q("#novedades-list");
  host.replaceChildren();
  const sorted = [...entries].sort((a, b) => b.version - a.version);
  for (const e of sorted) {
    const sec = node("section", "upd-ver");
    sec.append(node("h4", "upd-ver-h",
      i18nT("upd.notes.ver", { v: updVer(e.version) }) + (e.fecha ? ` · ${e.fecha}` : "")));
    const ul = node("ul", "upd-ver-list");
    for (const n of (e.notas || [])) ul.append(node("li", "", n));
    sec.append(ul);
    host.append(sec);
  }
  const maxVersion = Math.max(...entries.map((e) => e.version));
  const prev = document.activeElement;
  overlay.hidden = false;
  host.scrollTop = 0;
  // preventScroll: en una pantalla baja el botón queda abajo y enfocarlo
  // scrolleaba la placa, dejando el título y la primera nota fuera de vista.
  q("#novedades-ok").focus({ preventScroll: true });
  return new Promise((resolve) => {
    const finish = () => {
      overlay.hidden = true;
      document.removeEventListener("keydown", onKey, true);
      q("#novedades-ok").removeEventListener("click", finish);
      api("/api/update/seen", { version: maxVersion });
      if (prev && prev.isConnected && typeof prev.focus === "function") prev.focus();
      resolve();
    };
    const onKey = (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault(); ev.stopImmediatePropagation(); finish(); return;
      }
      if (ev.key === "Tab") {      // un solo botón: el Tab no sale de la capa
        ev.preventDefault(); q("#novedades-ok").focus(); return;
      }
      ev.stopPropagation();        // ver hudConfirm: nada llega al menú/splash
    };
    document.addEventListener("keydown", onKey, true);
    q("#novedades-ok").addEventListener("click", finish);
  });
}

/* «Actualizando…»: capa que bloquea. Mientras `closable` es false ni Esc ni
 * Atrás (mobile.js manda un Esc) hacen nada. */
const UPDING = { closable: false, onClose: null, opts: null };

function setUpdating(opts) {
  UPDING.opts = opts;
  const title = opts.titleKey ? i18nT(opts.titleKey) : opts.title;
  const msg = opts.msgFn ? opts.msgFn()
    : (opts.msgKey ? i18nT(opts.msgKey) : opts.message);
  q("#updating-title").textContent = title;
  q("#updating-msg").textContent = msg;
  q("#updating-timer").textContent = opts.timer || "";
  UPDING.closable = !!opts.closable;
  const foot = q("#updating-foot");
  foot.hidden = !opts.closable;
  if (opts.closable) q("#updating-close").textContent =
    opts.closeLabel || i18nT("pb.aria.close");
}

function openUpdating() {
  const overlay = q("#updating-overlay");
  overlay.hidden = false;
  const focusTarget = UPDING.closable ? q("#updating-close") : q("#updating-sheet");
  focusTarget.focus();
}

function closeUpdating() {
  if (!UPDING.closable) return;
  q("#updating-overlay").hidden = true;
  if (UPDING.onClose) UPDING.onClose();
}

function wireUpdating() {
  q("#updating-close").addEventListener("click", closeUpdating);
  // EN CAPTURA (como hudConfirm): el Esc del menú escucha en burbuja.
  document.addEventListener("keydown", (ev) => {
    if (q("#updating-overlay").hidden) return;
    if (ev.key === "Escape") {
      ev.preventDefault(); ev.stopImmediatePropagation(); closeUpdating(); return;
    }
    if (ev.key === "Tab") {
      ev.preventDefault();
      (UPDING.closable ? q("#updating-close") : q("#updating-sheet")).focus();
      return;
    }
    ev.stopPropagation();
  }, true);
}

/* Sondeo del reinicio. `target` = versión que dice el upstream (puede ser
 * null si sus notas no se pudieron leer). `bootId` = el id del proceso viejo
 * (lo manda el server en status/apply): el reinicio recién cuenta cuando el id
 * CAMBIÓ, porque un proceso viejo que sigue vivo ya lee la versión nueva del
 * disco y la daría por buena. Sin `bootId` (server muy viejo) vale la versión,
 * o "el server cayó y volvió" si no se conoce. `opts`: `maxMs` (tope; por
 * defecto UPD_POLL_MAX_MS) y `cancelled()` (cortar el sondeo). Resuelve "ok",
 * "timeout" o "cancelled". */
function pollRestart(target, bootId, opts) {
  opts = opts || {};
  const maxMs = opts.maxMs || UPD_POLL_MAX_MS;
  const t0 = Date.now();
  let sawDown = false;
  return new Promise((resolve) => {
    const step = async () => {
      if (opts.cancelled && opts.cancelled()) { resolve("cancelled"); return; }
      const elapsed = Date.now() - t0;
      if (elapsed >= maxMs) { resolve("timeout"); return; }
      q("#updating-timer").textContent = `${Math.floor(elapsed / 1000)} s`;
      let r = null;
      const ctrl = new AbortController();
      const abort = setTimeout(() => ctrl.abort(), 2500);
      try {
        const res = await fetch("/api/update/status", {
          method: "POST", signal: ctrl.signal,
          headers: { "Content-Type": "application/json",
                     "X-Lang": (window.SOCi18n
                       ? window.SOCi18n.getLang() : "es") },
          body: JSON.stringify({ fetch: false }),
        });
        r = await res.json();
      } catch (e) {
        sawDown = true;           // el server está reiniciando
      }
      clearTimeout(abort);
      if (r && typeof r.version === "number") {
        const restarted = bootId ? (!!r.boot_id && r.boot_id !== bootId) : true;
        const versionOk = target != null ? r.version >= target : (bootId ? true : sawDown);
        if (restarted && versionOk) { resolve("ok"); return; }
      }
      setTimeout(step, 1000);
    };
    step();
  });
}

async function runUpdate(res, discardLocal) {
  setUpdating({ titleKey: "upd.title", msgKey: "upd.installing",
    closable: false });
  openUpdating();
  const r = await api("/api/update/apply", discardLocal ? { discard_local: true } : {});
  // "No se pudo hablar con el servidor" = cortó la conexión justo al
  // reiniciarse: puede haber actualizado igual, se sondea.
  const lost = !r.ok && /^No se pudo hablar/.test(r.error || "");
  if (!r.ok && !r.busy && !lost) {
    setUpdating({ titleKey: "upd.fail.title",
      msgFn: () => r.error || i18nT("upd.fail.msg"),
      closable: true });
    openUpdating();
    return;
  }
  const bootId = r.boot_id || res.boot_id || null;
  if (r.ok && r.restart === "manual") {
    // Reinicio manual (Windows): la capa queda abierta y se cierra sola, con
    // recarga, cuando el server nuevo contesta (boot_id distinto). «Cerrar»
    // la deja de lado y corta el sondeo.
    let cancelled = false;
    setUpdating({ titleKey: "upd.done.title", msgKey: "upd.done.msg",
      closable: true });
    UPDING.onClose = () => { cancelled = true; };
    openUpdating();
    const manual = await pollRestart(res.remote_version, bootId,
      { maxMs: UPD_MANUAL_MAX_MS, cancelled: () => cancelled });
    if (manual === "ok") {
      UPDING.onClose = null;
      try { sessionStorage.removeItem(UPD_CHECKED); } catch (e) { /* ídem */ }
      location.reload();
    }
    return;
  }
  const outcome = await pollRestart(res.remote_version, bootId);
  if (outcome === "ok") {
    // Sin esto, la recarga no volvería a consultar y no habría Novedades.
    try { sessionStorage.removeItem(UPD_CHECKED); } catch (e) { /* ídem */ }
    location.reload();
    return;
  }
  setUpdating({ titleKey: "upd.confirm.fail",
    msgFn: () => i18nT("upd.confirm.msg") + " "
      + (r.restart_hint || res.restart_hint || i18nT("upd.restart.hint", { cmd: UPD_CMD })),
    closable: true });
  openUpdating();
}

function confirmCreateTicket(alert) {
  // Antes: confirm nativo del navegador. Ahora el diálogo HUD con la
  // consecuencia del flujo a la vista — para una plataforma que enseña,
  // confirmar deja de ser un "¿estás seguro?" vacío y pasa a explicar
  // qué desencadena (Investigation → Case Management → un ticket a la vez).
  hudConfirm({
    eyebrow: i18nT("hud.confirm.default"),
    title: i18nT("mon.createticket.label"),
    subtitle: `${alert.id} · ${alert.rule}`,
    message: i18nT("mon.createticket.msg"),
    rows: [
      [i18nT("hud.row.sev"), monSeverityLabel(alert.severity), alert.severity.toLowerCase()],
      [i18nT("hud.row.type"), alert.alert_type],
    ],
    confirmLabel: i18nT("mon.createticket.label"),
    cancelLabel: i18nT("hud.confirm.cancel"),
  }).then((ok) => {
    if (ok) createTicket(alert.id);
  });
}

async function createTicket(alertId) {
  const r = await api("/api/monitoring/create-ticket", { alert_id: alertId });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }
  await openMonitoring();
  openCaseManagement(alertId);
}

function confirmRestart(alert) {
  // Mismo criterio que confirmCreateTicket: el diálogo explica QUÉ
  // desencadena en vez de preguntar "¿estás seguro?" vacío — reiniciar
  // deshace el intento completo y libera lo que se aisló en él
  // (Reiniciar alerta, 2026-12-11: reemplaza al viejo Reabrir).
  hudConfirm({
    eyebrow: i18nT("hud.confirm.default"),
    title: i18nT("pb.close.title"),
    subtitle: `${alert.id} · ${alert.rule}`,
    message: i18nT("pb.close.msg"),
    rows: [
      [i18nT("hud.row.sev"), monSeverityLabel(alert.severity), alert.severity.toLowerCase()],
      [i18nT("hud.row.type"), alert.alert_type],
    ],
    confirmLabel: i18nT("hud.confirm.restart"),
    cancelLabel: i18nT("hud.confirm.cancel"),
  }).then(async (ok) => {
    if (!ok) return;
    const r = await api("/api/alert/restart", {});
    if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }
    const n = (r.released || []).length;
    window.SOCConsole.toast(n
      ? i18nT(n > 1 ? "pb.close.toast.n2" : "pb.close.toast.n1", { n })
      : i18nT("pb.close.toast.n0"));
    openMonitoring();
  });
}

function wireMonitoring() {
  q("#mon-nav").addEventListener("click", (ev) => {
    const item = ev.target.closest(".mon-nav-item");
    if (!item) return;
    const target = item.dataset.mon;
    for (const btn of document.querySelectorAll(".mon-nav-item")) {
      btn.toggleAttribute("aria-current", btn === item);
    }
    for (const sec of document.querySelectorAll(".mon-section")) {
      sec.hidden = sec.dataset.monSection !== target;
    }
  });

  // Filtros por canal (pase 3): el estado vive en MON.filters[canal]
  // y cualquier cambio repinta la lista — replaceChildren pliega el
  // detalle abierto, a propósito (el resultado ya no es el mismo).
  const body = q("#mon-body");
  body.addEventListener("input", (ev) => {
    const ctl = ev.target.closest(".mon-f");
    const flt = ctl && ctl.closest("[data-mon-flt]");
    if (!flt) return;
    MON.filters[flt.dataset.monFlt][ctl.dataset.f] = ctl.value;
    renderMonitoringLists();
  });
  body.addEventListener("click", (ev) => {
    const clear = ev.target.closest(".mon-f-clear");
    const flt = clear && clear.closest("[data-mon-flt]");
    if (!flt) return;
    const f = MON.filters[flt.dataset.monFlt];
    f.sev = ""; f.rule = ""; f.type = "";
    for (const ctl of flt.querySelectorAll(".mon-f")) ctl.value = "";
    renderMonitoringLists();
  });
}

/* ── Case Management ─────────────────────────────────────────────────── */

const CASE = { alert: null };

async function openCaseManagement(alertId) {
  let alert = MON.alerts.find((a) => a.id === alertId);
  if (!alert) {
    await openMonitoring();
    alert = MON.alerts.find((a) => a.id === alertId);
  }
  if (!alert) { window.SOCConsole.toast(i18nT("incdet.none"), true); return; }

  CASE.alert = alert;
  const host = q("#mon-case-detail");
  host.replaceChildren();

  const row = (k, v) => {
    const r = node("div", "mon-case-row");
    r.append(node("span", "mon-case-k", k));
    r.append(node("span", "mon-case-v", v || "—"));
    return r;
  };
  host.append(row(i18nT("incdet.name"), alert.rule));
  host.append(row(i18nT("incdet.desc"), alert.summary));
  host.append(row(i18nT("incdet.type"), alert.alert_type));

  // El resto de los campos libres del YAML (hostname, IPs, URL, lo que
  // tenga cada alerta según su tipo) — sin esto, una alerta is_case:
  // false no muestra NADA para investigar (hallazgo de la revisión
  // final). severity ya se ve en Monitoring; mitre ya se ve como texto
  // plano en la fila del detalle; status/scenario/is_case/id son
  // metadatos internos, no datos de la alerta.
  const SKIP = new Set(["id", "rule", "summary", "alert_type", "severity",
                        "mitre", "status", "scenario", "is_case",
                        "case_story"]);
  const LABELS = {
    hostname: "Hostname", source_ip: i18nT("incdet.srcip"),
    destination_ip: i18nT("incdet.dstip"), requested_url: i18nT("incdet.url"),
  };
  for (const [key, value] of Object.entries(alert)) {
    if (SKIP.has(key)) continue;
    host.append(row(LABELS[key] || key, value));
  }

  go("case");
}

/* ── El wizard del playbook ──────────────────────────────────────────── */

const PB = { current: null, history: [] };

async function openPlaybookWizard() {
  PB.history = [];
  await loadPlaybookNode("start");
  q("#playbook-overlay").hidden = false;
}

async function loadPlaybookNode(nodeId) {
  const r = await api("/api/playbook/get", { node_id: nodeId });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }
  renderPlaybookNode(r.node);
}

function renderPlaybookNode(n) {
  PB.current = n;

  if (n.terminal) {
    q("#playbook-overlay").hidden = true;
    finishPlaybook(n.outcome);
    return;
  }

  q("#playbook-question").textContent = n.question;
  const opts = q("#playbook-options");
  opts.replaceChildren();
  for (const opt of n.options) {
    const btn = node("button", "playbook-opt", opt.label);
    btn.type = "button";
    btn.addEventListener("click", () => chooseInPlaybook(n.id, opt.label));
    opts.append(btn);
  }

  q("#btn-playbook-back").disabled = PB.history.length === 0;
}

async function chooseInPlaybook(nodeId, label) {
  const r = await api("/api/playbook/advance", { node_id: nodeId, choice: label });
  if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }
  PB.history.push(nodeId);
  renderPlaybookNode(r.node);
}

function playbookBack() {
  const prev = PB.history.pop();
  if (!prev) return;
  loadPlaybookNode(prev);
}

async function finishPlaybook(outcome) {
  const alert = CASE.alert;
  if (!alert) return;

  // Un terminal "fp" cierra directo con el formulario corto, sea o no
  // un caso real — spec §6.2. El criterio para ir a la consola no es
  // solo is_case, es is_case Y que el playbook haya terminado en
  // "investigate" (hallazgo de la revisión final: antes, un caso real
  // SIEMPRE entraba a la consola sin mirar el outcome).
  if (alert.is_case && outcome === "investigate") {
    // SC-001: el playbook terminó, ahora sí a la consola real — mismo
    // boot() que ya usa go("analyze") hoy, sin tocar console.js.
    const ok = await window.SOCConsole.boot();
    if (!ok) return;
    go("analyze");
    return;
  }

  // Alerta simple, o un caso real que dio falso positivo: resumen +
  // cierre directo con veredicto, sin consola de queries detrás.
  renderSimpleCaseClose(outcome);
}

function renderSimpleCaseClose(outcome) {
  const host = q("#mon-case-detail");
  // Sacar una caja de cierre anterior antes de agregar la nueva: sin
  // esto, repetir el playbook (ej. tras Reiniciar) apilaba una caja de
  // cierre arriba de la otra en vez de reemplazarla.
  const old = host.querySelector(".mon-case-close");
  if (old) old.remove();
  const box = node("div", "mon-case-close");
  box.append(node("p", "mon-case-close-h",
    outcome === "fp"
      ? i18nT("pb.close.confirm")
      : i18nT("pb.close.ended")));

  const verdictRow = node("div", "opt-choices");
  pickRow(verdictRow, ["TP", "FP"]);
  if (outcome === "fp") {
    // Precargar FP tiene que pasar por el click real del botón, no solo
    // setear dataset.value: eso deja la pantalla mostrando TP/FP sin
    // nada marcado mientras igual se envía FP — el analista ve un
    // formulario que no refleja lo que va a mandar (hallazgo de la
    // revisión final).
    const fpBtn = Array.from(verdictRow.children)
      .find((b) => b.dataset.value === "FP");
    if (fpBtn) fpBtn.click();
  }

  const reason = document.createElement("textarea");
  reason.rows = 3;
  reason.placeholder = i18nT("pb.close.ask");

  const submit = node("button", "primary", i18nT("pb.close.btn"));
  submit.type = "button";
  submit.addEventListener("click", async () => {
    const r = await window.SOCConsole.api("/api/alert/verdict", {
      verdict: verdictRow.dataset.value, reason: reason.value,
    });
    if (!r.ok) { window.SOCConsole.toast(r.error, true); return; }
    window.SOCConsole.toast(i18nT("pb.close.done"));
    go("monitoring");
  });

  box.append(verdictRow, reason, submit);
  host.append(box);
}

function wireCaseManagement() {
  q("#btn-mon-start-playbook").addEventListener("click", openPlaybookWizard);
  q("#btn-playbook-back").addEventListener("click", playbookBack);
  q("#btn-playbook-close").addEventListener("click", () => {
    q("#playbook-overlay").hidden = true;
  });

  // Mismo patrón que #ref-overlay (línea ~2188): con el wizard abierto,
  // Esc lo cierra y NO navega al menú — el listener global de Esc
  // escucha en burbuja, hay que cortarle el evento acá. Sin esto, Esc
  // con el playbook abierto mandaba al menú y dejaba el overlay
  // flotando encima, clickeable, sobre una pantalla distinta (hallazgo
  // de la revisión final).
  document.addEventListener("keydown", (ev) => {
    if (q("#playbook-overlay").hidden) return;
    if (ev.key === "Escape") {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      q("#playbook-overlay").hidden = true;
    }
  });
}

/* ── Organización ACME: Log Management (SPEC-v2.5-EDR.md §3) ───────────
 * Point-and-click sobre el mismo motor que ya corre KQL/SPL -- nunca un
 * segundo motor. Ver docs/superpowers/specs/2026-10-13-log-management-design.md.
 */

const LM = { sources: null, fields: {}, filters: [] };

const LM_OPS = ["==", "!=", "<", ">", "<=", ">=", "contains", "startswith",
                "endswith", "in"];

async function openLogMgmt() {
  if (!LM.sources) {
    const r = await api("/api/logmgmt/sources", {});
    if (!r.ok) {
      window.SOCConsole.toast(r.error || i18nT("lm.sources.fail"), true);
      return;
    }
    LM.sources = r.sources;
    const sel = q("#lm-source");
    sel.replaceChildren();
    for (const s of LM.sources) {
      const opt = document.createElement("option");
      opt.value = s;
      opt.textContent = s;
      sel.append(opt);
    }
  }
  if (LM.filters.length === 0) addLMFilterRow();
  await loadLMFieldsForCurrentSource();
  renderLMFilters();
}

async function loadLMFieldsForCurrentSource() {
  const source = q("#lm-source").value;
  if (!source || LM.fields[source]) return;
  const r = await api("/api/logmgmt/fields", { source });
  if (r.ok) LM.fields[source] = r.fields;
}

function addLMFilterRow() {
  LM.filters.push({ field: "", op: "==", value: "" });
  renderLMFilters();
}

function renderLMFilters() {
  const box = q("#lm-filters");
  box.replaceChildren();
  const source = q("#lm-source").value;
  const fields = LM.fields[source] || [];

  // Un filtro recién agregado (o uno de otra fuente al cambiar de tabla)
  // puede tener `filt.field` vacío o apuntando a un campo que ya no
  // existe en esta fuente. El <select> lo muestra igual -- el navegador
  // elige la primera opción visualmente -- pero `filt.field` se queda
  // desincronizado, y runLMSearch() lo descarta en silencio (el filtro
  // nunca se aplica y la búsqueda devuelve la tabla entera sin avisar).
  // Sincronizar el estado con lo que el <select> va a mostrar de verdad.
  for (const filt of LM.filters) {
    if (fields.length && !fields.includes(filt.field)) {
      filt.field = fields[0];
    }
  }

  LM.filters.forEach((filt, i) => {
    const row = node("div", "lm-filter-row");

    const fieldSel = node("select", "lm-filter-field");
    for (const f of fields) {
      const opt = document.createElement("option");
      opt.value = f;
      opt.textContent = f;
      if (f === filt.field) opt.selected = true;
      fieldSel.append(opt);
    }
    fieldSel.addEventListener("change", () => {
      filt.field = fieldSel.value;
      updateLMPreview();
    });

    const opSel = node("select", "lm-filter-op");
    for (const op of LM_OPS) {
      const opt = document.createElement("option");
      opt.value = op;
      opt.textContent = op;
      if (op === filt.op) opt.selected = true;
      opSel.append(opt);
    }
    opSel.addEventListener("change", () => {
      filt.op = opSel.value;
      updateLMPreview();
    });

    const valInput = node("input", "lm-filter-value");
    valInput.type = "text";
    valInput.value = filt.value;
    valInput.addEventListener("input", () => {
      filt.value = valInput.value;
      updateLMPreview();
    });

    const remove = node("button", "small ghost", "x");
    remove.addEventListener("click", () => {
      LM.filters.splice(i, 1);
      renderLMFilters();
    });

    row.append(fieldSel, opSel, valInput, remove);
    box.append(row);
  });

  updateLMPreview();
}

function updateLMPreview() {
  const source = q("#lm-source").value;
  const parts = LM.filters
    .filter((f) => f.field && f.value !== "")
    .map((f) => `${f.field} ${f.op} "${f.value}"`);
  const preview = parts.length
    ? `${source} | where ${parts.join(" and ")}`
    : source;
  q("#lm-preview").textContent = preview;
}

async function runLMSearch() {
  const source = q("#lm-source").value;
  const filters = LM.filters.filter((f) => f.field && f.value !== "");
  const r = await api("/api/logmgmt/run", { source, filters });

  const box = q("#lm-results");
  box.replaceChildren();
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("lm.run.fail"), true);
    return;
  }
  if (!r.rows.length) {
    box.append(node("p", "org-empty", i18nT("lm.empty")));
    return;
  }
  for (const row of r.rows) {
    const line = node("div", "org-ev-row");
    line.textContent = JSON.stringify(row);
    box.append(line);
  }
}

async function openLMFromDevice(hostname) {
  LM.filters = [{ field: "DeviceName", op: "==", value: hostname }];
  for (const btn of document.querySelectorAll(".org-nav-item")) {
    btn.toggleAttribute("aria-current", btn.dataset.org === "logmgmt");
  }
  for (const sec of document.querySelectorAll(".org-section")) {
    sec.hidden = sec.dataset.orgSection !== "logmgmt";
  }
  q("#lm-results").replaceChildren();

  // openLogMgmt() es quien llena las <option> del <select> cuando las
  // fuentes todavía no se cargaron (el camino normal: EDR es la primera
  // pantalla de Organización, así que al llegar acá desde un dispositivo
  // casi siempre es la primera vez que se abre Log Management). Asignar
  // sel.value ANTES de eso no hace nada -- un <select> sin <option>
  // ignora el valor en silencio -- y el salto terminaba abriendo la
  // fuente que quedara primera alfabéticamente, no DeviceProcessEvents
  // (hallado en la revisión final de este plan).
  await openLogMgmt();

  const sel = q("#lm-source");
  if (LM.sources && LM.sources.includes("DeviceProcessEvents")) {
    sel.value = "DeviceProcessEvents";
  }
  await loadLMFieldsForCurrentSource();
  renderLMFilters();
}

function wireLogMgmt() {
  q("#lm-source").addEventListener("change", async () => {
    await loadLMFieldsForCurrentSource();
    renderLMFilters();
  });
  q("#lm-add-filter").addEventListener("click", addLMFilterRow);
  q("#lm-run").addEventListener("click", runLMSearch);
}

/* ── Organización ACME: Threat Intel (SPEC-v2.5-EDR.md §5) ──────────────
 * Buscador de IOCs contra una lista curada de reportes reales. No toca
 * el dataset de ningún caso -- no hay QueryEngine, no hay sesión que
 * actualizar. Ver docs/superpowers/specs/2026-10-13-threat-intel-design.md.
 */

function openThreatIntel() {
  // Estado vacío inicial (2026-11-12): antes la sección abría con el
  // contenedor de resultados en blanco, sin decir qué hacer.
  q("#ti-result").replaceChildren(
    node("p", "org-empty",
      i18nT("ti.input.hint"))
  );
}

function renderTIResult(resp) {
  tiLast = resp;
  const box = q("#ti-result");
  box.replaceChildren();

  if (!resp.ok) {
    const err = node("p", "ti-error", resp.error || i18nT("ti.search.fail"));
    box.append(err);
    return;
  }

  if (resp.found) {
    const card = node("div", "ti-match");
    // F13: chip de veredicto estilo LetsDefend. La lista curada solo
    // contiene indicadores de reportes reales → el veredicto es
    // MALICIOUS; el type va en el heading como hasta ahora.
    const head = node("p", "ti-match-head");
    head.append(node("span", "ti-verdict mal", "MALICIOUS"));
    head.append(document.createTextNode(`Indicador conocido (${resp.type})`));
    // Code review: el server manda de qué feed salió el match. Sin el
    // chip, un IOC curado y uno del snapshot se ven idénticos.
    if (resp.feed) {
      head.append(node("span", `ti-feed-chip ${resp.feed}`,
        resp.feed === "curated" ? i18nT("ti.feed.curated") : i18nT("ti.feed.urlhaus")));
    }
    card.append(head);
    // F13: DATA SOURCE clickeable hacia la URL del informe. Los IOC
    // del caso no traen report_url (B) → texto plano, sin link.
    const src = node("p", "ti-match-source");
    src.append(node("span", "ti-ds-label", "DATA SOURCE"));
    if (resp.report_url) {
      const a = node("a", "ti-ds-link", resp.source);
      a.href = resp.report_url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      src.append(a);
    } else {
      src.append(document.createTextNode(resp.source));
    }
    card.append(src);
    // B (2026-11-15): los IOCs del caso no traen report -- la línea
    // solo se agrega cuando hay report que mostrar.
    if (resp.report) {
      card.append(node("p", "ti-match-report", resp.report));
    }
    // Code review: tags y firma viajan en la respuesta y nadie los
    // pintaba -- son datos que el analista quiere ver en la tarjeta.
    if (Array.isArray(resp.tags) && resp.tags.length) {
      card.append(node("p", "ti-match-tags", `TAGS: ${resp.tags.join(", ")}`));
    }
    if (resp.signature) {
      card.append(node("p", "ti-match-sig", `FIRMA: ${resp.signature}`));
    }
    box.append(card);
  } else {
    const card = node("div", "ti-no-match");
    const head = node("p", "ti-no-match-head");
    head.append(node("span", "ti-verdict unk", "UNKNOWN"));
    head.append(document.createTextNode(i18nT("ti.notfound")));
    card.append(head);
    // F13: el miss no es veredicto de inocencia -- es un hueco de los
    // dos feeds (curado y snapshot), y ninguno de los dos es exhaustivo.
    card.append(node("p", "ti-no-match-note",
      i18nT("ti.absence")));
    box.append(card);
  }
}

async function runTILookup() {
  const value = q("#ti-input").value.trim();
  if (!value) {
    renderTIResult({ ok: false, error: i18nT("ti.empty") });
    return;
  }
  const r = await api("/api/threat-intel/lookup", { value });
  renderTIResult(r);
}

async function openTIFromNetworkRow(value) {
  if (!value) return;
  for (const btn of document.querySelectorAll(".org-nav-item")) {
    btn.toggleAttribute("aria-current", btn.dataset.org === "threat-intel");
  }
  for (const sec of document.querySelectorAll(".org-section")) {
    sec.hidden = sec.dataset.orgSection !== "threat-intel";
  }
  openThreatIntel();
  q("#ti-input").value = value;
  await runTILookup();
}

/* F12: pivot desde el detalle de una alerta de Monitoring. La alerta
 * vive en la pantalla Monitoring y Threat Intel vive dentro de Org —
 * primero navega si hace falta y después reutiliza el mismo flujo que
 * el botón de las filas de red del EDR (openTIFromNetworkRow). */
async function openTIFromAlertDetail(value) {
  if (!value) return;
  if (SH.screen !== "org") await go("org");
  await openTIFromNetworkRow(value);
}

/* Hueco EDR (spec 2026-11-17 §3.5, docs/superpowers/specs/
 * 2026-11-17-hueco-edr-coherencia-design.md): cierra la coherencia
 * alerta → dispositivo → registros — toda alerta con hostname llega a
 * su ficha en Endpoint Security en un clic, como en LetsDefend. La
 * alerta vive en Monitoring y Endpoint Security vive dentro de Org:
 * primero navega si hace falta, deja la sección EDR activa (mismo
 * idioma que openTIFromNetworkRow) y reutiliza la ficha de dispositivo
 * ya existente (openDeviceDetail). Cero endpoints nuevos. */
async function openEDRFromAlertDetail(hostname) {
  if (!hostname) return;
  if (SH.screen !== "org") await go("org");
  for (const btn of document.querySelectorAll(".org-nav-item")) {
    btn.toggleAttribute("aria-current", btn.dataset.org === "edr");
  }
  for (const sec of document.querySelectorAll(".org-section")) {
    sec.hidden = sec.dataset.orgSection !== "edr";
  }
  await openDeviceDetail(hostname);
}

function wireThreatIntel() {
  q("#ti-search").addEventListener("click", runTILookup);
  q("#ti-input").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") runTILookup();
  });
}

/* ── Organización ACME: Email Security (SPEC-v2.5-EDR.md §6) ───────────
 * Bandeja de correos de organización, filtrable, con triage simple de
 * phishing. No toca el dataset de ningún caso -- no hay QueryEngine, no
 * hay veredicto formal en esta etapa. Ver docs/superpowers/specs/
 * 2026-10-13-email-security-design.md.
 */

const EMAIL = { emails: [], selectedId: null };

async function openEmailSecurity() {
  await runEmailFilter();
}

function renderEmailList() {
  const list = q("#email-list");
  list.replaceChildren();
  if (!EMAIL.emails.length) {
    list.append(node("p", "email-empty", i18nT("mail.empty")));
    return;
  }
  for (const e of EMAIL.emails) {
    const row = node("button", "email-row", null);
    row.dataset.emailId = e.id;
    // Marca la fila del correo abierto en el detalle (2026-11-12):
    // data-selected por presencia, mismo criterio que aria-current.
    row.toggleAttribute("data-selected", e.id === EMAIL.selectedId);
    row.append(node("span", "email-row-subject", e.subject));
    row.append(node("span", "email-row-meta", `${e.from} → ${e.to}`));
    list.append(row);
  }
}

function renderEmailDetail() {
  const box = q("#email-detail");
  box.replaceChildren();
  const email = EMAIL.emails.find((e) => e.id === EMAIL.selectedId);
  if (!email) {
    box.append(node("p", "email-empty", i18nT("mail.empty.select")));
    return;
  }
  box.append(node("h4", null, email.subject));
  box.append(node("p", "email-detail-meta", `${i18nT("mail.de")}: ${email.from}`));
  box.append(node("p", "email-detail-meta", `${i18nT("mail.to")}: ${email.to}`));
  box.append(node("p", "email-detail-meta", email.date));
  box.append(node("pre", "email-detail-body", email.body));

  if (email.url || email.attachment) {
    const indicators = node("div", "email-indicators");
    indicators.append(node("p", "email-indicators-head", i18nT("mail.attach")));
    if (email.url) indicators.append(node("p", "email-indicator", `URL: ${email.url}`));
    if (email.attachment) {
      indicators.append(node("p", "email-indicator", `Adjunto: ${email.attachment}`));
    }
    box.append(indicators);
  }

  const del = node("button", "small ghost email-delete", i18nT("mail.delete"));
  box.append(del);
}

async function runEmailFilter() {
  const sender = q("#email-filter-sender").value.trim();
  const recipient = q("#email-filter-recipient").value.trim();
  const r = await api("/api/email/inbox", { sender, recipient });
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("mail.load.fail"), true);
    return;
  }
  EMAIL.emails = r.emails;
  if (!EMAIL.emails.some((e) => e.id === EMAIL.selectedId)) {
    EMAIL.selectedId = null;
  }
  renderEmailList();
  renderEmailDetail();
}

function openEmailDetail(id) {
  EMAIL.selectedId = id;
  renderEmailList(); // re-pinta la marca data-selected de la fila
  renderEmailDetail();
}

async function deleteCurrentEmail() {
  if (!EMAIL.selectedId) return;
  // Mismo componente hudConfirm que Create Ticket (migración 2026-11-12):
  // antes era window.confirm nativo (la cajita gris del navegador). La
  // copia conserva el dato clave del mensaje viejo: se puede deshacer con
  // "Restaurar bandeja".
  const email = EMAIL.emails.find((e) => e.id === EMAIL.selectedId);
  const ok = await hudConfirm({
    eyebrow: i18nT("hud.confirm.default"),
    title: i18nT("mail.delete.title"),
    subtitle: email ? email.subject : "",
    message: i18nT("mail.delete.msg"),
    rows: email ? [[i18nT("mail.de"), email.from], [i18nT("mail.to"), email.to]] : [],
    confirmLabel: i18nT("mail.delete"),
    cancelLabel: i18nT("hud.confirm.cancel"),
  });
  if (!ok) return;
  const r = await api("/api/email/delete", { id: EMAIL.selectedId });
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("mail.delete.fail"), true);
    return;
  }
  EMAIL.selectedId = null;
  await runEmailFilter();
}

async function restoreEmailInbox() {
  const r = await api("/api/email/restore", {});
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("mail.restore.fail"), true);
    return;
  }
  await runEmailFilter();
}

function wireEmailSecurity() {
  q("#email-filter-sender").addEventListener("input", runEmailFilter);
  q("#email-filter-recipient").addEventListener("input", runEmailFilter);
  q("#email-restore").addEventListener("click", restoreEmailInbox);
  q("#email-list").addEventListener("click", (ev) => {
    const row = ev.target.closest("[data-email-id]");
    if (!row) return;
    openEmailDetail(row.dataset.emailId);
  });
  q("#email-detail").addEventListener("click", (ev) => {
    if (ev.target.closest(".email-delete")) deleteCurrentEmail();
  });
}

/* ── Organización ACME: Comunicación Interna (sub-nav Email Security /
 * Newsletter) ───────────────────────────────────────────────────────
 * Contenedor con 2 sub-tabs (spec 2026-10-14-comms-newsletter-design.md).
 * Mismo esqueleto de sub-navegación ya usado 3 veces (org/bloques/
 * monitoring) -- ver ARCHITECTURE.md. */

function openComms() {
  const activeSub = document.querySelector(".comms-nav-item[aria-current]");
  const target = activeSub ? activeSub.dataset.comms : "email";
  if (target === "news") openNewsletter();
  else openEmailSecurity();
}

function wireComms() {
  q("#comms-nav").addEventListener("click", (ev) => {
    const item = ev.target.closest(".comms-nav-item");
    if (!item) return;
    const target = item.dataset.comms;

    for (const btn of document.querySelectorAll(".comms-nav-item")) {
      btn.toggleAttribute("aria-current", btn === item);
    }
    for (const sec of document.querySelectorAll(".comms-section")) {
      sec.hidden = sec.dataset.commsSection !== target;
    }
    if (target === "news") openNewsletter();
    if (target === "email") openEmailSecurity();
  });
}

/* ── Organización ACME: Newsletter (SPEC docs/superpowers/specs/
 * 2026-10-14-comms-newsletter-design.md) ──────────────────────────────
 * Boletín interno ambiental (eventos, mantenimientos, noticias de RRHH/
 * industria/pentesting). No toca el dataset de ningún caso -- no hay
 * QueryEngine, sin acción del analista sobre una noticia (solo-lectura,
 * sin estado persistido por sesión). */

const NEWS = { category: "" };

async function openNewsletter() {
  await runNewsletterFilter();
}

function renderNewsletterList(news) {
  const list = q("#news-list");
  list.replaceChildren();
  if (!news.length) {
    list.append(node("p", "news-empty", i18nT("news.empty")));
    return;
  }
  for (const n of news) {
    const card = node("div", "news-card", null);
    card.dataset.newsId = n.id;
    const head = node("button", "news-card-head", null);
    head.append(node("span", "news-card-cat", n.category));
    head.append(node("span", "news-card-title", n.title));
    head.append(node("span", "news-card-date", n.date));
    card.append(head);
    const body = node("div", "news-card-body", n.body);
    body.hidden = true;
    card.append(body);
    list.append(card);
  }
}

async function runNewsletterFilter() {
  const q2 = q("#news-search").value.trim();
  const r = await api("/api/newsletter/list", { category: NEWS.category, q: q2 });
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("news.load.fail"), true);
    return;
  }
  renderNewsletterList(r.news);
}

function wireNewsletter() {
  q("#news-search").addEventListener("input", runNewsletterFilter);
  q("#news-chips").addEventListener("click", (ev) => {
    const chip = ev.target.closest(".news-chip");
    if (!chip) return;
    for (const c of document.querySelectorAll(".news-chip")) {
      c.toggleAttribute("aria-current", c === chip);
    }
    NEWS.category = chip.dataset.newsCat;
    runNewsletterFilter();
  });
  q("#news-list").addEventListener("click", (ev) => {
    const head = ev.target.closest(".news-card-head");
    if (!head) return;
    head.nextElementSibling.hidden = !head.nextElementSibling.hidden;
  });
}

/* ── Entrevista técnica (SPEC §14bis.3, training/interview-bank.yaml) ───
 * Mismo flujo que `python interview.py`, mismo historial. Dos reglas del
 * ejercicio, que acá se vuelven interfaz:
 *
 *   1. Una sola pasada: al enviar, el <textarea> queda `readonly`. No se
 *      bloquean teclas mientras se escribe — en una entrevista hablada
 *      también te corregís a mitad de frase; lo que no hay es "volver y
 *      reescribir" después de responder.
 *   2. La respuesta modelo la entrega el servidor recién en
 *      /api/interview/answer. /next no la manda: verla antes convierte el
 *      ejercicio en lectura, y no puede filtrarse desde el DOM.
 *
 * El reloj es informativo (no corta): cortar a mitad de una idea enseña a
 * apurarse, no a ordenarse. Todo el texto entra por textContent. */

const IV = { runs: {}, rubric: null, aiConfigured: null };

function ivSection(mode) {
  return q(`.iv-section[data-iv-section="${mode}"]`);
}

/* Nivel de la entrevista: junior / advanced. Mismo patrón que
 * academiaMode() -- localStorage con default "junior" y validación de
 * los valores conocidos, porque un valor guardado a mano o heredado de
 * otra versión no puede mandarse al endpoint. Sólo cambia QUÉ
 * preguntas salen (training/interview-levels.yaml): la rúbrica y el
 * auto-chequeo no se enteran del nivel. */
const IV_LEVELS = ["junior", "advanced"];

function ivLevel() {
  let m = null;
  try { m = localStorage.getItem("soc-interview-level"); }
  catch (e) { m = null; }
  return IV_LEVELS.includes(m) ? m : "junior";
}

function ivSetLevel(v) {
  if (!IV_LEVELS.includes(v)) return ivLevel();
  try { localStorage.setItem("soc-interview-level", v); }
  catch (e) { /* navegación privada: queda en memoria, sin persistir */ }
  return v;
}

/* Párrafos de un bloque YAML `|`: los saltos simples son ajuste de línea
 * del archivo, no del texto (lo mismo que hace `wrap()` en el CLI). */
function ivParas(text, cls) {
  const box = node("div", cls || "iv-prose");
  for (const p of String(text || "").trim().split(/\n{2,}/)) {
    box.append(node("p", null, p.split("\n").map((l) => l.trim()).join(" ")));
  }
  return box;
}

function ivClock(sec) {
  const s = Math.max(0, Math.round(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function ivStopClock(run) {
  if (run && run.timer) clearInterval(run.timer);
  if (run) run.timer = null;
}

async function ivLoadRubric() {
  if (IV.rubric) return IV.rubric;
  const r = await api("/api/interview/rubric", {});
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("iv.toast.rubric"), true);
    return [];
  }
  IV.rubric = r.rubric;
  return IV.rubric;
}

/* La capa de IA es opcional y sólo se ofrece si algún provider está
 * configurado (/api/options/ai-status): ofrecer un comentario que no
 * puede llegar es una trampa. Se consulta una vez y se cachea — si la
 * respuesta falla, se queda sin checkbox (camino estático intacto). */
async function ivAiStatus() {
  if (IV.aiConfigured !== null) return IV.aiConfigured;
  try {
    const r = await api("/api/options/ai-status", {});
    const providers = (r && r.providers) || {};
    IV.aiConfigured = Object.values(providers)
      .some((p) => p && p.configured);
  } catch (_e) {
    IV.aiConfigured = false;
  }
  return IV.aiConfigured;
}

/* Panel de contexto del estado inicial (columna derecha de .iv-start).
 * Muestra datos reales: los criterios de la rúbrica con su peso y el
 * historial del propio alumno. Si no hay nada que mostrar, los paneles
 * se quedan ocultos — un hueco honesto antes que un relleno inventado.
 * Se llena una sola vez: la rúbrica es estable y el historial solo
 * cambia al responder, momento en que .iv-start ya está oculto. */
async function ivFillSide() {
  const panes = qq(".iv-side");
  if (!panes.length || IV.sideDone) return;
  const [rubric, hist] = await Promise.all([
    ivLoadRubric(), api("/api/interview/history", {})]);
  IV.sideDone = true;

  const rounds = hist.ok ? hist.rounds || [] : [];
  const answers = rounds.reduce((n, r) => n + (r.answers || []).length, 0);
  const last = rounds.length
    ? String(rounds[rounds.length - 1].started || "").slice(0, 10) : "";
  const haveHist = answers > 0;

  for (const pane of panes) {
    pane.replaceChildren();
    if (rubric.length) {
      pane.append(node("p", "iv-side-h", i18nT("iv.whateval")));
      const rows = node("div", "iv-side-rows");
      for (const c of rubric) {
        const row = node("div", "iv-side-row");
        row.append(node("span", "iv-side-w", `${c.weight}%`),
                   node("span", "iv-side-ask", c.asks));
        rows.append(row);
      }
      pane.append(rows);
    }
    if (haveHist) {
      // Los espacios alrededor de los plurales viven en el código, no
      // en el dict: el valor traducido va limpio (mismo criterio que
      // los text nodes de las fases anteriores).
      const stat = node("p", "iv-side-stat");
      stat.append(node("b", null, `${answers}`),
                  document.createTextNode(
                    " " + i18nT(answers === 1 ? "iv.stat.answers.one"
                                               : "iv.stat.answers.many")
                    + " "),
                  node("b", null, `${rounds.length}`),
                  document.createTextNode(
                    " " + i18nT(rounds.length === 1 ? "iv.stat.rounds.one"
                                                    : "iv.stat.rounds.many")));
      if (last) {
        stat.append(document.createTextNode(
          " · " + i18nT("iv.stat.last", { date: last })));
      }
      pane.append(node("p", "iv-side-h", i18nT("iv.side.history")), stat);
    }
    // Ni rúbrica ni historial: sin panel, en vez de un recuadro vacío.
    pane.hidden = !pane.children.length;
  }
}

async function ivBegin(mode) {
  const sec = ivSection(mode);
  const kind = sec.querySelector(".iv-kind").value;
  const level = sec.querySelector(".iv-level").value || ivLevel();
  const r = await api("/api/interview/next", { mode, kind, level });
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("iv.toast.next"), true);
    return;
  }
  ivStopClock(IV.runs[mode]);
  IV.runs[mode] = { mode, questions: r.questions, idx: 0, started: r.started,
                    timer: null };
  await ivAiStatus();
  sec.querySelector(".iv-start").hidden = true;
  sec.querySelector(".iv-run").hidden = false;
  ivRenderQuestion(mode);
}

function ivRenderQuestion(mode) {
  const run = IV.runs[mode];
  const qn = run.questions[run.idx];
  const box = ivSection(mode).querySelector(".iv-run");
  box.replaceChildren();

  const card = node("article", "iv-card");
  const head = node("header", "iv-card-head");
  head.append(node("span", "iv-qid", qn.id),
              node("span", "iv-tag", `${qn.kind} · ${qn.difficulty}`));
  if (run.questions.length > 1) {
    head.append(node("span", "iv-count",
                     i18nT("iv.count",
                           { a: run.idx + 1, b: run.questions.length })));
  }
  const clock = node("span", "iv-clock", `0:00 · ref ~${qn.time_hint}s`);
  head.append(clock);
  card.append(head, ivParas(qn.question, "iv-question"));

  card.append(node("p", "iv-rule", i18nT("iv.rule")));

  const ta = node("textarea", "iv-answer");
  ta.rows = 9;
  ta.spellcheck = false;
  ta.setAttribute("aria-label", i18nT("iv.aria.answer", { id: qn.id }));
  ta.placeholder = i18nT("iv.ph.answer");
  card.append(ta);

  const actions = node("div", "iv-actions");
  const send = node("button", "primary iv-send", i18nT("iv.btn.send"));
  send.disabled = true;
  actions.append(send, node("span", "iv-keyhint", i18nT("iv.keyhint")));
  // Opt-in de la capa de IA (spec 2026-12-08): sólo si hay provider
  // configurado. Por defecto apagado — el flujo estático no cambia.
  if (IV.aiConfigured) {
    const lab = node("label", "iv-ai");
    const cb = node("input", "iv-ai-check");
    cb.type = "checkbox";
    lab.append(cb, document.createTextNode(" " + i18nT("iv.ai.ask")));
    actions.append(lab);
  }
  card.append(actions);

  const model = node("div", "iv-model");
  model.hidden = true;
  card.append(model);
  box.append(card);

  ta.addEventListener("input", () => { send.disabled = !ta.value.trim(); });
  ta.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey) && !send.disabled) {
      ev.preventDefault();
      send.click();
    }
  });
  send.addEventListener("click", () => ivSend(mode, ta, send, model));

  run.t0 = Date.now();
  ivStopClock(run);
  run.timer = setInterval(() => {
    clock.textContent =
      `${ivClock((Date.now() - run.t0) / 1000)} · ref ~${qn.time_hint}s`;
  }, 1000);
  // Táctil: el foco abriría el teclado antes de poder leer la pregunta.
  if (!document.documentElement.classList.contains("is-touch")) ta.focus({ preventScroll: true });
  card.scrollIntoView({ block: "nearest" });
}

async function ivSend(mode, ta, send, model) {
  const run = IV.runs[mode];
  const qn = run.questions[run.idx];
  const answer = ta.value.trim();
  if (!answer) return;
  const seconds = Math.round((Date.now() - run.t0) / 1000);
  const wantAi = !!ivSection(mode).querySelector(".iv-ai-check:checked");

  ta.readOnly = true;
  send.disabled = true;
  ivStopClock(run);
  const r = await api("/api/interview/answer",
                      { id: qn.id, answer, seconds, started: run.started,
                        ai: wantAi, ai_pref: aiPref("interview") });
  if (!r.ok) {
    // No se guardó: devolverle el campo antes que perder lo escrito.
    ta.readOnly = false;
    send.disabled = false;
    window.SOCConsole.toast(r.error || i18nT("iv.toast.answer"), true);
    return;
  }
  ta.blur();
  ta.dataset.frozen = "1";
  send.hidden = true;
  send.nextElementSibling.hidden = true;
  // La respuesta quedó congelada: el checkbox ya no puede cambiar nada.
  const aiLab = ivSection(mode).querySelector(".iv-ai");
  if (aiLab) aiLab.hidden = true;
  ivRenderModel(mode, r, model);
}

function ivRenderModel(mode, r, model) {
  const run = IV.runs[mode];
  model.replaceChildren();
  model.hidden = false;

  const stats = node("p", "iv-stats",
    i18nT("iv.stats.answer",
          { s: r.seconds, ref: r.time_hint, w: r.words }));
  model.append(stats);
  if (r.chars < 40) {
    model.append(node("p", "iv-warn", i18nT("iv.warn.short", { n: r.chars })));
  }

  // Capa opcional de IA: el comentario del coach sobre CÓMO
  // comunicaste, antes de la respuesta modelo para comparar. Si la IA
  // falló (ok: False), el error ya viene genérico del servidor — el
  // detalle de proveedores nunca llega acá.
  if (r.ai_feedback) {
    if (r.ai_feedback.ok) {
      model.append(node("h4", "iv-h", i18nT("iv.ai.h")),
                   ivParas(r.ai_feedback.text, "iv-prose"));
    } else {
      model.append(node("p", "iv-note",
        r.ai_feedback.error || i18nT("iv.ai.off")));
    }
  }

  model.append(node("h4", "iv-h", i18nT("iv.h.points")));
  const ul = node("ul", "iv-points");
  for (const p of r.expected_points) ul.append(node("li", null, p));
  model.append(ul);

  model.append(node("h4", "iv-h", i18nT("iv.h.strong")),
               ivParas(r.strong_answer, "iv-prose iv-strong"));
  model.append(node("h4", "iv-h", i18nT("iv.h.tell")),
               ivParas(r.tell, "iv-prose"));

  model.append(node("h4", "iv-h", i18nT("iv.h.selfcheck")));
  model.append(node("p", "iv-note", i18nT("iv.note.selfcheck")));

  const marks = {};
  const checks = node("div", "iv-checks");
  const last = run.idx + 1 >= run.questions.length;
  const next = node("button", "primary iv-next",
    last ? (run.questions.length > 1 ? i18nT("iv.btn.finish")
                                     : i18nT("iv.btn.summary"))
         : i18nT("iv.btn.next"));
  next.disabled = true;

  for (const crit of r.rubric) {
    const row = node("div", "iv-check");
    row.append(node("span", "iv-check-q", crit.asks));
    const yes = node("button", "small iv-yn", i18nT("iv.yes"));
    const no = node("button", "small iv-yn", i18nT("iv.no"));
    yes.dataset.v = "yes";
    no.dataset.v = "no";
    for (const b of [yes, no]) {
      b.setAttribute("aria-pressed", "false");
      b.addEventListener("click", () => {
        marks[crit.id] = b === yes;
        yes.setAttribute("aria-pressed", String(b === yes));
        no.setAttribute("aria-pressed", String(b === no));
        next.disabled = Object.keys(marks).length < r.rubric.length;
      });
    }
    const grp = node("span", "iv-yn-group");
    grp.setAttribute("role", "group");
    grp.setAttribute("aria-label", crit.asks);
    grp.append(yes, no);
    row.append(grp);
    checks.append(row);
  }
  model.append(checks);

  const actions = node("div", "iv-actions");
  actions.append(next);
  model.append(actions);

  next.addEventListener("click", async () => {
    next.disabled = true;
    const sc = await api("/api/interview/self-check",
                         { id: r.id, marks, started: run.started });
    if (!sc.ok) {
      next.disabled = false;
      window.SOCConsole.toast(sc.error || i18nT("iv.toast.selfcheck"), true);
      return;
    }
    for (const b of checks.querySelectorAll("button")) b.disabled = true;
    if (last) {
      await ivSummary(mode);
    } else {
      run.idx += 1;
      ivRenderQuestion(mode);
    }
  });
}

async function ivSummary(mode) {
  const run = IV.runs[mode];
  const r = await api("/api/interview/round-summary", { started: run.started });
  const box = ivSection(mode).querySelector(".iv-run");
  if (!r.ok) {
    window.SOCConsole.toast(r.error || i18nT("iv.toast.summary"), true);
    return;
  }
  box.replaceChildren();
  const card = node("article", "iv-card iv-summary");
  card.append(node("h3", "iv-sum-title",
    i18nT(r.count > 1 ? "iv.sum.round" : "iv.sum.single") + " — "
    + r.count + " "
    + i18nT(r.count === 1 ? "iv.sum.count.one" : "iv.sum.count.many")));

  card.append(node("h4", "iv-h", i18nT("iv.h.tally")));
  const tbl = node("div", "iv-tally");
  for (const row of r.rows) {
    const line = node("div", "iv-tally-row");
    if (row.rate < 60) line.dataset.weak = "1";
    line.append(node("span", "iv-tally-rate", `${row.rate}%`),
                node("span", "iv-tally-q", row.asks));
    tbl.append(line);
  }
  card.append(tbl);

  if (r.weak.length) {
    card.append(node("h4", "iv-h", i18nT("iv.h.weak")));
    for (const w of r.weak) {
      const item = node("div", "iv-weak");
      item.append(node("p", "iv-weak-q", w.asks), ivParas(w.good, "iv-prose"));
      card.append(item);
    }
  } else {
    card.append(node("p", "iv-note", i18nT("iv.note.noweak")));
  }

  card.append(node("p", "iv-stats",
    i18nT("iv.stats.total",
          { t: r.total_seconds, avg: r.avg_seconds })));

  const actions = node("div", "iv-actions");
  const again = node("button", "primary",
                     mode === "full" ? i18nT("iv.btn.again.full")
                                     : i18nT("iv.btn.again.single"));
  const review = node("button", "ghost", i18nT("iv.btn.reviewall"));
  again.addEventListener("click", () => ivBegin(mode));
  review.addEventListener("click", () => ivTab("review"));
  actions.append(again, review);
  card.append(actions);
  box.append(card);
  card.scrollIntoView({ block: "nearest" });
}

async function ivRenderReview() {
  const [h, rubric] = await Promise.all([
    api("/api/interview/history", {}), ivLoadRubric()]);
  const box = q("#iv-review");
  box.replaceChildren();
  if (!h.ok) {
    window.SOCConsole.toast(h.error || i18nT("iv.toast.history"), true);
    return;
  }
  if (!h.rounds.length) {
    box.append(node("p", "iv-empty", i18nT("iv.empty.review")));
    return;
  }
  const short = Object.fromEntries(rubric.map((c) => [c.id, c.asks]));

  // Progresión: ¿las respuestas se van ordenando? Solo con 2+ rondas.
  if (h.progression.length >= 2) {
    box.append(node("h4", "iv-h", i18nT("iv.h.progression")));
    const prog = node("div", "iv-tally");
    for (const p of h.progression) {
      const line = node("div", "iv-tally-row");
      line.append(node("span", "iv-tally-date", p.started.slice(0, 10)),
                  node("span", "iv-tally-rate", `${p.rate}%`),
                  node("span", "iv-tally-q",
                       i18nT("iv.prog.line", { s: p.avg_seconds })));
      prog.append(line);
    }
    box.append(prog);
  }

  // Lo más reciente arriba: es lo que se viene a mirar.
  for (const rd of h.rounds.slice().reverse()) {
    const sec = node("section", "iv-round");
    sec.append(node("h4", "iv-h",
      i18nT("iv.round.head", { date: rd.started.slice(0, 10) })
      + " · " + rd.answers.length + " "
      + i18nT(rd.answers.length === 1 ? "iv.sum.count.one"
                                      : "iv.sum.count.many")));
    for (const a of rd.answers) {
      const item = node("div", "iv-past");
      const head = node("div", "iv-past-head");
      head.append(node("span", "iv-qid", a.id),
                  node("span", "iv-past-q",
                       String(a.question).trim().split("\n")[0]),
                  node("span", "iv-past-meta",
                       i18nT("iv.past.meta", { s: a.seconds, w: a.words })));
      item.append(head, node("p", "iv-past-answer", a.answer));
      const sc = a.self_check || {};
      if (Object.keys(sc).length) {
        const marks = node("div", "iv-past-marks");
        for (const [k, v] of Object.entries(sc)) {
          const m = node("span", "iv-mark", (v ? "✓ " : "✗ ") + (short[k] || k));
          m.dataset.v = v ? "yes" : "no";
          marks.append(m);
        }
        item.append(marks);
      }
      // Repaso con respuesta modelo (auditoría 2026-12-08, #6): el
      // modelo se veía una sola vez, al responder; sin compararlo,
      // repasar tus respuestas es releer tu propia redacción.
      const mdl = node("div", "iv-past-model");
      mdl.append(node("h4", "iv-h", i18nT("iv.h.model")));
      const pts = node("ul", "iv-points");
      for (const p of a.expected_points || []) pts.append(node("li", null, p));
      mdl.append(pts, ivParas(a.strong_answer || "", "iv-prose iv-strong"));
      item.append(mdl);
      sec.append(item);
    }
    box.append(sec);
  }
}

async function ivRenderRubric() {
  const rubric = await ivLoadRubric();
  const box = q("#iv-rubric");
  box.replaceChildren();
  for (const c of rubric) {
    const card = node("article", "iv-crit");
    const head = node("header", "iv-crit-head");
    head.append(node("span", "iv-crit-w", `${c.weight}%`),
                node("span", "iv-crit-q", c.asks));
    const good = node("div", "iv-crit-col");
    good.dataset.v = "good";
    good.append(node("span", "iv-crit-label", i18nT("iv.crit.good")),
                ivParas(c.good));
    const bad = node("div", "iv-crit-col");
    bad.dataset.v = "bad";
    bad.append(node("span", "iv-crit-label", i18nT("iv.crit.bad")),
               ivParas(c.bad));
    const cols = node("div", "iv-crit-cols");
    cols.append(good, bad);
    card.append(head, cols);
    box.append(card);
  }
}

function ivTab(target) {
  for (const btn of qq(".iv-nav-item")) {
    btn.toggleAttribute("aria-current", btn.dataset.iv === target);
  }
  for (const sec of qq(".iv-section")) {
    sec.hidden = sec.dataset.ivSection !== target;
  }
  if (target === "review") ivRenderReview();
  if (target === "rubric") ivRenderRubric();
}

async function openInterview() {
  // Por presencia del atributo, nunca ="true" (trampa #20).
  const active = q(".iv-nav-item[aria-current]");
  const target = active ? active.dataset.iv : "single";
  if (target === "review") await ivRenderReview();
  if (target === "rubric") await ivRenderRubric();
  // Panel de contexto: sin await, que el historial no demore la pantalla.
  ivFillSide();
}

function wireInterview() {
  q("#iv-nav").addEventListener("click", (ev) => {
    const item = ev.target.closest(".iv-nav-item");
    if (item) ivTab(item.dataset.iv);
  });
  for (const mode of ["single", "full"]) {
    const sec = ivSection(mode);
    sec.querySelector(".iv-begin")
      .addEventListener("click", () => ivBegin(mode));
    // La fuente de verdad del nivel es localStorage (mismo criterio que
    // el radio de Academia): el HTML sale en junior por si no hay JS,
    // y acá se pone lo último que se eligió.
    const sel = sec.querySelector(".iv-level");
    sel.value = ivLevel();
    sel.addEventListener("change", () => ivSetLevel(sel.value));
  }
}

/* ── Arranque ────────────────────────────────────────────────────────── */

async function bootShell() {
  loadPrefs();

  try {
    const theme = localStorage.getItem("soc-theme");
    if (theme) document.documentElement.dataset.theme = theme;
    window.SOCConsole.applySkin(localStorage.getItem("soc-skin") || "hud");
  } catch (e) {
    window.SOCConsole.applySkin("hud");
  }

  // `wireReference` va PRIMERO porque su listener de teclado es de captura y
  // tiene que poder cortarle el Esc al del menú. `wireTeacherChat` es el
  // mismo motivo: su propio Esc de captura tiene que poder cortarle el
  // evento al del menú. `wireAcademia` comparte el motivo: su Esc de
  // captura (jerárquico, detalle → lista → cerrar) tiene que poder
  // cortarle el evento al del menú también.
  wireReference();
  wireTeacherChat();
  wireAcademia();
  wireSplash();
  wireMenu();
  wireTraining();
  wireOrg();
  wireLogMgmt();
  wireThreatIntel();
  wireAICredentials();
  wireProgressTransfer();
  wireEmailSecurity();
  wireComms();
  wireNewsletter();
  wireMonitoring();
  wireCaseManagement();
  wireHudConfirm();
  wireUpdating();
  wireInterview();

  // El splash es la pantalla inicial; el resto se oculta vía [hidden] en el
  // HTML, así que no hay un parpadeo de la consola antes del primer paint.
  document.body.dataset.screen = "splash";

  // F8: al salir se captura la ubicación (el scroll solo está a mano en
  // este momento), y con la guardada se restaura encima del splash. Sin
  // estado, restoreNav no toca nada y el splash de arriba queda como está.
  window.addEventListener("pagehide", saveNav);

  // Onboarding (spec §5/§13.1): la PRIMERA vez que se abre la consola,
  // las 3 pantallas van antes del splash y antes de restaurar la
  // ubicación guardada — el alumno nuevo empieza por acá.
  // El mensaje de un import va ANTES del onboarding: este se espera con
  // `await` y, si el overlay está abierto, lo de abajo no corre.
  showImportMessage();
  await runOnboarding();

  restoreNav();
  updateStart();

  // Intro animada del splash: sólo corre si la restauración dejó el
  // splash a la vista (primera visita o fallback); con ubicación
  // guardada el splash ni se pinta y esto no arranca.
  runSplashBoot();
}

/* ¿Hay trabajo a medias que salir de la pantalla tiraría? Lo consulta SOLO
 * mobile.js, en el camino de Atrás de Android (en escritorio Esc con el foco
 * en una respuesta no hace nada y no se pregunta nada):
 *   "exam"      — examen en fase de preguntas con al menos una respuesta
 *                 (`openExam` arma `answers: {}` de nuevo: no hay "volver");
 *   "interview" — respuesta de entrevista escrita y todavía sin enviar
 *                 (enviada queda de solo lectura: ya está guardada).
 * Devuelve null si no hay nada que perder. */
function workInProgress() {
  const screen = document.body.dataset.screen;
  if (screen === "exam") {
    const st = SH.exam;
    if (st && st.phase === "tomando" && st.answers
        && Object.values(st.answers).some((v) => v !== undefined && v !== "")) {
      return "exam";
    }
    return null;
  }
  if (screen === "interview") {
    for (const ta of qq(".iv-answer")) {
      if (!ta.closest("[hidden]") && !ta.readOnly && ta.value.trim()) return "interview";
    }
  }
  return null;
}

/* mobile.js (capa táctil) necesita el mismo diálogo para confirmar antes de
 * que Atrás de Android tire un texto sin guardar, y saber si hay un examen o
 * una respuesta de entrevista a medias. `closeStep` / `stepWork` son del botón
 * táctil «◂ Camino» de Entrenamiento (volver a la lista; hay texto tecleado). */
window.SOCShell = { hudConfirm, workInProgress, closeStep, stepWork };

bootShell();

})();
