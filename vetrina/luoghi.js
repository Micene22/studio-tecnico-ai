// Fase 3 del compito 12: le aree diventano luoghi. La Bacheca in piazza (il Riepilogo), il Calendario davanti allo
// Scadenziario, il Cantiere: un lotto per ogni gara in Partecipo. Dati da /api/luoghi (Python), qui solo la resa.
// Gru, ponteggi, recinzioni e cartelli sono fatti in codice (Kenney non ha un kit da cantiere).
import * as THREE from "three";
import { ARCHIVIO, BACHECA, CALENDARIO, CANTIERE, CARTELLO_ALTRI, LATO_LOTTO, SCALA_LOTTO } from "./scena.js";
import { cartello } from "./podio.js";

const COLORE_LUCE = { verde: 0x3bd27e, giallo: 0xf2b23c, rosso: 0xf0503c, grigio: 0x9aa0a6 };
const URGENZA = { rossa: "#d9483b", ambra: "#e39a22", normale: "#3d6fb0", passata: "#a3a8ad" };
const MESI = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre", "Ottobre",
  "Novembre", "Dicembre"];
const FONT = '"Segoe UI", system-ui, sans-serif';

function materiale(colore, opzioni = {}) {
  return new THREE.MeshStandardMaterial({ color: colore, roughness: 0.8, ...opzioni });
}

function blocco(w, h, d, mat, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  m.position.set(x, y, z);
  m.castShadow = m.receiveShadow = true;
  return m;
}

function testoAndaCapo(x, testo, sx, y, larg, riga, righeMax) {
  const parole = String(testo).split(/\s+/);
  let linea = "", n = 0;
  for (const p of parole) {
    const prova = linea ? `${linea} ${p}` : p;
    if (x.measureText(prova).width > larg && linea) {
      if (++n >= righeMax) { x.fillText(`${linea}…`, sx, y); return y + riga; }
      x.fillText(linea, sx, y);
      y += riga;
      linea = p;
    } else linea = prova;
  }
  if (linea) x.fillText(linea, sx, y);
  return y + riga;
}

function scritta(x, testo, cx, y, larg, corpo, peso = 500) {   // testo centrato, rimpicciolito se non ci sta
  let c = corpo;
  x.font = `${peso} ${c}px ${FONT}`;
  while (c > 8 && x.measureText(testo).width > larg) x.font = `${peso} ${(c -= 1)}px ${FONT}`;
  x.fillText(testo, cx, y);
}

export class Luoghi {
  constructor(campus, { apriGara, apriBacheca, apriCalendario, apriCantiere, apriArchivio }) {
    this.c = campus;
    this.apriGara = apriGara;
    this.apriBacheca = apriBacheca;
    this.apriCalendario = apriCalendario;
    this.apriCantiere = apriCantiere;
    this.apriArchivio = apriArchivio;
    this.lampadine = [];
    this.lotti = [];
    this.luminoso = campus.luminoso;
    this._bacheca();
    this._calendario();
    this._archivio();
    this.cantiere = new THREE.Group();
    campus.campo.add(this.cantiere);
  }

  _cliccabile(mesh, dati) {
    mesh.userData = { ...mesh.userData, ...dati };
    this.c.altriColpi.push(mesh);
  }

  _posaVersoChiGuarda(g, punto) {
    g.position.copy(punto);
    g.rotation.y = Math.PI / 4;
    this.c.campo.add(g);
  }

