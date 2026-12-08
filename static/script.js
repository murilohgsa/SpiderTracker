const API_URL = "/api/avistamentos";

let map;
let markersLayer;
let tempMarker = null;
let pendingLatLng = null;
let selectingLocation = false;
let returnFocusElement = null;
let idempotencyKey = null;

const byId = (id) => document.getElementById(id);

function iniciarMapa() {
  map = L.map("mapa", { zoomControl: false }).setView([-14.235, -51.9253], 4);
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

  map.on("click", (evento) => {
    if (!returnFocusElement) returnFocusElement = byId("mapa");
    abrirFormulario(evento.latlng);
  });
  carregarAvistamentos();
}

function iconeAranha() {
  return L.divIcon({
    className: "marcador-aranha",
    html: '<div class="marcador-interno" aria-hidden="true">🕸️</div>',
    iconSize: [36, 36],
    iconAnchor: [18, 36],
    popupAnchor: [0, -36],
  });
}

function nomeExibido(nome) {
  return typeof nome === "string" && nome.trim() ? nome.trim() : "Anônimo";
}

function ordenarAvistamentos(dados) {
  return [...dados].sort((a, b) => {
    const dataA = String(a.data_hora || "");
    const dataB = String(b.data_hora || "");
    if (dataA !== dataB) return dataB.localeCompare(dataA);
    return Number(b.id || 0) - Number(a.id || 0);
  });
}

async function carregarAvistamentos() {
  const feed = byId("lista-feed");
  const erro = byId("feed-erro");
  feed.setAttribute("aria-busy", "true");
  try {
    const resp = await fetch(API_URL, { headers: { Accept: "application/json" } });
    if (!resp.ok) throw new Error("Falha ao buscar avistamentos");
    const dados = ordenarAvistamentos(await resp.json());
    if (!Array.isArray(dados)) throw new Error("Resposta inválida do servidor");

    erro.hidden = true;
    atualizarContador(dados.length);
    atualizarFeed(dados);
    markersLayer.clearLayers();
    dados.forEach((av) => {
      const marcador = L.marker([av.latitude, av.longitude], { icon: iconeAranha() });
      marcador.bindPopup(montarPopup(av));
      marcador.addTo(markersLayer);
    });
    return true;
  } catch (falha) {
    console.error(falha);
    erro.hidden = false;
    return false;
  } finally {
    feed.setAttribute("aria-busy", "false");
  }
}

function montarPopup(av) {
  return `<div class="popup-aranha">
    <strong>${escapeHtml(av.descricao)}</strong>
    <p>Testemunha: ${escapeHtml(nomeExibido(av.testemunha))}</p>
    <p>${escapeHtml(av.data_hora)}</p>
  </div>`;
}

function atualizarContador(total) {
  byId("contador").textContent = total;
}

function atualizarFeed(dados) {
  const feed = byId("lista-feed");
  feed.replaceChildren();
  if (dados.length === 0) {
    const vazio = document.createElement("li");
    vazio.className = "feed-vazio";
    vazio.textContent = "Nenhum avistamento ainda. Seja o primeiro a ver o Homem-Aranha!";
    feed.appendChild(vazio);
    return;
  }

  dados.forEach((av) => {
    const item = document.createElement("li");
    item.className = "feed-item";
    item.tabIndex = 0;
    item.setAttribute("role", "button");
    item.setAttribute("aria-label", `${av.descricao}. Testemunha: ${nomeExibido(av.testemunha)}. ${av.data_hora}. Mostrar no mapa`);
    item.innerHTML = `<span class="feed-item-desc">${escapeHtml(av.descricao)}</span>
      <span class="feed-item-meta">${escapeHtml(nomeExibido(av.testemunha))} · ${escapeHtml(av.data_hora)}</span>`;
    const mostrarNoMapa = () => {
      map.flyTo([av.latitude, av.longitude], 15);
      const marcador = markersLayer.getLayers().find((camada) => camada.getLatLng().lat === av.latitude && camada.getLatLng().lng === av.longitude);
      if (marcador) marcador.openPopup();
    };
    item.addEventListener("click", mostrarNoMapa);
    item.addEventListener("keydown", (evento) => {
      if (evento.key === "Enter" || evento.key === " ") {
        evento.preventDefault();
        mostrarNoMapa();
      }
    });
    feed.appendChild(item);
  });
}

function iniciarEscolhaLocal(origem = byId("btn-iniciar"), ajustando = false) {
  if (!ajustando || !returnFocusElement) returnFocusElement = origem;
  selectingLocation = true;
  byId("painel-formulario").hidden = true;
  byId("seletor-local").hidden = false;
  byId("instrucao-local").textContent = "Escolha o local clicando no mapa ou mova o mapa com as setas do teclado. Depois, marque o centro.";
  requestAnimationFrame(() => {
    map.invalidateSize();
    byId("mapa").focus();
  });
}

function usarCentroDoMapa() {
  const centro = map.getCenter();
  abrirFormulario(centro);
}

