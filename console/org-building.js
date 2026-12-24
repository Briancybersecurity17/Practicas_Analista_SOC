// org-building.js — torre 3D de la sección "Organización → Endpoint Security".
// Puerto de `edificio3d-backend/public/index.html` (spec aprobada:
// docs/superpowers/specs/2026-10-15-edificio-3d-organizacion-design.md).
// Integración 2026-10-16 (plan 2026-10-16-cyber-office-3d-consola): la torre
// procedural fue reemplazada por el GLB aprobado "Cyber Office HQ v5" —
// 5 niveles, cutaway cyberpunk, paleta por nivel — conservando TODO el
// contrato de interacción: panel lateral, callouts con línea puntero + LED,
// rótulos con LED de contención, hover, zomeo por planta, containment en
// vivo, Esc, clic ≠ arrastre.
// Módulo ESM de estado compartido (singleton por página): SOLO LECTURA —
// no tiene red ni operaciones de escritura; los datos entran por `devices`
// y la apertura de la ficha sale por `onDeviceOpen`.
import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";
import { GLTFLoader } from "./vendor/addons/loaders/GLTFLoader.js";
import { EffectComposer } from "./vendor/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "./vendor/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "./vendor/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "./vendor/addons/postprocessing/OutputPass.js";
import buildingManifest from "./vendor/building-endpoints.json" with { type: "json" };

// ── Constantes congeladas ───────────────────────────────────────────
// Los pisos ya no se apilan con FLOOR_H: son los 5 niveles del GLB, en el
// orden del modelo — Recepción (planta 0) primero. El manifiesto (módulo
// JSON, fuente única junto al .glb) trae los slots reales de cada nivel.
// i18n-ok: los pisos son datos de ACME (como los del caso), no texto de la app
const FLOOR_NAMES = ["Recepción","Finanzas","RRHH","IT","Servidores"];
const SLOT_PREFIX = {
  "Recepción": "REC-PC-",   // i18n-ok: dato de ACME
  "Finanzas": "FIN-PC-",
  "RRHH": "RRHH-PC-",
  "IT": "IT-PC-",
  "Servidores": "SRV-",
};
// Paleta por nivel del modelo aprobado (armoniza callouts y placas con el
// edificio; la paleta vieja de 6 tonos era de la torre procedural).
const FLOOR_PALETTE = ["#ff9a3c","#ff7a2b","#9b3dff","#18d9ff","#2e6bff"];
const DESK_CAP = 24;   // chip "+N EN EL PANEL": tope de listado en la ficha
const ISOLATED = "#d6333f"; // rojo de contención (fallback de --crit, spec §6)
const MODEL_URL = "./vendor/building.glb";
const HOVER_E = new THREE.Color(0x333333); // tinte de hover (como la torre)
const CONTAINED_E = new THREE.Color(ISOLATED);
// Pantalla de endpoint APAGADA por defecto (2026-10-18, pedido del
// usuario: "que todos los endpoints por defecto tengan la pantalla sin
// brillo y al hover que brille") — antes el hover las apagaba.
const SCREEN_OFF = new THREE.Color(0x000000);
// Emisivo en reposo de un material de equipo: si tiene glow "de
// pantalla" (e0 > 0) descansa APAGADO; el resto, con su color original.
const eOff = (m) => (m.userData.e0.r + m.userData.e0.g + m.userData.e0.b > 0)
  ? SCREEN_OFF : m.userData.e0;
// Reposo CON selección (2026-11-12, "si hago click en uno no queda
// encendido su color como indicando que está elegido"): si el material
// pertenece al equipo con la ficha abierta, su pantalla descansa
// ENCENDIDA con el color natural (e0) — el indicador de "este es el
// elegido". Prioridad completa: hover > contención > selección > apagado
// (la contención la decide el caller; acá solo selecciona e0 vs eOff).
const eRest = (m, hostname) =>
  (hostname === selectedDev
   && m.userData.e0.r + m.userData.e0.g + m.userData.e0.b > 0)
    ? m.userData.e0 : eOff(m);
// Brillo OBJETIVO de salida (emissive × intensidad) para el bloom: el
// umbral .85 se cruzaba con un MULTIPLICADOR fijo, y la salida
// dependía de la luminancia del color del depto (lum rec709 lineal de
// los materiales del GLB: cian IT .70, azul SRV .66, naranja FIN .57,
// violeta RRHH .37). Con ×2.2 el hover de RRHH daba .82 y con ×2.1 la
// selección daba .78: "prendido sin brillar" — el reporte F9 (2026-
// 11-15) que SEL_EI creía resolver, y que se volvió a ver en RRHH
// el 2026-12-09 ("en finanzas el monitor queda brillando, en RRHH
// no"). eiFor normaliza por la luminancia del material: TODOS los
// deptos alcanzan el mismo halo con cualquier color. La jerarquía
// reposo < selección < hover la fijan los objetivos (SEL < HOVER).
const LUM = (c) => .2126 * c.r + .7152 * c.g + .0722 * c.b;
const HOVER_EI = 1.5;   // objetivo del hover (siempre > SEL_EI)
const SEL_EI = 1.2;     // objetivo de la selección (ficha abierta)
// Intensidad que alcanza el objetivo `target` con el color REAL del
// material: ei0 conserva la intensidad base del GLB y el piso evita
// la división por cero de un material sin color.
const eiFor = (m, target) =>
  (m.userData.ei0 * target) / Math.max(LUM(m.userData.e0), 1e-4);
// Y de losa de referencia (Z0 .5 + losa .18 → .68; entre pisos 3.25): solo
// fallback para plantas sin losa medida; la altura real sale del Box3.
const SLAB_FALLBACK = (i) => i * 3.25 + .68;

const SLOT_IDS = buildingManifest.endpoints.map((e) => e.id);
const ENDPOINTS = new Map(buildingManifest.endpoints.map((e) => [e.id, e]));

// ── Estado del módulo (singleton) ───────────────────────────────────
let stage = null;
let panel = null;
let onDeviceOpen = null;
// Navegación del panel/escena → shell cierra la ficha si está abierta
// (reemplazo del botón "◂ Dispositivos", quitado 2026-11-12).
let onNavigate = null;
let renderer = null, scene = null, camera = null, controls = null;
let composer = null;
let sizedW = -1, sizedH = -1; // dirty-check de syncSize (renderer/composer)
let canvas = null;
let building = null;
let floors = [];
const floorGroups = {};   // floor.id → THREE.Group (Y = cima de la losa)
const deptVisuals = {};   // floor.id → {callout, line, halo} (hover)
const deviceGroups = {};  // hostname → {meshes, tint, label, contained}
const labels = [];        // rótulos interiores (fade de fachada)
const pickables = [];     // hitboxes + losas (clic para entrar a planta)
const devicePickables = []; // meshes de slots con hostname (clic = ficha)
const glowMats = [];        // neones de losa y barras de racks (respiración)
let selected = null;      // floor.id en vista interior | null
let selectedDev = null;      // hostname con la ficha abierta (monitor encendido)
let lastHovered = null;      // hostname resaltado en el frame anterior
let lastHoverLabel = null;   // sprite de placa bajo el mouse | null (M9)
const calloutGroup = new THREE.Group(); // carteles HUD por planta (ocultos en interior)
const callouts = [];                    // {line, halo, sprite, a} por planta
const calloutSprites = [];              // sprites del raycast de clic
let calloutAnimStart = -99;             // reloj del trazo (re)al volver al overview
let hoverFloor = null;                  // floor.id bajo el puntero | null
const CALL_NPTS = 25;                   // puntos del puntero cartel↔ancla
const LINE_HW = .057;                   // medio-ancho de la cinta puntero (~2px; 2026-10-18 un px más fina)
const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
const envelopeBoxes = [];  // cajas world de muros/azotea/losas (oclusión de placas)
const _ocRay = new THREE.Ray();
const _ocV = new THREE.Vector3();
const _ocHit = new THREE.Vector3();

// Visibilidad de placas por envoltura: una placa se oculta solo si un
// muro, la azotea o la LOSA del piso de arriba quedan entre la cámara
// y ella; el resto del interior (columnas, mobiliario) jamás — contra
// eso la raycaja CPU es estable, mientras que el depth-test del GPU no
// distingue eso y era el origen del "aparecen/desaparecen". Ocho
// rayos-caja por placa por frame: negligible.
function updateLabelOcclusion() {
  const cam = camera.position;
  for (const l of labels) {
    // Vista de planta: solo las placas del piso elegido; el resto se
    // oculta aunque la geometría lo permita (pedido del usuario: al
    // entrar a un piso se veían mezcladas las de todos los pisos).
    if (selected !== null && l.userData.floorId !== selected) { l.visible = false; continue; }
    const dist = l.getWorldPosition(_ocV).sub(cam).length();
    if (dist < .01) continue;
    _ocRay.set(cam, _ocV.divideScalar(dist));
    let oculta = false;
    for (const b of envelopeBoxes) {
      const p = _ocRay.intersectBox(b, _ocHit);
      if (p && cam.distanceTo(_ocHit) < dist - .3) { oculta = true; break; }
    }
    l.visible = !oculta;
  }
}

// ── Helpers de material ─────────────────────────────────────────────
const mat = (color, roughness = .45, metalness = .3, transparent = false, opacity = 1) =>
  new THREE.MeshStandardMaterial({ color, roughness, metalness, transparent, opacity });

// depthTest ACTIVO: de frente (por la apertura abierta) los rótulos se
// ven igual, pero desde atrás la pared los tapa — con el viejo
// depthTest:false se leían los nombres a través del edificio entero.
//
// Placa v2: esquinas redondeadas, gradiente vertical, barra de acento
// del color del depto a la izquierda (mismo lenguaje que los carteles
// de planta), texto monoespaciado en mayúsculas con bloom de color y
// un LED de estado opcional a la derecha (color depto → rojo si aislado).
function makeLabel(text, colorHex, { led = false, contained = false } = {}) {
  const c = document.createElement("canvas");
  c.width = 1024; // 2× del math de 512: el texto se veía borroso a la
  c.height = 192; // distancia de vista general (pintado con setTransform)
  const st = { ctx: c.getContext("2d"), tex: null, text, color: colorHex, led, contained };
  st.tex = new THREE.CanvasTexture(c);
  paintLabel(st); // pinta ANTES de que la textura se suba: no cuesta nada
  // HUD puro: la placa ignora el depth del GPU (con depthTest activo
  // las columnas del frente y las losas superiores comían sus píxeles
  // en la vista frontal — el "aparecen/desaparecen" original del
  // usuario). La única oclusión la decide updateLabelOcclusion() contra
  // las cajas de la envoltura (muros y azotea). renderOrder fijo:
  // capa estable bajo los carteles (30) y el halo/línea (40).
  const m = new THREE.Sprite(new THREE.SpriteMaterial({ map: st.tex, transparent: true, depthTest: false }));
  m.scale.set(2.3, .43, 1);
  m.renderOrder = 20;
  m.userData.label = st;
  labels.push(m);
  return m;
}

