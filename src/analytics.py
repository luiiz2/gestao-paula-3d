"""Cálculos de BI, KPIs, preparação de DataFrames Plotly e exportação XLSX/CSV."""

from __future__ import annotations

import io
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from src.database import (
    STATUS_PEDIDOS,
    listar_insumos,
    listar_movimentacoes,
    listar_pedidos,
)

_HEADER_FILL = PatternFill(start_color="E8EEF5", end_color="E8EEF5", fill_type="solid")
_HEADER_FONT = Font(bold=True, color="1E293B")
_BRL_FORMAT = '"R$" #,##0.00'
_PCT_FORMAT = "0.00%"


def _classificar_estoque(qtd: float, minimo: float) -> str:
    if minimo > 0 and qtd <= minimo:
        return "Crítico"
    if minimo > 0 and qtd <= minimo * 1.25:
        return "Atenção"
    return "OK"


def carregar_dataframes(
    db_path: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Carrega pedidos, insumos e movimentações do SQLite já enriquecidos para BI."""
    pedidos_cols = [
        "id",
        "data_pedido",
        "cliente",
        "produto",
        "status",
        "insumo_principal_id",
        "insumo_nome",
        "insumo_unidade",
        "consumo_gramas",
        "custo_producao",
        "preco_venda",
        "prazo_entrega",
        "estoque_baixado",
        "criado_em",
    ]
    pedidos_raw = listar_pedidos(db_path)
    df_pedidos = pd.DataFrame(pedidos_raw) if pedidos_raw else pd.DataFrame(columns=pedidos_cols)
    if not df_pedidos.empty:
        df_pedidos["lucro_liquido"] = (
            df_pedidos["preco_venda"] - df_pedidos["custo_producao"]
        ).round(2)
        df_pedidos["margem_pct"] = df_pedidos.apply(
            lambda r: round((r["lucro_liquido"] / r["preco_venda"]) * 100, 2)
            if r["preco_venda"] > 0
            else 0.0,
            axis=1,
        )
        df_pedidos["mes_ano"] = df_pedidos["data_pedido"].astype(str).str.slice(0, 7)
    else:
        df_pedidos["lucro_liquido"] = pd.Series(dtype="float64")
        df_pedidos["margem_pct"] = pd.Series(dtype="float64")
        df_pedidos["mes_ano"] = pd.Series(dtype="object")

    insumos_cols = [
        "id",
        "nome",
        "categoria",
        "unidade",
        "quantidade_atual",
        "estoque_minimo",
        "custo_unitario",
        "atualizado_em",
    ]
    insumos_raw = listar_insumos(db_path)
    df_insumos = pd.DataFrame(insumos_raw) if insumos_raw else pd.DataFrame(columns=insumos_cols)
    if not df_insumos.empty:
        df_insumos["status_estoque"] = df_insumos.apply(
            lambda r: _classificar_estoque(
                float(r["quantidade_atual"]),
                float(r["estoque_minimo"]),
            ),
            axis=1,
        )
    else:
        df_insumos["status_estoque"] = pd.Series(dtype="object")

    mov_cols = [
        "id",
        "insumo_id",
        "insumo_nome",
        "unidade",
        "pedido_id",
        "tipo",
        "quantidade",
        "data",
        "observacao",
    ]
    mov_raw = listar_movimentacoes(db_path, limit=500)
    df_mov = pd.DataFrame(mov_raw) if mov_raw else pd.DataFrame(columns=mov_cols)

    return df_pedidos, df_insumos, df_mov


def filtrar_pedidos(
    df_pedidos: pd.DataFrame,
    *,
    data_inicio: date | None = None,
    data_fim: date | None = None,
    status_selecionados: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Aplica filtros de período e status ao DataFrame de pedidos."""
    if df_pedidos.empty:
        return df_pedidos.copy()

    df = df_pedidos.copy()
    if data_inicio is not None:
        df = df[df["data_pedido"] >= data_inicio.isoformat()]
    if data_fim is not None:
        df = df[df["data_pedido"] <= data_fim.isoformat()]
    if status_selecionados is not None:
        df = df[df["status"].isin(list(status_selecionados))]
    return df.reset_index(drop=True)


def calcular_kpis(
    df_pedidos: pd.DataFrame,
    *,
    data_referencia: date | None = None,
) -> dict[str, float | int]:
    """Calcula KPIs separando faturamento confirmado de pipeline (Orçamento)."""
    if df_pedidos.empty:
        return {
            "faturamento_total": 0.0,
            "lucro_liquido": 0.0,
            "margem_media_pct": 0.0,
            "ticket_medio": 0.0,
            "pipeline_orcamento": 0.0,
            "qtd_orcamentos": 0,
            "qtd_confirmados": 0,
            "filamento_consumido_kg": 0.0,
            "pedidos_em_aberto": 0,
            "pedidos_atrasados": 0,
        }

    ref = data_referencia or date.today()
    confirmados = df_pedidos[df_pedidos["status"] != "Orçamento"]
    orcamentos = df_pedidos[df_pedidos["status"] == "Orçamento"]

    faturamento = float(confirmados["preco_venda"].sum())
    lucro = float(confirmados["lucro_liquido"].sum())
    margem = (lucro / faturamento) * 100.0 if faturamento > 0 else 0.0
    qtd_confirmados = int(len(confirmados))
    ticket_medio = faturamento / qtd_confirmados if qtd_confirmados > 0 else 0.0

    pipeline_orcamento = float(orcamentos["preco_venda"].sum())
    qtd_orcamentos = int(len(orcamentos))

    # Considera o consumo efetivamente baixado (estoque_baixado == 1)
    consumidos = df_pedidos[df_pedidos["estoque_baixado"] == 1]
    filamento_kg = float(consumidos["consumo_gramas"].sum()) / 1000.0
    abertos = df_pedidos[df_pedidos["status"] != "Entregue"]
    em_aberto = int(len(abertos))

    ref_iso = ref.isoformat()
    atrasados = int(
        (
            abertos["prazo_entrega"].notna()
            & (abertos["prazo_entrega"].astype(str).str.slice(0, 10) < ref_iso)
            & (abertos["prazo_entrega"].astype(str).str.strip() != "")
        ).sum()
    )

    return {
        "faturamento_total": round(faturamento, 2),
        "lucro_liquido": round(lucro, 2),
        "margem_media_pct": round(margem, 2),
        "ticket_medio": round(ticket_medio, 2),
        "pipeline_orcamento": round(pipeline_orcamento, 2),
        "qtd_orcamentos": qtd_orcamentos,
        "qtd_confirmados": qtd_confirmados,
        "filamento_consumido_kg": round(filamento_kg, 3),
        "pedidos_em_aberto": em_aberto,
        "pedidos_atrasados": atrasados,
    }


def faturamento_lucro_por_mes(df_pedidos: pd.DataFrame) -> pd.DataFrame:
    """Série mensal de pedidos confirmados (exclui Orçamento) para gráfico Plotly."""
    confirmados = (
        df_pedidos[df_pedidos["status"] != "Orçamento"] if not df_pedidos.empty else df_pedidos
    )
    if confirmados.empty:
        return pd.DataFrame(columns=["mes_ano", "Indicador", "Valor"])

    agrupado = (
        confirmados.groupby("mes_ano", as_index=False)[["preco_venda", "lucro_liquido"]]
        .sum()
        .sort_values("mes_ano")
        .rename(columns={"preco_venda": "Faturamento", "lucro_liquido": "Lucro bruto est."})
    )
    return agrupado.melt(
        id_vars=["mes_ano"],
        value_vars=["Faturamento", "Lucro bruto est."],
        var_name="Indicador",
        value_name="Valor",
    )


def pedidos_por_status(df_pedidos: pd.DataFrame) -> pd.DataFrame:
    """Prepara contagem de pedidos respeitando a ordem operacional dos status."""
    if df_pedidos.empty:
        return pd.DataFrame(columns=["status", "quantidade"])

    contagem = df_pedidos.groupby("status", as_index=False).size()
    contagem = contagem.rename(columns={"size": "quantidade"})
    ordem = {st: idx for idx, st in enumerate(STATUS_PEDIDOS)}
    contagem["_ordem"] = contagem["status"].map(lambda s: ordem.get(s, 99))
    return contagem.sort_values("_ordem").drop(columns=["_ordem"]).reset_index(drop=True)


def top_produtos_lucrativos(df_pedidos: pd.DataFrame, top_n: int = 8) -> pd.DataFrame:
    """Produtos confirmados com maior lucro bruto estimado e classificação Curva ABC."""
    cols = ["produto", "lucro_liquido", "faturamento", "pedidos", "participacao_pct", "curva_abc"]
    confirmados = (
        df_pedidos[df_pedidos["status"] != "Orçamento"] if not df_pedidos.empty else df_pedidos
    )
    if confirmados.empty:
        return pd.DataFrame(columns=cols)

    agrupado = (
        confirmados.groupby("produto", as_index=False)
        .agg(
            lucro_liquido=("lucro_liquido", "sum"),
            faturamento=("preco_venda", "sum"),
            pedidos=("id", "count"),
        )
        .sort_values("lucro_liquido", ascending=False)
        .reset_index(drop=True)
    )
    total_lucro = float(agrupado["lucro_liquido"].sum())
    if total_lucro > 0:
        agrupado["participacao_pct"] = (agrupado["lucro_liquido"] / total_lucro) * 100.0
        acum = agrupado["participacao_pct"].cumsum()
        agrupado["curva_abc"] = [
            "A" if (pct_ac - pct_item) < 80.0 else ("B" if (pct_ac - pct_item) < 95.0 else "C")
            for pct_ac, pct_item in zip(acum, agrupado["participacao_pct"], strict=True)
        ]
    else:
        agrupado["participacao_pct"] = 0.0
        agrupado["curva_abc"] = "C"

    agrupado = agrupado.head(top_n)
    # Ordena crescente para exibição natural em gráfico de barras horizontais
    return agrupado.sort_values("lucro_liquido", ascending=True).reset_index(drop=True)[cols]


def resumo_financeiro_mensal(df_pedidos: pd.DataFrame) -> pd.DataFrame:
    """Consolidado mensal de pedidos confirmados (exclui Orçamento) para exportação."""
    colunas = [
        "mes_ano",
        "qtd_pedidos",
        "faturamento_total",
        "custo_total",
        "lucro_liquido",
        "margem_media_pct",
        "filamento_kg",
    ]
    confirmados = (
        df_pedidos[df_pedidos["status"] != "Orçamento"] if not df_pedidos.empty else df_pedidos
    )
    if confirmados.empty:
        return pd.DataFrame(columns=colunas)

    resumo = (
        confirmados.groupby("mes_ano", as_index=False)
        .agg(
            qtd_pedidos=("id", "count"),
            faturamento_total=("preco_venda", "sum"),
            custo_total=("custo_producao", "sum"),
            lucro_liquido=("lucro_liquido", "sum"),
            filamento_kg=("consumo_gramas", lambda s: round(float(s.sum()) / 1000.0, 3)),
        )
        .sort_values("mes_ano")
    )
    resumo["margem_media_pct"] = resumo.apply(
        lambda r: round(r["lucro_liquido"] / r["faturamento_total"], 4)
        if r["faturamento_total"] > 0
        else 0.0,
        axis=1,
    )
    return resumo[colunas].reset_index(drop=True)


def _estilizar_aba(
    ws: Worksheet,
    *,
    colunas_brl: set[int] | None = None,
    colunas_pct: set[int] | None = None,
) -> None:
    ws.freeze_panes = "A2"
    if ws.max_row >= 1 and ws.max_column >= 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"

    for cell in ws[1]:
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(vertical="center")

    colunas_brl = colunas_brl or set()
    colunas_pct = colunas_pct or set()
    for row_idx in range(2, ws.max_row + 1):
        for col_idx in colunas_brl:
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(cell.value, (int, float)):
                cell.number_format = _BRL_FORMAT
        for col_idx in colunas_pct:
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(cell.value, (int, float)):
                cell.number_format = _PCT_FORMAT

    for col_idx in range(1, ws.max_column + 1):
        letra = get_column_letter(col_idx)
        largura = 12
        for row_idx in range(1, min(ws.max_row, 200) + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                largura = max(largura, len(str(val)) + 3)
        ws.column_dimensions[letra].width = min(largura, 44)


def gerar_excel_bytes(
    df_pedidos: pd.DataFrame,
    df_resumo: pd.DataFrame,
    df_insumos: pd.DataFrame,
    df_movimentacoes: pd.DataFrame,
) -> bytes:
    """Gera pasta Excel (.xlsx) completa em memória pronta para download."""
    buffer = io.BytesIO()
    pedidos_exp = df_pedidos.drop(columns=["criado_em"], errors="ignore").copy()
    if "margem_pct" in pedidos_exp.columns:
        pedidos_exp["margem_pct"] = pedidos_exp["margem_pct"] / 100.0

    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df_resumo.to_excel(writer, sheet_name="Resumo_Financeiro", index=False)
        pedidos_exp.to_excel(writer, sheet_name="Pedidos", index=False)
        df_insumos.to_excel(writer, sheet_name="Estoque", index=False)
        df_movimentacoes.to_excel(writer, sheet_name="Movimentacoes", index=False)

        wb = writer.book
        _estilizar_aba(wb["Resumo_Financeiro"], colunas_brl={3, 4, 5}, colunas_pct={6})
        _estilizar_aba(wb["Pedidos"], colunas_brl={10, 11, 14}, colunas_pct={15})
        _estilizar_aba(wb["Estoque"], colunas_brl={7})
        _estilizar_aba(wb["Movimentacoes"])

    return buffer.getvalue()


def gerar_csv_bytes(df: pd.DataFrame) -> bytes:
    """Exporta DataFrame em CSV UTF-8 com BOM (compatível com acentos no Excel)."""
    return df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
