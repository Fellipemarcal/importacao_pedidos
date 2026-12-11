# API do fornecedor (v2)

Um pedido por planilha, com o cabeçalho uma única vez e os itens aninhados em `itens`.

## Autenticação

Header `x-api-key` com a chave configurada em `PORTAL_API_KEY`.

| Resposta | Motivo |
| --- | --- |
| `401` | Chave ausente ou inválida |
| `403` | IP fora da lista `FORNECEDOR_IPS_PERMITIDOS` (quando configurada) |

## Endpoints

### `GET /v2/pedidos/pendentes`

Lista os pedidos ainda não confirmados. Retorna `[]` se não houver nenhum.

### `POST /v2/pedidos/{grupo_pedido}/confirmar`

Confirma que o pedido inteiro foi importado. Resposta:

```json
{"grupo_pedido": "…", "status": "processado", "itens": 5}
```

### `POST /v2/pedidos/{grupo_pedido}/erro`

Reporta falha na importação do pedido inteiro. Corpo:

```json
{"mensagem": "Produto 12345 não cadastrado"}
```

Resposta: `{"grupo_pedido": "…", "status": "erro", "mensagem": "…", "itens": 5}`.

Um `grupo_pedido` desconhecido retorna `404`.

## Regras de consumo

- O identificador único do pedido é `grupo_pedido` (UUID). `codigo_pedido` (`PED-000001`) é o código legível.
- O pedido permanece em `pendentes` até receber `confirmar` ou `erro`. Se a confirmação falhar, a próxima consulta traz o pedido de novo, então a importação deve ser **idempotente**.
- `importado_em` está em UTC, sem indicação de fuso no texto.

## Exemplo de resposta (resumido)

```json
[
  {
    "grupo_pedido": "ad9318a5-241a-42a6-92de-f84e6809b543",
    "codigo_pedido": "PED-000001",
    "filial": "MG",
    "cliente": "CLIENTE EXEMPLO LTDA",
    "cnpj_cpf": "00.000.000/0000-00",
    "vendedor": "000001",
    "vendedor_nome": "VENDEDOR EXEMPLO LTDA",
    "cond_pagamento": "001",
    "cond_pagamento_descricao": "30 dias",
    "status": "pendente",
    "importado_em": "2026-12-04T12:30:00",
    "total_itens": 1,
    "valor_total": 126.0,
    "itens": [
      {"id": 1, "codigo_produto": "ABC123", "quantidade": 12, "valor_unitario": 10.5, "valor_final": 126.0}
    ]
  }
]
```

## Campos do pedido

| Campo | Descrição |
| --- | --- |
| `grupo_pedido`, `codigo_pedido` | Identificador único (UUID) e código legível |
| `filial` | Filial escolhida no envio |
| `cliente`, `cnpj_cpf`, `ie` | Dados do cliente |
| `endereco`, `bairro`, `cep`, `cidade`, `uf` | Endereço do cliente |
| `representante` | Texto do campo "Representante" da planilha |
| `vendedor`, `vendedor_nome`, `vendedor_cnpj` | Código do vendedor e seus dados, quando identificado |
| `cond_pagamento`, `cond_pagamento_descricao` | Código da condição de pagamento e a descrição |
| `data_pedido`, `observacoes`, `nr_pedido_cliente`, `operacao` | Dados gerais |
| `transportadora`, `tipo_frete`, `redespacho`, `redespacho_por_conta_de` | Dados de entrega |
| `status`, `importado_em` | Situação no portal e data do envio |
| `total_itens`, `valor_total` | Quantidade de itens e soma dos valores |
| `itens` | `id`, `categoria`, `codigo_produto`, `descricao_produto`, `codigo_barras`, `caixa_embarque`, `quantidade`, `quantidade_caixas`, `valor_unitario`, `valor_total`, `desconto_promocional`, `valor_final`, `prc_tabela`, `dif_percentual` |

## Formato antigo (v1)

`GET /pedidos/pendentes`, `POST /pedidos/{id}/confirmar` e `POST /pedidos/{id}/erro` continuam disponíveis, por item em vez de por pedido. Novas integrações devem usar o v2.

## Rotas internas do portal

Usadas pela interface e protegidas pela mesma chave (header `x-api-key` ou senha do login do navegador).

| Rota | Uso |
| --- | --- |
| `POST /upload` | Envio da planilha |
| `GET /pedidos/status`, `/pedidos/todos`, `/pedidos/grupos` | Cards, lista de itens e lista de pedidos |
| `GET /pedidos/grupo/{grupo}/itens` e `/relatorio` | Itens e PDF de um pedido |
| `PATCH /pedidos/{id}/detalhes`, `/observacoes` e as versões `/pedidos/grupo/{grupo}/...` | Edição por item ou por pedido |
| `DELETE /pedidos/item/{id}`, `/pedidos/grupo/{grupo}` | Exclusão de item e de pedido |
| `DELETE /pedidos/limpar` | Limpa a fila (`escopo=pendente` ou `todos`) |
| `GET /filiais`, `/vendedores`, `/condicoes-pagamento` | Listas usadas nos formulários |
