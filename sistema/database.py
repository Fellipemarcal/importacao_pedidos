"""
Camada de banco de dados (SQLite) para o Portal de Pedidos.
Guarda os itens de pedido importados da planilha (formato real de formulário
de pedido) e controla o status de cada um.
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime

DB_PATH = "pedidos.db"


def init_db():
    """Cria a tabela de pedidos se ainda não existir, e migra colunas novas
    em bancos já existentes (sem precisar apagar o pedidos.db)."""
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pedidos (
                id INTEGER PRIMARY KEY,
                codigo_pedido TEXT,
                cliente TEXT NOT NULL,
                cnpj_cpf TEXT,
                cidade TEXT,
                uf TEXT,
                representante TEXT,
                categoria TEXT,
                codigo_produto TEXT NOT NULL,
                descricao_produto TEXT,
                codigo_barras TEXT,
                caixa_embarque REAL,
                quantidade REAL NOT NULL,
                quantidade_caixas REAL,
                valor_unitario REAL,
                valor_total REAL,
                desconto_promocional REAL,
                valor_final REAL,
                data_pedido TEXT,
                observacoes TEXT,
                vendedor TEXT,
                cond_pagamento TEXT,
                transportadora TEXT,
                tipo_frete TEXT DEFAULT 'CIF',
                redespacho TEXT DEFAULT 'Não',
                redespacho_por_conta_de TEXT DEFAULT 'Destinatário',
                nr_pedido_cliente TEXT,
                prc_tabela REAL,
                dif_percentual REAL,
                operacao TEXT DEFAULT 'Venda',
                status TEXT NOT NULL DEFAULT 'pendente',   -- pendente | processado | erro
                erro_mensagem TEXT,
                importado_em TEXT NOT NULL,
                processado_em TEXT,
                arquivo_origem TEXT,
                aba_origem TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS contadores (
                nome TEXT PRIMARY KEY,
                valor INTEGER NOT NULL
            )
        """)
        conn.commit()
        _migrar_colunas_novas(conn)


def _migrar_colunas_novas(conn):
    """Adiciona colunas que possam faltar em bancos criados com uma versão
    anterior do schema (evita ter que apagar o pedidos.db a cada atualização)."""
    colunas_existentes = {row["name"] for row in conn.execute("PRAGMA table_info(pedidos)")}
    colunas_novas = {
        "observacoes": "TEXT",
        "vendedor": "TEXT",
        "cond_pagamento": "TEXT",
        "transportadora": "TEXT",
        "tipo_frete": "TEXT DEFAULT 'CIF'",
        "redespacho": "TEXT DEFAULT 'Não'",
        "redespacho_por_conta_de": "TEXT DEFAULT 'Destinatário'",
        "nr_pedido_cliente": "TEXT",
        "prc_tabela": "REAL",
        "dif_percentual": "REAL",
        "operacao": "TEXT DEFAULT 'Venda'",
        "grupo_pedido": "TEXT",
        "ie": "TEXT",
        "endereco": "TEXT",
        "bairro": "TEXT",
        "cep": "TEXT",
        "filial": "TEXT",
        "hash_conteudo": "TEXT",
    }
    for coluna, tipo in colunas_novas.items():
        if coluna not in colunas_existentes:
            conn.execute(f"ALTER TABLE pedidos ADD COLUMN {coluna} {tipo}")
    conn.commit()


@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


CAMPOS_PEDIDO = [
    "codigo_pedido", "cliente", "cnpj_cpf", "ie", "endereco", "bairro", "cep",
    "cidade", "uf", "representante",
    "vendedor", "categoria", "codigo_produto", "descricao_produto", "codigo_barras",
    "caixa_embarque", "quantidade", "quantidade_caixas", "valor_unitario",
    "valor_total", "desconto_promocional", "valor_final", "data_pedido",
    "arquivo_origem", "aba_origem", "grupo_pedido", "filial", "hash_conteudo",
]


