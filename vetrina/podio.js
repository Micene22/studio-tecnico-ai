// Il Podio (compito 12): le tre gare migliori su oro, argento e bronzo, davanti alla piazza del campus.
// Classifica e testi li prepara Python (/api/podio): qui solo la resa. Accanto: il tabellone della classifica (le altre
// gare), quello «Da leggere» (senza esito dei requisiti: «scheda da fare») e, in grigio, scadute e fuori filtro.
import * as THREE from "three";
import { PODIO } from "./scena.js";

const GRADINI = [   // ordine sul podio: argento a sinistra, oro al centro, bronzo a destra
  { posto: 1, x: 0, alto: 1.45, colore: 0xd4a537, nome: "Oro" },
  { posto: 2, x: -1.75, alto: 1.0, colore: 0xbfc5cb, nome: "Argento" },
  { posto: 3, x: 1.75, alto: 0.7, colore: 0xb87a45, nome: "Bronzo" },
];
export const COLORI_ESITO = { posso: "#2e8b57", da_verificare: "#d08a1e", raggruppamento: "#3d6fb0",
  non_posso: "#b8433a" };
const ESC = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

export function cartello(larg, alto, disegna, punti = 160) {    // pannello con testo su canvas (niente font esterni)
  const c = document.createElement("canvas");
  c.width = Math.round(larg * punti);
  c.height = Math.round(alto * punti);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  const m = new THREE.Mesh(new THREE.PlaneGeometry(larg, alto), new THREE.MeshStandardMaterial({ map: tex, roughness: 0.8 }));
  m.userData.ridisegna = (...a) => {
    disegna(c.getContext("2d"), c.width, c.height, ...a);
    tex.needsUpdate = true;
  };
  m.userData.ridisegna();
  return m;
}

function testoTabellone(x, w, h, titolo, numero, sotto, tinta, spento) {
  x.fillStyle = spento ? "#d9dadb" : "#fbf7ee";
  x.fillRect(0, 0, w, h);
  x.fillStyle = tinta;
  x.fillRect(0, 0, w, h * 0.2);
  x.fillStyle = "#fff";
  x.font = `600 ${h * 0.12}px "Segoe UI", system-ui, sans-serif`;
  x.textAlign = "center";
  x.textBaseline = "middle";
  x.fillText(titolo, w / 2, h * 0.105);
  x.fillStyle = spento ? "#7d8288" : "#26313b";
  x.font = `700 ${h * 0.36}px "Segoe UI", system-ui, sans-serif`;
  x.fillText(String(numero), w / 2, h * 0.5);
  x.font = `500 ${h * 0.095}px "Segoe UI", system-ui, sans-serif`;
  x.fillStyle = spento ? "#7d8288" : "#5d6872";
  x.fillText(sotto, w / 2, h * 0.82);
}

const LARGHEZZA_CARTA = 178, DISTANZA_CARTE = 12;    // px, come .carta-podio in gioco.css

// Cartellini sullo schermo senza sovrapposizioni (5/12, podio con 3 gare vere): da lontano i gradini sono più vicini
// delle carte, quindi argento e bronzo si spostano di lato rispetto all'oro, almeno di una carta più lo spazio.
export function distanzia(pos, passo) {
  const oro = pos[1];
  if (!oro) return pos;
  if (pos[2]) pos[2].x = Math.min(pos[2].x, oro.x - passo);
  if (pos[3]) pos[3].x = Math.max(pos[3].x, oro.x + passo);
  return pos;
}

export class Podio {
  constructor(campus, { apriGara, apriElenco }) {
    this.c = campus;
    this.apriGara = apriGara;
    this.apriElenco = apriElenco;
    this.gruppo = new THREE.Group();
    this.gruppo.position.copy(PODIO);
    this.gruppo.rotation.y = Math.PI / 4;      // x locale = destra dello schermo, z locale = verso chi guarda
    campus.campo.add(this.gruppo);
    this.strato = document.getElementById("podio-carte");
    this.dati = null;
    this._costruisci();
    campus.dopoFotogramma = () => this.fotogramma();
  }

  _cliccabile(mesh, dati) {
    mesh.userData = { ...mesh.userData, ...dati };
    this.c.altriColpi.push(mesh);
  }

