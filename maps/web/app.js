// Aquaticy Maps: Suche, Orte, Wege, Abfahrten und Navigation. Alles Eigene bleibt auf dem Geraet.

import { karte, alsReise, alsWege, VERKEHR } from "/bild.js";
import { ansager, fuehren } from "/fuehren.js";
import { $, ARTEN, bild, dauer, el, fragen, fuelle, hash, knopf, linie, merken, ortText, rund, sprache, t, tag,
  textOrt, uhr, weite, zahlen } from "/gemeinsam.js";

const ART_NAME = { auto: t("Auto", "Car"), bahn: t("Bahn & Bus", "Transit"), rad: t("Rad", "Bike"),
  fuss: t("Zu Fuß", "Walk") };
const GRUPPEN = [["essen", "essen", t("Essen", "Food")], ["cafe", "cafe", t("Café", "Café")],
  ["supermarkt", "korb", t("Supermarkt", "Groceries")], ["tanken", "tanken", t("Tanken", "Fuel")],
  ["laden", "blitz", t("Ladesäule", "Charging")], ["parken", "parken", t("Parken", "Parking")],
  ["halt", "bahn", t("Bahnhof", "Station")], ["apotheke", "kreuz", t("Apotheke", "Pharmacy")],
  ["geld", "geld", t("Geldautomat", "ATM")], ["hotel", "bett", t("Hotel", "Hotel")],
  ["sehen", "stern", t("Sehenswert", "Sights")], ["baecker", "korb", t("Bäcker", "Bakery")],
  ["arzt", "kreuz", t("Arzt", "Doctor")], ["toilette", "ort", t("Toilette", "Toilet")]];

const wo = merken("blick");
const k = karte("karte", wo ? { mitte: wo.mitte, zoom: wo.zoom } : {});
const stand = { seite: null, hier: null, plan: { von: null, nach: null, ueber: [], art: merken("art") || "auto" },
  antwort: null, wahl: 0, fuehrung: null, abbruch: null, ton: merken("ton") !== false };
globalThis.aquaticyMaps = { karte: k.k, stand };  // fuer die Tests der Oberflaeche
const stimme = ansager(sprache);

// -- Kleines ----------------------------------------------------------------------------------------

let meldungUhr = 0;
function melden(text, zeit = 5000) {
  $("meldung").textContent = text;
  $("meldung").hidden = !text;
  clearTimeout(meldungUhr);
  if (text && zeit) meldungUhr = setTimeout(() => melden(""), zeit);
}
const laedt = (text) => el("p", { class: "laedt", role: "status" }, el("span", { class: "kreis" }), text);
const fehlerText = (text) => el("p", { class: "fehler", role: "alert", text });
const schmal = () => matchMedia("(max-width: 760px)").matches;
const punkt = (o) => [o.lon, o.lat];

/** Nur die letzte Anfrage zaehlt: Eine langsame alte darf die neue nicht ueberschreiben. */
function neueAnfrage() {
  stand.abbruch?.abort();
  stand.abbruch = new AbortController();
  return stand.abbruch.signal;
}
function rand() {
  const t_ = $("tafel").getBoundingClientRect();
  if (schmal()) return { top: 70, left: 40, right: 60, bottom: Math.min(innerHeight * 0.62, innerHeight - t_.top + 30) };
  return { top: 60, right: 80, bottom: 60, left: t_.right + 50 };
}

function seite(name, ...inhalt) {
  stand.seite = name;
  document.body.dataset.seite = name;
  fuelle($("inhalt"), ...inhalt.flat().filter(Boolean));
  $("tafel").scrollTop = 0;
  hoehe(name === "start" ? "klein" : "mittel");
}
const kopf = (titel, zurueck) => el("header", { class: "kopf" },
  rund("zurueck", t("Zurück", "Back"), zurueck), el("h1", { text: titel }));

// Auf dem Handy ist die Tafel ein Blatt, das man hoch- und herunterzieht.
const HOEHEN = ["klein", "mittel", "gross"];
const HOEHE_NAME = { klein: t("Tafel größer machen", "Make panel larger"), mittel: t("Tafel ganz öffnen", "Open panel fully"),
  gross: t("Tafel kleiner machen", "Make panel smaller") };
function hoehe(wert) {
  $("tafel").dataset.hoehe = wert;
  $("griff").setAttribute("aria-label", HOEHE_NAME[wert]);
}
{
  const griff = $("griff");
  let start = null;
  griff.addEventListener("pointerdown", (e) => { start = e.clientY; griff.setPointerCapture(e.pointerId); });
  griff.addEventListener("pointerup", (e) => {
    const weg = e.clientY - (start ?? e.clientY);
    const i = HOEHEN.indexOf($("tafel").dataset.hoehe);
    start = null;
    if (Math.abs(weg) >= 20) { hoehe(HOEHEN[Math.max(0, Math.min(2, i - Math.sign(weg)))]); griff.dataset.zog = "1"; }
  });
  griff.addEventListener("click", () => {
    if (griff.dataset.zog) { delete griff.dataset.zog; return; }
    hoehe(HOEHEN[(HOEHEN.indexOf($("tafel").dataset.hoehe) + 1) % 3]);
  });
}

// -- Eigene Orte ------------------------------------------------------------------------------------

const gemerkt = () => (merken("orte") || []).filter((o) => o && Number.isFinite(o.lat) && Number.isFinite(o.lon));
const gleich = (a, b) => Math.abs(a.lat - b.lat) < 1e-4 && Math.abs(a.lon - b.lon) < 1e-4;
function merkeOrt(ort, rolle = "") {
  const rest = gemerkt().filter((o) => !gleich(o, ort) && (!rolle || o.rolle !== rolle));
  merken("orte", [{ ...schlank(ort), rolle }, ...rest].slice(0, 200));
}
const schlank = (o) => ({ name: o.name, lat: o.lat, lon: o.lon, zusatz: o.zusatz || "", art: o.art || "ort",
  osm: o.osm || "" });
function zuletzt(ort) {
  if (merken("verlauf") === false || ort.art === "punkt" || ort.hier) return;
  merken("zuletzt", [schlank(ort), ...(merken("zuletzt") || []).filter((o) => !gleich(o, ort))].slice(0, 8));
}