function abrirFormulario(latlng) {
  selectingLocation = false;
  pendingLatLng = latlng;
  byId("seletor-local").hidden = true;
  if (tempMarker) map.removeLayer(tempMarker);
  tempMarker = L.marker(latlng, { icon: iconeAranha(), opacity: 0.75 }).addTo(map);
  byId("ponto-selecionado").textContent = `Ponto selecionado: ${latlng.lat.toFixed(5)}, ${latlng.lng.toFixed(5)}`;
  byId("painel-formulario").hidden = false;
  limparErros();
  if (!idempotencyKey) idempotencyKey = criarChaveTentativa();
  requestAnimationFrame(() => {
    byId("painel-formulario").scrollIntoView({ block: "nearest" });
    byId("descricao").focus();
  });
}

function criarChaveTentativa() {
  return globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}-${Math.random().toString(16).slice(2)}`;
}

function limparErros() {
  byId("erro-descricao").hidden = true;
  byId("erro-descricao").textContent = "";
  byId("erro-testemunha").hidden = true;
  byId("erro-testemunha").textContent = "";
  byId("erro-envio").hidden = true;
  byId("erro-envio").textContent = "";
  byId("descricao").removeAttribute("aria-invalid");
  byId("testemunha").removeAttribute("aria-invalid");
}

function validarFormulario() {
  limparErros();
  const descricao = byId("descricao");
  if (!descricao.value.trim()) {
    byId("erro-descricao").textContent = "Escreva uma descrição antes de publicar.";
    byId("erro-descricao").hidden = false;
    descricao.setAttribute("aria-invalid", "true");
    descricao.focus();
    return false;
  }
  descricao.value = descricao.value.trim();
  return true;
}

function fecharFormulario({ cancelar = true } = {}) {
  byId("painel-formulario").hidden = true;
  byId("form-avistamento").reset();
  if (tempMarker) {
    map.removeLayer(tempMarker);
    tempMarker = null;
  }
  pendingLatLng = null;
  selectingLocation = false;
  byId("seletor-local").hidden = true;
  limparErros();
  if (cancelar) idempotencyKey = null;
  requestAnimationFrame(() => returnFocusElement?.focus());
}

function mostrarPublicacao(texto, oferecerReload = false) {
  byId("aviso-publicacao").hidden = false;
  byId("texto-publicacao").textContent = texto;
  byId("btn-recarregar-feed").hidden = !oferecerReload;
}

async function enviarAvistamento(evento) {
  evento.preventDefault();
  if (!pendingLatLng || !validarFormulario()) return;

  const botao = byId("btn-publicar");
  const textoOriginal = botao.textContent;
  botao.disabled = true;
  botao.textContent = "Registrando…";
  byId("btn-cancelar").disabled = true;

  const corpo = {
    latitude: pendingLatLng.lat,
    longitude: pendingLatLng.lng,
    descricao: byId("descricao").value.trim(),
    testemunha: byId("testemunha").value.trim(),
    idempotency_key: idempotencyKey,
  };

  try {
    const resp = await fetch(API_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(corpo),
    });
    const resultado = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      if (resp.status === 400) {
        const campo = resultado.campo === "descricao" ? "descricao" : null;
        if (campo) {
          byId("erro-descricao").textContent = resultado.mensagem || "Confira a descrição informada.";
          byId("erro-descricao").hidden = false;
          byId("descricao").setAttribute("aria-invalid", "true");
          byId("descricao").focus();
        } else {
          byId("erro-envio").textContent = resultado.mensagem || "Confira os dados e tente novamente.";
          byId("erro-envio").hidden = false;
        }
      } else {
        byId("erro-envio").textContent = "Serviço indisponível. Seus dados e o local foram mantidos; tente novamente.";
        byId("erro-envio").hidden = false;
      }
      return;
    }

    idempotencyKey = null;
    fecharFormulario({ cancelar: false });
    const feedAtualizado = await carregarAvistamentos();
    mostrarPublicacao(
      feedAtualizado ? "Avistamento publicado com sucesso." : "Avistamento publicado. Não foi possível atualizar o feed agora.",
      !feedAtualizado
    );
  } catch (falha) {
    console.error(falha);
    byId("erro-envio").textContent = "Serviço indisponível. Seus dados e o local foram mantidos; tente novamente.";
    byId("erro-envio").hidden = false;
  } finally {
    botao.disabled = false;
    botao.textContent = textoOriginal;
    byId("btn-cancelar").disabled = false;
  }
}

function escapeHtml(valor) {
  const div = document.createElement("div");
  div.textContent = valor ?? "";
  return div.innerHTML;
}

document.addEventListener("DOMContentLoaded", () => {
  iniciarMapa();
  byId("btn-iniciar").addEventListener("click", () => iniciarEscolhaLocal(byId("btn-iniciar")));
  byId("btn-usar-centro").addEventListener("click", usarCentroDoMapa);
  byId("btn-ajustar-local").addEventListener("click", () => iniciarEscolhaLocal(returnFocusElement, true));
  byId("form-avistamento").addEventListener("submit", enviarAvistamento);
  byId("btn-cancelar").addEventListener("click", () => fecharFormulario());
  byId("btn-tentar-feed").addEventListener("click", carregarAvistamentos);
  byId("btn-recarregar-feed").addEventListener("click", async () => {
    const atualizado = await carregarAvistamentos();
    if (atualizado) mostrarPublicacao("Avistamento publicado com sucesso.");
  });
});
