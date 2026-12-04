// Uffici interni (compito 10): pavimento, due pareti, una scrivania per agente. Ogni agente è una funzione del sistema
// (gare/agenti.py) e il suo stato viene dai dati veri (cruscotto_dati.stati_agenti). Nessun movimento finto:
//   lavoro  -> seduto, batte al computer (schermo che scorre, tasti che si accendono)
//   attesa  -> in piedi accanto alla scrivania
//   errore  -> in piedi, con il "!"
//   fermo   -> seduto, schermo spento, non fa niente
//   in arrivo (Email) -> grigio, non cliccabile, col cartello
import * as THREE from "three";
import * as SkeletonUtils from "three/addons/utils/SkeletonUtils.js";
import { COLORI_STATO, NOMI_STATO } from "./ripiego.js";
import { ricoloraModello } from "./colori.js";
import { esc, fumetto, personaggioInCodice } from "./scena.js";

const S2 = Math.SQRT1_2;
const daSchermo = (u, v) => new THREE.Vector3((u + v) * S2, 0, (v - u) * S2);
const PASSO = 4.0;                 // distanza fra le postazioni (in "schermo")
const ALTEZZA_AGENTE = 1.75;       // i personaggi in ufficio sono un po' più grandi che nel campus
const SEDUTO = { y: 0.12, x: -0.12 };  // il bacino sulla sedia (la posa "sit" dei Mini Characters)
const ALTO_SCRIVANIA = 0.8;
const C = { pavimento: 0xd8c9ad, listelli: 0xcbb995, muro: 0xf3efe7, zoccolo: 0xc9bca2, vetro: 0xa9c3d3,
  cornice: 0x5b6e82, spento: "#27303a", fondo: "#1f3550" };

// ---------------------------------------------------------------- mobili: modello del kit o forma in codice

function scatola(w, h, d, col) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshStandardMaterial({ color: col, roughness: 0.85 }));
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

function inCodice(nome) {          // dimensioni in metri della scena; lato lungo lungo z, fronte verso +x
  const g = new THREE.Group();
  const legno = 0xb08c68, metallo = 0x55606b;
  if (nome === "scrivania") {
    g.add(scatola(0.85, 0.06, 1.7, legno).translateY(ALTO_SCRIVANIA - 0.03));
    for (const z of [-0.78, 0.78]) g.add(scatola(0.75, ALTO_SCRIVANIA - 0.06, 0.06, legno).translateY((ALTO_SCRIVANIA - 0.06) / 2).translateZ(z));
  } else if (nome === "sedia") {
    g.add(scatola(0.5, 0.08, 0.5, 0x4c6a8a).translateY(0.45));
    g.add(scatola(0.08, 0.55, 0.5, 0x4c6a8a).translateY(0.75).translateX(-0.23));
    g.add(scatola(0.06, 0.42, 0.06, metallo).translateY(0.21));
  } else if (nome === "schermo") {
    g.add(scatola(0.05, 0.42, 0.7, metallo).translateY(0.36));
    g.add(scatola(0.06, 0.16, 0.06, metallo).translateY(0.08));
  } else if (nome === "tastiera") {
    g.add(scatola(0.22, 0.03, 0.6, metallo).translateY(0.015));
  } else if (nome === "pianta") {
    g.add(scatola(0.35, 0.4, 0.35, legno).translateY(0.2));
    const c = new THREE.Mesh(new THREE.IcosahedronGeometry(0.38, 0), new THREE.MeshStandardMaterial({ color: 0x7fa07a, flatShading: true }));
    c.position.y = 0.75;
    g.add(c);
  } else {                         // libreria
    g.add(scatola(0.45, 1.9, 1.0, legno).translateY(0.95));
  }
  return g;
}

// modelli del kit: ricolorati, centrati sulla base, con la stessa scala per tutti (quella della scrivania)
export async function caricaMobili(caricaGlb, loader, voce) {
  const mobili = {};
  if (!voce) return mobili;
  let scala = null;
  for (const nome of ["scrivania", "sedia", "schermo", "tastiera", "pianta", "libreria"]) {
    if (!voce[nome]) continue;
    const gltf = await caricaGlb(loader, voce[nome]);
    if (!gltf) continue;
    const m = gltf.scene;
    ricoloraModello(m, "mobili");
    const dim = new THREE.Box3().setFromObject(m).getSize(new THREE.Vector3());
    if (nome === "scrivania") scala = (voce.larghezza_scrivania || 1.7) / Math.max(dim.x, dim.z);
    mobili[nome] = m;
  }
  if (!scala) return {};           // senza scrivania niente kit: tutto in codice, proporzioni coerenti
  for (const [nome, m] of Object.entries(mobili)) {
    m.scale.setScalar(scala);
    const box = new THREE.Box3().setFromObject(m);
    const c = box.getCenter(new THREE.Vector3());
    m.position.set(-c.x, -box.min.y, -c.z);
    const g = new THREE.Group();
    g.add(m);
    mobili[nome] = g;
  }
  return mobili;
}

