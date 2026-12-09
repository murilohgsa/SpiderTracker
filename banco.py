import os
import sqlite3
from contextlib import contextmanager
from collections import Counter, defaultdict
from datetime import datetime, timedelta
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
        novas_colunas = {
            "idempotency_key": "TEXT",
            "pais": "TEXT",
            "codigo_pais": "TEXT",
            "cidade": "TEXT",
            "local_label": "TEXT",
            "nome_local": "TEXT",
            "grade_lat": "INTEGER",
            "grade_lon": "INTEGER",
        }
        for nome, tipo in novas_colunas.items():
            if nome not in colunas:
                conexao.execute(f"ALTER TABLE avistamentos ADD COLUMN {nome} {tipo}")

        conexao.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_avistamentos_idempotency_key "
            "ON avistamentos(idempotency_key) WHERE idempotency_key IS NOT NULL"
        )
        conexao.execute(
            "UPDATE avistamentos SET grade_lat = CAST(ROUND(latitude * 1000) AS INTEGER), "
            "grade_lon = CAST(ROUND(longitude * 1000) AS INTEGER) "
            "WHERE grade_lat IS NULL OR grade_lon IS NULL"
        )
        conexao.execute(
            """CREATE TABLE IF NOT EXISTS geocode_cache(
                cache_key TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                sucesso INTEGER NOT NULL,
                atualizado_em TEXT NOT NULL
            )"""
        )
        conexao.execute(
            """CREATE TABLE IF NOT EXISTS geocode_throttle(
                id INTEGER PRIMARY KEY CHECK (id = 1),
                proxima_solicitacao REAL NOT NULL
            )"""
        )
        conexao.execute(
            "INSERT OR IGNORE INTO geocode_throttle(id, proxima_solicitacao) VALUES (1, 0)"
        )