def inserir_pedido(pedido: dict, status: str = "pendente"):
    with get_connection() as conn:
        colunas = ", ".join(CAMPOS_PEDIDO)
        placeholders = ", ".join(["?"] * len(CAMPOS_PEDIDO))
        valores = [pedido.get(campo) for campo in CAMPOS_PEDIDO]
        conn.execute(
            f"""INSERT INTO pedidos ({colunas}, status, importado_em)
                VALUES ({placeholders}, ?, ?)""",
            valores + [status, datetime.utcnow().isoformat()],
        )
        conn.commit()


def listar_pendentes():
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM pedidos WHERE status = 'pendente' ORDER BY id ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def buscar_pedido(pedido_id: int):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM pedidos WHERE id = ?", (pedido_id,)
        ).fetchone()
        return dict(row) if row else None


def marcar_processado(pedido_id: int):
    with get_connection() as conn:
        conn.execute(
            "UPDATE pedidos SET status = 'processado', processado_em = ? WHERE id = ?",
            (datetime.utcnow().isoformat(), pedido_id),
        )
        conn.commit()


def marcar_erro(pedido_id: int, mensagem: str):
    with get_connection() as conn:
        conn.execute(
            "UPDATE pedidos SET status = 'erro', erro_mensagem = ? WHERE id = ?",
            (mensagem, pedido_id),
        )
        conn.commit()


def atualizar_observacoes(pedido_id: int, observacoes: str):
    with get_connection() as conn:
        conn.execute(
            "UPDATE pedidos SET observacoes = ? WHERE id = ?",
            (observacoes, pedido_id),
        )
        conn.commit()


def atualizar_observacoes_grupo(grupo_pedido: str, observacoes: str) -> int:
    """Aplica a observação a TODOS os itens do mesmo pedido/planilha (mesmo
    grupo_pedido). Retorna quantos itens foram atualizados."""
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE pedidos SET observacoes = ? WHERE grupo_pedido = ?",
            (observacoes, grupo_pedido),
        )
        conn.commit()
        return cursor.rowcount


CAMPOS_DETALHES = [
    "vendedor", "cond_pagamento", "transportadora", "tipo_frete",
    "redespacho", "redespacho_por_conta_de", "nr_pedido_cliente",
    "prc_tabela", "dif_percentual", "operacao",
]

# Campos que são "do pedido inteiro" (cabeçalho) — ao editar em qualquer item,
# aplicam-se a todos os itens da mesma planilha/aba (mesmo grupo_pedido).
CAMPOS_DETALHES_NIVEL_PEDIDO = [
    "vendedor", "cond_pagamento", "transportadora", "tipo_frete",
    "redespacho", "redespacho_por_conta_de", "nr_pedido_cliente",
]


def atualizar_detalhes(pedido_id: int, detalhes: dict):
    """Atualiza em lote os campos extras usados pelo sistema do fornecedor
    (vendedor, cond. pagamento, transportadora, tipo de frete, redespacho,
    nr. pedido do cliente, preço de tabela, diferença % e operação)."""
    campos_validos = {k: v for k, v in detalhes.items() if k in CAMPOS_DETALHES}
    if not campos_validos:
        return
    with get_connection() as conn:
        set_clause = ", ".join(f"{campo} = ?" for campo in campos_validos)
        valores = list(campos_validos.values()) + [pedido_id]
        conn.execute(f"UPDATE pedidos SET {set_clause} WHERE id = ?", valores)
        conn.commit()


def atualizar_detalhes_grupo(grupo_pedido: str, detalhes: dict) -> int:
    """Atualiza os campos de nível 'pedido inteiro' (vendedor, cond. pagamento,
    transportadora, tipo de frete, redespacho, nr. pedido cliente) em TODOS os
    itens do mesmo pedido/planilha (mesmo grupo_pedido) de uma vez.
    Retorna quantos itens foram atualizados."""
    campos_validos = {k: v for k, v in detalhes.items() if k in CAMPOS_DETALHES_NIVEL_PEDIDO}
    if not campos_validos:
        return 0
    with get_connection() as conn:
        set_clause = ", ".join(f"{campo} = ?" for campo in campos_validos)
        valores = list(campos_validos.values()) + [grupo_pedido]
        cursor = conn.execute(
            f"UPDATE pedidos SET {set_clause} WHERE grupo_pedido = ?", valores
        )
        conn.commit()
        return cursor.rowcount


