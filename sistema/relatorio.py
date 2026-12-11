"""
Geração de relatório em PDF de um pedido (todos os itens de um mesmo
grupo_pedido — ou seja, de uma mesma planilha enviada).

Layout inspirado no relatório de conferência que o próprio sistema do
fornecedor gera após o pedido ser lançado (cabeçalho do cliente, tabela de
itens, total), mas com identidade visual própria da Maystar.
"""
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER
from datetime import datetime

# --- Paleta de cores (identidade visual do relatório) ---
COR_PRINCIPAL = colors.HexColor("#132A4C")   # azul-marinho profundo (cabeçalho)
COR_ACENTO = colors.HexColor("#C9A24B")      # dourado discreto (linha de destaque)
COR_TEXTO = colors.HexColor("#1A1A1A")
COR_TEXTO_MUTED = colors.HexColor("#6B7280")
COR_LINHA = colors.HexColor("#E2E5EA")
COR_TABELA_HEADER = colors.HexColor("#132A4C")
COR_TABELA_ZEBRA = colors.HexColor("#F4F6F9")
COR_TOTAL_BG = colors.HexColor("#132A4C")


def _formatar_moeda(valor):
    if valor is None:
        return "—"
    try:
        return f"R$ {float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (ValueError, TypeError):
        return "—"


