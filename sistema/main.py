"""
Portal de Pedidos - Maystar
============================

CENÁRIO B: A Maystar expõe a API. O usuário sobe a planilha no portal,
e o sistema do fornecedor consome a API (polling) para importar os pedidos.

Endpoints:
  - POST /upload                 -> usuário sobe a planilha (uso interno Maystar)
  - GET  /pedidos/pendentes      -> fornecedor consulta pedidos pendentes (precisa de API key)
  - POST /pedidos/{id}/confirmar -> fornecedor confirma que importou (precisa de API key)
  - GET  /pedidos/status         -> resumo de status (uso interno Maystar)

Rodar localmente:
    uvicorn main:app --reload --port 8000

Documentação automática:
    http://localhost:8000/docs
"""
from fastapi import FastAPI, UploadFile, File, Form, Header, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from typing import Optional, List
from pydantic import BaseModel
import os
import ipaddress
import secrets
import hashlib
import json
import unicodedata

import database
import planilha
import relatorio
import tempfile

security_basic = HTTPBasic(auto_error=False)

app = FastAPI(
    title="Portal de Pedidos - Maystar",
    description="API para exposição de pedidos importados via planilha, consumida pelo sistema do fornecedor.",
    version="0.1.0",
)

# CORS liberado para facilitar testes locais (ajuste allow_origins em produção)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Configuração simples de segurança ---
# Em produção: usar variável de ambiente / secrets manager, nunca hardcoded.
API_KEY = os.environ.get("PORTAL_API_KEY", "troque-esta-chave-1234")

# IPs (ou faixas de rede) autorizados a consumir os endpoints do fornecedor,
# além da API key. Configure como variável de ambiente, separando por vírgula.
# Aceita tanto IPs individuais quanto faixas em notação CIDR, por exemplo:
#   export FORNECEDOR_IPS_PERMITIDOS="203.0.113.10,203.0.113.11,192.168.1.0/24"
# (o "/24" acima libera TODA a rede interna 192.168.1.0-255 de uma vez, útil
# para os computadores da própria Maystar testarem sem cadastrar IP por IP)
# Se deixar vazio/não configurado, a checagem de IP fica DESATIVADA (só a API
# key protege) — útil para testes locais antes de saber os IPs de produção.
_ips_permitidos_raw = os.environ.get("FORNECEDOR_IPS_PERMITIDOS", "").strip()
_REDES_PERMITIDAS = []
for _entrada in _ips_permitidos_raw.split(","):
    _entrada = _entrada.strip()
    if not _entrada:
        continue
    try:
        # strict=False permite algo como "192.168.1.5/24" sem reclamar dos bits de host
        _REDES_PERMITIDAS.append(ipaddress.ip_network(_entrada, strict=False))
    except ValueError:
        pass  # entrada inválida na variável de ambiente é ignorada silenciosamente


def obter_ip_cliente(request: Request) -> str:
    """
    Obtém o IP real de quem fez a requisição. Como o servidor roda atrás do
    Caddy (proxy reverso), o IP direto da conexão (request.client.host) seria
    sempre o do próprio Caddy (localhost) — por isso usamos o header
    X-Forwarded-For, que o Caddy preenche automaticamente com o IP original.
    """
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        # Pode vir uma lista "cliente, proxy1, proxy2" — o primeiro é o real.
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "desconhecido"


def verificar_ip_permitido(request: Request):
    """
    Bloqueia a requisição se a lista de IPs/redes permitidos estiver
    configurada e o IP de quem chamou não estiver em nenhuma delas. Se a
    lista estiver vazia (não configurada), não bloqueia nada — a API key
    continua sendo a proteção.
    """
    if not _REDES_PERMITIDAS:
        return True  # checagem de IP desativada (nada configurado ainda)

    ip_cliente_str = obter_ip_cliente(request)
    try:
        ip_cliente = ipaddress.ip_address(ip_cliente_str)
    except ValueError:
        raise HTTPException(status_code=403, detail=f"IP não autorizado: {ip_cliente_str}")

    if not any(ip_cliente in rede for rede in _REDES_PERMITIDAS):
        raise HTTPException(status_code=403, detail=f"IP não autorizado: {ip_cliente_str}")
    return True