// -- Suche ------------------------------------------------------------------------------------------

const symbolZu = (o) => ({ bahnhof: "bahn", haltestelle: "bus", stadt: "ort", zuhause: "haus", arbeit: "arbeit" })[
  o.rolle || o.art] || (o.rolle === undefined && o.alt ? "uhr" : "ort");
const zeile = (o, tun) => el("button", { type: "button", class: "zeile", onclick: () => tun(o) },
  bild(symbolZu(o)), el("span", {}, el("b", { text: o.name }), o.zusatz && el("small", { text: o.zusatz })),
  o.meter !== undefined && el("small", { class: "rechts", text: weite(o.meter) }));

/** Ein Suchfeld mit Vorschlaegen. ``waehlen`` bekommt den Ort. */
function suchfeld({ name, wert = "", hinweis, waehlen, liste, leer, hier = false }) {
  let uhrwerk = 0, abbruch = null, treffer = [];
  const feld = el("input", { type: "search", name, value: wert, placeholder: hinweis, "aria-label": hinweis,
    autocomplete: "off", enterkeyhint: "search", maxLength: 200 });
  const zeigen = (orte, mehr = []) => {
    treffer = orte;
    fuelle(liste, ...mehr, ...orte.map((o) => zeile(o, nehmen)));
  };
  const nehmen = (o) => { clearTimeout(uhrwerk); abbruch?.abort(); feld.value = o.name; zuletzt(o); waehlen(o); };
  const eigene = () => {
    const meine = gemerkt().map((o) => ({ ...o, rolle: o.rolle || "" }));
    const alt = (merken("zuletzt") || []).filter((o) => !meine.some((m) => gleich(m, o))).map((o) => ({ ...o, alt: true }));
    zeigen([...meine.slice(0, 6), ...alt], hier ? [el("button", { type: "button", class: "zeile", onclick: async () => {
      const o = await standort(); if (o) nehmen(o); } }, bild("hier"),
    el("span", {}, el("b", { text: t("Mein Standort", "My location") })))] : []);
    leer?.(true);
  };
  const suchen = async () => {
    const q = feld.value.trim();
    if (!q) { eigene(); return; }
    leer?.(false);
    abbruch?.abort();
    abbruch = new AbortController();
    const mitte = k.k.getCenter();
    try {
      const d = await fragen("suche", { q, lat: mitte.lat, lon: mitte.lng }, abbruch.signal);
      if (feld.value.trim() !== q) return;
      zeigen(d.orte);
      if (!d.orte.length) fuelle(liste, el("p", { class: "leise", text: t("Dazu finde ich nichts.", "Nothing found.") }));
    } catch (e) { if (e.name !== "AbortError") fuelle(liste, fehlerText(e.message)); }
  };
  feld.addEventListener("input", () => { clearTimeout(uhrwerk); uhrwerk = setTimeout(suchen, 280); });
  feld.addEventListener("focus", () => { if (!feld.value) eigene(); else feld.select(); hoehe("gross"); });
  feld.addEventListener("keydown", async (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    clearTimeout(uhrwerk);
    await suchen();
    if (treffer[0] && feld.value.trim()) nehmen(treffer[0]);
  });
  return { feld, eigene };
}

function startSeite() {
  anzeigeWeg();
  history.replaceState(null, "", location.pathname);
  const liste = el("div", { class: "liste" });
  const gruppen = el("div", { class: "gruppen" }, GRUPPEN.map(([gruppe, symbol, text]) =>
    el("button", { type: "button", onclick: () => umgebung(gruppe, text) }, bild(symbol), text)));
  const { feld } = suchfeld({ name: "q", hinweis: t("Ort oder Adresse suchen", "Search a place or address"), liste,
    waehlen: (o) => ortSeite(o), leer: (ist) => { gruppen.hidden = !ist; } });
  seite("start", el("div", { class: "suchzeile" }, el("img", { src: "/logo.png", alt: "Aquaticy Maps", width: 34, height: 34 }),
    el("label", { class: "suche" }, bild("suche"), feld),
    rund("weg", t("Weg planen", "Plan a route"), () => wegSeite(), "voll"),
    rund("zahnrad", t("Einstellungen", "Settings"), einstellungen)),
  gruppen, liste);
  const meine = gemerkt();
  if (meine.length) fuelle(liste, ...meine.slice(0, 5).map((o) => zeile(o, ortSeite)));
}

// -- Ein Ort ----------------------------------------------------------------------------------------

async function ortSeite(ort) {
  anzeigeWeg();
  k.nadel(punkt(ort), "ort", ort.name);
  k.k.easeTo({ center: punkt(ort), zoom: Math.max(k.k.getZoom(), ort.art === "stadt" ? 11 : 15.5), padding: rand() });
  history.replaceState(null, "", "#" + new URLSearchParams({ ort: ortText(ort) }));
  const mehr = el("div", { class: "angaben" });
  const sternText = () => (gemerkt().some((o) => gleich(o, ort)) ? t("Gemerkt", "Saved") : t("Merken", "Save"));
  const stern = knopf("stern", sternText(), () => {
    if (gemerkt().some((o) => gleich(o, ort))) merken("orte", gemerkt().filter((o) => !gleich(o, ort)));
    else merkeOrt(ort);
    stern.lastChild.textContent = sternText();
  });
  seite("ort", kopf(ort.name, startSeite), ort.zusatz && el("p", { class: "leise", text: ort.zusatz }),
    el("div", { class: "reihe" },
      knopf("weg", t("Weg hierher", "Directions"), () => wegSeite({ nach: ort }), "voll"),
      ["bahnhof", "haltestelle"].includes(ort.art) && knopf("uhr", t("Abfahrten", "Departures"), () => tafelSeite(ort)),
      stern, knopf("teilen", t("Teilen", "Share"), () => teilen(ort.name))),
    mehr,
    el("details", { class: "mehr" }, el("summary", { text: t("Als Zuhause oder Arbeit merken", "Save as home or work") }),
      el("div", { class: "reihe" }, knopf("haus", t("Zuhause", "Home"), () => rolle(ort, "zuhause")),
        knopf("arbeit", t("Arbeit", "Work"), () => rolle(ort, "arbeit")))),
    el("p", { class: "leise klein", text: zahlen(ort) }));
  let angaben = ort;
  if (ort.osm && !ort.oeffnung) {
    angaben = (await fragen("ort", { osm: ort.osm }).catch(() => ({}))).angaben || ort;
  }
  const zeilen = [angaben.oeffnung && [bild("uhr"), el("span", { text: oeffnung(angaben.oeffnung) })],
    angaben.telefon && [bild("telefon"), el("a", { href: "tel:" + angaben.telefon.replace(/[^+\d]/g, ""), text: angaben.telefon })],
    angaben.web && [bild("web"), el("a", { href: angaben.web, target: "_blank", rel: "noopener noreferrer",
      text: new URL(angaben.web).hostname })]].filter(Boolean);
  fuelle(mehr, ...zeilen.map((z) => el("p", {}, z)));
}
function rolle(ort, r) {
  merkeOrt({ ...ort, name: r === "zuhause" ? t("Zuhause", "Home") : t("Arbeit", "Work"), zusatz: ort.zusatz || ort.name }, r);
  melden(t("Gemerkt, nur auf diesem Gerät.", "Saved, only on this device."));
}
/** „Mo-Fr 08:00-18:00; Su off“ in der eigenen Sprache. */
const TAGE = { Mo: "Mo", Tu: "Di", We: "Mi", Th: "Do", Fr: "Fr", Sa: "Sa", Su: "So", PH: "Feiertag" };
const oeffnung = (text) => (sprache === "de" ? text.replace(/\b(Mo|Tu|We|Th|Fr|Sa|Su|PH)\b/g, (x) => TAGE[x])
  .replace(/\boff\b/g, "geschlossen") : text).replace(/;\s*/g, " · ");