// Pinta (o repinta al cambiar la contención) la placa de un rótulo.
// Mismo canvas de por vida: needsUpdate re-sube la textura al GPU sin
// recrear el sprite — así el LED pasa a rojo en caliente.
function paintLabel(st) {
  const { ctx, text, color, led, contained } = st;
  const accent = contained ? ISOLATED : color;
  // Lienzo 2×: toda la matemática de abajo (512×96) queda intacta y el
  // clearRect en espacio transformado limpia el 1024×192 completo.
  ctx.setTransform(2, 0, 0, 2, 0, 0);
  ctx.clearRect(0, 0, 512, 96);
  const g = ctx.createLinearGradient(0, 8, 0, 88);
  g.addColorStop(0, "rgba(13,32,49,.97)");
  g.addColorStop(1, "rgba(5,15,25,.97)");
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.roundRect(6, 8, 500, 80, 14);
  ctx.fill();
  // Contorno oscuro exterior: el bloom de un monitor brillante detrás
  // lavaba la silueta de la placa y "la cortaba" — con el rim la barra
  // se lee completa sobre cualquier fondo.
  ctx.lineWidth = 5;
  ctx.strokeStyle = "rgba(2,8,14,.55)";
  ctx.shadowColor = "rgba(0,0,0,.6)";
  ctx.shadowBlur = 6;
  ctx.stroke();
  ctx.shadowBlur = 0;
  ctx.lineWidth = 3;
  ctx.strokeStyle = accent;
  ctx.stroke(); // el path sigue vivo: la barra se recorta a la esquina
  ctx.save();
  ctx.clip();
  ctx.fillStyle = accent;
  ctx.fillRect(6, 8, 15, 80);
  ctx.restore();
  // Texto: mayúsculas, monoespaciado y con bloom del color del depto.
  // La fuente se encoge hasta caber en el hueco útil (barra → LED).
  const txt = String(text).toUpperCase().slice(0, 26);
  const room = led ? 418 : 452;
  let fs = 72; // sube de 40 (2026-10-18: "los nombres se ven muy chiquitos a
  // vista humana"): el texto llena la placa y el while de abajo sigue
  // garantizando el ajuste a room (barra → LED) con piso en fs 16.
  ctx.font = `700 ${fs}px Consolas, "Courier New", monospace`;
  while (fs > 16 && ctx.measureText(txt).width > room) {
    fs -= 2;
    ctx.font = `700 ${fs}px Consolas, "Courier New", monospace`;
  }
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.shadowColor = color;
  ctx.shadowBlur = 12;
  ctx.fillStyle = "#e8faff";
  ctx.fillText(txt, led ? 244 : 263, 49);
  ctx.shadowBlur = 0;
  if (led) { // LED de estado: color depto operando, rojo si aislado
    ctx.shadowColor = accent;
    ctx.shadowBlur = 16;
    ctx.fillStyle = accent;
    ctx.beginPath();
    ctx.arc(474, 48, 11, 0, Math.PI * 2);
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.fillStyle = "rgba(255,255,255,.8)";
    ctx.beginPath();
    ctx.arc(471, 45, 3.5, 0, Math.PI * 2);
    ctx.fill();
  }
  if (st.tex) st.tex.needsUpdate = true;
}

// Tamaño uniforme entre deptos (2026-11-15, F10): antes el ancho
// crecía con la longitud del nombre (len×.165) — WS-FIN-* tiene 9
// chars contra 8 de HR/IT/SRV y FINANZAS se veía +12.1% más grande
// (1.480 vs 1.320), estando además al tope de su propio maxW.
// LABEL_W fija el ancho al que hoy usa FIN para TODOS.
// Pase 2/3/4 (2026-11-20): techo por piso (.73 en REC) → escalera
// vertical con ancho pleno, alturas medidas y fan lateral — los tres
// probados y RECHAZADOS en vivo: "no están pegadas a su respectivo
// endpoint como en los otros departamentos".
// Pase 5 (medido sobre GLB + manifiesto): los monitores de REC y FIN
// miden .67 y las placas miden 1.48 (2.2×) — en Finanzas (dmin 3.7) el
// sobrante cae sobre escritorio vacío y cada placa queda CENTRADA y
// AISLADA sobre SU monitor; en Recepción (dmin .85) la misma placa se
// mete .23 sobre el monitor vecino. El techo por piso (.73 en REC) fue
// la respuesta del pase 5 y en el 6 se reemplazó por el boceto de
// Variante A: las tres al tamaño de FIN.
// Pase 6 (2026-11-20): la fila congesta se ESTIRA en vez de encoger la
// placa. Las tres a LABEL_W; las laterales corren REC_SPREAD .75
// afuera (±1.60 = .85 + .75; hueco .12 con la del medio, el mismo que
// separa las de Finanzas) y bajan al centro de SU monitor (off 0:
// cubren la mitad externa de su pantalla); la del medio sube a off .30
// (y 2.64). El boceto la pedía a .45 (aire de FIN), pero medida en vivo
// el 2026-11-21 replicando updateLabelOcclusion: la cámara de REC
// queda arriba del techo y el rayo cámara→placa cruza la losa-1 (y
// 3.75–3.937, frontis hasta z 5.557) a partir de y 2.65 — .45 salía
// INVISIBLE (2.64 sigue visible, 2.65 choca en [0, 3.752, 5.557]) y
// encima caería dentro de la banda de neón (px 205 ∈ 197–209). Los
// demás pisos conservan .45 (FIN 14/14). El while de paintLabel
// sigue encogiendo la fuente si un nombre largo no cabe.
const LABEL_W = 1.48;
// Traslado lateral de las placas laterales de Recepción: de ±.85 (su
// endpoint) a ±1.60, para que la fila de 3 a ancho pleno (1.48) quepa
// con el mismo hueco .12 que separa entre sí las placas de Finanzas.
const REC_SPREAD = .75;
// Traslado en Z mundo de los muebles de Recepción contra el muro
// (feedback 2026-10-17/18, bloque aplicado en build()). Vive en scope de
// módulo porque lo comparten DOS consumidores: build() corre los muebles
// y bindSlot corre las PLACAS de REC el mismo delta — el manifiesto
// trae la posición PRE-shift (medido en vivo 2026-11-20: REC-PC-01 placa
// en z 1.60 vs monitor real en −1.00 = ΔZ −2.60 exacto; FIN, sin shift,
// calzaba en 0). Los demás pisos no lo pagan (delta 0).
const REC_SHIFT = -2.6;
function labelScale(w = LABEL_W) {
  return [w, w * .187, 1];
}

// Cartel flotante de planta: nombre + contador + estado, borde y
// franja lateral del color del depto — se lee desde fuera sin zoom.
// Escala 4.6×2.0: la que iguala EN PANTALLA el tamaño del cartel de la
// torre vieja (medido antes del swap: NDC .151 → 4.6 mundo a la
// distancia nueva); halo en la misma razón 1.45/1.67 del original.
function makeCallout(name, sub, colorHex, redText = "") {
  // Lienzo 2× (1024×448) con la matemática de 512 intacta vía setTransform:
  // mismas fuentes, doble de nitidez — el tamaño en pantalla no cambia.
  const c = document.createElement("canvas"); c.width = 1024; c.height = 448;
  const ctx = c.getContext("2d");
  ctx.setTransform(2, 0, 0, 2, 0, 0);
  ctx.fillStyle = "rgba(7,21,33,0.92)";
  ctx.beginPath();
  ctx.roundRect(6, 6, 500, 212, 16);
  ctx.fill();
  ctx.strokeStyle = colorHex;
  ctx.lineWidth = 5;
  ctx.stroke();
  ctx.fillStyle = colorHex;
  ctx.fillRect(10, 44, 10, 136);
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillStyle = "#e8faff";
  ctx.font = "700 54px Arial";
  ctx.fillText(name.toUpperCase(), 268, 86);
  ctx.fillStyle = colorHex;
  // Sub-linea mas legible (2026-10-18: "la cantidad de endpoint se vea
  // mas legible... apenas se nota"): base 28 → 36, con ajuste por
  // MEDIDA contra SUB_MAX_W — la linea larga de contencion (39 chars)
  // encoge sola hasta caber en la caja (a 28 fija se salía del borde).
  let sfs = 36;
  const SUB_MAX_W = 460; // caja pintada 6..506 centrada en 268: holgura
  ctx.font = `600 ${sfs}px Consolas,monospace`;
  while (sfs > 14 && ctx.measureText(sub).width > SUB_MAX_W) {
    sfs -= 1;
    ctx.font = `600 ${sfs}px Consolas,monospace`;
  }
  // Sub a dos tonos: el fragmento redText ("X AISLADO") en rojo; sin
  // fragmento, la línea centrada de siempre (idéntico al prototipo).
  if (redText && sub.includes(redText)) {
    const i = sub.indexOf(redText);
    const pre = sub.slice(0, i), post = sub.slice(i + redText.length);
    const wPre = ctx.measureText(pre).width;
    const wRed = ctx.measureText(redText).width;
    const wPost = ctx.measureText(post).width;
    let x0 = 268 - (wPre + wRed + wPost) / 2;
    ctx.textAlign = "left";
    ctx.fillStyle = colorHex;
    ctx.fillText(pre, x0, 158);
    x0 += wPre;
    ctx.fillStyle = ISOLATED;
    ctx.fillText(redText, x0, 158);
    x0 += wRed;
    ctx.fillStyle = colorHex;
    ctx.fillText(post, x0, 158);
    ctx.textAlign = "center";
  } else {
    ctx.fillText(sub, 268, 158);
  }
  const tex = new THREE.CanvasTexture(c);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false }));
  s.scale.set(4.6,2,1);
  return s;
}

