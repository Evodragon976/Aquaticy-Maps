// Die Karte selbst: MapLibre mit den Kacheln von OpenFreeMap, Wege in der Farbe von Aquaticy.

import * as maplibregl from "/maplibre/maplibre-gl.mjs";
import { bild, el, linie, t } from "/gemeinsam.js";

const KACHELN = "https://tiles.openfreemap.org";
export const STILE = { hell: KACHELN + "/styles/liberty", schwarz: KACHELN + "/styles/dark" };
const LEER = { type: "FeatureCollection", features: [] };
/** Das Aquaticy-Blau. Der Weg ist auf heller Karte dunkel, auf schwarzer hell -- mit Rand der anderen Art. */
const TIEF = "#374760", HELL = "#a4c6e8";
export const VERKEHR = { fern: "#374760", regional: "#4a628a", sbahn: "#56719c", ubahn: "#3f5f8f", tram: "#a8412f",
  bus: "#75508f", fernbus: "#75508f", faehre: "#4a628a", flug: "#54647c", seilbahn: "#7c4a00", bahn: "#374760" };

/** Die Kacheln nennen Orte englisch („Munich“). Auf Deutsch steht da der deutsche Name. */
function namen(k) {
  const feld = t("name:de", "name:en");
  for (const s of k.getStyle().layers) {
    if (s.type === "symbol" && JSON.stringify(s.layout?.["text-field"] || "").includes("name")) {
      k.setLayoutProperty(s.id, "text-field",
        ["coalesce", ["get", feld], ["get", feld.replace(":", "_")], ["get", "name:latin"], ["get", "name"]]);
    }
  }
}

export const dunkel = () => document.documentElement.dataset.farbe === "schwarz";

export function karte(ziel, { still = false, mitte = [10.4, 51.2], zoom = 5.3 } = {}) {
  const k = new maplibregl.Map({
    container: ziel, style: STILE[dunkel() ? "schwarz" : "hell"], center: mitte, zoom,
    attributionControl: false, maxZoom: 19, dragRotate: !still, pitchWithRotate: !still,
    cooperativeGestures: still, locale: t({
      "CooperativeGesturesHandler.WindowsHelpText": "Strg + Scrollen vergrößert die Karte",
      "CooperativeGesturesHandler.MacHelpText": "⌘ + Scrollen vergrößert die Karte",
      "CooperativeGesturesHandler.MobileHelpText": "Mit zwei Fingern bewegst du die Karte",
      "NavigationControl.ZoomIn": "Näher", "NavigationControl.ZoomOut": "Weiter weg",
      "NavigationControl.ResetBearing": "Nach Norden drehen",
      "AttributionControl.ToggleAttribution": "Quellen zeigen",
    }, {}),
  });
  k.addControl(new maplibregl.AttributionControl({ compact: true,
    customAttribution: "© OpenStreetMap · OpenFreeMap © OpenMapTiles" }), "bottom-right");
  // Ein Symbol, das der Stil nicht kennt, soll nichts melden.
  k.on("styleimagemissing", (e) => {
    if (!k.hasImage(e.id)) k.addImage(e.id, { width: 1, height: 1, data: new Uint8Array(4) });
  });
  const stand = { wege: LEER, marken: [], waehlen: null };
  k.on("style.load", () => { namen(k); schichten(k); k.getSource("wege").setData(stand.wege); });

  const fertig = () => Boolean(k.getSource("wege"));
  function wegeSetzen(features) {
    stand.wege = { type: "FeatureCollection", features };
    if (fertig()) k.getSource("wege").setData(stand.wege);
  }
  function weg() {
    wegeSetzen([]);
    stand.marken.forEach((m) => m.remove());
    stand.marken = [];
  }
  function marke(punkt, knoten, mehr = {}) {
    const m = new maplibregl.Marker({ element: knoten, ...mehr }).setLngLat(punkt).addTo(k);
    stand.marken.push(m);
    return m;
  }
  k.on("click", "wege-breit", (e) => {
    const nummer = e.features?.[0]?.properties.nummer;
    if (stand.waehlen && nummer !== undefined) { e.preventDefault(); stand.waehlen(nummer); }
  });
  return {
    k, weg, marke, wegeSetzen,
    farbe: () => k.setStyle(STILE[dunkel() ? "schwarz" : "hell"]),
    beiWahl: (tun) => { stand.waehlen = tun; },
    nadel: (punkt, art = "ziel", text = "") => marke(punkt,
      el("div", { class: "nadel " + art, title: text, role: "img", "aria-label": text || art }), {
        anchor: art === "ziel" || art === "ort" ? "bottom" : "center" }),
    zeigen(punkte, rand = 60) {
      if (!punkte.length) return;
      const grenzen = new maplibregl.LngLatBounds(punkte[0], punkte[0]);
      punkte.forEach((p) => grenzen.extend(p));
      k.fitBounds(grenzen, { padding: rand, maxZoom: 16.5, duration: 700 });
    },
    sperrungen(liste, offen) {
      for (const s of liste) {
        const knoten = el("button", { type: "button", class: "schild " + s.art, "aria-label": s.titel, title: s.titel,
          onclick: (e) => { e.stopPropagation(); offen?.(s); } }, bild(s.art === "baustelle" ? "bau" : "halt"));
        marke([s.lon, s.lat], knoten);
      }
    },
  };
}