def verificar_api_key(x_api_key: Optional[str] = Header(None)):
    """Valida a API key enviada pelo sistema do fornecedor no header 'x-api-key'."""
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="API key inválida ou ausente.")
    return True


def verificar_acesso(
    x_api_key: Optional[str] = Header(None),
    credentials: Optional[HTTPBasicCredentials] = Depends(security_basic),
):
    """
    Protege TODO o portal (não só os endpoints do fornecedor). Aceita a API key
    de duas formas:
      1) Header 'x-api-key' — usado por scripts/integrações (ex: o fornecedor,
         ou o script de teste de consumo).
      2) HTTP Basic Auth (usuário/senha) — usado por quem abre o portal no
         navegador. O usuário pode ser qualquer texto; a SENHA precisa ser a
         API key. O navegador mostra a caixa de login nativa automaticamente
         e lembra a credencial pelas próximas requisições da mesma aba.
    Sem nenhuma das duas, o acesso é bloqueado — nada no portal fica público.
    """
    if x_api_key and secrets.compare_digest(x_api_key, API_KEY):
        return True
    if credentials and secrets.compare_digest(credentials.password, API_KEY):
        return True
    raise HTTPException(
        status_code=401,
        detail="Acesso não autorizado. Informe a API key.",
        headers={"WWW-Authenticate": "Basic"},
    )


# Protege também a documentação automática do FastAPI (/docs, /openapi.json,
# /redoc), que por padrão fica pública e expõe toda a estrutura da API.
# As rotas de negócio já são protegidas individualmente via Depends(verificar_acesso)
# nos endpoints; este middleware cobre especificamente essas 3 rotas "de sistema"
# que não passam pelo mecanismo normal de dependências do FastAPI.
_ROTAS_DOCS = ("/docs", "/openapi.json", "/redoc")


@app.middleware("http")
async def proteger_documentacao(request: Request, call_next):
    if request.url.path in _ROTAS_DOCS or request.url.path.startswith("/docs"):
        autorizado = False
        x_api_key = request.headers.get("x-api-key")
        if x_api_key and secrets.compare_digest(x_api_key, API_KEY):
            autorizado = True
        else:
            auth_header = request.headers.get("authorization", "")
            if auth_header.startswith("Basic "):
                import base64
                try:
                    _, senha = base64.b64decode(auth_header[6:]).decode().split(":", 1)
                    if secrets.compare_digest(senha, API_KEY):
                        autorizado = True
                except Exception:
                    pass
        if not autorizado:
            from starlette.responses import Response
            return Response(status_code=401, headers={"WWW-Authenticate": "Basic"})
    return await call_next(request)


# Filiais disponíveis no upload. Configure pela variável de ambiente
# PORTAL_FILIAIS (separadas por ";"), ex.: "RJ;RS;MG;PR".
FILIAIS = [f.strip() for f in os.environ.get(
    "PORTAL_FILIAIS", "RJ;RS;MG;PR").split(";") if f.strip()]


@app.get("/filiais")
def listar_filiais(autorizado: bool = Depends(verificar_acesso)):
    return {"filiais": FILIAIS}


# Condições de pagamento (código -> descrição), vindas do cadastro do fornecedor.
# Fica no arquivo condicoes_pagamento.json, ao lado deste main.py.
def _carregar_condicoes():
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "condicoes_pagamento.json")
    try:
        with open(caminho, encoding="utf-8") as f:
            return {c["codigo"]: c["descricao"] for c in json.load(f)}
    except FileNotFoundError:
        return {}


COND_PAGAMENTO = _carregar_condicoes()


@app.get("/condicoes-pagamento")
def listar_condicoes_pagamento(autorizado: bool = Depends(verificar_acesso)):
    """Lista de condições de pagamento: código e descrição (dias das parcelas)."""
    return {"condicoes": [{"codigo": k, "descricao": v} for k, v in COND_PAGAMENTO.items()]}