// ---------------------------------------------------------------- schermo e tasti (si muovono solo "al lavoro")

function schermo() {
  const tela = document.createElement("canvas");
  tela.width = 128;
  tela.height = 80;
  const tex = new THREE.CanvasTexture(tela);
  tex.colorSpace = THREE.SRGBColorSpace;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(0.62, 0.36), new THREE.MeshBasicMaterial({ map: tex, toneMapped: false }));
  return { m, tela, ctx: tela.getContext("2d"), tex, righe: [], prossima: 0, stato: null };
}

function disegnaSchermo(s, stato, t) {
  const x = s.ctx;
  if (stato !== "lavoro") {
    if (s.stato === stato) return;
    x.fillStyle = stato === "attesa" || stato === "errore" ? "#33475c" : C.spento;
    x.fillRect(0, 0, 128, 80);
    if (stato === "attesa" || stato === "errore") {     // in pausa: una schermata ferma
      x.fillStyle = stato === "errore" ? COLORI_STATO.errore : "#8fb3cf";
      x.fillRect(10, 12, 60, 6);
      x.fillStyle = "#6f8aa3";
      for (let i = 0; i < 4; i++) x.fillRect(10, 28 + i * 11, 40 + ((i * 29) % 60), 4);
    }
    s.stato = stato;
    s.tex.needsUpdate = true;
    return;
  }
  if (t < s.prossima && s.stato === stato) return;
  s.stato = stato;
  s.prossima = t + 0.18;
  if (!s.righe.length) for (let i = 0; i < 7; i++) s.righe.push(14 + Math.random() * 90);
  s.righe.shift();                                     // il testo scorre: una riga nuova in fondo
  s.righe.push(Math.random() < 0.15 ? 0 : 14 + Math.random() * 90);
  x.fillStyle = C.fondo;
  x.fillRect(0, 0, 128, 80);
  s.righe.forEach((l, i) => {
    x.fillStyle = i === s.righe.length - 1 ? "#cfe7d9" : "#7fb0a0";
    x.fillRect(8, 6 + i * 10, l, 5);
  });
  x.fillStyle = "#cfe7d9";                              // cursore
  if (Math.floor(t * 4) % 2) x.fillRect(10 + s.righe.at(-1), 66, 6, 6);
  s.tex.needsUpdate = true;
}

// "sta scrivendo": tre puntini sopra il monitor (lo schermo guarda l'agente, da qui se ne vede il retro)
function staScrivendo() {
  const tela = document.createElement("canvas");
  tela.width = 96;
  tela.height = 48;
  const tex = new THREE.CanvasTexture(tela);
  tex.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, toneMapped: false }));
  s.scale.set(0.84, 0.42, 1);
  s.visible = false;
  return { s, ctx: tela.getContext("2d"), tex, passo: -1 };
}

function disegnaPuntini(b, t) {
  const passo = Math.floor(t * 4) % 4;
  if (passo === b.passo) return;
  b.passo = passo;
  const x = b.ctx;
  x.clearRect(0, 0, 96, 48);
  x.fillStyle = "rgba(251,250,247,0.96)";
  x.beginPath();
  x.roundRect(4, 4, 88, 34, 17);
  x.fill();
  x.beginPath();                       // codina verso il monitor
  x.moveTo(40, 37); x.lineTo(48, 46); x.lineTo(54, 37);
  x.fill();
  for (let i = 0; i < 3; i++) {
    x.fillStyle = i === passo ? COLORI_STATO.lavoro : "#b9c7c0";
    x.beginPath();
    x.arc(28 + i * 20, 21, 6, 0, Math.PI * 2);
    x.fill();
  }
  b.tex.needsUpdate = true;
}

