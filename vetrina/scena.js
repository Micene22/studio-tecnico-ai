// Campus isometrico della Home (compito 9). Ogni edificio è un reparto; lo stato viene dal database (Python).
// Edifici e personaggi: modello .glb se è elencato in modelli/catalogo.json e il file c'è, altrimenti forma in codice.
// Nessun movimento finto: i personaggi camminano solo per i reparti "al lavoro".
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import * as SkeletonUtils from "three/addons/utils/SkeletonUtils.js";
import { COLORI_STATO, NOMI_STATO } from "./ripiego.js";
import { PELLE_MINI, ricoloraModello } from "./colori.js";
import { Ufficio, caricaMobili } from "./ufficio.js";
import { Mondo, Effetti } from "./mondo.js";

// ---------------------------------------------------------------- palette (nostra: toni sobri, un accento per stato)
const P = {
  prato: 0xb3c5a3, bordo: 0x8fa182, zoccolo: 0xcbbd9e, vialetto: 0xebe4d4, piazza: 0xe3d9c4,
  muro: 0xf3efe7, muroB: 0xe6dfd2, tetto: 0x45566a, tettoB: 0x5b6e82, legno: 0xa88462, vetro: 0x7f97aa,
  luce: 0xffd98f, grigio: 0xc9cdd1, grigioScuro: 0x9ea4ab, tronco: 0x8a6b4f, acqua: 0x8fbad0,
  chiome: [0x7fa07a, 0x6c9170, 0x93b18a, 0x86a77f], pelle: [0xe8c4a0, 0xc99a74, 0x9c6f4e, 0xf0d2b6],
  abiti: [0x2f5d8a, 0x5b7c99, 0x77698c, 0x4f7f6f, 0xb06a4f, 0x8a6f4b], capelli: [0x3b2f2a, 0x6b4a32, 0x1f1f24, 0xb08a5a],
};
const colore = (hex) => new THREE.Color(hex);
const S2 = Math.SQRT1_2;
// posizioni in coordinate "di schermo" (u verso destra, v verso chi guarda) convertite nel piano x/z
const daSchermo = (u, v) => new THREE.Vector3((u + v) * S2, 0, (v - u) * S2);

const PIAZZA = daSchermo(0, 6.5);
export const PODIO = daSchermo(0, 12.6);     // vista a tutto schermo (compito 12): l'area del Podio davanti alla piazza
// Fase 3: la Bacheca in piazza, il Calendario davanti allo Scadenziario
export const BACHECA = daSchermo(-6.6, 8.0);
export const CALENDARIO = daSchermo(10.9, 5.0);
// compito 16: l'Archivio, lo schedario all'ingresso della torre Gare (tutte le gare, con filtri e ricerca)
export const ARCHIVIO = daSchermo(-4.0, 4.2);
// Cantiere: fino a 4 lotti in fila lungo la strada davanti a sinistra, tra la torre Gare e la strada (x/z del mondo,
// lotti allineati alle strade). Le distanze le controlla tests/test_gioco.py (nessuna sovrapposizione).
export const SCALA_LOTTO = 0.8;
export const LATO_LOTTO = 3.9;
export const CANTIERE = [[-2.7, 13.8], [-6.6, 13.8], [-10.5, 13.8], [-14.4, 13.8]].map(([x, z]) => new THREE.Vector3(x, 0, z));
export const CARTELLO_ALTRI = new THREE.Vector3(0.6, 0, 15.6);
const ZONE_LUOGHI = [[PODIO, 5.4], [BACHECA, 2.2], [CALENDARIO, 2.4], [ARCHIVIO, 1.3], ...CANTIERE.map((p) => [p, 2.7]), [CARTELLO_ALTRI, 1]];
export { daSchermo };
const MASSIMO_PERSONAGGI = 5;
const DISPOSIZIONE = {
  gare: { pos: daSchermo(-7.6, 1.8), forma: "torre" },
  schede: { pos: daSchermo(0, -2.2), forma: "biblioteca" },
  scadenziario: { pos: daSchermo(7.6, 1.8), forma: "orologio" },
  email: { pos: daSchermo(-10.8, -6.8), forma: "posta" },
  contabilita: { pos: daSchermo(10.8, -6.8), forma: "banca" },
  archivio_studio: { pos: daSchermo(12.6, -1.4), forma: "schedario" },   // compito 17: documenti dello studio
  redazione: { pos: daSchermo(-12.6, -1.4), forma: "redazione" },          // compito 17: le bozze della Domanda
};

// ---------------------------------------------------------------- utilità geometriche

function scatola(w, h, d, col, { ombra = true } = {}) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshStandardMaterial({ color: col, roughness: 0.9 }));
  m.castShadow = ombra;
  m.receiveShadow = true;
  return m;
}

function cilindro(rSu, rGiu, h, col, segmenti = 16) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(rSu, rGiu, h, segmenti),
    new THREE.MeshStandardMaterial({ color: col, roughness: 0.85 }));
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

function tettoAFalde(w, h, d, col) {
  const forma = new THREE.Shape();
  forma.moveTo(-w / 2, 0);
  forma.lineTo(w / 2, 0);
  forma.lineTo(0, h);
  forma.closePath();
  const g = new THREE.ExtrudeGeometry(forma, { depth: d, bevelEnabled: false });
  g.translate(0, 0, -d / 2);
  const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: col, roughness: 0.8, flatShading: true }));
  m.castShadow = true;
  return m;
}

// finestre di una facciata: un InstancedMesh per edificio, accese/spente per istanza
function finestre(w, h, d, { piani, daY = 0.9, passoY = 1.15, colonne }) {
  const posti = [];
  for (let p = 0; p < piani; p++) {
    const y = daY + p * passoY;
    const cz = colonne(w);
    for (let i = 0; i < cz; i++) posti.push({ pos: [(-w / 2) + (i + 0.5) * (w / cz), y, d / 2 + 0.03], rotY: 0 });
    const cx = colonne(d);
    for (let i = 0; i < cx; i++) posti.push({ pos: [w / 2 + 0.03, y, (d / 2) - (i + 0.5) * (d / cx)], rotY: Math.PI / 2 });
  }
  const mesh = new THREE.InstancedMesh(new THREE.BoxGeometry(0.42, 0.55, 0.04),
    new THREE.MeshBasicMaterial({ color: 0xffffff }), posti.length);
  const o = new THREE.Object3D();
  posti.forEach((p, i) => {
    o.position.set(...p.pos);
    o.rotation.set(0, p.rotY, 0);
    o.updateMatrix();
    mesh.setMatrixAt(i, o.matrix);
    mesh.setColorAt(i, colore(P.vetro));
  });
  return mesh;
}

// ---------------------------------------------------------------- edifici in codice (uno stile per reparto)