// Halo del callout: gradiente radial aditivo que late con el trazo.
function makeGlow(colorHex) {
  const c = document.createElement("canvas"); c.width = c.height = 64;
  const ctx = c.getContext("2d");
  const grad = ctx.createRadialGradient(32, 32, 1, 32, 32, 31);
  grad.addColorStop(0, "#ffffff");
  grad.addColorStop(.28, colorHex);
  grad.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 64);
  return new THREE.Sprite(new THREE.SpriteMaterial({
    map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false, depthTest: false,
    blending: THREE.AdditiveBlending }));
}

// ── Pisos = los 5 niveles del edificio (+ extras "Otros" al final) ──
function groupFloors(devices) {
  const byDept = new Map(FLOOR_NAMES.map((n) => [n, []]));
  for (const d of devices) {
    if (!byDept.has(d.department)) byDept.set(d.department, []);
    byDept.get(d.department).push({
      name: d.hostname,
      contained: !!d.contained,
    });
  }
  return [...byDept].map(([name, list], i) => ({
    id: i,
    name,
    color: FLOOR_PALETTE[i % FLOOR_PALETTE.length],
    devices: list,
    // M4-2 (2026-12-06): la unidad la decide el DEPTO — sus slots son
    // SRV- (los racks del ático) — y no un every() sobre los
    // hostnames. Con mail-gw01 en el inventario "todos con prefijo
    // SRV" dejó de cumplirse y el rótulo caía a "7 ENDPOINTS" en vez
    // de "7 SERVIDORES" (spec 2026-10-15 §2: en deptos de servidores
    // la unidad es SERVIDORES, misma fórmula).
    isServer: SLOT_PREFIX[name] === "SRV-",
  }));
}

// Slots de un nivel según el manifiesto, en orden de id (FIN-PC-01…).
function floorSlots(floorName) {
  const prefix = SLOT_PREFIX[floorName];
  if (!prefix) return [];
  return SLOT_IDS
    .filter((id) => id.startsWith(prefix))
    .map((id) => ENDPOINTS.get(id))
    .sort((a, b) => a.id.localeCompare(b.id));
}

// Mesh del GLB que pertenece a un slot: su nombre es el id o el id + "-".
const slotIdOf = (name) => {
  for (const id of SLOT_IDS) if (name === id || name.startsWith(id + "-")) return id;
  return null;
};

const mats = (o) => Array.isArray(o.material) ? o.material : [o.material];

// ── Carga del GLB + escena ──────────────────────────────────────────
function loadGltf(url) {
  return new Promise((resolve, reject) => new GLTFLoader().load(url, resolve, undefined, reject));
}

// Registra un slot del manifiesto sobre sus meshes: material CLONADO
// (cada equipo tiñe solo al suyo — nunca al vecino), colores originales
// guardados en userData (hover y contención los restauran), hostname en
// el mesh (la búsqueda camina padres por si el GLB lo anida en un grupo)
// y su placa con nombre en coordenadas mundo.
// Toda placa queda en X sobre su endpoint y sin escalera ni fan (los
// dos, probados y rechazados en vivo, pase 5); en el piso congesto la
// fila se ESTIRA: recSide corre las laterales ±REC_SPREAD y las baja a
// off 0 — la del medio sube a .30, su techo medido (pase 6).
function bindSlot(slotId, dev, floor, slotMeshes) {
  const ep = ENDPOINTS.get(slotId);
  if (!ep) return; // id inventado por el prefijo: no existe en el modelo
  const meshes = [...(slotMeshes.get(slotId) || [])];
  const tint = [];
  for (const o of meshes) {
    o.material = Array.isArray(o.material) ? o.material.map((m) => m.clone()) : o.material.clone();
    for (const m of mats(o)) {
      m.userData.c0 = m.color.clone();
      if (m.emissive) {
        m.userData.e0 = m.emissive.clone();
        m.userData.ei0 = m.emissiveIntensity;
        if (m.emissive.r > 0 || m.emissive.g > 0 || m.emissive.b > 0) {
          tint.push(m);
          m.emissive.copy(SCREEN_OFF); // nace APAGADA: el hover la enciende
        }
      }
    }
    o.userData.hostname = dev.name;
    devicePickables.push(o);
  }
  if (!tint.length && meshes.length) { // slot sin glow: el tinte cae al 1er material
    const m0 = mats(meshes[0])[0];
    if (m0) tint.push(m0);
  }
  // Placa en coordenadas mundo del wrapper: glb (x,y,z) → three (−x, z, y).
  // Offset por tipo: sobre el monitor/rack (+.45; +.30 en la central de
  // REC, donde el techo del rayo llega a y 2.65); en el piso congesto la
  // placa LATERAL de REC baja a 0 (centro de SU monitor). Los racks iban
  // en +1 y M4-3 (2026-12-06) los bajó a +.45: medido en vivo, en la
  // vista de planta la oclusión de la losa/azotea escondía las placas
  // altas — al orbitar la cámara SRV-01/SRV-02 aparecían, así que a la
  // entrada sólo se leía mail-gw01 (que ya iba en +.45).
  // Sólo Recepción corre REC_SHIFT en Z (tercera componente) —
  // los muebles de REC ya viajaron ese delta al cargar y el manifiesto
  // guarda la posición pre-shift: sin esto la placa marca el lugar donde
  // estaba el monitor (ΔZ −2.60 en vivo).
  const label = makeLabel(dev.name, floor.color, { led: true, contained: dev.contained });
  const recSide = /^REC-/.test(slotId) && ep.position.x !== 0;
  const recMid = /^REC-/.test(slotId) && ep.position.x === 0;
  const off = recSide ? 0 : recMid ? .30 : .45;
  const shiftZ = /^REC-/.test(slotId) ? REC_SHIFT : 0;
  label.position.set(-ep.position.x + (recSide ? Math.sign(-ep.position.x) * REC_SPREAD : 0),
                     ep.position.z + off, ep.position.y + shiftZ);
  label.userData.floorId = floor.id; // vista de planta: placa solo de su piso
  // M8: la placa es clickeable — el clic resuelve labels ANTES que los
  // meshes del rack (ver pointerup); sin esto la placa principal sólo
  // funcionaba por accidente (el rayo la atravesaba y golpeaba el rack).
  label.userData.hostname = dev.name;
  label.scale.set(...labelScale());
  building.add(label);
  deviceGroups[dev.name] = { meshes, tint, label, contained: !!dev.contained };
  if (dev.contained) { // llegó ya aislado: el tinte se aplica en frío
    for (const m of tint) {
      m.color.set(ISOLATED);
      if (m.emissive) m.emissive.set(ISOLATED);
    }
  }
}

// Asigna los devices del departamento a los slots de su nivel POR
// NOMBRE EXACTO (M4-1, 2026-12-06). Antes se ordenaban con
// localeCompare y se repartían POR ÍNDICE: "mail-gw01" ordena antes
// que "SRV-*" y corrió todo un slot — rack SRV-01 ← mail-gw01, rack
// SRV-02 ← SRV-01, rack SRV-03 ← SRV-02 y SRV-03 quedó sin rack ni
// placa; el clic en cada rack abría la ficha equivocada (medido en
// vivo). Los hosts sin slot propio viven sólo en el panel lateral
// (M4-1 intacto). M7 (2026-12-07, aprobación en revisión): mail-gw01 SÍ
// entra al building-endpoints.json — reversión de la decisión previa
// de la spec SC-006 (D-C3), §2 — como SRV-04 con su rack clonado
// (bloque M7 en build()). Mapeo 1:1 verificado (14/8/4/4).

// ── M6 (2026-12-06, aprobación en revisión): tags de rack compartido ──
// "sería más fácil asignar los tags a cada rack… a veces un rack de
// servidor tiene varias cosas no?" Un rack físico aloja varias
// máquinas: los hosts de datos que NO son endpoint del edificio
// (sólo existen en los datasets de SC-001) muestran una placa
// SECUNDARIA debajo de la del rack que los aloja, en vez de quedarse
// sin placa. Decidido sobre la fusión renombrando datos: cero
// cambios en alertas, ejercicios o datasets. El mapeo es de
// presentación; la evidencia de roles vive en
// detection/org/inventory.yaml y en la spec
// 2026-10-14-catalogo-30-alertas-design.md §3 (DC≡DC, file≡file,
// facturación ↔ "SQL del ERP" de SRV-03 — "rack SRV-03,
// coherencia de rol"). El tag sólo pinta si el host existe en los
// datos (con SC-006 activo no se muestra ninguno).
const RACK_TAGS = {
  "SRV-DC-01": "SRV-02", // DC ≡ DC
  "SRV-FILE-01": "SRV-03", // file ≡ file
  "SRV-APP-02": "SRV-03", // facturación ↔ ERP (ambos Windows)
};
const TAG_DROP = .34; // la placa mide .277 de alto: apila con aire

// ── M7 (2026-12-07, aprobación en revisión): mail-gw01 → rack 4 ──
// El gateway de correo no empieza por "SRV-" (su hostname es de rol,
// D-C3), pero SÍ es endpoint del edificio desde M7 (reversión de la
// spec SC-006): su slot propio es SRV-04. El alias se resuelve ANTES
// del byId para no depender del orden del manifiesto; el resto del
// pipeline (placa, clic, LED, respiración, raycast) es el de M4/M6.
const DEVICE_SLOT_ALIAS = { "MAIL-GW01": "SRV-04" };