  // ---------------------------------------------------------------- Archivio (compito 16): lo schedario della torre Gare
  _archivio() {
    const g = new THREE.Group();
    const metallo = materiale(0x8d99a6, { metalness: 0.35, roughness: 0.55 });
    const cassetto = materiale(0xa9b4bf, { metalness: 0.3, roughness: 0.5 });
    const maniglia = materiale(0x3f4a55, { metalness: 0.6, roughness: 0.4 });
    g.add(blocco(1.1, 1.6, 0.75, metallo, 0, 0.8, 0));
    for (let i = 0; i < 4; i++) {                         // quattro cassetti con maniglia ed etichetta
      const y = 0.25 + i * 0.37;
      g.add(blocco(0.98, 0.32, 0.04, cassetto, 0, y, 0.39));
      g.add(blocco(0.3, 0.05, 0.05, maniglia, 0, y - 0.05, 0.43));
      g.add(blocco(0.22, 0.08, 0.02, materiale(0xf4efe2), 0, y + 0.08, 0.42));
    }
    const aperto = blocco(0.96, 0.3, 0.55, cassetto, 0, 1.36, 0.62);   // il cassetto in alto è aperto: le cartelline
    g.add(aperto);
    ["#f2c94c", "#6fa8dc", "#e06666", "#93c47d", "#f2c94c"].forEach((c, i) =>
      g.add(blocco(0.86, 0.26, 0.02, materiale(c), 0, 1.5, 0.42 + i * 0.1)));
    this.insegna = cartello(1.5, 0.42, (x, w, h, n) => {
      x.fillStyle = "#26313b";
      x.fillRect(0, 0, w, h);
      x.fillStyle = "#fff";
      x.textAlign = "center";
      x.textBaseline = "middle";
      scritta(x, "🗄️ Archivio", w / 2, h * 0.36, w - 20, h * 0.36, 700);
      x.fillStyle = "#c9d3dc";
      scritta(x, n == null ? "tutte le gare" : `${n} gare`, w / 2, h * 0.76, w - 20, h * 0.26, 500);
    }, 260);
    this.insegna.position.set(0, 2.05, 0);
    g.add(this.insegna);
    for (const x of [-0.6, 0.6]) g.add(blocco(0.05, 0.5, 0.05, maniglia, x, 1.82, -0.05));
    this._posaVersoChiGuarda(g, ARCHIVIO);
    this.gArchivio = g;
    const dati = { titolo: "Archivio", testo: "Tutte le gare, con filtri e ricerca", colore: "#3d6fb0", oggetto: g,
      azione: () => this.apriArchivio() };
    this._cliccabile(this.insegna, dati);
    for (const m of g.children) if (m !== this.insegna) this._cliccabile(m, dati);
  }

  aggiornaArchivio(n) {
    this.insegna.userData.ridisegna(n);
  }

  // ---------------------------------------------------------------- Bacheca (sughero con cartellini appuntati)
  _bacheca() {
    const g = new THREE.Group();
    const legno = materiale(0x7a5636);
    for (const x of [-1.45, 1.45]) g.add(blocco(0.12, 2.9, 0.12, legno, x, 1.45, 0));
    g.add(blocco(3.1, 2.0, 0.1, legno, 0, 1.85, -0.04));
    this.faccia = cartello(2.9, 1.8, (x, w, h, b) => this._disegnaBacheca(x, w, h, b), 300);
    this.faccia.position.set(0, 1.85, 0.02);
    g.add(this.faccia);
    const tetto = blocco(3.4, 0.1, 0.5, materiale(0x5b3f28), 0, 2.95, 0.05);
    tetto.rotation.x = 0.25;
    g.add(tetto);
    this._posaVersoChiGuarda(g, BACHECA);
    this.gBacheca = g;
    this._cliccabile(this.faccia, { titolo: "Bacheca", testo: "Ultima ricerca, decisioni, servizi e spesa",
      colore: "#8a5a2b", oggetto: g, azione: () => this.apriBacheca() });
  }