function cartello(testo) {           // "IN ARRIVO" sulla parete dell'ufficio Email
  const c = document.createElement("canvas");
  c.width = 512;
  c.height = 128;
  const x = c.getContext("2d");
  x.fillStyle = "#d9a03f";
  x.fillRect(0, 0, 512, 128);
  x.fillStyle = "#26313b";
  for (let i = -2; i < 12; i++) {    // bande da cantiere sui bordi
    x.beginPath();
    x.moveTo(i * 48, 0); x.lineTo(i * 48 + 24, 0); x.lineTo(i * 48 - 8, 18); x.lineTo(i * 48 - 32, 18);
    x.fill();
    x.beginPath();
    x.moveTo(i * 48, 110); x.lineTo(i * 48 + 24, 110); x.lineTo(i * 48 - 8, 128); x.lineTo(i * 48 - 32, 128);
    x.fill();
  }
  x.font = "bold 62px 'Segoe UI', sans-serif";
  x.textAlign = "center";
  x.textBaseline = "middle";
  x.fillText(testo, 256, 66);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return new THREE.Mesh(new THREE.PlaneGeometry(2.6, 0.65), new THREE.MeshBasicMaterial({ map: tex, toneMapped: false }));
}

// ---------------------------------------------------------------- l'ufficio

export class Ufficio {
  constructor({ chiave, nome, agenti, mobili, persone, catalogo, strato }) {
    this.chiave = chiave;
    this.nome = nome;
    this.mobili = mobili;
    this.persone = persone;
    this.catalogo = catalogo;
    this.strato = strato;
    this.radice = new THREE.Group();
    this.radice.visible = false;
    this.postazioni = {};
    const n = agenti.length;
    const posti = agenti.map((_, i) => daSchermo((i - (n - 1) / 2) * PASSO, 0.5));
    const estensione = Math.max(...posti.map((p) => Math.max(Math.abs(p.x), Math.abs(p.z))));
    this.lato = Math.max(6.6, 2 * (estensione + 2.1));
    this.centro = new THREE.Vector3(0, 0.9, 0);
    this._stanza(agenti.every((a) => !a.attivo));
    agenti.forEach((a, i) => this._postazione(a, posti[i], i));
  }

  _mobile(nome) {
    const m = this.mobili[nome];
    return m ? m.clone() : inCodice(nome);
  }

  _stanza(inArrivo) {
    const L = this.lato, H = 2.9;
    const pav = scatola(L, 0.2, L, C.pavimento);
    pav.position.y = -0.1;
    pav.castShadow = false;
    this.radice.add(pav);
    for (let i = 1; i < 8; i++) {           // listelli del parquet
      const l = scatola(0.02, 0.005, L, C.listelli);
      l.castShadow = false;
      l.position.set(-L / 2 + (i * L) / 8, 0.002, 0);
      this.radice.add(l);
    }
    const muro = (w, d, x, z) => {
      const m = scatola(w, H, d, C.muro);
      m.castShadow = false;
      m.position.set(x, H / 2, z);
      this.radice.add(m);
      const zoc = scatola(w + 0.02, 0.14, d + 0.02, C.zoccolo);
      zoc.castShadow = false;
      zoc.position.set(x, 0.07, z);
      this.radice.add(zoc);
    };
    muro(0.2, L, -L / 2 - 0.1, 0);          // parete in fondo a sinistra
    muro(L + 0.2, 0.2, -0.1, -L / 2 - 0.1); // parete in fondo a destra
    for (const k of [-0.22, 0.22]) {        // due finestre sulla parete destra
      const f = scatola(1.3, 1.0, 0.04, C.vetro);
      f.castShadow = false;
      f.position.set(k * L, 1.65, -L / 2 + 0.02);
      this.radice.add(f);
      const c = scatola(1.42, 0.08, 0.08, C.cornice);
      c.position.set(k * L, 1.1, -L / 2 + 0.04);
      this.radice.add(c);
    }
    const lib = this._mobile("libreria");    // una libreria contro la parete sinistra
    lib.rotation.y = Math.PI / 2;
    lib.position.set(-L / 2 + 0.3, 0, -L / 2 + 1.4);
    this.radice.add(lib);
    const p = this._mobile("pianta");
    p.position.set(-L / 2 + 0.55, 0, L / 2 - 0.7);
    this.radice.add(p);
    if (inArrivo) {
      const c = cartello("IN ARRIVO");
      c.position.set(0, 2.3, -L / 2 + 0.03);
      this.radice.add(c);
    }
  }

