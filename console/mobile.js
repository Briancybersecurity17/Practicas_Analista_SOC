/* Capa móvil base de la consola (plan version-movil, Task 7).

   Se carga en <head>, SIN defer, para poner `html.is-touch` antes del primer
   pintado. Por eso a nivel de script solo toca <html>; todo lo demás espera a
   DOMContentLoaded (document.body todavía no existe).

   Qué hace, y solo si el dispositivo es táctil:
   - clase `is-touch` (pointer: coarse, o ?touch=1 para probar en el escritorio)
     y `is-portrait`; con `needs-landscape` (vertical en una pantalla que pide
     ancho) se muestra el aviso "Girá el celular";
   - Atrás de Android = Esc: una entrada `{soc: "guard", n}` en history por cada
     nivel abierto (menú 1, pantalla 2, +1 con una capa), cada una empujada en
     el toque que abrió ese nivel; `popstate` despacha un keydown Escape
     sintético y reusa el Esc jerárquico que ya existe;
   - antes de tirar texto sin guardar (#report, #rule, #verdict-reason), un
     examen a medias o una respuesta de entrevista sin enviar, pide hud-confirm;
   - modo escritura (Tasks 8-12): clase `is-writing` mientras el foco está en un
     campo de texto largo y variable `--vvh` = alto visible sobre el teclado
     virtual (mobile.css oculta lo que sobra y deja el botón de acción a mano);
   - Referencias: deslizar el dedo rota el carrusel (reusa sus flechas; el click
     tras un deslizamiento no confirma la tarjeta);
   - Entrenamiento: «◂ Camino» vuelve de un paso abierto a la lista del camino;
   - Organización: botones del inventario del edificio 3D (cajón «Inventario»,
     «↩ Vista general», «◂ Edificio» de la ficha); Atrás cierra el cajón primero;
   - registra el service worker (escritorio no registra nada; si un `?touch=1`
     de prueba dejó uno en este origen, lo desregistra).
   En escritorio con mouse el script no cambia nada visible: ni clases ni
   listeners.

   Único global: window.SOCMobile. El resto vive en esta IIFE (trampa #2). */
