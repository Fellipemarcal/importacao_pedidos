# Instalação em servidor (Ubuntu)

## Pré-requisitos

Ubuntu com acesso à internet, Python 3.10+ e permissão de `sudo`.

## Instalação automática

```bash
unzip portal_pedidos.zip && cd portal_pedidos
cp vendedores.exemplo.json vendedores.json      # edite com os seus vendedores
sudo ./instalar.sh
sudo nano /etc/systemd/system/portal-pedidos.service   # defina PORTAL_API_KEY
sudo systemctl daemon-reload
sudo systemctl enable --now portal-pedidos
curl -i http://127.0.0.1:8000/                   # deve responder 401
```

O script instala os pacotes, copia os arquivos para `/lodisa`, cria o ambiente virtual e registra o serviço. Troque `/lodisa` pela pasta que preferir nos arquivos `instalar.sh` e `portal-pedidos.service`.

## Instalação manual

```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip sqlite3
sudo mkdir -p /lodisa && sudo cp *.py index.html *.json requirements.txt /lodisa/
cd /lodisa && sudo python3 -m venv venv && sudo ./venv/bin/pip install -r requirements.txt
sudo cp portal-pedidos.service /etc/systemd/system/
```

## Variáveis de ambiente

Definidas no serviço (`Environment=`): `PORTAL_API_KEY`, `PORTAL_FILIAIS`, `FORNECEDOR_IPS_PERMITIDOS`. Se uma delas estiver no arquivo do serviço, vale no lugar do padrão do código. Para conferir: `sudo systemctl cat portal-pedidos`.

## Publicar na internet

O serviço escuta só em `127.0.0.1:8000`. Para o fornecedor alcançá-lo, use HTTPS por um proxy reverso (Caddy, nginx) ou um túnel, como o Tailscale Funnel:

```bash
sudo tailscale funnel --bg 8000
sudo tailscale funnel status
```

## Atualizar

1. Faça cópia dos arquivos que vai trocar (`cp main.py main.py.bak`).
2. Copie os arquivos novos para a pasta do serviço.
3. Mudou só o `index.html`: basta recarregar o navegador (Ctrl+F5). Mudou algum `.py`:

```bash
sudo systemctl restart portal-pedidos
sudo systemctl status portal-pedidos --no-pager
sudo journalctl -u portal-pedidos -n 30 --no-pager     # em caso de erro
```

O reinício leva poucos segundos. Os dados ficam no SQLite em disco.

## Banco de dados e backup

Todos os pedidos ficam em `pedidos.db`, na pasta em que o serviço roda. As colunas novas são criadas automaticamente ao iniciar.

```bash
mkdir -p /lodisa/backup
sqlite3 /lodisa/pedidos.db ".backup '/lodisa/backup/pedidos-$(date +%F).db'"
```

Agende essa cópia (cron) e guarde-a **fora da máquina**: um disco com defeito leva o banco junto.

### Definir o próximo número de pedido

O contador fica na tabela `contadores` e nunca volta sozinho. Para o próximo pedido ser o `PED-000070`:

```bash
sudo systemctl stop portal-pedidos
sqlite3 /lodisa/pedidos.db "INSERT INTO contadores (nome, valor) VALUES ('pedido', 69) ON CONFLICT(nome) DO UPDATE SET valor = 69;"
sudo systemctl start portal-pedidos
```

## Teste da API

```bash
PORTAL_URL=http://127.0.0.1:8000 PORTAL_API_KEY=SUA_CHAVE python3 teste_consumo_api.py
```