  _personaggio(a) {
    const grigio = !a.attivo;
    const elenco = grigio ? (this.personeGrigie ??= this._grigie()) : this.persone;
    if (!elenco.length) {
      const o = personaggioInCodice(a.personaggio + 1);
      if (grigio) o.traverse((n) => { if (n.isMesh) n.material = new THREE.MeshStandardMaterial({ color: 0xb9bec4 }); });
      o.scale.setScalar(ALTEZZA_AGENTE / 1.6);
      return { oggetto: o, mixer: null, azioni: {} };
    }
    const { gltf, alto } = elenco[a.personaggio % elenco.length];
    const oggetto = SkeletonUtils.clone(gltf.scene);
    oggetto.scale.setScalar(ALTEZZA_AGENTE / alto);
    const mixer = new THREE.AnimationMixer(oggetto);
    const azioni = {};
    for (const [k, nome] of [["seduto", "sit"], ["fermo", this.catalogo.personaggi?.fermo || "idle"]]) {
      const clip = gltf.animations.find((x) => x.name === nome);
      if (clip) azioni[k] = mixer.clipAction(clip);
    }
    return { oggetto, mixer, azioni };
  }

  _grigie() {                          // gli agenti "in arrivo": stessi personaggi, tutti grigi
    return this.persone.map(({ gltf, alto }) => {
      const scena = SkeletonUtils.clone(gltf.scene);
      ricoloraModello(scena, "grigio");
      return { gltf: { scene: scena, animations: gltf.animations }, alto };
    });
  }

