// Pagina /gioco (compito 12): barra in alto con i 4 numeri vivi, menu a icone con pannelli da videogioco, Podio con
// fascicolo e timbro. I dati arrivano da /api (stesse funzioni della vista classica), sempre con il token di sessione.
import * as THREE from "three";
import { costruisciLegenda, NOMI_STATO } from "./ripiego.js";
import { Campus, PODIO, BACHECA, CALENDARIO, CANTIERE, ARCHIVIO, esc } from "./scena.js";
import { Podio, COLORI_ESITO } from "./podio.js";
import { Luoghi } from "./luoghi.js";

const TOKEN = document.querySelector('meta[name="token"]').content;
const CHIAVE_QUALITA = "gestionale.qualita_grafica";    // solo nella demo: lì le impostazioni non si salvano
const OGNI_MS = 20000;
const CHIAVE_GIRO_VISTO = "gestionale.giro_visto";     // compito 15: riepilogo di fine giro già chiuso
// compito 16: Archivio (filtri come /api/gare)
const NOMI_FILTRO = { tutte: "Tutte", passano: "Passano", da_leggere: "Da leggere", a_mano: "Da caricare a mano",
  fuori_gara: "Fuori gara", scadute: "Scadute" };
let vistaCalendario = "mese", anchePassate = false;      // compito 16 (C3): Calendario a mese o a elenco
const statoArchivio = { filtro: "tutte", q: "", giudizi: "", regioni: "", entro: "", sede: false, pagina: 0 };
const NOMI_GIRI = { mattina: "del mattino", sera: "della sera", manuale: "manuale (Avvia ora)" };
// Attenzione: le funzioni chiamate all'avvio (mostraStato e seguenti) girano prima delle righe sotto «avvio»:
// costanti e variabili che usano vanno dichiarate qui sopra (compito 15, errore «before initialization»).
const $ = (s, r = document) => r.querySelector(s);

