// Pagina /gioco (compito 12): barra in alto con i 4 numeri vivi, menu a icone con pannelli da videogioco, Podio con
// fascicolo e timbro. I dati arrivano da /api (stesse funzioni della vista classica), sempre con il token di sessione.
import * as THREE from "three";
import { costruisciLegenda, NOMI_STATO } from "./ripiego.js";
import { Campus, PODIO, esc } from "./scena.js";
import { Podio, COLORI_ESITO } from "./podio.js";

const TOKEN = document.querySelector('meta[name="token"]').content;
const CHIAVE_QUALITA = "gestionale.qualita_grafica";    // solo nella demo: lì le impostazioni non si salvano
const OGNI_MS = 20000;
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
inquadra();
let datiPodio = null;
mostraStato(stato);
await aggiornaPodio();
setInterval(() => aggiornaTutto().catch(() => {}), OGNI_MS);
window.gioco = { campus, podio, api };       // per il collaudo dalla console

async function aggiornaTutto() {
  stato = await api("/api/stato");
  mostraStato(stato);
  await aggiornaPodio();
}

async function aggiornaPodio() {
  datiPodio = await api("/api/podio");
  podio.aggiorna(datiPodio);
}

// ---------------------------------------------------------------- barra in alto
function mostraStato(s) {
  campus.aggiorna(s.reparti, s.agenti, campus.scelto);
  $("#studio").textContent = s.studio || "Gestionale gare";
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
}

