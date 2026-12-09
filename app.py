import json
import hmac
import math
import os
import sqlite3
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import Flask, jsonify, render_template, request

import banco


app = Flask(__name__)
app.config["SPIDERTRACKER_DELETE_TOKEN"] = os.environ.get("SPIDERTRACKER_DELETE_TOKEN", "")
banco.criarTabela()


def resposta_erro(mensagem, codigo, campo=None):
    erro = {"mensagem": mensagem}
    if campo:
        erro["campo"] = campo
    return jsonify(erro), codigo


@app.route("/")
def index():
    return render_template(
        "index.html",
        exclusao_disponivel=bool(app.config["SPIDERTRACKER_DELETE_TOKEN"]),
    )


@app.route("/api/avistamentos", methods=["GET"])
def pegaAvistamentos():
    try:
        dados = banco.buscarAvistamentos()
    except sqlite3.Error:
        app.logger.exception("Falha ao carregar avistamentos")
        return resposta_erro("Não foi possível carregar os avistamentos", 503)

    for avistamento in dados:
        avistamento["testemunha"] = avistamento["testemunha"].strip() or "Anônimo"
    return jsonify(dados)


@app.route("/api/estatisticas", methods=["GET"])
def pegaEstatisticas():
    try:
        return jsonify({
            "paises": banco.buscar_estatisticas_pais(),
            "locais": banco.buscar_locais_populares(),
        })
    except sqlite3.Error:
        app.logger.exception("Falha ao carregar estatísticas")
        return resposta_erro("Não foi possível carregar as estatísticas", 503)


def montar_localizacao_geocode(dados):
    endereco = dados.get("address") or {}
    pais = endereco.get("country")
    cidade = (
        endereco.get("city")
        or endereco.get("town")
        or endereco.get("village")
        or endereco.get("municipality")
    )
    codigo_pais = endereco.get("country_code")
    rua = endereco.get("road")
    numero = endereco.get("house_number")
    trecho_rua = " ".join(parte for parte in (rua, numero) if parte)

    partes = []
    if trecho_rua:
        partes.append(trecho_rua)
    if cidade and cidade not in partes:
        partes.append(cidade)
    if pais and pais not in partes:
        partes.append(pais)

    return {
        "identificado": bool(pais or cidade),
        "pais": pais,
        "codigo_pais": codigo_pais.upper() if codigo_pais else None,
        "cidade": cidade,
        "local_label": ", ".join(partes) if partes else None,
    }


def geocodificar_reverso(latitude, longitude):
    cache_key = banco.chave_geocode(latitude, longitude)
    cache = banco.buscar_geocode_cache(cache_key)
    if cache:
        return json.loads(cache["payload_json"])

    base_url = os.environ.get(
        "NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org/reverse"
    ).rstrip("/")
    parametros = urlencode({
        "format": "jsonv2",
        "lat": f"{latitude:.6f}",
        "lon": f"{longitude:.6f}",
        "zoom": 18,
        "addressdetails": 1,
    })
    requisicao = Request(
        f"{base_url}?{parametros}",
        headers={
            "User-Agent": os.environ.get(
                "NOMINATIM_USER_AGENT",
                "SpiderTracker/1.0 (+https://github.com/murilohgsa/SpiderTracker)",
            ),
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        },
    )
    resposta_local = {
        "identificado": False,
        "pais": None,
        "codigo_pais": None,
        "cidade": None,
        "local_label": None,
    }

    cachear_resposta = True
    try:
        espera = banco.reservar_intervalo_geocode(1.1)
        if espera is None:
            # Não cria fila longa quando há muitos pontos novos; o relato segue
            # sem geocodificação e pode ser tentado novamente mais tarde.
            return resposta_local
        if espera:
            time.sleep(espera)
        with urlopen(requisicao, timeout=4) as resposta:
            resultado = json.loads(resposta.read().decode("utf-8"))
        if not isinstance(resultado, dict):
            raise ValueError("Resposta inesperada do serviço de localização")
        resposta_local = montar_localizacao_geocode(resultado)
    except (HTTPError, URLError, TimeoutError, ValueError, OSError) as falha:
        app.logger.info("Geocodificação reversa indisponível: %s", falha)
    except sqlite3.Error:
        app.logger.exception("Falha ao consultar cache/limite de geocodificação")
        cachear_resposta = False

    try:
        if cachear_resposta:
            banco.salvar_geocode_cache(
                cache_key,
                json.dumps(resposta_local, ensure_ascii=False),
                bool(resposta_local["local_label"]),
            )
    except sqlite3.Error:
        app.logger.exception("Falha ao salvar cache de geocodificação")
    return resposta_local