async function teilen(titel) {
  const url = location.href;
  try {
    if (navigator.share) { await navigator.share({ title: titel, url }); return; }
    await navigator.clipboard.writeText(url);
    melden(t("Link kopiert.", "Link copied."));
  } catch (e) { if (e.name !== "AbortError") melden(url, 15000); }
}

async function umgebung(gruppe, text) {
  anzeigeWeg();
  const mitte = k.k.getCenter();
  const liste = el("div", { class: "liste" }, laedt(t("Ich suche …", "Searching …")));
  seite("umgebung", kopf(text, startSeite), liste);
  if (k.k.getZoom() < 11) {
    fuelle(liste, el("p", { class: "leise", text: t("Vergrößere die Karte an der Stelle, an der du suchst.",
      "Zoom in where you want to search.") }));
    return;
  }
  try {
    const { orte } = await fragen("umgebung", { gruppe, lat: mitte.lat, lon: mitte.lng }, neueAnfrage());
    if (stand.seite !== "umgebung") return;
    const namen = orte.map((o) => ({ ...o, name: o.name || text, art: gruppe === "halt" ? "bahnhof" : "ort" }));
    fuelle(liste, ...(namen.length ? namen.map((o) => zeile(o, ortSeite))
      : [el("p", { class: "leise", text: t("Im Umkreis von 3 km ist nichts eingetragen.", "Nothing within 3 km.") })]));
    namen.forEach((o) => k.marke(punkt(o), el("button", { type: "button", class: "punkt", title: o.name,
      "aria-label": o.name, onclick: (e) => { e.stopPropagation(); ortSeite(o); } })));
  } catch (e) { if (e.name !== "AbortError") fuelle(liste, fehlerText(e.message)); }
}

// -- Standort ---------------------------------------------------------------------------------------

let hierMarke = null;
function hierZeigen(p, ungenau = 0) {
  hierMarke?.remove();
  const knoten = el("div", { class: "hier", title: t("Dein Standort", "Your location") });
  knoten.dataset.ungenau = Math.round(ungenau);
  hierMarke = k.marke(p, knoten);
}
function standort(hin = false) {
  return new Promise((fertig) => {
    if (!navigator.geolocation) { melden(t("Dieses Gerät kennt keinen Standort.", "No location on this device.")); fertig(null); return; }
    navigator.geolocation.getCurrentPosition((p) => {
      stand.hier = [p.coords.longitude, p.coords.latitude];
      hierZeigen(stand.hier, p.coords.accuracy);
      if (hin) k.k.easeTo({ center: stand.hier, zoom: Math.max(15, k.k.getZoom()) });
      fertig({ name: t("Mein Standort", "My location"), lat: p.coords.latitude, lon: p.coords.longitude, art: "punkt", hier: true });
    }, (e) => {
      melden(e.code === 1 ? t("Erlaube den Standort in deinem Browser.", "Allow location access in your browser.")
        : t("Ich finde deinen Standort gerade nicht.", "I can’t find your location right now."));
      fertig(null);
    }, { enableHighAccuracy: true, timeout: 12000, maximumAge: 10000 });
  });
}

// -- Weg --------------------------------------------------------------------------------------------