function edificioInCodice(forma, grigio) {
  const g = new THREE.Group();
  const muro = grigio ? P.grigio : P.muro;
  const tetto = grigio ? P.grigioScuro : P.tetto;
  let w, h, d, vetri, cima;
  if (forma === "torre") {            // Gare: torre della ricerca con antenna
    [w, h, d] = [3.4, 6.2, 3.4];
    g.add(posa(scatola(w, h, d, muro), 0, h / 2, 0));
    g.add(posa(scatola(w + 0.3, 0.35, d + 0.3, tetto), 0, h + 0.17, 0));
    g.add(posa(scatola(w + 0.5, 0.9, d + 0.5, grigio ? P.grigio : P.muroB), 0, 0.45, 0));
    aggiungiParabola(g, h, muro);
    vetri = finestre(w, h, d, { piani: 5, daY: 1.35, colonne: () => 3 });
    cima = h + 2.4;
  } else if (forma === "biblioteca") { // Schede: biblioteca dei disciplinari
    [w, h, d] = [6.2, 3.2, 4.2];
    g.add(posa(scatola(w + 0.6, 0.45, d + 0.8, grigio ? P.grigio : P.muroB), 0, 0.22, 0.1));
    g.add(posa(scatola(w, h, d, muro), 0, h / 2 + 0.4, 0));
    g.add(posa(tettoAFalde(w + 0.5, 1.5, d + 0.4, tetto), 0, h + 0.4, 0));
    for (let i = 0; i < 4; i++) {
      g.add(posa(cilindro(0.18, 0.2, h, P.muroB, 10), -w / 2 + 0.9 + i * ((w - 1.8) / 3), h / 2 + 0.4, d / 2 + 0.45));
    }
    // pile di "schede" sul fianco
    [0x2f5d8a, 0xd9a03f, 0x4f7f6f, 0x77698c].forEach((c, i) =>
      g.add(posa(scatola(0.9, 0.18, 0.6, grigio ? P.grigioScuro : c), w / 2 + 0.75, 0.55 + i * 0.19, 1 - (i % 2) * 0.08)));
    vetri = finestre(w, h, d, { piani: 2, daY: 1.45, passoY: 1.25, colonne: (l) => Math.round(l / 1.1) });
    cima = h + 2.2;
  } else if (forma === "orologio") {  // Scadenziario: torre dell'orologio
    [w, h, d] = [3.6, 4.6, 3.6];
    g.add(posa(scatola(w + 0.5, 0.7, d + 0.5, grigio ? P.grigio : P.muroB), 0, 0.35, 0));
    g.add(posa(scatola(w, h, d, muro), 0, h / 2, 0));
    g.add(posa(scatola(2.0, 1.6, 2.0, muro), 0, h + 0.8, 0));
    const punta = new THREE.Mesh(new THREE.ConeGeometry(1.65, 1.5, 4), new THREE.MeshStandardMaterial({ color: tetto, flatShading: true }));
    punta.rotation.y = Math.PI / 4;
    punta.castShadow = true;
    g.add(posa(punta, 0, h + 2.35, 0));
    aggiungiOrologio(g, h + 0.8, 1.0, 1.0);
    vetri = finestre(w, h, d, { piani: 3, daY: 1.25, passoY: 1.2, colonne: () => 3 });
    cima = h + 3.3;
  } else if (forma === "posta") {     // Email (in arrivo)
    [w, h, d] = [3.6, 2.8, 3.2];
    g.add(posa(scatola(w, h, d, muro), 0, h / 2, 0));
    g.add(posa(tettoAFalde(w + 0.4, 1.2, d + 0.3, tetto), 0, h, 0));
    g.add(posa(scatola(0.35, 0.5, 0.3, P.grigioScuro), 1.2, 0.25 + 0.6, d / 2 + 0.9));
    g.add(posa(cilindro(0.04, 0.04, 0.6, P.grigioScuro, 6), 1.2, 0.3, d / 2 + 0.9));
    vetri = finestre(w, h, d, { piani: 2, daY: 0.9, passoY: 1.0, colonne: () => 3 });
    cima = h + 1.6;
  } else if (forma === "schedario") { // Archivio dello studio (compito 17): basso, con i cassetti sulla facciata
    [w, h, d] = [5.0, 2.6, 3.4];
    g.add(posa(scatola(w + 0.5, 0.45, d + 0.5, grigio ? P.grigio : P.muroB), 0, 0.22, 0));
    g.add(posa(scatola(w, h, d, muro), 0, h / 2 + 0.4, 0));
    g.add(posa(scatola(w + 0.4, 0.35, d + 0.4, tetto), 0, h + 0.57, 0));
    // la cassettiera sul fronte: tre colonne di cassetti con le maniglie
    for (let c = 0; c < 3; c++) {
      for (let k = 0; k < 3; k++) {
        const x = -1.45 + c * 1.45, y = 0.85 + k * 0.62;
        g.add(posa(scatola(1.2, 0.5, 0.12, grigio ? P.grigioScuro : P.legno), x, y, d / 2 + 0.06));
        g.add(posa(scatola(0.34, 0.07, 0.06, P.tetto, { ombra: false }), x, y + 0.05, d / 2 + 0.15));
      }
    }
    vetri = finestre(w, h, d, { piani: 1, daY: 2.62, passoY: 1.0, colonne: (l) => Math.max(2, Math.round(l / 1.4)) });
    cima = h + 1.4;
  } else if (forma === "redazione") { // Ufficio Redazione (compito 17): il foglio scritto sulla facciata e la matita sul tetto
    [w, h, d] = [4.4, 2.9, 3.4];
    g.add(posa(scatola(w + 0.5, 0.45, d + 0.5, grigio ? P.grigio : P.muroB), 0, 0.22, 0));
    g.add(posa(scatola(w, h, d, muro), 0, h / 2 + 0.4, 0));
    g.add(posa(tettoAFalde(w + 0.4, 1.1, d + 0.3, tetto), 0, h + 0.4, 0));
    g.add(posa(scatola(1.5, 2.0, 0.1, 0xfbfaf6), 0, 1.65, d / 2 + 0.07));
    for (let i = 0; i < 5; i++) g.add(posa(scatola(i === 4 ? 0.6 : 1.1, 0.08, 0.04, P.tetto, { ombra: false }), i === 4 ? -0.25 : 0, 2.35 - i * 0.32, d / 2 + 0.14));
    const matita = new THREE.Group();
    matita.add(posa(cilindro(0.14, 0.14, 1.7, 0xd9a03f, 6), 0, 0.85, 0), posa(cilindro(0.14, 0.02, 0.35, P.legno, 6), 0, -0.17, 0));
    matita.rotation.z = -0.5;
    g.add(posa(matita, 1.3, h + 1.2, 0.4));
    vetri = finestre(w, h, d, { piani: 2, daY: 1.2, passoY: 1.1, colonne: (l) => (l > 4 ? 4 : 3) });
    cima = h + 2.4;
  } else {                            // Contabilità (in arrivo)
    [w, h, d] = [4.2, 3.2, 3.4];
    g.add(posa(scatola(w + 0.4, 0.4, d + 0.4, P.grigio), 0, 0.2, 0));
    g.add(posa(scatola(w, h, d, muro), 0, h / 2 + 0.3, 0));
    g.add(posa(scatola(w + 0.3, 0.3, d + 0.3, tetto), 0, h + 0.45, 0));
    for (let i = 0; i < 3; i++) g.add(posa(cilindro(0.16, 0.16, h, P.grigio, 8), -1.2 + i * 1.2, h / 2 + 0.3, d / 2 + 0.35));
    vetri = finestre(w, h, d, { piani: 2, daY: 1.2, passoY: 1.0, colonne: () => 3 });
    cima = h + 1.2;
  }
  g.add(vetri);
  g.userData.vetri = vetri;
  return { gruppo: g, w, d, cima };
}

