import math
import sqlite3

from flask import Flask, jsonify, render_template, request

import banco


app = Flask(__name__)
banco.criarTabela()


def resposta_erro(mensagem, codigo, campo=None):
    erro = {"mensagem": mensagem}
    if campo:
        erro["campo"] = campo
    return jsonify(erro), codigo


@app.route("/")
def index():
    return render_template("index.html")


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
        avistamento = banco.inserir_avistamento(
            coordenadas[0], coordenadas[1], testemunha, descricao, idempotency_key.strip()
        )
    except sqlite3.Error:
        app.logger.exception("Falha ao salvar avistamento")
        return resposta_erro("Serviço indisponível para registrar o avistamento.", 503)

    avistamento["testemunha"] = avistamento["testemunha"].strip() or "Anônimo"
    return jsonify({"mensagem": "Avistamento salvo!", "avistamento": avistamento}), 201


if __name__ == "__main__":
    app.run()
