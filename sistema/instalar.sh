#!/bin/bash
# Instala o Portal de Pedidos em /lodisa (rode com sudo, dentro da pasta com os arquivos).
set -e
DEST=/lodisa
apt update && apt install -y python3 python3-venv python3-pip sqlite3
mkdir -p $DEST
[ -f vendedores.json ] || cp vendedores.exemplo.json vendedores.json   # use o cadastro real depois
cp main.py database.py planilha.py relatorio.py index.html vendedores.json condicoes_pagamento.json requirements.txt $DEST/
cd $DEST
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
cd - >/dev/null
cp portal-pedidos.service /etc/systemd/system/portal-pedidos.service
echo ""
echo "Agora edite a chave:  sudo nano /etc/systemd/system/portal-pedidos.service"
echo "Depois:  sudo systemctl daemon-reload && sudo systemctl enable --now portal-pedidos"
echo "Teste:   curl -i http://127.0.0.1:8000/   (deve pedir login: 401)"