// accessori nostri, anche sopra i modelli del kit: la parabola della ricerca e l'orologio delle scadenze
function aggiungiParabola(g, y, col) {
  const asta = posa(cilindro(0.07, 0.09, 1.6, P.tettoB, 8), 0, y + 0.8, 0);
  g.add(asta);
  const parabola = new THREE.Group();
  const piatto = new THREE.Mesh(new THREE.SphereGeometry(0.62, 16, 8, 0, Math.PI * 2, 0, Math.PI / 3.2),
    new THREE.MeshStandardMaterial({ color: col, roughness: 0.6, side: THREE.DoubleSide }));
  piatto.rotation.x = -Math.PI / 2.4;
  parabola.add(piatto);
  parabola.position.set(0, y + 1.4, 0);
  g.add(parabola);
  g.userData.parabola = parabola;
  return y + 2.1;
}

function aggiungiOrologio(g, y, fronte, fianco) {   // quadranti sulla facciata (+z) e sul fianco destro (+x)
  const quadrante = new THREE.Mesh(new THREE.CircleGeometry(0.62, 32), new THREE.MeshStandardMaterial({ color: 0xfbfaf6 }));
  quadrante.castShadow = false;
  g.add(posa(quadrante, 0, y, fronte + 0.02));
  const q2 = quadrante.clone();
  q2.rotation.y = Math.PI / 2;
  g.add(posa(q2, fianco + 0.02, y, 0));
  g.userData.lancette = [];
  for (const [x, z, rot] of [[0, fronte + 0.04, 0], [fianco + 0.04, 0, Math.PI / 2]]) {
    const coppia = [[0.05, 0.36], [0.035, 0.52]].map(([s, l]) => {
      const pivot = new THREE.Group();
      const m = new THREE.Mesh(new THREE.BoxGeometry(s, l, 0.02), new THREE.MeshBasicMaterial({ color: 0x26313b }));
      m.position.y = l / 2;
      pivot.add(m);
      const supporto = new THREE.Group();
      supporto.position.set(x, y, z);
      supporto.rotation.y = rot;
      supporto.add(pivot);
      g.add(supporto);
      return pivot;
    });
    g.userData.lancette.push(coppia);
  }
}

function posa(oggetto, x, y, z) {
  oggetto.position.set(x, y, z);
  return oggetto;
}

// ---------------------------------------------------------------- personaggi in codice

export function personaggioInCodice(seme) {
  const g = new THREE.Group();
  const scegli = (lista) => lista[seme % lista.length];
  const abito = new THREE.MeshStandardMaterial({ color: scegli(P.abiti), roughness: 0.9 });
  const scuro = new THREE.MeshStandardMaterial({ color: 0x3a4450, roughness: 0.9 });
  const corpo = new THREE.Mesh(new THREE.CapsuleGeometry(0.24, 0.42, 4, 10), abito);
  corpo.position.y = 0.88;
  const testa = new THREE.Mesh(new THREE.SphereGeometry(0.2, 14, 10),
    new THREE.MeshStandardMaterial({ color: P.pelle[(seme * 7) % P.pelle.length], roughness: 0.8 }));
  testa.position.y = 1.42;
  const capelli = new THREE.Mesh(new THREE.SphereGeometry(0.21, 14, 8, 0, Math.PI * 2, 0, Math.PI / 2),
    new THREE.MeshStandardMaterial({ color: P.capelli[(seme * 3) % P.capelli.length], roughness: 1 }));
  capelli.position.y = 1.45;
  const gambe = [-0.1, 0.1].map((x) => {
    const pivot = new THREE.Group();
    const gamba = new THREE.Mesh(new THREE.BoxGeometry(0.13, 0.5, 0.15), scuro);
    gamba.position.y = -0.25;
    pivot.add(gamba);
    pivot.position.set(x, 0.55, 0);
    return pivot;
  });
  [corpo, testa, capelli].forEach((m) => { m.castShadow = true; g.add(m); });
  gambe.forEach((p) => { p.children[0].castShadow = true; g.add(p); });
  g.userData.gambe = gambe;
  g.userData.corpo = corpo;
  return g;
}

export function fumetto(testo, coloreFondo) {   // "!" sopra il personaggio quando il reparto è in errore
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const x = c.getContext("2d");
  x.fillStyle = coloreFondo;
  x.beginPath();
  x.arc(32, 32, 28, 0, Math.PI * 2);
  x.fill();
  x.fillStyle = "#fff";
  x.font = "bold 40px sans-serif";
  x.textAlign = "center";
  x.textBaseline = "middle";
  x.fillText(testo, 32, 34);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false }));
  s.scale.set(0.6, 0.6, 1);
  return s;
}

// ---------------------------------------------------------------- modelli .glb facoltativi

async function caricaCatalogo() {
  try {
    const r = await fetch("modelli/catalogo.json", { cache: "no-store" });
    return r.ok ? await r.json() : {};
  } catch {
    return {};
  }
}

async function caricaGlb(loader, file) {
  try {
    return await loader.loadAsync(`modelli/${file}`);
  } catch (e) {
    console.warn(`Modello ${file} non disponibile: uso la forma in codice`, e);
    return null;
  }
}

// ---------------------------------------------------------------- la scena

export class Campus {
  // opzioni.gioco: vista a tutto schermo (compito 12): camera prospettica bassa, mondo esteso, qualità alta/bassa
  constructor(contenitore, apri, opzioni = {}) {
    this.gioco = !!opzioni.gioco;
    this.qualita = opzioni.qualita === "bassa" ? "bassa" : "alta";
    this.margineAlto = opzioni.margineAlto || 0;   // px coperti in alto (la barra della vista a tutto schermo)
    this.altriColpi = [];       // oggetti cliccabili aggiunti da fuori (Podio): userData {titolo, testo, azione}
    this.ultimoInput = performance.now();
    this.contenitore = contenitore;
    this.apri = apri;
    this.tela = contenitore.querySelector("#tela");
    this.strato = contenitore.querySelector("#etichette");
    this.riquadro = contenitore.querySelector("#riquadro");
    this.edifici = {};          // chiave -> {gruppo, anello, faro, colpo, etichetta, reparto, ...}
    this.personaggi = [];
    this.nuvole = [];
    this.sopra = null;
    this.uffici = {};           // chiave dell'edificio -> Ufficio (costruito alla prima visita)
    this.dentro = null;         // l'ufficio in cui si è entrati (null = campus)
    this.agenti = [];
    this.scelto = null;
    this.animazioni = [];
    this.strato2 = contenitore.querySelector("#etichette-ufficio");
    this.indietro = contenitore.querySelector("#indietro");
    this.velo = contenitore.querySelector("#velo");
    this.indietro.addEventListener("click", () => this.esci());
    window.addEventListener("keydown", (ev) => { if (ev.key === "Escape") this.esci(); });
    this.orologio = new THREE.Clock();
    this.prestazioniBasse = this.gioco ? this.qualita === "bassa" : (navigator.hardwareConcurrency || 4) <= 4;
    this.luminoso = this.gioco && !this.prestazioniBasse;   // accenti «più che bianchi» per il bloom
    this.pronta = this._costruisci();
  }

