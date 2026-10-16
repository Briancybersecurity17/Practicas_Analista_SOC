// org-building.js — torre 3D de la sección "Organización → Endpoint Security".
// Puerto de `edificio3d-backend/public/index.html` (spec aprobada:
// docs/superpowers/specs/2026-10-15-edificio-3d-organizacion-design.md).
// Módulo ESM de estado compartido (singleton por página): SOLO LECTURA —
// no tiene red ni operaciones de escritura; los datos entran por `devices`
// y la apertura de la ficha sale por `onDeviceOpen`.
import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";

// ── Constantes congeladas (spec §2) ─────────────────────────────────
const FLOOR_H = 3.4;   // separación entre plantas de la torre
const DESK_CAP = 24;   // equipos en escritorios; el resto vive en el panel
const PALETTE = ["#33d8ff", "#9d8cff", "#5cf0ad", "#ffb45b", "#ff6b8b", "#7dd3fc"];
const ISOLATED = "#d6333f"; // rojo de contención (fallback de --crit, spec §6)

// ── Estado del módulo (singleton) ───────────────────────────────────
let stage = null;
let panel = null;
let onDeviceOpen = null;
let renderer = null, scene = null, camera = null, controls = null;
let canvas = null;
let building = null;
let floors = [];
const floorGroups = {};   // floor.id → THREE.Group (entrada por planta)
const deptVisuals = {};   // floor.id → {edges, bar} (hover de planta)
const deviceGroups = {};  // hostname → {group} (tinte de contención)
const labels = [];        // rótulos interiores (fade de fachada)
const pickables = [];     // hitboxes de planta (clic para entrar)
const devicePickables = []; // equipos individuales (clic para abrir ficha)
let selected = null;      // floor.id en vista interior | null
let lastHovered = null;      // equipo resaltado en el frame anterior
const calloutGroup = new THREE.Group(); // carteles HUD por planta (ocultos en interior)
const callouts = [];                    // {line, halo, sprite, a} por planta
const calloutSprites = [];              // sprites del raycast de clic
let calloutAnimStart = -99;             // reloj del trazo (re)al volver al overview
let hoverFloor = null;                  // floor.id bajo el puntero | null
const CALL_NPTS = 25;                   // puntos del puntero cartel↔ancla
const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();

// ── Helpers de material/geometría (verbatim del prototipo) ─────────
const mat = (color, roughness = .45, metalness = .3, transparent = false, opacity = 1) =>
  new THREE.MeshStandardMaterial({ color, roughness, metalness, transparent, opacity });
const dark = mat(0x0a1724, .35, .55), edge = mat(0x23536b, .3, .65), floorMat = mat(0x10283a, .65, .2);

function mesh(geo, material, parent, x, y, z) {
  const m = new THREE.Mesh(geo, material);
  m.position.set(x, y, z);
  m.castShadow = true;
  m.receiveShadow = true;
  parent.add(m);
  return m;
}

// Solo las ARISTAS de color por sala: el relleno translúcido viejo,
// al apilar plantas en la torre, se leía como un gran plano diagonal.
function lineBox(w, h, d, color, parent, x, y, z) {
  const e = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.BoxGeometry(w, h, d)),
    new THREE.LineBasicMaterial({ color, transparent: true, opacity: .95 }));
  e.position.set(x, y, z);
  parent.add(e);
  return e;
}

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
  c.width = 512;
  c.height = 96;
  const st = { ctx: c.getContext("2d"), tex: null, text, color: colorHex, led, contained };
  st.tex = new THREE.CanvasTexture(c);
  paintLabel(st); // pinta ANTES de que la textura se suba: no cuesta nada
  const m = new THREE.Sprite(new THREE.SpriteMaterial({ map: st.tex, transparent: true, depthTest: true }));
  m.scale.set(2.3, .43, 1);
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
  ctx.clearRect(0, 0, 512, 96);
  const g = ctx.createLinearGradient(0, 8, 0, 88);
  g.addColorStop(0, "rgba(13,32,49,.94)");
  g.addColorStop(1, "rgba(5,15,25,.94)");
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.roundRect(6, 8, 500, 80, 14);
  ctx.fill();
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
  let fs = 34;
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

