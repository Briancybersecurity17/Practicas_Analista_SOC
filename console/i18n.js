/* Motor de i18n de la consola (spec 2026-12-21).
 * Un solo diccionario (i18n/strings.json) y sus atributos en el
 * markup: data-i18n (texto), data-i18n-html (texto con <em>/<strong>),
 * data-i18n-placeholder, data-i18n-aria y data-i18n-title.
 * El idioma vive en localStorage (soc-lang), como el resto de las
 * preferencias de UI. Sin traducción nunca se rompe: fallback al
 * español y, en el peor caso, se muestra la clave — jamás un string
 * vacío. */
window.SOCi18n = (function () {
  const LANGS = ["es", "en"];
  let dict = { es: {}, en: {} };
  let lang = "es";
  /* Fase 1 (plan 2026-12-21): sin el diccionario cargado, applyI18n
   * no corre — con el dict vacío t() devolvía la CLAVE cruda en
   * pantalla (y queda así si el fetch falla). El markup estático ya
   * trae el español: ese es el fallback hasta que cargue. */
  let loaded = false;

  /* Primer arranque: lo guardado manda; sin nada, el del navegador
   * (en* = inglés, resto = español — la app es de habla hispana). */
  function detectLang() {
    try {
      const saved = localStorage.getItem("soc-lang");
      if (LANGS.indexOf(saved) !== -1) return saved;
    } catch (e) { /* navegación privada */ }
    const nav = (navigator.language || "es").toLowerCase();
    return nav.indexOf("en") === 0 ? "en" : "es";
  }

  function t(key, params) {
    let s = (dict[lang] || {})[key];
    if (s === undefined || s === "") s = (dict.es || {})[key];
    if (s === undefined || s === "") return key;
    if (params) {
      for (const k in params) s = s.split("{" + k + "}").join(params[k]);
    }
    return s;
  }

  /* Repinta todo lo marcado. Corre en cada setLang y al llegar el
   * dict: los textos que se pintan desde JS con data-i18n se enteran
   * solos. Antes de que cargue el dict es un no-op (ver loaded). */
  function applyI18n() {
    if (!loaded) return;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.getAttribute("data-i18n"));
    });
    // Texto con marcado propio (<em>, <strong>): el valor sale de nuestro
    // diccionario estático, nunca de un dato del usuario ni del caso.
    document.querySelectorAll("[data-i18n-html]").forEach((el) => {
      el.innerHTML = t(el.getAttribute("data-i18n-html"));
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      el.setAttribute("placeholder",
        t(el.getAttribute("data-i18n-placeholder")));
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((el) => {
      el.setAttribute("aria-label", t(el.getAttribute("data-i18n-aria")));
    });
    document.querySelectorAll("[data-i18n-title]").forEach((el) => {
      el.setAttribute("title", t(el.getAttribute("data-i18n-title")));
    });
    document.documentElement.setAttribute("lang", lang);
  }

  function setLang(next) {
    if (LANGS.indexOf(next) === -1) return;
    lang = next;
    try { localStorage.setItem("soc-lang", next); } catch (e) { /* ídem */ }
    applyI18n();
    document.dispatchEvent(new CustomEvent("soc-lang", { detail: next }));
  }

  function getLang() { return lang; }

  function start() {
    lang = detectLang();
    fetch("i18n/strings.json")
      .then((r) => r.json())
      .then((d) => {
        dict = d;
        loaded = true;
        applyI18n();
        // Al llegar el dict se re-pinta y se avisa: lo que shell.js
        // pintó con i18nT antes de cargar necesita este segundo aviso.
        document.dispatchEvent(new CustomEvent("soc-lang", { detail: lang }));
      })
      .catch(() => { /* sin red: la app vive en el español del markup */ });
  }

  return { t, setLang, getLang, applyI18n, detectLang, start };
})();

window.SOCi18n.start();