  async _costruisci() {
    const r = new THREE.WebGLRenderer({ canvas: this.tela, antialias: true, alpha: true, powerPreference: "high-performance" });
    r.setPixelRatio(Math.min(window.devicePixelRatio || 1, this.prestazioniBasse ? 1.25 : 2));
    r.shadowMap.enabled = true;
    r.shadowMap.type = THREE.PCFShadowMap;      // in three 0.187 la PCF filtra già morbida (con shadow.radius)
    r.toneMapping = this.gioco ? THREE.ACESFilmicToneMapping : THREE.NeutralToneMapping;
    r.toneMappingExposure = this.gioco ? 1.05 : 1;
    r.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer = r;

    this.scena = new THREE.Scene();
    this.campo = new THREE.Group();       // il campus; gli uffici sono gruppi a parte, uno visibile alla volta
    this.scena.add(this.campo);
    if (this.gioco) {         // vicina e bassa, prospettica: il campus come un videogioco
      this.camera = new THREE.PerspectiveCamera(34, 1, 0.5, 420);
      this.camera.position.set(25, 19, 25);
    } else {
      this.camera = new THREE.OrthographicCamera(-10, 10, 10, -10, 0.1, 200);
      this.camera.position.set(30, 25, 30);
    }
    this.controlli = new OrbitControls(this.camera, this.tela);
    this.controlli.target.set(0.6, 1.4, 0.6);
    this.controlli.enableZoom = this.gioco;   // nella Home la rotella resta allo scorrimento della pagina
    this.controlli.enablePan = false;
    this.controlli.enableDamping = true;
    this.controlli.minAzimuthAngle = Math.PI / 4 - (this.gioco ? 0.95 : 0.45);
    this.controlli.maxAzimuthAngle = Math.PI / 4 + (this.gioco ? 0.95 : 0.45);
    this.controlli.minPolarAngle = this.gioco ? 0.8 : 0.85;
    this.controlli.maxPolarAngle = this.gioco ? 1.27 : 1.12;
    this.controlli.minDistance = 14;
    this.controlli.maxDistance = 62;
    this.controlli.update();
    this.scartoBase = this.camera.position.clone().sub(this.controlli.target);

    const sole = new THREE.DirectionalLight(this.gioco ? 0xffb676 : 0xfff1dc, this.gioco ? 3.4 : 2.3);
    if (this.gioco) {         // ora dorata: sole basso e caldo, cielo e terra tinti, riflessi dalla RoomEnvironment
      this.scena.add(new THREE.HemisphereLight(0xffd6ad, 0x7d6f5c, 0.85));
      sole.position.set(-27, 12.5, 6);
    } else {
      this.scena.add(new THREE.HemisphereLight(0xeef4fb, 0xb8a98f, 1.5));
      sole.position.set(-14, 26, 12);
    }
    sole.castShadow = true;
    const ms = this.prestazioniBasse ? 1024 : this.gioco ? 4096 : 2048;
    sole.shadow.mapSize.set(ms, ms);
    const lato = this.gioco ? 30 : 20;
    Object.assign(sole.shadow.camera, { left: -lato, right: lato, top: lato, bottom: -lato, near: 1, far: 90 });
    if (this.gioco && !this.prestazioniBasse) sole.shadow.radius = 3;
    sole.shadow.bias = -0.0006;
    sole.shadow.normalBias = 0.02;
    this.scena.add(sole);

    this._terreno();
    const catalogo = await caricaCatalogo();
    this.catalogo = catalogo;
    this.loader = new GLTFLoader();
    for (const [chiave, conf] of Object.entries(DISPOSIZIONE)) await this._edificio(chiave, conf);
    this._alberi();
    this._nuvole();
    // personaggi del kit: ricolorati una volta sola (la pelle resta), poi clonati
    this.persone = [];
    for (const file of catalogo.personaggi?.file || []) {
      const gltf = await caricaGlb(this.loader, file);
      if (!gltf) continue;
      ricoloraModello(gltf.scene, "colore", PELLE_MINI);
      const alto = new THREE.Box3().setFromObject(gltf.scene).getSize(new THREE.Vector3()).y || 1;
      this.persone.push({ gltf, alto, scala: (catalogo.personaggi.altezza || 1.5) / alto });
    }
    this.mobili = await caricaMobili(caricaGlb, this.loader, catalogo.mobili);
    for (const a of catalogo.arredi || []) {   // pochi dettagli del kit, solo dove si abbinano
      const gltf = await caricaGlb(this.loader, a.file);
      if (!gltf) continue;
      ricoloraModello(gltf.scene, "colore");
      gltf.scene.scale.setScalar(a.scala || 1);
      gltf.scene.position.copy(daSchermo(a.u, a.v));
      gltf.scene.rotation.y = a.rot || 0;
      this.campo.add(gltf.scene);
    }

    if (this.gioco) {
      this.mondo = new Mondo(this, { caricaGlb, daSchermo });
      await this.mondo.costruisci();
      if (!this.prestazioniBasse) this.effetti = new Effetti(this);
    }

    this._eventi();
    new ResizeObserver(() => this._dimensioni()).observe(this.tela);
    this._dimensioni();
    this.renderer.setAnimationLoop(() => this._fotogramma());
  }

  // ---------------------------------------------------------------- ambiente
  _terreno() {
    if (this.gioco) {         // niente disco sospeso: il prato è il mondo (Mondo) e sfuma nella nebbia
      this._piazza();
      return;
    }
    const zoccolo = cilindro(15.6, 15.2, 1.2, P.zoccolo, 64);
    zoccolo.position.y = -0.62;
    this.campo.add(zoccolo);
    const prato = cilindro(15.5, 15.5, 0.12, P.prato, 64);
    prato.position.y = -0.04;
    prato.castShadow = false;
    this.campo.add(prato);
    this._piazza();
  }

  _piazza() {
    const piazza = cilindro(3.2, 3.2, 0.06, P.piazza, 40);
    piazza.position.copy(PIAZZA).setY(0.04);
    piazza.castShadow = false;
    this.campo.add(piazza);
    const fontana = cilindro(1.1, 1.2, 0.4, P.muroB, 24);
    fontana.position.copy(PIAZZA).setY(0.2);
    this.campo.add(fontana);
    const acqua = cilindro(0.95, 0.95, 0.05, P.acqua, 24);
    acqua.position.copy(PIAZZA).setY(0.41);
    acqua.castShadow = false;
    this.campo.add(acqua);
    this.acqua = acqua;
    const getto = cilindro(0.12, 0.2, 0.9, P.muroB, 10);
    getto.position.copy(PIAZZA).setY(0.6);
    this.campo.add(getto);
  }