// Rótulo proporcional: el ancho crece con el nombre pero respeta el
// espacio disponible del slot (maxW) — sin esto, los WS-FIN-* se pisaban.
function labelScale(name, maxW) {
  const w = Math.min(maxW, Math.max(.7, name.length * .165));
  return [w, w * .187, 1];
}

// Cartel flotante de planta: nombre + contador + estado, borde y
// franja lateral del color del depto — se lee desde fuera sin zoom.
function makeCallout(name, sub, colorHex, redText = "") {
  const c = document.createElement("canvas"); c.width = 512; c.height = 224;
  const ctx = c.getContext("2d");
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
  ctx.font = "600 28px Consolas,monospace";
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
  s.scale.set(3.3,1.44,1);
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
    map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false,
    blending: THREE.AdditiveBlending }));
}

// ── Pisos = departamentos (1ª aparición, como la lista vieja) ───────
function groupFloors(devices) {
  const map = new Map();
  for (const d of devices) {
    if (!map.has(d.department)) map.set(d.department, []);
    map.get(d.department).push({
      name: d.hostname,
      contained: !!d.contained,
      isServer: d.hostname.toUpperCase().startsWith("SRV-"),
    });
  }
  return [...map].map(([name, list], i) => ({
    id: i,
    name,
    color: PALETTE[i % PALETTE.length],
    devices: list,
    isServer: list.length > 0 && list.every((x) => x.isServer),
  }));
}

// Estación de trabajo: monitor + teclado en escritorio.
function createComputer(parent, name, x, z, color, maxW = 2, contained = false) {
  const g = new THREE.Group();
  parent.add(g);
  mesh(new THREE.BoxGeometry(.68, .46, .09), dark.clone(), g, x, .66, z);
  const screen = mat(color, .22, .3).clone(); // material ÚNICO por equipo
  mesh(new THREE.BoxGeometry(.6, .37, .025), screen, g, x, .67, z + .052);
  mesh(new THREE.BoxGeometry(.07, .2, .07), edge.clone(), g, x, .39, z);
  mesh(new THREE.BoxGeometry(.38, .045, .22), dark.clone(), g, x, .29, z + .04);
  mesh(new THREE.BoxGeometry(.45, .025, .16), edge.clone(), g, x, .28, z + .18);
  const label = makeLabel(name, color, { led: true, contained });
  label.position.set(x, .99, z);
  label.scale.set(...labelScale(name, maxW));
  g.add(label);
  g.userData.tint = [screen]; 
  g.userData.hostname = name;
  g.userData.label = label;
  devicePickables.push(g);
  return g;
}

