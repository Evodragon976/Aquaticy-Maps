// Die Navigation: folgt dem Standort auf dem Weg, sagt an und rechnet neu, wenn man ihn verlaesst.
// Der Standort bleibt auf dem Geraet. Nur beim Neuberechnen geht er an den eigenen Server.

import { abstand, linie } from "/gemeinsam.js";

const R = Math.PI / 180;

/** Der Weg als Strecke mit Metern: findet die Stelle, an der man gerade ist. */
export class Strecke {
  constructor(weg) {
    this.punkte = linie(weg.linie);
    this.meter = [0];
    for (let i = 1; i < this.punkte.length; i++) {
      this.meter.push(this.meter[i - 1] + abstand(this.punkte[i - 1], this.punkte[i]));
    }
    this.laenge = this.meter.at(-1);
    this.schritte = weg.schritte.map((s) => ({ ...s, bei: this.meter[Math.min(s.ab, this.meter.length - 1)] }));
    this.dauer = weg.dauer;
    this.wo = 0;
  }

  /** Naechste Stelle auf dem Weg. Sucht zuerst vor und hinter der letzten, dann ueberall. */
  finden(punkt) {
    const nah = this.#suchen(punkt, this.wo - 200, this.wo + 1500);
    const beste = nah.weg <= 40 ? nah : this.#suchen(punkt, -1, Infinity, nah);
    if (beste.weg <= 60) this.wo = beste.bei;
    return beste;
  }

  #suchen([x, y], von, bis, bisher = { weg: Infinity, bei: 0, punkt: this.punkte[0], richtung: 0 }) {
    const fx = 111320 * Math.cos(y * R), fy = 110540;
    let beste = bisher;
    for (let i = 0; i < this.punkte.length - 1; i++) {
      if (this.meter[i + 1] < von || this.meter[i] > bis) continue;
      const [ax, ay] = this.punkte[i], [bx, by] = this.punkte[i + 1];
      const dx = (bx - ax) * fx, dy = (by - ay) * fy, px = (x - ax) * fx, py = (y - ay) * fy;
      const l = dx * dx + dy * dy;
      const q = l ? Math.max(0, Math.min(1, (px * dx + py * dy) / l)) : 0;
      const weg = Math.hypot(px - q * dx, py - q * dy);
      if (weg < beste.weg) {
        beste = { weg, bei: this.meter[i] + q * (this.meter[i + 1] - this.meter[i]),
          punkt: [ax + q * (bx - ax), ay + q * (by - ay)], richtung: (Math.atan2(dx, dy) / R + 360) % 360 };
      }
    }
    return beste;
  }

  /** Der naechste Schritt (schon vorbei zaehlt nicht) und was danach kommt. */
  naechster(bei) {
    const i = this.schritte.findIndex((s) => s.art !== "start" && s.bei > bei + 5);
    const nummer = i < 0 ? this.schritte.length - 1 : i;
    return { nummer, schritt: this.schritte[nummer], danach: this.schritte[nummer + 1],
      noch: Math.max(0, this.schritte[nummer].bei - bei) };
  }

  /** Restliche Sekunden: der Rest dieses Schritts und alle folgenden. */
  rest(bei) {
    const { nummer, noch } = this.naechster(bei);
    const jetzt = this.schritte[nummer - 1];
    const weite = jetzt ? this.schritte[nummer].bei - jetzt.bei : 0;
    const anteil = jetzt && weite > 0 ? jetzt.dauer * Math.min(1, noch / weite) : 0;
    return anteil + this.schritte.slice(nummer).reduce((s, x) => s + x.dauer, 0);
  }
}