  _postazione(a, pos, i) {
    const g = new THREE.Group();
    g.position.copy(pos);
    this.radice.add(g);
    const scrivania = this._mobile("scrivania");
    scrivania.position.set(0.95, 0, 0);
    scrivania.rotation.y = Math.PI / 2;
    const piano = this.mobili.scrivania ? new THREE.Box3().setFromObject(scrivania).max.y : ALTO_SCRIVANIA;
    g.add(scrivania);    // (le misure prima di appenderli: coordinate della postazione)
    const sedia = this._mobile("sedia");
    sedia.rotation.y = Math.PI / 2;
    g.add(sedia);
    const monitor = this._mobile("schermo");
    monitor.rotation.y = -Math.PI / 2;
    monitor.position.set(1.15, piano, 0);
    const bm = new THREE.Box3().setFromObject(monitor);
    g.add(monitor);
    const tastiera = this._mobile("tastiera");
    tastiera.rotation.y = -Math.PI / 2;
    tastiera.position.set(0.72, piano, 0);
    g.add(tastiera);
    const sch = schermo();               // lo schermo vero e proprio: davanti al monitor, verso l'agente
    sch.m.position.set(bm.min.x - 0.012, (bm.min.y + bm.max.y) / 2 + 0.06, 0);
    sch.m.rotation.y = -Math.PI / 2;
    g.add(sch.m);
    const tasto = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.03, 0.06), new THREE.MeshBasicMaterial({ color: 0xbff5d6 }));
    tasto.visible = false;
    g.add(tasto);
    const puntini = staScrivendo();
    puntini.s.position.set(1.15, bm.max.y + 0.32, 0);
    g.add(puntini.s);
    if (i % 2 === 1) {                   // qualche pianta fra le scrivanie
      const p = this._mobile("pianta");
      p.scale.multiplyScalar(0.8);
      p.position.set(1.0, 0, -1.45);
      g.add(p);
    }

    const pers = this._personaggio(a);
    g.add(pers.oggetto);
    const anello = new THREE.Mesh(new THREE.RingGeometry(1.05, 1.25, 40),
      new THREE.MeshBasicMaterial({ color: COLORI_STATO.fermo, transparent: true, opacity: 0.8 }));
    anello.rotation.x = -Math.PI / 2;
    anello.position.set(0.35, 0.012, 0.2);
    g.add(anello);
    const colpo = new THREE.Mesh(new THREE.BoxGeometry(2.4, 2.4, 2.6), new THREE.MeshBasicMaterial({ visible: false }));
    colpo.position.set(0.4, 1.2, 0.2);
    colpo.userData.agente = a.chiave;
    g.add(colpo);
    const etichetta = document.createElement("div");
    etichetta.className = "etichetta agente";
    this.strato.appendChild(etichetta);
    this.postazioni[a.chiave] = { a, g, pers, anello, colpo, etichetta, schermo: sch, tasto, puntini, tastiera, piano,
      fumetto: null, stato: null, scala: 1 };
  }

  get colpi() {
    return Object.values(this.postazioni).map((p) => p.colpo);
  }

  aggiorna(agenti, scelto) {
    for (const a of agenti) {
      const p = this.postazioni[a.chiave];
      if (!p) continue;
      p.a = a;
      const c = COLORI_STATO[a.stato];
      p.anello.material.color.set(c);
      p.etichetta.className = `etichetta agente ${a.stato}${scelto === a.chiave ? " scelto" : ""}`;
      p.etichetta.style.setProperty("--colore", c);
      p.etichetta.innerHTML = `<b><span class="pallino"></span>${esc(a.nome)}</b><span class="numeri">(${esc(a.funzione)})</span>`;
      if (p.stato !== a.stato) this._posa(p, a.stato);
    }
  }

  _posa(p, stato) {
    p.stato = stato;
    const { oggetto, azioni } = p.pers;
    const inPiedi = stato === "attesa" || stato === "errore";
    Object.values(azioni).forEach((x) => x.stop());
    if (inPiedi) {                       // accanto alla scrivania, girato verso chi guarda
      oggetto.position.set(-0.15, 0, 1.15);
      oggetto.rotation.set(0, Math.PI / 4, 0);
      azioni.fermo?.play();
    } else {                             // seduto alla scrivania, verso lo schermo
      oggetto.position.set(SEDUTO.x, SEDUTO.y, 0);
      oggetto.rotation.set(0, Math.PI / 2, 0);
      const a = azioni.seduto;
      if (a) {
        a.play();
        a.timeScale = stato === "lavoro" ? 1 : 0;   // fermo: la posa, senza respiro finto
      }
    }
    if (p.fumetto) {
      oggetto.remove(p.fumetto);
      p.fumetto = null;
    }
    if (stato === "errore") {
      const f = fumetto("!", COLORI_STATO.errore);
      const s = oggetto.scale.x;
      f.position.y = 2.2 / s;
      f.scale.multiplyScalar(1 / s);
      oggetto.add(f);
      p.fumetto = f;
    }
    p.tasto.visible = stato === "lavoro";
    p.puntini.s.visible = stato === "lavoro";
  }

  fotogramma(dt, t, camera, w, h, sopra) {
    for (const [k, p] of Object.entries(this.postazioni)) {
      p.pers.mixer?.update(dt);
      disegnaSchermo(p.schermo, p.stato, t);
      if (p.stato === "lavoro") disegnaPuntini(p.puntini, t);
      const lavora = p.stato === "lavoro";
      if (lavora && t > (p.prossimoTasto || 0)) {     // un tasto alla volta si accende: batte al computer
        p.prossimoTasto = t + 0.08 + Math.random() * 0.1;
        p.tasto.position.set(0.66 + Math.random() * 0.12, p.piano + 0.03, -0.25 + Math.random() * 0.5);
      }
      const evid = sopra === k && p.a.attivo;
      p.scala += ((evid ? 1.05 : 1) - p.scala) * Math.min(1, dt * 12);
      p.pers.oggetto.scale.setScalar((p.pers.base ??= p.pers.oggetto.scale.x) * p.scala);
      const impulso = lavora || p.stato === "errore" ? 0.55 + 0.45 * Math.sin(t * (p.stato === "errore" ? 6 : 3)) : 1;
      p.anello.material.opacity = 0.3 + 0.5 * impulso;
      p.etichetta.classList.toggle("sopra", evid);
      const v = p.g.position.clone().add(new THREE.Vector3(0, 2.15, 0)).project(camera);
      p.etichetta.style.left = `${((v.x + 1) / 2) * w}px`;
      p.etichetta.style.top = `${((1 - v.y) / 2) * h}px`;
    }
  }

  mostra(visibile) {
    this.radice.visible = visibile;
    for (const p of Object.values(this.postazioni)) p.etichetta.hidden = !visibile;
  }

  riquadro(chiave) {                   // il testo del riquadro al passaggio del mouse
    const a = this.postazioni[chiave]?.a;
    if (!a) return null;
    return { colore: COLORI_STATO[a.stato], html: `<h4>${esc(a.nome)} · ${NOMI_STATO[a.stato]}</h4>`
      + `<div class="motivo" style="color:${COLORI_STATO[a.stato]}">${esc(a.funzione)}</div>`
      + `<div>${esc(a.motivo)}</div>`
      + (a.attivo ? `<div class="apri">Clic per aprire il pannello</div>` : "") };
  }
}