# Vendedores (representantes) cadastrados no fornecedor: vendedores.json.
def _carregar_vendedores():
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendedores.json")
    try:
        with open(caminho, encoding="utf-8") as f:
            return {v["codigo"]: v for v in json.load(f)}
    except FileNotFoundError:
        return {}


VENDEDORES = _carregar_vendedores()


def _norm(texto) -> str:
    """Maiúsculas, sem acentos e sem espaços repetidos — para comparar nomes."""
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return " ".join(t.upper().split())


def casar_vendedor(representante):
    """
    Descobre o código do vendedor a partir do texto do campo 'Representante'
    da planilha. Ordem: (1) igual ao NOME REDUZIDO, (2) igual ao NOME,
    (3) uma palavra do NOME (4+ letras) que só exista em UM vendedor.
    Retorna o código ou None se não houver correspondência única.
    """
    alvo = _norm(representante)
    if not alvo:
        return None
    for campo in ("nome_reduzido", "nome"):
        achados = [c for c, v in VENDEDORES.items() if _norm(v.get(campo)) == alvo]
        if len(achados) == 1:
            return achados[0]
    if len(alvo) >= 4 and " " not in alvo:
        achados = [c for c, v in VENDEDORES.items() if alvo in _norm(v.get("nome")).split()]
        if len(achados) == 1:
            return achados[0]
    return None


def texto_vendedor(codigo):
    v = VENDEDORES.get(codigo)
    if not v:
        return codigo
    red = f" ({v['nome_reduzido']})" if v.get("nome_reduzido") else ""
    return f"{codigo} — {v['nome']}{red}"


@app.get("/vendedores")
def listar_vendedores(autorizado: bool = Depends(verificar_acesso)):
    """Lista de vendedores: código, nome, nome reduzido, CNPJ/CPF e demais dados."""
    return {"vendedores": list(VENDEDORES.values())}


def validar_vendedor(detalhes: dict):
    v = detalhes.get("vendedor")
    if v and VENDEDORES and v not in VENDEDORES:
        raise HTTPException(status_code=400, detail=f"Vendedor inválido: '{v}'. Use um código da lista.")


def validar_cond_pagamento(detalhes: dict):
    """Se vier cond_pagamento (não vazio), exige que seja um código cadastrado."""
    cond = detalhes.get("cond_pagamento")
    if cond and COND_PAGAMENTO and cond not in COND_PAGAMENTO:
        raise HTTPException(status_code=400, detail=f"Condição de pagamento inválida: '{cond}'. Use um código da lista.")


def calcular_hash_pedido(itens: list) -> str:
    """Impressão digital do conteúdo do pedido (cliente + data + itens), usada
    para detectar o mesmo pedido enviado duas vezes."""
    base = "|".join([
        str(itens[0].get("cliente") or "").strip().lower(),
        str(itens[0].get("cnpj_cpf") or "").strip(),
        str(itens[0].get("data_pedido") or ""),
    ] + sorted(f"{i.get('codigo_produto')}:{i.get('quantidade')}" for i in itens))
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


@app.on_event("startup")
def startup():
    database.init_db()


# ---------------------------------------------------------------------------
# Upload da planilha (usado pelo portal interno da Maystar)
# ---------------------------------------------------------------------------