/** Ansagen nur mit Stimmen auf dem Geraet: Der Weg geht so an keinen fremden Dienst. */
export function ansager(sprache) {
  const stimme = () => globalThis.speechSynthesis?.getVoices()
    .find((s) => s.localService && s.lang.toLowerCase().startsWith(sprache));
  return {
    moeglich: () => Boolean(stimme()),
    sagen(text) {
      const s = stimme();
      if (!s || !text) return;
      const satz = new SpeechSynthesisUtterance(text);
      satz.voice = s;
      satz.lang = s.lang;
      speechSynthesis.cancel();
      speechSynthesis.speak(satz);
    },
    still: () => globalThis.speechSynthesis?.cancel(),
  };
}

const VORHER = { auto: [[90, 25], [400, 120], [1500, 400]], rad: [[70, 20], [200, 200]], fuss: [[40, 12], [90, 90]] };

/** Startet die Fuehrung. ``zeigen`` bekommt jeden neuen Stand, ``neu`` rechnet den Weg neu. */
export function fuehren({ weg, art, zeigen, sagen, neu, fehler }) {
  let strecke = new Strecke(weg);
  let daneben = 0, rechnet = false, aus = false, gesagt = new Set(), sperre = null, letzte = null;

  const wach = async () => {
    try { if (!aus && document.visibilityState === "visible") sperre = await navigator.wakeLock?.request("screen"); }
    catch { /* Akku sparen: Dann geht der Bildschirm eben aus. */ }
  };
  document.addEventListener("visibilitychange", wach);
  wach();

  function ansagen(stelle, tempo) {
    const { nummer, schritt, noch } = strecke.naechster(stelle.bei);
    for (const [grenze] of VORHER[art] || VORHER.auto) {
      const ab = Math.max(grenze, tempo * (grenze < 100 ? 6 : 12));
      if (noch <= ab) {
        const marke = nummer + ":" + grenze;
        // Nur die passende Stufe sagen und die groesseren als erledigt merken.
        if (!gesagt.has(marke)) {
          (VORHER[art] || VORHER.auto).filter(([g]) => g >= grenze).forEach(([g]) => gesagt.add(nummer + ":" + g));
          sagen(schritt, grenze <= 90 ? 0 : noch);
        }
        return;
      }
    }
  }

  async function standort(p) {
    if (aus) return;
    const punkt = [p.coords.longitude, p.coords.latitude];
    const ungenau = p.coords.accuracy || 0;
    const tempo = p.coords.speed ?? (letzte
      ? abstand(letzte.punkt, punkt) / Math.max(1, (p.timestamp - letzte.zeit) / 1000) : 0);
    letzte = { punkt, zeit: p.timestamp };
    const stelle = strecke.finden(punkt);
    const weit = stelle.weg > Math.max(45, Math.min(120, ungenau * 1.5));
    daneben = weit ? daneben + 1 : 0;
    const naechster = strecke.naechster(stelle.bei);
    const da = strecke.laenge - stelle.bei < 25 && !weit;
    zeigen({ punkt: weit ? punkt : stelle.punkt, richtung: p.coords.heading ?? stelle.richtung, tempo, daneben: weit,
      ungenau, ...naechster, restMeter: Math.max(0, strecke.laenge - stelle.bei), rest: strecke.rest(stelle.bei), da });
    if (da) { sagen({ art: "ziel" }, 0); stopp(); return; }
    if (!weit) ansagen(stelle, tempo);
    if (daneben >= 3 && !rechnet) {
      rechnet = true;
      try {
        const anders = await neu(punkt);
        if (anders && !aus) { strecke = new Strecke(anders); gesagt = new Set(); }
      } catch { /* Kein Netz: Der alte Weg bleibt, und der naechste Standort versucht es wieder. */ }
      daneben = -5;  // kurz warten, statt jede Sekunde zu fragen
      rechnet = false;
    }
  }

  const uhr = navigator.geolocation.watchPosition(standort, fehler,
    { enableHighAccuracy: true, maximumAge: 1000, timeout: 20000 });

  function stopp() {
    if (aus) return;
    aus = true;
    navigator.geolocation.clearWatch(uhr);
    document.removeEventListener("visibilitychange", wach);
    sperre?.release?.().catch(() => {});
  }
  return { stopp };
}
