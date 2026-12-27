"""Aplicação web Gestão Paula 3D — console de operações, pedidos, estoque e relatórios."""

from __future__ import annotations

import os
from datetime import date, timedelta
from html import escape
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

from src.alerts import disparar_alertas_whatsapp
from src.analytics import (
    calcular_kpis,
    carregar_dataframes,
    faturamento_lucro_por_mes,
    filtrar_pedidos,
    gerar_csv_bytes,
    gerar_excel_bytes,
    pedidos_por_status,
    resumo_financeiro_mensal,
    top_produtos_lucrativos,
)
from src.database import (
    STATUS_PEDIDOS,
    UNIDADES_INSUMO,
    atualizar_parametros_insumo,
    atualizar_status_pedido,
    banco_vazio,
    criar_insumo,
    criar_pedido,
    get_db_path,
    limpar_dados,
    listar_insumos,
    listar_insumos_criticos,
    registrar_movimentacao_insumo,
)
from src.seed import inicializar_banco_e_seed_se_vazio, popular_banco_demo

load_dotenv(override=False)

ABAS: tuple[str, ...] = (
    "Visão Geral",
    "Pedidos",
    "Estoque e Alertas",
    "Relatórios",
)

PROXIMO_STATUS: dict[str, str] = {
    "Orçamento": "Fila de Impressão",
    "Fila de Impressão": "Pintura/Acabamento",
    "Pintura/Acabamento": "Pronto",
    "Pronto": "Entregue",
}

ROTULO_PROXIMO_STATUS: dict[str, str] = {
    "Fila de Impressão": "Iniciar impressão",
    "Pintura/Acabamento": "Enviar p/ pintura",
    "Pronto": "Marcar pronto",
    "Entregue": "Confirmar entrega",
}

ESTILO_TAG_STATUS: dict[str, tuple[str, str, str]] = {
    "Orçamento": ("#F3F4F6", "#D1D5DB", "#374151"),
    "Fila de Impressão": ("#EFF6FF", "#BFDBFE", "#1E40AF"),
    "Pintura/Acabamento": ("#FFFBEB", "#FDE68A", "#92400E"),
    "Pronto": ("#ECFDF5", "#A7F3D0", "#065F46"),
    "Entregue": ("#F9FAFB", "#E5E7EB", "#4B5563"),
}

ESTILO_TAG_ESTOQUE: dict[str, tuple[str, str, str, str]] = {
    "Crítico": ("#FEF2F2", "#FECACA", "#991B1B", "#B42318"),
    "Atenção": ("#FFFBEB", "#FDE68A", "#92400E", "#B54708"),
    "OK": ("#ECFDF5", "#A7F3D0", "#065F46", "#067647"),
}