def _filtros_itens(status=None, busca=None, codigo_pedido=None):
    """Monta o WHERE dos filtros da lista de itens."""
    cond, args = [], []
    if status:
        cond.append("status = ?"); args.append(status)
    if codigo_pedido:
        cond.append("codigo_pedido = ?"); args.append(codigo_pedido)
    if busca:
        like = f"%{busca.strip()}%"
        cond.append("(cliente LIKE ? OR codigo_pedido LIKE ? OR codigo_produto LIKE ? "
                    "OR descricao_produto LIKE ? OR filial LIKE ?)")
        args += [like] * 5
    return (" WHERE " + " AND ".join(cond)) if cond else "", args


def listar_todos(limit: int = 200, offset: int = 0, status: str = None,
                 busca: str = None, codigo_pedido: str = None):
    where, args = _filtros_itens(status, busca, codigo_pedido)
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM pedidos{where} ORDER BY id DESC LIMIT ? OFFSET ?",
            args + [limit, offset],
        ).fetchall()
        return [dict(r) for r in rows]


def contar_todos(status: str = None, busca: str = None, codigo_pedido: str = None) -> int:
    where, args = _filtros_itens(status, busca, codigo_pedido)
    with get_connection() as conn:
        return conn.execute(f"SELECT COUNT(*) as total FROM pedidos{where}", args).fetchone()["total"]


def resumo_status():
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) as total FROM pedidos GROUP BY status"
        ).fetchall()
        return {r["status"]: r["total"] for r in rows}


def valor_total_por_status(status: str = "pendente") -> float:
    """
    Soma o valor dos pedidos de um status (usa valor_final; se ausente, cai
    para valor_total; se ambos ausentes, considera 0 para aquele item).
    """
    with get_connection() as conn:
        row = conn.execute(
            """SELECT SUM(COALESCE(valor_final, valor_total, 0)) as soma
               FROM pedidos WHERE status = ?""",
            (status,),
        ).fetchone()
        return row["soma"] or 0.0


def limpar_fila(escopo: str = "pendente") -> int:
    """
    Remove pedidos do banco. escopo:
      - "pendente" (padrão): apaga só os pendentes (não mexe no histórico processado/erro)
      - "todos": apaga tudo (reseta a fila inteira)
    Retorna quantos registros foram removidos.

    Se, depois da remoção, a tabela ficar completamente vazia, o contador de ID
    é reiniciado — o próximo pedido importado volta a começar em #1.
    """
    with get_connection() as conn:
        if escopo == "todos":
            total = conn.execute("SELECT COUNT(*) as total FROM pedidos").fetchone()["total"]
            conn.execute("DELETE FROM pedidos")
        else:
            total = conn.execute(
                "SELECT COUNT(*) as total FROM pedidos WHERE status = 'pendente'"
            ).fetchone()["total"]
            conn.execute("DELETE FROM pedidos WHERE status = 'pendente'")

        restantes = conn.execute("SELECT COUNT(*) as total FROM pedidos").fetchone()["total"]
        if restantes == 0:
            # Tabela vazia: reinicia o contador de autoincremento, se existir
            # (bancos criados com uma versão anterior do schema tinham AUTOINCREMENT;
            # bancos novos não têm essa tabela, e tudo bem, o reset já acontece sozinho).
            try:
                conn.execute("DELETE FROM sqlite_sequence WHERE name = 'pedidos'")
            except sqlite3.OperationalError:
                pass

        conn.commit()
        return total


