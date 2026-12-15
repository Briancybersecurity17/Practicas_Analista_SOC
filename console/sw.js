/* Service worker de la consola SOC (PWA en Android, plan version-movil Task 6).

   Si editás offline.html, subí CACHE (soc-v1 → soc-v2) para que los teléfonos
   tomen la versión nueva.

   Reglas que no se rompen:
   - NUNCA intercepta /api/*: una respuesta vieja de la API (estado del caso,
     alertas, progreso) es peor que un error. El corte va primero en fetch.
   - NO precachea: red primero, y la caché es solo respaldo para estáticos
     (un `git pull` se ve sin desinstalar nada). Lo único que install guarda
     es /offline.html, la página que se muestra si Termux no está corriendo.
   - Solo GET del mismo origen. */
const CACHE = "soc-v2";

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.add("/offline.html"))
  );
  /* skipWaiting: una versión nueva del SW toma el control sin esperar a
     cerrar todas las pestañas (es solo respaldo, no cambia lo que el
     usuario ve mientras el server responde). */
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);

  /* 1) La API va siempre directo a la red (el navegador resuelve solo). */
  if (url.pathname.startsWith("/api/")) return;
  /* 2) Solo lectura: un POST/PUT nunca pasa por la caché. */
  if (request.method !== "GET") return;
  /* 3) Solo el propio server, nunca otro origen. */
  if (url.origin !== self.location.origin) return;

  /* Navegación: red; si el server no responde, la página offline. */
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() => caches.match("/offline.html"))
    );
    return;
  }

  /* Estáticos: red primero; se guarda la copia buena y, si la red falla,
     la última copia guardada hace de respaldo. */
  event.respondWith(
    fetch(request)
      .then((res) => {
        if (res.ok && res.type === "basic") {
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return res;
      })
      .catch(() => caches.match(request))
  );
});