function wegSeite(neu = {}) {
  Object.assign(stand.plan, neu);
  anzeigeWeg();
  const plan = stand.plan;
  const liste = el("div", { class: "liste vorschlag" });
  const ergebnis = el("div", { id: "ergebnis" });
  const felder = el("div", { class: "felder" });
  const nameVon = (o) => (typeof o === "string" ? o : o?.name || "");
  const setzen = () => {
    const reihen = [["von", t("Start", "Start")], ...plan.ueber.map((_, i) => [i, t("Zwischenziel", "Stop")]),
      ["nach", t("Ziel", "Destination")]];
    fuelle(felder, ...reihen.map(([was, hinweis]) => {
      const eintrag = typeof was === "number" ? plan.ueber[was] : plan[was];
      const { feld } = suchfeld({ name: String(was), wert: nameVon(eintrag), hinweis, liste, hier: true, waehlen: (o) => {
        if (typeof was === "number") plan.ueber[was] = o; else plan[was] = o;
        fuelle(liste);
        setzen();
        rechnen();
      } });
      feld.addEventListener("input", () => { fuelle(ergebnis); });
      return el("div", { class: "feld " + (typeof was === "number" ? "ueber" : was) }, el("i"), feld,
        typeof was === "number" && rund("zu", t("Zwischenziel entfernen", "Remove stop"),
          () => { plan.ueber.splice(was, 1); setzen(); rechnen(); }));
    }));
  };
  const artKnoepfe = el("div", { class: "arten", role: "group", "aria-label": t("Womit?", "How?") }, ARTEN.map((a) =>
    el("button", { type: "button", "aria-pressed": String(a === plan.art), onclick: (e) => {
      plan.art = a;
      merken("art", a);
      artKnoepfe.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget)));
      optionen();
      rechnen();
    } }, bild(a), ART_NAME[a])));
  const wahl = el("div", { class: "wahl" });
  function optionen() {
    if (plan.art === "bahn") {
      const zeit = el("input", { type: "datetime-local", value: plan.zeit || "", "aria-label": t("Zeit", "Time"),
        onchange: (e) => { plan.zeit = e.target.value; rechnen(); } });
      const wann = el("select", { "aria-label": t("Abfahrt oder Ankunft", "Departure or arrival"), onchange: (e) => {
        plan.ankunft = e.target.value === "an"; rechnen(); } },
      el("option", { value: "ab", text: t("Abfahrt", "Depart") }), el("option", { value: "an", text: t("Ankunft", "Arrive") }));
      wann.value = plan.ankunft ? "an" : "ab";
      fuelle(wahl, wann, zeit);
    } else {
      const ohne = new Set(merken("vermeiden") || []);
      const teile = plan.art === "auto" ? [["autobahn", t("ohne Autobahn", "no motorways")], ["maut", t("ohne Maut", "no tolls")],
        ["faehre", t("ohne Fähre", "no ferries")]] : [["faehre", t("ohne Fähre", "no ferries")]];
      fuelle(wahl, ...teile.map(([name, text]) => el("button", { type: "button", class: "chip",
        "aria-pressed": String(ohne.has(name)), onclick: (e) => {
          if (ohne.has(name)) ohne.delete(name); else ohne.add(name);
          merken("vermeiden", [...ohne]);
          e.currentTarget.setAttribute("aria-pressed", String(ohne.has(name)));
          rechnen();
        } }, text)));
    }
  }
  seite("weg", kopf(t("Weg planen", "Plan a route"), startSeite), artKnoepfe,
    el("div", { class: "strecke" }, felder, el("div", { class: "seitlich" },
      rund("tauschen", t("Start und Ziel tauschen", "Swap start and destination"), () => {
        [plan.von, plan.nach] = [plan.nach, plan.von]; plan.ueber.reverse(); setzen(); rechnen(); }),
      rund("plus", t("Zwischenziel", "Add stop"), () => {
        if (plan.ueber.length < 4) { plan.ueber.push(null); setzen(); felder.querySelectorAll("input")[plan.ueber.length].focus(); }
      }))), wahl, liste, ergebnis);
  setzen();
  optionen();

  async function rechnen() {
    anzeigeWeg();
    const halte = [plan.von, ...plan.ueber.filter(Boolean), plan.nach];
    if (!halte.every(Boolean)) { fuelle(ergebnis); return; }
    const felderHash = new URLSearchParams([["von", ort2(plan.von)], ...plan.ueber.filter(Boolean).map((o) => ["ueber", ort2(o)]),
      ["nach", ort2(plan.nach)], ["art", plan.art], ...(plan.art === "bahn" && plan.zeit ? [["zeit", plan.zeit]] : [])]);
    history.replaceState(null, "", "#" + felderHash);
    fuelle(ergebnis, laedt(plan.art === "bahn" ? t("Ich suche Verbindungen …", "Looking for connections …")
      : t("Ich rechne den Weg …", "Calculating the route …")));
    const signal = neueAnfrage();
    try {
      if (plan.art === "bahn") {
        const d = await fragen("verbindungen", { von: plan.von, nach: plan.nach, zeit: plan.zeit || undefined,
          ankunft: Boolean(plan.ankunft) }, signal);
        ankommen(d);
        reisenZeigen(d, ergebnis);
      } else {
        const d = await fragen("weg", { von: plan.von, nach: plan.nach, ueber: plan.ueber.filter(Boolean), art: plan.art,
          vermeiden: merken("vermeiden") || [] }, signal);
        ankommen(d);
        wegeZeigen(d, ergebnis);
      }
    } catch (e) { if (e.name !== "AbortError") fuelle(ergebnis, fehlerText(e.message)); }
  }
  function ankommen(d) {
    // Aus „Berlin“ wird der gefundene Ort: So passt der Link spaeter genau.
    plan.von = { ...d.orte[0], hier: plan.von?.hier };
    plan.nach = d.orte.at(-1);
    if (d.orte.length > 2) plan.ueber = d.orte.slice(1, -1);
    setzen();
  }
  if (plan.von && plan.nach) rechnen();
  else if (!plan.von && plan.nach) standort().then((o) => { if (o && !plan.von && stand.seite === "weg") { plan.von = o; setzen(); rechnen(); } });
  return rechnen;
}
const ort2 = (o) => (typeof o === "string" ? o : ortText(o));

function stiche(d, striche, sperren = []) {
  k.weg();
  k.wegeSetzen(striche);
  k.sperrungen(sperren, sperreZeigen);
  d.orte.forEach((o, i) => k.nadel(punkt(o), i === 0 ? "start" : i < d.orte.length - 1 ? "ueber" : "ziel", o.name));
}
const sperreZeigen = (s) => melden([s.titel, s.richtung, s.text].filter(Boolean).join("\n"), 12000);