@app.post("/upload")
async def upload_planilha(
    file: UploadFile = File(...),
    filial: str = Form(...),
    vendedor: Optional[str] = Form(None),
    forcar: bool = Form(False),
    autorizado: bool = Depends(verificar_acesso),
):
    """
    Recebe a planilha de pedido (xls/xlsx/csv). Cada aba é UM pedido: recebe
    um código único (PED-000001...) e a filial informada. Se o mesmo conteúdo
    já foi importado antes, o pedido é ignorado e listado em 'duplicados',
    a menos que 'forcar' seja true.
    """
    if not file.filename.lower().endswith((".csv", ".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Formato de arquivo não suportado. Use .csv, .xls ou .xlsx")
    if filial not in FILIAIS:
        raise HTTPException(status_code=400, detail=f"Filial inválida: '{filial}'. Opções: {FILIAIS}")

    vendedor = (vendedor or "").strip() or None
    if vendedor and VENDEDORES and vendedor not in VENDEDORES:
        raise HTTPException(status_code=400, detail=f"Vendedor inválido: '{vendedor}'.")

    conteudo = await file.read()

    try:
        pedidos, linhas_com_erro, resumo_por_aba = planilha.validar_arquivo(conteudo, file.filename)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Erro ao ler o arquivo: {e}")

    # Vendedor: o escolhido no upload vale para todas as abas; senão, tenta casar
    # o "Representante" de cada aba com a lista; se não casar, fica vazio.
    for pedido in pedidos:
        pedido["vendedor"] = vendedor or casar_vendedor(pedido.get("representante"))

    por_grupo = {}
    for pedido in pedidos:
        por_grupo.setdefault(pedido["grupo_pedido"], []).append(pedido)

    duplicados = []
    codigos = {}
    importados = 0
    for grupo, itens in por_grupo.items():
        h = calcular_hash_pedido(itens)
        dup = database.buscar_duplicado(h)
        if dup and not forcar:
            duplicados.append({
                "grupo_pedido": grupo,
                "cliente": itens[0].get("cliente"),
                "ja_importado_como": dup["codigo_pedido"],
                "status_existente": dup["status"],
                "importado_em": dup["importado_em"],
            })
            continue
        codigo = database.proximo_codigo_pedido()
        codigos[grupo] = codigo
        for item in itens:
            item["arquivo_origem"] = file.filename
            item["codigo_pedido"] = codigo
            item["filial"] = filial
            item["hash_conteudo"] = h
            database.inserir_pedido(item)
            importados += 1

    ignorados = {d["grupo_pedido"] for d in duplicados}
    for aba in resumo_por_aba:
        aba["codigo_pedido"] = codigos.get(aba["grupo_pedido"])
        aba["duplicado"] = aba["grupo_pedido"] in ignorados
        aba["filial"] = filial
        cod_v = next((i["vendedor"] for i in por_grupo.get(aba["grupo_pedido"], [])), None)
        aba["vendedor"] = cod_v
        aba["vendedor_nome"] = VENDEDORES[cod_v]["nome"] if cod_v in VENDEDORES else None

    return {
        "arquivo": file.filename,
        "filial": filial,
        "abas_processadas": len(resumo_por_aba),
        "resumo_por_aba": resumo_por_aba,
        "importados_com_sucesso": importados,
        "duplicados": duplicados,
        "linhas_com_erro": len(linhas_com_erro),
        "detalhes_erros": linhas_com_erro,
    }


# ---------------------------------------------------------------------------
# API consumida pelo sistema do fornecedor
# ---------------------------------------------------------------------------

class PedidoOut(BaseModel):
    id: int
    grupo_pedido: Optional[str]
    codigo_pedido: Optional[str]
    filial: Optional[str]
    cliente: str
    cnpj_cpf: Optional[str]
    ie: Optional[str]
    endereco: Optional[str]
    bairro: Optional[str]
    cep: Optional[str]
    cidade: Optional[str]
    uf: Optional[str]
    representante: Optional[str]
    categoria: Optional[str]
    codigo_produto: str
    descricao_produto: Optional[str]
    codigo_barras: Optional[str]
    caixa_embarque: Optional[float]
    quantidade: float
    quantidade_caixas: Optional[float]
    valor_unitario: Optional[float]
    valor_total: Optional[float]
    desconto_promocional: Optional[float]
    valor_final: Optional[float]
    data_pedido: Optional[str]
    observacoes: Optional[str]
    vendedor: Optional[str]
    cond_pagamento: Optional[str]
    transportadora: Optional[str]
    tipo_frete: Optional[str]
    redespacho: Optional[str]
    redespacho_por_conta_de: Optional[str]
    nr_pedido_cliente: Optional[str]
    prc_tabela: Optional[float]
    dif_percentual: Optional[float]
    operacao: Optional[str]
    status: str


class ErroPedido(BaseModel):
    mensagem: str


class ItemV2(BaseModel):
    id: int
    categoria: Optional[str]
    codigo_produto: str
    descricao_produto: Optional[str]
    codigo_barras: Optional[str]
    caixa_embarque: Optional[float]
    quantidade: float
    quantidade_caixas: Optional[float]
    valor_unitario: Optional[float]
    valor_total: Optional[float]
    desconto_promocional: Optional[float]
    valor_final: Optional[float]
    prc_tabela: Optional[float]
    dif_percentual: Optional[float]


class PedidoV2(BaseModel):
    grupo_pedido: str
    codigo_pedido: Optional[str]
    filial: Optional[str]
    cliente: str
    cnpj_cpf: Optional[str]
    ie: Optional[str]
    endereco: Optional[str]
    bairro: Optional[str]
    cep: Optional[str]
    cidade: Optional[str]
    uf: Optional[str]
    representante: Optional[str]
    vendedor: Optional[str]
    vendedor_nome: Optional[str] = None
    vendedor_cnpj: Optional[str] = None
    data_pedido: Optional[str]
    observacoes: Optional[str]
    cond_pagamento: Optional[str]
    cond_pagamento_descricao: Optional[str] = None
    transportadora: Optional[str]
    tipo_frete: Optional[str]
    redespacho: Optional[str]
    redespacho_por_conta_de: Optional[str]
    nr_pedido_cliente: Optional[str]
    operacao: Optional[str]
    status: str
    importado_em: str
    total_itens: int
    valor_total: float
    itens: List[ItemV2]


@app.get("/v2/pedidos/pendentes", response_model=List[PedidoV2])
def listar_pendentes_v2(autorizado: bool = Depends(verificar_api_key), ip_ok: bool = Depends(verificar_ip_permitido)):
    """
    Formato v2: UM pedido por planilha, com o cabeçalho uma única vez e os
    itens aninhados em 'itens'. O identificador único do pedido é
    'grupo_pedido' (use-o para não importar o mesmo pedido duas vezes).
    """
    pedidos = database.listar_pedidos_pendentes_agrupados()
    for p in pedidos:
        p["cond_pagamento_descricao"] = COND_PAGAMENTO.get(p.get("cond_pagamento"))
        v = VENDEDORES.get(p.get("vendedor")) or {}
        p["vendedor_nome"] = v.get("nome")
        p["vendedor_cnpj"] = v.get("cnpj_formatado")
    return pedidos


@app.post("/v2/pedidos/{grupo_pedido}/confirmar")
def confirmar_pedido_v2(grupo_pedido: str, autorizado: bool = Depends(verificar_api_key), ip_ok: bool = Depends(verificar_ip_permitido)):
    """Confirma o pedido INTEIRO (todos os itens) como importado."""
    n = database.marcar_grupo_processado(grupo_pedido)
    if n == 0:
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")
    return {"grupo_pedido": grupo_pedido, "status": "processado", "itens": n}


@app.post("/v2/pedidos/{grupo_pedido}/erro")
def reportar_erro_v2(grupo_pedido: str, erro: ErroPedido, autorizado: bool = Depends(verificar_api_key), ip_ok: bool = Depends(verificar_ip_permitido)):
    """Reporta falha na importação do pedido inteiro."""
    n = database.marcar_grupo_erro(grupo_pedido, erro.mensagem)
    if n == 0:
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")
    return {"grupo_pedido": grupo_pedido, "status": "erro", "mensagem": erro.mensagem, "itens": n}


@app.get("/pedidos/pendentes", response_model=List[PedidoOut])
def listar_pendentes(autorizado: bool = Depends(verificar_api_key), ip_ok: bool = Depends(verificar_ip_permitido)):
    """
    O sistema do fornecedor chama este endpoint periodicamente (polling)
    para buscar os pedidos ainda não importados.
    """
    return database.listar_pendentes()


@app.post("/pedidos/{pedido_id}/confirmar")
def confirmar_pedido(pedido_id: int, autorizado: bool = Depends(verificar_api_key), ip_ok: bool = Depends(verificar_ip_permitido)):
    """
    O sistema do fornecedor chama este endpoint após importar um pedido
    com sucesso, marcando-o como 'processado' para não vir novamente no polling.
    """
    pedido = database.buscar_pedido(pedido_id)
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")

    database.marcar_processado(pedido_id)
    return {"id": pedido_id, "status": "processado"}


class ObservacoesIn(BaseModel):
    observacoes: str


@app.patch("/pedidos/{pedido_id}/observacoes")
def atualizar_observacoes(pedido_id: int, dados: ObservacoesIn, autorizado: bool = Depends(verificar_acesso)):
    """
    Uso interno da Maystar: edita o campo de observações de um pedido
    (ex: número da nota fiscal, número do pedido do cliente, volume de caixas).
    Esse texto vai junto quando o fornecedor consultar /pedidos/pendentes.
    """
    pedido = database.buscar_pedido(pedido_id)
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")

    database.atualizar_observacoes(pedido_id, dados.observacoes)
    return {"id": pedido_id, "observacoes": dados.observacoes}


class DetalhesPedidoIn(BaseModel):
    """
    Campos extras equivalentes ao formulário de pedido manual do fornecedor
    (sistema LODISA): Vendedor, Cond. Pagamento, Transportadora, Tipo de Frete,
    Redespacho, Redespacho Por Conta de, Nr. Pedido Cliente, Preço de Tabela,
    Diferença % e Operação. Todos opcionais — envie só o que quiser atualizar.
    """
    vendedor: Optional[str] = None
    cond_pagamento: Optional[str] = None
    transportadora: Optional[str] = None
    tipo_frete: Optional[str] = None
    redespacho: Optional[str] = None
    redespacho_por_conta_de: Optional[str] = None
    nr_pedido_cliente: Optional[str] = None
    prc_tabela: Optional[float] = None
    dif_percentual: Optional[float] = None
    operacao: Optional[str] = None


@app.patch("/pedidos/{pedido_id}/detalhes")
def atualizar_detalhes(pedido_id: int, dados: DetalhesPedidoIn, autorizado: bool = Depends(verificar_acesso)):
    """
    Uso interno da Maystar: edita os campos extras equivalentes ao formulário
    de pedido do fornecedor (vendedor, cond. pagamento, transportadora, frete,
    redespacho, nr. pedido do cliente, preço de tabela, diferença % e operação).
    """
    pedido = database.buscar_pedido(pedido_id)
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")

    detalhes = {k: v for k, v in dados.dict().items() if v is not None}
    validar_cond_pagamento(detalhes)
    validar_vendedor(detalhes)
    database.atualizar_detalhes(pedido_id, detalhes)
    return {"id": pedido_id, "detalhes_atualizados": detalhes}


@app.patch("/pedidos/grupo/{grupo_pedido}/observacoes")
def atualizar_observacoes_grupo(grupo_pedido: str, dados: ObservacoesIn, autorizado: bool = Depends(verificar_acesso)):
    """
    Uso interno da Maystar: edita a observação de TODOS os itens do mesmo
    pedido (mesma planilha/aba enviada), de uma vez só — já que cada planilha
    enviada representa um pedido único, não item por item.
    """
    atualizados = database.atualizar_observacoes_grupo(grupo_pedido, dados.observacoes)
    if atualizados == 0:
        raise HTTPException(status_code=404, detail="Nenhum item encontrado para esse grupo de pedido.")
    return {"grupo_pedido": grupo_pedido, "itens_atualizados": atualizados, "observacoes": dados.observacoes}


@app.patch("/pedidos/grupo/{grupo_pedido}/detalhes")
def atualizar_detalhes_grupo(grupo_pedido: str, dados: DetalhesPedidoIn, autorizado: bool = Depends(verificar_acesso)):
    """
    Uso interno da Maystar: edita os campos de cabeçalho do pedido (vendedor,
    cond. pagamento, transportadora, tipo de frete, redespacho, nr. pedido
    cliente) em TODOS os itens do mesmo pedido/planilha de uma vez.
    Campos de nível item (preço de tabela, diferença %, operação) continuam
    editáveis individualmente via /pedidos/{id}/detalhes.
    """
    detalhes = {k: v for k, v in dados.dict().items() if v is not None}
    validar_cond_pagamento(detalhes)
    validar_vendedor(detalhes)
    atualizados = database.atualizar_detalhes_grupo(grupo_pedido, detalhes)
    if atualizados == 0:
        raise HTTPException(status_code=404, detail="Nenhum item encontrado para esse grupo de pedido.")
    return {"grupo_pedido": grupo_pedido, "itens_atualizados": atualizados, "detalhes_atualizados": detalhes}


@app.post("/pedidos/{pedido_id}/erro")
def reportar_erro(pedido_id: int, erro: ErroPedido, autorizado: bool = Depends(verificar_api_key), ip_ok: bool = Depends(verificar_ip_permitido)):
    """
    Opcional: o sistema do fornecedor pode chamar isso se a importação
    falhar do lado dele (ex: produto não cadastrado), reportando o motivo.
    """
    pedido = database.buscar_pedido(pedido_id)
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")

    database.marcar_erro(pedido_id, erro.mensagem)
    return {"id": pedido_id, "status": "erro", "mensagem": erro.mensagem}


# ---------------------------------------------------------------------------
# Endpoints internos de acompanhamento (uso da equipe Maystar)
# ---------------------------------------------------------------------------

@app.get("/pedidos/status")
def status_geral(autorizado: bool = Depends(verificar_acesso)):
    """
    Resumo de quantos pedidos estão pendentes, processados ou com erro,
    além do valor total (R$) de cada grupo.
    """
    contagem = database.resumo_status()
    return {
        "contagem": contagem,
        "valor_pendente": database.valor_total_por_status("pendente"),
        "valor_processado": database.valor_total_por_status("processado"),
        "valor_erro": database.valor_total_por_status("erro"),
    }


@app.get("/pedidos/todos")
def listar_todos(limit: int = 50, offset: int = 0, status: Optional[str] = None,
                 busca: Optional[str] = None, pedido: Optional[str] = None,
                 autorizado: bool = Depends(verificar_acesso)):
    """
    Lista pedidos importados, com paginação (uso interno / debug).
    - limit/offset: para navegar pela fila inteira, não só os mais recentes.
    - status: filtra por 'pendente', 'processado' ou 'erro' (opcional).
    - pedido: código do pedido (ex.: PED-000001) — só os itens desse pedido.
    - busca: texto livre (cliente, código do pedido, produto, filial).
    """
    itens = database.listar_todos(limit=limit, offset=offset, status=status, busca=busca, codigo_pedido=pedido)
    total = database.contar_todos(status=status, busca=busca, codigo_pedido=pedido)
    return {"itens": itens, "total": total, "limit": limit, "offset": offset}


@app.get("/pedidos/grupos")
def listar_grupos(limit: int = 30, offset: int = 0, status: Optional[str] = None,
                  busca: Optional[str] = None, filial: Optional[str] = None,
                  autorizado: bool = Depends(verificar_acesso)):
    """
    Lista os pedidos AGRUPADOS por planilha enviada — cada linha aqui
    representa UM envio de planilha (um pedido completo), com um resumo:
    cliente, quantidade de itens, valor total e status. Essa é a visão
    'por planilha' do portal, complementar à listagem 'todos os itens'.
    """
    grupos = database.listar_grupos(limit=limit, offset=offset, status=status, busca=busca, filial=filial)
    total = database.contar_grupos(status=status, busca=busca, filial=filial)
    return {"grupos": grupos, "total": total, "limit": limit, "offset": offset}


@app.get("/pedidos/grupo/{grupo_pedido}/itens")
def listar_itens_grupo(grupo_pedido: str, autorizado: bool = Depends(verificar_acesso)):
    """Lista todos os itens de UM pedido/planilha específico (uso interno)."""
    itens = database.listar_itens_grupo(grupo_pedido)
    if not itens:
        raise HTTPException(status_code=404, detail="Nenhum item encontrado para esse grupo de pedido.")
    return {"grupo_pedido": grupo_pedido, "itens": itens}


@app.get("/pedidos/grupo/{grupo_pedido}/relatorio")
def gerar_relatorio_pedido(grupo_pedido: str, autorizado: bool = Depends(verificar_acesso)):
    """
    Gera e retorna o relatório em PDF de um pedido (todos os itens da mesma
    planilha/aba enviada), com os dados do cliente, cabeçalho do pedido e a
    tabela de itens com o total geral.
    """
    itens = database.listar_itens_grupo(grupo_pedido)
    if not itens:
        raise HTTPException(status_code=404, detail="Nenhum item encontrado para esse grupo de pedido.")

    # Os campos de cabeçalho (cliente, CNPJ, vendedor, etc.) são iguais em
    # todos os itens do grupo — pegamos do primeiro item da lista.
    cabecalho = dict(itens[0])
    cod = cabecalho.get("cond_pagamento")
    if cod and cod in COND_PAGAMENTO:
        cabecalho["cond_pagamento"] = f"{cod} — {COND_PAGAMENTO[cod]}"
    if cabecalho.get("vendedor") in VENDEDORES:
        cabecalho["vendedor"] = texto_vendedor(cabecalho["vendedor"])

    nome_cliente_arquivo = "".join(
        c for c in (cabecalho.get("cliente") or "pedido") if c.isalnum() or c in " _-"
    ).strip().replace(" ", "_")[:40]
    nome_arquivo = f"relatorio_{nome_cliente_arquivo}_{grupo_pedido[:8]}.pdf"

    caminho_temp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf").name
    relatorio.gerar_relatorio_pdf(cabecalho, itens, caminho_temp)

    return FileResponse(
        caminho_temp,
        media_type="application/pdf",
        filename=nome_arquivo,
    )


@app.delete("/pedidos/item/{pedido_id}")
def excluir_item(pedido_id: int, autorizado: bool = Depends(verificar_acesso)):
    """Exclui UM item de pedido. Uso interno da Maystar."""
    status = database.excluir_item(pedido_id)
    if status is None:
        raise HTTPException(status_code=404, detail="Item não encontrado.")
    return {"excluido": pedido_id, "status_anterior": status}


@app.delete("/pedidos/grupo/{grupo_pedido}")
def excluir_pedido(grupo_pedido: str, autorizado: bool = Depends(verificar_acesso)):
    """Exclui um PEDIDO inteiro (todos os itens da aba). Uso interno da Maystar."""
    removidos = database.excluir_grupo(grupo_pedido)
    if removidos == 0:
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")
    return {"grupo_pedido": grupo_pedido, "itens_removidos": removidos}


@app.delete("/pedidos/limpar")
def limpar_fila(escopo: str = "pendente", autorizado: bool = Depends(verificar_acesso)):
    """
    Limpa a fila de pedidos. Uso interno da Maystar (não é para o fornecedor).
    - escopo=pendente (padrão): remove só os pedidos ainda não processados.
    - escopo=todos: remove TODO o histórico (pendente, processado e erro).
    """
    if escopo not in ("pendente", "todos"):
        raise HTTPException(status_code=400, detail="Escopo inválido. Use 'pendente' ou 'todos'.")

    removidos = database.limpar_fila(escopo)
    return {"escopo": escopo, "removidos": removidos}


@app.get("/")
def root(autorizado: bool = Depends(verificar_acesso)):
    """Serve a interface web de upload (index.html), se o arquivo existir junto do main.py."""
    caminho_html = os.path.join(os.path.dirname(__file__), "index.html")
    if os.path.exists(caminho_html):
        return FileResponse(caminho_html)
    return {"mensagem": "Portal de Pedidos Maystar - veja /docs para a documentação da API"}