  _vialetto(da, a) {
    const dir = new THREE.Vector3().subVectors(a, da);
    const lung = dir.length();
    const m = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.05, lung), new THREE.MeshStandardMaterial({ color: P.vialetto, roughness: 1 }));
    m.position.copy(da).add(a).multiplyScalar(0.5).setY(0.03);
    m.rotation.y = Math.atan2(dir.x, dir.z);
    m.receiveShadow = true;
    this.campo.add(m);
  }

  _alberi() {
    let seme = 7;
    const caso = () => ((seme = (seme * 16807) % 2147483647) / 2147483647);
    const occupato = (p) => Object.values(this.edifici).some((e) => e.gruppo.position.distanceTo(p) < e.raggio + 1.4)
      || p.distanceTo(PIAZZA) < 4.2 || this._vicinoAVialetto(p) || (this.gioco && ZONE_LUOGHI.some(([z, r]) => p.distanceTo(z) < r));
    let messi = 0;
    for (let t = 0; t < 400 && messi < 26; t++) {
      const ang = caso() * Math.PI * 2;
      const rag = 6 + caso() * 8.6;
      const p = new THREE.Vector3(Math.cos(ang) * rag, 0, Math.sin(ang) * rag);
      if (occupato(p)) continue;
      const albero = new THREE.Group();
      const alt = 0.7 + caso() * 0.6;
      albero.add(posa(cilindro(0.1, 0.14, alt, P.tronco, 6), 0, alt / 2, 0));
      const chioma = new THREE.Mesh(caso() > 0.4 ? new THREE.ConeGeometry(0.75, 1.7, 7) : new THREE.IcosahedronGeometry(0.75, 0),
        new THREE.MeshStandardMaterial({ color: P.chiome[messi % P.chiome.length], flatShading: true, roughness: 0.9 }));
      chioma.position.y = alt + 0.7;
      chioma.castShadow = true;
      albero.add(chioma);
      albero.position.copy(p);
      albero.scale.setScalar(0.85 + caso() * 0.5);
      this.campo.add(albero);
      messi++;
    }
  }

  _vicinoAVialetto(p) {
    return Object.values(this.edifici).some(({ porta }) => {
      const a = porta, b = PIAZZA;
      const ab = new THREE.Vector3().subVectors(b, a);
      const t = Math.max(0, Math.min(1, new THREE.Vector3().subVectors(p, a).dot(ab) / ab.lengthSq()));
      return a.clone().addScaledVector(ab, t).distanceTo(p) < 1.6;
    });
  }

  _nuvole() {
    const mat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 1, transparent: true, opacity: 0.92 });
    for (let i = 0; i < 4; i++) {
      const n = new THREE.Group();
      [[0, 0, 0, 1.2], [1.1, -0.15, 0.2, 0.9], [-1.0, -0.2, -0.1, 0.85], [0.3, 0.35, -0.3, 0.8]].forEach(([x, y, z, s]) => {
        const b = new THREE.Mesh(new THREE.IcosahedronGeometry(s, 1), mat);
        b.position.set(x, y, z);
        n.add(b);
      });
      n.scale.set(1, 0.55, 0.8);
      n.userData = { u: -22 + i * 12, v: -6 + (i % 2) * 9, y: 11 + (i % 3) * 1.5, velocita: 0.35 + i * 0.07 };
      this.campo.add(n);
      this.nuvole.push(n);
    }
  }

  // ---------------------------------------------------------------- edifici
  async _edificio(chiave, conf) {
    const grigio = chiave === "email" || chiave === "contabilita";
    let costruito = edificioInCodice(conf.forma, grigio);
    const voce = (this.catalogo.edifici || {})[chiave];
    if (voce) {
      const gltf = await caricaGlb(this.loader, voce.file);
      if (gltf) {
        const modello = gltf.scene;
        modello.scale.setScalar(voce.scala || 1);
        ricoloraModello(modello, grigio ? "grigio" : "colore");
        const box = new THREE.Box3().setFromObject(modello);
        const dim = box.getSize(new THREE.Vector3());
        const centro = box.getCenter(new THREE.Vector3());
        modello.position.set(-centro.x, -box.min.y, -centro.z);     // base a terra, centrato sul posto
        const g = new THREE.Group();
        g.add(modello);
        let cima = dim.y + 0.6;
        if (voce.parabola) cima = aggiungiParabola(g, dim.y, P.muro) + 0.3;
        if (voce.orologio) aggiungiOrologio(g, dim.y * voce.orologio, dim.z / 2, dim.x / 2);
        costruito = { gruppo: g, w: dim.x, d: dim.z, cima };
      }
    }
    const { gruppo, w, d, cima } = costruito;
    gruppo.position.copy(conf.pos);
    this.campo.add(gruppo);
    if (this.luminoso && gruppo.userData.vetri) gruppo.userData.vetri.material.color.setScalar(2.2);

    // anello dello stato attorno alla base e faro sul tetto
    const raggio = Math.hypot(w, d) / 2 + 0.55;
    const anello = new THREE.Mesh(new THREE.RingGeometry(raggio - 0.28, raggio, 48),
      new THREE.MeshBasicMaterial({ color: COLORI_STATO.fermo, transparent: true, opacity: 0.85 }));
    anello.rotation.x = -Math.PI / 2;
    anello.position.copy(conf.pos).setY(0.07);
    this.campo.add(anello);
    const faro = new THREE.Mesh(new THREE.SphereGeometry(0.2, 12, 8), new THREE.MeshBasicMaterial({ color: COLORI_STATO.fermo }));
    faro.position.set(0, cima - 0.05, 0);
    gruppo.add(faro);
    // bersaglio invisibile per mouse e clic
    const colpo = new THREE.Mesh(new THREE.BoxGeometry(w + 0.6, cima, d + 0.6), new THREE.MeshBasicMaterial({ visible: false }));
    colpo.position.y = cima / 2;
    colpo.userData.chiave = chiave;
    gruppo.add(colpo);

    const porta = conf.pos.clone().add(new THREE.Vector3(0, 0, d / 2 + 1.1));
    this._vialetto(porta, PIAZZA);
    if (grigio) this._cantiere(gruppo, w, d);

    const etichetta = document.createElement("div");
    etichetta.className = "etichetta";
    this.strato.appendChild(etichetta);
    this.edifici[chiave] = { gruppo, anello, faro, colpo, etichetta, porta, raggio, cima, w, d,
      reparto: null, scala: 1, finestre: gruppo.userData.vetri, prossimaFinestra: 0 };
  }

  _cantiere(gruppo, w, d) {      // reparto in arrivo: transenne davanti all'ingresso
    for (let i = -1; i <= 1; i++) {
      const t = new THREE.Group();
      t.add(posa(scatola(0.9, 0.16, 0.06, 0xd9a03f), 0, 0.5, 0));
      t.add(posa(scatola(0.06, 0.55, 0.06, P.grigioScuro), -0.38, 0.27, 0));
      t.add(posa(scatola(0.06, 0.55, 0.06, P.grigioScuro), 0.38, 0.27, 0));
      t.position.set(i * 1.05, 0, d / 2 + 0.9);
      gruppo.add(t);
    }
  }

  // ---------------------------------------------------------------- dati dal cruscotto
  aggiorna(reparti, agenti = [], scelto = null) {
    this.agenti = agenti;
    this.scelto = scelto;
    for (const [k, u] of Object.entries(this.uffici)) u.aggiorna(agenti.filter((a) => a.ufficio === k), scelto);
    for (const rep of reparti) {
      const e = this.edifici[rep.chiave];
      if (!e) continue;
      const cambiato = !e.reparto || e.reparto.stato !== rep.stato;
      e.reparto = rep;
      const c = COLORI_STATO[rep.stato];
      e.anello.material.color.set(c).multiplyScalar(this.luminoso ? 2.6 : 1);
      e.faro.material.color.set(c).multiplyScalar(this.luminoso ? 3 : 1);
      e.etichetta.className = `etichetta ${rep.stato}`;
      e.etichetta.style.setProperty("--colore", c);
      e.etichetta.innerHTML = `<b><span class="pallino"></span>${esc(rep.nome)}</b>`
        + `<span class="numeri">${rep.etichette.map(esc).join(" · ")}</span>`;
      if (cambiato) this._finestreIniziali(e);
    }
    this._personaggi();
    if (this.sopra) this._mostraRiquadro(this.sopra, this.ultimoPuntatore);
  }

  _finestreIniziali(e) {
    const f = e.finestre;
    if (!f) return;
    const stato = e.reparto.stato;
    const quota = { lavoro: 0.7, attesa: 0.45, errore: 0.1, fermo: 0.15, in_arrivo: 0 }[stato];
    for (let i = 0; i < f.count; i++) {
      const accesa = ((i * 37) % 100) / 100 < quota;
      f.setColorAt(i, colore(accesa ? P.luce : stato === "in_arrivo" ? P.grigioScuro : P.vetro));
    }
    f.instanceColor.needsUpdate = true;
  }

  _personaggi() {
    // ricostruiti solo se cambiano gli stati: nessun movimento se nessun reparto lavora
    const firma = Object.entries(this.edifici).map(([k, e]) => `${k}:${e.reparto?.stato}`).join("|");
    if (firma === this.firmaPersonaggi) return;
    this.firmaPersonaggi = firma;
    this.personaggi.forEach((p) => this.campo.remove(p.oggetto));
    this.personaggi = [];
    let seme = 1;
    const attivi = Object.entries(this.edifici).filter(([k]) => !["email", "contabilita"].includes(k));
    for (const [chiave, e] of attivi) {
      const stato = e.reparto?.stato;
      if (stato === "lavoro") {
        // due colleghi fanno la spola tra il reparto, la piazza e gli altri reparti
        const altri = attivi.filter(([k]) => k !== chiave).map(([, x]) => x.porta);
        for (let i = 0; i < 2 && this.personaggi.length < MASSIMO_PERSONAGGI; i++) {
          const giro = [e.porta, PIAZZA.clone().add(new THREE.Vector3(Math.cos(i * 2.1) * 2.4, 0, Math.sin(i * 2.1) * 2.4)),
            altri[i % altri.length], PIAZZA.clone().add(new THREE.Vector3(Math.cos(i * 2.1 + 1) * 2.4, 0, Math.sin(i * 2.1 + 1) * 2.4))];
          this._nuovoPersonaggio(seme++, { giro, tratto: i % giro.length, avanzamento: i * 0.33 });
        }
      } else if ((stato === "attesa" || stato === "errore") && this.personaggi.length < MASSIMO_PERSONAGGI) {
        const p = this._nuovoPersonaggio(seme++, { fermo: e.porta.clone().add(new THREE.Vector3(0.9, 0, 0.4)) });
        if (stato === "errore") {
          const f = fumetto("!", COLORI_STATO.errore);
          const s = p.oggetto.scale.x;       // il personaggio del kit è scalato: il fumetto no
          f.position.y = 2.05 / s;
          f.scale.multiplyScalar(1 / s);
          p.oggetto.add(f);
        }
      }
    }
  }

  _nuovoPersonaggio(seme, opzioni) {
    let oggetto, mixer = null, azioni = {};
    if (this.persone.length) {
      const { gltf, scala } = this.persone[seme % this.persone.length];
      oggetto = SkeletonUtils.clone(gltf.scene);
      oggetto.scale.setScalar(scala);
      mixer = new THREE.AnimationMixer(oggetto);
      const clip = (nome) => gltf.animations.find((a) => a.name === nome);
      const cammina = clip(this.catalogo.personaggi.camminata || "walk");
      const fermo = clip(this.catalogo.personaggi.fermo || "idle");
      if (cammina) azioni.cammina = mixer.clipAction(cammina);
      if (fermo) azioni.fermo = mixer.clipAction(fermo);
      (opzioni.giro ? azioni.cammina : azioni.fermo)?.play();
    } else {
      oggetto = personaggioInCodice(seme);
    }
    if (opzioni.fermo) {
      oggetto.position.copy(opzioni.fermo);
      oggetto.lookAt(this.camera.position.x, 0, this.camera.position.z);
    }
    this.campo.add(oggetto);
    const p = { oggetto, mixer, fase: seme * 1.7, ...opzioni };
    this.personaggi.push(p);
    return p;
  }

  // ---------------------------------------------------------------- mouse e clic
  _haUfficio(chiave) {
    return this.agenti.some((a) => a.ufficio === chiave);
  }

  _eventi() {
    this.raggio = new THREE.Raycaster();
    const colpi = () => (this.dentro ? this.uffici[this.dentro].colpi
      : [...Object.values(this.edifici).map((e) => e.colpo), ...this.altriColpi]);
    const datiSotto = (ev) => {
      const r = this.tela.getBoundingClientRect();
      const ndc = new THREE.Vector2(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
      this.raggio.setFromCamera(ndc, this.camera);
      return this.raggio.intersectObjects(colpi(), false)[0]?.object.userData;
    };
    const chiaveSotto = (ev) => {
      const u = datiSotto(ev);
      return (this.dentro ? u?.agente : u?.chiave) ?? null;
    };
    this.tela.addEventListener("pointermove", (ev) => {
      this.ultimoPuntatore = ev;
      if (this.transizione) return;
      const altro = !this.dentro ? datiSotto(ev) : null;
      if (altro?.azione) {                    // oggetti del Podio
        this.sopra = null;
        this.sopraAltro = altro;
        this.tela.style.cursor = "pointer";
        this.riquadro.style.setProperty("--colore", altro.colore || "#c9a227");
        this.riquadro.innerHTML = `<h4>${esc(altro.titolo)}</h4><div>${esc(altro.testo || "")}</div>`
          + `<div class="apri">Clic per aprire</div>`;
        this._posaRiquadro(ev);
        return;
      }
      this.sopraAltro = null;
      const k = chiaveSotto(ev);
      this.sopra = k;
      const cliccabile = this.dentro ? this.uffici[this.dentro].postazioni[k]?.a.attivo : this._haUfficio(k);
      this.tela.style.cursor = cliccabile ? "pointer" : "default";
      if (k) this._mostraRiquadro(k, ev);
      else this.riquadro.hidden = true;
    });
    for (const tipo of ["pointerdown", "wheel", "keydown"]) {
      (tipo === "keydown" ? window : this.tela).addEventListener(tipo, () => { this.ultimoInput = performance.now(); },
        { passive: true });
    }
    this.tela.addEventListener("pointerleave", () => {
      this.sopra = null;
      this.riquadro.hidden = true;
    });
    let giu = null;
    this.tela.addEventListener("pointerdown", (ev) => { giu = [ev.clientX, ev.clientY]; });
    this.tela.addEventListener("pointerup", (ev) => {
      if (!giu || Math.hypot(ev.clientX - giu[0], ev.clientY - giu[1]) > 5) return;  // era un trascinamento
      if (this.transizione) return;
      const altro = !this.dentro ? datiSotto(ev) : null;
      if (altro?.azione) {
        altro.azione();
        return;
      }
      const k = chiaveSotto(ev);
      if (!k) return;
      if (!this.dentro) {
        if (this._haUfficio(k)) this.entra(k);
        return;
      }
      const u = this.uffici[this.dentro];
      if (!u.postazioni[k]?.a.attivo) return;      // Email: agenti in arrivo, non cliccabili
      this.scelto = k;
      u.aggiorna(this.agenti.filter((a) => a.ufficio === this.dentro), k);
      this.apri({ agente: k });
    });
  }

  _mostraRiquadro(chiave, ev) {
    if (this.dentro) {
      const r = this.uffici[this.dentro].riquadro(chiave);
      if (!r || !ev) return;
      this.riquadro.style.setProperty("--colore", r.colore);
      this.riquadro.innerHTML = r.html;
      this._posaRiquadro(ev);
      return;
    }
    const rep = this.edifici[chiave]?.reparto;
    if (!rep || !ev) return;
    const c = COLORI_STATO[rep.stato];
    this.riquadro.style.setProperty("--colore", c);
    this.riquadro.innerHTML = `<h4>${esc(rep.nome)} · ${NOMI_STATO[rep.stato]}</h4>`
      + `<div class="motivo" style="color:${c}">${esc(rep.motivo)}</div>`
      + (rep.dettaglio.length ? `<ul>${rep.dettaglio.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>` : "")
      + (this._haUfficio(chiave) ? `<div class="apri">Clic per entrare nell'ufficio</div>`
        : `<div class="apri chiuso">Ufficio chiuso</div>`);
    this._posaRiquadro(ev);
  }

  _posaRiquadro(ev) {
    this.riquadro.hidden = false;
    const r = this.contenitore.getBoundingClientRect();
    const x = ev.clientX - r.left, y = ev.clientY - r.top;
    const larg = this.riquadro.offsetWidth, alt = this.riquadro.offsetHeight;
    this.riquadro.style.left = `${Math.min(x + 16, r.width - larg - 8)}px`;
    this.riquadro.style.top = `${Math.max(8, Math.min(y + 14, r.height - alt - 8))}px`;
  }

  // ---------------------------------------------------------------- entrare e uscire dagli uffici (circa 1 secondo)
  _anima(ms, f) {
    return new Promise((fatto) => this.animazioni.push({ t0: performance.now(), ms, f, fatto }));
  }

  _zoom(z) {
    this.camera.zoom = z;
    this.camera.updateProjectionMatrix();
  }

  _guarda(punto) {                       // sposta il centro della vista tenendo la stessa angolazione
    const scarto = this.camera.position.clone().sub(this.controlli.target);
    this.controlli.target.copy(punto);
    this.camera.position.copy(punto).add(scarto);
  }

  _altoVisibile() {     // altezza del mondo inquadrata al centro della vista (ortografica o prospettica)
    if (!this.camera.isPerspectiveCamera) return this.alto;
    const distanza = this.camera.position.distanceTo(this.controlli.target);
    return 2 * distanza * Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2));
  }

  _zoomUfficio(u) {
    const largo = u.lato * Math.SQRT2 * 1.18, alto = u.lato * 0.62 + 3.6;
    const visibile = this._altoVisibile();
    return Math.min((visibile * this.aspetto) / largo, visibile / alto);
  }

  // volo morbido della camera verso un punto (vista a tutto schermo): stessa angolazione, distanza nuova
  async volaA(punto, distanza = null, ms = 1100) {
    if (this.transizione || this.dentro) return;
    this.transizione = true;
    this.riquadro.hidden = true;
    const da = this.controlli.target.clone();
    const scarto = this.camera.position.clone().sub(da);
    const d0 = scarto.length(), d1 = distanza ?? d0;
    await this._anima(ms, (k) => {
      this.controlli.target.copy(da).lerp(punto, k);
      this.camera.position.copy(this.controlli.target).addScaledVector(scarto.clone().normalize(), d0 + (d1 - d0) * k);
    });
    this.ultimoInput = performance.now();
    this.transizione = false;
  }

  async entra(chiave) {
    if (this.transizione || this.dentro) return;
    this.transizione = true;
    this.riquadro.hidden = true;
    this.sopra = null;
    const agenti = this.agenti.filter((a) => a.ufficio === chiave);
    let u = this.uffici[chiave];
    if (!u) {
      u = new Ufficio({ chiave, nome: this.edifici[chiave]?.reparto?.nome || chiave, agenti, mobili: this.mobili,
        persone: this.persone, catalogo: this.catalogo, strato: this.strato2 });
      this.scena.add(u.radice);
      this.uffici[chiave] = u;
    }
    u.aggiorna(agenti, this.scelto);
    this.campusTarget ??= this.controlli.target.clone();
    if (this.gioco) {     // dentro gli uffici l'angolazione è quella per cui sono disegnati
      this.campusScarto = this.camera.position.clone().sub(this.controlli.target);
      this.camera.position.copy(this.controlli.target).add(this.scartoBase.clone().setLength(this.campusScarto.length()));
    }
    const da = this.controlli.target.clone();
    const verso = this.edifici[chiave].gruppo.position.clone().setY(this.edifici[chiave].cima / 2);
    this.velo.classList.add("su");
    await this._anima(450, (k) => {
      this._guarda(da.clone().lerp(verso, k));
      this._zoom(1 + 1.6 * k);
    });
    this.campo.visible = false;
    this.strato.hidden = true;
    u.mostra(true);
    this.dentro = chiave;
    this._guarda(u.centro);
    const z = this._zoomUfficio(u);
    this.indietro.hidden = false;
    this.indietro.querySelector("span").textContent = `Ufficio ${u.nome}`
      + (agenti.every((a) => !a.attivo) ? " · in arrivo" : "");
    this.velo.classList.remove("su");
    await this._anima(500, (k) => this._zoom(z * (0.8 + 0.2 * k)));
    this.transizione = false;
  }

  async esci() {
    if (this.transizione || !this.dentro) return;
    this.transizione = true;
    this.riquadro.hidden = true;
    this.sopra = null;
    const u = this.uffici[this.dentro];
    const z = this.camera.zoom;
    this.velo.classList.add("su");
    await this._anima(450, (k) => this._zoom(z * (1 - 0.25 * k)));
    u.mostra(false);
    this.dentro = null;
    this.indietro.hidden = true;
    this.campo.visible = true;
    this.strato.hidden = false;
    this._guarda(this.campusTarget);
    if (this.campusScarto) this.camera.position.copy(this.campusTarget).add(this.campusScarto);
    this.campusTarget = null;
    this.velo.classList.remove("su");
    await this._anima(500, (k) => this._zoom(1.6 - 0.6 * k));
    this.transizione = false;
    if (this.scelto) {                     // fuori dall'ufficio il pannello si chiude
      this.scelto = null;
      this.apri({ agente: null });
    }
  }

  // ---------------------------------------------------------------- animazione
  _dimensioni() {
    const w = this.tela.clientWidth, h = this.tela.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h, false);
    const aspetto = w / h;
    const alto = Math.max(23, 33 / aspetto);
    this.alto = alto;
    this.aspetto = aspetto;
    if (this.camera.isPerspectiveCamera) this.camera.aspect = aspetto;
    else Object.assign(this.camera, { left: -alto * aspetto / 2, right: alto * aspetto / 2, top: alto / 2, bottom: -alto / 2 });
    this.camera.updateProjectionMatrix();
    if (this.dentro && !this.transizione) this._zoom(this._zoomUfficio(this.uffici[this.dentro]));
    this.effetti?.dimensioni(w, h);
  }

  _fotogramma() {
    if (!this.tela.clientWidth || document.hidden) return;   // scheda nascosta: niente lavoro per la GPU
    const dt = Math.min(this.orologio.getDelta(), 0.1);
    const t = this.orologio.elapsedTime;
    const adesso = performance.now();
    this.animazioni = this.animazioni.filter((a) => {
      const x = Math.min(1, (adesso - a.t0) / a.ms);
      a.f(x < 0.5 ? 2 * x * x : 1 - (-2 * x + 2) ** 2 / 2);
      if (x >= 1) a.fatto();
      return x < 1;
    });
    this.controlli.update();
    if (this.dentro && !this.campo.visible) {
      this.uffici[this.dentro].fotogramma(dt, t, this.camera, this.tela.clientWidth, this.tela.clientHeight, this.sopra);
      this._disegna(null);
      return;
    }
    this._deriva(dt);
    this.mondo?.fotogramma(dt, t);

    for (const n of this.nuvole) {           // sfondo: nuvole lente (sempre, non è "lavoro")
      n.userData.u += n.userData.velocita * dt;
      if (n.userData.u > 22) n.userData.u = -22;
      n.position.copy(daSchermo(n.userData.u, n.userData.v)).setY(n.userData.y);
    }
    this.acqua.position.y = 0.41 + Math.sin(t * 2) * 0.01;

    for (const [chiave, e] of Object.entries(this.edifici)) {
      const stato = e.reparto?.stato;
      const sopra = this.sopra === chiave && this._haUfficio(chiave);
      e.scala += ((sopra ? 1.04 : 1) - e.scala) * Math.min(1, dt * 12);
      e.gruppo.scale.setScalar(e.scala);
      e.etichetta.classList.toggle("sopra", !!sopra);
      const impulso = stato === "lavoro" || stato === "errore" ? 0.55 + 0.45 * Math.sin(t * (stato === "errore" ? 6 : 3)) : 1;
      e.anello.material.opacity = 0.35 + 0.5 * impulso;
      e.faro.scale.setScalar(stato === "lavoro" || stato === "errore" ? 0.8 + 0.4 * impulso : 1);
      if (e.gruppo.userData.parabola && stato === "lavoro") e.gruppo.userData.parabola.rotation.y += dt * 1.2;
      if (e.gruppo.userData.lancette) {
        const ora = new Date();
        for (const [ore, minuti] of e.gruppo.userData.lancette) {
          ore.rotation.z = -((ora.getHours() % 12) + ora.getMinutes() / 60) * (Math.PI / 6);
          minuti.rotation.z = -ora.getMinutes() * (Math.PI / 30);
        }
      }
      // al lavoro: le luci delle finestre si accendono e spengono, piano
      if (stato === "lavoro" && e.finestre && t > e.prossimaFinestra) {
        e.prossimaFinestra = t + 0.5 + Math.random() * 0.7;
        const i = Math.floor(Math.random() * e.finestre.count);
        const c = new THREE.Color();
        e.finestre.getColorAt(i, c);
        e.finestre.setColorAt(i, colore(c.getHex() === colore(P.luce).getHex() ? P.vetro : P.luce));
        e.finestre.instanceColor.needsUpdate = true;
      }
    }
    this._posaEtichette();

    for (const p of this.personaggi) this._muovi(p, dt, t);
    this.dopoFotogramma?.(dt, t);
    const sotto = this.sopra && this._haUfficio(this.sopra) ? this.edifici[this.sopra].gruppo : this.sopraAltro?.oggetto;
    this._disegna(sotto || null);
  }

  _disegna(selezionato) {
    if (this.effetti) this.effetti.disegna(selezionato);
    else this.renderer.render(this.scena, this.camera);
  }

  // a riposo (8 s senza mouse né tasti) la camera ondeggia piano attorno al campus
  _deriva(dt) {
    if (!this.gioco || this.transizione || performance.now() - this.ultimoInput < 8000) return;
    const scarto = this.camera.position.clone().sub(this.controlli.target);
    const sf = new THREE.Spherical().setFromVector3(scarto);
    const centro = Math.PI / 4, ampiezza = 0.5;
    this.versoDeriva ??= 1;
    if (sf.theta > centro + ampiezza) this.versoDeriva = -1;
    if (sf.theta < centro - ampiezza) this.versoDeriva = 1;
    sf.theta += this.versoDeriva * dt * 0.035;
    this.camera.position.copy(this.controlli.target).add(new THREE.Vector3().setFromSpherical(sf));
  }

  // etichette HTML sopra gli edifici; se due si sovrappongono, quella più lontana sale
  _posaEtichette() {
    const w = this.tela.clientWidth, h = this.tela.clientHeight;
    const voci = Object.values(this.edifici).map((e) => {
      const v = e.gruppo.position.clone().setY(e.cima + 0.7).project(this.camera);
      return { e, x: ((v.x + 1) / 2) * w, y: ((1 - v.y) / 2) * h, lw: e.etichetta.offsetWidth, lh: e.etichetta.offsetHeight,
        vicino: e.gruppo.position.x + e.gruppo.position.z };
    }).sort((a, b) => b.vicino - a.vicino);     // prima i più vicini a chi guarda: restano al loro posto
    const posate = [];
    const minimo = this.margineAlto + 6;      // la y è il bordo basso dell'etichetta (translate -100%)
    for (const v of voci) {
      const coperta = this.margineAlto > 0 && v.y < this.margineAlto;     // edificio sotto la barra: niente etichetta
      v.e.etichetta.style.visibility = coperta ? "hidden" : "";
      if (coperta) continue;
      let giu = false;                        // salendo finirebbe sotto la barra: allora scende sotto l'altra
      for (let giri = 0; giri < 8; giri++) {
        const urto = posate.find((p) => Math.abs(p.x - v.x) < (p.lw + v.lw) / 2 + 4 && Math.abs(p.y - v.y) < (p.lh + v.lh) / 2 + 3);
        if (!urto) break;
        const su = urto.y - (urto.lh + v.lh) / 2 - 4;
        if (!giu && su - v.lh >= minimo) v.y = su;
        else {
          giu = true;
          v.y = urto.y + (urto.lh + v.lh) / 2 + 4;
        }
      }
      if (v.y - v.lh < minimo) {                           // mai sotto la barra: semmai più in basso
        v.y = minimo + v.lh;
        for (let giri = 0; giri < 6; giri++) {
          const urto = posate.find((p) => Math.abs(p.x - v.x) < (p.lw + v.lw) / 2 + 4 && Math.abs(p.y - v.y) < (p.lh + v.lh) / 2 + 3);
          if (!urto) break;
          v.y = urto.y + (urto.lh + v.lh) / 2 + 4;
        }
      }
      posate.push(v);
      v.e.etichetta.style.left = `${v.x}px`;
      v.e.etichetta.style.top = `${v.y}px`;
    }
  }

  _muovi(p, dt, t) {
    p.mixer?.update(dt);
    const o = p.oggetto;
    if (!p.giro) {                           // fermo davanti al reparto: solo il respiro
      if (o.userData.corpo) o.userData.corpo.scale.y = 1 + Math.sin(t * 2 + p.fase) * 0.015;
      return;
    }
    const da = p.giro[p.tratto], a = p.giro[(p.tratto + 1) % p.giro.length];
    const lung = da.distanceTo(a) || 1;
    p.avanzamento += (1.5 * dt) / lung;
    if (p.avanzamento >= 1) {
      p.avanzamento -= 1;
      p.tratto = (p.tratto + 1) % p.giro.length;
    }
    o.position.lerpVectors(da, a, p.avanzamento);
    o.rotation.y = Math.atan2(a.x - da.x, a.z - da.z);
    const g = o.userData.gambe;
    if (g) {
      const s = Math.sin(t * 9 + p.fase) * 0.5;
      g[0].rotation.x = s;
      g[1].rotation.x = -s;
      o.position.y = Math.abs(Math.cos(t * 9 + p.fase)) * 0.05;
    }
  }
}

export function esc(testo) {
  return String(testo).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
}