function schichten(k) {
  k.addSource("wege", { type: "geojson", data: LEER });
  // Der Weg liegt unter den Namen der Karte: So bleiben Orte und Strassen lesbar.
  const text = k.getStyle().layers.find((s) => s.type === "symbol")?.id;
  const rund = { "line-cap": "round", "line-join": "round", "line-sort-key": ["get", "rang"] };
  const breit = (plus) => ["interpolate", ["linear"], ["zoom"], 5, 4 + plus, 12, 6 + plus, 17, 11 + plus];
  const voll = ["!=", ["get", "art"], "punkte"];
  k.addLayer({ id: "wege-rand", type: "line", source: "wege", filter: voll, layout: rund,
    paint: { "line-color": ["get", "rand"], "line-width": breit(3) } }, text);
  k.addLayer({ id: "wege", type: "line", source: "wege", filter: voll, layout: rund,
    paint: { "line-color": ["get", "farbe"], "line-width": breit(0) } }, text);
  k.addLayer({ id: "wege-punkte", type: "line", source: "wege", filter: ["==", ["get", "art"], "punkte"],
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["get", "farbe"], "line-width": breit(0), "line-dasharray": [0.01, 1.7] } }, text);
  k.addLayer({ id: "wege-breit", type: "line", source: "wege",
    paint: { "line-color": "#000", "line-opacity": 0.001, "line-width": 26 } });
}

const kraeftig = () => (dunkel() ? { farbe: HELL, rand: TIEF } : { farbe: TIEF, rand: HELL });
const strich = (punkte, eigenschaften) => ({ type: "Feature", properties: eigenschaften,
  geometry: { type: "LineString", coordinates: punkte } });

/** Die Wege einer Antwort. ``wahl`` ist der kraeftige, die anderen sind blasser. */
export const alsWege = (wege, wahl) => wege.map((w, nummer) => strich(linie(w.linie), nummer === wahl
  ? { nummer, ...kraeftig(), rang: 2, art: "voll" }
  : { nummer, farbe: dunkel() ? "#4a5a70" : "#b9c8da", rand: dunkel() ? "#26313b" : "#8b9fb8", rang: 1, art: "voll" }));

export const alsReise = (reise) => reise.teile.filter((teil) => teil.linie).map((teil) =>
  strich(linie(teil.linie), teil.art === "fuss"
    ? { ...kraeftig(), rang: 1, art: "punkte" }
    : { farbe: VERKEHR[teil.art] || TIEF, rand: dunkel() ? HELL : "#ffffff", rang: 2, art: "voll" }));
