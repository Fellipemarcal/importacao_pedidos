# Portal de Pedidos

Portal web para enviar planilhas de pedido e expô-las por API, para que o sistema de um fornecedor importe os pedidos automaticamente.

> Projeto criado para a Maystar, para integrar pedidos com o sistema do fornecedor LODISA.

## Como funciona

```
Usuário ──envia planilha──▶ Portal ──grava──▶ SQLite
                                │
Fornecedor ──consulta (polling)─┘  GET  /v2/pedidos/pendentes
Fornecedor ──confirma / erro────▶  POST /v2/pedidos/{grupo}/confirmar | /erro
```

1. O usuário envia a planilha (`.xls`, `.xlsx` ou `.csv`) pelo navegador e escolhe a filial.
2. Cada aba vira **um pedido**, com código sequencial (`PED-000001`) e os itens aninhados.
3. O fornecedor consulta a API periodicamente e importa os pedidos novos.
4. Para cada pedido, ele chama `confirmar` (ou `erro`, com o motivo).

## Funcionalidades

- Envio de planilhas `.xls`, `.xlsx` e `.csv` (uma aba = um pedido), com filial e vendedor
- Código de pedido sequencial e persistente (`PED-nnnnnn`)
- Proteção contra pedidos duplicados (impressão digital do conteúdo)
- Vendedor identificado automaticamente pelo campo "Representante" da planilha
- Condição de pagamento por código ou pelos dias das parcelas
- Lista de itens e lista de pedidos enviados, com filtros e busca
- Edição dos dados do pedido, exclusão de item ou de pedido inteiro
- Relatório do pedido em PDF
- Timer de importação (a cada 15 min) e status "importado" **apenas visuais**, sem alterar banco nem API
- Autenticação por API key e, opcionalmente, lista de IPs permitidos

## Tecnologia

FastAPI · SQLite · pandas (xlrd, openpyxl, python-calamine) · reportlab · HTML e JavaScript puro (sem build)

## Estrutura

| Arquivo | Função |
| --- | --- |
| `main.py` | API, autenticação e regras |
| `database.py` | SQLite, migrações automáticas e consultas |
| `planilha.py` | Leitura e validação das planilhas |
| `relatorio.py` | Geração do PDF |
| `index.html` | Interface do portal |
| `condicoes_pagamento.json` | Cadastro de condições de pagamento |
| `vendedores.exemplo.json` | Modelo do cadastro de vendedores (copie para `vendedores.json`) |
| `portal-pedidos.service` | Exemplo de serviço systemd |
| `instalar.sh` | Script de instalação para Ubuntu |
| `teste_consumo_api.py` | Simula o fornecedor consultando a API |
| `docs/` | Documentação da API e da instalação |

## Início rápido

```bash
git clone https://github.com/SEU_USUARIO/portal-pedidos.git
cd portal-pedidos

python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

cp vendedores.exemplo.json vendedores.json     # edite com os seus vendedores
export PORTAL_API_KEY="uma-chave-forte"
uvicorn main:app --host 127.0.0.1 --port 8000
```

Abra `http://127.0.0.1:8000`. O navegador pede login: o usuário pode ser qualquer texto e a **senha é a API key**. A documentação interativa do FastAPI fica em `/docs` (também protegida).

## Configuração

| Variável | Função | Padrão |
| --- | --- | --- |
| `PORTAL_API_KEY` | Chave de acesso do portal e da API | valor de exemplo no código (**troque**) |
| `PORTAL_FILIAIS` | Filiais do envio, separadas por `;` | `RJ;RS;MG;PR` |
| `FORNECEDOR_IPS_PERMITIDOS` | IPs ou faixas CIDR autorizados a chamar a API do fornecedor, separados por vírgula | vazio (sem checagem de IP) |

O banco `pedidos.db` é criado na pasta em que o serviço roda.

## API do fornecedor

Autenticação pelo header `x-api-key`.

| Endpoint | Descrição |
| --- | --- |
| `GET /v2/pedidos/pendentes` | Pedidos não confirmados, um por planilha, com os itens aninhados |
| `POST /v2/pedidos/{grupo_pedido}/confirmar` | Confirma a importação do pedido inteiro |
| `POST /v2/pedidos/{grupo_pedido}/erro` | Reporta falha; corpo `{"mensagem": "motivo"}` |

```bash
curl -H "x-api-key: SUA_CHAVE" http://127.0.0.1:8000/v2/pedidos/pendentes
```

Detalhes, campos e exemplo de resposta em [`docs/API.md`](docs/API.md).

## Instalação em servidor

Passo a passo para Ubuntu (serviço systemd, backup, atualização) em [`docs/INSTALACAO.md`](docs/INSTALACAO.md).

## Segurança

- Troque a `PORTAL_API_KEY` padrão antes de publicar o sistema.
- O CORS está aberto para facilitar testes (`allow_origins=["*"]`); restrinja em produção.
- Não coloque o portal direto na internet sem HTTPS (use um proxy reverso ou um túnel).
- **Não versione dados reais**: `pedidos.db`, `vendedores.json` e planilhas de clientes ficam fora do repositório (veja `.gitignore`).

## Licença

Defina a licença do repositório (por exemplo, MIT) antes de tornar o projeto público.
