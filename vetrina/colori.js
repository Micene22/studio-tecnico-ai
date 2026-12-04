// Ricolorazione dei modelli Kenney con la nostra palette, in codice: i kit usano una sola texture-tavolozza
// (Textures/colormap.png, riquadri di colore); qui ogni pixel cambia tinta e saturazione, la luminosità resta.
// Così i colori di serie del kit non arrivano mai a schermo.
import * as THREE from "three";

const giaFatte = new Map();   // texture originale + modo -> texture ricolorata

function hsl(r, g, b) {
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2;
  if (max === min) return [0, 0, l];
  const d = max - min;
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  let h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, s, l];
}

const daHsl = (h, s, l) => new THREE.Color().setHSL(h / 360, s, Math.min(1, Math.max(0, l)));

// la regola, esportata per l'anteprima: [tinta, saturazione, luminosità] -> colore nostro
export function tintaNostra(h, s, l, modo) {
  if (modo === "grigio") return daHsl(210, 0.04, 0.35 + l * 0.5);          // reparto "in arrivo"
  if (modo === "mobili") {                                                 // Furniture Kit: colori di materiale
    if (s < 0.25) return daHsl(212, 0.1, 0.16 + l * 0.6);                  // metalli: grigio ardesia
    if (h >= 15 && h < 50) return daHsl(32, 0.3, 0.42 + l * 0.25);         // legno: noce chiaro, tenue
    if (h >= 75 && h < 180) return daHsl(148, 0.24, 0.3 + l * 0.3);        // piante: salvia
    return daHsl(212, 0.3, 0.32 + l * 0.3);                                // tessuti: blu ardesia
  }
  if (s < 0.2) {                                                           // neutri: come il tempio Schede
    if (l > 0.72) return daHsl(40, 0.24, 0.9 + (l - 0.72) * 0.25);         // muri: bianco caldo
    if (l < 0.33) return daHsl(212, 0.2, 0.24 + l * 0.35);                 // tetti e cornici: ardesia
    return daHsl(38, 0.16, 0.7 + (l - 0.33) * 0.4);                        // grigi medi: pietra chiara
  }
  if (h >= 180 && h < 260) return daHsl(205, 0.32, 0.5 + l * 0.32);       // vetri: azzurro polvere
  if (h >= 75 && h < 180) return daHsl(148, 0.22, 0.3 + l * 0.4);         // verdi: salvia
  if (h >= 260 && h < 335) return daHsl(222, 0.28, 0.3 + l * 0.35);       // viola/rosa: blu ardesia
  if (h >= 22 && h < 75) return daHsl(38, 0.58, 0.38 + l * 0.35);         // gialli/arancio: ambra
  return daHsl(12, 0.42, 0.35 + l * 0.3);                                  // rossi: terracotta
}

// proteggi(x, y) con x, y in [0, 1): true = pixel lasciato com'è (es. la pelle dei personaggi)
export function ricoloraTexture(tex, modo = "colore", proteggi = null) {
  const chiave = `${tex.uuid}:${modo}`;
  if (giaFatte.has(chiave)) return giaFatte.get(chiave);
  const img = tex.image;
  const tela = document.createElement("canvas");
  tela.width = img.width;
  tela.height = img.height;
  const ctx = tela.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(img, 0, 0);
  const dati = ctx.getImageData(0, 0, tela.width, tela.height);
  const p = dati.data;
  for (let i = 0; i < p.length; i += 4) {
    const k = i / 4, x = (k % tela.width) / tela.width, y = Math.floor(k / tela.width) / tela.height;
    if (proteggi && proteggi(x, y)) continue;
    const [h, s, l] = hsl(p[i] / 255, p[i + 1] / 255, p[i + 2] / 255);
    const c = tintaNostra(h, s, l, modo);
    p[i] = Math.round(c.r * 255);
    p[i + 1] = Math.round(c.g * 255);
    p[i + 2] = Math.round(c.b * 255);
  }
  ctx.putImageData(dati, 0, 0);
  const nuova = new THREE.CanvasTexture(tela);
  nuova.flipY = tex.flipY;
  nuova.colorSpace = THREE.SRGBColorSpace;
  nuova.wrapS = tex.wrapS;
  nuova.wrapT = tex.wrapT;
  nuova.magFilter = tex.magFilter;
  nuova.minFilter = tex.minFilter;
  nuova.channel = tex.channel;
  giaFatte.set(chiave, nuova);
  return nuova;
}

// pelle e capelli dei Mini Characters: il blocco a sinistra della seconda fascia della tavolozza
export const PELLE_MINI = (x, y) => x < 0.5 && y >= 0.5 && y < 0.75;

export function ricoloraModello(oggetto, modo = "colore", proteggi = null) {
  oggetto.traverse((n) => {
    if (!n.isMesh) return;
    n.castShadow = true;
    n.receiveShadow = true;
    const cambia = (m) => {
      const nuovo = m.clone();
      if (m.map && m.map.image) nuovo.map = ricoloraTexture(m.map, modo, proteggi);
      else if (m.color) nuovo.color = tintaNostra(...hsl(m.color.r, m.color.g, m.color.b), modo);
      nuovo.roughness = 0.85;
      nuovo.metalness = 0;
      return nuovo;
    };
    n.material = Array.isArray(n.material) ? n.material.map(cambia) : cambia(n.material);
  });
}