function wegeZeigen(d, ziel) {
  stand.antwort = d;
  const art = d.art;
  function waehlen(nummer) {
    stand.wahl = nummer;
    const w = d.wege[nummer];
    stiche(d, alsWege(d.wege, nummer), w.sperrungen || []);
    const an = new Date(Date.now() + w.dauer * 1000);
    const sperren = w.sperrungen || [];
    fuelle(ziel, 
      el("div", { class: "wege" }, d.wege.map((x, i) => el("button", { type: "button", class: "karte",
        "aria-pressed": String(i === nummer), onclick: () => waehlen(i) },
      el("b", { text: dauer(x.dauer) }), el("span", { text: weite(x.meter) }),
      el("small", { text: x.ueber.length ? t("über ", "via ") + x.ueber.join(", ") : i ? t("anderer Weg", "other route") : t("schnellster Weg", "fastest route") })))),
      el("div", { class: "reihe" }, knopf("start", t("Start", "Start"), () => los(w, art), "voll gross"),
        knopf("teilen", t("Teilen", "Share"), () => teilen(d.orte.at(-1).name))),
      w.dauer < 20 * 3600 && el("p", { class: "leise", text: t("Ankunft um ", "Arrival at ") + uhr(an) + (tag(an) ? " (" + tag(an) + ")" : "") }),
      d.hinweise.map((h) => el("p", { class: "hinweis", text: h })),
      sperren.length > 0 && el("details", { class: "mehr sperren", open: sperren.some((s) => s.gesperrt) },
        el("summary", {}, bild("bau"), t(`${sperren.length} Hinweise am Weg`, `${sperren.length} notices on the route`)),
        sperren.map((s) => el("button", { type: "button", class: "zeile", onclick: () => {
          k.k.easeTo({ center: punkt(s), zoom: 14, padding: rand() }); sperreZeigen(s); } },
        bild(s.art === "baustelle" ? "bau" : "halt", s.gesperrt ? "zu" : ""),
        el("span", {}, el("b", { text: (s.gesperrt ? t("Gesperrt: ", "Closed: ") : "") + s.titel }),
          s.richtung && el("small", { text: s.richtung }))))),
      w.schritte.length > 0 && el("details", { class: "mehr", open: w.schritte.length < 40 },
        el("summary", { text: t("Alle Schritte", "All steps") }), schrittListe(w)),
      el("p", { class: "leise klein", text: d.quellen.join(" · ") }));
  }
  k.beiWahl(waehlen);
  waehlen(0);
  k.zeigen([...linie(d.wege[0].linie), ...d.orte.map(punkt)], rand());
}

const pfeil = (art) => {
  const rechts = art.includes("rechts");
  return bild("p-" + ({ start: "gerade", halt: "ziel", faehre: "gerade", treppe: "gerade" }[art] || art.replace("rechts", "links")),
    rechts ? "gespiegelt" : "");
};
function schrittListe(w) {
  const punkte = linie(w.linie);
  const alle = w.schritte.slice(0, 300);
  return el("ol", { class: "schritte" }, alle.map((s) => el("li", {}, el("button", { type: "button", class: "zeile",
    onclick: () => k.k.easeTo({ center: punkte[Math.min(s.ab, punkte.length - 1)], zoom: 16, padding: rand() }) },
  pfeil(s.art), el("span", {}, el("b", { text: s.text }), s.meter > 0 && el("small", { text: weite(s.meter) }))))),
  w.schritte.length > alle.length && el("li", { class: "leise", text: t(`und ${w.schritte.length - alle.length} weitere Schritte`,
    `and ${w.schritte.length - alle.length} more steps`) }));
}

// -- Bahn und Bus -----------------------------------------------------------------------------------

function spaet(x) {
  if (x.verspaetung === null || x.verspaetung === undefined) return null;
  const spaeter = x.verspaetung > 0;
  return el("small", { class: spaeter ? "spaet" : "puenktlich", text: spaeter ? "+" + x.verspaetung : t("pünktlich", "on time") });
}
const gleis = (x) => x.gleis && el("small", { class: "gleis" + (x.gleis_neu ? " neu" : ""),
  text: t("Gleis ", "Platform ") + x.gleis.replace(/^Gl\.?\s*/i, "") });
const schildchen = (art, text) => {
  const s = el("span", { class: "zug", text });
  s.style.setProperty("--zug", VERKEHR[art] || VERKEHR.bahn);
  return s;
};

function reisenZeigen(d, ziel) {
  stand.antwort = d;
  if (!d.reisen.length) {
    fuelle(ziel, el("p", { class: "leise", text: t("Dafür finde ich keine Verbindung.", "I can’t find a connection.") }));
    return;
  }
  const waehlen = (nummer, bewegen = true) => {
    stiche(d, alsReise(d.reisen[nummer]));
    fuelle(ziel, ...d.reisen.map((r, i) => el("article", { class: "reise" + (i === nummer ? " offen" : "") },
      el("button", { type: "button", class: "reise-kopf", "aria-expanded": String(i === nummer), onclick: () => waehlen(i) },
        el("b", { text: `${uhr(r.ab)} – ${uhr(r.an)}` }), tag(r.ab) && el("small", { text: tag(r.ab) }),
        el("span", { class: "rechts", text: dauer(r.dauer) }),
        el("span", { class: "zuege" }, r.teile.filter((x) => x.art !== "fuss").map((x) => schildchen(x.art, x.zug))),
        el("small", { class: "leise", text: r.umstiege ? t(`${r.umstiege}× umsteigen`, `${r.umstiege} change(s)`) : t("direkt", "direct") }),
        r.faellt_aus && el("small", { class: "spaet", text: t("Ein Zug fällt aus", "A train is cancelled") }),
        r.anschluss_weg && !r.faellt_aus && el("small", { class: "spaet", text: t("Anschluss klappt nicht", "Connection missed") })),
      i === nummer && el("ol", { class: "teile" }, r.teile.map(teil)))),
    el("p", { class: "leise klein", text: d.quellen.join(" · ") }));
    if (bewegen) k.zeigen(r_punkte(d, nummer), rand());
  };
  waehlen(0);
}
const r_punkte = (d, n) => [...alsReise(d.reisen[n]).flatMap((s) => s.geometry.coordinates), ...d.orte.map(punkt)];

function teil(x) {
  if (x.art === "fuss") {
    return el("li", { class: "zu-fuss" }, bild("fuss"), el("span", { text: `${dauer(x.dauer)} ${t("zu Fuß", "walk")}`
      + (x.meter > 50 ? ` (${weite(x.meter)})` : "") }));
  }
  const halt = (h) => el("p", { class: "halt" }, el("b", { text: uhr(h.plan || h.zeit) }), spaet(h), el("span", { text: h.name }), gleis(h));
  return el("li", { class: x.faellt_aus ? "aus" : "" }, halt(x.von),
    el("p", { class: "fahrt" }, schildchen(x.art, x.zug), x.richtung && el("span", { class: "leise", text: "→ " + x.richtung }),
      x.faellt_aus && el("small", { class: "spaet", text: t("fällt aus", "cancelled") }),
      !x.echtzeit && el("small", { class: "leise", text: t("nach Plan", "scheduled") })),
    x.halte.length > 0 && el("details", { class: "mehr" }, el("summary", { text: t(`${x.halte.length} Halte dazwischen`,
      `${x.halte.length} stops`) }), el("p", { class: "leise klein", text: x.halte.join(" · ") })), halt(x.nach));
}