function bindFloorDevices(floor, slotMeshes) {
  const slots = floorSlots(floor.name);
  if (!slots.length) return; // depto sin nivel en el edificio ("Otros")
  const byId = new Map(slots.map((s) => [s.id.toUpperCase(), s.id]));
  for (const dev of floor.devices) {
    const key = String(dev.name).toUpperCase();
    const slotId = DEVICE_SLOT_ALIAS[key] || byId.get(key);
    if (!slotId) continue; // sin rack propio: sólo en el panel
    // Sin escalera ni fan: la fila va a ancho pleno y, en el piso
    // congesto, estirada — las laterales corren afuera y bajan al
    // centro de SU monitor (pase 6).
    bindSlot(slotId, dev, floor, slotMeshes);
  }
  // M6: placas secundarias de rack compartido. Segunda pasada para
  // que la placa principal del anfitrión ya exista (position.copy);
  // se apilan hacia ABAJO (+.45 → +.11 → −.23) porque subir
  // reintegra la oclusión de M4-3 (la losa escondía en vista de
  // planta las placas altas). Un host con slot propio no se taggea:
  // su placa ya es la principal.
  const stacked = new Map(); // rack → tags ya colocados
  for (const dev of floor.devices) {
    const rack = RACK_TAGS[dev.name];
    if (!rack || byId.has(String(dev.name).toUpperCase())) continue;
    const ref = deviceGroups[rack];
    if (!ref) continue; // el rack anfitrión no está en este piso
    const label = makeLabel(dev.name, floor.color,
                            { led: true, contained: dev.contained });
    const n = stacked.get(rack) || 0;
    stacked.set(rack, n + 1);
    label.scale.set(...labelScale());
    label.position.copy(ref.label.position);
    label.position.y -= TAG_DROP * (n + 1); // debajo de la principal
    label.userData.floorId = floor.id; // vista de planta: sólo su piso
    // M8: hostname en la placa secundaria — el clic en UN TAG del rack
    // abre la ficha de ESE tag (2026-12-07), no la del anfitrión.
    label.userData.hostname = dev.name;
    building.add(label);
    // meshes/tint vacíos: no hay modelo que encender en hover, pero
    // el LED de la placa sí sigue el estado de contención.
    deviceGroups[dev.name] = { meshes: [], tint: [], label, contained: !!dev.contained };
  }
}

function disposeTree(obj) {
  obj.traverse(o => {
    if (o.geometry && !o.isSprite) o.geometry.dispose();
    if (o.material) {
      for (const m of (Array.isArray(o.material) ? o.material : [o.material])) {
        m.map?.dispose();
        m.dispose();
      }
    }
  });
}

// Torre procedural → GLB: la escena se arma cargando el modelo y midiendo
// sus losas; el techo lo cierra el propio edificio.
async function build() {
  console.log("3D-Saga: Iniciando build()");
  while (building.children.length) {
    const o = building.children[0];
    building.remove(o);
    disposeTree(o);
  }
  pickables.length = 0;
  devicePickables.length = 0;
  labels.length = 0;
  Object.keys(floorGroups).forEach(k => delete floorGroups[k]);
  Object.keys(deptVisuals).forEach(k => delete deptVisuals[k]);
  Object.keys(deviceGroups).forEach(k => delete deviceGroups[k]);

  // Plantas primero (siempre): con la Y de fallback el panel, los callouts
  // y el zomeo funcionan aunque el GLB falle en cargar.
  floors.forEach((f) => {
    const g = new THREE.Group();
    g.position.set(0, SLAB_FALLBACK(f.id), 0);
    building.add(g);
    floorGroups[f.id] = g;
  });

  let model = null;
  try {
    model = (await loadGltf(MODEL_URL)).scene;
  } catch (err) {
    console.error("3D-Saga: el GLB del edificio no cargó:", err);
  }

  // Transform glb→three (validada en los visores v4/v5): grupos anidados
  // interior rot.x=−π/2 bajo exterior rot.y=π → (x,y,z) → (−x, z, y).
  if (model) {
    const giroX = new THREE.Group();
    giroX.rotation.x = -Math.PI/2;
    giroX.add(model);
    const giroY = new THREE.Group();
    giroY.rotation.y = Math.PI;
    giroY.add(giroX);
    building.add(giroY);
    building.updateMatrixWorld(true);

    // ── M7 (2026-12-07, aprobación en revisión): cuarto rack para
    // mail-gw01 ── Fila de 4 PAREJOS (se eligió sobre "extremo sin
    // mover nada"): los 3 racks del GLB corren -2.2 en X de modelo y el
    // clon del rack 03 ocupa el extremo → -6.6/-2.2/+2.2/+6.6, gap de
    // siempre (2.68), losa ±8 alcanzando (medido: racks de 1.72 de
    // ancho, 4.4 de paso). Reversión aprobada de la spec SC-006
    // (D-C3/§2): mail-gw01 entra al building-endpoints.json como
    // SRV-04. Los racks son meshes PLANOS bajo el root (sin transform,
    // geometría horneada): .clone() + renombrar 03→04 + traslado en
    // coordenadas de MUNDO, mismo precedente que los muebles de REC
    // (REC_SHIFT). world = (−x, z, y) — ver transform glb→three arriba:
    // +2.2 en mundo = -2.2 en modelo.
    const RACK_SHIFT = 2.2;
    const rackShift = (o, dx) => {
      const world = o.getWorldPosition(new THREE.Vector3());
      world.x += dx;
      o.position.copy(o.parent.worldToLocal(world));
    };
    const rack03 = [];
    model.traverse((o) => {
      const n = o.name || "";
      if (o.isMesh && (/^SRV-RACK-03-/.test(n) || /^SRV-03(-|$)/.test(n)
        || n === "SRV-CEILING-BLUE-BAR-3")) rack03.push(o);
    });
    for (const src of rack03) {
      const c = src.clone(); // copia PLANOS: sin transform que arrastrar
      c.name = src.name.replace("SRV-RACK-03-", "SRV-RACK-04-")
        .replace("SRV-03", "SRV-04")
        .replace("SRV-CEILING-BLUE-BAR-3", "SRV-CEILING-BLUE-BAR-4");
      src.parent.add(c);
      rackShift(c, -RACK_SHIFT); // x modelo +4.4 → +6.6 (extremo)
    }
    model.traverse((o) => {
      const n = o.name || "";
      if (o.isMesh && (/^SRV-RACK-0[123]-/.test(n) || /^SRV-0[123](-|$)/.test(n)
        || /^SRV-CEILING-BLUE-BAR-[123]$/.test(n))) {
        rackShift(o, RACK_SHIFT); // modelo -4.4/0/+4.4 → -6.6/-2.2/+2.2
      }
    });

    // Hitset del GLB (patrón validado en los visores): raycast solo en
    // las losas FLOOR-0X-* y en los meshes de slots; muros, mobiliario,
    // vidrios y estructura devuelven raycast nulo — los clics atraviesan
    // hasta la losa/hitbox y la oclusión por losas es natural.
    const slabs = new Map(); // floor.id → meshes de la losa (medición)
    model.traverse((o) => {
      const n = o.name || "";
      const mslab = /^FLOOR-0(\d)/.exec(n);
      if (o.isMesh && !mslab && slotIdOf(n) === null) o.raycast = () => null;
      if (o.isMesh && mslab) {
        const fid = Number(mslab[1]);
        o.userData.deptId = fid;
        if (!slabs.has(fid)) slabs.set(fid, []);
        slabs.get(fid).push(o);
        pickables.push(o); // clic en la losa/tinte/neón de borde = planta
      }
    });

    // Medición de cimas de losa (una vez, en world): la pose de zomeo y
    // los anclajes de callout salen de acá, no de constantes.
    slabs.forEach((list, fid) => {
      const bb = new THREE.Box3();
      for (const s of list) bb.expandByObject(s);
      if (!bb.isEmpty() && floorGroups[fid]) floorGroups[fid].position.y = bb.max.y;
    });

    // Hitbox de volumen por planta (la sala vieja tenía la suya): el
    // clic en el interior vacío también selecciona el piso.
    floors.forEach((floor) => {
      if (!slabs.has(floor.id)) return; // sin losa no hay volumen (deptos extra)
      const y = floorGroups[floor.id].position.y;
      const hit = new THREE.Mesh(new THREE.BoxGeometry(16, 3.25, 11),
        mat(floor.color, .5, 0, true, .015));
      hit.position.set(0, y + 1.625, 0);
      hit.material.side = THREE.DoubleSide;
      // depthWrite OFF: la caja empieza en la cima de SU losa y termina
      // en la de la de arriba — sus caras horizontales quedan exactamente
      // coplanares con los TOP-TINT de ambas, y con depthWrite el GPU
      // peleaba por el depth buffer píxel a píxel (z-fighting): el tinte
      // del suelo se recortaba en bandas y el piso se veía manchado y
      // rayado. La hitbox es sólo volumen de clic: ni el rayo de pick ni
      // la oclusión de placas (puerta CPU de envelopeBoxes) lo leen.
      hit.material.depthWrite = false;
      hit.castShadow = false;
      hit.receiveShadow = false;
      hit.userData.deptId = floor.id;
      building.add(hit);
      pickables.push(hit);
    });

    // Muebles de recepción contra el muro trasero (feedback 2026-10-17:
    // "¿corremos esos muebles un poco más contra la pared?"): el GLB los
    // hornea a ~6.7 del BACK-PANEL. El conjunto mostrador+neón+zócalo+
    // PCs+sillas — y el lounge mesa+sofás del frente — se mueve como
    // bloque, sin colisiones internas (verificado por bbox), y en
    // coordenadas de MUNDO (parent.worldToLocal): los ejes del GLB están
    // rotados (giroX/giroY: world_z = modelo_y) y o.position.z directo
    // los subiría en vertical. Antes del binding: hitboxes en su sitio.
    // 2ª vuelta (2026-10-18, "un poco más hacia el muro... quedaría
    // sillon - mesa - sillon"): REC_SHIFT pasa a -2.6 y SOFA-0 (el del
    // extremo +x) cruza LOUNGE_SOFA_DX al lado -x, quedando espejo de
    // SOFA-1 respecto al centro de la mesa (x 0): gaps de 0.87 a cada
    // lado. Traslado puro — sin rotar: ambos sofás siguen mirando al
    // mostrador (-z), como en la fila original. REC_SHIFT es la constante
    // de módulo (la comparten los muebles y las placas de REC).
    const LOUNGE_SOFA_DX = -5; // SOFA-0: de x 2.62..3.58 a x -2.38..-1.42
    model.updateMatrixWorld(true);
    const recDelta = new THREE.Vector3(0, 0, REC_SHIFT);
    model.traverse((o) => {
      if (!o.isMesh
        || !/^(RECEPTION-COUNTER|REC-PC-|RECEPTION-CHAIR-|LOUNGE-)/.test(o.name || "")) return;
      const world = o.getWorldPosition(new THREE.Vector3()).add(recDelta);
      if (/^LOUNGE-SOFA-0/.test(o.name)) world.x += LOUNGE_SOFA_DX;
      o.position.copy(o.parent.worldToLocal(world));
    });

    // Índice slot→meshes del modelo y binding devices↔slots.
    const slotMeshes = new Map(SLOT_IDS.map((id) => [id, new Set()]));
    model.traverse((o) => {
      if (!o.name) return;
      const id = slotIdOf(o.name);
      if (!id) return;
      if (o.isMesh) slotMeshes.get(id).add(o);
      else o.traverse((c) => { if (c.isMesh) slotMeshes.get(id).add(c); });
    });
    floors.forEach((floor) => bindFloorDevices(floor, slotMeshes));

    // glowMats (respiración): luces de techo (CEILING-LIGHT-*) y barras
    // de racks (SRV-*); la intensidad base se guarda en userData.gi0
    // una sola vez (dedup por material). Sin CEILING-LIGHT las 20 luces
    // quedaban muertas. Las bandas de losa (FLOOR-0X-*) ya NO respiran
    // (2026-10-18): se les cae el push más abajo y quedan fijas.
    model.traverse((o) => {
      if (!o.isMesh) return;
      const n = o.name || "";
      if (!/^FLOOR-0\d|^CEILING-LIGHT/.test(n) && !n.startsWith("SRV-")) return;
      // Material PROPIO por malla glow (2026-10-17): la respiración
      // nunca debe tocar a un vecino que comparta material —
      // WALL-SCREEN-Lx comparte con las luces de techo e
      // IT-NETWORK-LED con las barras SRV (las pantallas se veían
      // parpadear con la emissive ajena). Los equipos (SRV-*) ya clonó
      // bindSlot y su color lo pinta la contención: en ellos respira
      // solo la intensidad.
      const device = !!o.userData.hostname;
      if (!device) o.material = Array.isArray(o.material) ? o.material.map((m) => m.clone()) : o.material.clone();
      for (const m of mats(o)) {
        if (!m.emissive || m.emissive.r + m.emissive.g + m.emissive.b <= 0) continue;
        // Las bandas de losa (FLOOR-0X-*-NEON, "las lineas" de colores)
        // ya NO respiran (2026-10: "estas lineas ya no tengan esa
        // animacion de luces"): quedan fijas a su intensidad y color
        // base — el clone de arriba se mantiene por si comparten
        // material. La respiración queda en CEILING-LIGHT y SRV.
        if (/^FLOOR-0\d/.test(n)) continue;
        if (m.userData.gi0 === undefined) {
          m.userData.gi0 = m.emissiveIntensity;
          m.userData.gcol = !device;      // el color del equipo es del tinte
          if (!device) m.userData.gc0 = m.color.clone();
          glowMats.push(m);
        }
      }
    });

    // Envoltura opaca del edificio — los ÚNICOS cuerpos que pueden
    // ocultar una placa (las evalúa updateLabelOcclusion por rayo):
    // muro trasero (BACK-PANEL y su cara interior), lateral izquierdo
    // (LEFT-PANEL) y azotea (ROOF-*). El lado derecho es vidrio — se
    // ve a través, honesto — y la fachada frontal está abierta. Cajas
    // unión por cara en coordenadas mundo (matrices ya actualizadas).
    // 2026-10-18: a esa envoltura se suman las LOSAS de cada piso
    // (feedback: "los nombres se ven incluso cuando el piso superior
    // los tapa, menos el techo"). Unión por piso con las mismas
    // matrices world que la medición de cimas — mismo build. El rayo
    // por la fachada abierta a la altura de la placa no cruza ninguna
    // caja (losas horizontales, placas sobre la suya), así que la
    // legibilidad frontal previa queda intacta.
    envelopeBoxes.length = 0;
    const caraBack = new THREE.Box3(), caraLeft = new THREE.Box3(), caraRoof = new THREE.Box3();
    model.traverse((o) => {
      if (!o.isMesh) return;
      const n = o.name || "";
      if (/^BACK-(INNER-)?PANEL/.test(n)) caraBack.expandByObject(o);
      else if (/^LEFT-PANEL/.test(n)) caraLeft.expandByObject(o);
      else if (/^ROOF-/.test(n)) caraRoof.expandByObject(o);
    });
    envelopeBoxes.push(caraBack, caraLeft, caraRoof);
    for (const list of slabs.values()) {
      const losa = new THREE.Box3();
      for (const s of list) losa.expandByObject(s);
      if (!losa.isEmpty()) envelopeBoxes.push(losa);
    }
  }

  buildCallouts(); // carteles laterales con línea puntero + LED
}