@app.route("/api/localizacao", methods=["GET"])
def obterLocalizacao():
    coordenadas = []
    for campo, minimo, maximo in (("lat", -90, 90), ("lon", -180, 180)):
        try:
            valor = float(request.args.get(campo, ""))
        except (TypeError, ValueError):
            return resposta_erro("Coordenadas inválidas.", 400, campo)
        if not math.isfinite(valor) or not minimo <= valor <= maximo:
            return resposta_erro("Coordenadas inválidas.", 400, campo)
        coordenadas.append(valor)

    try:
        localizacao = geocodificar_reverso(*coordenadas)
    except sqlite3.Error:
        app.logger.exception("Falha ao obter localização aproximada")
        localizacao = {
            "identificado": False, "pais": None, "codigo_pais": None,
            "cidade": None, "local_label": None,
        }
    return jsonify({**localizacao, "latitude": coordenadas[0], "longitude": coordenadas[1]})


@app.route("/api/avistamentos", methods=["POST"])
def publicaAvistamentos():
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return resposta_erro("Envie os dados do avistamento em JSON.", 400)

    descricao = dados.get("descricao")
    if not isinstance(descricao, str) or not descricao.strip():
        return resposta_erro("Informe uma descrição do avistamento.", 400, "descricao")
    descricao = descricao.strip()

    testemunha = dados.get("testemunha", "")
    if not isinstance(testemunha, str):
        return resposta_erro("O nome precisa ser um texto.", 400, "testemunha")
    testemunha = testemunha.strip()

    nome_local = dados.get("nome_local", "")
    if not isinstance(nome_local, str):
        return resposta_erro("O nome do local precisa ser um texto.", 400, "nome_local")
    nome_local = nome_local.strip()[:150] or None

    idempotency_key = dados.get("idempotency_key")
    if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 100:
        return resposta_erro("Não foi possível identificar esta tentativa. Reabra o formulário e tente novamente.", 400)

    coordenadas = []
    for campo, minimo, maximo in (("latitude", -90, 90), ("longitude", -180, 180)):
        valor = dados.get(campo)
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            return resposta_erro("Selecione um local válido no mapa.", 400, campo)
        valor = float(valor)
        if not math.isfinite(valor) or not minimo <= valor <= maximo:
            return resposta_erro("Selecione um local válido no mapa.", 400, campo)
        coordenadas.append(valor)

    try:
        cache = banco.buscar_geocode_cache(banco.chave_geocode(*coordenadas))
        geodados = json.loads(cache["payload_json"]) if cache and cache["sucesso"] else None
        avistamento = banco.inserir_avistamento(
            coordenadas[0], coordenadas[1], testemunha, descricao, idempotency_key.strip(),
            geodados=geodados, nome_local=nome_local,
        )
    except (sqlite3.Error, ValueError):
        app.logger.exception("Falha ao salvar avistamento")
        return resposta_erro("Serviço indisponível para registrar o avistamento.", 503)

    avistamento["testemunha"] = avistamento["testemunha"].strip() or "Anônimo"
    return jsonify({"mensagem": "Avistamento salvo!", "avistamento": avistamento}), 201


@app.route("/api/avistamentos/<int:avistamento_id>", methods=["DELETE"])
def apagaAvistamento(avistamento_id):
    token_configurado = app.config["SPIDERTRACKER_DELETE_TOKEN"]
    if not token_configurado:
        return resposta_erro("A exclusão administrativa não está habilitada neste servidor.", 503)

    token_recebido = request.headers.get("X-Admin-Token", "")
    if not hmac.compare_digest(token_recebido, token_configurado):
        return resposta_erro("Chave administrativa inválida.", 403)

    try:
        apagado = banco.apagar_avistamento(avistamento_id)
    except sqlite3.Error:
        app.logger.exception("Falha ao apagar avistamento %s", avistamento_id)
        return resposta_erro("Não foi possível apagar o avistamento.", 503)

    if not apagado:
        return resposta_erro("Avistamento não encontrado.", 404)
    return jsonify({"mensagem": "Avistamento apagado."})


if __name__ == "__main__":
    app.run()
