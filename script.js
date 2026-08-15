const API_URL = "/api/avistamentos";

let map;
let markersLayer;
let tempMarker = null;
let pendingLatLng = null;

function iniciarMapa() {
  const centroInicial = [-14.235, -51.9253]; // centro do Brasil, como padrão
  map = L.map("mapa", { zoomControl: false }).setView(centroInicial, 4);
  L.control.zoom({ position: "bottomright" }).addTo(map);

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
  }).addTo(map);

  markersLayer = L.layerGroup().addTo(map);

  if (navigator.geolocation) {
    navigator.geolocation.getCurrentPosition(
      (pos) => map.setView([pos.coords.latitude, pos.coords.longitude], 12),
      () => {},
      { timeout: 5000 }
    );
  }

  map.on("click", (e) => abrirFormulario(e.latlng));

  carregarAvistamentos();
}

function iconeAranha() {
  return L.divIcon({
    className: "marcador-aranha",
    html: '<div class="marcador-interno">🕸️</div>',
    iconSize: [36, 36],
    iconAnchor: [18, 36],
    popupAnchor: [0, -36],
  });
}

// GET /api/avistamentos -> espera um array de objetos:
// { id, latitude, longitude, descricao, testemunha, data_hora }
async function carregarAvistamentos() {
  try {
    const resp = await fetch(API_URL);
    if (!resp.ok) throw new Error("Falha ao buscar avistamentos");
    const dados = await resp.json();

    markersLayer.clearLayers();
    atualizarContador(dados.length);
    atualizarFeed(dados);

    dados.forEach((av) => {
      const marcador = L.marker([av.latitude, av.longitude], { icon: iconeAranha() });
      marcador.bindPopup(montarPopup(av));
      marcador.addTo(markersLayer);
    });
  } catch (erro) {
    console.error(erro);
  }
}

function montarPopup(av) {
  return `
    <div class="popup-aranha">
      <strong>${escapeHtml(av.descricao)}</strong>
      <p>Testemunha: ${escapeHtml(av.testemunha)}</p>
      <p>${escapeHtml(av.data_hora)}</p>
    </div>
  `;
}

function atualizarContador(total) {
  document.getElementById("contador").textContent = total;
}

function atualizarFeed(dados) {
  const feed = document.getElementById("lista-feed");
  feed.innerHTML = "";

  if (dados.length === 0) {
    feed.innerHTML =
      '<li class="feed-vazio">Nenhum avistamento ainda. Seja o primeiro a ver o Homem-Aranha!</li>';
    return;
  }

  dados.forEach((av) => {
    const item = document.createElement("li");
    item.className = "feed-item";
    item.innerHTML = `
      <span class="feed-item-desc">${escapeHtml(av.descricao)}</span>
      <span class="feed-item-meta">${escapeHtml(av.testemunha)} · ${escapeHtml(av.data_hora)}</span>
    `;
    item.addEventListener("click", () => map.flyTo([av.latitude, av.longitude], 15));
    feed.appendChild(item);
  });
}

function abrirFormulario(latlng) {
  pendingLatLng = latlng;
  if (tempMarker) map.removeLayer(tempMarker);
  tempMarker = L.marker(latlng, { icon: iconeAranha(), opacity: 0.7 }).addTo(map);

  document.getElementById("painel-formulario").classList.add("aberto");
  document.getElementById("descricao").focus();
}

function fecharFormulario() {
  document.getElementById("painel-formulario").classList.remove("aberto");
  document.getElementById("form-avistamento").reset();
  if (tempMarker) {
    map.removeLayer(tempMarker);
    tempMarker = null;
  }
  pendingLatLng = null;
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
}

document.addEventListener("DOMContentLoaded", () => {
  iniciarMapa();

  // POST /api/avistamentos <- espera receber:
  // { latitude, longitude, descricao, testemunha, data_hora }
  document.getElementById("form-avistamento").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!pendingLatLng) return;

    const corpo = {
      latitude: pendingLatLng.lat,
      longitude: pendingLatLng.lng,
      descricao: document.getElementById("descricao").value,
      testemunha: document.getElementById("testemunha").value,
      data_hora: document.getElementById("data-hora").value,
    };

    try {
      const resp = await fetch(API_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(corpo),
      });

      if (resp.ok) {
        fecharFormulario();
        carregarAvistamentos();
      } else {
        alert("Não foi possível salvar o avistamento. Verifique os campos.");
      }
    } catch (erro) {
      alert("Não foi possível conectar com o servidor.");
      console.error(erro);
    }
  });

  document.getElementById("btn-cancelar").addEventListener("click", fecharFormulario);
});
