"""Simula o sistema da LODISA: lista os pedidos pendentes (v2) e confirma o primeiro.
Uso: PORTAL_URL=https://SEU_HOST PORTAL_API_KEY=SUA_CHAVE python3 teste_consumo_api.py
"""
import os
import requests

URL = os.environ.get("PORTAL_URL", "http://127.0.0.1:8000")
HEADERS = {"x-api-key": os.environ.get("PORTAL_API_KEY", "troque-esta-chave-1234")}

r = requests.get(f"{URL}/v2/pedidos/pendentes", headers=HEADERS, timeout=30)
r.raise_for_status()
pedidos = r.json()
print(f"{len(pedidos)} pedido(s) pendente(s)")
for p in pedidos:
    print(f"- {p['codigo_pedido']} | {p['cliente']} | {p['total_itens']} itens | R$ {p['valor_total']:.2f}")

if pedidos and os.environ.get("CONFIRMAR") == "1":
    g = pedidos[0]["grupo_pedido"]
    c = requests.post(f"{URL}/v2/pedidos/{g}/confirmar", headers=HEADERS, timeout=30)
    print("Confirmação:", c.status_code, c.json())