function clearCallouts() {
  while (calloutGroup.children.length) {
    const o = calloutGroup.children[0];
    calloutGroup.remove(o);
    disposeTree(o);
  }
  callouts.length = 0;
  calloutSprites.length = 0;
}

// Textos del edificio en el idioma activo (sin dict, la clave).
const obT = (k, p) => (window.SOCi18n ? window.SOCi18n.t(k, p) : k);
const unitOf = (isServer) => obT(isServer ? "org.b.servers" : "org.b.endpoints");

// Sub-linea del callout: fórmula congelada (spec §6/§2 containment).
function calloutSub(floor) {
  const n = floor.devices.length;
  const x = floor.devices.filter(d => d.contained).length;
  const unit = unitOf(floor.isServer);
  if (n === 0) return `0 ${unit} · ${obT("org.b.nodevices")}`;
  if (x === 0) return `${n} ${unit} · ${obT("org.b.ok")}`;
  return `${n} ${unit} · ${obT("org.b.isolated", { n: x })} · ${n - x} ${obT("org.b.ok")}`;
}

// Fragmento del sub a pintar en rojo ("X AISLADO") o "" si no hay.
function calloutRed(floor) {
  const x = floor.devices.filter(d => d.contained).length;
  return x > 0 ? obT("org.b.isolated", { n: x }) : "";
}

// Cinta del puntero (2026-10-17, "okey dale"): THREE.Line de 1px se
// veía punteada a distancia (aliasing — linewidth es ignorado por
// Three). Malla de 2 vértices por punto (izq/der del eje) cuya
// perpendicular en pantalla se recoloca cada frame: ~2px estables,
// billboard sobre su eje, HUD puro (depthTest false, renderOrder 40).
const _ribDir = new THREE.Vector3(), _ribPerp = new THREE.Vector3(),
  _ribP = new THREE.Vector3(), _ribCam = new THREE.Vector3(),
  _ribUp = new THREE.Vector3(0, 1, 0), _ribAlt = new THREE.Vector3(1, 0, 0);
function makePointerLine(color) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(CALL_NPTS * 6), 3));
  const idx = [];
  for (let k = 0; k < CALL_NPTS - 1; k++) {
    const o = k * 2;
    idx.push(o, o + 1, o + 2, o + 1, o + 3, o + 2);
  }
  g.setIndex(idx);
  const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({
    color, transparent: true, opacity: 0, depthTest: false, side: THREE.DoubleSide }));
  m.renderOrder = 40;
  m.frustumCulled = false; // la geometría se muta por frame: sin culling
  return m;
}

function buildCallouts() {
  clearCallouts();
  floors.forEach((f, i) => {
    const side = i % 2 === 0 ? 1 : -1; // pares a la derecha, impares a la izquierda
    const y = floorGroups[f.id] ? floorGroups[f.id].position.y : SLAB_FALLBACK(i);
    // Anclas sobre la fachada del GLB: la losa llega a x=±8 y el neón
    // lateral pega en 8.06; el cartel flota a ±13.4, limpio de la azotea.
    const a = new THREE.Vector3(side*8.06, y + 2.2, 5.45); // enganche en la piel del edificio
    const b = new THREE.Vector3(side*13.4, y + 3.0, 5.0);  // centro del cartel flotante
    const sprite = makeCallout(f.name, calloutSub(f), f.color, calloutRed(f));
    sprite.position.copy(b);
    sprite.renderOrder = 30; // HUD: por encima de las placas (20), bajo halo/línea (40)
    sprite.userData.calloutDept = f.id;
    calloutGroup.add(sprite);
    calloutSprites.push(sprite);
    // El brillo vive EN EL CARTEL (halo suave pulsante detrás) — el
    // punto LED suelto en la esquina se veía desprolijo, fuera.
    const halo = makeGlow(f.color);
    halo.position.copy(b);
    halo.scale.set(6.7,3.3,1);
    halo.material.opacity = .14;
    halo.renderOrder = 40;
    calloutGroup.add(halo);
    // cinta puntero A→borde del cartel (la perpendicular en pantalla se
    // recoloca cada frame — ver updateCallouts)
    const line = makePointerLine(f.color);
    line.geometry.setDrawRange(0, 0);
    calloutGroup.add(line);
    callouts.push({ line, halo, sprite, a });
    if (deptVisuals[f.id]) {
      deptVisuals[f.id].callout = sprite;
      deptVisuals[f.id].line = line;
      deptVisuals[f.id].halo = halo;
    }
  });
}

// Regenera SOLO el cartel de una planta (textura nueva, misma posición):
// el resto de la escena queda intacto — sin reconstruir nada.
function rebuildCallout(floor) {
  const ref = deptVisuals[floor.id];
  if (!ref || !ref.callout) return;
  const old = ref.callout;
  const sprite = makeCallout(floor.name, calloutSub(floor), floor.color, calloutRed(floor));
  sprite.position.copy(old.position);
  sprite.renderOrder = 30; // igual que en buildCallouts
  sprite.userData.calloutDept = floor.id;
  const si = calloutSprites.indexOf(old);
  if (si >= 0) calloutSprites[si] = sprite;
  const co = callouts.find(c => c.sprite === old);
  if (co) co.sprite = sprite;
  calloutGroup.remove(old);
  disposeTree(old); // libera textura+material del cartel viejo
  calloutGroup.add(sprite);
  ref.callout = sprite;
}