def _formatar_data(valor):
    if not valor:
        return "—"
    try:
        return datetime.fromisoformat(str(valor)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(valor)


def _texto_ou_traco(valor):
    return valor if valor not in (None, "") else "—"


def gerar_relatorio_pdf(cabecalho: dict, itens: list, caminho_saida: str):
    """
    Gera o PDF do relatório de pedido.

    cabecalho: dict com os campos de nível pedido (cliente, cnpj_cpf, ie,
        endereco, bairro, cep, cidade, uf, vendedor, transportadora,
        tipo_frete, redespacho, redespacho_por_conta_de, cond_pagamento,
        nr_pedido_cliente, data_pedido, observacoes, grupo_pedido, aba_origem)
    itens: lista de dicts, cada um um produto do pedido (codigo_produto,
        descricao_produto, categoria, quantidade, valor_unitario, valor_final)
    caminho_saida: caminho do arquivo .pdf a ser escrito
    """
    doc = SimpleDocTemplate(
        caminho_saida,
        pagesize=A4,
        topMargin=18 * mm,
        bottomMargin=16 * mm,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        title=f"Pedido - {cabecalho.get('cliente', '')}",
    )

    styles = getSampleStyleSheet()

    estilo_marca = ParagraphStyle(
        "Marca", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=20, textColor=colors.white, leading=22,
    )
    estilo_marca_sub = ParagraphStyle(
        "MarcaSub", parent=styles["Normal"], fontName="Helvetica",
        fontSize=9, textColor=colors.HexColor("#C7D2E0"), leading=12,
    )
    estilo_doc_titulo = ParagraphStyle(
        "DocTitulo", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=12, textColor=colors.white, alignment=TA_RIGHT, leading=14,
    )
    estilo_doc_meta = ParagraphStyle(
        "DocMeta", parent=styles["Normal"], fontName="Helvetica",
        fontSize=8.5, textColor=colors.HexColor("#C7D2E0"), alignment=TA_RIGHT, leading=11,
    )
    estilo_label = ParagraphStyle(
        "Label", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=7.5, textColor=COR_TEXTO_MUTED, leading=10,
    )
    estilo_valor = ParagraphStyle(
        "Valor", parent=styles["Normal"], fontName="Helvetica",
        fontSize=9.5, textColor=COR_TEXTO, leading=12,
    )
    estilo_secao = ParagraphStyle(
        "Secao", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=8.5, textColor=COR_PRINCIPAL, leading=12, spaceBefore=2, spaceAfter=6,
    )
    estilo_obs = ParagraphStyle(
        "Obs", parent=styles["Normal"], fontName="Helvetica-Oblique",
        fontSize=9, textColor=COR_TEXTO, leading=12,
    )

    story = []

    # ---------------- Cabeçalho com faixa de marca ----------------
    grupo_curto = (cabecalho.get("grupo_pedido") or "")[:8].upper()
    doc_meta_texto = (
        f"Nº Referência: {grupo_curto or '—'}<br/>"
        f"Emissão: {_formatar_data(cabecalho.get('data_pedido'))}<br/>"
        f"Gerado em: {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    )
    faixa_marca = Table(
        [[
            Paragraph("MAYSTAR", estilo_marca),
            Paragraph("RELATÓRIO DE PEDIDO", estilo_doc_titulo),
        ], [
            Paragraph("Grupo Maystar Cosméticos", estilo_marca_sub),
            Paragraph(doc_meta_texto, estilo_doc_meta),
        ]],
        colWidths=[100 * mm, 78 * mm],
    )
    faixa_marca.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), COR_PRINCIPAL),
        ("LEFTPADDING", (0, 0), (0, -1), 14),
        ("RIGHTPADDING", (-1, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (-1, 0), 12),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 12),
        ("TOPPADDING", (0, 1), (-1, 1), 2),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(faixa_marca)
    story.append(HRFlowable(width="100%", thickness=2.2, color=COR_ACENTO, spaceAfter=14))

    # ---------------- Bloco: dados do cliente e do pedido ----------------
    endereco_completo = ", ".join(filter(None, [
        cabecalho.get("endereco"),
        cabecalho.get("bairro"),
    ])) or "—"
    cidade_uf = ", ".join(filter(None, [
        cabecalho.get("cidade"),
        cabecalho.get("uf"),
    ])) or "—"

    def campo(label, valor):
        return [Paragraph(label.upper(), estilo_label), Paragraph(_texto_ou_traco(valor), estilo_valor)]

    linha1 = [
        campo("Cliente", cabecalho.get("cliente")),
        campo("CNPJ / CPF", cabecalho.get("cnpj_cpf")),
        campo("Inscrição Estadual", cabecalho.get("ie")),
    ]
    linha2 = [
        campo("Endereço", endereco_completo),
        campo("Cidade / UF", cidade_uf),
        campo("CEP", cabecalho.get("cep")),
    ]
    linha3 = [
        campo("Vendedor", cabecalho.get("vendedor")),
        campo("Cond. Pagamento", cabecalho.get("cond_pagamento")),
        campo("Nr. Pedido Cliente", cabecalho.get("nr_pedido_cliente")),
    ]
    linha4 = [
        campo("Transportadora", cabecalho.get("transportadora")),
        campo("Tipo de Frete", cabecalho.get("tipo_frete")),
        campo("Redespacho", f"{cabecalho.get('redespacho') or 'Não'} — por conta de: {cabecalho.get('redespacho_por_conta_de') or '—'}"),
    ]

    def linha_para_tabela(linha):
        return [c[0] for c in linha], [c[1] for c in linha]

    dados_info = []
    for linha in [linha1, linha2, linha3, linha4]:
        labels, valores = linha_para_tabela(linha)
        dados_info.append(labels)
        dados_info.append(valores)

    tabela_info = Table(dados_info, colWidths=[59.3 * mm] * 3)
    tabela_info.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
        ("BOTTOMPADDING", (0, 3), (-1, 3), 8),
        ("BOTTOMPADDING", (0, 5), (-1, 5), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(tabela_info)
    story.append(Spacer(1, 6))

    observacoes = cabecalho.get("observacoes")
    if observacoes:
        story.append(HRFlowable(width="100%", thickness=0.6, color=COR_LINHA, spaceBefore=2, spaceAfter=8))
        story.append(Paragraph("OBSERVAÇÕES", estilo_label))
        story.append(Spacer(1, 2))
        story.append(Paragraph(observacoes, estilo_obs))

    story.append(Spacer(1, 12))
    story.append(Paragraph("ITENS DO PEDIDO", estilo_secao))

    # ---------------- Tabela de itens ----------------
    estilo_cel_header = ParagraphStyle(
        "CelHeader", fontName="Helvetica-Bold", fontSize=8, textColor=colors.white,
        leading=10,
    )
    estilo_cel = ParagraphStyle(
        "Cel", fontName="Helvetica", fontSize=8.5, textColor=COR_TEXTO, leading=11,
    )
    estilo_cel_num = ParagraphStyle(
        "CelNum", parent=estilo_cel, alignment=TA_RIGHT,
    )
    estilo_cel_center = ParagraphStyle(
        "CelCenter", parent=estilo_cel, alignment=TA_CENTER,
    )

    cabecalho_tabela = [
        Paragraph("Código", estilo_cel_header),
        Paragraph("Descrição", estilo_cel_header),
        Paragraph("Categoria", estilo_cel_header),
        Paragraph("Qtd.", estilo_cel_header),
        Paragraph("Vl. Unit.", estilo_cel_header),
        Paragraph("Vl. Total", estilo_cel_header),
    ]

    linhas_tabela = [cabecalho_tabela]
    total_geral = 0.0
    for item in itens:
        valor_final = item.get("valor_final")
        valor_calculo = valor_final if valor_final is not None else item.get("valor_total")
        total_geral += float(valor_calculo or 0)

        categoria = item.get("categoria") or "—"
        if len(categoria) > 34:
            categoria = categoria[:31] + "..."

        linhas_tabela.append([
            Paragraph(_texto_ou_traco(item.get("codigo_produto")), estilo_cel),
            Paragraph(_texto_ou_traco(item.get("descricao_produto")), estilo_cel),
            Paragraph(categoria, estilo_cel),
            Paragraph(f"{item.get('quantidade', 0):.2f}".rstrip("0").rstrip("."), estilo_cel_center),
            Paragraph(_formatar_moeda(item.get("valor_unitario")), estilo_cel_num),
            Paragraph(_formatar_moeda(valor_calculo), estilo_cel_num),
        ])

    tabela_itens = Table(
        linhas_tabela,
        colWidths=[30 * mm, 54 * mm, 32 * mm, 12 * mm, 25 * mm, 25 * mm],
        repeatRows=1,
    )

    estilo_tabela = [
        ("BACKGROUND", (0, 0), (-1, 0), COR_TABELA_HEADER),
        ("TOPPADDING", (0, 0), (-1, 0), 7),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 7),
        ("TOPPADDING", (0, 1), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, COR_LINHA),
        ("LINEBELOW", (0, 0), (-1, 0), 0, COR_TABELA_HEADER),
    ]
    for i in range(1, len(linhas_tabela)):
        if i % 2 == 0:
            estilo_tabela.append(("BACKGROUND", (0, i), (-1, i), COR_TABELA_ZEBRA))
    tabela_itens.setStyle(TableStyle(estilo_tabela))
    story.append(tabela_itens)

    # ---------------- Total geral ----------------
    story.append(Spacer(1, 0))
    tabela_total = Table(
        [[
            Paragraph(f"{len(itens)} item(ns)", ParagraphStyle(
                "TotalItens", fontName="Helvetica", fontSize=9, textColor=COR_TEXTO_MUTED)),
            Paragraph("TOTAL GERAL", ParagraphStyle(
                "TotalLabel", fontName="Helvetica-Bold", fontSize=10, textColor=colors.white, alignment=TA_RIGHT)),
            Paragraph(_formatar_moeda(total_geral), ParagraphStyle(
                "TotalValor", fontName="Helvetica-Bold", fontSize=13, textColor=colors.white, alignment=TA_RIGHT)),
        ]],
        colWidths=[82 * mm, 40 * mm, 56 * mm],
    )
    tabela_total.setStyle(TableStyle([
        ("BACKGROUND", (1, 0), (-1, -1), COR_TOTAL_BG),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ("LEFTPADDING", (0, 0), (0, -1), 6),
        ("RIGHTPADDING", (1, 0), (1, -1), 10),
        ("RIGHTPADDING", (2, 0), (2, -1), 12),
    ]))
    story.append(tabela_total)

    # ---------------- Rodapé ----------------
    def rodape(canvas, doc_):
        canvas.saveState()
        canvas.setStrokeColor(COR_LINHA)
        canvas.setLineWidth(0.5)
        canvas.line(16 * mm, 12 * mm, A4[0] - 16 * mm, 12 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(COR_TEXTO_MUTED)
        canvas.drawString(16 * mm, 8 * mm, "Documento gerado automaticamente pelo Portal de Pedidos — Maystar")
        canvas.drawRightString(A4[0] - 16 * mm, 8 * mm, f"Página {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=rodape, onLaterPages=rodape)
