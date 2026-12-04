// Il mondo attorno al campus nella vista a tutto schermo (compito 12): prato che sfuma nella nebbia, cielo dell'ora
// dorata, strade e lampioni (Kenney City Kit Roads 2.2), auto di passaggio (Kenney Car Kit 3.1), alberi oltre la strada.
// Effetti della qualità alta: GTAO (ombre di contatto), bloom solo sugli accenti luminosi, contorno sotto il mouse.
// Tutto locale (vendor/three), nessun CDN.
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { GTAOPass } from "three/addons/postprocessing/GTAOPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutlinePass } from "three/addons/postprocessing/OutlinePass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";

const NEBBIA = 0xf0d3b3;          // orizzonte caldo: stesso colore di nebbia, sfondo e base del cielo
const CIELO = 0x8fb3d4;
const PRATO = 0xa7b98a;
const MEZZO_LATO = 18;            // anello stradale attorno al campus (asse della strada)
const PASSO = 3;                  // una mattonella di strada = 3 unità
const CORSIA = 0.72;

// mattonelle del kit (misurate sui .glb): la dritta corre lungo x, la curva unisce -x e +z, il lampione ha il braccio
// verso -z, le auto guardano verso +z
const ROT_CURVA = { "1,1": -Math.PI / 2, "-1,1": Math.PI, "1,-1": 0, "-1,-1": Math.PI / 2 };

export class Mondo {
  constructor(campus, { caricaGlb }) {
    this.c = campus;
    this.caricaGlb = caricaGlb;
    this.auto = [];
    this.basso = campus.prestazioniBasse;
  }

  async costruisci() {
    const c = this.c;
    const pmrem = new THREE.PMREMGenerator(c.renderer);
    c.scena.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    c.scena.environmentIntensity = 0.32;
    c.scena.background = new THREE.Color(NEBBIA);
    c.scena.fog = new THREE.Fog(NEBBIA, this.basso ? 48 : 58, this.basso ? 120 : 165);
    this._cielo();
    this._prato();
    this.gruppo = new THREE.Group();
    c.scena.add(this.gruppo);
    await this._strade();
    await this._auto();
    this._alberiFuori();
  }

  _cielo() {
    const mat = new THREE.ShaderMaterial({
      side: THREE.BackSide, depthWrite: false, fog: false,
      uniforms: { basso: { value: new THREE.Color(NEBBIA) }, alto: { value: new THREE.Color(CIELO) } },
      vertexShader: "varying vec3 p; void main(){ p = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: "uniform vec3 basso; uniform vec3 alto; varying vec3 p;"
        + "void main(){ float k = smoothstep(0.02, 0.55, p.y); gl_FragColor = vec4(mix(basso, alto, k), 1.0);\n"
        + "#include <tonemapping_fragment>\n#include <colorspace_fragment>\n}",
    });
    const cielo = new THREE.Mesh(new THREE.SphereGeometry(400, 32, 16), mat);
    cielo.renderOrder = -1;
    this.c.scena.add(cielo);
  }

  _prato() {
    const prato = new THREE.Mesh(new THREE.CircleGeometry(420, 64),
      new THREE.MeshStandardMaterial({ color: PRATO, roughness: 1 }));
    prato.rotation.x = -Math.PI / 2;
    prato.position.y = -0.02;
    prato.receiveShadow = true;
    this.c.scena.add(prato);
    // il prato del campus un filo più chiaro, senza bordo (nessun disco sospeso)
    const campus = new THREE.Mesh(new THREE.CircleGeometry(16, 64),
      new THREE.MeshStandardMaterial({ color: 0xb5c69a, roughness: 1, transparent: true, opacity: 0.75 }));
    campus.rotation.x = -Math.PI / 2;
    campus.position.y = -0.01;
    campus.receiveShadow = true;
    this.c.campo.add(campus);
  }