// Contención en vivo (la llama shell.js tras confirmar el servidor):
// marca el device, tiñe el modelo, recompone el cartel y repinta el
// panel — SIN reconstruir la escena.
export function updateContainment(hostname, contained) {
  const floor = floors.find(f => f.devices.some(d => d.name === hostname));
  if (!floor) return;
  const dev = floor.devices.find(d => d.name === hostname);
  dev.contained = !!contained;
  const ref = deviceGroups[hostname];
  if (ref) ref.contained = !!contained;
  if (ref && ref.tint) {
    // Los colores originales viven en userData (c0/e0): el tinte de
    // contención es reversible sin conocer el material del modelo.
    for (const m of ref.tint) {
      m.color.set(contained ? ISOLATED : m.userData.c0);
      if (m.emissive) m.emissive.set(contained ? CONTAINED_E : eRest(m, hostname));
    }
  }
  if (ref && ref.label) { // el LED de la placa pasa a rojo sin reconstruir
    ref.label.userData.label.contained = !!contained;
    paintLabel(ref.label.userData.label);
  }
  rebuildCallout(floor);
  renderPanel();
}

// Los rótulos de endpoints son HUD puro desde el cambio de contrato
// (2026-10-17, "los nombres deben verse SIEMPRE"): antes updateLabels()
// los limitaba a la banda frontal de la cámara (v.z .47–.54) y al orbitar
// desaparecían. El sprite nace visible y así se queda en todo ángulo.

// Respiración de neones de losa y barras de racks: ±18% sobre la
// intensidad base del material (userData.gi0) a ω 2.85 — congelado del
// visor aprobado. Solo corre con stage con tamaño (animate la llama
// después del gate); sin GLB la lista está vacía y no hace nada.
function updateGlow(t) {
  const f = 0.82 + 0.18 * Math.sin(t * 2.85);
  for (const m of glowMats) {
    m.emissiveIntensity = m.userData.gi0 * f;
    if (m.userData.gcol) { // el color base respira también: la
      const c = m.userData.gc0; // emissive es ~solo la mitad del brillo
      m.color.setRGB(c.r * f, c.g * f, c.b * f); // de la banda (albedo iluminado)
    }
  }
}

// Borde del cartel en dirección a la torre. El cartel es un sprite que
// SIEMPRE mira a la cámara, así que el borde se resuelve EN PANTALLA:
// dirección NDC centro→ancla, caminado hasta el rectángulo del cartel
// (hw/hh convertidos a NDC con fov, aspecto y profundidad del centro) y
// unproject a la profundidad del centro → el final cae EXACTO sobre el
// borde visible, en cualquier ángulo. (Cortar un rayo 3D "centro→ancla"
// contra el plano del cartel no sirve: el rayo se sale del plano ya de
// entrada y el punto resultante caía dentro/fuera del cartel a la deriva.)
function cardEdgePoint(card, anchor) {
  // El ancla es un THREE.Vector3 (c.a): se proyecta DIRECTO. La vieja
  // rama `anchor.position ? ...` era código muerto (Vector3 no tiene
  // .position) y devolvía siempre el centro del cartel.
  const cN = card.position.clone().project(camera), aN = anchor.clone().project(camera);
  const su = aN.x - cN.x, sv = aN.y - cN.y;
  // Defensa: con aspecto NaN la proyección devuelve NaN y la guarda de
  // "chiquitos" de abajo no lo atrapa (NaN < 1e-5 es false) → s=Infinity
  // → e=NaN. Raíz corregida al crear la cámara; esto es el seguro.
  if (!Number.isFinite(su) || !Number.isFinite(sv)) return card.position.clone();
  if (Math.abs(su) < 1e-5 && Math.abs(sv) < 1e-5) return card.position.clone(); // ancla clavada tras el centro
  const dir = camera.getWorldDirection(new THREE.Vector3());
  const Z = new THREE.Vector3().subVectors(card.position, camera.position).dot(dir);
  if (!(Z > .1)) return card.position.clone(); // cartel a la espalda de la cámara
  const T = Math.tan(camera.fov * Math.PI / 360), A = camera.aspect || 1;
  // Borde PINTADO del recuadro: roundRect(6,6,500,212) sobre 512×224 →
  // el centro del trazo de 5px queda a .9766/.9464 de los semiejes del
  // lienzo. Sin solape hacia adentro: la cinta es HUD y se dibuja por
  // ENCIMA del cartel — cualquier mordida se vería.
  const hwN = (card.scale.x / 2) * .9766 / (T * A * Z), hhN = (card.scale.y / 2) * .9464 / (T * Z); // semiejes del recuadro en NDC
  const s = Math.min(Math.abs(su) > 1e-5 ? hwN / Math.abs(su) : Infinity,
    Math.abs(sv) > 1e-5 ? hhN / Math.abs(sv) : Infinity);
  return new THREE.Vector3(cN.x + su * s, cN.y + sv * s, cN.z).unproject(camera);
}

// Motor de la animación b+a: trazo escalonado de abajo hacia arriba
// (0.14s de desfase, 0.7s de dibujo) + halo pulsante del cartel (~2.2s)
function updateCallouts(t) {
  camera.updateMatrixWorld();
  callouts.forEach((c, i) => {
    const local = t - i * .14, p = Math.min(1, Math.max(0, local / .7));
    const on = hoverFloor === c.sprite.userData.calloutDept;
    // trazo ancla→borde: la cinta se rellena por frame (2 vértices por
    // punto, perpendicular en pantalla — ~3px en cualquier zoom)
    const e = cardEdgePoint(c.sprite, c.a);
    _ribDir.subVectors(e, c.a);
    _ribDir.divideScalar(_ribDir.length() || 1);
    _ribPerp.crossVectors(_ribDir, _ribCam.subVectors(camera.position, c.a));
    if (_ribPerp.lengthSq() < 1e-10) _ribPerp.crossVectors(_ribDir, _ribUp); // eje a cámara
    if (_ribPerp.lengthSq() < 1e-10) _ribPerp.copy(_ribAlt);                 // degenerado
    _ribPerp.normalize().multiplyScalar(LINE_HW);
    const pos = c.line.geometry.attributes.position;
    for (let k = 0; k < CALL_NPTS; k++) {
      const f = k / (CALL_NPTS - 1);
      _ribP.set(c.a.x + (e.x - c.a.x) * f, c.a.y + (e.y - c.a.y) * f, c.a.z + (e.z - c.a.z) * f);
      pos.setXYZ(k * 2, _ribP.x - _ribPerp.x, _ribP.y - _ribPerp.y, _ribP.z - _ribPerp.z);
      pos.setXYZ(k * 2 + 1, _ribP.x + _ribPerp.x, _ribP.y + _ribPerp.y, _ribP.z + _ribPerp.z);
    }
    pos.needsUpdate = true;
    c.line.geometry.setDrawRange(0, Math.round(p * (CALL_NPTS - 1)) * 6);
    c.line.material.opacity = (on ? 1 : (hoverFloor !== null ? .3 : .85)) * p;
    // el cartel brilla: halo suave con pulso lento (~2.2s)
    c.halo.material.opacity = ((on ? .30 : .15) + (on ? .06 : .08) * Math.sin(local * 2.85)) * Math.min(1, p * 2);
  });
}

// Hover de equipo (inversión pedida 2026-10-18): ENCENDER = devolver
// e0 (el color natural de la pantalla — antes el tinte gris HOVER_E se
// leía como apagarla); REPOSO = eRest (apagada, salvo que el equipo
// esté SELECCIONADO con la ficha abierta — 2026-11-12: queda con el
// monitor encendido como indicador de "este es el elegido"). Los
// materiales sin glow propio siguen con HOVER_E como feedback, y el
// tinte de contención manda al salir (prioridad: hover > contención >
// selección > apagado).
function setHoverGlow(hostname, on) {
  const ref = deviceGroups[hostname];
  if (!ref) return;
  for (const o of ref.meshes) {
    for (const m of mats(o)) {
      if (!m.emissive) continue;
      const e0 = m.userData.e0;
      const scr = e0.r + e0.g + e0.b > 0; // material con glow "de pantalla"
      m.emissive.copy(on
        ? (scr ? e0 : HOVER_E)
        : (ref.contained ? CONTAINED_E : eRest(m, hostname)));
      if (scr) {
        // eiFor lleva la salida al OBJETIVO del estado (hover o
        // selección) con el color del depto que sea — era un
        // multiplicador fijo y el color más oscuro (RRHH .37) no
        // cruzaba el umbral .85 del bloom: "prendido sin brillar".
        // La contención manda sobre la selección (prioridad: hover >
        // contención > selección > apagado).
        const sel = !ref.contained && hostname === selectedDev;
        m.emissiveIntensity = on
          ? eiFor(m, HOVER_EI)
          : (sel ? eiFor(m, SEL_EI) : m.userData.ei0);
      }
    }
  }
}

// M9 (2026-12-07, pedido en revisión): la placa bajo el cursor BRILLA —
// "para saber cuál estoy marcando", sobre todo en los racks con 2 o 3
// tags apilados. Las placas secundarias NO tienen meshes (meshes: []
// desde M6), así que setHoverGlow no les llega: el resaltado vive en el
// SPRITE. Color >1 pinta los píxeles por encima del umbral de bloom
// (.85) → halo del color de la placa; escala ×1.07 da el relieve. s0
// guarda la escala base (labelScale() difiere por piso) para restaurar
// al salir; el guard `!s0` evita guardar ya-escalada en un doble on.
function setLabelHover(label, on) {
  if (on) {
    if (!label.userData.s0) label.userData.s0 = label.scale.clone();
    label.scale.multiplyScalar(1.07);
    label.material.color.setRGB(2.1, 2.1, 2.1);
  } else {
    if (label.userData.s0) { label.scale.copy(label.userData.s0); label.userData.s0 = null; }
    label.material.color.setRGB(1, 1, 1);
  }
}

// Selección persistente (shell.js la llama al abrir/cerrar la ficha de
// un equipo): repinta el anterior (vuelve a su reposo) y enciende el
// nuevo con su color natural — sin reconstruir la escena. El hover del
// frame siguiente le sigue ganando en brillo (×2.2) y la contención,
// en color.
export function setDeviceSelection(hostname) {
  if (hostname === selectedDev) return;
  const prev = selectedDev;
  selectedDev = hostname || null;
  if (prev && prev !== selectedDev) setHoverGlow(prev, false);
  if (selectedDev) setHoverGlow(selectedDev, false); // false → rama eRest (selección)
}