  _disegnaBacheca(x, w, h, b) {
    // sughero
    x.fillStyle = "#c79a63";
    x.fillRect(0, 0, w, h);
    for (let i = 0; i < 2500; i++) {
      x.fillStyle = `rgba(${90 + (i * 37) % 60}, ${60 + (i * 13) % 30}, 30, 0.18)`;
      x.fillRect((i * 7919) % w, (i * 104729) % h, h * 0.01, h * 0.01);
    }
    if (!b) return;
    const carte = [
      ["#fff7c2", "Ricerca", b.ricerca ? [`${b.ricerca.nuovi ?? "—"} bandi nuovi`, `${b.ricerca.trovati ?? "—"} trovati`] : ["nessuna"]],
      ["#d9f0ff", "Gare", [`${b.gare.passano} su ${b.gare.totale}`, "passano il filtro", `${b.decisioni.da_decidere} da decidere`]],
      ["#ffe0e0", "Decisioni", Object.entries(b.decisioni.conta).map(([k, n]) => `${n} ${b.decisioni.nomi[k]}`)],
      ["#e4f7dc", "Spesa", b.spesa ? ["del mese", `${b.spesa.periodi.mese.toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`, `piano ${b.spesa.piano}`] : ["—"]],
    ];
    const cw = w * 0.21, ch = h * 0.5;
    carte.forEach(([fondo, titolo, righe], i) => {
      const cx = w * 0.035 + i * (cw + w * 0.03), cy = h * 0.08 + (i % 2) * h * 0.06;
      x.save();
      x.translate(cx + cw / 2, cy + ch / 2);
      x.rotate((i % 2 ? 1 : -1) * 0.035);
      x.fillStyle = "rgba(0,0,0,0.25)";
      x.fillRect(-cw / 2 + h * 0.015, -ch / 2 + h * 0.022, cw, ch);
      x.fillStyle = fondo;
      x.fillRect(-cw / 2, -ch / 2, cw, ch);
      x.fillStyle = "#c0392b";                       // puntina
      x.beginPath();
      x.arc(0, -ch / 2 + h * 0.045, h * 0.028, 0, Math.PI * 2);
      x.fill();
      x.fillStyle = "#2b2b2b";
      x.textAlign = "center";
      scritta(x, titolo, 0, -ch / 2 + h * 0.15, cw - 16, h * 0.07, 700);
      righe.slice(0, 3).forEach((r, k) => scritta(x, r, 0, -ch / 2 + h * 0.25 + k * h * 0.08, cw - 14, h * 0.058));
      x.restore();
    });
    // striscia dei servizi in basso (le lampadine vere sono sopra la bacheca)
    x.textAlign = "left";
    x.font = `600 ${h * 0.05}px ${FONT}`;
    let sx = w * 0.04;
    for (const s of b.servizi) {
      x.fillStyle = { verde: "#2e9b5f", giallo: "#d18f14", rosso: "#d0402e" }[s.colore] || "#888";
      x.beginPath();
      x.arc(sx + h * 0.03, h * 0.86, h * 0.03, 0, Math.PI * 2);
      x.fill();
      x.fillStyle = "#2b2014";
      x.fillText(s.nome, sx + h * 0.075, h * 0.877);
      sx += x.measureText(s.nome).width + h * 0.16;
    }
  }

  _lampadine(servizi) {
    for (const l of this.lampadine) this.gBacheca.remove(l);
    this.lampadine = servizi.map((s, i) => {
      const colore = new THREE.Color(COLORE_LUCE[s.colore] || COLORE_LUCE.grigio);
      if (this.luminoso) colore.multiplyScalar(2.4);
      const l = new THREE.Mesh(new THREE.SphereGeometry(0.11, 14, 10), new THREE.MeshBasicMaterial({ color: colore }));
      l.position.set(-1.1 + i * (2.2 / Math.max(1, servizi.length - 1)), 3.12, 0.12);
      this.gBacheca.add(l);
      return l;
    });
  }