// Rack de servidor con 4 unidades y LED.
function createServer(parent, name, x, z, color, maxW = 2, contained = false) {
  const g = new THREE.Group();
  parent.add(g);
  mesh(new THREE.BoxGeometry(.66, 1.55, .62), dark.clone(), g, x, .82, z);
  const tint = []; // LEDs del depto → tinte de contención; el rótulo
  // (LED de la placa) se repinta aparte vía paintLabel en updateContainment.
  for (let j = 0; j < 4; j++) {
    mesh(new THREE.BoxGeometry(.5, .27, .035), edge.clone(), g, x, .28 + j * .34, z + .33);
    const led = mat(color).clone();
    tint.push(led);
    mesh(new THREE.BoxGeometry(.05, .04, .025), led, g, x - .18, .28 + j * .34, z + .355);
    mesh(new THREE.BoxGeometry(.05, .04, .025), mat(0x8ba4b8).clone(), g, x - .08, .28 + j * .34, z + .355);
  }
  const label = makeLabel(name, color, { led: true, contained });
  label.position.set(x, 1.22, z + .45);
  label.scale.set(...labelScale(name, maxW));
  g.add(label);
  g.userData.tint = tint;
  g.userData.hostname = name;
  g.userData.label = label;
  devicePickables.push(g);
  return g;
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

// ── Piel de la sala ─────────────────────────────────────────────────
function roomShell(floor, group) {
  // Pieles de la sala: NO proyectan sombra — en torre apilada, losas y
  // muros sombreaban los pisos de abajo con cuñas diagonales feas.
  const slab = mesh(new THREE.BoxGeometry(7.6, .16, 5), floorMat, group, 0, .05, 0);
  slab.castShadow = false; // la losa SÍ recibe: sombras de escritorios
  [mesh(new THREE.BoxGeometry(7.6, 3.3, .13), dark, group, 0, 1.7, -2.5),
   mesh(new THREE.BoxGeometry(.13, 3.3, 5), dark, group, -3.8, 1.7, 0),
   mesh(new THREE.BoxGeometry(.13, 3.3, 5), dark, group, 3.8, 1.7, 0)]
    .forEach(m => { m.castShadow = false; m.receiveShadow = false; }); // paredes limpias: la luz rasante proyectaba manchones de monitores y racks
  const bar = mesh(new THREE.BoxGeometry(7.6, .12, .13), mat(floor.color), group, 0, 3.35, 2.5);
  bar.castShadow = false;
  const edges = lineBox(7.6, 3.3, 5, floor.color, group, 0, 1.7, 0);
  // Sin rótulo de departamento dentro: los carteles HUD (callouts) ya
  // rotulan cada planta — los rótulos viejos solo añadían chip fantasma.
  const hit = mesh(new THREE.BoxGeometry(7.6, 3.8, 5), mat(floor.color, .5, 0, true, .015), group, 0, 1.75, 0);
  hit.material.side = THREE.DoubleSide;
  hit.castShadow = false;
  hit.receiveShadow = false;
  hit.userData.deptId = floor.id;
  pickables.push(hit);
  return { edges, bar }; // refs para el resaltado de hover
}

// Piso legible pase lo que pase: se renderizan hasta DESK_CAP equipos
// repartidos por toda la sala; el resto se anuncia con un cartel
// "+N EN EL PANEL" y la lista completa vive en el panel lateral.
function roomContent(floor, group) {
  const list = floor.devices;
  const shown = list.slice(0, DESK_CAP), extra = list.length - shown.length, n = shown.length;
  const cols = Math.min(6, Math.max(2, Math.ceil(Math.sqrt(n * 1.5)))), rows = Math.max(1, Math.ceil(n / cols));
  const spacingX = Math.min(1.95, 5.9 / Math.max(cols, 1)), spacingZ = Math.min(1.6, 3.4 / Math.max(rows, 1));
  const maxW = Math.max(.8, spacingX - .12); // el rótulo nunca puede pisar al vecino
  const color = new THREE.Color(floor.color).getHex();
  shown.forEach((ep, j) => {
    const row = Math.floor(j / cols), inRow = row === rows - 1 ? n - (rows - 1) * cols : cols,
      cx = ((j % cols) - (inRow - 1) / 2) * spacingX, rz = -1.7 + row * spacingZ;
    const g = ep.isServer
      ? createServer(group, ep.name, cx, rz, color, maxW, ep.contained)
      : createComputer(group, ep.name, cx, rz, color, maxW, ep.contained);
    deviceGroups[ep.name] = { group: g, tint: g.userData.tint, label: g.userData.label };
  });
  if (extra > 0) {
    const more = makeLabel("+" + extra + " EN EL PANEL", floor.color);
    more.position.set(0, .55, 1.98);
    more.scale.set(2.4, .45, 1);
    group.add(more);
  }
}

// ── Torre de N plantas (layout único: 'planta' NO se portó) ─────────
function build() {
  console.log("3D-Saga: Iniciando build()");
  while (building.children.length) {
    const o = building.children[0];
    building.remove(o);
    disposeTree(o);
  }
  pickables.length = 0;
  labels.length = 0;
  Object.keys(floorGroups).forEach(k => delete floorGroups[k]);
  Object.keys(deptVisuals).forEach(k => delete deptVisuals[k]);
  Object.keys(deviceGroups).forEach(k => delete deviceGroups[k]);
  // La placa NO recibe sombra: las losas de piso no proyectan, la luz
  // las atraviesa y los equipos dejaban sombras dobles saliéndose por la base.
  const base = mesh(new THREE.BoxGeometry(18, .35, 12), mat(0x0a1b2a, .8, .3), building, 0, -.2, 0);
  base.castShadow = false;
  base.receiveShadow = false;
  floors.forEach((f, i) => {
    const group = new THREE.Group();
    group.position.set(0, i * FLOOR_H, 0);
    building.add(group);
    floorGroups[f.id] = group;
    deptVisuals[f.id] = roomShell(f, group);
    roomContent(f, group);
  });
  // Techo: cierra la silueta JUSTO por encima de las paredes del ático
  // (piso del ático en (N-1)*FLOOR_H; paredes suben 3.35 → techo en +3.45).
  const roof = mesh(new THREE.BoxGeometry(7.9, .16, 5.1), mat(0x16344a, .4, .5),
    building, 0, (floors.length - 1) * FLOOR_H + 3.45, 0);
  roof.castShadow = false;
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

// Sub-linea del callout: fórmula congelada (spec §6/§2 containment).
function calloutSub(floor) {
  const n = floor.devices.length;
  const x = floor.devices.filter(d => d.contained).length;
  const unit = floor.isServer ? "SERVIDORES" : "ENDPOINTS";
  if (n === 0) return `0 ${unit} · SIN EQUIPO`;
  if (x === 0) return `${n} ${unit} · OPERATIVO`;
  return `${n} ${unit} · ${x} AISLADO · ${n - x} OPERATIVO`;
}

// Fragmento del sub a pintar en rojo ("X AISLADO") o "" si no hay.
function calloutRed(floor) {
  const x = floor.devices.filter(d => d.contained).length;
  return x > 0 ? `${x} AISLADO` : "";
}

function buildCallouts() {
  clearCallouts();
  floors.forEach((f, i) => {
    const side = i % 2 === 0 ? 1 : -1; // pares a la derecha, impares a la izquierda
    const y = i * FLOOR_H;
    const a = new THREE.Vector3(side*3.86, y + 2.3, 2.5); // enganche en la piel del edificio
    const b = new THREE.Vector3(side*7.9, y + 3.1, 2.5);  // centro del cartel flotante
    const sprite = makeCallout(f.name, calloutSub(f), f.color, calloutRed(f));
    sprite.position.copy(b);
    sprite.renderOrder = 2;
    sprite.userData.calloutDept = f.id;
    calloutGroup.add(sprite);
    calloutSprites.push(sprite);
    // El brillo vive EN EL CARTEL (halo suave pulsante detrás) — el
    // punto LED suelto en la esquina se veía desprolijo, fuera.
    const halo = makeGlow(f.color);
    halo.position.copy(b);
    halo.scale.set(4.8,2.4,1);
    halo.material.opacity = .14;
    halo.renderOrder = 1;
    calloutGroup.add(halo);
    // línea de CALL_NPTS puntos (A→centro como base); el vértice final
    // se recoloca cada frame justo sobre el BORDE del cartel — ver updateCallouts
    const pts = [];
    for (let k = 0; k < CALL_NPTS; k++) pts.push(a.clone().lerp(b, k / (CALL_NPTS - 1)));
    const line = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints(pts),
      new THREE.LineBasicMaterial({ color: f.color, transparent: true, opacity: 0 }));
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
  sprite.renderOrder = 2;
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
  if (ref && ref.tint) {
    for (const m of ref.tint) m.color.set(contained ? ISOLATED : floor.color);
  }
  if (ref && ref.label) { // el LED de la placa pasa a rojo sin reconstruir
    ref.label.userData.label.contained = !!contained;
    paintLabel(ref.label.userData.label);
  }
  rebuildCallout(floor);
  renderPanel();
}

// Rótulos solo desde la fachada frontal. Banda ESTRECHA (.47–.54 de
// frente): al 100% o fuera — con la banda ancha anterior quedaban a
// media opacidad y se leían como cajas fantasma vacías en el muro.
function updateLabels() {
  const v = camera.position.clone().normalize(); // el edificio vive en el origen
  const f = Math.min(1, Math.max(0, (v.z - .47) / .07));
  labels.forEach(l => { l.material.opacity = f; l.visible = f > .02; });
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
  const hwN = (card.scale.x / 2) / (T * A * Z), hhN = (card.scale.y / 2) / (T * Z); // semiejes del cartel en NDC
  const s = Math.min(Math.abs(su) > 1e-5 ? hwN / Math.abs(su) : Infinity,
    Math.abs(sv) > 1e-5 ? hhN / Math.abs(sv) : Infinity);
  const e = new THREE.Vector3(cN.x + su * s, cN.y + sv * s, cN.z).unproject(camera);
  return e.lerp(card.position,.03); // 3% de solape escondido bajo el cartel
}

// Motor de la animación b+a: trazo escalonado de abajo hacia arriba
// (0.14s de desfase, 0.7s de dibujo) + halo pulsante del cartel (~2.2s)
function updateCallouts(t) {
  camera.updateMatrixWorld();
  callouts.forEach((c, i) => {
    const local = t - i * .14, p = Math.min(1, Math.max(0, local / .7));
    const on = hoverFloor === c.sprite.userData.calloutDept;
    // trazo ancla→borde: todos los vértices se reposicionan por frame
    const e = cardEdgePoint(c.sprite, c.a);
    const pos = c.line.geometry.attributes.position, n = pos.count;
    for (let k = 0; k < n; k++) {
      const f = k / (n - 1);
      pos.setXYZ(k, c.a.x + (e.x - c.a.x) * f, c.a.y + (e.y - c.a.y) * f, c.a.z + (e.z - c.a.z) * f);
    }
    pos.needsUpdate = true;
    c.line.geometry.setDrawRange(0, Math.round(p * CALL_NPTS));
    c.line.material.opacity = (on ? 1 : (hoverFloor !== null ? .3 : .85)) * p;
    // el cartel brilla: halo suave con pulso lento (~2.2s)
    c.halo.material.opacity = ((on ? .30 : .15) + (on ? .06 : .08) * Math.sin(local * 2.85)) * Math.min(1, p * 2);
  });
}

function animate() {
  requestAnimationFrame(animate);
  const w = stage.clientWidth, h = stage.clientHeight;
  if (!w || !h) return; 
  controls.update();
  updateCallouts((performance.now() - calloutAnimStart) / 1000);
  updateLabels();
  
  raycaster.setFromCamera(pointer, camera);
  const hit = raycaster.intersectObjects(devicePickables, true)[0];
  
  if (lastHovered) {
    lastHovered.traverse(o => { 
      if(o.material && o.material.emissive) o.material.emissive.set(0x000000); 
    });
    lastHovered = null;
  }
  
  if (hit) {
    let g = hit.object;
    while(g && !g.userData.hostname) g = g.parent;
    if (g) {
      g.traverse(o => { 
        if(o.material && o.material.emissive) o.material.emissive.set(0x333333); 
      });
      lastHovered = g;
    }
  }
  renderer.render(scene, camera);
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

function enterDept(id) {
  selected = id;
  calloutGroup.visible = false; // sin carteles en interior
  const g = floorGroups[id];
  if (g) {
    const p = new THREE.Vector3();
    g.getWorldPosition(p);
    animateCamera([0,p.y+4.6,9.6],[0,p.y+1.1,0]); // frente al piso, encuadre completo
  }
  renderPanel();
}

function overview() {
  selected = null;
  calloutGroup.visible = true;
  calloutAnimStart = performance.now(); // (re)traza las líneas
  animateCamera([12.5,13,16.5],[0,5.6,0]);
  renderPanel();
}

// Hover: ilumina la planta al pasar sobre su callout (y viceversa).
function applyHover() {
  floors.forEach((f) => {
    const v = deptVisuals[f.id];
    if (!v) return;
    const on = hoverFloor === f.id;
    v.edges.material.color.set(on ? 0xffffff : f.color);
    v.bar.material.color.set(on ? new THREE.Color(f.color).lerp(new THREE.Color(0xffffff), .45) : f.color);
    if (v.callout) {
      v.callout.scale.set(on ? 3.55 : 3.3, on ? 1.55 : 1.44, 1);
      v.callout.material.opacity = hoverFloor !== null ? (on ? 1 : .72) : .95;
    }
    if (v.halo) v.halo.scale.set(on ? 5.4 : 4.8, on ? 2.8 : 2.4, 1);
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
    
    // 1. Prioridad: Equipos individuales (abren la ficha)
    const hitDev = raycaster.intersectObjects(devicePickables, true)[0];
    if (hitDev) {
      const g = hitDev.object.traverse(o => {}); // buscar el Group padre con hostname
      let targetG = hitDev.object;
      while(targetG && !targetG.userData.hostname) targetG = targetG.parent;
      if (targetG && targetG.userData.hostname) {
        onDeviceOpen(targetG.userData.hostname);
        return;
      }
    }
    
    // 2. Carteles HUD o Hitboxes de planta (zoom al depto)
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
    if (hoverFloor !== null) { hoverFloor = null; canvas.style.cursor = ""; applyHover(); }
  });
}

// Panel lateral: navegación pura (spec §7) — el prototipo tenía CRUD acá.
// Re-invocable desde cualquier transición; jamás innerHTML (textContent).
function renderPanel() {
  if (!panel) return;
  panel.textContent = "";
  const f = floors.find(x => x.id === selected);
  if (!f) {
    const h = document.createElement("h3");
    h.className = "org-3d-title";
    h.textContent = "Departamentos";
    panel.appendChild(h);
    for (const dept of floors) {
      const b = document.createElement("button");
      b.className = "org-3d-dept";
      b.dataset.dept = String(dept.id);
      const unit = dept.isServer ? "SERVIDORES" : "ENDPOINTS";
      const aislados = dept.devices.filter(x => x.contained).length;
      const name = document.createElement("span");
      name.textContent = dept.name;
      const qty = document.createElement("span");
      qty.textContent = `${dept.devices.length} ${unit}`;
      const state = document.createElement("span");
      if (aislados > 0) {
        state.textContent = `${aislados} AISLADO`; // rojo vía CSS (.org-3d-state-crit)
        state.className = "org-3d-state-crit";
      } else {
        state.textContent = "OPERATIVO";
        state.className = "org-3d-state";
      }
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
    empty.textContent = "Sin equipos en este departamento.";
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
  back.textContent = "↩ Vista general";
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
  floors = groupFloors(opts.devices || []);

  canvas = document.createElement("canvas");
  canvas.setAttribute("aria-label", "Edificio 3D interactivo");
  stage.appendChild(canvas);

  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setSize(stage.clientWidth, stage.clientHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0x07111d, 26, 64);

  // Escenario posiblemente en 0×0 al construir (sección todavía oculta):
  // 0/0 daría aspecto NaN, y cardEdgePoint lo propagaría a los 25 vértices
  // de cada línea puntero (ver test "aspecto nunca 0/0"). Fallback a 1 —
  // la ResizeObserver de abajo lo corrige en cuanto hay tamaño real.
  const a0 = stage.clientWidth && stage.clientHeight ? stage.clientWidth / stage.clientHeight : 1;
  camera = new THREE.PerspectiveCamera(42, a0, .1, 150);
  camera.position.set(12.5, 13, 16.5); // pose de vista general desde el arranque

  controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = .09;
  controls.target.set(0, 5.6, 0);
  controls.maxPolarAngle = Math.PI * .49;
  controls.minDistance = 7;
  controls.maxDistance = 38;
  controls.zoomSpeed = .5; // rueda suave: sin esto, dos tics ya atravesaban la pared

  scene.add(new THREE.HemisphereLight(0x9cecff, 0x102032, 2));
  const key = new THREE.DirectionalLight(0xffffff, 2.3);
  key.position.set(8, 18, 10);
  key.castShadow = true;
  scene.add(key);
  const fill = new THREE.PointLight(0x18bfff, 35, 30);
  fill.position.set(-7, 7, 4);
  scene.add(fill);

  building = new THREE.Group();
  scene.add(building);
  scene.add(calloutGroup); // carteles HUD (ocultos al entrar a una planta)

  scene.add(new THREE.GridHelper(40, 40, 0x1d607a, 0x123146)).position.y = -.42;

  new ResizeObserver(() => {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }).observe(stage);

  wireInteraction();
  wirePanel();

  build();
  console.log("3D-Saga: Edificio construido. Niños:", building.children.length);
  renderPanel();
  animate();
  overview(); // el primer encuadre es la vista general (la pose inicial sola cortaba el techo)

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