  async _modello(file) {
    const gltf = await this.caricaGlb(this.c.loader, file);
    if (!gltf) return null;
    gltf.scene.traverse((o) => {
      if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; }
    });
    return gltf.scene;
  }

  _posa(modello, x, z, rot, scala = PASSO) {
    const m = modello.clone();
    m.scale.setScalar(scala);
    m.position.set(x, 0, z);
    m.rotation.y = rot;
    this.gruppo.add(m);
    return m;
  }

  async _strade() {
    const s = this.c.catalogo.strade;
    if (!s) return;
    const [dritta, curva, incrocio, lampione] = await Promise.all(
      [s.dritta, s.curva, s.incrocio, s.lampione].map((f) => this._modello(f)));
    if (!dritta || !curva || !incrocio) return;
    for (const m of [dritta, curva, incrocio]) m.traverse((o) => { if (o.isMesh) o.castShadow = false; });
    const H = MEZZO_LATO;
    for (let i = -H + PASSO; i < H; i += PASSO) {
      const croce = i === 0;
      for (const lato of [-1, 1]) {
        this._posa(croce ? incrocio : dritta, i, lato * H, 0);              // lati lungo x
        this._posa(croce ? incrocio : dritta, lato * H, i, Math.PI / 2);    // lati lungo z
      }
    }
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) this._posa(curva, sx * H, sz * H, ROT_CURVA[`${sx},${sz}`]);
    // dagli incroci le strade escono dal campus e si perdono nella nebbia
    const lunghezza = this.basso ? 66 : 150;
    for (let d = H + PASSO; d <= H + lunghezza; d += PASSO) {
      for (const verso of [-1, 1]) {
        this._posa(dritta, 0, verso * d, Math.PI / 2);
        this._posa(dritta, verso * d, 0, 0);
      }
    }
    if (lampione) {
      const fuori = H + PASSO / 2 + 0.25;
      for (let i = -H + PASSO; i < H; i += 2 * PASSO) {
        if (Math.abs(i) < PASSO) continue;
        this._posa(lampione, i, fuori, 0, 2.6);
        this._posa(lampione, fuori, i, Math.PI / 2, 2.6);
        this._posa(lampione, i, -fuori, Math.PI, 2.6);
        this._posa(lampione, -fuori, i, -Math.PI / 2, 2.6);
      }
    }
  }

  async _auto() {
    const a = this.c.catalogo.auto;
    if (!a) return;
    const modelli = (await Promise.all(a.file.map((f) => this._modello(f)))).filter(Boolean);
    if (!modelli.length) return;
    const quante = this.basso ? 4 : 7;
    for (let i = 0; i < quante; i++) {
      const m = this._posa(modelli[i % modelli.length], 0, 0, 0, 0.62);
      const orario = i % 2 === 0;
      this.auto.push({ m, orario, s: (i / quante) * 8 * MEZZO_LATO * (orario ? 1 : 1.07),
        velocita: 3.4 + (i % 3) * 0.7, giro: MEZZO_LATO + (orario ? CORSIA : -CORSIA) });
    }
  }

  _alberiFuori() {   // oltre la strada: piccoli boschetti che danno profondità
    let seme = 11;
    const caso = () => ((seme = (seme * 16807) % 2147483647) / 2147483647);
    const tinte = [0x7a9a6a, 0x6b8c62, 0x8ba878, 0x93a96f];
    const tronco = new THREE.MeshStandardMaterial({ color: 0x7d6148, roughness: 1 });
    const quanti = this.basso ? 45 : 140;
    let messi = 0;
    for (let t = 0; t < 2000 && messi < quanti; t++) {
      const x = (caso() * 2 - 1) * 95, z = (caso() * 2 - 1) * 95;
      const distanza = Math.max(Math.abs(x), Math.abs(z));
      if (distanza < MEZZO_LATO + 3.5 || Math.abs(x) < 3.2 || Math.abs(z) < 3.2) continue;
      const albero = new THREE.Group();
      const alt = 0.8 + caso() * 0.8;
      const t1 = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.16, alt, 6), tronco);
      t1.position.y = alt / 2;
      albero.add(t1);
      const chioma = new THREE.Mesh(caso() > 0.45 ? new THREE.ConeGeometry(0.95, 2.2, 7) : new THREE.IcosahedronGeometry(1, 0),
        new THREE.MeshStandardMaterial({ color: tinte[messi % tinte.length], flatShading: true, roughness: 0.9 }));
      chioma.position.y = alt + 0.9;
      chioma.castShadow = distanza < 32;
      albero.add(chioma);
      albero.position.set(x, 0, z);
      albero.scale.setScalar(0.9 + caso() * 0.9);
      this.gruppo.add(albero);
      messi++;
    }
  }

  // auto in giro sull'anello: corsia esterna in senso orario, interna al contrario; svolta morbida agli angoli
  fotogramma(dt) {
    for (const a of this.auto) {
      const lato = 2 * a.giro, perimetro = 4 * lato;
      a.s = (a.s + a.velocita * dt) % perimetro;
      const s = a.orario ? a.s : perimetro - a.s;
      const p = puntoSulQuadrato(a.giro, s);
      const davanti = puntoSulQuadrato(a.giro, (s + (a.orario ? 1.2 : -1.2) + perimetro) % perimetro);
      a.m.position.set(p.x, 0.02, p.z);
      const voluto = Math.atan2(davanti.x - p.x, davanti.z - p.z);
      let diff = voluto - a.m.rotation.y;
      diff = Math.atan2(Math.sin(diff), Math.cos(diff));
      a.m.rotation.y += diff * Math.min(1, dt * 8);
    }
  }
}