def _injetar_estilo() -> None:
    """Define sistema visual corporativo sóbrio (estilo painel de varejo)."""
    st.markdown(
        """
        <style>
        html, body, [class*="css"] {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
                         "Helvetica Neue", Arial, sans-serif;
        }
        .block-container {
            padding-top: 1.25rem;
            padding-bottom: 2.5rem;
            max-width: 1240px;
        }
        section[data-testid="stSidebar"] {
            background-color: #FFFFFF;
            border-right: 1px solid #E5E7EB;
        }
        .p3d-brand {
            font-size: 0.95rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            color: #0F172A;
            text-transform: uppercase;
            margin: 0;
        }
        .p3d-brand-sub {
            font-size: 0.78rem;
            color: #6B7280;
            margin: 2px 0 12px 0;
        }
        .p3d-header {
            border-bottom: 1px solid #E5E7EB;
            padding-bottom: 12px;
            margin-bottom: 16px;
        }
        .p3d-title {
            font-size: 1.45rem;
            font-weight: 600;
            color: #111827;
            letter-spacing: -0.02em;
            margin: 0;
            line-height: 1.25;
        }
        .p3d-subtitle {
            font-size: 0.875rem;
            color: #4B5563;
            margin: 4px 0 0 0;
        }
        .p3d-section-title {
            font-size: 0.95rem;
            font-weight: 600;
            color: #111827;
            margin: 18px 0 8px 0;
            letter-spacing: -0.01em;
        }
        .p3d-alert {
            background: #FFFFFF;
            border: 1px solid #FECACA;
            border-left: 4px solid #B42318;
            border-radius: 6px;
            padding: 10px 14px;
            color: #7A271A;
            font-size: 0.86rem;
            line-height: 1.4;
        }
        .p3d-ok-strip {
            background: #FFFFFF;
            border: 1px solid #A7F3D0;
            border-left: 4px solid #067647;
            border-radius: 6px;
            padding: 10px 14px;
            color: #065F46;
            font-size: 0.86rem;
            line-height: 1.4;
        }
        [data-testid="stMetric"] {
            background: #FFFFFF;
            border: 1px solid #D1D5DB;
            border-radius: 6px;
            padding: 13px 15px;
            box-shadow: 0 1px 2px rgba(17, 24, 39, 0.03);
        }
        [data-testid="stMetricLabel"] {
            color: #4B5563;
            font-size: 0.72rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            white-space: normal;
        }
        [data-testid="stMetricValue"] {
            color: #111827;
            font-weight: 600;
            font-size: clamp(1.08rem, 1.45vw, 1.45rem);
            font-variant-numeric: tabular-nums;
        }
        .p3d-tag {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 0.73rem;
            font-weight: 600;
            line-height: 1.4;
            border: 1px solid transparent;
            white-space: nowrap;
        }
        .p3d-meta {
            color: #6B7280;
            font-size: 0.80rem;
            margin-top: 2px;
            font-variant-numeric: tabular-nums;
        }
        .p3d-val {
            color: #111827;
            font-weight: 600;
            font-size: 0.92rem;
            font-variant-numeric: tabular-nums;
        }
        .p3d-due-late {
            color: #B42318;
            font-weight: 600;
            font-size: 0.82rem;
        }
        .p3d-due-soon {
            color: #B54708;
            font-weight: 600;
            font-size: 0.82rem;
        }
        .p3d-due-ok {
            color: #4B5563;
            font-size: 0.82rem;
        }
        .p3d-bar-track {
            width: 100%;
            height: 6px;
            background: #E5E7EB;
            border-radius: 3px;
            overflow: hidden;
            margin-top: 8px;
        }
        .p3d-bar-fill {
            height: 100%;
            border-radius: 3px;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background: #FFFFFF;
            border-radius: 6px !important;
            border-color: #E5E7EB !important;
            box-shadow: 0 1px 2px rgba(17, 24, 39, 0.02);
        }
        button[kind="primary"] {
            background-color: #0F172A;
            border-color: #0F172A;
            color: #FFFFFF;
            border-radius: 6px;
            font-weight: 500;
            font-size: 0.85rem;
        }
        button[kind="primary"]:hover {
            background-color: #1E293B;
            border-color: #1E293B;
        }
        button[kind="secondary"] {
            border-radius: 6px;
            border-color: #D1D5DB;
            color: #111827;
            font-weight: 500;
            font-size: 0.85rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _cabecalho(titulo: str, subtitulo: str) -> None:
    st.markdown(
        f'<div class="p3d-header">'
        f'<h1 class="p3d-title">{escape(titulo)}</h1>'
        f'<p class="p3d-subtitle">{escape(subtitulo)}</p>'
        f"</div>",
        unsafe_allow_html=True,
    )


def _formatar_brl(valor: float) -> str:
    """Formata número float como moeda brasileira (R$ 1.234,56)."""
    texto = f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {texto}"


def _formatar_data_br(iso: str | None) -> str:
    """Converte YYYY-MM-DD para DD/MM/YYYY."""
    if not iso or str(iso).strip() in {"", "None", "nan", "NaT"}:
        return "Sem prazo"
    try:
        return date.fromisoformat(str(iso)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(iso)


def _tag_status_html(status: str) -> str:
    bg, bd, fg = ESTILO_TAG_STATUS.get(status, ("#F3F4F6", "#D1D5DB", "#374151"))
    return (
        f'<span class="p3d-tag" style="background:{bg};border-color:{bd};color:{fg};">'
        f"{escape(status)}</span>"
    )


def _tag_estoque_html(status: str) -> tuple[str, str]:
    rotulo = "Normal" if status == "OK" else status
    bg, bd, fg, bar = ESTILO_TAG_ESTOQUE.get(status, ("#F3F4F6", "#D1D5DB", "#374151", "#6B7280"))
    html = (
        f'<span class="p3d-tag" style="background:{bg};border-color:{bd};color:{fg};">'
        f"{escape(rotulo)}</span>"
    )
    return html, bar


def _prazo_html(prazo_iso: str | None, status: str) -> str:
    if status == "Entregue" or not prazo_iso:
        return f'<span class="p3d-due-ok">{escape(_formatar_data_br(prazo_iso))}</span>'
    try:
        prazo = date.fromisoformat(str(prazo_iso)[:10])
    except ValueError:
        return f'<span class="p3d-due-ok">{escape(str(prazo_iso))}</span>'
    dias = (prazo - date.today()).days
    data_br = prazo.strftime("%d/%m/%Y")
    if dias < 0:
        return f'<span class="p3d-due-late">Atrasado ({data_br})</span>'
    if dias == 0:
        return f'<span class="p3d-due-soon">Vence hoje ({data_br})</span>'
    if dias <= 3:
        return f'<span class="p3d-due-soon">Em {dias}d ({data_br})</span>'
    return f'<span class="p3d-due-ok">{data_br}</span>'


def _ir_para_aba(aba_destino: str, abrir_novo_pedido: bool = False) -> None:
    """Redireciona para outra aba na próxima renderização sem violar chave do widget."""
    st.session_state["nav_aba_destino"] = aba_destino
    if abrir_novo_pedido:
        st.session_state["abrir_novo_pedido"] = True
    st.rerun()


def _auto_seed_habilitado() -> bool:
    valor = os.getenv("AUTO_SEED_IF_EMPTY", "").strip()
    if not valor:
        try:
            bruto = st.secrets.get("AUTO_SEED_IF_EMPTY", "false")
            valor = str(bruto).strip() if bruto is not None else "false"
        except Exception:
            valor = "false"
    return valor.lower() in {"1", "true", "yes", "sim"}


def _inicializar_banco() -> Path:
    db_path = get_db_path()
    chave_sessao = "paula3d_db_pronto_para"
    if st.session_state.get(chave_sessao) != str(db_path):
        db_path, seeded = inicializar_banco_e_seed_se_vazio(
            db_path,
            auto_seed=_auto_seed_habilitado(),
        )
        st.session_state[chave_sessao] = str(db_path)
        if seeded:
            st.session_state["paula3d_flash_ok"] = (
                "Base de demonstração carregada (2 meses de registros fictícios)."
            )
    return db_path


def _flash_set(mensagem: str) -> None:
    st.session_state["paula3d_flash_ok"] = mensagem


def _flash_show() -> None:
    mensagem = st.session_state.pop("paula3d_flash_ok", None)
    if mensagem:
        st.success(mensagem)


def _estilo_linha_estoque(row: pd.Series) -> list[str]:
    status = row.get("Status")
    if status == "Crítico":
        return ["background-color: #FEF2F2; color: #991B1B; font-weight: 600;"] * len(row)
    if status == "Atenção":
        return ["background-color: #FFFBEB; color: #92400E; font-weight: 600;"] * len(row)
    return ["background-color: #ECFDF5; color: #065F46;"] * len(row)


# ---------------------------------------------------------------------------
# Aba 1 — Visão Geral
# ---------------------------------------------------------------------------


def _render_dashboard(db_path: Path) -> None:
    _cabecalho(
        "Visão Geral",
        "Desempenho comercial, pedidos em aberto e posição de estoque.",
    )

    a1, a2, a3 = st.columns(3)
    if a1.button("Novo pedido", type="primary", width="stretch", key="home_novo_ped"):
        _ir_para_aba(ABAS[1], abrir_novo_pedido=True)
    if a2.button("Gerenciar estoque", width="stretch", key="home_ir_estoque"):
        _ir_para_aba(ABAS[2])
    if a3.button("Exportar relatório", width="stretch", key="home_ir_rel"):
        _ir_para_aba(ABAS[3])

    criticos = listar_insumos_criticos(db_path)
    if criticos:
        itens_txt = " · ".join(
            f"<strong>{escape(str(c['nome']))}</strong> "
            f"({c['quantidade_atual']:.0f}/{c['estoque_minimo']:.0f} {escape(str(c['unidade']))})"
            for c in criticos
        )
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        col_err, col_go = st.columns([4.2, 1.2], vertical_alignment="center")
        col_err.markdown(
            f'<div class="p3d-alert"><strong>Estoque abaixo do mínimo:</strong> '
            f"{len(criticos)} item(ns) — {itens_txt}.</div>",
            unsafe_allow_html=True,
        )
        if col_go.button("Repor estoque", width="stretch", key="home_repor_agora"):
            _ir_para_aba(ABAS[2])

    df_pedidos, df_insumos, _ = carregar_dataframes(db_path)

    if df_pedidos.empty and df_insumos.empty:
        st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(
                '<p class="p3d-title" style="font-size:1.1rem;">Nenhum dado cadastrado</p>'
                '<p class="p3d-subtitle" style="margin-bottom:14px;">'
                "Cadastre seus insumos e pedidos reais ou carregue dados de demonstração "
                "para visualizar os gráficos e indicadores.</p>",
                unsafe_allow_html=True,
            )
            e1, e2, _ = st.columns([2.2, 1.4, 1.4])
            if e1.button(
                "Carregar dados de demonstração",
                type="primary",
                width="stretch",
                key="home_btn_demo",
            ):
                popular_banco_demo(db_path, limpar_antes=False)
                _flash_set("Dados de demonstração carregados (8 insumos e 36 pedidos).")
                st.rerun()
            if e2.button(
                "Cadastrar insumo",
                width="stretch",
                key="home_btn_cad_ins",
            ):
                _ir_para_aba(ABAS[2])
        return

    if not df_pedidos.empty:
        min_data = date.fromisoformat(str(df_pedidos["data_pedido"].min()))
        max_data = date.fromisoformat(str(df_pedidos["data_pedido"].max()))
    else:
        min_data = date.today() - timedelta(days=60)
        max_data = date.today()

    if st.session_state.pop("bi_reset_filtros", False):
        st.session_state["bi_data_ini"] = min_data
        st.session_state["bi_data_fim"] = max_data
        st.session_state["bi_status_sel"] = list(STATUS_PEDIDOS)

    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    with st.expander("Filtros de período e status", expanded=False):
        with st.form("form_filtros_bi", border=False):
            c_ini, c_fim, c_st = st.columns([1, 1, 2])
            data_inicio = c_ini.date_input(
                "Data inicial", value=min_data, format="DD/MM/YYYY", key="bi_data_ini"
            )
            data_fim = c_fim.date_input(
                "Data final", value=max_data, format="DD/MM/YYYY", key="bi_data_fim"
            )
            status_sel = c_st.multiselect(
                "Status dos pedidos",
                options=list(STATUS_PEDIDOS),
                default=list(STATUS_PEDIDOS),
                key="bi_status_sel",
            )
            fb1, fb2, _ = st.columns([1.2, 1.4, 2.4])
            aplicou = fb1.form_submit_button("Aplicar filtros", type="primary", width="stretch")
            limpou = fb2.form_submit_button("Restaurar filtros", width="stretch")
        if limpou:
            st.session_state["bi_reset_filtros"] = True
            st.rerun()
        if aplicou:
            st.toast("Filtros aplicados.")

    if data_inicio > data_fim:
        st.warning("A data inicial não pode ser posterior à data final.")
        return

    df_filtrado = filtrar_pedidos(
        df_pedidos,
        data_inicio=data_inicio,
        data_fim=data_fim,
        status_selecionados=status_sel,
    )
    st.caption(
        f"Período exibido: {data_inicio.strftime('%d/%m/%Y')} a {data_fim.strftime('%d/%m/%Y')} · "
        f"{len(df_filtrado)} de {len(df_pedidos)} pedidos "
        f"(base disponível: {min_data.strftime('%d/%m/%Y')} a {max_data.strftime('%d/%m/%Y')})"
    )
    kpis = calcular_kpis(df_filtrado)

    k1, k2, k3 = st.columns(3)
    k1.metric(
        "Faturamento confirmado",
        _formatar_brl(float(kpis["faturamento_total"])),
        help="Soma de pedidos confirmados (exclui registros ainda em Orçamento).",
    )
    k2.metric(
        "Lucro bruto estimado",
        _formatar_brl(float(kpis["lucro_liquido"])),
        help=(
            "Faturamento confirmado menos custo de produção estimado. "
            "Não desconta despesas fixas (energia, impostos ou aluguel)."
        ),
    )
    k3.metric(
        "Margem média",
        f"{float(kpis['margem_media_pct']):.1f}%".replace(".", ","),
        help="Percentual médio de lucro bruto sobre o faturamento confirmado.",
    )
    k4, k5, k6 = st.columns(3)
    k4.metric(
        "Ticket médio",
        _formatar_brl(float(kpis["ticket_medio"])),
        help="Faturamento confirmado dividido pelo número de pedidos confirmados.",
    )
    k5.metric(
        "Pipeline em orçamento",
        _formatar_brl(float(kpis["pipeline_orcamento"])),
        help="Valor total em Orçamento (separado do faturamento realizado).",
    )
    k6.metric(
        "Pedidos em aberto",
        str(kpis["pedidos_em_aberto"]),
        help="Pedidos ainda não entregues (inclui orçamentos e produção).",
    )
    st.caption(
        f"Pedidos confirmados: {kpis['qtd_confirmados']} · "
        f"Orçamentos no funil: {kpis['qtd_orcamentos']} · "
        f"Em atraso: {kpis['pedidos_atrasados']} · "
        f"Filamento baixado: {float(kpis['filamento_consumido_kg']):.2f} kg".replace(".", ",")
    )

    if df_filtrado.empty:
        st.info("Nenhum pedido encontrado para os filtros aplicados.")
        return

    abertos = df_filtrado[df_filtrado["status"] != "Entregue"].copy()
    if not abertos.empty:
        abertos["prazo_sort"] = abertos["prazo_entrega"].fillna("9999-12-31")
        abertos = abertos.sort_values(["prazo_sort", "id"]).head(5)
        st.markdown('<p class="p3d-section-title">Próximas entregas</p>', unsafe_allow_html=True)
        for _, row in abertos.iterrows():
            with st.container(border=True):
                c_info, c_st_badge, c_prazo, c_acao = st.columns(
                    [3.2, 1.9, 1.5, 1.7], vertical_alignment="center"
                )
                c_info.markdown(
                    f'<div class="p3d-val">#{int(row["id"])} · {escape(str(row["cliente"]))}</div>'
                    f'<div class="p3d-meta">{escape(str(row["produto"]))} · '
                    f"{_formatar_brl(float(row['preco_venda']))}</div>",
                    unsafe_allow_html=True,
                )
                c_st_badge.markdown(_tag_status_html(str(row["status"])), unsafe_allow_html=True)
                c_prazo.markdown(
                    _prazo_html(row.get("prazo_entrega"), str(row["status"])),
                    unsafe_allow_html=True,
                )
                proximo = PROXIMO_STATUS.get(str(row["status"]))
                if proximo:
                    if c_acao.button(
                        ROTULO_PROXIMO_STATUS[proximo],
                        key=f"home_adv_{int(row['id'])}",
                        width="stretch",
                    ):
                        try:
                            _, msg = atualizar_status_pedido(db_path, int(row["id"]), proximo)
                            _flash_set(msg)
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))

    st.divider()
    g1, g2 = st.columns([3, 2])

    with g1:
        st.markdown(
            '<p class="p3d-section-title">Faturamento e lucro bruto est. (mensal)</p>',
            unsafe_allow_html=True,
        )
        df_mensal = faturamento_lucro_por_mes(df_filtrado)
        fig_mes = px.bar(
            df_mensal,
            x="mes_ano",
            y="Valor",
            color="Indicador",
            barmode="group",
            text_auto=".2s",
            color_discrete_map={"Faturamento": "#111827", "Lucro bruto est.": "#0B6E4F"},
            labels={"mes_ano": "", "Valor": "R$", "Indicador": ""},
        )
        fig_mes.update_layout(
            margin=dict(t=42, b=24, l=12, r=12),
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="left",
                x=0,
                title_text="",
                font=dict(size=12, color="#374151"),
            ),
            paper_bgcolor="#FFFFFF",
            plot_bgcolor="#FFFFFF",
            xaxis=dict(
                type="category",
                showgrid=False,
                linecolor="#E5E7EB",
                tickfont=dict(color="#4B5563"),
            ),
            yaxis=dict(gridcolor="#E5E7EB", tickfont=dict(color="#4B5563")),
            font=dict(family="Segoe UI, Arial, sans-serif", color="#111827"),
        )
        st.plotly_chart(fig_mes, width="stretch")

    with g2:
        st.markdown(
            '<p class="p3d-section-title">Distribuição por status</p>',
            unsafe_allow_html=True,
        )
        df_status = pedidos_por_status(df_filtrado)
        fig_status = px.pie(
            df_status,
            names="status",
            values="quantidade",
            hole=0.52,
            color="status",
            color_discrete_map={
                "Orçamento": "#6B7280",
                "Fila de Impressão": "#1D4ED8",
                "Pintura/Acabamento": "#B54708",
                "Pronto": "#067647",
                "Entregue": "#CBD5E1",
            },
        )
        fig_status.update_traces(textposition="inside", textinfo="value+percent")
        fig_status.update_layout(
            margin=dict(t=12, b=52, l=10, r=10),
            legend=dict(
                orientation="h",
                yanchor="top",
                y=-0.04,
                xanchor="center",
                x=0.5,
                title_text="",
                font=dict(size=11, color="#374151"),
            ),
            paper_bgcolor="#FFFFFF",
            font=dict(family="Segoe UI, Arial, sans-serif", color="#111827"),
        )
        st.plotly_chart(fig_status, width="stretch")

    st.markdown(
        '<p class="p3d-section-title">Produtos com maior lucro bruto est. (Curva ABC)</p>',
        unsafe_allow_html=True,
    )
    df_top = top_produtos_lucrativos(df_filtrado, top_n=8)
    if not df_top.empty:
        df_top = df_top.copy()
        df_top["rotulo"] = df_top.apply(
            lambda r: (
                f"R$ {r['lucro_liquido']:.2f} ({r['participacao_pct']:.1f}% · {r['curva_abc']})"
            ),
            axis=1,
        )
        fig_top = px.bar(
            df_top,
            x="lucro_liquido",
            y="produto",
            orientation="h",
            text="rotulo",
            color="curva_abc",
            color_discrete_map={"A": "#0F172A", "B": "#64748B", "C": "#CBD5E1"},
            category_orders={"curva_abc": ["A", "B", "C"]},
            labels={"lucro_liquido": "Lucro bruto est. (R$)", "produto": "", "curva_abc": "Classe"},
        )
        fig_top.update_traces(textposition="outside", cliponaxis=False)
        fig_top.update_layout(
            margin=dict(t=16, b=24, l=12, r=145),
            height=360,
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="left",
                x=0,
                title_text="Curva ABC: ",
                font=dict(size=11, color="#374151"),
            ),
            paper_bgcolor="#FFFFFF",
            plot_bgcolor="#FFFFFF",
            xaxis=dict(gridcolor="#E5E7EB", tickfont=dict(color="#4B5563")),
            yaxis=dict(
                categoryorder="total ascending",
                showgrid=False,
                tickfont=dict(color="#111827"),
            ),
            font=dict(family="Segoe UI, Arial, sans-serif", color="#111827"),
        )
        st.plotly_chart(fig_top, width="stretch")
    else:
        st.info("Ainda não há pedidos confirmados neste recorte.")


# ---------------------------------------------------------------------------
# Aba 2 — Pedidos
# ---------------------------------------------------------------------------


def _render_pedidos(db_path: Path) -> None:
    _cabecalho(
        "Pedidos",
        "Cadastro de encomendas e acompanhamento de status. A baixa do filamento "
        "ocorre uma única vez ao iniciar a impressão ou marcar como pronto.",
    )

    insumos = listar_insumos(db_path)
    filamentos = [i for i in insumos if i["unidade"] == "g"] or insumos
    abrir_form = bool(st.session_state.pop("abrir_novo_pedido", False))

    with st.expander("Novo pedido", expanded=abrir_form):
        c1, c2, c3 = st.columns([2, 2, 1])
        cliente = c1.text_input("Cliente *", placeholder="Ex.: Mariana Costa", key="ped_cliente")
        produto = c2.text_input(
            "Produto *",
            placeholder="Ex.: Busto Colecionável 18cm (Pintado)",
            key="ped_produto",
        )
        data_pedido = c3.date_input(
            "Data do pedido", value=date.today(), format="DD/MM/YYYY", key="ped_data"
        )

        c4, c5, c6 = st.columns([2, 1, 1])
        opcoes_insumo = {
            f"{i['nome']} ({i['quantidade_atual']:.0f} {i['unidade']} disp.)": i for i in filamentos
        }
        if opcoes_insumo:
            insumo_label = c4.selectbox(
                "Insumo principal", list(opcoes_insumo.keys()), key="ped_insumo"
            )
            insumo_sel = opcoes_insumo[insumo_label]
            insumo_id = int(insumo_sel["id"])
            custo_kg = float(insumo_sel["custo_unitario"])
            saldo_insumo = float(insumo_sel["quantidade_atual"])
        else:
            insumo_id = None
            custo_kg = 0.0
            saldo_insumo = 0.0
            c4.warning("Cadastre um insumo na seção Estoque e Alertas.")

        consumo_g = float(
            c5.number_input(
                "Consumo estimado (g)", min_value=0.0, value=120.0, step=10.0, key="ped_consumo"
            )
        )
        prazo_entrega = c6.date_input(
            "Prazo de entrega",
            value=date.today() + timedelta(days=7),
            format="DD/MM/YYYY",
            key="ped_prazo",
        )

        c7, c8, c9 = st.columns(3)
        custo_extra = float(
            c7.number_input(
                "Custos adicionais (R$)",
                min_value=0.0,
                value=30.0,
                step=5.0,
                key="ped_extra",
            )
        )
        preco_venda = float(
            c8.number_input(
                "Preço de venda (R$)",
                min_value=0.0,
                value=129.90,
                step=5.0,
                key="ped_preco",
            )
        )
        status_inicial = c9.selectbox("Status inicial", list(STATUS_PEDIDOS), key="ped_status")

        custo_filamento = (consumo_g / 1000.0) * custo_kg
        custo_total = round(custo_filamento + custo_extra, 2)
        lucro_est = round(preco_venda - custo_total, 2)
        margem_est = (lucro_est / preco_venda) * 100.0 if preco_venda > 0 else 0.0

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Custo do filamento", _formatar_brl(custo_filamento))
        m2.metric("Custo total", _formatar_brl(custo_total))
        m3.metric("Lucro estimado", _formatar_brl(lucro_est))
        m4.metric("Margem", f"{margem_est:.1f}%".replace(".", ","))

        if insumo_id is not None and consumo_g > saldo_insumo:
            st.warning(
                f"Consumo informado ({consumo_g:.0f} g) excede o saldo disponível "
                f"({saldo_insumo:.0f} g). O cadastro ainda é permitido como Orçamento."
            )
        elif margem_est < 25 and preco_venda > 0:
            st.info("Margem estimada abaixo de 25%. Revise o preço de venda se necessário.")

        if st.button("Salvar pedido", type="primary", width="stretch", key="ped_btn_criar"):
            try:
                pid, baixou = criar_pedido(
                    db_path,
                    data_pedido=data_pedido.isoformat(),
                    cliente=cliente,
                    produto=produto,
                    status=status_inicial,
                    insumo_principal_id=insumo_id,
                    consumo_gramas=consumo_g,
                    custo_producao=custo_total,
                    preco_venda=preco_venda,
                    prazo_entrega=prazo_entrega.isoformat(),
                )
                extra_msg = " (baixa automática efetuada no estoque)" if baixou else ""
                _flash_set(f"Pedido #{pid} cadastrado{extra_msg}.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    st.divider()
    df_pedidos, _, _ = carregar_dataframes(db_path)
    if df_pedidos.empty:
        st.info("Nenhum pedido cadastrado.")
        return

    f1, f2 = st.columns([2, 3])
    opcoes_filtro = ["Em aberto", "Todos", *STATUS_PEDIDOS]
    filtro_etapa = f1.selectbox(
        "Filtrar por status", opcoes_filtro, index=0, key="ped_filtro_etapa"
    )
    busca_txt = f2.text_input("Buscar", placeholder="Cliente ou produto", key="ped_busca")

    df_view = df_pedidos.copy()
    if filtro_etapa == "Em aberto":
        df_view = df_view[df_view["status"] != "Entregue"]
    elif filtro_etapa != "Todos":
        df_view = df_view[df_view["status"] == filtro_etapa]
    if busca_txt.strip():
        termo = busca_txt.strip().lower()
        mask = df_view["cliente"].str.lower().str.contains(termo, na=False) | df_view[
            "produto"
        ].str.lower().str.contains(termo, na=False)
        df_view = df_view[mask]

    df_view["prazo_sort"] = df_view["prazo_entrega"].fillna("9999-12-31")
    df_view = df_view.sort_values(["prazo_sort", "id"])

    st.markdown(
        f'<p class="p3d-section-title">Lista de pedidos ({len(df_view)})</p>',
        unsafe_allow_html=True,
    )
    if df_view.empty:
        st.info("Nenhum pedido encontrado para o filtro aplicado.")
    else:
        for _, row in df_view.head(20).iterrows():
            pid = int(row["id"])
            status_atual = str(row["status"])
            baixa_txt = (
                "Estoque baixado" if int(row["estoque_baixado"]) == 1 else "Pendente de baixa"
            )
            with st.container(border=True):
                c_txt, c_val, c_badge, c_btn = st.columns(
                    [3.3, 1.6, 1.9, 1.8], vertical_alignment="center"
                )
                c_txt.markdown(
                    f'<div class="p3d-val">#{pid} · {escape(str(row["cliente"]))} — '
                    f'{escape(str(row["produto"]))}</div>'
                    f'<div class="p3d-meta">'
                    f'{_prazo_html(row.get("prazo_entrega"), status_atual)} · '
                    f'{escape(str(row["insumo_nome"]))} ({float(row["consumo_gramas"]):.0f} g) · '
                    f"{baixa_txt}</div>",
                    unsafe_allow_html=True,
                )
                c_val.markdown(
                    f'<div class="p3d-val">{_formatar_brl(float(row["preco_venda"]))}</div>'
                    f'<div class="p3d-meta">Lucro: {_formatar_brl(float(row["lucro_liquido"]))} '
                    f"({float(row['margem_pct']):.0f}%)</div>",
                    unsafe_allow_html=True,
                )
                c_badge.markdown(_tag_status_html(status_atual), unsafe_allow_html=True)
                proximo = PROXIMO_STATUS.get(status_atual)
                if proximo:
                    if c_btn.button(
                        ROTULO_PROXIMO_STATUS[proximo],
                        key=f"ped_adv_{pid}",
                        type=(
                            "primary"
                            if proximo in {"Fila de Impressão", "Entregue"}
                            else "secondary"
                        ),
                        width="stretch",
                    ):
                        try:
                            _, msg = atualizar_status_pedido(db_path, pid, proximo)
                            _flash_set(msg)
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                else:
                    c_btn.markdown('<div class="p3d-meta">Concluído</div>', unsafe_allow_html=True)

        if len(df_view) > 20:
            st.caption(
                f"Exibindo os 20 primeiros de {len(df_view)} registros. "
                "Refine a busca ou utilize a edição em tabela abaixo."
            )

    with st.expander("Edição em lote (tabela completa)", expanded=False):
        df_edit_base = df_pedidos[
            [
                "id",
                "data_pedido",
                "cliente",
                "produto",
                "status",
                "insumo_nome",
                "consumo_gramas",
                "custo_producao",
                "preco_venda",
                "margem_pct",
                "prazo_entrega",
                "estoque_baixado",
            ]
        ].copy()
        df_edit_base["estoque_baixado"] = df_edit_base["estoque_baixado"].map(lambda v: v == 1)
        status_originais = {int(r["id"]): str(r["status"]) for _, r in df_edit_base.iterrows()}

        df_editado = st.data_editor(
            df_edit_base,
            hide_index=True,
            width="stretch",
            key="pedidos_editor",
            disabled=[
                "id",
                "data_pedido",
                "cliente",
                "produto",
                "insumo_nome",
                "consumo_gramas",
                "custo_producao",
                "preco_venda",
                "margem_pct",
                "prazo_entrega",
                "estoque_baixado",
            ],
            column_config={
                "id": st.column_config.NumberColumn("ID", format="#%d"),
                "data_pedido": "Data",
                "cliente": "Cliente",
                "produto": "Produto",
                "status": st.column_config.SelectboxColumn(
                    "Status",
                    options=list(STATUS_PEDIDOS),
                    required=True,
                ),
                "insumo_nome": "Insumo",
                "consumo_gramas": st.column_config.NumberColumn("Consumo (g)", format="%.0f g"),
                "custo_producao": st.column_config.NumberColumn("Custo (R$)", format="R$ %.2f"),
                "preco_venda": st.column_config.NumberColumn("Venda (R$)", format="R$ %.2f"),
                "margem_pct": st.column_config.NumberColumn("Margem (%)", format="%.1f%%"),
                "prazo_entrega": "Prazo",
                "estoque_baixado": st.column_config.CheckboxColumn("Baixado"),
            },
        )

        if st.button("Aplicar alterações", type="primary", key="ped_btn_aplicar"):
            mensagens_ok: list[str] = []
            erros: list[str] = []
            for _, row in df_editado.iterrows():
                pid = int(row["id"])
                novo_st = str(row["status"])
                if novo_st != status_originais[pid]:
                    try:
                        _, msg = atualizar_status_pedido(db_path, pid, novo_st)
                        mensagens_ok.append(msg)
                    except ValueError as exc:
                        erros.append(str(exc))

            if not mensagens_ok and not erros:
                st.info("Nenhum status foi alterado.")
            else:
                for err in erros:
                    st.error(err)
                if mensagens_ok and not erros:
                    _flash_set(" | ".join(mensagens_ok))
                    st.rerun()
                elif mensagens_ok:
                    for ok in mensagens_ok:
                        st.success(ok)


# ---------------------------------------------------------------------------
# Aba 3 — Estoque e Alertas
# ---------------------------------------------------------------------------


def _render_estoque_alertas(db_path: Path) -> None:
    _cabecalho(
        "Estoque e Alertas",
        "Monitoramento de insumos, reposição manual e disparo de notificações de estoque mínimo.",
    )

    _, df_insumos, df_mov = carregar_dataframes(db_path)

    col_alert1, col_alert2 = st.columns([3.2, 1.6], vertical_alignment="center")
    criticos_qtd = (
        int((df_insumos["status_estoque"] == "Crítico").sum()) if not df_insumos.empty else 0
    )
    if criticos_qtd > 0:
        col_alert1.markdown(
            f'<div class="p3d-alert"><strong>{criticos_qtd} insumo(s)</strong> '
            "abaixo ou no limite do estoque mínimo.</div>",
            unsafe_allow_html=True,
        )
    else:
        col_alert1.markdown(
            '<div class="p3d-ok-strip">Todos os insumos estão acima do estoque mínimo.</div>',
            unsafe_allow_html=True,
        )

    if col_alert2.button(
        "Verificar e disparar alertas WhatsApp",
        type="primary",
        width="stretch",
    ):
        resultado = disparar_alertas_whatsapp(db_path)
        st.session_state["ultimo_log_whatsapp"] = resultado

    ultimo_log = st.session_state.get("ultimo_log_whatsapp")
    if isinstance(ultimo_log, dict):
        status_alerta = ultimo_log["status"]
        if status_alerta in {"enviado", "sem_pendencias"}:
            st.success(ultimo_log["log"])
        elif status_alerta == "simulado":
            st.info(ultimo_log["log"])
        else:
            st.error(ultimo_log["log"])
        if ultimo_log.get("mensagem"):
            with st.expander("Registro completo do disparo", expanded=True):
                st.code(ultimo_log["mensagem"], language="text")
                st.json(ultimo_log["payload"])

    st.markdown('<p class="p3d-section-title">Posição por insumo</p>', unsafe_allow_html=True)
    if df_insumos.empty:
        st.info("Nenhum insumo cadastrado.")
    else:
        ordem_status = {"Crítico": 0, "Atenção": 1, "OK": 2}
        df_cards = df_insumos.copy()
        df_cards["_ord"] = df_cards["status_estoque"].map(lambda s: ordem_status.get(s, 3))
        df_cards = df_cards.sort_values(["_ord", "nome"])

        cols = st.columns(2)
        for idx, (_, item) in enumerate(df_cards.iterrows()):
            status_e = str(item["status_estoque"])
            qtd = float(item["quantidade_atual"])
            minimo = float(item["estoque_minimo"])
            unidade = str(item["unidade"])
            tag_html, bar_color = _tag_estoque_html(status_e)
            alvo = max(minimo * 2.0, qtd, 1.0)
            pct = min(100.0, max(0.0, (qtd / alvo) * 100.0))

            with cols[idx % 2], st.container(border=True):
                topo_l, topo_r = st.columns([2.4, 1], vertical_alignment="center")
                topo_l.markdown(
                    f'<div class="p3d-val">{escape(str(item["nome"]))}</div>',
                    unsafe_allow_html=True,
                )
                topo_r.markdown(
                    f'<div style="text-align:right;">{tag_html}</div>',
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f'<div class="p3d-meta">{escape(str(item["categoria"]))} · '
                    f"Saldo: <strong style='color:#111827'>{qtd:.0f} {escape(unidade)}</strong> · "
                    f"Mínimo: {minimo:.0f} {escape(unidade)}</div>"
                    f'<div class="p3d-bar-track">'
                    f'<div class="p3d-bar-fill" style="width:{pct:.1f}%;background:{bar_color};">'
                    f"</div></div>",
                    unsafe_allow_html=True,
                )

        with st.expander("Tabela completa com custos de referência", expanded=False):
            tabela_view = pd.DataFrame(
                {
                    "ID": df_insumos["id"],
                    "Insumo": df_insumos["nome"],
                    "Categoria": df_insumos["categoria"],
                    "Unidade": df_insumos["unidade"],
                    "Saldo": df_insumos["quantidade_atual"],
                    "Mínimo": df_insumos["estoque_minimo"],
                    "Custo ref. (R$)": df_insumos["custo_unitario"],
                    "Status": df_insumos["status_estoque"],
                }
            )
            estilizada = tabela_view.style.apply(_estilo_linha_estoque, axis=1).format(
                {
                    "Saldo": "{:.1f}",
                    "Mínimo": "{:.1f}",
                    "Custo ref. (R$)": "R$ {:.2f}",
                }
            )
            st.dataframe(estilizada, hide_index=True, width="stretch")

    st.divider()
    sub_rep, sub_novo, sub_cfg, sub_hist = st.tabs(
        ["Entrada / Saída", "Novo insumo", "Parâmetros", "Histórico"]
    )

    insumos_lista = listar_insumos(db_path)

    with sub_rep:
        if not insumos_lista:
            st.info("Cadastre um insumo antes de registrar movimentações.")
        else:
            mapa = {
                f"{i['nome']} ({i['quantidade_atual']:.0f} {i['unidade']})": i
                for i in insumos_lista
            }
            sel_label = st.selectbox("Insumo", list(mapa.keys()), key="mov_insumo")
            ins_sel = mapa[sel_label]
            c1, c2 = st.columns(2)
            tipo_mov = c1.selectbox("Tipo", ["Entrada", "Saída"], key="mov_tipo")
            qtd_mov = float(
                c2.number_input(
                    f"Quantidade ({ins_sel['unidade']})",
                    min_value=0.1,
                    value=1000.0 if ins_sel["unidade"] == "g" else (
                        100.0 if ins_sel["unidade"] == "ml" else 10.0
                    ),
                    step=100.0 if ins_sel["unidade"] == "g" else 1.0,
                    key="mov_qtd",
                )
            )
            obs_mov = st.text_input(
                "Observação", placeholder="Ex.: Reposição fornecedor", key="mov_obs"
            )
            if st.button("Registrar movimentação", type="primary", key="mov_btn"):
                try:
                    novo_saldo = registrar_movimentacao_insumo(
                        db_path,
                        insumo_id=int(ins_sel["id"]),
                        tipo=tipo_mov,
                        quantidade=qtd_mov,
                        observacao=obs_mov,
                    )
                    _flash_set(
                        f"{tipo_mov} registrada. Saldo atual de {ins_sel['nome']}: "
                        f"{novo_saldo:.0f} {ins_sel['unidade']}."
                    )
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    with sub_novo:
        with st.form("form_novo_insumo", clear_on_submit=True):
            n1, n2, n3 = st.columns([2, 1, 1])
            nome_ins = n1.text_input("Nome *", placeholder="Ex.: Filamento PLA Cinza")
            cat_ins = n2.text_input("Categoria *", value="Filamento")
            un_ins = n3.selectbox("Unidade *", list(UNIDADES_INSUMO))
            n4, n5, n6 = st.columns(3)
            qtd_ini = float(n4.number_input("Saldo inicial", min_value=0.0, value=0.0))
            min_ins = float(n5.number_input("Estoque mínimo", min_value=0.0, value=500.0))
            custo_ins = float(
                n6.number_input(
                    "Custo ref. (R$/kg, R$/ml ou R$/un)",
                    min_value=0.0,
                    value=110.0,
                )
            )
            submit_ins = st.form_submit_button("Cadastrar insumo", type="primary")
        if submit_ins:
            try:
                criar_insumo(
                    db_path,
                    nome=nome_ins,
                    categoria=cat_ins,
                    unidade=un_ins,
                    quantidade_atual=qtd_ini,
                    estoque_minimo=min_ins,
                    custo_unitario=custo_ins,
                )
                _flash_set(f"Insumo '{nome_ins}' cadastrado.")
                st.rerun()
            except Exception as exc:
                st.error(f"Não foi possível cadastrar: {exc}")

    with sub_cfg:
        if not insumos_lista:
            st.info("Nenhum insumo cadastrado.")
        else:
            mapa_cfg = {f"{i['nome']} ({i['unidade']})": i for i in insumos_lista}
            sel_cfg_lbl = st.selectbox("Insumo", list(mapa_cfg.keys()), key="cfg_ins")
            ins_cfg = mapa_cfg[sel_cfg_lbl]
            with st.form(f"form_cfg_ins_{ins_cfg['id']}"):
                cc1, cc2 = st.columns(2)
                novo_min = float(
                    cc1.number_input(
                        f"Estoque mínimo ({ins_cfg['unidade']})",
                        min_value=0.0,
                        value=float(ins_cfg["estoque_minimo"]),
                    )
                )
                novo_custo = float(
                    cc2.number_input(
                        "Custo de referência (R$)",
                        min_value=0.0,
                        value=float(ins_cfg["custo_unitario"]),
                    )
                )
                salvar_cfg = st.form_submit_button("Salvar parâmetros", type="primary")
            if salvar_cfg:
                try:
                    atualizar_parametros_insumo(
                        db_path,
                        int(ins_cfg["id"]),
                        estoque_minimo=novo_min,
                        custo_unitario=novo_custo,
                    )
                    _flash_set(f"Parâmetros de {ins_cfg['nome']} atualizados.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    with sub_hist:
        if df_mov.empty:
            st.info("Nenhuma movimentação registrada.")
        else:
            st.dataframe(
                df_mov[
                    [
                        "data",
                        "insumo_nome",
                        "tipo",
                        "quantidade",
                        "unidade",
                        "pedido_id",
                        "observacao",
                    ]
                ].rename(
                    columns={
                        "data": "Data",
                        "insumo_nome": "Insumo",
                        "tipo": "Tipo",
                        "quantidade": "Quantidade",
                        "unidade": "Unid.",
                        "pedido_id": "Pedido",
                        "observacao": "Observação",
                    }
                ),
                hide_index=True,
                width="stretch",
            )


# ---------------------------------------------------------------------------
# Aba 4 — Relatórios
# ---------------------------------------------------------------------------


def _render_relatorios(db_path: Path) -> None:
    _cabecalho(
        "Relatórios",
        "Exportação de pedidos, resumo financeiro mensal e posição de estoque.",
    )

    df_pedidos, df_insumos, df_mov = carregar_dataframes(db_path)

    if not df_pedidos.empty:
        min_d = date.fromisoformat(str(df_pedidos["data_pedido"].min()))
        max_d = date.fromisoformat(str(df_pedidos["data_pedido"].max()))
    else:
        min_d = date.today() - timedelta(days=60)
        max_d = date.today()

    if st.session_state.pop("rel_reset_filtros", False):
        st.session_state["rel_ini"] = min_d
        st.session_state["rel_fim"] = max_d
        st.session_state["rel_status"] = list(STATUS_PEDIDOS)

    with st.expander("Filtros de período e status", expanded=False):
        with st.form("form_filtros_rel", border=False):
            c1, c2, c3 = st.columns([1, 1, 2])
            d_ini = c1.date_input("Data inicial", value=min_d, format="DD/MM/YYYY", key="rel_ini")
            d_fim = c2.date_input("Data final", value=max_d, format="DD/MM/YYYY", key="rel_fim")
            st_sel = c3.multiselect(
                "Status",
                options=list(STATUS_PEDIDOS),
                default=list(STATUS_PEDIDOS),
                key="rel_status",
            )
            rb1, rb2, _ = st.columns([1.2, 1.4, 2.4])
            rel_aplicou = rb1.form_submit_button("Aplicar filtros", type="primary", width="stretch")
            rel_limpou = rb2.form_submit_button("Restaurar filtros", width="stretch")
        if rel_limpou:
            st.session_state["rel_reset_filtros"] = True
            st.rerun()
        if rel_aplicou:
            st.toast("Filtros aplicados.")

    if d_ini > d_fim:
        st.warning("A data inicial não pode ser posterior à data final.")
        return

    df_ped_f = filtrar_pedidos(
        df_pedidos,
        data_inicio=d_ini,
        data_fim=d_fim,
        status_selecionados=st_sel,
    )
    st.caption(
        f"Período exibido: {d_ini.strftime('%d/%m/%Y')} a {d_fim.strftime('%d/%m/%Y')} · "
        f"{len(df_ped_f)} de {len(df_pedidos)} pedidos "
        f"(base disponível: {min_d.strftime('%d/%m/%Y')} a {max_d.strftime('%d/%m/%Y')})"
    )
    df_resumo = resumo_financeiro_mensal(df_ped_f)

    excel_bytes = gerar_excel_bytes(df_ped_f, df_resumo, df_insumos, df_mov)
    csv_pedidos = gerar_csv_bytes(df_ped_f)
    csv_resumo = gerar_csv_bytes(df_resumo)

    b1, b2, b3 = st.columns(3)
    with b1, st.container(border=True):
        st.markdown('<div class="p3d-val">Relatório completo (.xlsx)</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="p3d-meta" style="margin-bottom:10px;">'
            "Resumo mensal, pedidos, estoque e movimentações.</div>",
            unsafe_allow_html=True,
        )
        st.download_button(
            "Baixar Excel",
            data=excel_bytes,
            file_name="gestao_paula3d_relatorio.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            width="stretch",
        )
    with b2, st.container(border=True):
        st.markdown('<div class="p3d-val">Base de pedidos (.csv)</div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="p3d-meta" style="margin-bottom:10px;">'
            f"{len(df_ped_f)} registro(s) no recorte selecionado.</div>",
            unsafe_allow_html=True,
        )
        st.download_button(
            "Baixar CSV de pedidos",
            data=csv_pedidos,
            file_name="gestao_paula3d_pedidos.csv",
            mime="text/csv",
            width="stretch",
        )
    with b3, st.container(border=True):
        st.markdown('<div class="p3d-val">Resumo financeiro (.csv)</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="p3d-meta" style="margin-bottom:10px;">'
            "Receita, custos e lucro consolidados por mês.</div>",
            unsafe_allow_html=True,
        )
        st.download_button(
            "Baixar CSV mensal",
            data=csv_resumo,
            file_name="gestao_paula3d_resumo_financeiro.csv",
            mime="text/csv",
            width="stretch",
        )

    st.divider()
    st.markdown(
        '<p class="p3d-section-title">Resumo financeiro mensal (pedidos confirmados)</p>',
        unsafe_allow_html=True,
    )
    if df_resumo.empty:
        st.info("Sem pedidos confirmados no período selecionado.")
    else:
        df_resumo_view = df_resumo.copy()
        df_resumo_view["margem_media_pct"] = df_resumo_view["margem_media_pct"] * 100.0
        st.dataframe(
            df_resumo_view,
            hide_index=True,
            width="stretch",
            column_config={
                "mes_ano": "Mês",
                "qtd_pedidos": st.column_config.NumberColumn("Pedidos", format="%d"),
                "faturamento_total": st.column_config.NumberColumn(
                    "Faturamento (R$)", format="R$ %.2f"
                ),
                "custo_total": st.column_config.NumberColumn("Custo (R$)", format="R$ %.2f"),
                "lucro_liquido": st.column_config.NumberColumn(
                    "Lucro bruto est. (R$)", format="R$ %.2f"
                ),
                "margem_media_pct": st.column_config.NumberColumn("Margem (%)", format="%.1f%%"),
                "filamento_kg": st.column_config.NumberColumn("Filamento (kg)", format="%.3f kg"),
            },
        )

    st.markdown(
        f'<p class="p3d-section-title">Pedidos no recorte ({len(df_ped_f)})</p>',
        unsafe_allow_html=True,
    )
    if df_ped_f.empty:
        st.info("Nenhum pedido no período selecionado.")
    else:
        st.dataframe(
            df_ped_f[
                [
                    "id",
                    "data_pedido",
                    "cliente",
                    "produto",
                    "status",
                    "consumo_gramas",
                    "custo_producao",
                    "preco_venda",
                    "lucro_liquido",
                    "margem_pct",
                ]
            ].rename(
                columns={
                    "id": "ID",
                    "data_pedido": "Data",
                    "cliente": "Cliente",
                    "produto": "Produto",
                    "status": "Status",
                    "consumo_gramas": "Consumo (g)",
                    "custo_producao": "Custo (R$)",
                    "preco_venda": "Venda (R$)",
                    "lucro_liquido": "Lucro (R$)",
                    "margem_pct": "Margem (%)",
                }
            ),
            hide_index=True,
            width="stretch",
        )


def main() -> None:
    st.set_page_config(page_title="Gestão Paula 3D", layout="wide")
    _injetar_estilo()
    db_path = _inicializar_banco()

    destino = st.session_state.pop("nav_aba_destino", None)
    if destino in ABAS:
        st.session_state["nav_aba"] = destino

    with st.sidebar:
        st.markdown(
            '<p class="p3d-brand">Paula 3D</p>'
            '<p class="p3d-brand-sub">Operações e Controle</p>',
            unsafe_allow_html=True,
        )
        aba = st.radio(
            "Navegação",
            list(ABAS),
            index=0,
            key="nav_aba",
            label_visibility="collapsed",
        )
        st.divider()
        criticos_side = listar_insumos_criticos(db_path)
        if criticos_side:
            st.markdown(
                f'<div class="p3d-alert" style="padding:8px 10px;font-size:0.8rem;">'
                f"<strong>{len(criticos_side)}</strong> insumo(s) em nível crítico</div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="p3d-ok-strip" style="padding:8px 10px;font-size:0.8rem;">'
                "Estoque normal</div>",
                unsafe_allow_html=True,
            )
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        with st.expander("Dados de demonstração", expanded=False):
            if banco_vazio(db_path):
                st.caption("Carrega 8 insumos e 36 pedidos fictícios para teste dos gráficos.")
                if st.button(
                    "Carregar dados de demonstração",
                    type="primary",
                    width="stretch",
                    key="btn_load_demo",
                ):
                    popular_banco_demo(db_path, limpar_antes=False)
                    _flash_set("Dados de demonstração carregados.")
                    st.rerun()
            else:
                st.caption("Gerencie ou remova os registros de demonstração.")
                if st.button(
                    "Limpar base (zerar dados)",
                    width="stretch",
                    key="btn_clear_demo",
                ):
                    limpar_dados(db_path)
                    _flash_set("Base limpa. Nenhum registro cadastrado.")
                    st.rerun()
                if st.button(
                    "Recarregar dados de demonstração",
                    width="stretch",
                    key="btn_reset_demo",
                ):
                    popular_banco_demo(db_path, limpar_antes=True)
                    _flash_set("Base de demonstração recarregada.")
                    st.rerun()

    _flash_show()

    if aba == ABAS[0]:
        _render_dashboard(db_path)
    elif aba == ABAS[1]:
        _render_pedidos(db_path)
    elif aba == ABAS[2]:
        _render_estoque_alertas(db_path)
    else:
        _render_relatorios(db_path)


if __name__ == "__main__":
    main()