(() => {
  "use strict";

  /* i18n (spec 2026-12-21): el alias i18nT de shell.js vive en SU IIFE y
     este archivo se carga antes; acá va otro con el mismo contrato (motor
     con fallback a la clave). No colisiona: los dos están cerrados. */
  const i18nT = (key, params) =>
    window.SOCi18n ? window.SOCi18n.t(key, params) : key;

  const isTouch =
    (window.matchMedia && matchMedia("(pointer: coarse)").matches) ||
    /[?&]touch=1(?:&|$)/.test(location.search);

  const de = document.documentElement;
  if (isTouch) de.classList.add("is-touch");

  /* ── Auditoría de layout (herramienta de verificación, no de usuario) ──
     Devuelve los problemas del layout ACTUAL: overflow horizontal del
     documento, controles visibles fuera del viewport y controles visibles de
     menos de 44px de alto (salvo un <a> dentro de un párrafo/ítem). Una casilla
     o un radio se mide por su <label> envolvente: ese es el objetivo táctil. */
  function auditLayout() {
    const vw = innerWidth, vh = innerHeight, out = [];
    const root = document.documentElement;
    if (root.scrollWidth > vw + 1) out.push(`overflow-x ${root.scrollWidth}>${vw}`);
    for (const el of document.querySelectorAll("button, a[href], input, select, textarea, [role=button]")) {
      if (!el.offsetParent || el.closest("[hidden]")) continue;
      if (el.tagName === "A" && el.closest("p, li")) continue;
      if (getComputedStyle(el).pointerEvents === "none") continue;  // no recibe toques
      let hit = el;
      if (/^(checkbox|radio)$/.test(el.type)) {
        // La etiqueta asociada (for=/envolvente) es el objetivo; si agrupa más
        // de una casilla/radio, ninguna se acierta por la etiqueta: se mide el input.
        const lab = (el.labels && el.labels[0]) || el.closest("label");
        if (lab && lab.querySelectorAll('input[type="checkbox"], input[type="radio"]').length <= 1) hit = lab;
      }
      const r = hit.getBoundingClientRect(), tag = el.id || el.className || el.textContent.trim().slice(0, 24);
      // Una opción de lista/carrusel muestra un subconjunto a propósito (las
      // vecinas se asoman por los lados): solo se le pide el tamaño.
      const subset = el.getAttribute("role") === "option";
      if (!subset && (r.right > vw + 1 || r.left < -1)) out.push(`fuera: ${tag}`);
      if (r.height < 44 && el.type !== "hidden") out.push(`chico ${Math.round(r.height)}px: ${tag}`);
      const bad = subset ? null : unreachable(el, vh);
      if (bad) out.push(`${bad}: ${tag}`);
    }
    return out;
  }

  /* ¿Se puede llegar al control con el dedo? Camina por los contenedores que
     lo encierran (siguiendo el bloque contenedor: un absolute no lo recorta el
     overflow de un ancestro estático). Un contenedor que scrollea lo trae a la
     vista; uno con overflow:hidden/clip lo recorta para siempre ("recortado"). Al
     final, un control fuera del alto del viewport que ningún contenedor ni el
     documento pueden scrollear ("fuera-y": capas fijas o absolutas que se salen
     por arriba o por abajo). Devuelve null si es alcanzable. */
  const VISIBLE_MIN = 0.75;
  const CLIP_TOL = 4;  // px: un corrimiento decorativo (selección del menú, glow) no es un recorte
  function unreachable(el, vh) {
    const r0 = el.getBoundingClientRect();
    let top = r0.top, bottom = r0.bottom, left = r0.left, right = r0.right;
    let node = el, fixed = false;
    for (;;) {
      const cs = getComputedStyle(node);
      if (cs.position === "fixed") { fixed = true; break; }
      let p = node.parentElement;
      const isRoot = (n) => !n || n.tagName === "BODY" || n.tagName === "HTML";
      if (cs.position === "absolute") {
        while (!isRoot(p) && getComputedStyle(p).position === "static" && getComputedStyle(p).transform === "none") p = p.parentElement;
      }
      if (isRoot(p)) break;
      const pc = getComputedStyle(p);
      const pr = p.getBoundingClientRect();
      const clipY = pc.overflowY !== "visible", clipX = pc.overflowX !== "visible";
      if (clipY || clipX) {
        const scrollY = /^(auto|scroll)$/.test(pc.overflowY) && p.scrollHeight > p.clientHeight + 1;
        const scrollX = /^(auto|scroll)$/.test(pc.overflowX) && p.scrollWidth > p.clientWidth + 1;
        const outY = top < pr.top - CLIP_TOL || bottom > pr.bottom + CLIP_TOL;
        const outX = left < pr.left - CLIP_TOL || right > pr.right + CLIP_TOL;
        // Recortado = se pierde más de un cuarto del control (lo que asoma de un
        // vecino de carrusel o un borde a medio pixel no cuenta).
        const seen = (a0, a1, b0, b1) => Math.max(0, Math.min(a1, b1) - Math.max(a0, b0)) / ((a1 - a0) || 1);
        if (clipY && outY && !scrollY && seen(top, bottom, pr.top, pr.bottom) < VISIBLE_MIN) return "recortado";
        if (clipX && outX && !scrollX && seen(left, right, pr.left, pr.right) < VISIBLE_MIN) return "recortado";
        // Scrolleable: al scrollear queda dentro de su caja (si es más alto que
        // la caja, se ve el tramo que cabe); se sigue con esa posición.
        if (clipY && outY) {
          const h = bottom - top;
          top = Math.max(pr.top, Math.min(top, pr.bottom - h));
          bottom = Math.min(top + h, pr.bottom);
        }
        if (clipX && outX) {
          const w = right - left;
          left = Math.max(pr.left, Math.min(left, pr.right - w));
          right = Math.min(left + w, pr.right);
        }
      }
      node = p;
    }
    if (top >= -1 && bottom <= vh + 1) return null;
    if (!fixed && document.documentElement.scrollHeight > vh + 1) return null;  // lo trae el scroll del documento
    return "fuera-y";
  }

  window.SOCMobile = { isTouch, auditLayout };

  /* Un `?touch=1` anterior en este origen dejó un service worker instalado
     (la prueba en la PC): en escritorio no debe quedar ninguno, o con el
     server apagado se vería offline.html. Sin registros no hace nada, y nunca
     puede lanzar. */
  if (!isTouch) {
    try {
      if (navigator.serviceWorker && navigator.serviceWorker.getRegistrations) {
        navigator.serviceWorker.getRegistrations()
          .then((regs) => regs.forEach((r) => { try { r.unregister(); } catch (e) { /* nada */ } }))
          .catch(() => { /* nada que limpiar */ });
      }
    } catch (e) { /* escritorio: nunca puede fallar por esto */ }
  }

  if (!isTouch) return;

  /* ── Vertical: cada pantalla decide si se usa o pide girar ────────────
     `is-portrait` = el celular está de pie. `needs-landscape` = de pie Y la
     pantalla/estado actual necesita ancho: solo entonces mobile.css muestra el
     aviso «Girá el celular». Lista blanca: una pantalla nueva pide girar hasta
     que alguien la revise en vertical. */
  const PORTRAIT_SCREENS = ["splash", "menu", "options", "exam", "interview", "training"];
  // Capas que tapan la pantalla de abajo: con una abierta vale vertical aunque
  // la pantalla de abajo no (incluye hud-confirm, que sale sobre cualquiera).
  const PORTRAIT_LAYERS = "#teacher-overlay, #onboarding-overlay, #ref-overlay, #academia-overlay, #hud-confirm-overlay, #novedades-overlay, #updating-overlay";
  const portrait = matchMedia("(orientation: portrait)");
  // <body> todavía no existe (este script va en <head>): el observer arranca con la página.
  document.addEventListener("DOMContentLoaded", watchLandscape);

  function portraitOk() {
    const body = document.body;
    if (!body) return true;  // el script corre en <head>: todavía no hay nada que decidir
    for (const el of document.querySelectorAll(PORTRAIT_LAYERS)) if (!el.hidden) return true;
    const s = body.dataset.screen || "splash";
    if (!PORTRAIT_SCREENS.includes(s)) return false;
    // Entrenamiento: la lista del camino sí; con un paso abierto (#tr-empty
    // oculto) se despliega al lado del mapa y pide ancho.
    if (s === "training") { const e = document.querySelector("#tr-empty"); return !!e && !e.hidden; }
    return true;
  }
  const syncLandscape = () =>
    de.classList.toggle("needs-landscape", portrait.matches && !portraitOk());

  const syncPortrait = () => {
    de.classList.toggle("is-portrait", portrait.matches);
    syncLandscape();
  };
  syncPortrait();
  if (portrait.addEventListener) portrait.addEventListener("change", syncPortrait);
  else if (portrait.addListener) portrait.addListener(syncPortrait);

  /* Observer propio (no el de la guarda de Atrás, que reconcilia con
     setTimeout): corre como microtarea, antes del próximo pintado, y así al
     cambiar de pantalla en vertical no se ve un cuadro de la pantalla nueva
     antes de que aparezca el aviso. */
  function watchLandscape() {
    new MutationObserver(syncLandscape).observe(document.body, {
      attributes: true, subtree: true, attributeFilter: ["hidden", "data-screen"],
    });
    syncLandscape();
  }

  /* ── Service worker: solo en táctil. Nunca se recarga la página en
     controllerchange: dispara en cada actualización del SW y borraría un
     informe a medio escribir. ──────────────────────────────────────────── */
  if (isTouch && "serviceWorker" in navigator) {
    addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => { /* sin SW la app anda igual */ });
    });
  }

  /* ── Modo escritura: teclado virtual ──────────────────────────────────
     Con el teclado abierto en horizontal quedan ~150px de alto: no hay lugar
     para resultados ni paneles. Mientras el foco está en uno de estos campos,
     <html> lleva `is-writing` y mobile.css deja solo el campo y su botón de
     acción (Ejecutar / Guardar / Enviar) arriba del teclado. `--vvh` es el
     alto que el teclado deja libre (visualViewport; innerHeight si no hay). */
  const WRITING = ["#query", "#tr-query", "#rule", "#tr-rule-text", "#report", "#teacher-input",
                   ".iv-answer", ".exam-input", "#mon-case-detail textarea",
                   "#verdict-reason", "#d-cost",
                   "#tr-d-cost", "#tr-dec-why",
                   "#mx-term-in", "#mx-answer", "#mx-dec-why", "#mx-rule-text",
                   "#ti-input", "input.lm-filter-value", "#email-filter-sender",
                   "#email-filter-recipient", "#news-search",
                   "#ob-name", "#ob-fear", "#ob-goal"];
  const isWriting = (el) => !!(el && el.matches && WRITING.some((s) => el.matches(s)));
  const vv = window.visualViewport;
  let hold = null;  // botón tocado al salir de un campo: el modo sigue hasta su click

  /* Atrás del sistema con el teclado abierto solo cierra el IME: no hay
     popstate y el campo conserva el foco, con el modo escritura pegado. Se
     detecta por TRANSICIÓN: si el alto visible crece más de KBD_CLOSED_PX
     sobre el mínimo visto desde que se entró al modo, el teclado se cerró y se
     desenfoca el campo. Con teclado físico el alto nunca baja (ni crece): ahí
     el modo sigue. */
  const KBD_CLOSED_PX = 100;
  let minVvh = Infinity;  // alto visible mínimo desde que se entró al modo

  function syncVvh() {
    if (hold) return;  // el botón no puede moverse bajo el dedo antes de su click
    const h = Math.floor(vv ? vv.height : innerHeight);
    de.style.setProperty("--vvh", h + "px");
    if (!de.classList.contains("is-writing")) return;
    minVvh = Math.min(minVvh, h);
    if (h - minVvh > KBD_CLOSED_PX && isWriting(document.activeElement)) document.activeElement.blur();
  }
  syncVvh();
  if (vv) vv.addEventListener("resize", syncVvh);
  addEventListener("resize", syncVvh);

  function leaveWriting() {
    if (hold) { hold.off(); hold = null; }
    de.classList.remove("is-writing");
    minVvh = Infinity;
    syncVvh();
  }

  /* Tocar Ejecutar/Guardar/Enviar desenfoca el campo ANTES del click. Si el
     layout volviera ahí, el botón se movería y el click se perdería: el modo
     espera al click del botón (o a que pierda el foco, o 1.5 s por si nunca
     llega) y recién entonces restaura. El listener va en el propio botón, así
     corre después del handler que ya tiene y antes de que cambie el layout. */
  function holdFor(btn) {
    if (hold) hold.off();
    const end = () => setTimeout(() => {
      if (hold && hold.btn === btn && !isWriting(document.activeElement)) leaveWriting();
    }, 0);
    const timer = setTimeout(end, 1500);
    const off = () => {
      clearTimeout(timer);
      btn.removeEventListener("click", end);
      btn.removeEventListener("blur", end);
    };
    btn.addEventListener("click", end);
    btn.addEventListener("blur", end);
    hold = { btn, off };
  }

  document.addEventListener("focusin", (ev) => {
    if (!isWriting(ev.target)) return;
    if (hold) { hold.off(); hold = null; }
    syncVvh();
    if (!de.classList.contains("is-writing")) minVvh = Math.floor(vv ? vv.height : innerHeight);
    de.classList.add("is-writing");
  }, true);

  document.addEventListener("focusout", (ev) => {
    if (!isWriting(ev.target)) return;
    const next = ev.relatedTarget;
    if (isWriting(next)) return;  // de un campo de escritura a otro
    if (next && next.closest && next.closest("button, [role=button]")) { holdFor(next.closest("button, [role=button]")); return; }
    // Sin destino claro (toque en vacío, Atrás, ventana que pierde el foco): se
    // mira dónde quedó el foco recién cuando el navegador terminó de moverlo.
    setTimeout(() => { if (!isWriting(document.activeElement)) leaveWriting(); }, 0);
  }, true);

  // Un campo que se oculta con el foco puesto (cambio de pantalla) no dispara
  // focusout en todos los navegadores: el observer de abajo lo reconcilia.
  function reconcileWriting() {
    if (!de.classList.contains("is-writing") || hold) return;
    const a = document.activeElement;
    if (!isWriting(a) || !a.getClientRects().length) leaveWriting();
  }

  /* ── Carrusel de Referencias: deslizar el dedo ────────────────────────
     Delegado sobre `document` (el carrusel se reconstruye cada vez que se abre
     Referencias). Un deslizamiento mayormente horizontal de ≥ SWIPE_MIN px
     toca la flecha ‹ / › DEL MISMO carrusel (la lógica de rotar y el
     wrap-around siguen siendo los de shell.js): dedo a la izquierda = siguiente.
     Un gesto mayormente vertical no se toca (mobile.css deja `touch-action:
     pan-y`: el navegador lo usa para scrollear la hoja). El click que el
     navegador dispara al soltar el dedo sobre una tarjeta confirmaría esa
     tarjeta (en un carrusel un click selecciona Y entra): se lo come la fase de
     captura, solo tras un deslizamiento. Un toque corto sigue confirmando. */
  const SWIPE_MIN = 40;
  let swipe = null;       // {x, y, car} del dedo apoyado en un carrusel
  let swallowClick = false, swallowTimer = 0;
  document.addEventListener("pointerdown", (ev) => {
    swallowClick = false;
    const car = ev.isPrimary && ev.target.closest && ev.target.closest(".ref-carousel");
    // Un toque sobre una flecha es un toque a la flecha, no un deslizamiento.
    swipe = car && !ev.target.closest(".ref-carousel-arrow") ? { x: ev.clientX, y: ev.clientY, car } : null;
  }, true);
  document.addEventListener("pointerup", (ev) => {
    const s = swipe;
    swipe = null;
    if (!s) return;
    const dx = ev.clientX - s.x, dy = ev.clientY - s.y;
    if (Math.abs(dx) < SWIPE_MIN || Math.abs(dx) <= Math.abs(dy)) return;
    const arrow = s.car.querySelector(dx < 0 ? ".ref-carousel-arrow-next" : ".ref-carousel-arrow-prev");
    if (arrow) arrow.click();
    swallowClick = true;
    clearTimeout(swallowTimer);   // el de un deslizamiento anterior no apaga este flag antes de tiempo
    swallowTimer = setTimeout(() => { swallowClick = false; }, 400);  // por si no llegó ningún click
  }, true);
  document.addEventListener("pointercancel", () => { swipe = null; }, true);
  document.addEventListener("click", (ev) => {
    if (!swallowClick || !ev.isTrusted || !ev.target.closest || !ev.target.closest(".ref-carousel")) return;
    swallowClick = false;
    ev.stopPropagation();
    ev.preventDefault();
  }, true);

  /* ── Todo lo que necesita <body> ───────────────────────────────────────── */
  document.addEventListener("DOMContentLoaded", () => {
    // Splash: «un tap entra» (el click del splash ya entra; solo cambia el texto).
    // data-i18n aparte: applyI18n lo repinta en cada cambio de idioma sin
    // depender del orden de este listener respecto del de soc-lang.
    const press = document.querySelector("#splash-press span");
    if (press) {
      press.dataset.i18n = "touch.splash.press";
      press.textContent = i18nT("touch.splash.press");
    }

    const DIALOGS = '[role="dialog"]:not([hidden])';
    // Texto que Atrás no puede tirar: informe, regla Sigma y justificación del
    // veredicto del ticket.
    const WATCHED = ["#report", "#rule", "#verdict-reason"];
    let busy = 0;          // popstate en curso: el observer no reconcilia
    let silentPops = 0;    // history.back() propios: su popstate no es del usuario

    const hasGuard = () => !!(history.state && history.state.soc === "guard");
    // Profundidad actual: 0 = la entrada propia de la página, n = n-ésima guarda.
    const depth = () => (hasGuard() && history.state.n) || 0;
    const dialogOpen = () => !!document.querySelector(DIALOGS);
    // Capas que Atrás cierra antes que nada, sin preguntar por texto sin
    // guardar: el selector de columna del pivoteo (se crea en console.js sin
    // role=dialog), la cola de alertas desplegable de #app y el inventario
    // desplegable del edificio 3D de Organización.
    const layerOpen = () => dialogOpen() ||
      !!document.querySelector("#pivot-picker, #app[data-side-open], #org-edr-3d[data-panel-open]");

    /* Recarga (F5) o pestaña restaurada PARADA sobre una guarda: esa entrada
       quedó de la carga anterior y la de abajo pertenece a un documento ya
       descartado. Hacer history.back() desde ahí sería una navegación completa
       (segunda carga de la app, estado perdido). Se la vuelve una entrada común
       con replaceState ANTES del primer sync: no se navega, y sync() empuja una
       guarda nueva (de este documento) cuando la pantalla restaurada la pida. */
    if (hasGuard()) history.replaceState(null, "");

    /* Intervención de historial de Chrome (docs/history_manipulation_intervention
       de Chromium): si la página empuja una entrada sin un toque NUEVO del
       usuario, TODAS sus entradas quedan "saltables" y Atrás sale del sitio. Y
       después de recorrer el historial (un Atrás, o un back propio) Chrome deja
       de contar los toques anteriores. Playtest (2026-12-14):
       Entrenamiento → Atrás → menú → Atrás salía a Google, porque la guarda del
       menú se re-empujaba desde el popstate, sin toque.
       Por eso: cada guarda se empuja SOLO con un gesto fresco (`armed`), una
       por gesto, y un Atrás nunca necesita re-empujar: hay una guarda por
       nivel, ya puesta por el toque que abrió ese nivel. */
    let armed = false;
    const GESTURES = ["pointerup", "touchend", "click", "keydown"];
    GESTURES.forEach((t) => document.addEventListener(t, (ev) => {
      if (!ev.isTrusted) return;            // el Esc sintético de Atrás no es un toque
      armed = true;
      setTimeout(sync, 0);
    }, true));

    /* Niveles que Atrás tiene que deshacer antes de salir: el splash 0 (Esc no
       hace nada ahí; desde el splash Atrás sale de la app), el menú 1 (su Esc
       vuelve al splash, "ESC PARA VOLVER"), cualquier otra pantalla 2 (Esc →
       menú → splash), más 1 con una capa abierta (diálogo, cola, selector,
       inventario). */
    function wantedDepth() {
      const s = document.body.dataset.screen;
      const base = !s || s === "splash" ? 0 : s === "menu" ? 1 : 2;
      return base + (layerOpen() ? 1 : 0);
    }

    /* Reconcilia el historial: si faltan guardas, empuja UNA (solo con gesto
       fresco; si no, espera al próximo toque); si sobran, vuelve en silencio
       hasta la profundidad pedida (history.go no está bajo la intervención). */
    function sync() {
      if (busy || silentPops) return;
      const want = wantedDepth(), have = depth();
      if (want > have) {
        if (!armed) return;
        armed = false;
        history.pushState({ soc: "guard", n: have + 1 }, "");
        lastDepth = have + 1;
      } else if (want < have) {
        armed = false;   // recorrer el historial invalida el gesto para Chrome
        silentPops++;
        history.go(want - have);
        setTimeout(() => { silentPops = 0; }, 1000);  // por si no había a dónde volver
      }
    }

    /* El mismo Escape que el teclado. Un campo de texto enfocado frena al Esc
       global ("no cancelar mientras se escribe"), pero con el teclado virtual
       el dedo ya decidió salir: se lo desenfoca antes. El evento sale desde el
       elemento activo para que también lo vean los listeners de elementos
       internos (el selector de pivoteo de console.js). */
    function pressEscape() {
      let target = document.activeElement;
      if (target && /^(TEXTAREA|INPUT)$/.test(target.tagName) && !target.closest('[role="dialog"]')) {
        target.blur();
        target = document.activeElement;
      }
      (target || document).dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    }

    /* ¿Hay texto que Atrás tiraría? Sucio = el usuario escribió en el campo y
       su valor difiere de lo guardado (`data-saved`, que pone console.js al
       cargar/guardar el informe) o, sin esa marca, de lo que tenía al enfocarlo. */
    const fieldState = new WeakMap();
    const stateOf = (ta) => {
      let st = fieldState.get(ta);
      if (!st) { st = { dirty: false, base: ta.value }; fieldState.set(ta, st); }
      return st;
    };
    const watched = (el) => el && el.matches && WATCHED.some((s) => el.matches(s));
    document.addEventListener("focusin", (ev) => {
      if (!watched(ev.target)) return;
      const st = stateOf(ev.target);
      if (!st.dirty) st.base = ev.target.value;
    }, true);
    document.addEventListener("input", (ev) => {
      if (watched(ev.target)) stateOf(ev.target).dirty = true;
    }, true);

    function unsavedField() {
      for (const sel of WATCHED) {
        const ta = document.querySelector(sel);
        if (!ta || ta.closest("[hidden]")) continue;  // de otra pantalla
        const st = stateOf(ta);
        const ref = ta.dataset.saved !== undefined ? ta.dataset.saved : st.base;
        if (st.dirty && ta.value !== ref) return ta;
      }
      return null;
    }

    // Qué dice el diálogo de salida según qué se perdería. `text` = campo
    // vigilado sin guardar; `exam` / `interview` = trabajo a medias que
    // shell.js reporta con workInProgress() (solo se consulta acá, en táctil).
    // Se arma en cada diálogo (no una vez al cargar): si cambiaste el
    // idioma en Opciones, el diálogo sale en el idioma actual.
    function leaveCopy(kind) {
      const t = {
        text: { eyebrow: i18nT("leave.text.eyebrow"), title: i18nT("leave.text.title"),
                message: i18nT("leave.text.message") },
        exam: { eyebrow: i18nT("leave.exam.eyebrow"), title: i18nT("leave.exam.title"),
                message: i18nT("leave.exam.message") },
        interview: { eyebrow: i18nT("leave.iv.eyebrow"), title: i18nT("leave.iv.title"),
                     message: i18nT("leave.iv.message") },
      };
      return t[kind] || t.text;
    }

    async function confirmLeave(kind) {
      const c = leaveCopy(kind);
      const shell = window.SOCShell;
      if (shell && typeof shell.hudConfirm === "function") {
        return shell.hudConfirm({
          eyebrow: c.eyebrow,
          title: c.title,
          message: c.message,
          confirmLabel: i18nT("leave.btn.exit"),
          cancelLabel: i18nT("leave.btn.stay"),
        });
      }
      return window.confirm(c.message);
    }

    function workInProgress() {
      const shell = window.SOCShell;
      try { return (shell && shell.workInProgress && shell.workInProgress()) || null; }
      catch (e) { return null; }
    }

    async function onBack() {
      // Con un diálogo abierto Atrás solo lo cierra: no se pregunta nada.
      const ta = !layerOpen() && unsavedField();
      const kind = !layerOpen() && (ta ? "text" : workInProgress());
      if (kind) {
        const a = document.activeElement;
        // Sin teclado detrás del diálogo; desenfocar no borra lo escrito.
        if (a && (a === ta || /^(TEXTAREA|INPUT)$/.test(a.tagName))) a.blur();
        // Sin re-empujar la guarda acá (sería sin toque: ver `armed`); el toque
        // en «Quedarme» la repone al cerrar el diálogo.
        if (!(await confirmLeave(kind))) return;       // se queda en la pantalla
      }
      pressEscape();
    }

    let lastDepth = depth();
    addEventListener("popstate", async () => {
      const now = depth(), was = lastDepth;
      lastDepth = now;
      armed = false;   // tras recorrer el historial Chrome ya no cuenta el toque previo
      if (silentPops) { silentPops--; setTimeout(sync, 0); return; }
      if (now > was) return;  // hacia adelante: no es un Atrás
      busy++;
      try { await onBack(); }
      finally { busy--; sync(); }
    });

    // Navegación por botones/teclas/restauración: el historial se reconcilia
    // cuando cambia la pantalla o se muestra/oculta algún diálogo.
    let queued = false;
    new MutationObserver(() => {
      if (queued) return;
      queued = true;
      setTimeout(() => { queued = false; sync(); reconcileWriting(); }, 0);
    }).observe(document.body, {
      attributes: true, subtree: true, attributeFilter: ["hidden", "data-screen"],
    });
    sync();

    /* Investigación (#app): la cola de alertas y los activos viven en una
       columna que en pantallas angostas no cabe junto al principal. mobile.css
       la vuelve un panel desplegable; el botón «Cola» (y el ✕ del panel) se
       crean acá para que el escritorio no los tenga. Atrás/Esc cierra el panel
       antes que nada, y tocar una alerta o un activo lo cierra. */
    const app = document.querySelector("#app");
    const side = app && app.querySelector(":scope > .side");
    const topRight = app && app.querySelector(".top-right");
    if (side && topRight) {
      side.id = side.id || "app-side";
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.id = "btn-side-toggle";
      toggle.className = "small ghost side-toggle";
      toggle.dataset.i18n = "mob.queue";
      toggle.textContent = i18nT("mob.queue");
      toggle.setAttribute("aria-controls", side.id);
      toggle.setAttribute("aria-expanded", "false");
      topRight.insertBefore(toggle, topRight.firstChild);
      const close = document.createElement("button");
      close.type = "button";
      close.className = "small ghost side-close";
      close.textContent = "✕";   // símbolo: sólo el aria se traduce
      close.dataset.i18nAria = "mob.queue.close";
      close.setAttribute("aria-label", i18nT("mob.queue.close"));
      side.insertBefore(close, side.firstChild);

      const setSide = (open) => {
        app.toggleAttribute("data-side-open", open);
        toggle.setAttribute("aria-expanded", String(open));
      };
      toggle.addEventListener("click", () => setSide(!app.hasAttribute("data-side-open")));
      close.addEventListener("click", () => setSide(false));
      // El telón oscuro es el ::before de #app: un toque ahí llega a #app.
      app.addEventListener("click", (ev) => { if (ev.target === app) setSide(false); });
      side.addEventListener("click", (ev) => {
        if (ev.target.closest(".alert-card, .asset")) setTimeout(() => setSide(false), 0);
      });
      document.addEventListener("keydown", (ev) => {
        if (ev.key !== "Escape" || dialogOpen()) return;
        // Primero lo de más arriba: el selector de columna (z-index 60) y
        // después la cola (50). Sin esto el Esc seguiría hasta el menú.
        const picker = document.querySelector("#pivot-picker");
        if (picker) picker.remove();
        else if (app.hasAttribute("data-side-open")) setSide(false);
        else return;
        ev.preventDefault();
        ev.stopImmediatePropagation();
      }, true);
      // Al empezar a escribir la cola se cierra (mobile.css oculta #app > .side
      // en escritura, pero el telón y el atributo no deben quedar colgados).
      document.addEventListener("focusin", (ev) => { if (isWriting(ev.target)) setSide(false); }, true);
      new MutationObserver(() => { if (app.hidden) setSide(false); })
        .observe(app, { attributes: true, attributeFilter: ["hidden"] });
    }

    /* Organización → Endpoint Security: el inventario (departamentos, o los
       equipos del piso abierto) es una columna de 300px que junto al edificio no
       cabe. mobile.css lo vuelve un cajón sobre el edificio; acá se crean los
       botones («Inventario», «↩ Vista general» cuando hay un piso abierto) y
       «◂ Edificio» de la ficha de un equipo. No se toca org-building.js: el
       botón «Vista general» del cajón y el Esc de la ficha son los que ya
       existen (se los toca con un click / un Escape sintético). Atrás cierra
       primero el cajón; tocar un departamento, un equipo o «Vista general» del
       cajón también lo cierra. */
    const edr3d = document.querySelector("#org-edr-3d");
    const orgPanel = document.querySelector("#org-3d-panel");
    const edr = document.querySelector("#org-edr");
    const edrDetail = document.querySelector("#org-edr-detail");
    if (edr3d && orgPanel) {
      const tools = document.createElement("div");
      tools.className = "org-3d-tools";
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.id = "btn-org-panel-toggle";
      toggle.className = "small";
      toggle.dataset.i18n = "mob.inventory";
      toggle.textContent = i18nT("mob.inventory");
      toggle.setAttribute("aria-controls", "org-3d-panel");
      toggle.setAttribute("aria-expanded", "false");
      const overview = document.createElement("button");
      overview.type = "button";
      overview.id = "btn-org-overview";
      overview.className = "small";
      overview.dataset.orgOverview = "1";
      overview.dataset.i18n = "mob.overview";
      overview.textContent = i18nT("mob.overview");
      tools.append(toggle, overview);
      edr3d.insertBefore(tools, edr3d.firstChild);

      const setPanel = (open) => {
        edr3d.toggleAttribute("data-panel-open", open);
        toggle.setAttribute("aria-expanded", String(open));
        toggle.dataset.i18n = open ? "mob.close" : "mob.inventory";
        toggle.textContent = open ? i18nT("mob.close") : i18nT("mob.inventory");
      };
      toggle.addEventListener("click", () => setPanel(!edr3d.hasAttribute("data-panel-open")));
      overview.addEventListener("click", () => {
        const b = orgPanel.querySelector("[data-overview]");
        if (b) b.click();
      });
      // El telón oscuro es el ::before de #org-edr-3d: un toque ahí llega a #org-edr-3d.
      edr3d.addEventListener("click", (ev) => { if (ev.target === edr3d) setPanel(false); });
      orgPanel.addEventListener("click", (ev) => {
        if (ev.target.closest("[data-dept], [data-hostname], [data-overview]")) setTimeout(() => setPanel(false), 0);
      });
      // «↩ Vista general» solo tiene sentido con un piso abierto: el panel lo
      // dibuja (data-overview) únicamente entonces.
      const syncInDept = () => edr3d.toggleAttribute("data-in-dept", !!orgPanel.querySelector("[data-overview]"));
      new MutationObserver(syncInDept).observe(orgPanel, { childList: true });
      syncInDept();
      document.addEventListener("keydown", (ev) => {
        if (ev.key !== "Escape" || dialogOpen() || !edr3d.hasAttribute("data-panel-open")) return;
        setPanel(false);
        ev.preventDefault();
        ev.stopImmediatePropagation();
      }, true);
      // Cajón abierto y la sección se oculta (otra pestaña, otra pantalla, ficha
      // de un equipo): Atrás no puede quedar cerrando un cajón que no se ve.
      new MutationObserver(() => {
        if (edr3d.hasAttribute("data-panel-open") && !edr3d.getClientRects().length) setPanel(false);
      }).observe(document.querySelector("#screen-org") || document.body, {
        attributes: true, subtree: true, attributeFilter: ["hidden"],
      });
    }
    if (edr && edrDetail) {
      const back = document.createElement("button");
      back.type = "button";
      back.id = "btn-org-detail-back";
      back.className = "small ghost org-detail-back";
      back.dataset.i18n = "mob.building";
      back.textContent = i18nT("mob.building");
      back.dataset.i18nAria = "mob.building.aria";
      back.setAttribute("aria-label", i18nT("mob.building.aria"));
      back.addEventListener("click", pressEscape);
      edr.insertBefore(back, edrDetail);
    }

    /* Entrenamiento: «◂ Camino» vuelve de un paso abierto a la lista del camino
       (la vista vacía). En vertical la lista cabe y un paso abierto pide girar
       (portraitOk): sin esta salida, después del primer paso de la sesión el
       Entrenamiento de pie siempre pediría girar. El botón del encabezado vale
       en horizontal y en vertical; el del aviso «Girá el celular» es la misma
       acción para cuando el aviso tapa todo. Atrás NO cambia (Esc → menú), y
       tampoco WATCHED: la confirmación de acá usa su propio criterio
       (SOCShell.stepWork: texto tecleado en el paso),
       porque cerrar el paso lo olvida y reabrirlo rearma los campos. */
    const trHead = document.querySelector("#screen-training .sub-head");
    const trResume = document.querySelector("#btn-tr-resume-top");
    const trEmpty = document.querySelector("#tr-empty");
    const notice = document.querySelector("#rotate-notice");
    if (trHead && trResume && trEmpty) {
      async function leaveStep() {
        const shell = window.SOCShell;
        if (!shell || typeof shell.closeStep !== "function") return;
        if (typeof shell.stepWork === "function" && shell.stepWork()) {
          const a = document.activeElement;
          if (a && /^(TEXTAREA|INPUT)$/.test(a.tagName)) a.blur();
          const ok = await shell.hudConfirm({
            eyebrow: i18nT("leave.step.eyebrow"),
            title: i18nT("leave.step.title"),
            message: i18nT("leave.step.message"),
            confirmLabel: i18nT("leave.btn.back"),
            cancelLabel: i18nT("leave.btn.stay"),
          });
          if (!ok) return;
        }
        shell.closeStep();
      }
      const camino = document.createElement("button");
      camino.type = "button";
      camino.id = "btn-tr-camino";
      camino.className = "small ghost tr-camino";
      camino.dataset.i18n = "mob.path";
      camino.textContent = i18nT("mob.path");
      camino.dataset.i18nAria = "mob.path.aria";
      camino.setAttribute("aria-label", i18nT("mob.path.aria"));
      camino.addEventListener("click", leaveStep);
      trHead.insertBefore(camino, trResume);
      let noticeBtn = null;
      if (notice) {
        const or = document.createElement("span");
        or.className = "rotate-or";
        or.dataset.i18n = "mob.path.or";
        or.textContent = i18nT("mob.path.or");
        noticeBtn = document.createElement("button");
        noticeBtn.type = "button";
        noticeBtn.id = "btn-rotate-camino";
        noticeBtn.className = "primary rotate-camino";
        noticeBtn.dataset.i18n = "mob.path";
        noticeBtn.textContent = i18nT("mob.path");
        noticeBtn.dataset.i18nAria = "mob.path.aria";
        noticeBtn.setAttribute("aria-label", i18nT("mob.path.aria"));
        noticeBtn.addEventListener("click", leaveStep);
        notice.append(or, noticeBtn);
      }
      // Solo con un paso abierto (#tr-empty oculto: el mismo criterio de portraitOk).
      const syncCamino = () => {
        const open = trEmpty.hidden;
        camino.hidden = !open;
        if (noticeBtn) for (const el of [noticeBtn.previousSibling, noticeBtn]) el.hidden = !open;
      };
      new MutationObserver(syncCamino).observe(trEmpty, { attributes: true, attributeFilter: ["hidden"] });
      syncCamino();
    }

    /* Incident Details: al terminar el playbook aparece la caja de cierre
       (TP/FP, justificación, «Cerrar caso») debajo de los datos de la alerta.
       En 360px de alto queda fuera de la vista: se la trae a la pantalla. */
    const caseHost = document.querySelector("#mon-case-detail");
    if (caseHost) {
      new MutationObserver(() => {
        const box = caseHost.querySelector(".mon-case-close");
        if (box) box.scrollIntoView({ block: "nearest" });
      }).observe(caseHost, { childList: true });
    }
  });
})();