  _costruisci() {
    const g = this.gruppo;
    const pedana = new THREE.Mesh(new THREE.CylinderGeometry(4.9, 5.1, 0.2, 48),
      new THREE.MeshStandardMaterial({ color: 0xe9dcc2, roughness: 0.85 }));
    pedana.position.y = 0.1;
    pedana.receiveShadow = true;
    g.add(pedana);
    const tappeto = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.03, 3.2), new THREE.MeshStandardMaterial({ color: 0x8e2f2f, roughness: 0.9 }));
    tappeto.position.set(0, 0.215, 3.2);
    tappeto.receiveShadow = true;
    g.add(tappeto);
    this.gradini = {};
    for (const s of GRADINI) {
      const metallo = new THREE.MeshStandardMaterial({ color: s.colore, metalness: 0.75, roughness: 0.32 });
      const blocco = new THREE.Mesh(new THREE.BoxGeometry(1.6, s.alto, 1.6), metallo);
      blocco.position.set(s.x, 0.2 + s.alto / 2, 0);
      blocco.castShadow = blocco.receiveShadow = true;
      g.add(blocco);
      const numero = cartello(0.9, 0.9, (x, w, h) => {
        x.clearRect(0, 0, w, h);
        x.fillStyle = "rgba(255,255,255,0.92)";
        x.beginPath();
        x.arc(w / 2, h / 2, w * 0.46, 0, Math.PI * 2);
        x.fill();
        x.fillStyle = "#3a3026";
        x.font = `700 ${h * 0.62}px "Segoe UI", system-ui, sans-serif`;
        x.textAlign = "center";
        x.textBaseline = "middle";
        x.fillText(String(s.posto), w / 2, h * 0.54);
      });
      numero.material.transparent = true;
      numero.position.set(s.x, 0.2 + s.alto / 2, 0.81);
      g.add(numero);
      // la cartella della gara in piedi sul gradino (colore dell'esito); clic = fascicolo
      const cartella = new THREE.Group();
      const copertina = new THREE.Mesh(new THREE.BoxGeometry(0.78, 1.0, 0.12),
        new THREE.MeshStandardMaterial({ color: 0x9aa3ab, roughness: 0.6 }));
      copertina.castShadow = true;
      const fogli = new THREE.Mesh(new THREE.BoxGeometry(0.7, 0.92, 0.13), new THREE.MeshStandardMaterial({ color: 0xfbf8f0 }));
      fogli.position.set(0.02, 0.04, 0.005);
      const linguetta = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.12, 0.125), new THREE.MeshStandardMaterial({ color: 0xfbf8f0 }));
      linguetta.position.set(-0.2, 0.55, 0);
      cartella.add(fogli, copertina, linguetta);
      cartella.position.set(s.x, 0.2 + s.alto + 0.52, 0.1);
      cartella.rotation.set(-0.12, 0, 0);
      g.add(cartella);
      this._cliccabile(copertina, { titolo: `${s.posto}° posto`, testo: "", oggetto: cartella, azione: null });
      this.gradini[s.posto] = { ...s, cartella, copertina, carta: null };
    }
    // tabelloni ai lati
    const tabellone = (tipo, x, z, rot, titolo, tinta, spento = false) => {
      const t = new THREE.Group();
      const palo = new THREE.MeshStandardMaterial({ color: 0x5b4a3a, roughness: 0.8 });
      for (const px of [-1.25, 1.25]) {
        const p = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.07, 3.0, 8), palo);
        p.position.set(px, 1.5, 0);
        p.castShadow = true;
        t.add(p);
      }
      const retro = new THREE.Mesh(new THREE.BoxGeometry(2.75, 1.85, 0.08), new THREE.MeshStandardMaterial({ color: 0x4a3c30 }));
      retro.position.set(0, 2.05, -0.05);
      retro.castShadow = true;
      t.add(retro);
      const faccia = cartello(2.6, 1.7, (c, w, h, n = "…", sotto = "") => testoTabellone(c, w, h, titolo, n, sotto, tinta, spento));
      faccia.position.set(0, 2.05, 0.0);
      t.add(faccia);
      t.position.set(x, 0, z);
      t.rotation.y = rot;
      this.gruppo.add(t);
      this._cliccabile(faccia, { titolo, testo: "", oggetto: t, colore: tinta, azione: () => this.apriElenco(tipo) });
      return faccia;
    };
    this.tabelloni = {
      fila: tabellone("fila", -4.1, -1.6, 0.55, "Altre in classifica", "#6d5a2c"),
      da_leggere: tabellone("da_leggere", 4.1, -1.6, -0.55, "Da leggere", "#3d6fb0"),
      fuori: tabellone("fuori", 4.5, 2.4, -0.6, "Fuori gara", "#8b9096", true),
    };
  }

  aggiorna(d) {
    this.dati = d;
    for (const s of GRADINI) {
      const gr = this.gradini[s.posto];
      const carta = d.podio[s.posto - 1] || null;
      gr.carta = carta;
      gr.cartella.visible = !!carta;
      gr.copertina.material.color.set(carta ? COLORI_ESITO[carta.esito] : "#9aa3ab");
      Object.assign(gr.copertina.userData, carta ? {
        titolo: `${s.posto}° · ${carta.titolo}`, testo: `${carta.esito_nome}${carta.lotto ? ` (lotto ${carta.lotto})` : ""} · ${carta.id_fonte}`,
        colore: COLORI_ESITO[carta.esito], azione: () => this.apriGara(carta.id_procedura),
      } : { azione: null });
    }
    const n = (a) => a.length;
    const fuori = d.scadute.length + d.fuori_filtro.length;
    this.tabelloni.fila.userData.ridisegna(n(d.fila), n(d.fila) === 1 ? "gara dopo il podio" : "gare dopo il podio");
    this.tabelloni.fila.userData.testo = "Le gare dopo il terzo posto, nello stesso ordine";
    this.tabelloni.da_leggere.userData.ridisegna(n(d.da_leggere), "senza esito: scheda da fare");
    this.tabelloni.da_leggere.userData.testo = "Fuori classifica finché non c'è l'esito dei requisiti";
    this.tabelloni.fuori.userData.ridisegna(fuori, `${d.scadute.length} scadute · ${d.fuori_filtro.length} scartate dal filtro`);
    this.tabelloni.fuori.userData.testo = "Scadute e scartate dal filtro: in grigio, a parte";
    this._carte();
  }

  _carte() {     // cartellini HTML sopra i gradini (testo nitido, cliccabili)
    this.strato.innerHTML = "";
    const vuoto = !this.dati.podio.length;
    for (const s of GRADINI) {
      const gr = this.gradini[s.posto];
      gr.el = null;
      if (!gr.carta && !(vuoto && s.posto === 1)) continue;     // gradino libero: niente cartellino
      const el = document.createElement(gr.carta ? "button" : "div");
      el.className = `carta-podio posto${s.posto}`;
      if (gr.carta) {
        const c = gr.carta;
        el.type = "button";
        el.style.setProperty("--esito", COLORI_ESITO[c.esito]);
        el.innerHTML = `<span class="medaglia">${s.posto}°</span>`
          + `<b title="${ESC(c.titolo)}">${ESC(c.titolo)}</b>`
          + `<span class="esito">${ESC(c.esito_nome)}</span>${c.lotto ? ` <span class="lotto">Lotto ${ESC(c.lotto)}</span>` : ""}`
          + `<span class="dettagli">${ESC(c.importo)} · ${c.giorni == null ? "scadenza da verificare" : `scade tra ${c.giorni} gg`}</span>`
          + (c.decisione_etichetta ? `<span class="deciso">${ESC(c.decisione_etichetta)}</span>` : "");
        el.addEventListener("click", () => this.apriGara(c.id_procedura));
      } else {
        el.classList.add("vuota");
        el.innerHTML = `<span class="medaglia">${s.posto}°</span><span>Nessuna gara con l'esito dei requisiti:
          vedi «Da leggere»</span>`;
      }
      this.strato.appendChild(el);
      gr.el = el;
    }
  }

  fotogramma() {
    if (!this.dati) return;
    const nascosto = !this.c.campo.visible;
    this.strato.hidden = nascosto;
    if (nascosto) return;
    const w = this.c.tela.clientWidth, h = this.c.tela.clientHeight;
    const vicino = this.c.camera.position.distanceTo(this.gruppo.position);
    // tre carte affiancate devono stare nella finestra: se serve si rimpiccioliscono (sempre leggibili, minimo 0.55)
    const scala = Math.max(0.55, Math.min(1.1, 26 / vicino, (w - 24) / (3 * (LARGHEZZA_CARTA + DISTANZA_CARTE))));
    const pos = {};
    for (const s of GRADINI) {
      const gr = this.gradini[s.posto];
      if (!gr.el) continue;
      const p = new THREE.Vector3(s.x, 0.2 + s.alto + 1.35, 0).applyMatrix4(this.gruppo.matrixWorld).project(this.c.camera);
      pos[s.posto] = { x: ((p.x + 1) / 2) * w, y: ((1 - p.y) / 2) * h, dietro: p.z > 1 };
    }
    distanzia(pos, (LARGHEZZA_CARTA + DISTANZA_CARTE) * scala);
    for (const s of GRADINI) {
      const gr = this.gradini[s.posto];
      if (!gr.el) continue;
      const q = pos[s.posto];
      gr.el.style.display = q.dietro ? "none" : "";
      gr.el.style.left = `${q.x}px`;
      gr.el.style.top = `${q.y}px`;
      gr.el.style.zIndex = String(4 - s.posto);          // il 1° sempre sopra
      gr.el.style.transform = `translate(-50%, -100%) scale(${scala})`;
    }
  }
}
