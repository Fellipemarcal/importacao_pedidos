"""
Leitura e interpretação da planilha REAL de pedido (modelo "Pedido <REGIÃO>_<ANO>_revNN").

Esse arquivo não é uma tabela simples: é um formulário com 3 blocos, por aba (sheet):

  1) CABEÇALHO (linhas ~0-8): dados do cliente e do pedido
     Razão Social, Nome Fantasia, Endereço, Bairro, CEP, Cidade, UF,
     CNPJ/CPF, I.E., E-Mail, Obs., Data, Representante, Fone, Comprador

  2) TABELA DE PRODUTOS (a partir da linha com o cabeçalho "Cód. Produto" etc.)
     Intercalada com linhas de CATEGORIA (ex.: "APARELHOS NCM 8516.79.90"),
     que têm só a primeira coluna preenchida.
     Colunas: Cód. Produto | Descrição do Produto | Caixa Embarque |
              Código de Barras | Quantidade Unitaria | Quantidade de Caixas |
              Valor unitário | (vazia) | Valor Total | Desconto Promocional | Valor Final

  3) RODAPÉ: totais, condição de pagamento, frete, local de entrega/cobrança, assinaturas.
     (ignorado para fins de importação de pedidos)

Cada aba (sheet) da planilha é tratada como o pedido de UM cliente.
Um workbook pode ter uma ou várias abas (uma por cliente/região visitada).

Só os produtos com "Quantidade Unitaria" preenchida e maior que zero
são considerados itens de pedido de fato (as demais linhas são apenas
o catálogo disponível para aquele cliente, sem pedido).
"""
import pandas as pd
import io
import re
import uuid

# Rótulos procurados no bloco de cabeçalho (linhas iniciais da aba).
# O valor de cada rótulo é a primeira célula não vazia encontrada à direita dele,
# antes do próximo rótulo conhecido na mesma linha.
ROTULOS_CABECALHO = {
    "data:": "data_pedido",
    "representante:": "representante",
    "razão social:": "cliente",
    "nome fantasia:": "nome_fantasia",
    "fone:": "telefone",
    "endereço:": "endereco",
    "bairro:": "bairro",
    "cep:": "cep",
    "cidade:": "cidade",
    "uf:": "uf",
    "comprador:": "comprador",
    "cnpj/cpf:": "cnpj_cpf",
    "i.e.:": "ie",
    "e-mail:": "email",
    "obs.:": "obs",
}

# Textos esperados no cabeçalho da tabela de produtos (normalizados: sem quebra de
# linha, minúsculos, sem espaços extras) -> nome interno da coluna.
COLUNAS_TABELA_PRODUTOS = {
    "cód. produto": "codigo_produto",
    "cod. produto": "codigo_produto",
    "descrição do produto": "descricao_produto",
    "caixa embarque": "caixa_embarque",
    "código de barras": "codigo_barras",
    "codigo de barras": "codigo_barras",
    "quantidade unitaria": "quantidade",
    "quantidade unitária": "quantidade",
    "quantidade de caixas": "quantidade_caixas",
    "valor unitário": "valor_unitario",
    "valor unitario": "valor_unitario",
    "valor total": "valor_total",
    "desconto promocional": "desconto_promocional",
    "valor final": "valor_final",
}

LINHAS_MAX_BUSCA_CABECALHO = 12  # não deve precisar de mais que isso para achar o cabeçalho de produtos


def _normalizar_texto(valor) -> str:
    if pd.isna(valor):
        return ""
    texto = str(valor).replace("\n", " ").strip().lower()
    texto = re.sub(r"\s+", " ", texto)
    return texto


def _extrair_cabecalho_cliente(df: pd.DataFrame) -> dict:
    """Varre as primeiras linhas da aba procurando pares rótulo -> valor."""
    dados = {v: None for v in ROTULOS_CABECALHO.values()}

    limite_linhas = min(LINHAS_MAX_BUSCA_CABECALHO, len(df))
    for r in range(limite_linhas):
        rotulo_atual = None
        for c in range(df.shape[1]):
            celula = df.iat[r, c]
            texto_normalizado = _normalizar_texto(celula)

            if texto_normalizado in ROTULOS_CABECALHO:
                rotulo_atual = ROTULOS_CABECALHO[texto_normalizado]
                continue

            if rotulo_atual and pd.notna(celula) and texto_normalizado != "":
                dados[rotulo_atual] = celula
                rotulo_atual = None

    # Formata a data, se vier como datetime
    if dados.get("data_pedido") is not None:
        try:
            dados["data_pedido"] = pd.to_datetime(dados["data_pedido"]).strftime("%Y-%m-%d")
        except Exception:
            dados["data_pedido"] = str(dados["data_pedido"])

    # Strings: garante que tudo vira string limpa (números inteiros do Excel,
    # como 36400000.0, viram "36400000"; células vazias/"nan" viram None)
    for k, v in dados.items():
        if v is not None and k != "data_pedido":
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            texto = re.sub(r"\s+", " ", str(v)).strip()
            dados[k] = texto if texto and texto.lower() != "nan" else None

    # Padroniza CEP (99999-999) e UF (2 letras maiúsculas)
    cep = dados.get("cep")
    if cep:
        digitos = re.sub(r"\D", "", cep)
        if 5 <= len(digitos) <= 8:
            digitos = digitos.zfill(8)  # o Excel pode ter perdido o zero à esquerda
        dados["cep"] = f"{digitos[:5]}-{digitos[5:]}" if len(digitos) == 8 else cep
    uf = dados.get("uf")
    if uf:
        dados["uf"] = uf.upper()[:2] if len(uf) <= 3 else uf.upper()

    return dados