$("#n-decidere").addEventListener("click", () => vaiAlPodio());
$("#n-spesa").addEventListener("click", () => apriPannello("spesa"));
$("#n-nuovi").addEventListener("click", () => vaiAlCampus());
$("#n-scadenza").addEventListener("click", () => {
  const p = stato.barra.prossima_scadenza;
  if (p?.id_procedura) apriFascicolo(p.id_procedura);
});
for (const b of document.querySelectorAll("[data-vai]")) {
  b.addEventListener("click", () => (b.dataset.vai === "podio" ? vaiAlPodio() : vaiAlCampus()));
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

async function vaiAlPodio() {
  chiudiTutto();
  if (campus.dentro) await campus.esci();
  await campus.volaA(PODIO.clone().setY(1.6), 21);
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
for (const c of document.querySelectorAll(".pannello .chiudi")) c.addEventListener("click", () => { c.closest(".pannello").hidden = true; });
window.addEventListener("keydown", (ev) => { if (ev.key === "Escape") chiudiTutto(); });

function pannello(titolo, html) {
  const p = $("#pannello");
  $("h2", p).textContent = titolo;
  $(".corpo", p).innerHTML = html;
  $("#fascicolo").hidden = true;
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
    demo: pannelloDemo })[tipo](m);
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
    </form>`);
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

const NOMI_PERIODO = { giorno: "Oggi", settimana: "Settimana", mese: "Mese" };

function pannelloSpesa(m) {
  const s = m.spesa;
  if (!s) return pannello("💶 Spesa e tetti", `<p class="tenue">Spesa non disponibile.</p>`);
  const righe = Object.entries(s.periodi).map(([k, v]) => `<tr><td>${NOMI_PERIODO[k] || esc(k)}</td><td>${euro(v)}</td>
    <td>${s.tetti[k] == null ? "nessuno" : euro(s.tetti[k])}</td><td class="stato-${esc(s.stati[k]).replace(/[^a-z]/g, "")}">${esc(s.stati[k])}</td></tr>`).join("");
  const u = s.uso_oggi || {};
  const t = s.totale_demo;
  pannello("💶 Spesa e tetti", `
    <p>Piano <b>${esc(s.piano)}</b>. Costo equivalente delle chiamate al modello (stessi numeri del Riepilogo).</p>
    <table class="tabella"><tr><th>Periodo</th><th>Speso</th><th>Tetto</th><th>Stato</th></tr>${righe}</table>
    <p class="tenue">Oggi: ${u.chiamate ?? 0} chiamate · ${(u.token_ingresso ?? 0).toLocaleString("it-IT")} token in ingresso ·
      ${(u.token_uscita ?? 0).toLocaleString("it-IT")} in uscita.</p>
    ${t ? `<p class="tenue">Demo, totale registrato: ${t.chiamate} chiamate, ${euro(t.costo_eur)}${t.gare != null ? ` su ${t.gare} gare` : ""}.</p>` : ""}
    <p class="tenue">I tetti si cambiano in ⚙️ Impostazioni.</p>`);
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
      <div class="riga-stato">${pallino(profilo?.colore || "grigio")}<b>Profilo hardware</b> · ${esc(profilo?.testo || "—")}
        <span class="tenue">(si cambia nel .env)</span></div>
      ${demo ? `<p class="tenue">Nella demo si salva solo la qualità grafica, in questo browser.</p>` : ""}
      <button class="primario">Salva</button>
    </form>`);
  $("form", p).addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const f = ev.target;
    const nuova = f.qualita_grafica.value;
    try {
      if (demo) {
        localStorage.setItem(CHIAVE_QUALITA, nuova);
      } else {
        const corpo = { piano: f.piano.value, qualita_grafica: nuova };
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

function pannelloEsecuzione(m) {
  const e = m.esecuzione;
  const giri = Object.entries(e.giri);
  pannello("⏱️ Esecuzione automatica", `
    <div class="riga-stato">${pallino(e.spenta ? "grigio" : e.attivo ? "verde" : "rosso")}<b>Pianificatore</b> ·
      ${e.spenta ? "spento nella demo (nessun giro, nessuna ricerca)" : e.attivo
        ? (e.in_corso ? `al lavoro: ${esc(e.in_corso)}` : "acceso, in attesa") : "non attivo: avvialo con Avvia_gestionale.bat"}</div>
    ${e.prossimo ? `<p>Prossimo giro: <b>${esc(e.prossimo)}</b>${e.prossimo_alle ? ` alle ${new Date(e.prossimo_alle).toLocaleString("it-IT")}` : ""}</p>` : ""}
    ${e.avviso ? `<p class="attenzione">${esc(e.avviso)}</p>` : ""}
    ${giri.length ? `<table class="tabella"><tr><th>Giro</th><th>Iniziato</th><th>Esito</th></tr>${giri.map(([k, g]) =>
      `<tr><td>${esc(k)}</td><td>${g.inizio ? new Date(g.inizio).toLocaleString("it-IT") : "—"}</td><td>${esc(g.esito)}</td></tr>`).join("")}</table>` : ""}
    <h3>Servizi</h3>
    ${m.servizi.map((s) => `<div class="riga-stato">${pallino(s.colore)}<b>${esc(s.nome)}</b> · ${esc(s.testo)}</div>`).join("")}`);
}

function pannelloDemo(m) {
  pannello("ℹ️ Info demo", `<p>${esc(m.info_demo || "")}</p>
    <ul class="elenco-semplice"><li>Data fissa: <b>${dataIt(stato.oggi)}</b>.</li><li>Nessuna rete e nessuna chiamata al modello:
    dati di esempio nello schema «demo».</li><li>Le decisioni col timbro si registrano nella demo, come nella vista classica.</li></ul>`);
}

// ---------------------------------------------------------------- agenti (clic dentro gli uffici)
function apriAgente({ agente }) {
  if (!agente) return;
  const a = stato.agenti.find((x) => x.chiave === agente);
  if (!a) return;
  pannello(`${a.nome}`, `<p class="tenue">${esc(a.funzione)}</p>
    <div class="riga-stato"><b>${esc(NOMI_STATO[a.stato] || a.stato)}</b> · ${esc(a.motivo)}</div>
    <p class="tenue">Il dettaglio completo dell'agente è nella <a href="/">vista classica</a>.</p>`);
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

// ---------------------------------------------------------------- fascicolo e timbro
const NOMI_TIMBRO = { partecipo: "Partecipo", scarto: "Scarto", da_approfondire: "Da approfondire" };
let fascicolo = null, schedaAperta = "gara";

async function apriFascicolo(id) {
  try {
    fascicolo = await api(`/api/fascicolo?id=${encodeURIComponent(id)}`);
  } catch (e) {
    return avviso(e.message, true);
  }
  schedaAperta = "gara";
  const f = $("#fascicolo");
  $("#pannello").hidden = true;
  $("h2", f).textContent = `📁 ${fascicolo.id_fonte}`;
  $(".sotto-titolo", f).innerHTML = `<b title="${esc(fascicolo.titolo)}">${esc(fascicolo.titolo)}</b><span class="tenue">${esc(fascicolo.stazione)}</span>`;
  const schede = [["gara", "Gara"], ["scheda", "Scheda"], ["requisiti", "Requisiti"], ["sintesi", "Sintesi"], ["versioni", "Versioni"]];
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
      ${f.url_documenti.map((u, i) => ` · <a href="${esc(u)}" target="_blank" rel="noopener noreferrer">Documenti ${i + 1} ↗</a>`).join("")}</p>`;
  } else if (schedaAperta === "scheda") {
    const s = f.scheda;
    corpo.innerHTML = !s ? `<p class="cartello-grande">Scheda da fare</p><p class="tenue">Il disciplinare non è ancora stato letto.</p>`
      : `${s.ridotta ? `<p class="attenzione">Scheda in qualità ridotta: verificare sul disciplinare.</p>` : ""}
        ${s.evidenza.length ? `<ul class="attenzione">${s.evidenza.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : ""}
        <ul class="elenco-semplice">${s.righe.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
        ${s.altri.length ? `<h3>Da verificare</h3><ul class="elenco-semplice">${s.altri.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : ""}
        <p class="tenue piccolo">${esc(s.info)}</p>`;
  } else if (schedaAperta === "requisiti") {
    const r = f.requisiti;
    corpo.innerHTML = !r ? `<p class="cartello-grande">Scheda da fare</p><p class="tenue">Senza scheda non c'è l'esito dei requisiti.</p>`
      : r.errore ? `<p class="attenzione">${esc(r.errore)}</p>`
        : r.lotti.map((l) => `<div class="lotto"><h3>${l.lotto ? `Lotto ${esc(l.lotto)}` : "Gara"}
          <span class="chip" style="--c:${COLORI_ESITO[l.esito]}">${esc(l.testo)}</span></h3>
          ${l.condizioni.length ? `<ul class="attenzione">${l.condizioni.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
          <ul class="requisiti">${l.requisiti.map((q) => `<li class="req-${esc(q.stato)}"><b>${esc(q.requisito)}</b> — ${esc(q.dettaglio)}
            ${q.mandante ? `<br><span class="tenue">Serve a un mandante: ${esc(q.mandante)}</span>` : ""}${q.note?.length
              ? `<br><span class="tenue">${esc([].concat(q.note).join(" · "))}</span>` : ""}</li>`).join("")}</ul></div>`).join("");
  } else if (schedaAperta === "sintesi") {
    corpo.innerHTML = !f.sintesi ? `<p class="tenue">Nessuna sintesi per questa gara.</p>`
      : f.sintesi.testo ? `<p class="sintesi">${esc(f.sintesi.testo)}</p>` : `<p class="attenzione">${esc(f.sintesi.scartata)}</p>`;
  } else {
    corpo.innerHTML = `<h3>Versioni dell'avviso</h3><ul class="elenco-semplice">${f.versioni.map((v) =>
      `<li>${esc(v.testo)} <span class="tenue">· ${esc(v.etichetta)}</span></li>`).join("") || "<li>—</li>"}</ul>
      <h3>Decisioni</h3><ul class="elenco-semplice">${f.storico.map((d) =>
        `<li><b>${esc(d.etichetta)}</b> · ${esc(d.chi)}${d.quando ? ` · ${new Date(d.quando).toLocaleString("it-IT")}` : ""}
        ${d.nota ? `<br><span class="tenue">${esc(d.nota)}</span>` : ""}</li>`).join("") || "<li>Nessuna decisione.</li>"}</ul>`;
  }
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
