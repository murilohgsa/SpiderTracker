from flask import Flask, request, jsonify, render_template
import banco
app = Flask(__name__)

banco.criarTabela()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/avistamentos', methods=['GET'])
def pegaAvistamentos():
    dados = banco.buscarAvistamentos()
    return jsonify(dados)

@app.route('/api/avistamentos', methods=['POST'])
def publicaAvistamentos():
    dados = request.json
    latitude = dados.get('latitude')
    longitude = dados.get('longitude')
    descricao = dados.get('descricao')
    testemunha = dados.get('testemunha', 'Anônimo')

    novo_id = banco.inserir_avistamento(latitude, longitude, testemunha, descricao)

    return jsonify({"mensagem": "Avistamento salvo!", "id": novo_id}), 201

if __name__ == '__main__':
    app.run(debug=True)