def _localizar_linha_cabecalho_produtos(df: pd.DataFrame) -> int:
    """Encontra o índice da linha que contém os títulos das colunas da tabela de produtos."""
    for r in range(len(df)):
        for c in range(df.shape[1]):
            texto_normalizado = _normalizar_texto(df.iat[r, c])
            if texto_normalizado in ("descrição do produto", "descricao do produto"):
                return r
    raise ValueError("Não foi possível localizar o cabeçalho da tabela de produtos "
                      "('Descrição do Produto'). Verifique se o layout da planilha mudou.")


def _mapear_colunas_produtos(df: pd.DataFrame, linha_cabecalho: int) -> dict:
    """A partir da linha de cabeçalho, retorna {nome_interno: indice_coluna}."""
    mapa = {}
    for c in range(df.shape[1]):
        texto_normalizado = _normalizar_texto(df.iat[linha_cabecalho, c])
        if texto_normalizado in COLUNAS_TABELA_PRODUTOS:
            mapa[COLUNAS_TABELA_PRODUTOS[texto_normalizado]] = c
    return mapa


def _numero_ou_none(valor):
    if pd.isna(valor):
        return None
    try:
        return float(valor)
    except (ValueError, TypeError):
        return None


def ler_planilha(conteudo: bytes, nome_arquivo: str):
    """
    Lê o arquivo (xls/xlsx) e retorna uma lista de dicts, um por aba processada:
        [{"aba": nome_da_aba, "df": DataFrame_bruto}, ...]
    """
    buffer = io.BytesIO(conteudo)

    if nome_arquivo.lower().endswith(".csv"):
        df = pd.read_csv(buffer, header=None)
        return [{"aba": "planilha", "df": df}]

    xls = _abrir_excel(conteudo)
    resultado = []
    for aba in xls.sheet_names:
        df = xls.parse(sheet_name=aba, header=None)
        resultado.append({"aba": aba, "df": df})
    return resultado


class _ExcelCalamine:
    """Leitor alternativo (python-calamine usado diretamente, sem depender da
    versão do pandas). Imita só o que o portal usa: sheet_names e parse()."""

    def __init__(self, conteudo: bytes):
        from python_calamine import CalamineWorkbook
        self._wb = CalamineWorkbook.from_filelike(io.BytesIO(conteudo))
        self.sheet_names = list(self._wb.sheet_names)

    def parse(self, sheet_name, header=None):
        linhas = self._wb.get_sheet_by_name(sheet_name).to_python()
        largura = max((len(l) for l in linhas), default=0)
        linhas = [list(l) + [None] * (largura - len(l)) for l in linhas]
        # células vazias do calamine vêm como '' — o resto do código espera NaN/None
        df = pd.DataFrame(linhas).replace("", None)
        return df


def _abrir_excel(conteudo: bytes):
    """
    Abre o arquivo Excel. Tenta primeiro o leitor padrão do pandas; se ele
    falhar (alguns .xls salvos novamente pelo Excel quebram o xlrd, com erro
    interno 'AssertionError'), usa o leitor alternativo 'calamine'.
    """
    try:
        return pd.ExcelFile(io.BytesIO(conteudo))
    except Exception as erro_padrao:
        try:
            return _ExcelCalamine(conteudo)
        except ImportError:
            raise ValueError(
                "Não foi possível ler este arquivo (o leitor padrão falhou: "
                f"{type(erro_padrao).__name__}) e o leitor alternativo não está instalado. "
                "No servidor, rode: pip install --break-system-packages python-calamine "
                "e reinicie o serviço."
            ) from erro_padrao
        except Exception as erro_alt:
            raise ValueError(
                f"Não foi possível ler o arquivo. Leitor padrão: {type(erro_padrao).__name__}; "
                f"leitor alternativo: {type(erro_alt).__name__}: {erro_alt}"
            ) from erro_alt