def excluir_item(pedido_id: int):
    """Exclui um item (linha) de pedido. Retorna o status do item excluído, ou None se não existir."""
    with get_connection() as conn:
        row = conn.execute("SELECT status FROM pedidos WHERE id = ?", (pedido_id,)).fetchone()
        if not row:
            return None
        conn.execute("DELETE FROM pedidos WHERE id = ?", (pedido_id,))
        conn.commit()
        return row["status"]


def excluir_grupo(grupo_pedido: str) -> int:
    """Exclui um pedido inteiro (todos os itens do grupo). Retorna quantos itens foram removidos."""
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM pedidos WHERE grupo_pedido = ?", (grupo_pedido,))
        conn.commit()
        return cur.rowcount


def _filtros_grupos(status=None, busca=None, filial=None):
    cond, args = ["grupo_pedido IS NOT NULL"], []
    if filial:
        cond.append("filial = ?"); args.append(filial)
    if busca:
        like = f"%{busca.strip()}%"
        cond.append("(cliente LIKE ? OR codigo_pedido LIKE ? OR cnpj_cpf LIKE ? OR vendedor LIKE ?)")
        args += [like] * 4
    having = ""
    if status == "pendente":
        having = " HAVING SUM(CASE WHEN status = 'pendente' THEN 1 ELSE 0 END) > 0"
    elif status == "processado":
        having = " HAVING SUM(CASE WHEN status = 'processado' THEN 1 ELSE 0 END) > 0"
    elif status == "erro":
        having = " HAVING SUM(CASE WHEN status = 'erro' THEN 1 ELSE 0 END) > 0"
    return " WHERE " + " AND ".join(cond), args, having


def listar_grupos(limit: int = 30, offset: int = 0, status: str = None,
                  busca: str = None, filial: str = None):
    """
    Lista os pedidos AGRUPADOS por planilha enviada (grupo_pedido), do mais
    recente para o mais antigo, com código, filial, cliente, nº de itens,
    valor total e contagem por status. Aceita filtros por status, filial e
    busca (cliente, código do pedido, CNPJ, vendedor).
    """
    where, args, having = _filtros_grupos(status, busca, filial)
    with get_connection() as conn:
        rows = conn.execute(f"""
            SELECT
                grupo_pedido,
                MAX(codigo_pedido) as codigo_pedido,
                MAX(filial) as filial,
                cliente,
                cnpj_cpf,
                ie,
                endereco,
                bairro,
                cep,
                cidade,
                uf,
                vendedor,
                data_pedido,
                arquivo_origem,
                aba_origem,
                COUNT(*) as itens,
                SUM(COALESCE(valor_final, valor_total, 0)) as valor_total,
                SUM(CASE WHEN status = 'pendente' THEN 1 ELSE 0 END) as pendentes,
                SUM(CASE WHEN status = 'processado' THEN 1 ELSE 0 END) as processados,
                SUM(CASE WHEN status = 'erro' THEN 1 ELSE 0 END) as com_erro,
                MIN(importado_em) as importado_em,
                MAX(cond_pagamento) as cond_pagamento
            FROM pedidos{where}
            GROUP BY grupo_pedido{having}
            ORDER BY importado_em DESC
            LIMIT ? OFFSET ?
        """, args + [limit, offset]).fetchall()
        return [dict(r) for r in rows]


def contar_grupos(status: str = None, busca: str = None, filial: str = None) -> int:
    where, args, having = _filtros_grupos(status, busca, filial)
    with get_connection() as conn:
        row = conn.execute(
            f"SELECT COUNT(*) as total FROM (SELECT 1 FROM pedidos{where} GROUP BY grupo_pedido{having})",
            args,
        ).fetchone()
        return row["total"]


