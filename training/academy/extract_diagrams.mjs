// Extrae los 10 diagramas del boceto aprobado (v3.1, 2026-11-18) como
// SVG standalone por ficha.
//
// POR QUÉ EXISTE
// ──────────────
// El boceto de familia es la única fuente aprobada de los diagramas: si
// alguien edita un SVG a mano, se pierde la paridad con lo que Brian
// aprobó. Este script corre el render real del boceto (misma data ATK,
// mismas funciones phase/screen/logViewer) con dos cambios:
//
//   1. `useGif = false` + `hacker()` stub — el personaje es un <img> HTML
//      hermano del SVG (spec §4.3), así que el SVG sólo conserva el
//      conector (`.hack-con`) y la etiqueta (`.hacklbl`), jamás el cuerpo
//      (`.hood`) ni el <image> del GIF.
//   2. Sin `xmlns="http://www.w3.org/2000/svg"` — el test exige "sin URLs
//      externas" y el SVG se inlinea en HTML (el parser ya lo pone en el
//      namespace SVG), donde el atributo es redundante.
//
// Además barre todo hex del markup por la tabla hex→token para que los
// diagramas hereden el tema (claro/oscuro) desde `var(--…)` de shell.css,
// e imprime el censo de los que queden sin mapear (los caza el test).
//
// Correr: node training/academy/extract_diagrams.mjs
//
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const HERE = dirname(fileURLToPath(import.meta.url));

// Orden canónico = §4.2 de la spec (idx → id de ficha).
const CANON = ["lfi", "sqli", "webshell", "phishing", "aitm",
               "bruteforce", "c2", "exfil", "mfa-fatigue", "cred-dump"];

// Misma tabla que Task 6 usa para el bloque `.dg` de shell.css.
const HEX = {
  "#1fc8ff": "var(--accent)",
  "#8b97a6": "var(--fg-dim)",
  "#4a6b8d": "var(--fg-faint)",
  "#b9c4d1": "var(--fg)",
  "#eef3f8": "var(--fg)",
  "#ffffff": "var(--fg)",
  "#d6dde6": "var(--fg)",
  "#cfd8e3": "var(--fg)",
  "#2a4a6b": "var(--line)",
  "#22405e": "var(--line)",
  "#0d1b2c": "var(--bg-panel)",
  "#16283d": "var(--bg-raised)",
  "#101f33": "var(--bg-raised)",
  "#071220": "var(--bg-input)",
  "#0b1a2b": "var(--bg-input)",
  "#040c15": "var(--bg-input)",
  "#06101d": "var(--bg-input)",
  "#081423": "var(--bg-input)",
  "#0a1524": "var(--bg-input)",
  "#0e1e30": "var(--bg-input)",
  "#fb8500": "var(--alta)",
  "#ff6b6b": "var(--crit)",
  "#3fb950": "var(--ok)",
  "#4ade80": "var(--ok)",
};

const html = readFileSync(join(HERE, "boceto.html"), "utf8");
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) throw new Error("boceto.html: no se encontró el <script>");
let src = m[1];

// 1) Sin GIF en la fuente de los SVG (el personaje vive en HTML).
src = src.replace("let useGif = true", "let useGif = false");

// 2) Stub de hacker(): sólo conector + etiqueta (producción).
const stub = "function hacker() {\n" +
  "  return `\n" +
  "    <line class=\"hack-con\" x1=\"100\" y1=\"246\" x2=\"96\" y2=\"218\"/>\n" +
  "    <text class=\"hacklbl\" x=\"100\" y=\"372\">el atacante, desde su compu</text>`;\n" +
  "}";
const before = src.length;
src = src.replace(/function hacker\(\) \{[\s\S]*?\n\}/, stub);
if (src.length === before) throw new Error("no se encontró function hacker()");

// 3) Correr el render con un document de mentira que captura #grid.
let captured = "";
const sandbox = {
  document: {
    getElementById(id) {
      if (id === "grid") {
        return { set innerHTML(v) { captured = v; } };
      }
      return null;  // gifToggle: el guard del boceto lo tolera
    },
  },
};
vm.runInNewContext(src, sandbox, { filename: "boceto-script.js" });
if (!captured) throw new Error("render() no produjo nada en #grid");

// 4) Partir por tarjeta y extraer su svg.dg.
const blocks = captured.split('<div class="card">').slice(1);
if (blocks.length !== CANON.length) {
  throw new Error(`esperaba ${CANON.length} tarjetas, salieron ${blocks.length}`);
}

mkdirSync(join(HERE, "diagrams"), { recursive: true });
const unmapped = new Map();

blocks.forEach((block, i) => {
  const id = CANON[i];
  const t = block.match(/<h2><span class="n">(\d+)<\/span>([^<]*)<\/h2>/);
  const title = t ? `${t[1]} ${t[2].trim()}` : "(sin título)";
  const svgM = block.match(/<svg class="dg"[\s\S]*?<\/svg>/);
  if (!svgM) throw new Error(`tarjeta ${i + 1} (${id}) sin <svg class="dg">`);
  let svg = svgM[0].trim();

  // xmlns contiene http:// — el test prohíbe URLs externas.
  svg = svg.replace(/\s+xmlns="http:\/\/www\.w3\.org\/2000\/svg"/, "");

  // hex → token (hereda tema claro/oscuro desde shell.css).
  svg = svg.replace(/#[0-9a-fA-F]{6}/g, (h) => {
    const tok = HEX[h.toLowerCase()];
    if (!tok) {
      unmapped.set(h.toLowerCase(), (unmapped.get(h.toLowerCase()) || 0) + 1);
      return h;
    }
    return tok;
  });

  writeFileSync(join(HERE, "diagrams", `${id}.svg`), svg + "\n", "utf8");
  console.log(`${title} → ${id}`);
});

if (unmapped.size) {
  console.log("HEX SIN MAPEAR (el test los caza):");
  for (const [h, n] of unmapped) console.log(`  ${h} ×${n}`);
  process.exitCode = 1;
} else {
  console.log("censo de hex: vacío — todo hereda de var(--tokens)");
}
console.log(`OK: ${blocks.length} diagramas en training/academy/diagrams/`);