function tafelSeite(ort, nach = "") {
  const wahl = { ankunft: false, nach };
  const liste = el("div", { class: "liste" });
  const feld = el("input", { type: "search", value: nach, placeholder: t("Nur nach … (zum Beispiel Hamburg)", "Only to … (e.g. Hamburg)"),
    "aria-label": t("Ziel", "Destination"), maxLength: 120, onchange: (e) => { wahl.nach = e.target.value.trim(); laden(); } });
  const umschalten = el("button", { type: "button", class: "chip", "aria-pressed": "false", onclick: () => {
    wahl.ankunft = !wahl.ankunft; umschalten.setAttribute("aria-pressed", String(wahl.ankunft)); laden(); } }, t("Ankünfte", "Arrivals"));
  const titel = typeof ort === "string" ? ort : ort.name;
  const ueberschrift = kopf(titel, () => (typeof ort === "string" ? startSeite() : ortSeite(ort)));
  seite("abfahrten", ueberschrift, el("div", { class: "wahl" }, feld, umschalten,
    rund("uhr", t("Neu laden", "Refresh"), () => laden())), liste);
  async function laden() {
    history.replaceState(null, "", "#" + new URLSearchParams({ abfahrten: ort2(ort), ...(wahl.nach ? { nach: wahl.nach } : {}) }));
    fuelle(liste, laedt(t("Ich frage den Fahrplan …", "Checking the timetable …")));
    try {
      const d = await fragen("abfahrten", { ort, nach: wahl.ankunft ? "" : wahl.nach, ankunft: wahl.ankunft, zahl: 20 }, neueAnfrage());
      if (stand.seite !== "abfahrten") return;
      ueberschrift.querySelector("h1").textContent = d.bahnhof.name;
      if (typeof ort === "string") { k.weg(); k.nadel(punkt(d.bahnhof), "ort", d.bahnhof.name);
        k.k.easeTo({ center: punkt(d.bahnhof), zoom: 14.5, padding: rand() }); }
      tafelZeigen(d, liste, wahl);
    } catch (e) { if (e.name !== "AbortError") fuelle(liste, fehlerText(e.message)); }
  }
  laden();
  return laden;
}
function tafelZeigen(d, liste, wahl) {
  const zeilen = d.zuege.map((z) => el("div", { class: "abfahrt" + (z.faellt_aus ? " aus" : "") },
    el("p", { class: "zeit" }, el("b", { text: uhr(z.plan) }), z.faellt_aus ? el("small", { class: "spaet", text: t("fällt aus", "cancelled") }) : spaet(z),
      tag(z.plan) && el("small", { class: "leise", text: tag(z.plan) })),
    el("p", { class: "ziel" }, schildchen(z.art, z.zug), el("span", { text: z.ziel || z.von }),
      z.haelt_nicht && el("small", { class: "spaet", text: t(`hält heute nicht in ${z.halt}`, `doesn’t stop at ${z.halt} today`) }),
      z.ankunft && el("small", { class: "leise", text: `${t("an", "arr.")} ${uhr(z.ankunft.zeit)} ${z.halt}` }),
      !z.ankunft && z.halte.length > 2 && el("small", { class: "leise", text: t("über ", "via ") + z.halte.slice(0, -1).slice(0, 4).join(", ") })),
    gleis(z)));
  const umsteigen = el("div");
  if (!zeilen.length) {
    zeilen.push(el("p", { class: "leise", text: wahl.nach ? t("Direkt fährt dort gerade nichts hin.", "Nothing goes there directly right now.")
      : t("Hier fährt gerade nichts.", "Nothing departs here right now.") }));
  }
  fuelle(liste, ...zeilen, umsteigen, el("p", { class: "leise klein", text: t("Quelle: ", "Source: ") + d.quelle
    + (d.echtzeit ? "" : t(" (nach Plan, ohne Echtzeit)", " (scheduled, no live data)")) }));
  if (d.verbindungen?.reisen.length) reisenZeigen(d.verbindungen, umsteigen);
}

// -- Navigation -------------------------------------------------------------------------------------

const FERN = (m) => (sprache === "de" ? "In " + (m < 950 ? Math.round(m / 50) * 50 + " Metern" : (Math.round(m / 500) / 2)
  .toLocaleString("de") + " Kilometern") + ": " : "In " + (m < 950 ? Math.round(m / 50) * 50 + " metres" : Math.round(m / 500) / 2 + " kilometres") + ": ");