def processar_aba(df: pd.DataFrame, nome_aba: str):
    """
    Processa uma aba (uma planilha de pedido de um cliente).
    Retorna (pedidos_validos, linhas_com_erro, cliente_info).
    """
    cliente_info = _extrair_cabecalho_cliente(df)

    if not cliente_info.get("cliente"):
        return [], [{
            "linha": None,
            "motivo": f"Aba '{nome_aba}': não foi possível identificar a Razão Social do cliente no cabeçalho.",
        }], cliente_info

    try:
        linha_cabecalho = _localizar_linha_cabecalho_produtos(df)
    except ValueError as e:
        return [], [{"linha": None, "motivo": f"Aba '{nome_aba}': {e}"}], cliente_info

    colunas = _mapear_colunas_produtos(df, linha_cabecalho)
    obrigatorias = ["codigo_produto", "descricao_produto", "quantidade"]
    faltando = [c for c in obrigatorias if c not in colunas]
    if faltando:
        return [], [{
            "linha": None,
            "motivo": f"Aba '{nome_aba}': colunas obrigatórias não encontradas na tabela de produtos: {faltando}",
        }], cliente_info

    pedidos_validos = []
    linhas_com_erro = []
    categoria_atual = None
    grupo_pedido = str(uuid.uuid4())  # cada aba enviada = 1 pedido; todos os itens compartilham esse id

    r = linha_cabecalho + 1
    while r < len(df):
        codigo_produto = df.iat[r, colunas["codigo_produto"]]
        descricao = df.iat[r, colunas["descricao_produto"]]

        # Linha totalmente vazia na primeira coluna => fim da tabela de produtos
        if pd.isna(codigo_produto):
            break

        # Linha de categoria: só a primeira coluna preenchida (descrição vazia)
        if pd.isna(descricao):
            categoria_atual = str(codigo_produto).strip()
            r += 1
            continue

        quantidade = _numero_ou_none(df.iat[r, colunas["quantidade"]]) if "quantidade" in colunas else None

        # Só é "pedido de fato" se tiver quantidade pedida maior que zero.
        if quantidade and quantidade > 0:
            pedido = {
                "codigo_pedido": None,
                "cliente": cliente_info.get("cliente"),
                "codigo_produto": str(codigo_produto).strip(),
                "descricao_produto": str(descricao).strip(),
                "categoria": categoria_atual,
                "codigo_barras": _valor_texto(df, r, colunas, "codigo_barras"),
                "caixa_embarque": _numero_ou_none(df.iat[r, colunas["caixa_embarque"]]) if "caixa_embarque" in colunas else None,
                "quantidade": quantidade,
                "quantidade_caixas": _numero_ou_none(df.iat[r, colunas["quantidade_caixas"]]) if "quantidade_caixas" in colunas else None,
                "valor_unitario": _numero_ou_none(df.iat[r, colunas["valor_unitario"]]) if "valor_unitario" in colunas else None,
                "valor_total": _numero_ou_none(df.iat[r, colunas["valor_total"]]) if "valor_total" in colunas else None,
                "desconto_promocional": _numero_ou_none(df.iat[r, colunas["desconto_promocional"]]) if "desconto_promocional" in colunas else None,
                "valor_final": _numero_ou_none(df.iat[r, colunas["valor_final"]]) if "valor_final" in colunas else None,
                "data_pedido": cliente_info.get("data_pedido"),
                "cnpj_cpf": cliente_info.get("cnpj_cpf"),
                "ie": cliente_info.get("ie"),
                "endereco": cliente_info.get("endereco"),
                "bairro": cliente_info.get("bairro"),
                "cep": cliente_info.get("cep"),
                "cidade": cliente_info.get("cidade"),
                "uf": cliente_info.get("uf"),
                "representante": cliente_info.get("representante"),
                "vendedor": cliente_info.get("representante"),  # cada planilha é de 1 vendedor (Representante do cabeçalho)
                "grupo_pedido": grupo_pedido,  # identifica que todos esses itens vieram do mesmo pedido/planilha
                "aba_origem": nome_aba,
            }
            pedidos_validos.append(pedido)

        r += 1

    return pedidos_validos, linhas_com_erro, cliente_info


def _valor_texto(df, r, colunas, nome_coluna):
    if nome_coluna not in colunas:
        return None
    valor = df.iat[r, colunas[nome_coluna]]
    if pd.isna(valor):
        return None
    return str(valor).strip()


def validar_arquivo(conteudo: bytes, nome_arquivo: str):
    """
    Função de alto nível: lê o arquivo inteiro (todas as abas) e processa cada uma.
    Retorna (pedidos_validos, linhas_com_erro, resumo_por_aba).
    """
    abas = ler_planilha(conteudo, nome_arquivo)

    todos_pedidos = []
    todos_erros = []
    resumo_por_aba = []

    for item in abas:
        pedidos, erros, cliente_info = processar_aba(item["df"], item["aba"])
        todos_pedidos.extend(pedidos)
        todos_erros.extend(erros)
        resumo_por_aba.append({
            "aba": item["aba"],
            "cliente": cliente_info.get("cliente"),
            "cnpj_cpf": cliente_info.get("cnpj_cpf"),
            "ie": cliente_info.get("ie"),
            "endereco": cliente_info.get("endereco"),
            "bairro": cliente_info.get("bairro"),
            "cep": cliente_info.get("cep"),
            "cidade": cliente_info.get("cidade"),
            "uf": cliente_info.get("uf"),
            "itens_pedidos": len(pedidos),
            "grupo_pedido": pedidos[0]["grupo_pedido"] if pedidos else None,
        })

    return todos_pedidos, todos_erros, resumo_por_aba
