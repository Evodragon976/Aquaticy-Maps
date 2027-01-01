// Ohne Netz: Die Seite selbst und die Kartenstuecke, die schon einmal da waren, bleiben benutzbar.
// Antworten des Servers (Orte, Wege, Abfahrten) landen nie im Speicher.

const SEITE = "maps-seite-__VERSION__";
const KARTE = "maps-karte-1";
const DATEIEN = ["/", "/app.js", "/bild.js", "/fuehren.js", "/gemeinsam.js", "/farbe.js", "/app.css", "/logo.png",
  "/icon-192.png", "/favicon-32.png", "/manifest.webmanifest", "/maplibre/maplibre-gl.mjs",
  "/maplibre/maplibre-gl-worker.mjs", "/maplibre/maplibre-gl.css"];
const KACHELN = "https://tiles.openfreemap.org";
const HOECHSTENS = 6000;
const FRISCH = 14 * 864e5;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SEITE).then((c) => c.addAll(DATEIEN)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((alle) => Promise.all(alle
    .filter((n) => n.startsWith("maps-") && n !== SEITE && n !== KARTE).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});

// In der Adresse einer Kachel steht das Datum der Kartendaten. Ohne Netz ist auch eine aeltere gut.
const schluessel = (url) => url.replace(/\/planet\/[^/]+\/(\d+\/\d+\/\d+\.pbf)/, "/planet/_/$1");
let seitAufraeumen = 0;

async function kachel(anfrage) {
  const speicher = await caches.open(KARTE);
  const name = schluessel(anfrage.url);
  const alt = await speicher.match(name);
  const fest = /\.pbf$|\.png$/.test(new URL(anfrage.url).pathname);
  if (alt && fest && Date.now() - Number(alt.headers.get("x-seit")) < FRISCH) return alt;
  try {
    const neu = await fetch(anfrage);
    if (neu.ok && neu.type !== "opaque") {
      const kopf = new Headers(neu.headers);
      kopf.set("x-seit", String(Date.now()));
      kopf.delete("content-encoding");
      kopf.delete("content-length");
      const kopie = neu.clone();
      speicher.put(name, new Response(await kopie.blob(), { status: 200, headers: kopf })).catch(() => {});
      if (++seitAufraeumen % 300 === 0) aufraeumen(speicher);
    }
    return neu;
  } catch (fehler) {
    if (alt) return alt;
    throw fehler;
  }
}
async function aufraeumen(speicher) {
  const alle = await speicher.keys();
  await Promise.all(alle.slice(0, Math.max(0, alle.length - HOECHSTENS)).map((a) => speicher.delete(a)));
}

self.addEventListener("fetch", (e) => {
  const { request: anfrage } = e;
  const url = new URL(anfrage.url);
  if (anfrage.method !== "GET") return;
  if (url.origin === KACHELN) { e.respondWith(kachel(anfrage)); return; }
  if (url.origin !== location.origin || url.pathname.startsWith("/api/") || url.pathname.startsWith("/karte")) return;
  // Erst das Netz, damit eine neue Fassung sofort da ist. Ohne Netz aus dem Speicher.
  e.respondWith(fetch(anfrage).then((neu) => {
    if (neu.ok && DATEIEN.includes(url.pathname)) {
      const kopie = neu.clone();
      caches.open(SEITE).then((c) => c.put(url.pathname, kopie)).catch(() => {});
    }
    return neu;
  }).catch(async () => (await caches.match(url.pathname)) || Response.error()));
});
