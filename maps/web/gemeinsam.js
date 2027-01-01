// Was die Karte und die eingebettete Ansicht gemeinsam brauchen. Texte kommen nur als Text auf die
// Seite (nie als HTML), damit ein Name aus OpenStreetMap hier nichts ausfuehren kann.

export const $ = (id) => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";

export function merken(name, wert) {
  try {
    if (wert === undefined) return JSON.parse(localStorage.getItem("maps-" + name));
    if (wert === null) localStorage.removeItem("maps-" + name);
    else localStorage.setItem("maps-" + name, JSON.stringify(wert));
  } catch { /* privates Fenster oder unlesbar: dann ohne Merken */ }
  return null;
}

/** Was hinter dem # steht. Kein Browser schickt das an den Server. */
export const hash = () => new URLSearchParams(location.hash.slice(1));
const gewuenscht = hash().get("sprache") || merken("sprache") || navigator.language || "de";
export const sprache = String(gewuenscht).startsWith("de") ? "de" : "en";
export const t = (deutsch, english) => (sprache === "de" ? deutsch : english);
document.documentElement.lang = sprache;

export function el(name, eigenschaften = {}, ...kinder) {
  const knoten = document.createElement(name);
  for (const [k, w] of Object.entries(eigenschaften)) {
    if (w === undefined || w === null || w === false) continue;
    if (k === "text") knoten.textContent = w;
    else if (k === "class") knoten.className = w;
    else if (k.startsWith("on")) knoten.addEventListener(k.slice(2), w);
    else if (k in knoten && typeof w !== "string") knoten[k] = w;
    else knoten.setAttribute(k, w === true ? "" : w);
  }
  knoten.append(...kinder.flat(3).filter((k) => k !== null && k !== undefined && k !== false));
  return knoten;
}

/** Ersetzt den Inhalt. Leeres (null, false) faellt weg, Listen werden ausgepackt. */
export const fuelle = (knoten, ...kinder) =>
  knoten.replaceChildren(...kinder.flat(3).filter((k) => k !== null && k !== undefined && k !== false && k !== ""));

export function bild(name, klasse = "") {
  const svg = document.createElementNS(SVG, "svg");
  const nutzen = document.createElementNS(SVG, "use");
  nutzen.setAttribute("href", "#i-" + name);
  svg.setAttribute("aria-hidden", "true");
  if (klasse) svg.setAttribute("class", klasse);
  svg.append(nutzen);
  return svg;
}

export const knopf = (symbol, text, tun, klasse = "") =>
  el("button", { type: "button", class: "knopf " + klasse, onclick: tun }, symbol && bild(symbol), text);
export const rund = (symbol, text, tun, klasse = "") =>
  el("button", { type: "button", class: "rund " + klasse, "aria-label": text, title: text, onclick: tun },
    bild(symbol));

/** Fragt den eigenen Server, immer per POST: So steht kein Ort in einer Adresse. */
export async function fragen(pfad, felder, abbruch) {
  let antwort;
  try {
    antwort = await fetch("/api/" + pfad, {
      method: "POST", signal: abbruch, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sprache, ...felder }),
    });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new Error(t("Kein Netz. Prüfe deine Verbindung.", "No network. Check your connection."));
  }
  const daten = await antwort.json().catch(() => ({}));
  if (!antwort.ok) {
    throw new Error(daten.fehler || t("Das hat nicht geklappt.", "That didn’t work."));
  }
  return daten;
}

export function weite(meter) {
  if (meter < 950) return Math.max(0, Math.round(meter / 10) * 10) + " m";
  const km = meter / 1000;
  return km.toLocaleString(sprache, { maximumFractionDigits: km < 20 ? 1 : 0 }) + " km";
}

export function dauer(sekunden) {
  const minuten = Math.max(1, Math.round(sekunden / 60));
  if (minuten < 60) return minuten + " min";
  const stunden = Math.floor(minuten / 60);
  if (stunden < 24) return stunden + " h" + (minuten % 60 ? " " + (minuten % 60) + " min" : "");
  return stunden.toLocaleString(sprache) + " " + t("Stunden", "hours");
}

export const uhr = (zeit) => (typeof zeit === "string" ? zeit.slice(11, 16)
  : zeit.toLocaleTimeString(sprache, { hour: "2-digit", minute: "2-digit", hour12: false }));

/** „morgen“ oder „Fr., 2.1.“, wenn es nicht heute ist. Sonst leer. */
export function tag(zeit) {
  const d = new Date(zeit);
  const mitternacht = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate());
  const in_tagen = Math.round((mitternacht(d) - mitternacht(new Date())) / 864e5);
  if (in_tagen === 0) return "";
  if (in_tagen === 1) return t("morgen", "tomorrow");
  return d.toLocaleDateString(sprache, { weekday: "short", day: "numeric", month: "numeric" });
}

/** Liest eine Polylinie mit 6 Stellen: [[Laenge, Breite], …]. */
export function linie(text) {
  const punkte = [];
  let i = 0, breite = 0, laenge = 0;
  while (i < text.length) {
    for (const achse of [0, 1]) {
      let wert = 0, schub = 0, b;
      do {
        b = text.charCodeAt(i++) - 63;
        wert += (b & 31) * 2 ** schub;
        schub += 5;
      } while (b >= 32 && i < text.length);
      const schritt = wert % 2 ? -(wert + 1) / 2 : wert / 2;
      if (achse) laenge += schritt; else breite += schritt;
    }
    punkte.push([laenge / 1e6, breite / 1e6]);
  }
  return punkte;
}

/** Luftlinie in Metern zwischen zwei [Laenge, Breite]. */
export function abstand(a, b) {
  const r = Math.PI / 180;
  const h = Math.sin((b[1] - a[1]) * r / 2) ** 2
    + Math.cos(a[1] * r) * Math.cos(b[1] * r) * Math.sin((b[0] - a[0]) * r / 2) ** 2;
  return 12742000 * Math.asin(Math.min(1, Math.sqrt(h)));
}

export const zahlen = (o) => o.lat.toFixed(5) + ", " + o.lon.toFixed(5);

/** Ein Ort als Text fuer einen Link, und zurueck. */
export const ortText = (o) => `${o.lat.toFixed(6)},${o.lon.toFixed(6)},${o.name}`;
export function textOrt(text) {
  const teile = /^(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),(.*)$/s.exec(text || "");
  if (!teile || Math.abs(teile[1]) > 85 || Math.abs(teile[2]) > 180) return text || "";
  return { lat: +teile[1], lon: +teile[2], name: teile[3].slice(0, 200) || t("Punkt", "Point"), art: "punkt" };
}
export const ARTEN = ["auto", "bahn", "rad", "fuss"];
