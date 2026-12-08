import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path


DB_PATH = Path(os.environ.get("SPIDERTRACKER_DB_PATH", Path(__file__).with_name("avistamentos.db")))


@contextmanager
def get_db():
    conexao = sqlite3.connect(DB_PATH, timeout=10)
    conexao.row_factory = sqlite3.Row
    try:
        yield conexao
        conexao.commit()
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def criarTabela():
    with get_db() as conexao:
        conexao.execute(
            """CREATE TABLE IF NOT EXISTS avistamentos(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                testemunha TEXT NOT NULL,
                data_hora TEXT NOT NULL,
                descricao TEXT NOT NULL
            )"""
        )
        colunas = {linha["name"] for linha in conexao.execute("PRAGMA table_info(avistamentos)")}
        if "idempotency_key" not in colunas:
            conexao.execute("ALTER TABLE avistamentos ADD COLUMN idempotency_key TEXT")
        conexao.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_avistamentos_idempotency_key "
            "ON avistamentos(idempotency_key) WHERE idempotency_key IS NOT NULL"
        )


def inserir_avistamento(latitude, longitude, testemunha, descricao, idempotency_key):
    data_hora = datetime.now().strftime("%Y-%m-%d %H:%M")
    with get_db() as conexao:
        conexao.execute("BEGIN IMMEDIATE")
        existente = conexao.execute(
            "SELECT id, latitude, longitude, testemunha, data_hora, descricao "
            "FROM avistamentos WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if existente:
            return dict(existente)

        cursor = conexao.execute(
            """INSERT INTO avistamentos
                (latitude, longitude, testemunha, data_hora, descricao, idempotency_key)
                VALUES (?, ?, ?, ?, ?, ?)""",
            (latitude, longitude, testemunha, data_hora, descricao, idempotency_key),
        )
        return dict(
            conexao.execute(
                "SELECT id, latitude, longitude, testemunha, data_hora, descricao "
                "FROM avistamentos WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        )


def buscarAvistamentos():
    with get_db() as conexao:
        linhas = conexao.execute(
            "SELECT id, latitude, longitude, testemunha, data_hora, descricao "
            "FROM avistamentos ORDER BY data_hora DESC, id DESC"
        ).fetchall()

    return [
        {
            "id": linha["id"],
            "latitude": linha["latitude"],
            "longitude": linha["longitude"],
            "testemunha": linha["testemunha"],
            "data_hora": linha["data_hora"],
            "descricao": linha["descricao"],
        }
        for linha in linhas
    ]