async function api(percorso, corpo) {
  const r = await fetch(percorso, {
    method: corpo ? "POST" : "GET", cache: "no-store", credentials: "same-origin",
    headers: { "X-Gestionale-Token": TOKEN, ...(corpo ? { "Content-Type": "application/json" } : {}) },
    body: corpo ? JSON.stringify(corpo) : undefined,
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.errore || `Errore ${r.status}`);
  return j;
}

// compito 16, blocco 4: un file grezzo alla volta (PDF o ZIP), niente JSON
async function inviaFile(percorso, file) {
  const r = await fetch(percorso, {
    method: "POST", cache: "no-store", credentials: "same-origin",
    headers: { "X-Gestionale-Token": TOKEN, "Content-Type": "application/octet-stream" }, body: file,
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.errore || `Errore ${r.status}`);
  return j;
}

function avviso(testo, errore = false) {
  const a = $("#avviso");
  a.textContent = testo;
  a.className = errore ? "errore" : "";
  a.hidden = false;
  clearTimeout(avviso.t);
  avviso.t = setTimeout(() => { a.hidden = true; }, errore ? 7000 : 3500);
}

const dataIt = (iso) => (iso ? new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString("it-IT") : "—");
const euro = (v) => (v == null ? "—" : `${v.toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`);
const oraIt = (iso) => new Date(iso).toLocaleString("it-IT", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const ICONE_EVENTO = { bando: "📥", scartata: "⛔", scheda: "📄", decisione: "🔖", ricerca: "🔎", giro: "✅",
  in_corso: "⏳", errore: "⚠️", documenti: "📎", a_mano: "✋" };

// ---------------------------------------------------------------- avvio
let stato = await api("/api/stato").catch((e) => {
  $("#caricamento").textContent = `Non riesco a leggere i dati: ${e.message}`;
  throw e;
});
const parametri = new URLSearchParams(location.search);
const qualita = ["alta", "bassa"].includes(parametri.get("qualita")) ? parametri.get("qualita")
  : (stato.demo && localStorage.getItem(CHIAVE_QUALITA)) || stato.qualita_grafica || "alta";
document.body.dataset.qualita = qualita;
$("#qualita-chip").textContent = `Qualità ${qualita}`;

costruisciLegenda($("#legenda"));
const campus = new Campus($("#vetrina"), apriAgente, { gioco: true, qualita, margineAlto: 72 });
await campus.pronta;
$("#caricamento").remove();
const podio = new Podio(campus, { apriGara: apriFascicolo, apriElenco });
const luoghi = new Luoghi(campus, { apriGara: apriFascicolo, apriBacheca: () => apriLuogo("bacheca", apriBacheca),
  apriCalendario: () => apriLuogo("calendario", apriCalendario), apriCantiere: () => apriLuogo("cantiere", apriCantiere),
  apriArchivio: () => apriLuogo("archivio", () => apriArchivio()) });
const dopoPodio = campus.dopoFotogramma;
campus.dopoFotogramma = (dt, t) => {
  dopoPodio?.(dt, t);
  luoghi.fotogramma(dt, t);
};
inquadra();
let datiPodio = null, datiLuoghi = null, meseCalendario = null, eventiVisti = null;
// compito 16: esiti dei requisiti calcolati sul curriculum fittizio (manca un profilo_studio.toml valido)
// compito 16: avviso fisso sugli esiti dei requisiti ('esempio' o 'incompleto'; true dei dati vecchi = 'esempio')
const AVVISO_CV = (tipo) => !tipo ? "" : tipo === "incompleto"
  ? `<p class="attenzione avviso-cv">Curriculum incompleto: gli esiti dei requisiti non sono affidabili. Completalo in 🏢 Studio.</p>`
  : `<p class="attenzione avviso-cv">Curriculum di esempio: gli esiti non sono quelli del tuo studio. Inseriscilo in 🏢 Studio.</p>`;
mostraStato(stato);
await aggiornaPodio();
await aggiornaLuoghi().catch((e) => avviso(e.message, true));
setInterval(() => aggiornaTutto().catch(() => {}), OGNI_MS);
window.gioco = { campus, podio, luoghi, api, apriAgente, apriFascicolo, apriBacheca, apriArchivio };       // per il collaudo dalla console

async function aggiornaTutto() {
  stato = await api("/api/stato");
  mostraStato(stato);
  await aggiornaPodio();
  await aggiornaLuoghi();
}

async function aggiornaLuoghi() {
  datiLuoghi = await api("/api/luoghi");
  luoghi.aggiorna(datiLuoghi);
  mostraEventi(datiLuoghi.eventi);
}

async function aggiornaPodio() {
  datiPodio = await api("/api/podio");
  podio.aggiorna(datiPodio);
}

// ---------------------------------------------------------------- barra in alto
function mostraStato(s) {
  campus.aggiorna(s.reparti, s.agenti, campus.scelto);
  $("#studio").textContent = s.studio || "Gestionale gare";
  $("#studio").title = s.studio || "Gestionale gare";        // nome intero al passaggio del mouse (nella barra si accorcia)
  $("#chip-demo").hidden = !s.demo;
  $("#icona-demo").hidden = !s.demo;
  const b = s.barra;
  $("#n-nuovi b").textContent = b.bandi_nuovi ?? "—";
  $("#n-decidere b").textContent = b.da_decidere;
  $("#n-decidere").classList.toggle("acceso", b.da_decidere > 0);
  const p = b.prossima_scadenza;
  $("#n-scadenza b").textContent = p ? `${p.giorni} gg` : "—";
  $("#n-scadenza").title = p ? `${p.tipo} · ${p.id_fonte} · ${dataIt(p.data)}` : "Nessuna scadenza in arrivo";
  $("#n-scadenza").classList.toggle("urgente", !!p && p.giorni <= 7);
  $("#n-spesa b").textContent = b.spesa_mese_eur == null ? "—" : euro(b.spesa_mese_eur);
  $("#n-spesa small").textContent = b.piano ? `Spesa del mese · ${b.piano}` : "Spesa del mese";
  mostraGiro(s.giro);
}

// ---------------------------------------------------------------- compito 13: «Avvia ora»

function mostraGiro(g) {
  const b = $("#avvia-ora");
  b.hidden = !g?.disponibile;                    // in demo il pulsante non c'è
  if (!g?.disponibile) return;
  b.disabled = g.in_corso;
  b.classList.toggle("in-corso", g.in_corso);
  $("span", b).textContent = g.in_corso ? "giro in corso" : "Avvia ora";
  b.title = g.in_corso ? `Giro in corso${g.passo ? `: ${g.passo.nome}` : ""}` : "Avvia ora il giro completo: ricerca TED, filtro, valutazione, schede";
  if (!g.in_corso) mostraFineGiro(g.ultimo);     // compito 15: riepilogo evidente, finché non si chiude
  clearTimeout(mostraGiro.t);
  if (g.in_corso) mostraGiro.t = setTimeout(() => aggiornaTutto().catch(() => {}), 5000);   // avanzamento più fitto
}

// Compito 15: alla fine di un giro un riquadro con esito e numeri (bandi nuovi, raccolte, schede, spesa). Resta finché
// non si preme «Ho visto» (anche se la pagina era chiusa quando il giro è finito: vale per le 24 ore dopo la fine).

function mostraFineGiro(u) {
  const vecchio = !u?.fine || Date.now() - new Date(u.fine).getTime() > 24 * 3600 * 1000;
  if (vecchio || localStorage.getItem(CHIAVE_GIRO_VISTO) === u.inizio) return;
  let r = $("#fine-giro");
  if (!r) {
    r = document.createElement("section");
    r.id = "fine-giro";
    document.body.append(r);
  }
  const ok = u.esito === "ok";
  const righe = u.numeri?.righe || ["I numeri del giro non si leggono adesso (database non raggiungibile)."];
  r.className = ok ? "" : "errore";
  r.innerHTML = `<h3>${ok ? "✅" : "⚠️"} Giro ${esc(NOMI_GIRI[u.giro] || u.giro)} finito${ok ? "" : " con errori"}</h3>
    <p class="quando">${esc(oraIt(u.inizio))} → ${esc(oraIt(u.fine))}</p>
    <ul>${righe.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
    ${ok ? "" : `<p>Dettagli e log in ⏱️ Esecuzione.</p>`}
    <button type="button" class="ho-visto">Ho visto</button>`;
  $(".ho-visto", r).addEventListener("click", () => {
    localStorage.setItem(CHIAVE_GIRO_VISTO, u.inizio);
    r.remove();
  });
}

$("#avvia-ora").addEventListener("click", async () => {
  let g;
  try {
    g = await api("/api/giro");
  } catch (e) {
    return avviso(e.message, true);
  }
  if (g.in_corso) return mostraGiro(g);
  const c = g.conferma;
  const residui = Object.entries(c.residui).map(([k, v]) => `<tr><td>${NOMI_PERIODO[k] || esc(k)}</td>
    <td>${v == null ? "nessun tetto" : euro(v)}</td></tr>`).join("");
  const p = pannello("▶️ Avvia ora il giro", `
    <p>Fa la stessa cosa del giro delle 06:00: <b>ricerca su TED</b>, filtro del profilo, valutazione rapida con il
      modello locale, poi la <b>coda delle schede</b>.</p>
    <div class="riga-stato"><b>Schede in coda</b> · ${c.coda}</div>
    <h3>Quanto resta dei tetti di spesa</h3>
    <table class="tabella"><tr><th>Periodo</th><th>Resta</th></tr>${residui}</table>
    ${c.avviso ? `<p class="attenzione">${esc(c.avviso)}</p>` : ""}
    <p class="tenue">Gira in background: l'avanzamento compare nel flusso degli eventi in basso a destra.</p>
    <div class="riga-pulsanti"><button type="button" class="primario conferma-giro">Avvia il giro</button>
      <button type="button" class="annulla-giro">Annulla</button></div>`);
  $(".annulla-giro", p).addEventListener("click", () => { p.hidden = true; });
  $(".conferma-giro", p).addEventListener("click", async (ev) => {
    ev.target.disabled = true;
    try {
      const r = await api("/api/giro/avvia", { conferma: true });
      p.hidden = true;
      avviso(r.messaggio);
      await aggiornaTutto();
    } catch (e) {
      ev.target.disabled = false;
      avviso(e.message, true);
    }
  });
});

$("#n-decidere").addEventListener("click", () => vaiAlPodio());
$("#n-spesa").addEventListener("click", () => apriPannello("spesa"));
$("#n-nuovi").addEventListener("click", () => vaiAlCampus());
$("#n-scadenza").addEventListener("click", () => {
  const p = stato.barra.prossima_scadenza;
  if (p?.id_procedura) apriFascicolo(p.id_procedura);
});
const LUOGHI = {          // striscia di navigazione a sinistra: punto da inquadrare e distanza
  podio: () => [PODIO.clone().setY(1.6), 21],
  bacheca: () => [BACHECA.clone().setY(1.6), 13],
  calendario: () => [CALENDARIO.clone().setY(1.8), 13],
  cantiere: () => [CANTIERE[0].clone().lerp(CANTIERE[CANTIERE.length - 1], 0.5).setY(1.5), 21],
  archivio: () => [ARCHIVIO.clone().setY(1.2), 10],
};
for (const b of document.querySelectorAll("[data-vai]")) {
  b.addEventListener("click", () => vaiA(b.dataset.vai));
}

async function vaiA(luogo) {
  if (luogo === "campus") return vaiAlCampus();
  if (luogo === "archivio") return apriLuogo("archivio", () => apriArchivio());   // lo schedario da solo non dice nulla
  chiudiTutto();
  if (campus.dentro) await campus.esci();
  await campus.volaA(...LUOGHI[luogo]());
}
for (const b of document.querySelectorAll("[data-pannello]")) b.addEventListener("click", () => apriPannello(b.dataset.pannello));
$("#aggiorna").addEventListener("click", async () => {
  const b = $("#aggiorna");
  b.classList.add("gira");
  try {
    await aggiornaTutto();
    avviso("Dati aggiornati adesso");
  } catch (e) {
    avviso(e.message, true);
  } finally {
    setTimeout(() => b.classList.remove("gira"), 600);
  }
});

// aprire un luogo (clic sull'oggetto 3D): pannello a destra e telecamera sul luogo, nella parte di schermo libera
async function apriLuogo(luogo, apri) {
  apri();
  if (campus.dentro) await campus.esci();
  const [punto, distanza] = LUOGHI[luogo]();
  await campus.volaA(spostaPerPannello(punto, distanza), distanza);
}

function spostaPerPannello(punto, distanza) {
  const p = $("#pannello");
  if (p.hidden) return punto;
  const coperto = (p.offsetWidth + 28) / innerWidth;          // frazione di schermo coperta dal pannello
  const meta = distanza * Math.tan(THREE.MathUtils.degToRad(campus.camera.fov / 2)) * campus.camera.aspect;
  const destra = new THREE.Vector3().setFromMatrixColumn(campus.camera.matrixWorld, 0).setY(0).normalize();
  return punto.clone().addScaledVector(destra, meta * coperto);
}

function vaiAlPodio() {
  return vaiA("podio");
}

// inquadratura d'insieme: campus e Podio, un po' più da lontano se la finestra è stretta
function distanzaInsieme() {
  return 41 * Math.max(1, 1.7 / (innerWidth / innerHeight)) ** 0.85;
}

function centro() {
  return new THREE.Vector3(2.2, 1.2, 2.2);
}

function inquadra() {
  const scarto = campus.scartoBase.clone().setLength(distanzaInsieme());
  campus.controlli.target.copy(centro());
  campus.camera.position.copy(centro()).add(scarto);
  campus.controlli.update();
}

async function vaiAlCampus() {
  chiudiTutto();
  if (campus.dentro) return campus.esci();
  await campus.volaA(centro(), distanzaInsieme());
}

// ---------------------------------------------------------------- pannelli
function chiudiTutto() {
  $("#pannello").hidden = true;
  $("#fascicolo").hidden = true;
}
for (const c of document.querySelectorAll(".pannello .chiudi")) c.addEventListener("click", () => {
  c.closest(".pannello").hidden = true;
  if (c.closest("#pannello") && campus.dentro) guardaInUfficio(campus.uffici[campus.dentro].centro);   // ufficio di nuovo al centro
});

// dentro un ufficio: sposta la vista (stessa angolazione e zoom) verso un punto, in modo morbido
async function guardaInUfficio(punto, ms = 450) {
  if (campus.transizione) return;
  const da = campus.controlli.target.clone();
  await campus._anima(ms, (k) => campus._guarda(da.clone().lerp(punto, k)));
}

// pannello di un agente aperto: l'agente va nella parte di schermo libera, a sinistra del pannello (come per i luoghi)
function inquadraAgente(chiave) {
  const u = campus.dentro && campus.uffici[campus.dentro];
  const p = u?.postazioni[chiave];
  if (!p) return;
  const punto = p.g.getWorldPosition(new THREE.Vector3()).setY(u.centro.y);
  const distanza = campus.camera.position.distanceTo(campus.controlli.target) / (campus.camera.zoom || 1);
  return guardaInUfficio(spostaPerPannello(punto, distanza));
}
window.addEventListener("keydown", (ev) => { if (ev.key === "Escape") chiudiTutto(); });

function pannello(titolo, html) {
  const p = $("#pannello");
  $("h2", p).textContent = titolo;
  $(".corpo", p).innerHTML = html;
  $("#fascicolo").hidden = true;
  p.classList.remove("largo");            // un solo #pannello per tutti: la larghezza la sceglie chi lo apre
  p.hidden = false;
  p.classList.remove("entra");
  void p.offsetWidth;
  p.classList.add("entra");
  return p;
}

const pallino = (colore) => `<i class="semaforo ${esc(colore)}"></i>`;

async function apriPannello(tipo) {
  let m;
  try {
    m = await api("/api/menu");
  } catch (e) {
    return avviso(e.message, true);
  }
  ({ chiavi: pannelloChiavi, spesa: pannelloSpesa, impostazioni: pannelloImpostazioni, esecuzione: pannelloEsecuzione,
    demo: pannelloDemo, studio: pannelloStudio })[tipo](m);
}

function pannelloChiavi(m) {
  const c = m.chiave;
  const p = pannello("🔑 Chiavi API", `
    <div class="riga-stato">${pallino(c.impostata ? "verde" : c.demo ? "grigio" : "giallo")}
      <b>Gemini</b> · ${c.demo ? "disattivate nella demo" : c.impostata ? `impostata, termina con <code>••••${esc(c.ultime4)}</code>` : "non impostata"}
      ${c.origine ? `<span class="tenue">(da ${esc(c.origine)})</span>` : ""}</div>
    <p class="tenue">La chiave si salva solo nel file <code>.cruscotto/segreti.json</code> di questo computer e non torna mai
      indietro: qui vedi al massimo le ultime 4 cifre.</p>
    <form class="modulo" autocomplete="off">
      <label>Nuova chiave<input name="chiave" type="password" autocomplete="new-password" spellcheck="false"
        placeholder="${c.demo ? "Non disponibile nella demo" : "Incolla qui la chiave"}" ${c.demo ? "disabled" : ""}></label>
      <button class="primario" ${c.demo ? "disabled" : ""}>Salva la chiave</button>
    </form>
    ${c.impostata ? `<div class="azioni-chiave">
      <button type="button" class="verifica">Verifica</button>
      <button type="button" class="elimina" ${c.origine !== "file" ? "disabled title='La chiave viene da una variabile d’ambiente'" : ""}>Elimina</button>
    </div><div class="esito-chiave"></div>` : ""}
    ${m.modello ? `<h3>Modello per le schede</h3><p>${m.modello.attuale ? `<b>${esc(m.modello.attuale)}</b>
      <span class="tenue">· ${esc(m.modello.descrizione)}${m.modello.da === ".env" ? " · dal .env" : ""}</span>` : "nessuno scelto"}</p>
      ${c.impostata ? `<p class="tenue">Per cambiarlo premi «Verifica»: compare l'elenco dei modelli della chiave.</p>` : ""}` : ""}`);
  collegaAzioniChiave(p, c);
  $("form", p).addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const campo = ev.target.chiave;
    const valore = campo.value;
    campo.value = "";                  // la chiave non resta nella pagina
    try {
      await api("/api/chiave", { chiave: valore });
      avviso("Chiave salvata");
      apriPannello("chiavi");
    } catch (e) {
      avviso(e.message, true);
    }
  });
}

// Compito 16: verifica, eliminazione (con conferma) e scelta del modello, come nel pannello della vista classica
function collegaAzioniChiave(p, c) {
  const esito = p.querySelector(".esito-chiave");
  p.querySelector(".verifica")?.addEventListener("click", async (ev) => {
    ev.target.disabled = true;
    esito.innerHTML = `<p class="tenue">Chiedo a Google l'elenco dei modelli…</p>`;
    let r;
    try { r = await api("/api/chiave", { azione: "verifica" }); } catch (e) { esito.innerHTML = `<p class="errore">${esc(e.message)}</p>`; ev.target.disabled = false; return; }
    ev.target.disabled = false;
    const v = r.verifica;
    esito.innerHTML = `<p class="${v.ok ? "ok" : "errore"}">${esc(v.messaggio)}</p>${v.modelli.length ? `<form class="modulo scelta-modello">
      <label>Modello per le schede<select name="modello">${v.modelli.map((x) => `<option value="${esc(x.nome)}">${esc(x.nome)}${x.non_disponibile ? " — non disponibile col piano gratuito" : ""}</option>`).join("")}</select></label>
      <p class="tenue descrizione-modello">${esc(v.modelli[0].descrizione)}</p>
      <button class="primario">Usa questo modello</button></form>` : ""}`;
    const f = esito.querySelector("form");
    if (!f) return;
    f.modello.addEventListener("change", () => {
      f.querySelector(".descrizione-modello").textContent = v.modelli.find((x) => x.nome === f.modello.value)?.descrizione || "";
    });
    f.addEventListener("submit", async (e2) => {
      e2.preventDefault();
      try { await api("/api/chiave", { azione: "modello", modello: f.modello.value }); avviso(`Modello impostato: ${f.modello.value}`); apriPannello("chiavi"); }
      catch (e) { avviso(e.message, true); }
    });
  });
  p.querySelector(".elimina")?.addEventListener("click", () => {
    esito.innerHTML = `<div class="conferma"><p>Eliminare la chiave dal file del progetto? Le schede non potranno usare Gemini finché non ne salvi un'altra.</p>
      <button type="button" class="primario si">Sì, elimina</button> <button type="button" class="no">Annulla</button></div>`;
    esito.querySelector(".no").addEventListener("click", () => { esito.innerHTML = ""; });
    esito.querySelector(".si").addEventListener("click", async () => {
      try { await api("/api/chiave", { azione: "elimina", conferma: true }); avviso("Chiave eliminata"); apriPannello("chiavi"); }
      catch (e) { avviso(e.message, true); }
    });
  });
}

const NOMI_PERIODO = { giorno: "Oggi", settimana: "Settimana", mese: "Mese" };

function pannelloSpesa(m) {
  const s = m.spesa;
  if (!s) return pannello("💶 Spesa e tetti", `<p class="tenue">Spesa non disponibile.</p>`);
  const righe = Object.entries(s.periodi).map(([k, v]) => `<tr><td>${NOMI_PERIODO[k] || esc(k)}</td><td>${euro(v)}</td>
    <td>${s.tetti[k] == null ? "nessuno" : euro(s.tetti[k])}</td><td class="stato-${esc(s.stati[k]).replace(/[^a-z]/g, "")}">${esc(s.stati[k])}</td></tr>`).join("");
  const u = s.uso_oggi || {};
  const t = s.totale_demo;
  pannello("💶 Spesa e tetti", `
    <p>Piano <b>${esc(s.piano)}</b>. ${s.piano === "gratuito"
      ? "Spesa equivalente: quanto costerebbero le chiamate a pagamento. I tetti qui sono solo informativi e non fermano nulla; frenano solo i limiti del piano qui sotto (la coda si ferma e riprende al giro dopo)."
      : "Costo delle chiamate al modello (stessi numeri del Riepilogo). Un tetto superato ferma le chiamate."}</p>
    ${s.avviso_piano ? `<p class="attenzione avviso-piano">${esc(s.avviso_piano)}</p>` : ""}
    <table class="tabella"><tr><th>Periodo</th><th>${s.piano === "gratuito" ? "Spesa equivalente" : "Speso"}</th><th>Tetto</th><th>Stato</th></tr>${righe}</table>
    <p class="tenue">Oggi: ${u.chiamate ?? 0} chiamate · ${(u.token_ingresso ?? 0).toLocaleString("it-IT")} token in ingresso ·
      ${(u.token_uscita ?? 0).toLocaleString("it-IT")} in uscita.</p>
    ${t ? `<p class="tenue">Demo, totale registrato: ${t.chiamate} chiamate, ${euro(t.costo_eur)}${t.gare != null ? ` su ${t.gare} gare` : ""}.</p>` : ""}
    ${limitiGratuiti(s.limiti)}
    <p class="tenue">I tetti si cambiano in ⚙️ Impostazioni.</p>`);
}

// Compito 16: limiti del piano gratuito del modello scelto (richieste e token), con il 429 recente
function limitiGratuiti(l) {
  if (!l) return "";
  const barra = (k) => k.limite
    ? `<div class="limite"><span>${esc(k.nome)}: <b>${k.usato.toLocaleString("it-IT")}</b> / ${k.limite.toLocaleString("it-IT")}</span>
        <i class="barra ${k.stato === "raggiunto" ? "rossa" : k.stato === "oltre l'80%" ? "ambra" : ""}"><b style="width:${Math.min(100, Math.round(100 * k.quota))}%"></b></i></div>`
    : `<div class="limite"><span>${esc(k.nome)}: <b>${k.usato.toLocaleString("it-IT")}</b> <span class="tenue">(limite non verificato)</span></span></div>`;
  return `<h3>Limiti del piano gratuito · ${esc(l.modello)}</h3>
    ${l.non_disponibile ? `<p class="errore">Modello non disponibile col piano gratuito (limiti 0): sceglierne un altro in 🔑 Chiavi.</p>` : ""}
    ${l.google_429 ? `<p class="errore">Limite di Google raggiunto (risposta 429 nell'ultima ora): aspetta e riprova.</p>` : ""}
    ${l.contatori.map(barra).join("")}
    <p class="tenue piccolo">Limiti da prezzi_modelli.toml (${l.verificato ? `verificati il ${esc(l.verificato)}` : "non verificati"}).
      Contatori dalle chiamate registrate da questo programma.</p>`;
}

function pannelloImpostazioni(m) {
  const i = m.impostazioni, demo = m.demo;
  const profilo = m.servizi.find((s) => s.nome === "Profilo hardware");
  const numero = (nome, etichetta, valore) => `<label>${etichetta}<input name="${nome}" type="number" min="0" step="0.01"
    value="${valore ?? ""}" placeholder="nessuno" ${demo ? "disabled" : ""}></label>`;
  const p = pannello("⚙️ Impostazioni", `
    <form class="modulo">
      <fieldset><legend>Qualità grafica della vista 3D</legend>
        <label class="scelta"><input type="radio" name="qualita_grafica" value="alta" ${qualita === "alta" ? "checked" : ""}>
          Alta <span class="tenue">(luce, ombre morbide, effetti)</span></label>
        <label class="scelta"><input type="radio" name="qualita_grafica" value="bassa" ${qualita === "bassa" ? "checked" : ""}>
          Bassa <span class="tenue">(niente filtri, ombre ridotte: per la grafica integrata)</span></label>
      </fieldset>
      <fieldset><legend>Piano e tetti di spesa</legend>
        <label>Piano<select name="piano" ${demo ? "disabled" : ""}>
          ${["gratuito", "pagamento"].map((v) => `<option ${i.piano === v ? "selected" : ""}>${v}</option>`).join("")}</select></label>
        ${numero("tetto_giorno_eur", "Tetto giorno (€)", i.tetto_giorno_eur)}
        ${numero("tetto_settimana_eur", "Tetto settimana (€)", i.tetto_settimana_eur)}
        ${numero("tetto_mese_eur", "Tetto mese (€)", i.tetto_mese_eur)}
        ${numero("cambio_usd_eur", "Cambio USD → EUR", i.cambio_usd_eur)}
      </fieldset>
      ${ultimoGiro(m.esecuzione.giro)}
      <fieldset><legend>Modelli locali (LM Studio)</legend>
        <div class="riga-stato">${pallino(profilo?.colore || "grigio")}<b>Profilo hardware</b> · ${esc(profilo?.testo || "—")}</div>
        <label>Profilo hardware<select name="profilo_hardware" ${demo ? "disabled" : ""}>
          ${Object.entries(i.profili_hardware || {}).map(([k, d]) => `<option value="${esc(k)}" ${i.profilo_hardware === k ? "selected" : ""}>${esc(k)} — ${esc(d)}</option>`).join("")}</select></label>
        <label class="campo-modello">Modello locale<input name="modello_locale" value="${esc(i.modello_locale || "")}" placeholder="es. qwen/qwen3-4b-2507"
          spellcheck="false" ${demo ? "disabled" : ""}></label>
        <p class="tenue piccolo avviso-modelli"></p>
        <p class="tenue piccolo">Valgono da ora per i giri; il .env non si tocca.</p>
      </fieldset>
      <fieldset><legend>Scadenze dello studio</legend>
        <label>Avviso per DURC, polizze e iscrizioni (giorni prima)<input name="giorni_avviso_studio" type="number" min="1" max="365" step="1"
          value="${i.giorni_avviso_studio ?? 30}" ${demo ? "disabled" : ""}></label>
      </fieldset>
      ${demo ? `<p class="tenue">Nella demo si salva solo la qualità grafica, in questo browser.</p>` : ""}
      <button class="primario">Salva</button>
    </form>`);
  if (!demo) tendinaModelli(p, i.modello_locale || "");
  $("form", p).addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const f = ev.target;
    const nuova = f.qualita_grafica.value;
    try {
      if (demo) {
        localStorage.setItem(CHIAVE_QUALITA, nuova);
      } else {
        const corpo = { piano: f.piano.value, qualita_grafica: nuova, profilo_hardware: f.profilo_hardware.value,
          modello_locale: f.modello_locale.value.trim(), giorni_avviso_studio: Number(f.giorni_avviso_studio.value) };
        for (const n of ["tetto_giorno_eur", "tetto_settimana_eur", "tetto_mese_eur", "cambio_usd_eur"]) {
          corpo[n] = f[n].value === "" ? null : Number(f[n].value);
        }
        await api("/api/impostazioni", corpo);
      }
      if (nuova !== qualita) {
        avviso(`Qualità ${nuova}: ricarico la vista`);
        const u = new URL(location.href);
        u.searchParams.delete("qualita");
        setTimeout(() => location.replace(u), 600);
      } else {
        avviso("Impostazioni salvate");
      }
    } catch (e) {
      avviso(e.message, true);
    }
  });
}

function ultimoGiro(g) {        // nelle impostazioni: ultimo giro, ora, esito, manuale o automatico
  if (!g?.disponibile) return "";
  const u = g.ultimo;
  return `<div class="riga-stato">${pallino(!u ? "grigio" : u.esito === "ok" ? "verde" : "rosso")}<b>Ultimo giro</b> · ${u
    ? `${esc(u.giro)} ${u.modo === "manuale" ? "(avviato a mano)" : "(automatico)"}, ${new Date(u.inizio).toLocaleString("it-IT")}, ${esc(u.esito)}`
    : "nessuno registrato"}${g.in_corso ? " · <b>giro in corso</b>" : ""}</div>`;
}

function pannelloEsecuzione(m) {
  const e = m.esecuzione;
  const giri = Object.entries(e.giri);
  pannello("⏱️ Esecuzione automatica", `
    <div class="riga-stato">${pallino(e.spenta ? "grigio" : e.attivo ? "verde" : "rosso")}<b>Pianificatore</b> ·
      ${e.spenta ? "spento nella demo (nessun giro, nessuna ricerca)" : e.attivo
        ? (e.in_corso ? `al lavoro: ${esc(e.in_corso)}` : "acceso, in attesa") : "non attivo: avvialo con Avvia_gestionale.bat"}</div>
    ${e.prossimo ? `<p>Prossimo giro: <b>${esc(e.prossimo)}</b>${e.prossimo_alle ? ` alle ${new Date(e.prossimo_alle).toLocaleString("it-IT")}` : ""}</p>` : ""}
    ${e.avviso ? `<p class="attenzione">${esc(e.avviso)}</p>` : ""}
    ${e.giro?.in_corso ? `<p class="attenzione">Giro in corso${e.giro.passo ? `: ${esc(e.giro.passo.nome)}` : ""}.</p>` : ""}
    ${giri.length ? `<table class="tabella"><tr><th>Giro</th><th>Iniziato</th><th>Esito</th></tr>${giri.map(([k, g]) =>
      `<tr><td>${esc(k)}${g.modo === "manuale" ? " (a mano)" : ""}</td><td>${g.inizio ? new Date(g.inizio).toLocaleString("it-IT") : "—"}</td><td>${esc(g.esito)}${g.esito !== "ok" ? ` <span class="tenue">${esc(Object.entries(g.passi).filter(([n, v]) => n !== "lm_studio" && String(v) !== "0").map(([n]) => n).join(", "))}</span>` : ""}</td></tr>`).join("")}</table>` : ""}
    <h3>Servizi</h3>
    ${m.servizi.map((s) => `<div class="riga-stato">${pallino(s.colore)}<b>${esc(s.nome)}</b> · ${esc(s.testo)}</div>`).join("")}
    ${e.spenta ? "" : `<h3>Log dei giri</h3><div class="log-giri"><p class="tenue">Carico…</p></div>`}`);
  if (!e.spenta) mostraLog();
}

// Compito 16: log dei giri nel gioco (prima solo nei file di logs/)
async function mostraLog(file = null, soloErrori = false) {
  const box = $("#pannello .log-giri");
  if (!box) return;
  let d;
  try {
    d = await api(`/api/log${file ? `?file=${encodeURIComponent(file)}` : ""}`);
  } catch (err) {
    box.innerHTML = `<p class="tenue">Log non disponibile: ${esc(err.message)}</p>`;
    return;
  }
  if (!d.file.length) {
    box.innerHTML = `<p class="tenue">Nessun log: i giri non sono ancora partiti.</p>`;
    return;
  }
  const errori = new Set(d.errori);
  const righe = d.righe.map((r, i) => ({ r, i })).filter((x) => !soloErrori || errori.has(x.i));
  box.innerHTML = `<div class="riga-log">
      <select class="scelta-log">${d.file.map((f) => `<option ${f === d.nome ? "selected" : ""}>${esc(f)}</option>`).join("")}</select>
      <label class="scelta"><input type="checkbox" class="solo-errori" ${soloErrori ? "checked" : ""}> solo errori (${d.errori.length})</label>
    </div>
    <pre class="log">${righe.map((x) => `<span class="${errori.has(x.i) ? "errore" : ""}">${esc(x.r)}</span>`).join("\n")
      || (soloErrori ? "Nessun errore in questo log." : "")}</pre>
    <p class="tenue piccolo">Ultime ${d.righe.length} righe di ${esc(d.nome)}.</p>`;
  $(".scelta-log", box).addEventListener("change", (ev) => mostraLog(ev.target.value, $(".solo-errori", box).checked));
  $(".solo-errori", box).addEventListener("change", (ev) => mostraLog(d.nome, ev.target.checked));
  const pre = $("pre.log", box);
  pre.scrollTop = pre.scrollHeight;              // in fondo: le righe più recenti
}

function pannelloDemo(m) {
  pannello("ℹ️ Info demo", `<p>${esc(m.info_demo || "")}</p>
    <ul class="elenco-semplice"><li>Data fissa: <b>${dataIt(stato.oggi)}</b>.</li><li>Nessuna rete e nessuna chiamata al modello:
    dati di esempio nello schema «demo».</li><li>Le decisioni col timbro si registrano nella demo.</li></ul>`);
}

// ---------------------------------------------------------------- Raccoglitore (compito 14)
function bloccoRaccolta(r) {
  if (!r) return "";
  const portale = r.link ? ` · <a href="${esc(r.link)}" target="_blank" rel="noopener noreferrer">apri il portale ↗</a>` : "";
  return `<div class="raccolta ${r.stato}"><b>Raccoglitore: ${esc(r.nome)}</b> · ${esc(r.motivo)}${portale}
    ${r.file.length ? `<span class="dettagli">${r.disciplinare ? `Disciplinare: ${esc(r.disciplinare)} · ` : ""}${r.file.map(esc).join(", ")}</span>` : ""}</div>`;
}

async function apriRaccoglitore(a) {
  const p = pannello(`${a.nome}`, `<p class="tenue">${esc(a.funzione)}</p>
    <div class="riga-stato"><b>${esc(NOMI_STATO[a.stato] || a.stato)}</b> · ${esc(a.motivo)}</div>${dettaglioAgente(a)}
    <div class="corpo-raccoglitore">…</div>`);
  collegaPannelloAgente(p);
  const corpo = p.querySelector(".corpo-raccoglitore");
  let r;
  try { r = await api("/api/raccoglitore"); } catch (e) { corpo.textContent = `Non riesco a leggere i dati: ${e.message}`; return; }
  if (r.demo) { corpo.innerHTML = `<p class="tenue">Nella demo il Raccoglitore non scarica niente.</p>`; return; }
  const tot = r.copertura.reduce((s, x) => ({ gare: s.gare + x.gare, doc: s.doc + x.documenti }), { gare: 0, doc: 0 });
  corpo.innerHTML = `
    <p class="tenue">Solo pagine pubbliche: robots.txt rispettato, niente login, SPID o CAPTCHA.
      ${r.ultimo_giro ? `Ultimo giro ${esc(r.ultimo_giro.giro)} ${oraIt(r.ultimo_giro.inizio)}: ${r.ultimo_giro.ok ? "ok" : "errore"}.` : ""}</p>
    ${tot.gare ? `<h3>Copertura per piattaforma · ${tot.doc} su ${tot.gare} (${Math.round(100 * tot.doc / tot.gare)}%)</h3>
    <table class="tabella"><tr><th>Piattaforma</th><th>Gare</th><th>Con documenti</th><th>A mano</th><th>%</th></tr>
    ${r.copertura.map((x) => `<tr><td>${esc(x.piattaforma)}</td><td>${x.gare}</td><td>${x.documenti}</td><td>${x.a_mano}</td><td>${x.percentuale}%</td></tr>`).join("")}</table>`
      : `<p class="tenue">Nessuna raccolta ancora: parte con il giro del mattino o con «Avvia ora».</p>`}
    <div class="da-associare">${stato.demo ? `<h3>Da associare</h3><p class="tenue">Nella demo la cartella da associare è spenta.</p>` : "…"}</div>
    <h3>Gare bloccate e perché (${r.bloccate.length})</h3>
    ${r.bloccate.map((x) => `<div class="voce-raccolta"><b>${esc(x.id_fonte)}</b> · ${esc(x.piattaforma)}${bloccoRaccolta(x)}</div>`).join("") || "<p class='tenue'>Nessuna.</p>"}
    <h3>Documenti scaricati (${r.scaricate.length})</h3>
    ${r.scaricate.map((x) => `<div class="voce-raccolta"><b>${esc(x.id_fonte)}</b> · ${esc(x.piattaforma)}${bloccoRaccolta(x)}</div>`).join("") || "<p class='tenue'>Nessuno.</p>"}`;
  if (!stato.demo) caricaDaAssociare($(".da-associare", corpo));
}

// ---------------------------------------------------------------- agenti (clic dentro gli uffici)
function apriAgente({ agente }) {
  if (!agente) return;
  const a = stato.agenti.find((x) => x.chiave === agente);
  if (!a) return;
  if (a.chiave === "raccoglitore") {
    apriRaccoglitore(a);
    return inquadraAgente(a.chiave);
  }
  if (a.ufficio === "archivio_studio") {          // compito 17: i tre agenti aprono l'Archivio dello studio
    apriArchivioStudio({ agente: a, scheda: SCHEDA_DELL_AGENTE[a.chiave] });
    return inquadraAgente(a.chiave);
  }
  if (a.ufficio === "redazione") {               // compito 17: gli agenti della Redazione aprono le bozze
    apriRedazione(a);
    return inquadraAgente(a.chiave);
  }
  const p = pannello(`${a.nome}`, `<p class="tenue">${esc(a.funzione)}</p>
    <div class="riga-stato"><b>${esc(NOMI_STATO[a.stato] || a.stato)}</b> · ${esc(a.motivo)}</div>
    ${a.chiave === "ricercatore" ? bloccoCercaOra() : ""}
    ${a.attivo ? dettaglioAgente(a) : `<p class="tenue">Funzione in arrivo: non ancora attiva.</p>`}`);
  collegaPannelloAgente(p);
  if (a.chiave === "ricercatore") collegaCercaOra(p);
  inquadraAgente(a.chiave);
}

// compito 16, E5: «Cerca ora» con i giorni (la stessa ricerca della vista classica: TED e LM Studio, niente API a pagamento)
function bloccoCercaOra() {
  return `<div class="cerca-ora"><h3>Cerca gare ora</h3>
    ${stato.demo ? `<p class="tenue">Nella demo la ricerca è spenta.</p>` : `<div class="riga-pulsanti">
      <label>Giorni da controllare <input name="giorni" type="number" min="1" max="90" value="7"></label>
      <button type="button" class="primario avvia-ricerca">Cerca ora</button></div>
      <p class="tenue piccolo">TED, filtro del profilo e valutazione rapida con il modello locale: niente API a pagamento.</p>`}
    <pre class="avanzamento-ricerca" hidden></pre></div>`;
}

function collegaCercaOra(p) {
  const b = $(".avvia-ricerca", p), out = $(".avanzamento-ricerca", p);
  if (!b) return;
  const segui = async () => {
    let s;
    try { s = await api("/api/ricerca"); } catch { return; }
    if (!out.isConnected) return;
    if (s.in_corso || s.righe.length) {
      out.hidden = false;
      out.textContent = (s.in_corso ? "Ricerca in corso…\n" : s.riuscita ? "Ricerca conclusa: risultati aggiornati.\n"
        : "Ricerca non riuscita.\n") + s.righe.join("\n");
    }
    b.disabled = s.in_corso;
    if (s.in_corso) setTimeout(segui, 2000);
    else if (s.riuscita && b.dataset.avviata) { delete b.dataset.avviata; aggiornaTutto().catch(() => {}); }
  };
  b.addEventListener("click", async () => {
    const giorni = Number($("[name=giorni]", p).value);
    if (!Number.isInteger(giorni) || giorni < 1 || giorni > 90) return avviso("Giorni: un numero da 1 a 90", true);
    b.disabled = true;
    try {
      const r = await api("/api/ricerca", { giorni, conferma: true });
      avviso(r.messaggio);
      b.dataset.avviata = "1";
      segui();
    } catch (e) {
      b.disabled = false;
      avviso(e.message, true);
    }
  });
  segui();
}

// Compito 16: tutto il dettaglio dell'agente nel gioco (prima rimandava alla vista classica)
const NOMI_LUOGO = { bacheca: "📌 Bacheca", podio: "🏆 Podio", calendario: "📅 Calendario", archivio: "🗄️ Archivio" };

// compito 16: modelli installati in LM Studio (`lms ls`); se non risponde resta il testo libero con l'avviso
async function tendinaModelli(p, attuale) {
  const campo = $(".campo-modello input", p), nota = $(".avviso-modelli", p);
  let m;
  try {
    m = await api("/api/modelli_locali");
  } catch (e) {
    m = { disponibile: false, avviso: e.message };
  }
  if (!campo.isConnected) return;
  if (!m.disponibile) {
    nota.textContent = m.avviso || "LM Studio non risponde: scrivi il nome del modello a mano.";
    nota.classList.add("attenzione");
    return;
  }
  const nomi = attuale && !m.modelli.includes(attuale) ? [attuale, ...m.modelli] : m.modelli;
  const s = document.createElement("select");
  s.name = "modello_locale";
  s.innerHTML = (attuale ? "" : `<option value="">— scegli —</option>`) + nomi.map((n) => `<option value="${esc(n)}" ${n === attuale ? "selected" : ""}>
    ${esc(n)}${m.modelli.includes(n) ? "" : " (non installato)"}</option>`).join("");
  campo.replaceWith(s);
  nota.textContent = `${m.modelli.length} ${m.modelli.length === 1 ? "modello installato" : "modelli installati"} in LM Studio.`;
}

// ---------------------------------------------------------------- Archivio (compito 16, A1-A4): tutte le gare

function apriArchivio(opzioni = {}) {
  Object.assign(statoArchivio, { pagina: 0 }, opzioni);
  const s = statoArchivio;
  const p = pannello("🗄️ Archivio delle gare", `
    <div class="chip-filtri"></div>
    <input type="search" class="cerca-archivio" placeholder="Cerca nel titolo, nella stazione o nel numero dell'avviso"
      value="${esc(s.q)}" maxlength="100" spellcheck="false">
    <div class="filtri-archivio">
      <select data-k="giudizi" title="Giudizio del modello"><option value="">Giudizio: tutti</option></select>
      <select data-k="regioni" title="Regione"><option value="">Regione: tutte</option></select>
      <select data-k="entro" title="Scadenza"><option value="">Scadenza: qualsiasi</option>
        ${[7, 14, 30].map((n) => `<option value="${n}" ${s.entro === String(n) ? "selected" : ""}>entro ${n} giorni</option>`).join("")}</select>
      <label><input type="checkbox" data-k="sede" ${s.sede ? "checked" : ""}> nascondi sede fuori zona</label>
    </div>
    <div class="risultati-archivio"><p class="tenue">Carico…</p></div>`);
  p.classList.add("largo");
  let attesa = null;
  $(".cerca-archivio", p).addEventListener("input", (ev) => {
    clearTimeout(attesa);
    attesa = setTimeout(() => { s.q = ev.target.value; s.pagina = 0; caricaArchivio(p); }, 300);
  });
  for (const el of p.querySelectorAll(".filtri-archivio [data-k]")) {
    el.addEventListener("change", () => {
      s[el.dataset.k] = el.type === "checkbox" ? el.checked : el.value;
      s.pagina = 0;
      caricaArchivio(p);
    });
  }
  caricaArchivio(p, true);
}

async function caricaArchivio(p, prima = false) {
  const s = statoArchivio;
  const q = new URLSearchParams({ filtro: s.filtro, q: s.q, giudizi: s.giudizi, regioni: s.regioni, entro: s.entro,
    sede: s.sede ? "1" : "", pagina: String(s.pagina) });
  // il pannello è uno solo: se nel frattempo si è aperto altro (o un'altra ricerca), questa risposta non vale più
  const box = $(".risultati-archivio", p);
  if (!box) return;
  const mia = (box.dataset.n = String(Number(box.dataset.n || 0) + 1));
  let a;
  try {
    a = await api(`/api/gare?${q}`);
  } catch (e) {
    if (box.isConnected) box.innerHTML = `<p class="errore">${esc(e.message)}</p>`;
    return;
  }
  if (!box.isConnected || box.dataset.n !== mia) return;
  if (prima) {
    const g = $("[data-k=giudizi]", p), r = $("[data-k=regioni]", p);
    g.insertAdjacentHTML("beforeend", a.giudizi.map((x) => `<option ${s.giudizi === x ? "selected" : ""}>${esc(x)}</option>`).join(""));
    r.insertAdjacentHTML("beforeend", a.regioni.map((x) => `<option ${s.regioni === x ? "selected" : ""}>${esc(x)}</option>`).join(""));
  }
  $(".chip-filtri", p).innerHTML = Object.entries(a.filtri).map(([k, nome]) => `<button type="button" class="chip-filtro
    ${k === a.filtro ? "scelto" : ""}" data-f="${esc(k)}">${esc(nome)} <small>${a.conta[k]}</small></button>`).join("");
  for (const b of p.querySelectorAll(".chip-filtro")) {
    b.addEventListener("click", () => { s.filtro = b.dataset.f; s.pagina = 0; caricaArchivio(p); });
  }
  s.pagina = a.pagina;
  const pagine = Math.max(1, Math.ceil(a.totale / a.per_pagina));
  $(".risultati-archivio", p).innerHTML = `<p class="tenue">${a.totale} ${a.totale === 1 ? "gara" : "gare"}${pagine > 1
    ? ` · pagina ${a.pagina + 1} di ${pagine}` : ""}</p>
    ${a.righe.map((c) => voceArchivio(c)).join("") || `<p class="tenue">Nessuna gara con questi filtri.</p>`}
    ${pagine > 1 ? `<div class="pagine"><button type="button" data-p="-1" ${a.pagina ? "" : "disabled"}>‹ Precedenti</button>
      <button type="button" data-p="1" ${a.pagina + 1 < pagine ? "" : "disabled"}>Successive ›</button></div>` : ""}`;
  for (const v of p.querySelectorAll(".risultati-archivio .voce")) v.addEventListener("click", () => apriFascicolo(v.dataset.id));
  for (const b of p.querySelectorAll("[data-p]")) {
    b.addEventListener("click", () => { s.pagina += Number(b.dataset.p); caricaArchivio(p); });
  }
}

function voceArchivio(c) {
  const grigia = c.categoria === "fuori_filtro" || c.categoria === "scadute";
  const stato = c.esito ? `<span class="chip" style="--c:${COLORI_ESITO[c.esito]}">${esc(c.esito_nome)}</span>`
    : c.cartello ? `<span class="chip grigio">${esc(c.cartello)}</span>`
      : c.categoria === "fuori_filtro" ? `<span class="chip grigio">fuori filtro</span>`
        : c.categoria === "scadute" ? `<span class="chip grigio">scaduta</span>` : "";
  return `<button type="button" class="voce ${grigia ? "grigia" : ""}" data-id="${esc(c.id_procedura)}">
    <span class="titolo">${esc(c.id_fonte)} · ${esc(c.titolo)}</span>${stato}
    <span class="dettagli">${esc(c.stazione)} · ${esc(c.regione)} · ${esc(c.importo)} ·
      ${c.scadenza ? `scade il ${dataIt(c.scadenza)}${c.giorni != null ? ` (${c.giorni} gg)` : ""}` : "scadenza da verificare"} ·
      modello: ${esc(c.giudizio)}${c.decisione_etichetta ? ` · <b>${esc(c.decisione_etichetta)}</b>` : ""}
      ${c.motivo ? `<br>scartata: ${esc(c.motivo)}` : ""}${c.raccolta ? `<br>documenti: ${esc(c.raccolta.nome)}${c.raccolta.motivo ? ` — ${esc(c.raccolta.motivo)}` : ""}` : ""}</span></button>`;
}

function dettaglioAgente(a) {
  const d = a.dettaglio || {};
  const sp = d.spesa;
  return `<div class="dettaglio-agente">
    <h3>Ultimo lavoro</h3>
    <p>${esc(d.ultimo_lavoro || "—")}<br><span class="tenue">${d.quando ? esc(oraIt(d.quando)) : "—"}${d.esito ? ` · esito: ${esc(d.esito)}` : ""}</span></p>
    <h3>Ultimi errori</h3>
    ${d.errori?.length ? `<ul class="elenco-semplice errori">${d.errori.map((e) => `<li>${esc(e)}</li>`).join("")}</ul>
      <p class="tenue">Il log completo dei giri è in <a href="#" data-apri="esecuzione">⏱️ Esecuzione</a>.</p>`
      : `<p class="tenue">Nessun errore registrato.</p>`}
    ${d.modello ? `<h3>Modello</h3>${d.ridotta ? `<p class="attenzione">${esc(d.modello)} · qualità ridotta (modello di ripiego): da rifare</p>`
      : `<p>${esc(d.modello)}</p>`}` : ""}
    ${sp ? `<h3>Spesa API</h3><p>${sp.chiamate} chiamate · ${euro(sp.costo_eur)} in tutto · ${euro(sp.mese_eur)} questo mese<br>
      <span class="tenue">costo equivalente a pagamento (0 € reali col piano gratuito)</span></p>` : ""}
    ${a.luogo ? `<button type="button" class="primario" data-vai-luogo="${esc(a.luogo)}" data-filtro="${esc(a.filtro || "")}">Vai a
      ${esc(NOMI_LUOGO[a.luogo] || a.luogo)}${a.filtro ? ` · ${esc(NOMI_FILTRO[a.filtro] || a.filtro)}` : ""}</button>` : ""}
  </div>`;
}

function collegaPannelloAgente(p) {
  p.querySelector("[data-vai-luogo]")?.addEventListener("click", (ev) => {
    const { vaiLuogo, filtro } = ev.currentTarget.dataset;
    if (vaiLuogo === "archivio") return apriLuogo("archivio", () => apriArchivio({ filtro: filtro || "tutte" }));
    document.querySelector(`[data-vai=${vaiLuogo}]`)?.click();
  });
  p.querySelector("[data-apri=esecuzione]")?.addEventListener("click", (ev) => {
    ev.preventDefault();
    apriPannello("esecuzione");
  });
}

// ---------------------------------------------------------------- elenchi dei tabelloni
function voceGara(c, grigia = false) {
  const destra = c.esito ? `<span class="chip" style="--c:${COLORI_ESITO[c.esito]}">${esc(c.esito_nome)}${c.lotto ? ` · lotto ${esc(c.lotto)}` : ""}</span>`
    : c.cartello ? `<span class="chip cartello">${esc(c.cartello)}</span>` : "";
  return `<button type="button" class="voce ${grigia ? "grigia" : ""}" data-id="${esc(c.id_procedura)}">
    <span class="titolo">${esc(c.titolo)}</span>${destra}
    <span class="dettagli">${esc(c.id_fonte)} · ${esc(c.importo)} · ${c.giorni == null ? "scadenza da verificare"
      : c.giorni < 0 ? `scaduta da ${-c.giorni} gg` : `scade tra ${c.giorni} gg`}${c.decisione_etichetta ? ` · <b>${esc(c.decisione_etichetta)}</b>` : ""}</span>
    ${c.triage ? `<span class="dettagli">Valutazione: ${esc(c.triage)}</span>` : ""}
    ${c.raccolta ? `<span class="dettagli">Raccoglitore: ${esc(c.raccolta.motivo)}</span>` : ""}
    ${c.motivo ? `<span class="dettagli">Scartata dal filtro: ${esc(c.motivo)}</span>` : ""}</button>`;
}

function apriElenco(tipo) {
  const d = datiPodio;
  const [titolo, html] = {
    fila: ["🏁 In classifica", d.fila.length ? d.fila.map((c, i) => voceGara({ ...c, titolo: `${i + 4}° · ${c.titolo}` })).join("")
      : `<p class="tenue">Nessuna altra gara oltre il podio.</p>`],
    da_leggere: ["📄 Da leggere", `<p class="tenue">Gare senza l'esito dei requisiti: restano fuori classifica finché la
      scheda non è fatta.</p>${d.da_leggere.map((c) => voceGara(c)).join("") || "<p class='tenue'>Nessuna.</p>"}`],
    fuori: ["⛔ Fuori gara", `<h3>Scadute (${d.scadute.length})</h3>${d.scadute.map((c) => voceGara(c, true)).join("")
      || "<p class='tenue'>Nessuna.</p>"}<h3>Scartate dal filtro (${d.fuori_filtro.length})</h3>${d.fuori_filtro.map((c) => voceGara(c, true)).join("")
      || "<p class='tenue'>Nessuna.</p>"}`],
  }[tipo];
  const p = pannello(titolo, html);
  for (const v of p.querySelectorAll(".voce")) v.addEventListener("click", () => apriFascicolo(v.dataset.id));
}

// ---------------------------------------------------------------- Bacheca, Calendario, Cantiere (Fase 3)

function apriBacheca() {
  const b = datiLuoghi?.bacheca;
  if (!b) return;
  const r = b.ricerca, d = b.decisioni, sp = b.spesa;
  const p = pannello("📌 Bacheca", `${AVVISO_CV(stato?.curriculum_esempio)}${(b.proroghe || []).map((x) =>
    `<p class="errore proroga">📅 <b>${esc(x.testo)}</b> · ${esc(x.id_fonte)} – ${esc(x.titolo)}</p>`).join("")}${avvisiChecklist(b.checklist)}${avvisiStudio(b.studio, b.studio_da_inserire)}
    <div class="cartellini">
      <button type="button" class="cartellino giallo" data-k="ricerca"><b>Ultima ricerca</b>
        <span>${r ? `${r.nuovi ?? "—"} nuovi · ${r.trovati ?? "—"} trovati` : "nessuna ricerca"}</span></button>
      <button type="button" class="cartellino azzurro" data-k="gare"><b>Gare</b>
        <span>${b.gare.passano} su ${b.gare.totale} passano il filtro</span></button>
      <button type="button" class="cartellino rosa" data-k="decisioni"><b>Decisioni</b>
        <span>${d.da_decidere} da decidere</span></button>
      <button type="button" class="cartellino verde" data-k="servizi"><b>Servizi</b>
        <span>${b.servizi.map((s) => pallino(s.colore)).join("")}</span></button>
      <button type="button" class="cartellino lilla" data-k="spesa"><b>Spesa</b>
        <span>${sp ? `mese ${euro(sp.periodi.mese)}` : "—"}</span></button>
    </div>
    <div class="dettaglio-cartellino"></div>`);
  const dettagli = {
    ricerca: () => (r ? `<h3>Ultima ricerca</h3><table class="tabella">
      <tr><td>Iniziata</td><td>${r.iniziata ? oraIt(r.iniziata) : "—"}</td></tr>
      <tr><td>Finita</td><td>${r.finita ? oraIt(r.finita) : "in corso"}</td></tr>
      <tr><td>Bandi trovati</td><td>${r.trovati ?? "—"}</td></tr><tr><td>Nuovi</td><td>${r.nuovi ?? "—"}</td></tr>
      <tr><td>Rettifiche</td><td>${r.rettifiche ?? "—"}</td></tr></table>${r.errore ? `<p class="errore">${esc(r.errore)}</p>` : ""}`
      : `<p class="tenue">Nessuna ricerca registrata.</p>`),
    gare: () => `<h3>Gare</h3><table class="tabella"><tr><td>In archivio</td><td>${b.gare.totale}</td></tr>
      <tr><td>Passano il filtro</td><td>${b.gare.passano}</td></tr><tr><td>Pertinenti</td><td>${b.gare.pertinenti}</td></tr>
      <tr><td>Non pertinenti</td><td>${b.gare.non_pertinenti}</td></tr><tr><td>Da valutare</td><td>${b.gare.da_valutare}</td></tr>
      <tr><td>Scadono entro 7 giorni</td><td>${b.gare.scadono_7_giorni}</td></tr></table>`,
    decisioni: () => `<h3>Decisioni</h3><p>${Object.entries(d.conta).map(([k, n]) => `${esc(d.nomi[k] || k)}: <b>${n}</b>`).join(" · ")}
      · da decidere: <b>${d.da_decidere}</b></p>${d.ultime.map((x) => `<button type="button" class="voce" data-id="${esc(x.id_procedura)}">
      <span class="titolo">${esc(x.etichetta)} · ${esc(x.id_fonte)}</span><span class="dettagli">${esc(x.chi || "")} · ${oraIt(x.quando)}</span></button>`).join("")}`,
    servizi: () => `<h3>Servizi</h3>${b.servizi.map((s) => `<div class="riga-stato">${pallino(s.colore)}<b>${esc(s.nome)}</b> · ${esc(s.testo)}</div>`).join("")}`,
    spesa: () => (sp ? `<h3>Spesa · piano ${esc(sp.piano)}</h3><table class="tabella"><tr><th>Periodo</th><th>Speso</th><th>Tetto</th><th>Stato</th></tr>
      ${Object.entries(sp.periodi).map(([k, v]) => `<tr><td>${NOMI_PERIODO[k] || esc(k)}</td><td>${euro(v)}</td>
      <td>${sp.tetti[k] == null ? "nessuno" : euro(sp.tetti[k])}</td><td>${esc(sp.stati[k])}</td></tr>`).join("")}</table>`
      : `<p class="tenue">Spesa non disponibile.</p>`),
  };
  const mostra = (k) => {
    for (const c of p.querySelectorAll(".cartellino")) c.classList.toggle("scelto", c.dataset.k === k);
    const el = $(".dettaglio-cartellino", p);
    el.innerHTML = dettagli[k]();
    for (const v of el.querySelectorAll(".voce")) v.addEventListener("click", () => apriFascicolo(v.dataset.id));
  };
  for (const c of p.querySelectorAll(".cartellino")) c.addEventListener("click", () => mostra(c.dataset.k));
  mostra("ricerca");
  collegaAvvisiChecklist(p);
}

const GIORNI_SETT = ["L", "M", "M", "G", "V", "S", "D"];
const MESI_IT = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre", "Ottobre",
  "Novembre", "Dicembre"];
const ORDINE_URGENZA = ["rossa", "ambra", "normale", "passata"];


function apriCalendario(giorno = null) {
  const c = datiLuoghi?.calendario;
  if (!c) return;
  const oggi = c.oggi;
  if (!meseCalendario) meseCalendario = oggi.slice(0, 7);
  const [anno, mese] = meseCalendario.split("-").map(Number);
  const per = {};
  for (const s of c.scadenze) (per[s.data] ??= []).push(s);
  const primo = (new Date(anno, mese - 1, 1).getDay() + 6) % 7, giorni = new Date(anno, mese, 0).getDate();
  let celle = GIORNI_SETT.map((g) => `<i class="intest">${g}</i>`).join("") + "<i></i>".repeat(primo);
  for (let n = 1; n <= giorni; n++) {
    const k = `${meseCalendario}-${String(n).padStart(2, "0")}`, l = per[k];
    const u = l ? l.map((s) => s.urgenza).sort((a, b) => ORDINE_URGENZA.indexOf(a) - ORDINE_URGENZA.indexOf(b))[0] : "";
    celle += `<button type="button" class="giorno ${u} ${k === oggi ? "oggi" : ""} ${k === giorno ? "scelto" : ""}" data-g="${k}"
      ${l ? "" : "disabled"}>${n}${l ? `<small>${l.length}</small>` : ""}</button>`;
  }
  const scelte = giorno ? per[giorno] || [] : c.scadenze.filter((s) => s.giorni >= 0);
  const avvisiProroghe = (c.proroghe || []).map((x) => `<p class="errore proroga">📅 <b>${esc(x.testo)}</b> · ${esc(x.id_fonte)} – ${esc(x.titolo)}
    ${x.id_procedura ? `<button type="button" class="primario piccolo" data-id="${esc(x.id_procedura)}">Apri</button>` : ""}</p>`).join("")
    + avvisiChecklist(c.checklist) + avvisiStudio((c.studio || []).filter((s) => s.urgenza !== "normale"), []);
  const scelta = `<div class="vista-calendario"><button type="button" data-v="mese" class="${vistaCalendario === "mese" ? "scelto" : ""}">Mese</button>
    <button type="button" data-v="elenco" class="${vistaCalendario === "elenco" ? "scelto" : ""}">Elenco</button>
    ${vistaCalendario === "elenco" ? `<label><input type="checkbox" class="passate" ${anchePassate ? "checked" : ""}> anche passate</label>` : ""}</div>`;
  if (vistaCalendario === "elenco") {
    const righe = c.scadenze.filter((s) => anchePassate || s.giorni >= 0);
    const p = pannello("📅 Calendario delle scadenze", `${avvisiProroghe}${scelta}
      <table class="tabella elenco-scadenze"><tr><th>Data</th><th>Ora</th><th>Giorni</th><th>Tipo</th><th>Gara</th><th>Decisione</th><th>Fonte</th></tr>
      ${righe.map((s) => `<tr class="${esc(s.urgenza)}" data-id="${esc(s.id_procedura)}" title="${esc(s.titolo)}">
        <td><i class="q ${esc(s.urgenza)}"></i>${dataIt(s.data)}</td><td>${esc(s.ora || "—")}</td><td>${s.giorni}</td><td>${esc(s.tipo_nome)}</td>
        <td>${esc(s.id_fonte)}</td><td>${esc(s.decisione_nome)}</td><td>${esc(s.origine)}</td></tr>`).join("")}</table>
      ${righe.length ? `<p class="tenue piccolo">Clic su una riga per il fascicolo.</p>` : `<p class="tenue">Nessuna scadenza${anchePassate ? "" : " futura"}.</p>`}`);
    p.classList.add("largo");
    collegaCalendario(p, giorno);
    for (const r of p.querySelectorAll("tr[data-id]")) r.addEventListener("click", () => apriFascicolo(r.dataset.id));
    return;
  }
  const p = pannello("📅 Calendario delle scadenze", `${avvisiProroghe}${scelta}
    <div class="mese-nav"><button type="button" data-m="-1">‹</button><b>${MESI_IT[mese - 1]} ${anno}</b><button type="button" data-m="1">›</button></div>
    <div class="griglia-mese">${celle}</div>
    <p class="tenue legenda-mese"><i class="q rossa"></i>sotto i 3 giorni <i class="q ambra"></i>sotto i 7 <i class="q normale"></i>più avanti
      <i class="q passata"></i>passata</p>
    <h3>${giorno ? `Scadenze del ${dataIt(giorno)}` : "Prossime scadenze"}</h3>
    ${scelte.map((s) => `<div class="voce-scadenza ${s.urgenza}"><b>${dataIt(s.data)}${s.ora ? ` ore ${esc(s.ora)}` : ""} · ${esc(s.tipo_nome)}</b>
      <span class="dettagli">${esc(s.id_fonte)} · ${esc(s.titolo)} · ${esc(s.decisione_nome)}${s.giorni >= 0 ? ` · tra ${s.giorni} gg` : ""}</span>
      <button type="button" class="primario piccolo" data-id="${esc(s.id_procedura)}">Apri fascicolo</button></div>`).join("")
      || "<p class='tenue'>Nessuna scadenza.</p>"}`);
  collegaCalendario(p, giorno);
  for (const b of p.querySelectorAll(".giorno:not([disabled])")) b.addEventListener("click", () => apriCalendario(b.dataset.g));
  for (const b of p.querySelectorAll("[data-m]")) b.addEventListener("click", () => {
    const d = new Date(anno, mese - 1 + Number(b.dataset.m), 1);
    meseCalendario = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    apriCalendario();
  });
  for (const b of p.querySelectorAll(".voce-scadenza [data-id]")) b.addEventListener("click", () => apriFascicolo(b.dataset.id));
}

function collegaCalendario(p, giorno) {
  for (const b of p.querySelectorAll("[data-v]")) b.addEventListener("click", () => { vistaCalendario = b.dataset.v; apriCalendario(giorno); });
  p.querySelector(".passate")?.addEventListener("change", (ev) => { anchePassate = ev.target.checked; apriCalendario(giorno); });
  for (const b of p.querySelectorAll(".proroga [data-id]")) b.addEventListener("click", () => apriFascicolo(b.dataset.id));
  collegaAvvisiChecklist(p);
}

function apriCantiere() {
  const lotti = datiLuoghi?.cantiere.lotti || [];
  const p = pannello("🏗️ Cantiere", lotti.length ? `<p class="tenue">Un lotto per ogni gara in Partecipo.</p>${lotti.map((l) => `
    <button type="button" class="voce" data-id="${esc(l.id_procedura)}"><span class="titolo">${esc(l.id_fonte)} · ${esc(l.titolo)}</span>
    <span class="chip fase-${esc(l.fase)}">${esc(l.fase_nome)}</span>
    <span class="dettagli">${esc(l.stazione)} · importo ${esc(l.importo)} · lavori ${esc(l.lavori || "n.d.")} ·
      ${l.scadenza ? `scadenza ${dataIt(l.scadenza)}` : "scadenza da verificare"}</span></button>`).join("")}`
    : `<p>Nessun cantiere aperto: nessuna gara in Partecipo.</p><p class="tenue">Timbra «Partecipo» su una gara del Podio per aprire un lotto.</p>`);
  for (const v of p.querySelectorAll(".voce")) v.addEventListener("click", () => apriFascicolo(v.dataset.id));
}

// ---------------------------------------------------------------- flusso degli eventi (in basso a destra)


function mostraEventi(eventi) {
  const el = $("#eventi");
  const chiave = (e) => `${e.tipo}|${e.id_procedura}|${e.quando}`;
  const primi = eventi.slice(0, 5);
  el.innerHTML = primi.map((e) => `<button type="button" class="evento ${esc(e.tipo)} ${eventiVisti && !eventiVisti.has(chiave(e)) ? "nuovo" : ""}"
    data-id="${esc(e.id_procedura || "")}"><span class="icona">${ICONE_EVENTO[e.tipo] || "•"}</span><span>${esc(e.testo)}</span>
    <small>${oraIt(e.quando)}</small></button>`).join("");
  eventiVisti = new Set(eventi.map(chiave));
  // gli eventi di una gara aprono il fascicolo, quelli dei giri il pannello dell'esecuzione
  for (const b of el.querySelectorAll(".evento")) {
    b.addEventListener("click", () => (b.dataset.id ? apriFascicolo(b.dataset.id) : apriPannello("esecuzione")));
  }
}

// ---------------------------------------------------------------- fascicolo e timbro
const NOMI_TIMBRO = { partecipo: "Partecipo", scarto: "Scarto", da_approfondire: "Da approfondire" };
let fascicolo = null, schedaAperta = "gara";

async function apriFascicolo(id, scheda = "gara") {
  try {
    fascicolo = await api(`/api/fascicolo?id=${encodeURIComponent(id)}`);
  } catch (e) {
    return avviso(e.message, true);
  }
  schedaAperta = scheda;
  const f = $("#fascicolo");
  $("#pannello").hidden = true;
  $("h2", f).textContent = `📁 ${fascicolo.id_fonte}`;
  $(".sotto-titolo", f).innerHTML = `<b title="${esc(fascicolo.titolo)}">${esc(fascicolo.titolo)}</b><span class="tenue">${esc(fascicolo.stazione)}</span>`;
  const schede = [["gara", "Gara"], ["scheda", "Scheda"], ["requisiti", "Requisiti"], ["checklist", "Checklist"], ["sintesi", "Sintesi"], ["versioni", "Versioni"], ["zip", "Fascicolo"]];
  $(".schede-fascicolo", f).innerHTML = schede.map(([k, n]) => `<button type="button" data-k="${k}">${n}</button>`).join("");
  for (const b of f.querySelectorAll(".schede-fascicolo button")) {
    b.addEventListener("click", () => { schedaAperta = b.dataset.k; disegnaFascicolo(); });
  }
  disegnaFascicolo();
  disegnaTimbri();
  mostraTimbro(fascicolo.decisione, false);
  f.hidden = false;
  f.classList.remove("entra");
  void f.offsetWidth;
  f.classList.add("entra");
}

function disegnaFascicolo() {
  const f = fascicolo, el = $("#fascicolo");
  for (const b of el.querySelectorAll(".schede-fascicolo button")) b.classList.toggle("attiva", b.dataset.k === schedaAperta);
  const corpo = $(".corpo", el);
  const voce = (n, v) => (v ? `<dt>${n}</dt><dd>${v}</dd>` : "");
  if (schedaAperta === "gara") {
    corpo.innerHTML = `<dl class="dati">
      ${voce("Scadenza", esc(f.scadenza))}${voce("Regione", esc(f.regione))}
      ${voce("Valutazione", f.modello ? esc(f.modello) : "")}${voce("Scarto del filtro", f.scarto_filtro ? esc(f.scarto_filtro) : "")}
      ${voce("Fascia dello studio", esc(f.fascia))}</dl>
      ${f.avvisi_filtro.length ? `<ul class="attenzione">${f.avvisi_filtro.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : ""}
      <table class="tabella"><tr><th>Lotto</th><th>Importo</th><th>Nella fascia</th></tr>
      ${f.lotti.map((l) => `<tr><td>${l.numero}</td><td>${esc(l.importo)}</td><td>${l.in_fascia ? "sì" : "no"}</td></tr>`).join("")}</table>
      <p>${f.url_avviso ? `<a href="${esc(f.url_avviso)}" target="_blank" rel="noopener noreferrer">Avviso su TED ↗</a>` : ""}
      ${f.url_documenti.map((u, i) => ` · <a href="${esc(u)}" target="_blank" rel="noopener noreferrer">Documenti ${i + 1} ↗</a>`).join("")}</p>
      ${bloccoRaccolta(f.raccolta)}
      ${f.azioni?.riprova_raccolta ? `<div class="azione" data-azione="riprova_raccolta"><button type="button">🔁 Riprova la raccolta</button></div>` : ""}
      <div class="documenti-gara">${stato.demo ? `<h3>Documenti della gara</h3><p class="tenue">Nella demo il caricamento è spento.</p>` : "…"}</div>`;
    if (!stato.demo) caricaDocumenti($(".documenti-gara", corpo), f);
  } else if (schedaAperta === "scheda") {
    const s = f.scheda;
    corpo.innerHTML = !s ? `<p class="cartello-grande">Scheda da fare</p><p class="tenue">Il disciplinare non è ancora stato letto.</p>`
      : `${s.ridotta ? `<p class="attenzione">Scheda in qualità ridotta: verificare sul disciplinare.</p>` : ""}
        ${s.evidenza.length ? `<ul class="attenzione">${s.evidenza.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : ""}
        <ul class="elenco-semplice">${s.righe.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
        ${s.altri.length ? `<h3>Da verificare</h3><ul class="elenco-semplice">${s.altri.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : ""}
        <p class="tenue piccolo">${esc(s.info)}</p>
        ${f.azioni?.rifai_scheda ? `<div class="azione" data-azione="rifai_scheda"><button type="button">🔁 Rifai la scheda</button></div>` : ""}`;
  } else if (schedaAperta === "requisiti") {
    const r = f.requisiti;
    corpo.innerHTML = !r ? `<p class="cartello-grande">Scheda da fare</p><p class="tenue">Senza scheda non c'è l'esito dei requisiti.</p>`
      : r.errore ? `<p class="attenzione">${esc(r.errore)}</p>`
        : AVVISO_CV(f.curriculum_esempio) + r.lotti.map((l) => `<div class="lotto"><h3>${l.lotto ? `Lotto ${esc(l.lotto)}` : "Gara"}
          <span class="chip chip-esito" title="${esc(l.testo)}" style="--c:${COLORI_ESITO[l.esito]}">${esc(l.testo)}</span></h3>
          ${l.condizioni.length ? `<ul class="attenzione">${l.condizioni.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
          <ul class="requisiti">${l.requisiti.map((q) => `<li class="req-${esc(q.stato)}"><b>${esc(q.requisito)}</b> — ${esc(q.dettaglio)}
            ${q.mandante ? `<br><span class="tenue">Serve a un mandante: ${esc(q.mandante)}</span>` : ""}${q.note?.length
              ? `<br><span class="tenue">${esc([].concat(q.note).join(" · "))}</span>` : ""}</li>`).join("")}</ul></div>`).join("");
  } else if (schedaAperta === "checklist") {
    return disegnaChecklist(corpo, f);
  } else if (schedaAperta === "zip") {
    return disegnaZip(corpo, f);
  } else if (schedaAperta === "sintesi") {
    const si = f.sintesi;
    corpo.innerHTML = !si ? `<p class="cartello-grande">Scheda da fare</p><p class="tenue">Senza gli esiti dei requisiti non c'è la sintesi.</p>`
      : `${AVVISO_CV(f.curriculum_esempio)}${si.avviso ? `<p class="attenzione">${esc(si.avviso)}</p>` : ""}
        <p class="sintesi">${esc(si.testo)}</p>
        <p class="tenue piccolo">${esc(si.nota || "Esiti e conclusione calcolati dal programma.")}</p>
        ${f.azioni?.sintesi ? `<div class="azione" data-azione="sintesi"><button type="button">✨ ${si.con_gemini ? "Rifai le frasi con Gemini" : "Chiedi le frasi a Gemini"}</button></div>` : ""}`;
  } else {
    corpo.innerHTML = `<h3>Versioni dell'avviso</h3><ul class="elenco-semplice">${f.versioni.map((v) =>
      `<li>${esc(v.testo)} <span class="tenue">· ${esc(v.etichetta)}</span></li>`).join("") || "<li>—</li>"}</ul>
      <h3>Decisioni</h3><ul class="elenco-semplice">${f.storico.map((d) =>
        `<li><b>${esc(d.etichetta)}</b> · ${esc(d.chi)}${d.quando ? ` · ${new Date(d.quando).toLocaleString("it-IT")}` : ""}
        ${d.nota ? `<br><span class="tenue">${esc(d.nota)}</span>` : ""}</li>`).join("") || "<li>Nessuna decisione.</li>"}</ul>
      ${f.sintesi_precedenti?.length ? `<h3>Sintesi precedenti (testo libero, prima della sintesi ibrida)</h3>
        <ul class="elenco-semplice">${f.sintesi_precedenti.map((x) => `<li><span class="tenue">${x.quando
          ? new Date(x.quando).toLocaleString("it-IT") : "—"} · ${esc(x.modello)} · ${esc(x.stato)}</span><br>${esc(x.testo)}</li>`).join("")}</ul>` : ""}`;
  }
  const azione = $(".azione", corpo);
  if (azione) $("button", azione).addEventListener("click", () => preparaAzione(azione, f));
}

// ---------------------------------------------------------------- compito 16, blocco 3: azioni con conferma
const AZIONI = {
  sintesi: { url: "/api/sintesi", fatto: "Fatto." },
  rifai_scheda: { url: "/api/coda/rifai",
    testo: "Rimette in coda la scheda con gli stessi documenti. <b>Solo accoda</b>: la scheda si rifà al prossimo giro o con ▶️ Avvia ora (una richiesta alle API)." },
  riprova_raccolta: { url: "/api/raccoglitore/riprova",
    testo: "Ritenta il Raccoglitore su questa gara, con le stesse regole: solo pagine pubbliche, robots.txt rispettato, niente login. Gira in background." },
};

async function preparaAzione(box, f) {
  const tipo = box.dataset.azione, a = AZIONI[tipo];
  let testo = a.testo;
  box.innerHTML = `<p class="tenue">…</p>`;
  if (tipo === "sintesi") {
    let c;
    try { c = await api(`${a.url}?id=${encodeURIComponent(f.id_procedura)}`); } catch (e) { c = { possibile: false, motivo: e.message }; }
    if (!box.isConnected) return;
    if (!c.possibile) { box.innerHTML = `<p class="attenzione">${esc(c.motivo)}</p>`; return; }
    testo = `Una richiesta a <b>${esc(c.modello)}</b> con ${esc(c.cosa_parte)}. Costo equivalente fino a ${euro(c.preventivo_eur)}
      ${c.piano === "gratuito" ? "(piano gratuito: nessun addebito)" : ""}${c.limite ? ` · richieste oggi ${c.limite.usate} su ${c.limite.massimo}` : ""}.
      ${c.tetti !== "ok" ? `<br><span class="attenzione">${esc(c.messaggio_tetti)}</span>` : ""}
      <br>Gemini scrive solo le frasi con i segnaposti; se non rispetta le regole la sua parte si scarta.`;
  }
  box.innerHTML = `<div class="conferma-azione"><p>${testo}</p><div class="riga-pulsanti">
    <button type="button" class="primario si">Conferma</button><button type="button" class="no">Annulla</button></div></div>`;
  $(".no", box).addEventListener("click", () => disegnaFascicolo());
  $(".si", box).addEventListener("click", async (ev) => {
    ev.target.disabled = true;
    try {
      const r = await api(a.url, { id_procedura: f.id_procedura, conferma: true });
      avviso(r.messaggio, r.stato === "errore");
      if (tipo === "sintesi") {
        await apriFascicolo(f.id_procedura);
        schedaAperta = "sintesi";
        disegnaFascicolo();
      } else {
        box.innerHTML = `<p class="tenue">${esc(r.messaggio)}</p>`;
      }
    } catch (e) {
      ev.target.disabled = false;
      avviso(e.message, true);
    }
  });
}

function disegnaTimbri() {
  const el = $("#fascicolo .timbri");
  const f = fascicolo;
  el.innerHTML = `<div class="scelte">${Object.entries(f.decisioni_possibili).map(([k, n]) =>
    `<button type="button" class="tampone t-${k}" data-k="${k}">${esc(n)}</button>`).join("")}</div>
    <div class="dettagli-timbro" hidden>
      <label class="motivo" hidden>Motivo dello scarto<select name="motivo"><option value="">— scegli —</option>
        ${Object.entries(f.motivi_scarto).map(([k, n]) => `<option value="${k}">${esc(n)}</option>`).join("")}</select></label>
      <label>Nota <input name="nota" maxlength="500" placeholder="facoltativa"></label>
      <button type="button" class="primario timbra">Metti il timbro</button>
    </div>`;
  let scelta = null;
  for (const b of el.querySelectorAll(".tampone")) {
    b.addEventListener("click", () => {
      scelta = b.dataset.k;
      for (const x of el.querySelectorAll(".tampone")) x.classList.toggle("scelto", x === b);
      $(".dettagli-timbro", el).hidden = false;
      $(".motivo", el).hidden = scelta !== "scarto";
    });
  }
  $(".timbra", el).addEventListener("click", async () => {
    const corpo = { id_procedura: f.id_procedura, decisione: scelta, nota: $("[name=nota]", el).value,
      motivo_scarto: scelta === "scarto" ? $("[name=motivo]", el).value || null : null };
    try {
      const r = await api("/api/decisione", corpo);
      mostraTimbro({ decisione: scelta, etichetta: r.etichetta, chi: r.chi, quando: new Date().toISOString() }, true);
      avviso(r.messaggio);
      $(".dettagli-timbro", el).hidden = true;
      aggiornaTutto().catch(() => {});
    } catch (e) {
      avviso(e.message, true);
    }
  });
}

function mostraTimbro(d, anima) {
  const posto = $("#fascicolo .spazio-timbro");
  posto.innerHTML = "";
  if (!d) return;
  const t = document.createElement("div");
  t.className = `timbro t-${d.decisione}${anima ? " anima" : ""}`;
  const motivo = d.etichetta && d.etichetta !== NOMI_TIMBRO[d.decisione] ? d.etichetta.replace(/^[^:(]*[:(]\s*/, "").replace(/\)$/, "") : "";
  const sotto = [motivo, d.chi, d.quando ? new Date(d.quando).toLocaleDateString("it-IT") : ""].filter(Boolean).join(" · ");
  t.innerHTML = `${esc(NOMI_TIMBRO[d.decisione] || d.decisione)}${sotto ? `<small>${esc(sotto)}</small>` : ""}`;
  posto.appendChild(t);
  if (anima) {
    const f = $("#fascicolo");
    f.classList.remove("colpo");
    void f.offsetWidth;
    f.classList.add("colpo");
  }
}


// ---------------------------------------------------------------- compito 16, blocco 4: documenti a mano (D2)
async function caricaDocumenti(box, f, dati = null) {
  const n = String((Number(box.dataset.n) || 0) + 1);
  box.dataset.n = n;
  let d = dati;
  if (!d) {
    try { d = await api(`/api/documenti?id=${encodeURIComponent(f.id_procedura)}`); } catch (e) { d = { errore: e.message }; }
  }
  if (!box.isConnected || box.dataset.n !== n) return;
  if (d.errore) { box.innerHTML = `<p class="attenzione">${esc(d.errore)}</p>`; return; }
  box.innerHTML = `<h3>Documenti della gara</h3>
    <label class="zona-rilascio"><input type="file" accept=".pdf,.zip,.docx,.xlsx,.p7m,application/pdf,application/zip" multiple hidden>
      <b>Trascina qui PDF, ZIP, DOCX, XLSX o P7M</b> oppure clicca per sceglierli<br>
      <span class="tenue piccolo">Al massimo ${d.limite_file_mb} MB a file e ${d.limite_gara_mb} MB a gara (ora ${d.occupati_mb} MB).
        Si accettano solo file veri, riconosciuti dal contenuto. Word ed Excel con macro si rifiutano; DOCX e XLSX si conservano
        (modelli da compilare) ma non vanno in scheda.</span></label>
    ${d.file.length ? `<ul class="elenco-documenti">${d.file.map((x) => `<li><label>${(x.tipo || "pdf") === "pdf" ? `<input type="radio" name="disciplinare"
        value="${esc(x.nome)}" ${x.nome === d.proposto ? "checked" : ""}>` : `<span class="chip-tipo">${esc(x.tipo.toUpperCase())}</span>`} ${esc(x.nome)}</label>
        <span class="tenue piccolo">${Math.max(1, Math.round(x.byte / 1024))} KB · ${esc(x.origine)}</span>${x.firma
          ? ` <span class="chip-firma" title="La firma digitale non è stata verificata dal programma">${esc(x.firma)}</span>` : ""}</li>`).join("")}</ul>
      <p class="tenue piccolo">Il pallino indica il disciplinare: ${d.proposto ? `riconosciuto (${esc(d.perche)})` : `da scegliere (${esc(d.perche)})`}.</p>
      <label class="riservato"><input type="checkbox" name="riservato"> Documenti riservati (presi dietro un login, con condizioni d'uso)</label>
      <p class="tenue piccolo nota-riservato">Se la spunti: i documenti si salvano, ma <b>nessuna scheda automatica</b>. Non vanno alle API
        e il modello locale non fa la scheda del disciplinare: la gara resta da leggere a mano.</p>
      <div class="riga-pulsanti"><button type="button" class="primario fine-documenti">Riconosci e metti in coda</button></div>`
    : `<p class="tenue">Nessun documento nella cartella della gara.</p>`}`;
  const zona = $(".zona-rilascio", box), input = $("input[type=file]", zona);
  const invia = async (lista) => {
    let ultimo = null;
    for (const file of lista) {
      zona.classList.add("in-corso");
      try {
        ultimo = await inviaFile(`/api/documenti?id=${encodeURIComponent(f.id_procedura)}&nome=${encodeURIComponent(file.name)}`, file);
        avviso(ultimo.messaggio);
      } catch (e) {
        avviso(`${file.name}: ${e.message}`, true);
      }
    }
    zona.classList.remove("in-corso");
    caricaDocumenti(box, f, ultimo);
  };
  input.addEventListener("change", () => invia([...input.files]));
  zona.addEventListener("dragover", (ev) => { ev.preventDefault(); zona.classList.add("sopra"); });
  zona.addEventListener("dragleave", () => zona.classList.remove("sopra"));
  zona.addEventListener("drop", (ev) => { ev.preventDefault(); zona.classList.remove("sopra"); invia([...ev.dataTransfer.files]); });
  $(".fine-documenti", box)?.addEventListener("click", async (ev) => {
    const scelto = $("input[name=disciplinare]:checked", box)?.value ?? null;
    ev.target.disabled = true;
    try {
      const r = await api("/api/documenti/fine", { id_procedura: f.id_procedura, disciplinare: scelto,
        riservato: $("input[name=riservato]", box).checked, conferma: true });
      avviso(r.messaggio, r.stato !== "scaricati");
      await apriFascicolo(f.id_procedura);
    } catch (e) {
      ev.target.disabled = false;
      avviso(e.message, true);
    }
  });
}

// ---------------------------------------------------------------- compito 16, blocco 4: cartella da associare (D3)
async function caricaDaAssociare(box) {
  let d;
  try { d = await api("/api/da_associare"); } catch (e) { if (box.isConnected) box.innerHTML = `<p class="attenzione">${esc(e.message)}</p>`; return; }
  if (!box.isConnected) return;
  const opzioni = (scelta) => `<option value="">— scegli la gara —</option>` + d.gare.map((g) =>
    `<option value="${esc(g.id_procedura)}" ${g.id_procedura === scelta ? "selected" : ""}>${esc(g.id_fonte)} · ${esc(g.titolo)}</option>`).join("");
  box.innerHTML = `<h3>Da associare (${d.file.length})</h3>
    <p class="tenue piccolo">Metti PDF o ZIP nella cartella <code>${esc(d.cartella)}</code> del progetto: qui si propone la gara
      (numero dell'avviso, CIG, parole del titolo), ma si associa solo con il tuo clic. Il file associato va in <code>associati/</code>.</p>
    ${d.file.length ? `<ul class="elenco-associare">${d.file.map((x, i) => `<li data-i="${i}"><b>${esc(x.nome)}</b>
      <span class="tenue piccolo">${Math.max(1, Math.round(x.byte / 1024))} KB${x.proposta ? ` · proposta ${esc(x.proposta.perche)}` : x.tipo ? " · nessuna proposta: scegli tu" : ""}</span>
      ${x.avviso ? `<p class="attenzione">${esc(x.avviso)}</p>` : `<div class="riga-pulsanti"><select>${opzioni(x.proposta?.id_procedura)}</select>
        <button type="button" class="primario associa">Associa</button></div>`}</li>`).join("")}</ul>`
    : `<p class="tenue">La cartella è vuota.</p>`}`;
  for (const li of box.querySelectorAll(".elenco-associare li")) {
    $(".associa", li)?.addEventListener("click", async (ev) => {
      const x = d.file[Number(li.dataset.i)], id = $("select", li).value;
      if (!id) return avviso("Scegli la gara a cui associare il file", true);
      ev.target.disabled = true;
      try {
        const r = await api("/api/da_associare", { nome: x.nome, id_procedura: id, conferma: true });
        avviso(r.messaggio, r.stato !== "scaricati");
        caricaDaAssociare(box);
      } catch (e) {
        ev.target.disabled = false;
        avviso(e.message, true);
      }
    });
  }
}

// ---------------------------------------------------------------- compito 16, blocco 5: 🏢 Studio (G1 ricerca, G2 curriculum)
async function pannelloStudio(_m, scheda = "ricerca", dati = null) {
  let d = dati;
  if (!d) {
    try { d = await api("/api/profilo"); } catch (e) { return avviso(e.message, true); }
  }
  const ro = d.sola_lettura, dis = ro ? "disabled" : "";
  const stato = d.origine === "demo" ? `<p class="tenue">Nella demo il profilo dello studio si vede ma non si modifica.</p>`
    : d.errore ? `<p class="attenzione">${esc(d.errore)}</p>`
    : d.stato ? `<p class="attenzione avviso-cv">${esc(d.stato[0].toUpperCase() + d.stato.slice(1))}: ${d.curriculum_avviso === "incompleto"
      ? "gli esiti dei requisiti non sono affidabili finché non lo completi" : "finché manca, i requisiti usano il curriculum di esempio"}.</p>`
    : `<p class="ok">Profilo completo: ricerca e requisiti usano i dati dello studio.</p>`;
  const p = pannello("🏢 Studio", `${stato}
    <p class="tenue piccolo">Si salva in <code>profilo_studio.toml</code> su questo computer e non va mai alle API esterne.
      A ogni salvataggio il file precedente si copia in <code>.cruscotto/profili/</code>.</p>
    <div class="schede-studio"><button type="button" data-s="ricerca">Ricerca</button><button type="button" data-s="curriculum">Curriculum</button></div>
    <div class="corpo-studio"></div>${(d.avvisi || []).length ? `<div class="avvisi-studio">${d.avvisi.map((a) => `<p class="attenzione piccolo">${esc(a)}</p>`).join("")}</div>` : ""}`);
  p.classList.add("largo");
  for (const b of p.querySelectorAll(".schede-studio button")) {
    b.classList.toggle("attiva", b.dataset.s === scheda);
    b.addEventListener("click", () => pannelloStudio(null, b.dataset.s, d));
  }
  const corpo = $(".corpo-studio", p);
  const salva = async (parte, dati) => {
    try {
      const r = await api("/api/profilo", { parte, dati });
      avviso(r.messaggio);
      pannelloStudio(null, parte, r);
    } catch (e) {
      avviso(e.message, true);
      const box = $(".errori-studio", corpo);
      if (box) box.innerHTML = `<ul>${e.message.replace(/^Non salvato: /, "").split("; ").map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
    }
  };
  if (scheda === "ricerca") studioRicerca(corpo, d, dis, salva);
  else studioCurriculum(corpo, d, dis, salva);
}

function studioRicerca(corpo, d, dis, salva) {
  const r = d.ricerca;
  corpo.innerHTML = `<form class="modulo">
    ${d.origine === "nessuno" ? `<p class="tenue piccolo">Valori di partenza presi dall'esempio (CPV, regioni, importi): controllali prima di salvare.</p>` : ""}
    <label>Nome dello studio<input name="nome" maxlength="120" value="${esc(r.nome)}" ${dis}></label>
    <label>Prefissi CPV (da 3 a 8 cifre, separati da virgole)<input name="cpv" value="${esc(r.cpv.join(", "))}" ${dis}></label>
    <fieldset><legend>Regioni in cui lavora lo studio (nessuna = tutta Italia)</legend><div class="griglia-regioni">
      ${d.regioni.map((x) => `<label class="scelta"><input type="checkbox" name="regioni" value="${esc(x)}" ${r.regioni.includes(x) ? "checked" : ""} ${dis}> ${esc(x)}</label>`).join("")}
    </div></fieldset>
    <div class="riga-campi">
      <label>Importo minimo della gara (€)<input name="importo_min" type="number" min="0" step="1" value="${r.importo_min ?? 0}" ${dis}></label>
      <label>Importo massimo (€, vuoto = nessuno)<input name="importo_max" type="number" min="0" step="1" value="${r.importo_max ?? ""}" ${dis}></label>
      <label>Scarta se scade entro (giorni)<input name="giorni_minimi_scadenza" type="number" min="0" max="90" step="1" value="${r.giorni_minimi_scadenza ?? 0}" ${dis}></label>
    </div>
    <div class="errori-studio"></div>
    <button class="primario" ${dis}>Salva il profilo di ricerca</button></form>`;
  $("form", corpo).addEventListener("submit", (ev) => {
    ev.preventDefault();
    const f = ev.target, num = (n) => (f[n].value === "" ? null : Number(f[n].value));
    salva("ricerca", { nome: f.nome.value, cpv: f.cpv.value.split(/[\s,;]+/).filter(Boolean),
      regioni: [...f.querySelectorAll("input[name=regioni]:checked")].map((x) => x.value),
      importo_min: num("importo_min") ?? 0, importo_max: num("importo_max"), giorni_minimi_scadenza: num("giorni_minimi_scadenza") ?? 0 });
  });
}

function studioCurriculum(corpo, d, dis, salva) {
  const cv = structuredClone(d.curriculum);
  const NUMERI = [["ingegneri", "Ingegneri"], ["architetti", "Architetti"], ["geologi", "Geologi"], ["geometri", "Geometri"],
    ["giovani_professionisti", "Giovani professionisti"]];
  const opzioni = (scelto) => `<option value="">—</option>` + d.codici_opera.map((c) => `<option ${c === scelto ? "selected" : ""}>${esc(c)}</option>`).join("");
  const leggiDom = () => {            // dal modulo all'oggetto, prima di aggiungere o togliere righe
    cv.fatturato = [...corpo.querySelectorAll(".riga-fatturato")].map((r) => ({
      anno: r.querySelector("[name=anno]").value === "" ? null : Number(r.querySelector("[name=anno]").value),
      importo: r.querySelector("[name=importo]").value === "" ? null : Number(r.querySelector("[name=importo]").value) }));
    for (const [k] of NUMERI) cv.organico[k] = Number(corpo.querySelector(`[name=org_${k}]`).value || 0);
    cv.organico.giovani_per_professione = Object.fromEntries(NUMERI.slice(0, 4)
      .map(([k]) => [k, Number(corpo.querySelector(`[name=giov_${k}]`).value || 0)]).filter(([, n]) => n > 0));
    cv.organico.abilitazioni = corpo.querySelector("[name=abilitazioni]").value.split("\n").map((x) => x.trim()).filter(Boolean);
    cv.organico.albi = corpo.querySelector("[name=albi]").value.split("\n").map((x) => x.trim()).filter(Boolean);
    const prima = cv.servizi;
    cv.servizi = [...corpo.querySelectorAll(".servizio")].map((s, i) => {
      const v = (n) => s.querySelector(`[name=${n}]`).value;
      return { id_opera: v("id_opera"), descrizione: v("descrizione"), committente: v("committente"),
        anno: v("anno") === "" ? null : Number(v("anno")), data_fine: v("data_fine") || null,
        importo_lavori: v("importo_lavori") === "" ? null : Number(v("importo_lavori")),
        prestazioni: v("prestazioni").split(",").map((x) => x.trim()).filter(Boolean),
        quota: v("quota") === "" ? 1 : Number(v("quota")) / 100, ...(prima[i]?.fonte ? { fonte: prima[i].fonte } : {}) };
    });
  };
  const disegna = () => {
    corpo.innerHTML = `<form class="modulo curriculum">
      ${d.origine !== "file" && d.origine !== "demo" ? `<p class="attenzione piccolo">Prima salva il profilo di ricerca (scheda «Ricerca»): il curriculum si aggiunge allo stesso file.</p>` : ""}
      <fieldset><legend>Fatturato per anno (servizi di ingegneria e architettura, €)</legend>
        ${cv.fatturato.map((x) => `<div class="riga-campi riga-fatturato">
          <label>Anno<input name="anno" type="number" min="1990" step="1" value="${x.anno ?? ""}" ${dis}></label>
          <label>Importo (€)<input name="importo" type="number" min="0" step="1" value="${x.importo ?? ""}" ${dis}></label>
          <button type="button" class="togli" title="Togli l'anno" ${dis}>✕</button></div>`).join("") || `<p class="tenue piccolo">Nessun anno.</p>`}
        <button type="button" class="aggiungi-anno" ${dis}>＋ Aggiungi un anno</button></fieldset>
      <fieldset><legend>Organico</legend><div class="riga-campi">
        ${NUMERI.map(([k, t]) => `<label>${t}<input name="org_${k}" type="number" min="0" max="999" step="1" value="${cv.organico[k] ?? 0}" ${dis}></label>`).join("")}</div>
        <p class="tenue piccolo">Giovani professionisti (abilitati da meno di 5 anni) per professione: la somma deve essere uguale ai giovani professionisti. Serve ai requisiti per professione (es. il geologo).</p>
        <div class="riga-campi">${NUMERI.slice(0, 4).map(([k, t]) => `<label>di cui ${t.toLowerCase()}<input name="giov_${k}" type="number" min="0" max="999" step="1" value="${(cv.organico.giovani_per_professione || {})[k] ?? 0}" ${dis}></label>`).join("")}</div>
        <label>Abilitazioni (una per riga)<textarea name="abilitazioni" rows="3" ${dis}>${esc(cv.organico.abilitazioni.join("\n"))}</textarea></label>
        <label>Albi (uno per riga)<textarea name="albi" rows="2" ${dis}>${esc(cv.organico.albi.join("\n"))}</textarea></label></fieldset>
      <fieldset><legend>Servizi svolti (${cv.servizi.length})</legend>
        <p class="tenue piccolo">Prestazioni separate da virgole: PFTE, esecutivo, DL, CSP, CSE, collaudo, verifica. Quota: la parte dello studio se svolto in raggruppamento.</p>
        ${cv.servizi.map((s, i) => `<div class="servizio"><div class="riga-campi">
          <b class="numero-servizio">${i + 1}</b>
          <label>ID opera<select name="id_opera" ${dis}>${opzioni(s.id_opera)}</select></label>
          <label>Anno di fine<input name="anno" type="number" min="1990" step="1" value="${s.anno ?? ""}" ${dis}></label>
          <label>Data di fine (facolt.)<input name="data_fine" type="date" value="${esc(s.data_fine || "")}" ${dis}></label>
          <label>Importo lavori (€)<input name="importo_lavori" type="number" min="1" step="1" value="${s.importo_lavori ?? ""}" ${dis}></label>
          <label>Quota (%)<input name="quota" type="number" min="1" max="100" step="1" value="${Math.round((s.quota ?? 1) * 100)}" ${dis}></label>
          <button type="button" class="togli" title="Togli il servizio" ${dis}>✕</button></div>
          <label>Descrizione<input name="descrizione" maxlength="300" value="${esc(s.descrizione)}" ${dis}></label>
          <div class="riga-campi"><label>Committente<input name="committente" maxlength="200" value="${esc(s.committente)}" ${dis}></label>
          <label>Prestazioni<input name="prestazioni" value="${esc(s.prestazioni.join(", "))}" ${dis}></label></div></div>`).join("")
          || `<p class="tenue piccolo">Nessun servizio: senza servizi i requisiti usano il curriculum di esempio.</p>`}
        <button type="button" class="aggiungi-servizio" ${dis}>＋ Aggiungi un servizio</button></fieldset>
      <div class="errori-studio"></div>
      <button class="primario" ${dis}>Salva il curriculum</button></form>`;
    $(".aggiungi-anno", corpo).addEventListener("click", () => {
      leggiDom();
      const anni = cv.fatturato.map((x) => x.anno).filter(Boolean);
      cv.fatturato.push({ anno: anni.length ? Math.max(...anni) + 1 : new Date().getFullYear() - 1, importo: null });
      disegna();
    });
    $(".aggiungi-servizio", corpo).addEventListener("click", () => {
      leggiDom();
      cv.servizi.push({ id_opera: "", descrizione: "", committente: "", anno: null, data_fine: null, importo_lavori: null, prestazioni: [], quota: 1 });
      disegna();
      corpo.querySelector(".servizio:last-of-type")?.scrollIntoView({ block: "center" });
    });
    corpo.querySelectorAll(".riga-fatturato .togli").forEach((b, i) => b.addEventListener("click", () => { leggiDom(); cv.fatturato.splice(i, 1); disegna(); }));
    corpo.querySelectorAll(".servizio .togli").forEach((b, i) => b.addEventListener("click", () => { leggiDom(); cv.servizi.splice(i, 1); disegna(); }));
    $("form", corpo).addEventListener("submit", (ev) => { ev.preventDefault(); leggiDom(); salva("curriculum", cv); });
  };
  disegna();
}

// ---------------------------------------------------------------- compito 17, blocco 3: scadenze dello studio
function avvisiStudio(lista, daInserire) {
  if (!lista?.length && !daInserire?.length) return "";
  const quando = (x) => x.giorni < 0 ? `scaduta da ${-x.giorni} gg` : x.giorni === 0 ? "oggi" : `tra ${x.giorni} gg`;
  return `<div class="avvisi-checklist avvisi-studio">${lista?.length ? `<p class="attenzione">🗂️ <b>Documenti dello studio: ${lista.length} ${lista.length === 1 ? "scadenza" : "scadenze"} da rinnovare</b></p>
    <ul>${lista.map((x) => `<li class="${esc(x.urgenza)}"><i class="q ${esc(x.urgenza)}"></i><b>${esc(x.tipo_nome)}</b> · ${esc(x.descrizione)}
      <span class="tenue">· ${dataIt(x.data)} (${quando(x)})${x.origine === "a mano" ? " · inserita a mano" : ""}</span></li>`).join("")}</ul>` : ""}
    ${(daInserire || []).map((x) => `<p class="attenzione piccolo">🗂️ ${esc(x.documento)}: documento scansionato, inserisci la scadenza a mano.</p>`).join("")}</div>`;
}

// ---------------------------------------------------------------- compito 17, blocco 1: checklist della Domanda
function avvisiChecklist(lista) {
  if (!lista?.length) return "";
  return `<div class="avvisi-checklist"><p class="attenzione">☑️ <b>Checklist: ${lista.length} ${lista.length === 1 ? "voce da fare" : "voci da fare"} in scadenza</b></p>
    <ul>${lista.map((x) => `<li class="${esc(x.urgenza)}"><i class="q ${esc(x.urgenza)}"></i><b>${esc(x.id_fonte)}</b> · ${esc(x.testo)}
      <span class="tenue">· entro il ${dataIt(x.scadenza)} (${x.giorni === 0 ? "oggi" : `tra ${x.giorni} gg`})</span>
      <button type="button" class="primario piccolo" data-checklist="${esc(x.id_procedura)}">Apri</button></li>`).join("")}</ul></div>`;
}

function collegaAvvisiChecklist(p) {
  for (const b of p.querySelectorAll("[data-checklist]")) b.addEventListener("click", () => apriFascicolo(b.dataset.checklist, "checklist"));
}

// ---------------------------------------------------------------- compito 17, blocco 2: fascicolo completo e ZIP
function disegnaZip(corpo, f) {
  const z = f.contenuto_zip || { documenti: [], prodotti: [] };
  const kb = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1).replace(".", ",")} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
  const r = f.checklist?.riassunto;
  const riga = (nome, c, desc) => `<li class="${c ? "" : "manca"}"><b>${esc(nome)}</b> <span class="tenue piccolo">${desc}</span></li>`;
  corpo.innerHTML = `<p>Lo ZIP raccoglie tutto il fascicolo della gara, in cartelle numerate, con un <b>indice in PDF</b> che riporta
      dimensione e impronta SHA-256 di ogni file. Si costruisce al momento: non resta niente sul disco.</p>
    ${z.demo ? `<p class="attenzione">Modalità demo: nello ZIP c'è anche LEGGIMI.txt, che dice che i dati sono di demo.</p>` : ""}
    <ul class="contenuto-zip">
      ${riga("00_Indice.pdf", true, "cosa c'è nello ZIP")}
      ${riga(`01_Documenti_di_gara/ (${z.documenti.length})`, z.documenti.length, z.documenti.length
        ? esc(z.documenti.slice(0, 4).map((d) => d.nome).join(", ")) + (z.documenti.length > 4 ? ` e altri ${z.documenti.length - 4}` : "")
          + ` · ${kb(z.documenti.reduce((a, d) => a + d.byte, 0))}`
        : z.demo ? "nessuna copia per questa gara della demo" : "cartella vuota: carica i documenti dalla scheda Gara")}
      ${riga("02_Scheda.pdf", f.scheda, f.scheda ? "campo per campo, con pagina e frase del disciplinare" : "scheda non ancora fatta")}
      ${riga("03_Requisiti.pdf", f.requisiti, f.requisiti ? "esiti; contiene dati dello studio: resta sul PC" : "servono la scheda")}
      ${riga("04_Decisioni.pdf", f.storico.length, f.storico.length ? `${f.storico.length} ${f.storico.length === 1 ? "timbro" : "timbri"}` : "nessun timbro")}
      ${riga("05_Checklist.pdf", r?.totale, r?.totale ? `${r.fatte} fatte su ${r.totale}` : "nessuna voce")}
      ${riga(`06_Prodotti/ (${z.prodotti.length})`, z.prodotti.length, z.prodotti.length ? esc(z.prodotti.map((d) => d.nome).join(", "))
        : "nessuna bozza ancora: si preparano qui sotto")}
    </ul>
    <h3>Bozze della Domanda</h3><div class="bozze-gara">${bloccoBozze(f.redazione)}</div>
    <div class="riga-pulsanti"><button type="button" class="primario scarica-zip">⬇️ Scarica ZIP</button></div>`;
  collegaBozze($(".bozze-gara", corpo), f.redazione, () => apriFascicolo(f.id_procedura, "zip"));
  $(".scarica-zip", corpo).addEventListener("click", async (ev) => {
    ev.target.disabled = true;
    try {
      const risposta = await fetch(`/api/fascicolo/zip?id=${encodeURIComponent(f.id_procedura)}`, {
        cache: "no-store", credentials: "same-origin", headers: { "X-Gestionale-Token": TOKEN } });
      if (!risposta.ok) throw new Error((await risposta.json().catch(() => ({}))).errore || `Errore ${risposta.status}`);
      const url = URL.createObjectURL(await risposta.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = z.nome || `Fascicolo_${f.id_fonte}.zip`;
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      avviso(`Scaricato ${a.download}`);
    } catch (e) {
      avviso(e.message, true);
    } finally {
      ev.target.disabled = false;
    }
  });
}

function disegnaChecklist(corpo, f) {
  const c = f.checklist;
  if (!c) { corpo.innerHTML = `<p class="tenue">Checklist non disponibile.</p>`; return; }
  const r = c.riassunto;
  const quando = (v) => !v.scadenza ? (v.avviso_data ? `<span class="attenzione piccolo">${esc(v.avviso_data)}</span>` : "")
    : `entro il ${dataIt(v.scadenza)}${v.ora ? ` ore ${esc(v.ora)}` : ""}${v.fatto ? "" : v.giorni < 0 ? " · passata" : v.giorni === 0 ? " · oggi" : ` · tra ${v.giorni} gg`}`;
  corpo.innerHTML = `<p><b>${r.fatte} su ${r.totale} fatte</b>${r.urgenti ? ` · <span class="attenzione">${r.urgenti} in scadenza entro ${c.giorni_avviso} giorni</span>` : ""}</p>
    ${c.con_scheda ? "" : `<p class="tenue piccolo">Senza la scheda del disciplinare c'è solo la scadenza dell'offerta: i documenti richiesti, i chiarimenti e il sopralluogo arrivano con la scheda.</p>`}
    ${c.partecipo ? "" : `<p class="tenue piccolo">Gli avvisi in Bacheca e nel Calendario partono quando la gara è in Partecipo.</p>`}
    <ul class="checklist">${c.voci.map((v, i) => v.tipo === "precedente" ? "" : `<li class="${v.fatto ? "fatta" : esc(v.urgenza || "")}" data-i="${i}">
      <label class="spunta"><input type="checkbox" ${v.fatto ? "checked" : ""}> <span>${esc(v.testo)}</span></label>
      <span class="tenue piccolo quando"><i class="q ${esc(v.urgenza || "")}"></i>${quando(v)}
        · <span title="${esc(v.citazione)}">${esc(v.origine)}</span>${v.fatto && v.chi ? ` · spuntata da ${esc(v.chi)}` : ""}</span>
      <div class="riga-nota"><input class="nota" maxlength="500" placeholder="Nota (facoltativa)" value="${esc(v.nota)}">
        ${v.tipo === "mano" ? `<button type="button" class="togli" title="Togli la voce aggiunta a mano">✕</button>` : ""}</div></li>`).join("")}</ul>
    ${r.precedenti ? `<h3>Dalla scheda precedente (${r.precedenti})</h3>
    <p class="tenue piccolo">La scheda è stata rifatta e queste voci, spuntate o con una nota, non si ritrovano uguali. Ricollegale alla voce nuova che corrisponde, oppure archiviale.</p>
    <ul class="checklist precedenti">${c.voci.map((v, i) => v.tipo !== "precedente" ? "" : `<li class="${v.fatto ? "fatta" : ""}" data-i="${i}">
      <label class="spunta"><input type="checkbox" disabled ${v.fatto ? "checked" : ""}> <span>${esc(v.testo)}</span></label>
      <span class="tenue piccolo">${v.fatto ? "spuntata" : "non spuntata"}${v.chi ? ` da ${esc(v.chi)}` : ""}${v.nota ? ` · nota: ${esc(v.nota)}` : ""}</span>
      <div class="riga-nota"><select class="verso"><option value="">— ricollega a… —</option>${c.voci.filter((x) => x.tipo !== "precedente")
        .map((x) => `<option value="${esc(x.chiave)}">${esc(x.testo)}</option>`).join("")}</select>
        <button type="button" class="ricollega">Ricollega</button><button type="button" class="archivia">Archivia</button></div></li>`).join("")}</ul>` : ""}
    <form class="aggiungi-voce"><input name="testo" maxlength="300" placeholder="Aggiungi una voce (es. ritirare la polizza)" required>
      <input name="scadenza" type="date" title="Scadenza (facoltativa)"><button class="primario">Aggiungi</button></form>
    <p class="tenue piccolo">Le voci vengono dal disciplinare (pagina e frase al passaggio del mouse) e le date dallo Scadenziario. Le spunte non si cancellano: ogni modifica resta nello storico.</p>`;
  const invia = async (corpoRichiesta) => {
    try {
      f.checklist = await api("/api/checklist", { id_procedura: f.id_procedura, ...corpoRichiesta });
    } catch (e) {
      avviso(e.message, true);
    }
    if (fascicolo === f && schedaAperta === "checklist") disegnaChecklist(corpo, f);
  };
  for (const li of corpo.querySelectorAll(".checklist.precedenti li")) {
    const v = c.voci[Number(li.dataset.i)];
    $(".ricollega", li).addEventListener("click", () => {
      const verso = $(".verso", li).value;
      if (!verso) return avviso("Scegli la voce nuova a cui ricollegarla", true);
      invia({ azione: "ricollega", chiave: v.chiave, verso });
    });
    $(".archivia", li).addEventListener("click", () => invia({ azione: "archivia", chiave: v.chiave }));
  }
  for (const li of corpo.querySelectorAll(".checklist:not(.precedenti) li")) {
    const v = c.voci[Number(li.dataset.i)];
    $("input[type=checkbox]", li).addEventListener("change", (ev) => invia({ azione: "spunta", chiave: v.chiave, fatto: ev.target.checked, nota: $(".nota", li).value }));
    $(".nota", li).addEventListener("change", (ev) => invia({ azione: "spunta", chiave: v.chiave, fatto: v.fatto, nota: ev.target.value }));
    $(".togli", li)?.addEventListener("click", () => invia({ azione: "togli", chiave: v.chiave }));
  }
  $(".aggiungi-voce", corpo).addEventListener("submit", (ev) => {
    ev.preventDefault();
    invia({ azione: "aggiungi", testo: ev.target.testo.value, scadenza: ev.target.scadenza.value || null });
  });
}

// ---------------------------------------------------------------- compito 17, blocco 3: Archivio dello studio
// Documenti, ricerca, campi proposti dal modello locale, profilo, scadenze. Tutto resta su questo computer.
const SCHEDA_DELL_AGENTE = { bibliotecario: "documenti", estrattore: "campi", custode: "scadenze" };
const SCHEDE_ARCHIVIO = [["documenti", "Documenti"], ["cerca", "Cerca"], ["campi", "Campi"], ["profilo", "Profilo"],
  ["scadenze", "Scadenze"]];
const NOMI_STATO_DOC = { indicizzato: "testo letto", scansione: "scansione: dati a mano", solo_file: "solo file" };
const CATEGORIE_CON_CAMPI = ["visura", "cv", "albi", "certificati", "bilanci", "polizze", "durc"];
const statoArchivioStudio = { scheda: "documenti", agente: null, documento: null, q: "", categoria: "visura" };

async function apriArchivioStudio(opzioni = {}) {
  Object.assign(statoArchivioStudio, opzioni);
  const s = statoArchivioStudio;
  let d;
  try { d = await api("/api/studio"); } catch (e) { return avviso(e.message, true); }
  const a = s.agente && stato.agenti.find((x) => x.chiave === s.agente.chiave);
  const testa = a ? `<div class="riga-stato"><b>${esc(a.nome)}</b> · ${esc(NOMI_STATO[a.stato] || a.stato)} · ${esc(a.motivo)}</div>
    <details class="dettaglio-agente-studio"><summary>Dettaglio dell'agente</summary>${dettaglioAgente(a)}</details>` : "";
  const p = pannello("🗂️ Archivio dello studio", `${testa}
    <p class="tenue piccolo">Visure, CV, certificati, polizze, DURC: restano su questo computer (cartella ${d.demo ? "demo/studio" : "dati/studio"}),
      mai su Supabase né alle API. Il modello locale propone, tu confermi campo per campo.${d.demo ? " <b>Demo: documenti fittizi, solo lettura.</b>" : ""}</p>
    <div class="schede-studio">${SCHEDE_ARCHIVIO.map(([k, t]) => `<button type="button" data-s="${k}" class="${k === s.scheda ? "attiva" : ""}">${t}</button>`).join("")}</div>
    <div class="corpo-archivio-studio"></div>`);
  p.classList.add("largo");
  if (a) collegaPannelloAgente(p);
  for (const b of p.querySelectorAll(".schede-studio button")) b.addEventListener("click", () => apriArchivioStudio({ scheda: b.dataset.s }));
  const corpo = $(".corpo-archivio-studio", p);
  ({ documenti: studioDocumenti, cerca: studioCerca, campi: studioCampi, profilo: studioProfilo, scadenze: studioScadenze })[s.scheda](corpo, d);
}

// il file si apre con il token nell'intestazione (mai nell'indirizzo): fetch, blob, nuova scheda alla pagina giusta
async function apriFileStudio(id, pagina) {
  const finestra = window.open("", "_blank");
  try {
    const r = await fetch(`/api/studio/file?id=${encodeURIComponent(id)}`, { cache: "no-store", credentials: "same-origin",
      headers: { "X-Gestionale-Token": TOKEN } });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).errore || `Errore ${r.status}`);
    const url = URL.createObjectURL(await r.blob());
    const indirizzo = pagina ? `${url}#page=${Number(pagina)}` : url;
    if (finestra) finestra.location.href = indirizzo; else window.open(indirizzo, "_blank");
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (e) {
    finestra?.close();
    avviso(e.message, true);
  }
}

function studioDocumenti(corpo, d) {
  const s = statoArchivioStudio;
  const per = Object.fromEntries(d.categorie.map((c) => [c.chiave, d.documenti.filter((x) => x.categoria === c.chiave)]));
  corpo.innerHTML = `${d.demo ? "" : `<div class="carica-studio">
      <label>Categoria<select name="categoria">${d.categorie.map((c) => `<option value="${esc(c.chiave)}" ${c.chiave === s.categoria ? "selected" : ""}>${esc(c.nome)}</option>`).join("")}</select></label>
      <label class="zona-rilascio"><input type="file" accept=".pdf,.zip,.docx,.xlsx,.p7m,.png,.jpg,.jpeg" multiple hidden>
        <b>Trascina qui i documenti</b> oppure clicca per sceglierli<br>
        <span class="tenue piccolo">PDF, DOCX, XLSX, P7M, ZIP; PNG e JPG solo in «Firme e loghi». Al massimo ${d.limite_file_mb} MB a file
          (archivio: ${d.occupati_mb} MB su ${d.limite_archivio_mb}).</span></label></div>`}
    <p class="tenue piccolo">${d.demo ? `${d.conteggi.pezzi} pezzi indicizzati: nella demo si cerca per parole.`
      : `${d.conteggi.pezzi} pezzi indicizzati, ${d.conteggi.con_vettore} con il vettore per la ricerca per significato.`}</p>
    ${d.categorie.map((c) => `<details class="categoria-studio" ${per[c.chiave].length ? "open" : ""}><summary><b>${esc(c.nome)}</b> · ${per[c.chiave].length}</summary>
      ${per[c.chiave].map((x) => `<div class="voce-studio ${esc(x.stato)}"><span><b>${esc(x.nome)}</b>
        <span class="tenue piccolo">· ${esc(NOMI_STATO_DOC[x.stato] || x.stato)}${x.pagine ? ` · ${x.pagine} pag.` : ""} · ${dataIt(x.caricato)}</span>
        ${x.nota ? `<br><span class="attenzione piccolo">${esc(x.nota)}</span>` : ""}</span>
        <span class="riga-pulsanti"><button type="button" class="piccolo" data-apri="${x.id}">Apri</button>
        ${CATEGORIE_CON_CAMPI.includes(x.categoria) && x.stato === "indicizzato" ? `<button type="button" class="primario piccolo" data-campi="${x.id}">Campi</button>` : ""}</span></div>`).join("")
        || `<p class="tenue piccolo">Nessun documento.</p>`}</details>`).join("")}`;
  for (const b of corpo.querySelectorAll("[data-apri]")) b.addEventListener("click", () => apriFileStudio(b.dataset.apri));
  for (const b of corpo.querySelectorAll("[data-campi]")) b.addEventListener("click", () => apriArchivioStudio({ scheda: "campi", documento: Number(b.dataset.campi) }));
  const zona = $(".zona-rilascio", corpo);
  if (!zona) return;
  const scelta = $("[name=categoria]", corpo), input = $("input[type=file]", zona);
  scelta.addEventListener("change", () => { s.categoria = scelta.value; });
  const invia = async (lista) => {
    if (!lista.length) return;
    zona.classList.add("in-corso");
    for (const file of lista) {
      try {
        const r = await inviaFile(`/api/studio?categoria=${encodeURIComponent(scelta.value)}&nome=${encodeURIComponent(file.name)}`, file);
        avviso(r.messaggio);
      } catch (e) {
        avviso(`${file.name}: ${e.message}`, true);
      }
    }
    apriArchivioStudio({ scheda: "documenti" });
  };
  input.addEventListener("change", () => invia([...input.files]));
  zona.addEventListener("dragover", (ev) => { ev.preventDefault(); zona.classList.add("sopra"); });
  zona.addEventListener("dragleave", () => zona.classList.remove("sopra"));
  zona.addEventListener("drop", (ev) => { ev.preventDefault(); zona.classList.remove("sopra"); invia([...ev.dataTransfer.files]); });
}

function studioCerca(corpo) {
  const s = statoArchivioStudio;
  corpo.innerHTML = `<form class="cerca-studio"><input name="q" placeholder="es. massimale polizza, ingegnere strutturista, E.08" value="${esc(s.q)}" autocomplete="off">
    <button class="primario">Cerca</button></form><div class="risultati-studio"></div>`;
  const box = $(".risultati-studio", corpo);
  const cerca = async () => {
    if (s.q.trim().length < 2) { box.innerHTML = `<p class="tenue piccolo">Scrivi almeno due caratteri: ${stato.demo ? "nella demo si cerca per parole." : "si cerca per parole e, se LM Studio risponde, anche per significato."}</p>`; return; }
    box.innerHTML = `<p class="tenue">Cerco…</p>`;
    let r;
    try { r = await api(`/api/studio/cerca?q=${encodeURIComponent(s.q)}`); } catch (e) { box.innerHTML = `<p class="attenzione">${esc(e.message)}</p>`; return; }
    const come = { parole: "per parole", significato: "per significato", entrambi: "per parole e significato" }[r.come] || r.come;
    box.innerHTML = `<p class="tenue piccolo">${r.risultati.length} risultati, ${esc(come)}.${r.come === "parole" && !stato.demo ? " (Ricerca per significato non disponibile: LM Studio spento o vettori mancanti.)" : ""}</p>
      ${r.risultati.map((x) => `<button type="button" class="risultato-studio" data-id="${x.documento_id}" data-p="${x.pagina}">
        <b>${esc(x.nome)}</b> <span class="tenue piccolo">· pagina ${x.pagina}</span><br>
        <span class="frase">${esc(x.frase).replace(/«/g, "<mark>").replace(/»/g, "</mark>")}</span></button>`).join("") || `<p class="tenue">Nessun risultato.</p>`}`;
    for (const b of box.querySelectorAll(".risultato-studio")) b.addEventListener("click", () => apriFileStudio(b.dataset.id, b.dataset.p));
  };
  $("form", corpo).addEventListener("submit", (ev) => { ev.preventDefault(); s.q = $("[name=q]", corpo).value; cerca(); });
  cerca();
}

const formatoValore = (c, v) => {
  if (v === null || v === undefined) return "—";
  if (c.tipo === "importo") return `${Number(v).toLocaleString("it-IT", { minimumFractionDigits: 2 })} €`;
  if (c.tipo === "data") return dataIt(v);
  if (c.tipo === "percentuale") return `${Math.round(v * 10000) / 100}%`;
  if (c.tipo === "lavori") return v.map((r) => `${r.id_opera}${r.importo != null ? `: ${Number(r.importo).toLocaleString("it-IT")} €` : ""}`).join(" · ");
  if (Array.isArray(v)) return v.join(" · ");
  return String(v);
};
const testoModificabile = (c, v) => {
  if (v === null || v === undefined) return "";
  if (c.tipo === "lavori") return v.map((r) => `${r.id_opera} ${r.importo ?? ""}`.trim()).join("; ");
  if (Array.isArray(v)) return v.join("; ");
  if (c.tipo === "percentuale") return `${Math.round(v * 10000) / 100}%`;
  return String(v);
};
const daTesto = (c, t) => c.tipo === "lavori"
  ? t.split(";").map((x) => x.trim()).filter(Boolean).map((x) => { const [id, ...resto] = x.split(/\s+/); return { id_opera: id, importo: resto.join(" ") || null }; })
  : c.tipo === "elenco" ? t.split(";").map((x) => x.trim()).filter(Boolean) : t;

async function studioCampi(corpo, d) {
  const s = statoArchivioStudio;
  const documenti = d.documenti.filter((x) => CATEGORIE_CON_CAMPI.includes(x.categoria) && x.stato === "indicizzato");
  if (!documenti.length) { corpo.innerHTML = `<p class="tenue">Nessun documento con testo da leggere: carica visure, CV, certificati, polizze, DURC o bilanci.</p>`; return; }
  if (!documenti.some((x) => x.id === s.documento)) s.documento = documenti[0].id;
  corpo.innerHTML = `<label>Documento<select name="documento">${documenti.map((x) => `<option value="${x.id}" ${x.id === s.documento ? "selected" : ""}>${esc(x.nome)} (${esc(x.categoria)})</option>`).join("")}</select></label>
    <div class="campi-studio"><p class="tenue">Carico…</p></div>`;
  $("[name=documento]", corpo).addEventListener("change", (ev) => apriArchivioStudio({ scheda: "campi", documento: Number(ev.target.value) }));
  const box = $(".campi-studio", corpo);
  let r;
  try { r = await api(`/api/studio/proposte?id=${s.documento}`); } catch (e) { box.innerHTML = `<p class="attenzione">${esc(e.message)}</p>`; return; }
  disegnaCampi(box, r, d.demo);
}

function disegnaCampi(box, r, demoAttiva) {
  const e = r.estrazione;
  box.innerHTML = `<div class="riga-pulsanti">${demoAttiva ? `<span class="tenue piccolo">Nella demo i campi sono già proposti (risposte preparate): solo lettura.</span>`
      : `<button type="button" class="primario estrai">${r.campi.length ? "Rileggi" : "Leggi"} con il modello locale</button>`}
    <span class="tenue piccolo">${e ? `Ultima lettura: ${esc(e.esito)} · ${dataIt(e.creato)}${e.secondi ? ` · ${e.secondi} s` : ""}${r.modello ? ` · ${esc(r.modello)}` : ""}` : "Mai letto"}
      ${e?.esito === "errore" ? `<br><span class="attenzione">${esc(e.errore || "")}</span>` : ""}</span></div>
    ${r.campi.length ? `<p class="tenue piccolo">${r.da_decidere} da decidere. ✔ = citazione trovata nel documento alla pagina indicata.</p>
    <table class="tabella campi-proposti"><tr><th>Campo</th><th>Valore</th><th>Fonte</th><th>Stato</th><th></th></tr>
    ${r.campi.map((c, i) => `<tr class="${esc(c.stato)}" data-i="${i}"><td>${esc(c.etichetta)}</td>
      <td>${esc(formatoValore(c, c.stato === "proposta" ? c.valore : c.deciso))}${c.problema ? `<br><span class="attenzione piccolo">${esc(c.problema)}</span>` : ""}</td>
      <td>${c.pagina ? `<button type="button" class="collegamento" data-pagina="${c.pagina}">p. ${c.pagina}</button>` : ""} ${c.verificata ? "✔" : c.citazione ? "✖" : ""}
        ${c.citazione ? `<br><span class="tenue piccolo">«${esc(c.citazione.slice(0, 140))}»</span>` : ""}</td>
      <td>${esc({ proposta: "da decidere", confermata: "confermato", modificata: "modificato", scartata: "scartato" }[c.stato] || c.stato)}${c.chi ? `<br><span class="tenue piccolo">${esc(c.chi)}</span>` : ""}</td>
      <td class="azioni">${demoAttiva ? "" : `<button type="button" class="piccolo" data-a="confermata" ${c.valore === null ? "disabled" : ""}>Conferma</button>
        <button type="button" class="piccolo" data-a="modificata">Modifica</button><button type="button" class="piccolo" data-a="scartata">Scarta</button>`}</td></tr>`).join("")}</table>`
      : `<p class="tenue">Nessun campo proposto: premi «Leggi con il modello locale».</p>`}`;
  for (const b of box.querySelectorAll("[data-pagina]")) b.addEventListener("click", () => apriFileStudio(r.documento_id, b.dataset.pagina));
  $(".estrai", box)?.addEventListener("click", async (ev) => {
    ev.target.disabled = true;
    ev.target.textContent = "Lettura in corso…";
    try {
      const nuovo = await api("/api/studio/estrai", { id: r.documento_id });
      avviso("Campi proposti: controllali uno per uno");
      disegnaCampi(box, nuovo, demoAttiva);
    } catch (e) {
      avviso(e.message, true);
      ev.target.disabled = false;
      ev.target.textContent = "Riprova";
    }
  });
  for (const riga of box.querySelectorAll("tr[data-i]")) {
    const c = r.campi[Number(riga.dataset.i)];
    for (const b of riga.querySelectorAll("[data-a]")) b.addEventListener("click", async () => {
      const corpo = { proposta_id: c.proposta_id, azione: b.dataset.a };
      if (b.dataset.a === "modificata") {
        const cella = riga.children[1];
        cella.innerHTML = `<form class="modifica-campo"><input value="${esc(testoModificabile(c, c.deciso ?? c.valore))}">
          <button class="primario piccolo">Salva</button></form>${c.tipo === "lavori" ? `<span class="tenue piccolo">ID opera e importo, separati da «;» (es. E.08 1.200.000; S.03)</span>`
          : c.tipo === "elenco" ? `<span class="tenue piccolo">Voci separate da «;»</span>` : ""}`;
        $("form", cella).addEventListener("submit", async (ev) => {
          ev.preventDefault();
          try {
            disegnaCampi(box, await api("/api/studio/decidi", { ...corpo, valore: daTesto(c, $("input", cella).value) }), demoAttiva);
            avviso("Campo modificato");
          } catch (e) { avviso(e.message, true); }
        });
        $("input", cella).focus();
        return;
      }
      try {
        disegnaCampi(box, await api("/api/studio/decidi", corpo), demoAttiva);
      } catch (e) { avviso(e.message, true); }
    });
  }
}

async function studioProfilo(corpo, d) {
  if (d.demo) {
    corpo.innerHTML = `<p class="tenue">Nella demo il profilo non si scrive dai documenti. Nella versione vera qui si portano nel profilo, una parte alla volta e
      solo dai campi confermati: anagrafica dalla visura, organico contato dai CV (con il confronto), servizi dai certificati, fatturato dai bilanci.</p>`;
    return;
  }
  corpo.innerHTML = `<p class="tenue">Carico…</p>`;
  let q;
  try { q = await api("/api/studio/profilo"); } catch (e) { corpo.innerHTML = `<p class="attenzione">${esc(e.message)}</p>`; return; }
  disegnaProfiloStudio(corpo, q);
}

function disegnaProfiloStudio(corpo, q) {
  const o = q.organico, ana = q.anagrafica;
  const euro = (v) => v == null ? "—" : `${Number(v).toLocaleString("it-IT")} €`;
  corpo.innerHTML = `${q.origine !== "file" ? `<p class="attenzione">Prima salva il profilo di ricerca in 🏢 Studio: il file del profilo non c'è ancora.</p>` : ""}
    <p class="tenue piccolo">Solo i campi confermati o modificati. Ogni scrittura copia il profilo precedente in <code>.cruscotto/profili/</code>.</p>
    <h3>Anagrafica</h3>${ana ? `<table class="tabella"><tr><th>Campo</th><th>Dalla visura</th><th>Nel profilo</th></tr>
      ${Object.entries(ana.dati).map(([k, v]) => `<tr><td>${esc(k.replace(/_/g, " "))}</td><td>${esc(v)}</td><td>${esc(ana.nel_profilo?.[k] || "—")}</td></tr>`).join("")}</table>
      <button type="button" class="primario piccolo" data-parte="anagrafica">Scrivi l'anagrafica dalla visura «${esc(ana.documento)}»</button>`
      : `<p class="tenue piccolo">Nessuna visura con campi confermati.</p>`}
    <h3>Organico contato dai CV</h3><p class="tenue piccolo">${esc(o.regola)} · data di riferimento ${dataIt(o.riferimento)}</p>
    <table class="tabella"><tr><th></th><th>Contati</th><th>Nel profilo</th></tr>
      ${o.confronto.map((r) => `<tr class="${r.uguale ? "" : "ambra"}"><td>${esc(r.voce.replace(/_/g, " "))}</td><td>${r.contati}</td><td>${r.manuali}</td></tr>`).join("")}</table>
    ${Object.keys(o.giovani_per_professione).length ? `<p class="tenue piccolo">Giovani per professione: ${Object.entries(o.giovani_per_professione).map(([k, n]) => `${esc(k)} ${n}`).join(", ")}</p>` : ""}
    ${o.da_controllare.length ? `<p class="attenzione piccolo">Da controllare (non contati): ${o.da_controllare.map((x) => `${esc(x.nome || "senza nome")} (${esc(x.motivo)})`).join("; ")}</p>` : ""}
    ${o.uguale ? `<p class="ok piccolo">Il profilo ha già questi numeri.</p>` : `<button type="button" class="primario piccolo" data-parte="organico">Usa i numeri contati (abilitazioni e albi restano)</button>`}
    <h3>Servizi dai certificati</h3>${q.certificati.map((c) => `<div class="certificato-studio" data-doc="${c.documento_id}"><b>${esc(c.documento)}</b>${c.nel_profilo ? ` <span class="tenue piccolo">· già nel profilo</span>` : ""}
      ${c.mancano.length ? `<p class="attenzione piccolo">Mancano: ${esc(c.mancano.join(", "))}</p>` : `<table class="tabella"><tr><th>ID opera</th><th>Importo dei lavori</th></tr>
        ${c.righe.map((r) => `<tr><td>${esc(r.id_opera)}</td><td>${c.da_ripartire ? `<input type="number" min="0" step="0.01" data-id="${esc(r.id_opera)}" placeholder="da ripartire a mano">` : euro(r.importo_lavori)}</td></tr>`).join("")}</table>
        ${c.totale != null ? `<p class="tenue piccolo">Totale del certificato: ${euro(c.totale)}${c.da_ripartire ? " · più ID opera e un solo totale: ripartisci tu, la somma deve tornare" : ""}</p>` : ""}
        <button type="button" class="primario piccolo" data-parte="servizi">${c.nel_profilo ? "Aggiorna nel profilo" : "Scrivi nel profilo"}</button>`}</div>`).join("") || `<p class="tenue piccolo">Nessun certificato letto.</p>`}
    <h3>Fatturato dai bilanci</h3>${q.bilanci.map((b) => `<div class="bilancio-studio" data-doc="${b.documento_id}"><b>${b.anno}</b>: ${euro(b.importo)} <span class="tenue piccolo">· ${esc(b.documento)}
      · nel profilo ${euro(b.nel_profilo)}</span>${b.uguale ? "" : ` ${b.nel_profilo != null ? `<label class="scelta piccolo"><input type="checkbox" class="sostituisci"> sostituisci</label>` : ""}
      <button type="button" class="primario piccolo" data-parte="fatturato">Scrivi</button>`}</div>`).join("") || `<p class="tenue piccolo">Nessun bilancio letto.</p>`}`;
  for (const b of corpo.querySelectorAll("[data-parte]")) b.addEventListener("click", async () => {
    const box = b.closest("[data-doc]");
    const corpoRichiesta = { parte: b.dataset.parte, conferma: true };
    if (box) corpoRichiesta.documento_id = Number(box.dataset.doc);
    const importi = box ? Object.fromEntries([...box.querySelectorAll("input[data-id]")].map((i) => [i.dataset.id, i.value])) : {};
    if (Object.keys(importi).length) corpoRichiesta.importi = importi;
    if (box?.querySelector(".sostituisci")?.checked) corpoRichiesta.sostituisci = true;
    try {
      const r = await api("/api/studio/profilo", corpoRichiesta);
      avviso(r.messaggio);
      disegnaProfiloStudio(corpo, r.quadro);
    } catch (e) { avviso(e.message, true); }
  });
}

async function studioScadenze(corpo, d) {
  corpo.innerHTML = `<p class="tenue">Carico…</p>`;
  let q;
  try { q = await api("/api/studio/scadenze"); } catch (e) { corpo.innerHTML = `<p class="attenzione">${esc(e.message)}</p>`; return; }
  disegnaScadenzeStudio(corpo, q, d);
}

function disegnaScadenzeStudio(corpo, q, d) {
  const quando = (x) => x.giorni < 0 ? `scaduta da ${-x.giorni} gg` : x.giorni === 0 ? "oggi" : `tra ${x.giorni} gg`;
  corpo.innerHTML = `${q.errore ? `<p class="attenzione">${esc(q.errore)}</p>` : ""}
    <p class="tenue piccolo">Avviso entro ${q.soglia ?? "—"} giorni (si cambia in ⚙️ Impostazioni). DURC e polizze dai campi confermati; il resto a mano.</p>
    ${(q.da_inserire || []).map((x) => `<p class="attenzione piccolo">${esc(x.documento)}: documento scansionato, inserisci la scadenza a mano.</p>`).join("")}
    <table class="tabella"><tr><th>Data</th><th>Tipo</th><th>Cosa</th><th>Quando</th><th></th></tr>
      ${q.scadenze.map((x) => `<tr class="${esc(x.urgenza)}"><td><i class="q ${esc(x.urgenza)}"></i>${dataIt(x.data)}</td><td>${esc(x.tipo_nome)}</td>
        <td>${esc(x.descrizione)}${x.documento ? `<br><span class="tenue piccolo">${esc(x.documento)}</span>` : ""}</td><td>${quando(x)}</td>
        <td>${x.manuale_id && !d.demo ? `<button type="button" class="piccolo" data-chiudi="${x.manuale_id}">Chiudi</button>` : x.origine === "documento" ? `<span class="tenue piccolo">dal documento</span>` : ""}</td></tr>`).join("")
        || `<tr><td colspan="5" class="tenue">Nessuna scadenza.</td></tr>`}</table>
    ${d.demo ? "" : `<form class="modulo nuova-scadenza"><h3>Aggiungi a mano</h3><div class="riga-campi">
      <label>Tipo<select name="tipo">${Object.entries(q.tipi || {}).map(([k, t]) => `<option value="${esc(k)}" ${k === "iscrizione" ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>
      <label>Scade il<input name="data" type="date" required></label></div>
      <label>Descrizione<input name="descrizione" maxlength="200" placeholder="es. Iscrizione white list, elenco professionisti, visura (data + 6 mesi)" required></label>
      <label>Documento collegato (facoltativo)<select name="documento_id"><option value="">—</option>
        ${d.documenti.map((x) => `<option value="${x.id}">${esc(x.nome)}</option>`).join("")}</select></label>
      <button class="primario">Aggiungi</button></form>`}
    ${(q.chiuse || []).length ? `<details><summary class="tenue piccolo">Chiuse (${q.chiuse.length})</summary><ul class="piccolo">${q.chiuse.map((x) =>
      `<li>${dataIt(x.data)} · ${esc(x.descrizione)} · chiusa il ${dataIt(x.chiusa)} da ${esc(x.chiusa_da)}${x.nota ? ` (${esc(x.nota)})` : ""}</li>`).join("")}</ul></details>` : ""}`;
  for (const b of corpo.querySelectorAll("[data-chiudi]")) b.addEventListener("click", async () => {
    try {
      const r = await api("/api/studio/scadenze", { azione: "chiudi", id: Number(b.dataset.chiudi), nota: "rinnovata" });
      avviso(r.messaggio);
      disegnaScadenzeStudio(corpo, r, d);
    } catch (e) { avviso(e.message, true); }
  });
  $(".nuova-scadenza", corpo)?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const f = ev.target;
    try {
      const r = await api("/api/studio/scadenze", { azione: "aggiungi", tipo: f.tipo.value, data: f.data.value,
        descrizione: f.descrizione.value, documento_id: f.documento_id.value || null });
      avviso(r.messaggio);
      disegnaScadenzeStudio(corpo, r, d);
    } catch (e) { avviso(e.message, true); }
  });
}

// ---------------------------------------------------------------- compito 17, blocco 4: Ufficio Redazione
// Le bozze in DOCX della Domanda: le compone il codice dai dati confermati, restano su questo computer.
function bloccoBozze(r) {
  if (!r) return "";
  const ultime = r.bozze.filter((b, i, tutte) => tutte.findIndex((x) => x.tipo === b.tipo) === i);
  const vecchie = r.bozze.filter((b) => !ultime.includes(b));
  const riga = (b) => `<li><b>${esc(b.nome)}</b> <span class="tenue piccolo">versione ${b.versione}${r.demo ? "" : ` · ${esc(oraIt(b.creato))}`}</span>
    <button type="button" class="piccolo" data-bozza="${esc(b.file)}">⬇️ DOCX</button></li>`;
  return `${ultime.length ? `<ul class="elenco-bozze">${ultime.map(riga).join("")}</ul>` : `<p class="tenue">Nessuna bozza ancora.</p>`}
    ${vecchie.length ? `<details><summary>Versioni precedenti (${vecchie.length})</summary><ul class="elenco-bozze">${vecchie.map(riga).join("")}</ul></details>` : ""}
    <p class="tenue piccolo">Ogni pagina porta «BOZZA - NON INVIARE»; in testa c'è l'elenco dei campi da controllare. Quello che manca resta vuoto.</p>
    ${r.perche_no ? `<p class="tenue">${esc(r.perche_no)}.</p>`
      : `<div class="riga-pulsanti"><button type="button" class="primario prepara-bozze">📝 ${r.bozze.length ? "Prepara una nuova versione" : "Prepara le bozze"}</button></div>`}`;
}

function collegaBozze(box, r, dopo) {
  if (!box || !r) return;
  for (const b of box.querySelectorAll("[data-bozza]")) b.addEventListener("click", () => scaricaBozza(r.id_procedura, b.dataset.bozza));
  $(".prepara-bozze", box)?.addEventListener("click", async (ev) => {
    ev.target.disabled = true;
    try {
      const esito = await api("/api/redazione", { id_procedura: r.id_procedura });
      avviso(esito.messaggio);
      await dopo();
      aggiornaTutto().catch(() => {});
    } catch (e) {
      ev.target.disabled = false;
      avviso(e.message, true);
    }
  });
}

async function scaricaBozza(id, file) {
  try {
    const r = await fetch(`/api/redazione/file?id=${encodeURIComponent(id)}&file=${encodeURIComponent(file)}`, {
      cache: "no-store", credentials: "same-origin", headers: { "X-Gestionale-Token": TOKEN } });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).errore || `Errore ${r.status}`);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = file;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    avviso(`Scaricato ${file}`);
  } catch (e) {
    avviso(e.message, true);
  }
}

async function apriRedazione(agente) {
  let d;
  try { d = await api("/api/redazione"); } catch (e) { return avviso(e.message, true); }
  const a = stato.agenti.find((x) => x.chiave === agente.chiave) || agente;
  const p = pannello("📝 Ufficio Redazione", `<div class="riga-stato"><b>${esc(a.nome)}</b> · ${esc(NOMI_STATO[a.stato] || a.stato)} · ${esc(a.motivo)}</div>
    <details class="dettaglio-agente-studio"><summary>Dettaglio dell'agente</summary>${dettaglioAgente(a)}</details>
    <p class="tenue piccolo">Bozze in DOCX per le gare con «Partecipo», solo dai dati confermati. Restano su questo computer: niente AI, niente invio.
      ${d.demo ? "<b>Demo: studio e documenti fittizi.</b>" : ""}</p>
    ${d.gare.map((g, i) => `<section class="gara-redazione"><h3>${esc(g.titolo)}</h3><p class="tenue piccolo">${esc(g.id_fonte)}
      · <a href="#" data-fascicolo="${esc(g.id_procedura)}">apri il fascicolo</a></p><div data-gara="${i}">${bloccoBozze(g)}</div></section>`).join("")
      || `<p class="tenue">Nessuna gara con «Partecipo»: il timbro si mette dal fascicolo.</p>`}`);
  p.classList.add("largo");
  d.gare.forEach((g, i) => collegaBozze($(`[data-gara="${i}"]`, p), g, () => apriRedazione(a)));
  for (const l of p.querySelectorAll("[data-fascicolo]")) l.addEventListener("click", (ev) => { ev.preventDefault(); apriFascicolo(l.dataset.fascicolo, "zip"); });
}