function los(weg, art) {
  if (!weg.schritte.length) { melden(t("Für diesen Weg fehlen die Schritte.", "This route has no steps.")); return; }
  if (!navigator.geolocation) { melden(t("Dieses Gerät kennt keinen Standort.", "No location on this device.")); return; }
  const ziel = stand.antwort.orte.at(-1);
  const feld = $("anweisung");
  let folgen = true, abgeschlossen = false;
  const loslassen = () => { folgen = false; folgenKnopf.hidden = false; };
  const folgenKnopf = knopf("hier", t("Zurück zu mir", "Re-centre"), () => { folgen = true; folgenKnopf.hidden = true; });
  folgenKnopf.hidden = true;
  const tonKnopf = rund(stand.ton ? "ton" : "stumm", t("Ansagen an oder aus", "Voice on or off"), () => {
    stand.ton = !stand.ton;
    merken("ton", stand.ton);
    fuelle(tonKnopf, bild(stand.ton ? "ton" : "stumm"));
    if (!stand.ton) stimme.still();
  });
  const rest = el("p", { class: "rest" }, laedt(t("Ich warte auf deinen Standort …", "Waiting for your location …")));
  seite("fuehrung", el("div", { class: "fahrtzeile" }, rest, folgenKnopf, tonKnopf,
    knopf("zu", t("Ende", "End"), () => beenden(), "rot")),
  !stimme.moeglich() && el("p", { class: "leise klein", text: t("Dein Gerät hat keine eigene Stimme. Die Anweisungen stehen oben.",
    "Your device has no built-in voice. Directions are shown above.") }));
  hoehe("klein");
  feld.hidden = false;
  fuelle(feld, pfeil(weg.schritte[0].art), el("div", {}, el("b", { text: weg.schritte[0].text })));
  k.k.on("dragstart", loslassen);

  const sagen = (schritt, noch) => {
    if (!stand.ton) return;
    if (schritt.art === "ziel" && !noch) { if (!abgeschlossen) stimme.sagen(t("Du bist am Ziel.", "You have arrived.")); abgeschlossen = true; return; }
    stimme.sagen((noch ? FERN(noch) : "") + (schritt.sagen || schritt.text));
  };
  function zeigen(s) {
    hierZeigen(s.punkt, s.ungenau);
    if (folgen) {
      k.k.easeTo({ center: s.punkt, zoom: art === "auto" ? 16.5 : 17.5, bearing: s.tempo > 0.8 ? s.richtung : k.k.getBearing(),
        pitch: art === "fuss" ? 30 : 50, duration: 900, padding: { top: innerHeight * 0.3, bottom: 40, left: 0, right: 0 } });
    }
    if (s.da) {
      fuelle(feld, bild("p-ziel"), el("div", {}, el("b", { text: t("Du bist am Ziel.", "You have arrived.") }), el("small", { text: ziel.name })));
      fuelle(rest, el("b", { text: ziel.name }));
      return;
    }
    fuelle(feld, pfeil(s.schritt.art), el("div", {}, el("strong", { text: s.daneben ? t("Zurück zum Weg", "Return to the route") : weite(s.noch) }),
      el("b", { text: s.schritt.text }), s.danach && el("small", { text: t("danach: ", "then: ") + s.danach.text })));
    fuelle(rest, el("b", { text: uhr(new Date(Date.now() + s.rest * 1000)) }), " ", dauer(s.rest) + " · " + weite(s.restMeter),
      art === "auto" && s.tempo > 1 ? " · " + Math.round(s.tempo * 3.6) + " km/h" : "");
  }
  async function neu(von) {
    melden(t("Ich rechne den Weg neu …", "Recalculating …"));
    const d = await fragen("weg", { von: { name: t("Mein Standort", "My location"), lat: von[1], lon: von[0] }, nach: ziel, art,
      vermeiden: merken("vermeiden") || [] });
    stiche(d, alsWege(d.wege.slice(0, 1), 0), d.wege[0].sperrungen || []);
    hierZeigen(von);
    return d.wege[0];
  }
  const lauf = fuehren({ weg, art, zeigen, sagen, neu, fehler: (e) => {
    fuelle(rest, fehlerText(e.code === 1 ? t("Erlaube den Standort in deinem Browser.", "Allow location access in your browser.")
      : t("Kein Signal. Ich versuche es weiter.", "No signal. Still trying.")));
  } });
  function beenden() {
    lauf.stopp();
    stimme.still();
    k.k.off("dragstart", loslassen);
    feld.hidden = true;
    stand.fuehrung = null;
    k.k.easeTo({ pitch: 0, bearing: 0, padding: { top: 0, bottom: 0, left: 0, right: 0 } });
    wegSeite();
  }
  stand.fuehrung = { beenden };
}

// -- Einstellungen ----------------------------------------------------------------------------------

function einstellungen() {
  anzeigeWeg();
  const wahl = (name, text, werte, jetzt, tun) => el("label", { class: "einstellung" }, text,
    el("select", { name, onchange: (e) => tun(e.target.value) }, werte.map(([w, n]) => el("option", { value: w, text: n, selected: w === jetzt }))));
  let farbe = "auto";
  try { farbe = localStorage.getItem("maps-farbe") || "auto"; } catch { /* privates Fenster */ }
  seite("einstellungen", kopf(t("Einstellungen", "Settings"), startSeite),
    wahl("farbe", t("Aussehen", "Appearance"), [["auto", t("Wie das Gerät", "Same as device")], ["hell", t("Hell", "Light")],
      ["schwarz", t("Schwarz", "Black")]], farbe, (w) => {
      try { localStorage.setItem("maps-farbe", w); } catch { /* privates Fenster */ }
      dispatchEvent(new CustomEvent("maps-farbe", { detail: w }));
      k.farbe();
    }),
    wahl("sprache", t("Sprache", "Language"), [["de", "Deutsch"], ["en", "English"]], sprache, (w) => { merken("sprache", w); location.reload(); }),
    el("h2", { text: t("Karte ohne Netz", "Offline map") }),
    el("p", { class: "leise", text: t("Was du schon gesehen hast, bleibt auf dem Gerät. Hier speicherst du den Ausschnitt, den du gerade siehst. Wege und Abfahrten brauchen Netz.",
      "Areas you have viewed stay on your device. Here you save the area you see now. Routes and departures need a network.") }),
    el("div", { class: "reihe" }, knopf("laden", t("Ausschnitt speichern", "Save this area"), (e) => ausschnitt(e.currentTarget)),
      knopf("zu", t("Gespeicherte Karte löschen", "Delete saved map"), async () => {
        await caches.delete("maps-karte-1"); melden(t("Gelöscht.", "Deleted.")); })),
    el("h2", { text: t("Deine Orte", "Your places") }),
    el("p", { class: "leise", text: t("Gemerkte und zuletzt gesuchte Orte liegen nur auf diesem Gerät.", "Saved and recent places stay on this device only.") }),
    el("label", { class: "schalter" }, el("input", { type: "checkbox", checked: merken("verlauf") !== false, onchange: (e) => {
      merken("verlauf", e.target.checked); if (!e.target.checked) merken("zuletzt", null); } }), t("Letzte Suchen merken", "Remember recent searches")),
    el("div", { class: "reihe" }, knopf("zu", t("Alle Orte löschen", "Delete all places"), () => {
      merken("orte", null); merken("zuletzt", null); melden(t("Gelöscht.", "Deleted.")); }, "rot")),
    el("details", { class: "mehr" }, el("summary", { text: t("Datenschutz und Quellen", "Privacy and sources") }),
      el("p", { text: t("Kein Konto, keine Werbung, keine Zähler. Der Server speichert nicht, wonach du suchst. Zum Suchen und Rechnen schickt er Orte ohne deinen Namen und ohne deine Adresse im Internet an diese Dienste:",
        "No account, no ads, no trackers. The server does not store what you search for. To search and calculate, it sends places, without your name or internet address, to these services:") }),
      el("ul", {}, QUELLEN.map(([name, url, wofuer]) => el("li", {}, el("a", { href: url, target: "_blank", rel: "noopener noreferrer", text: name }), " – " + wofuer))),
      el("p", { text: t("Die Kartenbilder lädt dein Browser direkt von OpenFreeMap. OpenFreeMap sieht dabei deine Adresse im Internet.",
        "Your browser loads the map directly from OpenFreeMap, which sees your internet address.") })),
    el("p", { class: "leise klein" }, "Aquaticy Maps " + document.body.dataset.version));
}
const QUELLEN = [
  ["OpenStreetMap", "https://www.openstreetmap.org/copyright", t("alle Kartendaten (ODbL)", "all map data (ODbL)")],
  ["OpenFreeMap", "https://openfreemap.org", t("Kartenbilder", "map tiles")],
  ["Photon (komoot)", "https://photon.komoot.io", t("Suche", "search")],
  ["FOSSGIS: Valhalla, OSRM", "https://www.fossgis.de", t("Wege", "routes")],
  ["Deutsche Bahn", "https://www.bahnhof.de", t("Abfahrten und Verspätungen, Bahnhofsliste (CC BY 4.0)", "departures and delays, station list (CC BY 4.0)")],
  ["Transitous", "https://transitous.org/sources/", t("Bahn und Bus in Europa", "public transport in Europe")],
  ["Autobahn GmbH", "https://www.autobahn.de", t("Sperrungen und Baustellen", "closures and roadworks")],
  ["Overpass", "https://overpass-api.de", t("Orte in der Nähe", "nearby places")],
];