def listar_itens_grupo(grupo_pedido: str):
    """Todos os itens de um pedido/planilha específico, na ordem em que foram importados."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM pedidos WHERE grupo_pedido = ? ORDER BY id ASC",
            (grupo_pedido,),
        ).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Visão "pedido com itens" (API v2): cada planilha/aba = 1 pedido, N itens
# ---------------------------------------------------------------------------

CAMPOS_CABECALHO_PEDIDO = [
    "codigo_pedido", "filial", "cliente", "cnpj_cpf", "ie", "endereco", "bairro", "cep",
    "cidade", "uf", "representante", "vendedor", "data_pedido", "observacoes",
    "cond_pagamento", "transportadora", "tipo_frete", "redespacho",
    "redespacho_por_conta_de", "nr_pedido_cliente", "operacao",
]

CAMPOS_ITEM = [
    "id", "categoria", "codigo_produto", "descricao_produto", "codigo_barras",
    "caixa_embarque", "quantidade", "quantidade_caixas", "valor_unitario",
    "valor_total", "desconto_promocional", "valor_final", "prc_tabela",
    "dif_percentual",
]


def _montar_pedido(itens: list) -> dict:
    primeiro = itens[0]
    pedido = {"grupo_pedido": primeiro["grupo_pedido"]}
    for campo in CAMPOS_CABECALHO_PEDIDO:
        pedido[campo] = primeiro.get(campo)
    pedido["status"] = primeiro["status"]
    pedido["importado_em"] = primeiro["importado_em"]
    pedido["total_itens"] = len(itens)
    pedido["valor_total"] = round(
        sum((i.get("valor_final") if i.get("valor_final") is not None else (i.get("valor_total") or 0)) for i in itens), 2
    )
    pedido["itens"] = [{c: i.get(c) for c in CAMPOS_ITEM} for i in itens]
    return pedido


def listar_pedidos_pendentes_agrupados() -> list:
    """Pedidos (1 por grupo_pedido) com todos os itens aninhados. Só traz
    pedidos cujos itens ainda estão pendentes."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM pedidos WHERE status = 'pendente' AND grupo_pedido IS NOT NULL "
            "ORDER BY importado_em ASC, id ASC"
        ).fetchall()
    grupos = {}
    for r in rows:
        grupos.setdefault(r["grupo_pedido"], []).append(dict(r))
    return [_montar_pedido(itens) for itens in grupos.values()]


def buscar_pedido_agrupado(grupo_pedido: str):
    itens = listar_itens_grupo(grupo_pedido)
    return _montar_pedido(itens) if itens else None


def marcar_grupo_processado(grupo_pedido: str) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE pedidos SET status = 'processado', processado_em = ?, erro_mensagem = NULL "
            "WHERE grupo_pedido = ?",
            (datetime.utcnow().isoformat(), grupo_pedido),
        )
        conn.commit()
        return cur.rowcount


def marcar_grupo_erro(grupo_pedido: str, mensagem: str) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE pedidos SET status = 'erro', erro_mensagem = ? WHERE grupo_pedido = ?",
            (mensagem, grupo_pedido),
        )
        conn.commit()
        return cur.rowcount


# ---------------------------------------------------------------------------
# Código do pedido (contador persistente) e detecção de duplicidade
# ---------------------------------------------------------------------------

def proximo_codigo_pedido(prefixo: str = "PED") -> str:
    """Gera o próximo código de pedido (PED-000001, PED-000002...).
    O contador fica na tabela 'contadores' e NUNCA é reiniciado, nem quando a
    fila é limpa — assim um código não é reutilizado para outro pedido."""
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT valor FROM contadores WHERE nome = 'pedido'").fetchone()
        novo = (row["valor"] if row else 0) + 1
        conn.execute(
            "INSERT INTO contadores (nome, valor) VALUES ('pedido', ?) "
            "ON CONFLICT(nome) DO UPDATE SET valor = excluded.valor",
            (novo,),
        )
        conn.commit()
    return f"{prefixo}-{novo:06d}"


def buscar_duplicado(hash_conteudo: str):
    """Procura um pedido já importado com o mesmo conteúdo. Pedidos que
    terminaram em 'erro' não contam (podem ser reenviados)."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT grupo_pedido, codigo_pedido, status, importado_em FROM pedidos "
            "WHERE hash_conteudo = ? AND status != 'erro' LIMIT 1",
            (hash_conteudo,),
        ).fetchone()
        return dict(row) if row else None
