// Die Karte fuer fremde Seiten und fuer den Chat von Aquaticy: nur ansehen, nie Standort.
// Beispiel: /karte#von=Berlin&nach=München&art=fuss&farbe=schwarz&sprache=de

import { karte, alsReise, alsWege } from "/bild.js";
import { $, fragen, hash, t, textOrt } from "/gemeinsam.js";

const melden = (text) => { $("meldung").textContent = text; $("meldung").hidden = !text; };

async function zeigen() {
  const h = hash();
  const farbe = h.get("farbe");
  if (farbe) document.documentElement.dataset.farbe = farbe === "schwarz" ? "schwarz" : "hell";
  const k = karte("karte", { still: true });
  const [von, nach, ort] = ["von", "nach", "ort"].map((n) => textOrt(h.get(n)));
  if (!nach && !ort) return;
  melden(t("Der Weg wird geladen …", "Loading the route …"));
  try {
    if (!nach) {
      const o = typeof ort === "object" ? ort : (await fragen("suche", { q: ort, zahl: 1 })).orte[0];
      if (!o) throw new Error(t("Diesen Ort finde ich nicht.", "I can’t find this place."));
      k.nadel([o.lon, o.lat], "ort", o.name);
      k.zeigen([[o.lon, o.lat]]);
    } else if (h.get("art") === "bahn") {
      const d = await fragen("verbindungen", { von, nach, zeit: h.get("zeit") || undefined, zahl: 3 });
      if (!d.reisen.length) throw new Error(t("Dafür finde ich keine Verbindung.", "I can’t find a connection."));
      punkteSetzen(k, d.orte, alsReise(d.reisen[Math.min(+h.get("nummer") || 0, d.reisen.length - 1)]));
    } else {
      const ueber = h.getAll("ueber").map(textOrt);
      const d = await fragen("weg", { von, nach, ueber, art: h.get("art") || "auto", schritte: false });
      punkteSetzen(k, d.orte, alsWege(d.wege.slice(0, 1), 0));
      k.sperrungen(d.wege[0].sperrungen || [], (s) => melden([s.titel, s.richtung].filter(Boolean).join(" · ")));
    }
    melden("");
  } catch (e) {
    melden(e.message);
  }
}

function punkteSetzen(k, orte, striche) {
  k.wegeSetzen(striche);
  orte.forEach((o, i) => k.nadel([o.lon, o.lat], i === 0 ? "start" : i < orte.length - 1 ? "ueber" : "ziel", o.name));
  const alle = striche.flatMap((s) => s.geometry.coordinates);
  k.zeigen([...alle, ...orte.map((o) => [o.lon, o.lat])], { top: 54, bottom: 34, left: 34, right: 34 });
}
zeigen();