/** Laedt die Kacheln des Ausschnitts in den Speicher des Geraets (bis zu 400 Stueck). */
async function ausschnitt(schalter) {
  const quelle = Object.values(k.k.getStyle().sources).find((q) => q.type === "vector");
  if (!navigator.serviceWorker?.controller || !quelle) { melden(t("Lade die Seite einmal neu und versuche es noch einmal.", "Reload the page once and try again.")); return; }
  const g = k.k.getBounds(), adressen = [];
  const muster = (await (await fetch(quelle.url)).json()).tiles[0];
  for (let z = Math.max(0, Math.floor(k.k.getZoom()) - 2); z <= 14; z++) {
    const n = 2 ** z, x = (l) => Math.floor((l + 180) / 360 * n);
    const y = (b) => Math.floor((1 - Math.asinh(Math.tan(b * Math.PI / 180)) / Math.PI) / 2 * n);
    const teile = [];
    for (let i = x(g.getWest()); i <= x(g.getEast()); i++) for (let j = y(g.getNorth()); j <= y(g.getSouth()); j++) {
      teile.push(muster.replace("{z}", z).replace("{x}", i).replace("{y}", j));
    }
    if (adressen.length + teile.length > 400) break;
    adressen.push(...teile);
  }
  if (!adressen.length) { melden(t("Der Ausschnitt ist zu groß. Vergrößere die Karte.", "This area is too large. Zoom in.")); return; }
  schalter.disabled = true;
  let fertig = 0;
  const arbeiter = async () => { while (adressen.length) { await fetch(adressen.pop()).catch(() => {}); melden(t(`${++fertig} Kartenstücke gespeichert …`, `${++fertig} tiles saved …`), 0); } };
  await Promise.all([1, 2, 3, 4].map(arbeiter));
  schalter.disabled = false;
  melden(t("Der Ausschnitt ist gespeichert.", "The area is saved."));
}

// -- Anfang -----------------------------------------------------------------------------------------

function anzeigeWeg() {
  stand.abbruch?.abort();
  k.beiWahl(null);
  k.weg();
  hierMarke = null;
  if (stand.hier && !stand.fuehrung) hierZeigen(stand.hier);
}

function ausLink() {
  const h = hash();
  if (h.get("nach") && !h.get("abfahrten")) {
    wegSeite({ von: textOrt(h.get("von")) || null, nach: textOrt(h.get("nach")), ueber: h.getAll("ueber").map(textOrt).filter(Boolean),
      art: ARTEN.includes(h.get("art")) ? h.get("art") : stand.plan.art, zeit: h.get("zeit") || "" });
  } else if (h.get("abfahrten")) {
    tafelSeite(textOrt(h.get("abfahrten")), h.get("nach") || "");
  } else if (h.get("ort")) {
    const o = textOrt(h.get("ort"));
    if (typeof o === "object") ortSeite(o);
    else fragen("suche", { q: o, zahl: 1 }).then((d) => (d.orte[0] ? ortSeite(d.orte[0]) : startSeite())).catch((e) => { startSeite(); melden(e.message); });
  } else startSeite();
}

$("knoepfe").append(
  rund("hier", t("Mein Standort", "My location"), () => standort(true)),
  rund("plus", t("Näher", "Zoom in"), () => k.k.zoomIn()),
  el("button", { type: "button", class: "rund", "aria-label": t("Weiter weg", "Zoom out"), title: t("Weiter weg", "Zoom out"),
    onclick: () => k.k.zoomOut() }, el("span", { class: "minus" })));
let klickUhr = 0;
k.k.on("click", (e) => {
  if (e.defaultPrevented || stand.fuehrung || !["start", "ort", "umgebung"].includes(stand.seite)) return;
  clearTimeout(klickUhr);
  klickUhr = setTimeout(async () => {
    const d = await fragen("ort", { lat: e.lngLat.lat, lon: e.lngLat.lng }, neueAnfrage()).catch(() => null);
    if (d) ortSeite(d.ort);
  }, 250);
});
k.k.on("dblclick", () => clearTimeout(klickUhr));
k.k.on("moveend", () => { const c = k.k.getCenter(); merken("blick", { mitte: [c.lng, c.lat], zoom: k.k.getZoom() }); });
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => setTimeout(k.farbe));
addEventListener("hashchange", () => { if (!stand.fuehrung) ausLink(); });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
ausLink();
