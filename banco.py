import sqlite3
from datetime import datetime

def get_db():
    conexao = sqlite3.connect("avistamentos.db")
    return conexao 
def criarTabela():
    conexao = get_db()
    cursor = conexao.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS avistamentos(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            testemunha TEXT NOT NULL,
            data_hora TEXT NOT NULL,
            descricao TEXT NOT NULL
        )
    """)
    conexao.commit()
    conexao.close()

def inserir_avistamento(latitude, longitude, testemunha, descricao):
    conexao = get_db()
    cursor = conexao.cursor()

    data_hora = datetime.now().strftime("%Y-%m-%d %H:%M")

    cursor.execute("""
        INSERT INTO avistamentos (latitude, longitude, testemunha, data_hora, descricao)
        VALUES (?, ?, ?, ?, ?)
    """, (latitude, longitude, testemunha, data_hora, descricao))

    conexao.commit()
    id_inserido = cursor.lastrowid
    conexao.close()
    return id_inserido

def buscarAvistamentos():
    conexao = get_db()
    cursor = conexao.cursor()

    cursor.execute("SELECT id, latitude, longitude, testemunha, data_hora, descricao FROM avistamentos")
    linhas = cursor.fetchall()
    conexao.close()

    avistamentos = []
    for linha in linhas:
        avistamentos.append({
            "id": linha[0],
            "latitude": linha[1],
            "longitude": linha[2],
            "testemunha": linha[3],
            "data_hora": linha[4],
            "descricao": linha[5]
        })
    return avistamentos