function puntoSulQuadrato(h, s) {
  const lato = 2 * h;
  const k = Math.floor(s / lato), r = s - k * lato;
  switch (k % 4) {
    case 0: return { x: -h + r, z: h };
    case 1: return { x: h, z: h - r };
    case 2: return { x: h - r, z: -h };
    default: return { x: -h, z: -h + r };
  }
}

// ---------------------------------------------------------------- effetti della qualità alta

export class Effetti {
  constructor(campus) {
    const c = campus;
    this.c = c;
    const w = Math.max(1, c.tela.clientWidth), h = Math.max(1, c.tela.clientHeight);
    this.composer = new EffectComposer(c.renderer);
    this.composer.addPass(new RenderPass(c.scena, c.camera));
    this.gtao = new GTAOPass(c.scena, c.camera, w, h);
    this.gtao.blendIntensity = 0.85;
    this.gtao.updateGtaoMaterial({ radius: 0.7, distanceExponent: 1.4, thickness: 1.2, scale: 1 });
    this.composer.addPass(this.gtao);
    // soglia alta: fioriscono solo gli accenti resi «più che bianchi» (anelli, fari, finestre accese)
    this.bloom = new UnrealBloomPass(new THREE.Vector2(w, h), 0.6, 0.5, 1.0);
    this.composer.addPass(this.bloom);
    this.contorno = new OutlinePass(new THREE.Vector2(w, h), c.scena, c.camera);
    Object.assign(this.contorno, { edgeStrength: 4, edgeGlow: 0.35, edgeThickness: 1.6, pulsePeriod: 0 });
    this.contorno.visibleEdgeColor.set(0xfff0c2);
    this.contorno.hiddenEdgeColor.set(0x8a6a3a);
    this.composer.addPass(this.contorno);
    this.composer.addPass(new OutputPass());
  }

  dimensioni(w, h) {
    this.composer.setPixelRatio(this.c.renderer.getPixelRatio());
    this.composer.setSize(w, h);
  }

  disegna(selezionato) {
    this.contorno.selectedObjects = selezionato ? [selezionato] : [];
    this.composer.render();
  }
}
