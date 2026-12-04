// Protocollo dei componenti Streamlit (v1) scritto a mano: nessun pacchetto npm, nessuna compilazione.
// Streamlit manda "streamlit:render" con gli argomenti; il componente risponde con setComponentValue.

function manda(tipo, dati = {}) {
  window.parent.postMessage({ isStreamlitMessage: true, type: tipo, ...dati }, "*");
}

export function avvia(altezza) {
  manda("streamlit:componentReady", { apiVersion: 1 });
  manda("streamlit:setFrameHeight", { height: altezza });
}

export function altezza(pixel) {
  manda("streamlit:setFrameHeight", { height: pixel });
}

export function ricevi(gestore) {
  let ultimo = null;
  window.addEventListener("message", (evento) => {
    const d = evento.data;
    if (!d || d.type !== "streamlit:render") return;
    const firma = JSON.stringify(d.args);
    if (firma === ultimo) return;      // stessi dati: niente da ridisegnare
    ultimo = firma;
    gestore(d.args);
  });
}

export function invia(valore) {
  manda("streamlit:setComponentValue", { value: valore, dataType: "json" });
}