// Aplica el tamaño del stage a renderer/composer/cámara una sola vez por
// cambio (dirty-check). El RO de abajo lo dispara al redimensionar y
// animate() también lo llama, porque el composer nace en 0×0 (initBuilding
// corre con la sección oculta: go() awaits openOrg antes de desocultar) y
// el RO entrega recién al final del frame — sin este guard, GL tira
// "Framebuffer incomplete: zero size" en los primeros frames renderizados.
function syncSize(w, h) {
  if (w === sizedW && h === sizedH) return;
  sizedW = w; sizedH = h;
  renderer.setSize(w, h);
  composer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}

function animate() {
  requestAnimationFrame(animate);
  const w = stage.clientWidth, h = stage.clientHeight;
  if (!w || !h) return;
  syncSize(w, h);
  controls.update();
  updateCallouts((performance.now() - calloutAnimStart) / 1000);
  // reloj PROPIO: el retrazo del Esc no debe reiniciar la fase de la
  // respiración (saltaba el brillo de todos los neones al volver)
  updateGlow(performance.now() / 1000);
  updateLabelOcclusion();

  raycaster.setFromCamera(pointer, camera);
  // M9: la placa bajo el cursor gana sobre el mesh (misma prioridad que
  // el clic, M8) — sólo visibles con hostname: updateLabelOcclusion
  // oculta con visible=false y el Raycaster no salta invisibles.
  const hitLab = raycaster.intersectObjects(labels, false)
    .find((h) => h.object.visible && h.object.userData.hostname);
  const lab = hitLab ? hitLab.object : null;
  if (lab !== lastHoverLabel) {
    if (lastHoverLabel) setLabelHover(lastHoverLabel, false);
    lastHoverLabel = lab;
    if (lab) setLabelHover(lab, true);
  }
  // cursor: placa o losa/cartel del piso (desde M9 animate también
  // manda; dirty-check para no pelear con los writes de pointermove)
  const wantCur = lab || hoverFloor !== null ? "pointer" : "";
  if (canvas.style.cursor !== wantCur) canvas.style.cursor = wantCur;

  const hit = raycaster.intersectObjects(devicePickables, true)[0];

  if (lastHovered) { setHoverGlow(lastHovered, false); lastHovered = null; }

  // host bajo el cursor: la placa MANDA (una tag secundaria sin meshes
  // deja el rack apagado — el resaltado es de la TAG, no del anfitrión)
  let host = lab ? lab.userData.hostname : null;
  if (!host && hit) {
    let g = hit.object;
    while (g && !g.userData.hostname) g = g.parent;
    host = g ? g.userData.hostname : null;
  }
  if (host) { lastHovered = host; setHoverGlow(lastHovered, true); }
  composer.render();
}

// Cámara animada (650ms, ease-out cúbico) entre poses congeladas.
function animateCamera(position, target) {
  const fromP = camera.position.clone(), fromT = controls.target.clone(),
    toP = new THREE.Vector3(...position), toT = new THREE.Vector3(...target),
    start = performance.now(), duration = 650;
  function step(now) {
    const t = Math.min(1, (now - start) / duration), e = 1 - Math.pow(1 - t, 3);
    camera.position.lerpVectors(fromP, toP, e);
    controls.target.lerpVectors(fromT, toT, e);
    if (t < 1) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
}

function enterDept(id, reframe = true) {
  const cambia = selected !== id;
  selected = id;
  calloutGroup.visible = false; // sin carteles en interior
  const g = floorGroups[id];
  // M8: re-animar sólo si el piso CAMBIA (o si lo pide el caller). Antes
  // cada clic en un tag del mismo rack te devolvía a la pose canónica en
  // 650ms — con 2-3 tags apilados, clicabas uno y el siguiente quedaba en
  // otras coordenadas (medido en vivo: el rayo aún pegaba el mesh del
  // rack, pero las placas pequeñas ya no estaban ahí).
  if (g && (reframe || cambia)) {
    const p = new THREE.Vector3();
    g.getWorldPosition(p);
    animateCamera([0,p.y+4.4,13.5],[0,p.y+1.5,0]); // frente al piso, encuadre completo
  }
  renderPanel();
  // Cambiar de depto deja la ficha vieja (mostraba un equipo del piso
  // anterior): cerrarla. Si el piso no cambia —clic en otro endpoint del
  // mismo depto— la ficha la reemplaza onDeviceOpen, sin parpadeo.
  if (cambia && onNavigate) onNavigate();
}

function overview() {
  selected = null;
  calloutGroup.visible = true;
  calloutAnimStart = performance.now(); // (re)traza las líneas
  animateCamera([17,16,26],[0,8.4,1.5]);
  renderPanel();
  // "Vista general" sale de TODO: además del panel, cierra la ficha si
  // quedó abierta (showBuildingView es idempotente).
  if (onNavigate) onNavigate();
}

// Hover: ilumina el cartel de la planta al pasar sobre él (la sala ya no
// tiene aristas propias que recolar — el modelo lleva su paleta).
function applyHover() {
  floors.forEach((f) => {
    const v = deptVisuals[f.id];
    if (!v) return;
    const on = hoverFloor === f.id;
    if (v.callout) {
      v.callout.scale.set(on ? 4.9 : 4.6, on ? 2.14 : 2, 1);
      v.callout.material.opacity = hoverFloor !== null ? (on ? 1 : .72) : .95;
    }
    if (v.halo) v.halo.scale.set(on ? 7.3 : 6.7, on ? 3.7 : 3.3, 1);
  });
}

function pickDept(e) {
  const r = canvas.getBoundingClientRect();
  pointer.x = ((e.clientX - r.left) / r.width) * 2 - 1;
  pointer.y = -((e.clientY - r.top) / r.height) * 2 + 1;
  raycaster.setFromCamera(pointer, camera);
  const hc = raycaster.intersectObjects(calloutSprites, false)[0];
  if (hc) return hc.object.userData.calloutDept;
  const hp = raycaster.intersectObjects(pickables, false)[0];
  return hp ? hp.object.userData.deptId : null;
}

// Clic ≠ arrastre: OrbitControls rota con pointerdown+movimiento, así que
// entrar a un departamento recién en pointerup y solo si el puntero se
// movió menos de 6px — si no, "rotar la vista" zomeaba sin querer cada vez
// que el arranque caía sobre una sala.
function wireInteraction() {
  let downX = 0, downY = 0;
  canvas.addEventListener("pointerdown", e => { downX = e.clientX; downY = e.clientY; });
  canvas.addEventListener("pointerup", e => {
    if (Math.hypot(e.clientX - downX, e.clientY - downY) > 6) return; // arrastre
    const r = canvas.getBoundingClientRect();
    pointer.x = ((e.clientX - r.left) / r.width) * 2 - 1;
    pointer.y = -((e.clientY - r.top) / r.height) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);

    // 0. Prioridad HUD (M8): las placas son sprites con depthTest:false
    // — se dibujan ENCIMA del rack, así que si el rayo toca una placa
    // VISIBLE, esa es la que se selecciona. Sin este paso, en un rack
    // compartido (SRV-03 + APP-02 + FILE-01) el rayo atravesaba la
    // placa secundaria y golpeaba el mesh anfitrión: sólo abría la
    // ficha del anfitrión y había que abrir la otra desde la lista.
    // Ojo: meter las placas en devicePickables NO basta — el centro
    // del sprite está dentro del rack (más lejos que su cara frontal)
    // y el orden por distancia daría siempre ganador al mesh.
    // updateLabelOcclusion oculta con visible=false (otros pisos /
    // tapadas por la envoltura) y el Raycaster NO salta invisibles
    // (three.module.js: intersectObject), así que el filtro va acá.
    const hitLab = raycaster.intersectObjects(labels, false)
      .find((h) => h.object.visible && h.object.userData.hostname);
    if (hitLab) {
      const host = hitLab.object.userData.hostname;
      const floor = floors.find((f) => f.devices.some((d) => d.name === host));
      if (floor) enterDept(floor.id, false); // M8: sin reframe en el mismo piso
      onDeviceOpen(host);
      return;
    }

    // 1. Prioridad: slots con hostname (zoom a SU piso + ficha)
    const hitDev = raycaster.intersectObjects(devicePickables, true)[0];
    if (hitDev) {
      let targetG = hitDev.object;
      while (targetG && !targetG.userData.hostname) targetG = targetG.parent;
      if (targetG && targetG.userData.hostname) {
        const host = targetG.userData.hostname;
        // Click directo en endpoint = zomeo a SU piso (2026-10-18: "si
        // hago click en un endpoint de rrhh, zoom al piso donde esta") —
        // antes solo abría la ficha y la camara no se movia. La ficha
        // sigue abriendose: renderDeviceDetail es async y pinta encima
        // del panel del depto que deja enterDept.
        const floor = floors.find((f) => f.devices.some((d) => d.name === host));
        if (floor) enterDept(floor.id, false); // M8: sin reframe en el mismo piso
        onDeviceOpen(host);
        return;
      }
    }

    // 2. Carteles HUD o Hitboxes/losas de planta (zoom al depto)
    const hitC = raycaster.intersectObjects(calloutSprites, false)[0];
    const hit = raycaster.intersectObjects(pickables, false)[0];
    const target = hitC && (!hit || hitC.distance < hit.distance) ? hitC.object : (hit ? hit.object : null);
    if (target) enterDept(target.userData.calloutDept ?? target.userData.deptId);
  });
  canvas.addEventListener("pointermove", e => {
    const id = pickDept(e);
    if (id !== hoverFloor) { hoverFloor = id; canvas.style.cursor = id !== null ? "pointer" : ""; applyHover(); }
  });
  canvas.addEventListener("pointerleave", () => {
    if (hoverFloor !== null) { hoverFloor = null; applyHover(); }
    canvas.style.cursor = "";
    // M9: sin cursor en el canvas no hay placa/mesh bajo el mouse —
    // rayo fuera de NDC para que animate() no re-aplique el glow con la
    // última posición (la placa quedaba encendida sobre el panel).
    pointer.set(2, 2);
  });
}

// Cambio de idioma: carteles (textura nueva por planta) y panel se
// regeneran con los textos nuevos; la escena no se reconstruye.
document.addEventListener("soc-lang", () => {
  if (!floors || !floors.length) return;
  floors.forEach((f) => rebuildCallout(f));
  renderPanel();
});