def inserir_avistamento(
    latitude, longitude, testemunha, descricao, idempotency_key,
    geodados=None, nome_local=None,
):
    data_hora = datetime.now().strftime("%Y-%m-%d %H:%M")
    geodados = geodados or {}
    grade_lat = int(round(latitude * 1000))
    grade_lon = int(round(longitude * 1000))
    with get_db() as conexao:
        conexao.execute("BEGIN IMMEDIATE")
        existente = conexao.execute(
            "SELECT id, latitude, longitude, testemunha, data_hora, descricao, pais, codigo_pais, cidade, local_label, nome_local "
            "FROM avistamentos WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if existente:
            return dict(existente)

        cursor = conexao.execute(
            """INSERT INTO avistamentos
                (latitude, longitude, testemunha, data_hora, descricao, idempotency_key,
                 pais, codigo_pais, cidade, local_label, nome_local, grade_lat, grade_lon)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                latitude, longitude, testemunha, data_hora, descricao, idempotency_key,
                geodados.get("pais"), geodados.get("codigo_pais"), geodados.get("cidade"),
                geodados.get("local_label"), nome_local, grade_lat, grade_lon,
            ),
        )
        return dict(
            conexao.execute(
                "SELECT id, latitude, longitude, testemunha, data_hora, descricao, pais, codigo_pais, cidade, local_label, nome_local "
                "FROM avistamentos WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        )


def buscarAvistamentos():
    with get_db() as conexao:
        linhas = conexao.execute(
            "SELECT id, latitude, longitude, testemunha, data_hora, descricao, pais, codigo_pais, cidade, local_label, nome_local "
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
            "pais": linha["pais"],
            "codigo_pais": linha["codigo_pais"],
            "cidade": linha["cidade"],
            "local_label": linha["local_label"],
            "nome_local": linha["nome_local"],
        }
        for linha in linhas
    ]


def chave_geocode(latitude, longitude):
    return f"{latitude:.4f}:{longitude:.4f}"


def buscar_geocode_cache(cache_key):
    with get_db() as conexao:
        linha = conexao.execute(
            "SELECT payload_json, sucesso FROM geocode_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
    if not linha:
        return None
    registro = dict(linha)
    if not registro["sucesso"]:
        # Retenta respostas negativas depois de 10 min para cobrir indisponibilidades temporárias.
        with get_db() as conexao:
            cache = conexao.execute(
                "SELECT atualizado_em FROM geocode_cache WHERE cache_key = ?", (cache_key,)
            ).fetchone()
            if cache and datetime.now() - datetime.fromisoformat(cache["atualizado_em"]) > timedelta(minutes=10):
                conexao.execute("DELETE FROM geocode_cache WHERE cache_key = ?", (cache_key,))
                return None
    return registro


def salvar_geocode_cache(cache_key, payload_json, sucesso):
    with get_db() as conexao:
        conexao.execute(
            """INSERT INTO geocode_cache(cache_key, payload_json, sucesso, atualizado_em)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(cache_key) DO UPDATE SET
                 payload_json = excluded.payload_json,
                 sucesso = excluded.sucesso,
                 atualizado_em = excluded.atualizado_em""",
            (cache_key, payload_json, int(sucesso), datetime.now().isoformat(timespec="seconds")),
        )


def reservar_intervalo_geocode(intervalo=1.1, espera_maxima=2):
    """Reserva um slot global (entre workers) para respeitar o limite do serviço."""
    import time

    with get_db() as conexao:
        conexao.execute("BEGIN IMMEDIATE")
        linha = conexao.execute(
            "SELECT proxima_solicitacao FROM geocode_throttle WHERE id = 1"
        ).fetchone()
        agora = time.time()
        slot = max(agora, linha["proxima_solicitacao"] if linha else agora)
        espera = max(0, slot - agora)
        if espera > espera_maxima:
            return None
        conexao.execute(
            "UPDATE geocode_throttle SET proxima_solicitacao = ? WHERE id = 1",
            (slot + intervalo,),
        )
    return espera


def buscar_estatisticas_pais():
    with get_db() as conexao:
        linhas = conexao.execute(
            """SELECT COALESCE(NULLIF(TRIM(pais), ''), 'Localização não identificada') AS pais,
                      COUNT(*) AS quantidade
               FROM avistamentos
               GROUP BY COALESCE(NULLIF(TRIM(pais), ''), 'Localização não identificada')
               ORDER BY quantidade DESC, pais COLLATE NOCASE ASC"""
        ).fetchall()
    return [dict(linha) for linha in linhas]


def buscar_locais_populares(limite=10):
    with get_db() as conexao:
        linhas = conexao.execute(
            """SELECT grade_lat, grade_lon, codigo_pais, cidade, pais,
                      local_label, nome_local
               FROM avistamentos ORDER BY id"""
        ).fetchall()

    grupos = defaultdict(lambda: {"quantidade": 0, "rótulos": Counter(), "cidade": None, "pais": None})
    for linha in linhas:
        cidade = linha["cidade"]
        pais = linha["pais"]
        nome_local = linha["nome_local"]
        rotulo = nome_local or linha["local_label"] or cidade or pais
        if cidade or pais:
            chave = (linha["grade_lat"], linha["grade_lon"], linha["codigo_pais"] or pais or "")
        elif nome_local:
            chave = ("nome", nome_local.casefold())
        else:
            chave = ("não identificado",)

        grupo = grupos[chave]
        grupo["quantidade"] += 1
        if rotulo:
            grupo["rótulos"][rotulo] += 1
        grupo["cidade"] = grupo["cidade"] or cidade
        grupo["pais"] = grupo["pais"] or pais

    locais = []
    for grupo in grupos.values():
        nome = grupo["rótulos"].most_common(1)[0][0] if grupo["rótulos"] else None
        cidade, pais = grupo["cidade"], grupo["pais"]
        partes = []
        if nome and nome not in (cidade, pais):
            partes.append(nome)
        if cidade and cidade not in partes:
            partes.append(cidade)
        if pais and pais not in partes:
            partes.append(pais)
        local = ", ".join(partes) or "Localização não identificada"
        locais.append({
            "local": local,
            "cidade": cidade,
            "pais": pais,
            "quantidade": grupo["quantidade"],
        })

    return sorted(locais, key=lambda item: (-item["quantidade"], item["local"].casefold()))[:limite]


def apagar_avistamento(avistamento_id):
    with get_db() as conexao:
        conexao.execute("BEGIN IMMEDIATE")
        linha = conexao.execute(
            "SELECT latitude, longitude FROM avistamentos WHERE id = ?",
            (avistamento_id,),
        ).fetchone()
        if not linha:
            return False

        cache_key = chave_geocode(linha["latitude"], linha["longitude"])
        conexao.execute("DELETE FROM avistamentos WHERE id = ?", (avistamento_id,))
        coordenadas_restantes = conexao.execute(
            "SELECT latitude, longitude FROM avistamentos"
        ).fetchall()
        cache_compartilhado = any(
            chave_geocode(registro["latitude"], registro["longitude"]) == cache_key
            for registro in coordenadas_restantes
        )
        if not cache_compartilhado:
            conexao.execute("DELETE FROM geocode_cache WHERE cache_key = ?", (cache_key,))
        return True