  // ---------------------------------------------------------------- Calendario (tabellone del mese)
  _calendario() {
    const g = new THREE.Group();
    const metallo = materiale(0x50565e, { metalness: 0.4, roughness: 0.5 });
    for (const x of [-1.5, 1.5]) g.add(blocco(0.12, 3.6, 0.12, metallo, x, 1.8, 0));
    g.add(blocco(3.25, 2.75, 0.1, materiale(0x2d3238), 0, 2.15, -0.05));
    this.foglio = cartello(3.05, 2.55, (x, w, h, c) => this._disegnaCalendario(x, w, h, c), 260);
    this.foglio.position.set(0, 2.15, 0.02);
    g.add(this.foglio);
    this._posaVersoChiGuarda(g, CALENDARIO);
    this.gCalendario = g;
    this._cliccabile(this.foglio, { titolo: "Calendario delle scadenze", testo: "Clic per i giorni e le scadenze",
      colore: "#3d6fb0", oggetto: g, azione: () => this.apriCalendario() });
  }

  _disegnaCalendario(x, w, h, c) {
    x.fillStyle = "#fbfaf6";
    x.fillRect(0, 0, w, h);
    if (!c) return;
    const oggi = new Date(`${c.oggi}T12:00:00`);
    const anno = oggi.getFullYear(), mese = oggi.getMonth();
    x.fillStyle = "#b8433a";
    x.fillRect(0, 0, w, h * 0.15);
    x.fillStyle = "#fff";
    x.font = `700 ${h * 0.085}px ${FONT}`;
    x.textAlign = "center";
    x.textBaseline = "middle";
    x.fillText(`${MESI[mese]} ${anno}`, w / 2, h * 0.078);
    const per = {};
    for (const s of c.scadenze) (per[s.data] ??= []).push(s);
    const ordine = ["rossa", "ambra", "normale", "passata"];
    const primo = (new Date(anno, mese, 1).getDay() + 6) % 7;            // lunedì = 0
    const giorni = new Date(anno, mese + 1, 0).getDate();
    const cw = w / 7, top = h * 0.24, chh = (h - top - h * 0.02) / 6;
    x.font = `600 ${h * 0.045}px ${FONT}`;
    x.fillStyle = "#6b7782";
    ["L", "M", "M", "G", "V", "S", "D"].forEach((n, i) => x.fillText(n, cw * (i + 0.5), h * 0.195));
    for (let d = 1; d <= giorni; d++) {
      const pos = primo + d - 1, col = pos % 7, riga = Math.floor(pos / 7);
      const cx = col * cw, cy = top + riga * chh;
      const chiave = `${anno}-${String(mese + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
      const lista = per[chiave];
      if (lista) {
        const u = lista.map((s) => s.urgenza).sort((a, b) => ordine.indexOf(a) - ordine.indexOf(b))[0];
        x.fillStyle = URGENZA[u];
        x.fillRect(cx + 4, cy + 4, cw - 8, chh - 8);
      }
      if (d === oggi.getDate()) {
        x.strokeStyle = "#26313b";
        x.lineWidth = 6;
        x.strokeRect(cx + 5, cy + 5, cw - 10, chh - 10);
      }
      x.fillStyle = lista ? "#fff" : col >= 5 ? "#b8433a" : "#26313b";
      x.font = `${lista ? 800 : 500} ${h * 0.06}px ${FONT}`;
      x.fillText(String(d), cx + cw / 2, cy + chh / 2 - (lista ? 6 : 0));
      if (lista) {
        x.font = `700 ${h * 0.032}px ${FONT}`;
        x.fillText(`${lista.length} scad.`, cx + cw / 2, cy + chh / 2 + h * 0.04);
      }
    }
  }

  // ---------------------------------------------------------------- Cantiere
  _lotto(dati, i, vuoto = false) {
    const g = new THREE.Group();
    const grigio = !vuoto && dati.fase === "presentata";
    const t = (c) => (grigio ? new THREE.Color(c).lerp(new THREE.Color(0x9a9da1), 0.75) : c);
    const s = vuoto ? 1 : dati.scaglione;
    // terreno battuto e recinzione da cantiere
    const L = LATO_LOTTO, M = L / 2 - 0.05;
    const terra = new THREE.Mesh(new THREE.BoxGeometry(L, 0.05, L), materiale(t(0x9c8565), { roughness: 1 }));
    terra.position.y = 0.025;
    terra.receiveShadow = true;
    g.add(terra);
    const rete = materiale(t(0xe2762b)), bianco = materiale(t(0xf2f0ea));
    for (const [x, z, w, d] of [[0, -M, L, 0.05], [-M, 0, 0.05, L], [M, 0, 0.05, L], [-1.25, M, 1.4, 0.05], [1.25, M, 1.4, 0.05]]) {
      g.add(blocco(w, 0.55, d, rete, x, 0.32, z));
      g.add(blocco(w + 0.02, 0.08, d + 0.02, bianco, x, 0.62, z));
    }
    if (!vuoto) {
      // edificio in costruzione: solai in cemento sui pilastri, alti quanto lo scaglione
      const cemento = materiale(t(0xbfbab0)), tubo = materiale(t(0xc9cdd2), { metalness: 0.5, roughness: 0.4 });
      const piani = 1 + s, alto = 0.75;
      for (let p = 0; p <= piani; p++) g.add(blocco(2.0, 0.1, 1.6, cemento, -0.2, 0.1 + p * alto, -0.3));
      for (const [x, z] of [[-1.1, -1.0], [0.7, -1.0], [-1.1, 0.4], [0.7, 0.4]]) g.add(blocco(0.14, piani * alto, 0.14, cemento, x, (piani * alto) / 2 + 0.1, z));
      // ponteggio sul fronte (tubi e tavole)
      for (let p = 0; p <= piani; p++) g.add(blocco(2.2, 0.04, 0.35, materiale(t(0xc89b4a)), -0.2, 0.12 + p * alto, 0.7));
      for (const x of [-1.25, -0.2, 0.85]) g.add(blocco(0.04, piani * alto + 0.2, 0.04, tubo, x, (piani * alto) / 2 + 0.15, 0.86));
      // gru a torre all'angolo esterno (verso la strada), braccio rivolto al proprio lotto: altezza e braccio
      // crescono con lo scaglione dei lavori
      const giallo = materiale(t(0xf2b630), { roughness: 0.55 });
      const hTorre = 2.6 + s * 1.05, braccio = 2.0 + s * 0.55;
      const gru = new THREE.Group();
      gru.position.set(-1.45, 0, 1.4);
      for (let k = 0; k < hTorre; k += 0.5) {
        gru.add(blocco(0.26, 0.5, 0.26, giallo, 0, k + 0.25, 0));
      }
      const testa = new THREE.Group();
      testa.position.y = hTorre;
      const verso = -3 * Math.PI / 4;      // il braccio (asse -x della testa) punta al centro del lotto
      testa.rotation.y = verso;
      testa.add(blocco(braccio, 0.14, 0.18, giallo, -braccio / 2 + 0.25, 0.15, 0));
      testa.add(blocco(1.0, 0.14, 0.18, giallo, 0.75, 0.15, 0));
      testa.add(blocco(0.4, 0.4, 0.4, materiale(t(0x5f6670)), 1.1, 0.0, 0));     // contrappeso
      testa.add(blocco(0.3, 0.3, 0.3, materiale(t(0xe8e2d0)), 0, -0.1, 0.25));    // cabina
      testa.add(blocco(0.06, 0.7, 0.06, giallo, 0, 0.55, 0));
      const cavo = blocco(0.015, 1.4, 0.015, materiale(0x333333), -braccio + 0.6, -0.55, 0);
      const gancio = blocco(0.14, 0.14, 0.14, materiale(t(0xd04a2a)), -braccio + 0.6, -1.3, 0);
      testa.add(cavo, gancio);
      gru.add(testa);
      g.add(gru);
      // luci di lavoro (accese solo «in chiusura»)
      const luci = [];
      for (const [x, y, z] of [[-1.45, hTorre + 0.95, 1.4], [-M, 0.75, M], [M, 0.75, M]]) {
        const l = new THREE.Mesh(new THREE.SphereGeometry(0.08, 10, 8), new THREE.MeshBasicMaterial({ color: 0x553311 }));
        l.position.set(x, y, z);
        g.add(l);
        luci.push(l);
      }
      this.lotti.push({ g, testa, verso, cavo, gancio, luci, fase: dati.fase, fase0: i * 1.3 });
    }
    // cartello di cantiere
    const palo = materiale(0x5b4a3a);
    g.add(blocco(0.07, 1.5, 0.07, palo, 0.1, 0.75, M + 0.25), blocco(0.07, 1.5, 0.07, palo, 1.4, 0.75, M + 0.25));
    const tab = cartello(1.6, 1.05, (x, w, h) => {
      x.fillStyle = grigio ? "#d4d6d8" : "#fbf8f0";
      x.fillRect(0, 0, w, h);
      x.fillStyle = vuoto ? "#8b9096" : grigio ? "#8b9096" : "#e2762b";
      x.fillRect(0, 0, w, h * 0.2);
      x.fillStyle = "#fff";
      x.textAlign = "left";
      x.textBaseline = "middle";
      x.font = `800 ${h * 0.11}px ${FONT}`;
      x.fillText(vuoto ? "CANTIERE" : `CANTIERE · ${dati.id_fonte}`, w * 0.04, h * 0.1);
      x.fillStyle = "#26313b";
      x.textBaseline = "alphabetic";
      if (vuoto) {
        x.font = `600 ${h * 0.1}px ${FONT}`;
        x.fillText("nessun cantiere aperto", w * 0.05, h * 0.5);
        x.font = `400 ${h * 0.07}px ${FONT}`;
        x.fillStyle = "#6b7782";
        x.fillText("ogni gara in Partecipo apre un lotto qui", w * 0.05, h * 0.68);
        return;
      }
      x.font = `600 ${h * 0.062}px ${FONT}`;
      let y = testoAndaCapo(x, dati.stazione, w * 0.04, h * 0.3, w * 0.92, h * 0.075, 2);
      x.font = `400 ${h * 0.058}px ${FONT}`;
      testoAndaCapo(x, dati.titolo, w * 0.04, y + 2, w * 0.92, h * 0.072, 2);
      x.font = `600 ${h * 0.064}px ${FONT}`;
      x.fillText(`Importo: ${dati.importo}`, w * 0.04, h * 0.7);
      x.fillText(`Lavori: ${dati.lavori || "n.d."}`, w * 0.04, h * 0.786);
      x.fillText(`Scadenza: ${dati.scadenza ? new Date(`${dati.scadenza}T12:00:00`).toLocaleDateString("it-IT") : "da verificare"}`, w * 0.04, h * 0.872);
      x.fillStyle = { preparazione: "#3d6fb0", chiusura: "#d9483b", presentata: "#6b7782" }[dati.fase];
      x.font = `800 ${h * 0.066}px ${FONT}`;
      x.fillText(dati.fase_nome.toUpperCase(), w * 0.04, h * 0.965);
    }, 320);
    tab.position.set(0.75, 1.15, M + 0.29);
    g.add(tab);
    // bersaglio per il clic su tutto il lotto
    const colpo = new THREE.Mesh(new THREE.BoxGeometry(4, 5, 4.6), new THREE.MeshBasicMaterial({ visible: false }));
    colpo.position.set(0, 2.5, 0.3);
    g.add(colpo);
    this._cliccabile(colpo, vuoto
      ? { titolo: "Cantiere", testo: "Nessun cantiere aperto: nessuna gara in Partecipo", colore: "#8b9096", oggetto: g, azione: () => this.apriCantiere() }
      : { titolo: `Cantiere ${dati.id_fonte}`, testo: `${dati.fase_nome} · lavori ${dati.lavori_breve}`, colore: "#e2762b",
        oggetto: g, azione: () => this.apriGara(dati.id_procedura) });
    g.position.copy(CANTIERE[i]);
    g.scale.setScalar(SCALA_LOTTO);
    this.cantiere.add(g);
  }

  _ricostruisciCantiere(lotti) {
    const firma = JSON.stringify(lotti.map((l) => [l.id_procedura, l.fase, l.scaglione, l.scadenza, l.lavori]));
    if (firma === this.firmaCantiere) return;
    this.firmaCantiere = firma;
    this.c.altriColpi = this.c.altriColpi.filter((m) => !this.cantiere.children.some((g) => g.children.includes(m)));
    this.cantiere.clear();
    this.lotti = [];
    const visibili = lotti.slice(0, CANTIERE.length);
    if (!visibili.length) this._lotto(null, 0, true);
    visibili.forEach((l, i) => this._lotto(l, i));
    if (lotti.length > CANTIERE.length) this._altriCantieri(lotti.length - CANTIERE.length);
  }

  _altriCantieri(n) {         // oltre 4 lotti: un cartello «+N altri cantieri» che apre il pannello Cantiere
    const g = new THREE.Group();
    const palo = materiale(0x5b4a3a);
    g.add(blocco(0.07, 1.3, 0.07, palo, -0.55, 0.65, 0), blocco(0.07, 1.3, 0.07, palo, 0.55, 0.65, 0));
    const tab = cartello(1.4, 0.7, (x, w, h) => {
      x.fillStyle = "#e2762b";
      x.fillRect(0, 0, w, h);
      x.fillStyle = "#fff";
      x.textAlign = "center";
      x.textBaseline = "middle";
      x.font = `800 ${h * 0.3}px ${FONT}`;
      x.fillText(`+${n} ${n === 1 ? "altro cantiere" : "altri cantieri"}`, w / 2, h * 0.38, w * 0.92);
      x.font = `500 ${h * 0.17}px ${FONT}`;
      x.fillText("clic per l'elenco", w / 2, h * 0.75);
    }, 260);
    tab.position.set(0, 1.05, 0.05);
    g.add(tab);
    g.position.copy(CARTELLO_ALTRI);
    g.rotation.y = Math.PI / 4;
    this.cantiere.add(g);
    this._cliccabile(tab, { titolo: "Altri cantieri", testo: `${n} lotti oltre i 4 in vista`, colore: "#e2762b",
      oggetto: g, azione: () => this.apriCantiere() });
  }

  aggiorna(luoghi) {
    this.dati = luoghi;
    this.faccia.userData.ridisegna(luoghi.bacheca);
    this._lampadine(luoghi.bacheca.servizi);
    this.foglio.userData.ridisegna(luoghi.calendario);
    this._ricostruisciCantiere(luoghi.cantiere.lotti);
    this.aggiornaArchivio(luoghi.archivio?.totale);
  }

  fotogramma(dt, t) {
    for (const l of this.lotti) {
      const lavora = l.fase === "chiusura";       // in chiusura la gru lavora e le luci lampeggiano
      if (lavora) {
        l.testa.rotation.y = l.verso + Math.sin(t * 0.25 + l.fase0) * 0.6;   // resta sopra il proprio lotto
        const su = 0.3 * Math.sin(t * 0.7 + l.fase0);
        l.cavo.scale.y = 1 + su;
        l.cavo.position.y = -0.55 - su * 0.7;
        l.gancio.position.y = -1.3 - su * 1.4;
      }
      const acceso = lavora && Math.sin(t * 4 + l.fase0) > 0;
      for (const luce of l.luci) luce.material.color.set(acceso ? 0xffa53a : 0x553311).multiplyScalar(acceso && this.luminoso ? 3 : 1);
    }
  }
}
