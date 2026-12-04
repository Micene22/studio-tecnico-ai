// Palette, legenda e Home 2D di ripiego (browser senza WebGL): stessi numeri, stessi clic.

export const COLORI_STATO = {
  lavoro: "#3f9e6e",
  attesa: "#d9a03f",
  errore: "#c8553d",
  fermo: "#8d99a6",
  in_arrivo: "#b9bec4",
};

export const NOMI_STATO = {
  lavoro: "al lavoro",
  attesa: "in attesa",
  errore: "errore",
  fermo: "fermo",
  in_arrivo: "in arrivo",
};

export function webglDisponibile() {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

export function costruisciLegenda(contenitore) {
  contenitore.innerHTML = ["lavoro", "attesa", "errore", "fermo"]
    .map((s) => `<span><i style="background:${COLORI_STATO[s]}"></i>${NOMI_STATO[s]}</span>`)
    .join("");
}

function esc(testo) {
  return String(testo).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
}

export function ripiego2D(vetrina, piano, reparti, apri) {
  vetrina.hidden = true;
  piano.hidden = false;
  piano.innerHTML = `<div class="avviso2d">Grafica 3D non disponibile in questo browser: vista semplificata.</div>
    <div class="griglia2d">${reparti.map((r) => `
      <button class="edificio2d stato-${r.stato}" data-scheda="${esc(r.scheda ?? "")}" ${r.scheda ? "" : "disabled"}
              style="--colore:${COLORI_STATO[r.stato]}" title="${esc(r.motivo)}">
        <span class="nome">${esc(r.nome)}</span>
        <span class="stato"><i></i>${NOMI_STATO[r.stato]}</span>
        ${r.stato === "in_arrivo" ? "" : r.etichette.map((e) => `<span class="numero">${esc(e)}</span>`).join("")}
        ${r.dettaglio.length ? `<ul>${r.dettaglio.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>` : ""}
      </button>`).join("")}
    </div>`;
  piano.querySelectorAll("button[data-scheda]:not([disabled])").forEach((b) =>
    b.addEventListener("click", () => apri(b.dataset.scheda)));
}