// Panel lateral: navegación pura (spec §7) — el prototipo tenía CRUD acá.
// Re-invocable desde cualquier transición; jamás innerHTML (textContent).
function renderPanel() {
  if (!panel) return;
  panel.textContent = "";
  const f = floors.find(x => x.id === selected);
  if (!f) {
    const h = document.createElement("h3");
    h.className = "org-3d-title";
    h.textContent = window.SOCi18n ? window.SOCi18n.t("org.departments") : "org.departments";
    h.dataset.i18n = "org.departments";
    panel.appendChild(h);
    for (const dept of floors) {
      const b = document.createElement("button");
      b.className = "org-3d-dept";
      b.dataset.dept = String(dept.id);
      // Color del depto: el mismo FLOOR_PALETTE que su callout en el
      // edificio — fila y cartel hablan igual (rediseño 2026-12-04).
      b.style.setProperty("--dept", dept.color);
      const unit = unitOf(dept.isServer);
      const aislados = dept.devices.filter(x => x.contained).length;
      const name = document.createElement("span");
      name.className = "org-3d-name";
      name.textContent = dept.name;
      const qty = document.createElement("span");
      qty.className = "org-3d-qty";
      qty.textContent = `${dept.devices.length} ${unit}`;
      const state = document.createElement("span");
      if (aislados > 0) {
        state.textContent = obT("org.b.isolated", { n: aislados }); // rojo vía CSS (.org-3d-state-crit)
        state.className = "org-3d-state-crit";
      } else if (dept.devices.length === 0) {
        // Recepción es planta 0 del edificio sin devices en el escenario
        // ("integrar ahora, datos después"): no mandar "OPERATIVO" con 0.
        // Pendiente de integrar = mismo rojo que un aislado (LED is-crit,
        // diseño aprobado 2026-12-04).
        state.textContent = obT("org.b.nodevices");
        state.className = "org-3d-state-crit";
      } else {
        state.textContent = obT("org.b.ok");
        state.className = "org-3d-state";
      }
      // LED de estado: el punto que makeLabel dibuja en los callouts,
      // ahora en la fila. aria-hidden: el texto ya dice el estado.
      const led = document.createElement("span");
      led.className = "org-3d-led " +
        (state.className === "org-3d-state" ? "is-ok" : "is-crit");
      led.setAttribute("aria-hidden", "true");
      state.prepend(led);
      b.append(name, qty, state);
      panel.appendChild(b);
    }
    return;
  }
  const h = document.createElement("h3");
  h.className = "org-3d-title";
  h.textContent = f.name;
  panel.appendChild(h);
  if (f.devices.length > DESK_CAP) {
    const chip = document.createElement("p");
    chip.className = "org-3d-chip";
    chip.textContent = `+${f.devices.length - DESK_CAP} EN EL PANEL`;
    panel.appendChild(chip);
  }
  const list = document.createElement("div");
  list.className = "org-3d-hosts";
  if (f.devices.length === 0) {
    const empty = document.createElement("p");
    empty.className = "org-empty";
    empty.textContent = window.SOCi18n ? window.SOCi18n.t("org.dept.empty") : "org.dept.empty";
    empty.dataset.i18n = "org.dept.empty";
    list.appendChild(empty);
  }
  for (const d of f.devices) {
    const row = document.createElement("button");
    row.className = d.contained ? "org-host-row contained" : "org-host-row";
    row.dataset.hostname = d.name;
    row.textContent = d.name;
    list.appendChild(row);
  }
  panel.appendChild(list);
  const back = document.createElement("button");
  back.className = "small ghost org-3d-back";
  back.dataset.overview = "1";
  back.textContent = window.SOCi18n ? window.SOCi18n.t("mob.overview") : "mob.overview";
  back.dataset.i18n = "mob.overview";
  panel.appendChild(back);
}

// Un solo listener delegado en el panel (dept / hostname / overview).
function wirePanel() {
  if (!panel) return;
  panel.addEventListener("click", (ev) => {
    const el = ev.target;
    if (!el || !el.closest) return;
    const dept = el.closest("[data-dept]");
    if (dept) { enterDept(Number(dept.dataset.dept)); return; }
    const host = el.closest("[data-hostname]");
    if (host) { if (onDeviceOpen) onDeviceOpen(host.dataset.hostname); return; }
    const back = el.closest("[data-overview]");
    if (back) overview();
  });
}

// ── Punto de entrada (lo llama shell.js al abrir la sección) ────────
export function initBuilding(opts) {
  if (renderer) return; // singleton: la escena ya vive en el stage
  stage = opts.stage;
  panel = opts.panel;
  onDeviceOpen = opts.onDeviceOpen;
  onNavigate = opts.onNavigate;
  floors = groupFloors(opts.devices || []);

  canvas = document.createElement("canvas");
  canvas.setAttribute("aria-label", window.SOCi18n ? window.SOCi18n.t("org.building.aria") : "org.building.aria");
  canvas.dataset.i18nAria = "org.building.aria";
  stage.appendChild(canvas);

  // Táctil (Android): GPU móvil. Por defecto «Ahorro»: menos píxeles (1.5) y
  // bloom más flojo (.35); «Alto» (Opciones → Gráficos de la organización)
  // vuelve a 2 y .6. En escritorio siempre 2 y .6: ni se lee la preferencia.
  // mobile.js pone is-touch en <head>, antes de que este módulo se importe.
  const isTouch = document.documentElement.classList.contains("is-touch");
  const gfxSaving = () => {
    if (!isTouch) return false;
    try { return localStorage.getItem("soc-org-gfx") !== "alto"; }
    catch (e) { return true; }
  };
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, gfxSaving() ? 1.5 : 2));
  renderer.setSize(stage.clientWidth, stage.clientHeight);
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  scene = new THREE.Scene();
  // Niebla recalibrada al AABB del edificio nuevo (18 de ancho, 17.8 de
  // alto, fondo a z=−7): la vieja (26, 64) lavaba la vista general.
  scene.fog = new THREE.Fog(0x07111d, 42, 95);

  // Escenario posiblemente en 0×0 al construir (sección todavía oculta):
  // 0/0 daría aspecto NaN, y cardEdgePoint lo propagaría a los 25 vértices
  // de cada línea puntero (ver test "aspecto nunca 0/0"). Fallback a 1 —
  // la ResizeObserver de abajo lo corrige en cuanto hay tamaño real.
  const a0 = stage.clientWidth && stage.clientHeight ? stage.clientWidth / stage.clientHeight : 1;
  camera = new THREE.PerspectiveCamera(42, a0, .1, 150);
  camera.position.set(17, 16, 26); // pose de vista general del edificio nuevo

  controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = .09;
  controls.target.set(0, 8.4, 1.5);
  controls.maxPolarAngle = Math.PI * .49;
  controls.minDistance = 7;
  controls.maxDistance = 38;
  controls.zoomSpeed = .5; // rueda suave: sin esto, dos tics ya atravesaban la pared

  // Luces del visor aprobado (v5): hemisférica fría + clave blanca; la
  // fill cian de la torre se queda como relleno del corte — corregida
  // el 2026-10-18 ("suavizalo"): z 4→3 e i 35→22, porque a z=4/i=35
  // quemaba las columnas del esquina oeste y dejaba un cuadradito
  // blanquecino (la tira pasó de lum 141 a ~100; interior intacto).
  scene.add(new THREE.HemisphereLight(0x9bdcff, 0x101827, 1.6));
  const key = new THREE.DirectionalLight(0xffffff, 1.8);
  key.position.set(12, 18, 12);
  scene.add(key);
  const fill = new THREE.PointLight(0x18bfff, 22, 30);
  fill.position.set(-7, 7, 3);
  scene.add(fill);

  // Cadena de bloom (params del visor aprobado): RenderPass →
  // UnrealBloomPass → OutputPass. renderer.outputColorSpace sigue en
  // SRGB; OutputPass aplica tonemap/color-space al final de la cadena.
  composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloomPass = new UnrealBloomPass(
    new THREE.Vector2(stage.clientWidth, stage.clientHeight), gfxSaving() ? .35 : .6, .45, .85);
  composer.addPass(bloomPass);
  composer.addPass(new OutputPass());

  building = new THREE.Group();
  scene.add(building);
  scene.add(calloutGroup); // carteles HUD (ocultos al entrar a una planta)

  // La grilla se posiciona ANTES de agregarla: scene.add() devuelve la
  // ESCENA, así que `scene.add(g).position.y = -.42` movía TODO el
  // edificio −0.42 en Y (medido en vivo 2026-11-20) en vez de la grilla.
  const grid = new THREE.GridHelper(40, 40, 0x1d607a, 0x123146);
  grid.position.y = -.42;
  scene.add(grid);

  new ResizeObserver(() => {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    syncSize(w, h);
  }).observe(stage);

  // Opciones → «Gráficos de la organización» (solo táctil): shell.js avisa con
  // este evento y el edificio ya creado cambia en vivo. El composer lleva su
  // propio pixel ratio; syncSize (dirty-check invalidado) rehace los tamaños.
  if (isTouch) {
    document.addEventListener("soc-org-gfx", () => {
      const pr = Math.min(devicePixelRatio, gfxSaving() ? 1.5 : 2);
      renderer.setPixelRatio(pr);
      composer.setPixelRatio(pr);
      bloomPass.strength = gfxSaving() ? .35 : .6;
      sizedW = sizedH = -1;
      const w = stage.clientWidth, h = stage.clientHeight;
      if (w && h) syncSize(w, h);
    });
  }

  wireInteraction();
  wirePanel();

  renderPanel(); // el panel no espera al GLB: los floors ya existen
  animate();
  build().then(() => {
    console.log("3D-Saga: Edificio cargado. Niños:", building.children.length);
    renderPanel();
    overview();
  });

  // Esc en fase de CAPTURA y solo con una planta abierta: corta el
  // "Esc → menú" del shell sin robarle la vista general (con la sección
  // oculta —ficha u otra sección— el Esc global del shell sigue mando).
  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape" || selected === null) return;
    if (!stage.clientWidth) return; // escenario oculto: no tocar
    ev.preventDefault();
    ev.stopPropagation(); // fase captura: corta el "Esc → menú" del shell
    overview();
  }, true);
}
