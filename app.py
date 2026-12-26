"""Aplicação Streamlit — Gestão Paula 3D (simples, visual e intuitiva)."""

from __future__ import annotations

import os
from datetime import date, timedelta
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
    criar_insumo,
    criar_pedido,
    get_db_path,
    listar_insumos,
    listar_insumos_criticos,
    registrar_movimentacao_insumo,
)
from src.seed import inicializar_banco_e_seed_se_vazio, popular_banco_demo

load_dotenv(override=False)

ABAS: tuple[str, ...] = (
    "📊 Dashboard de BI",
    "📦 Gestão de Pedidos",
    "🧪 Estoque e Alertas",
    "📑 Relatórios",
)

PROXIMO_STATUS: dict[str, str] = {
    "Orçamento": "Fila de Impressão",
    "Fila de Impressão": "Pintura/Acabamento",
    "Pintura/Acabamento": "Pronto",
    "Pronto": "Entregue",
}

ROTULO_PROXIMO_STATUS: dict[str, str] = {
    "Fila de Impressão": "➡️ Imprimir",
    "Pintura/Acabamento": "🎨 Pintura",
    "Pronto": "📦 Pronto",
    "Entregue": "✅ Entregue",
}

ICONE_STATUS: dict[str, str] = {
    "Orçamento": "📝",
    "Fila de Impressão": "🖨️",
    "Pintura/Acabamento": "🎨",
    "Pronto": "📦",
    "Entregue": "✅",
}

COR_BADGE_STATUS: dict[str, tuple[str, str]] = {
    "Orçamento": ("#EEF2FF", "#3730A3"),
    "Fila de Impressão": ("#E0F2FE", "#075985"),
    "Pintura/Acabamento": ("#FEF3C7", "#92400E"),
    "Pronto": ("#DCFCE7", "#166534"),
    "Entregue": ("#F1F5F9", "#334155"),
}


def _injetar_estilo() -> None:
    """Aplica estilo claro, limpo e legível em todos os componentes."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
            max-width: 1220px;
        }
        [data-testid="stMetric"] {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 14px;
            padding: 14px 16px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
        }
        [data-testid="stMetricLabel"] {
            color: #475569;
            font-weight: 600;
            white-space: normal;
        }
        [data-testid="stMetricValue"] {
            color: #0F172A;
            font-weight: 700;
            font-size: clamp(1.05rem, 1.5vw, 1.55rem);
        }
        .p3d-badge {
            display: inline-block;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.80rem;
            font-weight: 600;
            line-height: 1.3;
        }
        .p3d-card-sub {
            color: #64748B;
            font-size: 0.86rem;
            margin-top: 2px;
        }
        .p3d-section-hint {
            color: #475569;
            font-size: 0.92rem;
            margin-top: -8px;
            margin-bottom: 12px;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background: #FFFFFF;
            border-radius: 14px !important;
            border-color: #E2E8F0 !important;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        }
        button[kind="primary"] {
            border-radius: 10px;
            font-weight: 600;
        }
        button[kind="secondary"] {
            border-radius: 10px;
        }
        </style>
        """,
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


def _badge_status_html(status: str) -> str:
    bg, fg = COR_BADGE_STATUS.get(status, ("#F1F5F9", "#334155"))
    icone = ICONE_STATUS.get(status, "•")
    return (
        f'<span class="p3d-badge" style="background:{bg};color:{fg};">'
        f"{icone} {status}</span>"
    )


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
            bruto = st.secrets.get("AUTO_SEED_IF_EMPTY", "true")
            valor = str(bruto).strip() if bruto is not None else "true"
        except Exception:
            valor = "true"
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
                "Prontinho! Carregamos 2 meses de pedidos de exemplo para você conhecer o sistema."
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
        return ["background-color: #FEE2E2; color: #991B1B; font-weight: 600;"] * len(row)
    if status == "Atenção":
        return ["background-color: #FEF3C7; color: #92400E; font-weight: 600;"] * len(row)
    return ["background-color: #ECFDF5; color: #065F46;"] * len(row)


def _aviso_prazo(prazo_iso: str | None, status: str) -> str:
    if status == "Entregue" or not prazo_iso:
        return _formatar_data_br(prazo_iso)
    try:
        prazo = date.fromisoformat(str(prazo_iso)[:10])
    except ValueError:
        return str(prazo_iso)
    dias = (prazo - date.today()).days
    data_br = prazo.strftime("%d/%m")
    if dias < 0:
        return f"🔴 Atrasado ({data_br})"
    if dias == 0:
        return f"🟠 Entrega hoje ({data_br})"
    if dias <= 3:
        return f"🟡 Em {dias}d ({data_br})"
    return f"Entrega {data_br}"


# ---------------------------------------------------------------------------
# Aba 1 — Dashboard de BI (Resumo do Ateliê)
# ---------------------------------------------------------------------------


def _render_dashboard(db_path: Path) -> None:
    st.title("👋 Resumo do Ateliê — Gestão Paula 3D")
    st.markdown(
        '<p class="p3d-section-hint">'
        "Tudo em um lugar só: quanto entrou, quanto sobrou de lucro, próximas entregas "
        "e o que está acabando no estoque."
        "</p>",
        unsafe_allow_html=True,
    )

    # Atalhos rápidos grandes no topo
    a1, a2, a3 = st.columns(3)
    if a1.button("➕ Novo Pedido", type="primary", use_container_width=True, key="home_novo_ped"):
        _ir_para_aba(ABAS[1], abrir_novo_pedido=True)
    if a2.button("🧪 Ver / Repor Estoque", use_container_width=True, key="home_ir_estoque"):
        _ir_para_aba(ABAS[2])
    if a3.button("📑 Baixar Excel / CSV", use_container_width=True, key="home_ir_rel"):
        _ir_para_aba(ABAS[3])

    criticos = listar_insumos_criticos(db_path)
    if criticos:
        itens_txt = " · ".join(
            f"**{c['nome']}** "
            f"({c['quantidade_atual']:.0f}/{c['estoque_minimo']:.0f} {c['unidade']})"
            for c in criticos
        )
        col_err, col_go = st.columns([4, 1], vertical_alignment="center")
        col_err.error(
            f"⚠️ **{len(criticos)} material(is) acabando no estoque:** {itens_txt}."
        )
        if col_go.button("Repor agora →", use_container_width=True, key="home_repor_agora"):
            _ir_para_aba(ABAS[2])

    df_pedidos, _, _ = carregar_dataframes(db_path)

    with st.expander("🔎 Filtrar por datas ou situação (opcional)", expanded=False):
        c_ini, c_fim, c_st = st.columns([1, 1, 2])
        if not df_pedidos.empty:
            min_data = date.fromisoformat(str(df_pedidos["data_pedido"].min()))
            max_data = date.fromisoformat(str(df_pedidos["data_pedido"].max()))
        else:
            min_data = date.today() - timedelta(days=60)
            max_data = date.today()

        data_inicio = c_ini.date_input(
            "De",
            value=min_data,
            format="DD/MM/YYYY",
            key="bi_data_ini",
        )
        data_fim = c_fim.date_input(
            "Até",
            value=max_data,
            format="DD/MM/YYYY",
            key="bi_data_fim",
        )
        status_sel = c_st.multiselect(
            "Mostrar etapas",
            options=list(STATUS_PEDIDOS),
            default=list(STATUS_PEDIDOS),
            key="bi_status_sel",
        )

    if data_inicio > data_fim:
        st.warning("A data inicial não pode ser depois da data final.")
        return

    df_filtrado = filtrar_pedidos(
        df_pedidos,
        data_inicio=data_inicio,
        data_fim=data_fim,
        status_selecionados=status_sel,
    )
    kpis = calcular_kpis(df_filtrado)

    # Grade 3 + 2 para evitar corte de números em telas menores ou aba lateral
    k1, k2, k3 = st.columns(3)
    k1.metric(
        "💰 Total vendido",
        _formatar_brl(float(kpis["faturamento_total"])),
        help="Soma do preço de venda dos pedidos no período.",
    )
    k2.metric(
        "✅ Lucro estimado",
        _formatar_brl(float(kpis["lucro_liquido"])),
        help="Total vendido menos o custo de produção dos pedidos.",
    )
    k3.metric(
        "📈 Margem média",
        f"{float(kpis['margem_media_pct']):.1f}%".replace(".", ","),
        help="Percentual médio que sobra de lucro em cada venda.",
    )
    k4, k5 = st.columns(2)
    k4.metric(
        "🧵 Filamento usado",
        f"{float(kpis['filamento_consumido_kg']):.2f} kg".replace(".", ","),
        help="Total gasto nos pedidos que já entraram em produção.",
    )
    k5.metric(
        "⏳ Em andamento",
        str(kpis["pedidos_em_aberto"]),
        help="Pedidos que ainda não foram entregues.",
    )

    if df_filtrado.empty:
        st.info("Nenhum pedido encontrado nesse filtro. Limpe os filtros ou cadastre um pedido.")
        return

    # Bloco prático: o que falta entregar agora
    abertos = df_pedidos[df_pedidos["status"] != "Entregue"].copy()
    if not abertos.empty:
        abertos["prazo_sort"] = abertos["prazo_entrega"].fillna("9999-12-31")
        abertos = abertos.sort_values(["prazo_sort", "id"]).head(5)
        st.markdown("### 📅 Próximas entregas")
        for _, row in abertos.iterrows():
            with st.container(border=True):
                c_info, c_st_badge, c_prazo, c_acao = st.columns(
                    [3.2, 1.8, 1.6, 1.8], vertical_alignment="center"
                )
                c_info.markdown(
                    f"**{row['cliente']}** — {row['produto']}"
                    f"<div class='p3d-card-sub'>Pedido #{int(row['id'])} · "
                    f"Venda {_formatar_brl(float(row['preco_venda']))}</div>",
                    unsafe_allow_html=True,
                )
                c_st_badge.markdown(_badge_status_html(str(row["status"])), unsafe_allow_html=True)
                c_prazo.write(_aviso_prazo(row.get("prazo_entrega"), str(row["status"])))
                proximo = PROXIMO_STATUS.get(str(row["status"]))
                if proximo:
                    rotulo = ROTULO_PROXIMO_STATUS[proximo]
                    if c_acao.button(
                        rotulo,
                        key=f"home_adv_{int(row['id'])}",
                        use_container_width=True,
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
        st.subheader("Vendas vs. Lucro por mês")
        df_mensal = faturamento_lucro_por_mes(df_filtrado)
        fig_mes = px.bar(
            df_mensal,
            x="mes_ano",
            y="Valor",
            color="Indicador",
            barmode="group",
            text_auto=".2s",
            color_discrete_map={"Faturamento": "#4F46E5", "Lucro Líquido": "#10B981"},
            labels={"mes_ano": "Mês", "Valor": "R$", "Indicador": ""},
        )
        fig_mes.update_layout(
            margin=dict(t=44, b=24, l=10, r=10),
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="left",
                x=0,
                title_text="",
            ),
            paper_bgcolor="#FFFFFF",
            plot_bgcolor="#FFFFFF",
        )
        st.plotly_chart(fig_mes, width="stretch")

    with g2:
        st.subheader("Pedidos por etapa")
        df_status = pedidos_por_status(df_filtrado)
        fig_status = px.pie(
            df_status,
            names="status",
            values="quantidade",
            hole=0.45,
            color="status",
            color_discrete_map={
                "Orçamento": "#6366F1",
                "Fila de Impressão": "#0EA5E9",
                "Pintura/Acabamento": "#F59E0B",
                "Pronto": "#10B981",
                "Entregue": "#94A3B8",
            },
        )
        fig_status.update_traces(textposition="inside", textinfo="value+percent")
        fig_status.update_layout(
            margin=dict(t=12, b=54, l=10, r=10),
            legend=dict(
                orientation="h",
                yanchor="top",
                y=-0.05,
                xanchor="center",
                x=0.5,
                title_text="",
            ),
            paper_bgcolor="#FFFFFF",
        )
        st.plotly_chart(fig_status, width="stretch")

    st.subheader("Produtos que mais deram lucro")
    df_top = top_produtos_lucrativos(df_filtrado, top_n=8)
    fig_top = px.bar(
        df_top,
        x="lucro_liquido",
        y="produto",
        orientation="h",
        text_auto=".2f",
        color="lucro_liquido",
        color_continuous_scale=["#99F6E4", "#0D9488", "#0F766E"],
        labels={"lucro_liquido": "Lucro (R$)", "produto": ""},
    )
    fig_top.update_layout(
        margin=dict(t=10, b=20, l=10, r=10),
        coloraxis_showscale=False,
        height=360,
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
    )
    st.plotly_chart(fig_top, width="stretch")


# ---------------------------------------------------------------------------
# Aba 2 — Gestão de Pedidos
# ---------------------------------------------------------------------------


def _render_pedidos(db_path: Path) -> None:
    st.title("📦 Pedidos e Encomendas")
    st.markdown(
        '<p class="p3d-section-hint">'
        "Cadastre um pedido novo ou clique no botão de cada card para avançar a etapa. "
        "O filamento é descontado automaticamente do estoque ao começar a imprimir (uma única vez)."
        "</p>",
        unsafe_allow_html=True,
    )

    insumos = listar_insumos(db_path)
    filamentos = [i for i in insumos if i["unidade"] == "g"] or insumos
    abrir_form = bool(st.session_state.pop("abrir_novo_pedido", False))

    with st.expander("➕ Cadastrar novo pedido", expanded=abrir_form or False):
        c1, c2, c3 = st.columns([2, 2, 1])
        cliente = c1.text_input(
            "Nome do cliente *",
            placeholder="Ex.: Mariana Costa",
            key="ped_cliente",
        )
        produto = c2.text_input(
            "O que vai produzir? *",
            placeholder="Ex.: Busto Colecionável 18cm (Pintado)",
            key="ped_produto",
        )
        data_pedido = c3.date_input(
            "Data do pedido",
            value=date.today(),
            format="DD/MM/YYYY",
            key="ped_data",
        )

        c4, c5, c6 = st.columns([2, 1, 1])
        opcoes_insumo = {
            f"{i['nome']} ({i['quantidade_atual']:.0f} {i['unidade']} disp.)": i for i in filamentos
        }
        if opcoes_insumo:
            insumo_label = c4.selectbox(
                "Qual filamento vai usar?",
                list(opcoes_insumo.keys()),
                key="ped_insumo",
            )
            insumo_sel = opcoes_insumo[insumo_label]
            insumo_id = int(insumo_sel["id"])
            custo_kg = float(insumo_sel["custo_unitario"])
            saldo_insumo = float(insumo_sel["quantidade_atual"])
        else:
            insumo_id = None
            custo_kg = 0.0
            saldo_insumo = 0.0
            c4.warning("Cadastre primeiro um material na aba Estoque.")

        consumo_g = float(
            c5.number_input(
                "Peso estimado (g)",
                min_value=0.0,
                value=120.0,
                step=10.0,
                key="ped_consumo",
            )
        )
        prazo_entrega = c6.date_input(
            "Prometido para",
            value=date.today() + timedelta(days=7),
            format="DD/MM/YYYY",
            key="ped_prazo",
        )

        c7, c8, c9 = st.columns(3)
        custo_extra = float(
            c7.number_input(
                "Outros gastos (tinta, caixa, luz) R$",
                min_value=0.0,
                value=30.0,
                step=5.0,
                key="ped_extra",
            )
        )
        preco_venda = float(
            c8.number_input(
                "Valor cobrado (R$)",
                min_value=0.0,
                value=129.90,
                step=5.0,
                key="ped_preco",
            )
        )
        status_inicial = c9.selectbox(
            "Começa em qual etapa?",
            list(STATUS_PEDIDOS),
            key="ped_status",
        )

        custo_filamento = (consumo_g / 1000.0) * custo_kg
        custo_total = round(custo_filamento + custo_extra, 2)
        lucro_est = round(preco_venda - custo_total, 2)
        margem_est = (lucro_est / preco_venda) * 100.0 if preco_venda > 0 else 0.0

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Gasto c/ filamento", _formatar_brl(custo_filamento))
        m2.metric("Custo total estimado", _formatar_brl(custo_total))
        m3.metric("Você lucra", _formatar_brl(lucro_est))
        m4.metric("Margem", f"{margem_est:.1f}%".replace(".", ","))

        if insumo_id is not None and consumo_g > saldo_insumo:
            st.warning(
                f"Atenção: você informou {consumo_g:.0f} g, mas só há {saldo_insumo:.0f} g "
                "desse filamento no estoque. Você ainda pode salvar como Orçamento."
            )
        elif margem_est < 25 and preco_venda > 0:
            st.info("Dica: a margem está abaixo de 25%. Confira se vale ajustar o valor cobrado.")

        if st.button(
            "Salvar Pedido",
            type="primary",
            width="stretch",
            key="ped_btn_criar",
        ):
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
                extra_msg = " (filamento já descontado do estoque)" if baixou else ""
                _flash_set(f"Pedido #{pid} salvo com sucesso{extra_msg}!")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    st.divider()
    df_pedidos, _, _ = carregar_dataframes(db_path)
    if df_pedidos.empty:
        st.info("Nenhum pedido cadastrado ainda. Clique em **➕ Cadastrar novo pedido** acima.")
        return

    # Filtro simples por etapa + busca
    f1, f2 = st.columns([2, 3])
    opcoes_filtro = ["Em andamento", "Todos", *STATUS_PEDIDOS]
    filtro_etapa = f1.selectbox("Mostrar", opcoes_filtro, index=0, key="ped_filtro_etapa")
    busca_txt = f2.text_input(
        "Buscar cliente ou produto",
        placeholder="Digite parte do nome...",
        key="ped_busca",
    )

    df_view = df_pedidos.copy()
    if filtro_etapa == "Em andamento":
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

    st.subheader(f"Seus pedidos ({len(df_view)})")
    if df_view.empty:
        st.info("Nenhum pedido nessa etapa ou busca.")
    else:
        for _, row in df_view.head(20).iterrows():
            pid = int(row["id"])
            status_atual = str(row["status"])
            baixado_txt = (
                "· ✅ Estoque descontado"
                if int(row["estoque_baixado"]) == 1
                else "· ⏳ Estoque ainda não descontado"
            )
            with st.container(border=True):
                c_txt, c_val, c_badge, c_btn = st.columns(
                    [3.2, 1.7, 1.8, 2.0], vertical_alignment="center"
                )
                c_txt.markdown(
                    f"**#{pid} — {row['cliente']}** · {row['produto']}"
                    f"<div class='p3d-card-sub'>"
                    f"{_aviso_prazo(row.get('prazo_entrega'), status_atual)} · "
                    f"{row['insumo_nome']} ({float(row['consumo_gramas']):.0f} g) {baixado_txt}"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                c_val.markdown(
                    f"**{_formatar_brl(float(row['preco_venda']))}**"
                    f"<div class='p3d-card-sub'>Lucro: "
                    f"{_formatar_brl(float(row['lucro_liquido']))} "
                    f"({float(row['margem_pct']):.0f}%)</div>",
                    unsafe_allow_html=True,
                )
                c_badge.markdown(_badge_status_html(status_atual), unsafe_allow_html=True)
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
                        use_container_width=True,
                    ):
                        try:
                            _, msg = atualizar_status_pedido(db_path, pid, proximo)
                            _flash_set(msg)
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                else:
                    c_btn.caption("Finalizado")

        if len(df_view) > 20:
            st.caption(
                f"Mostrando os primeiros 20 de {len(df_view)} pedidos. "
                "Use a busca ou a tabela abaixo."
            )

    # Tabela completa opcional para edição em lote
    with st.expander("✏️ Ver todos ou editar vários pedidos em tabela", expanded=False):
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
                    "Etapa (editável)",
                    options=list(STATUS_PEDIDOS),
                    required=True,
                ),
                "insumo_nome": "Filamento",
                "consumo_gramas": st.column_config.NumberColumn("Consumo (g)", format="%.0f g"),
                "custo_producao": st.column_config.NumberColumn("Custo (R$)", format="R$ %.2f"),
                "preco_venda": st.column_config.NumberColumn("Venda (R$)", format="R$ %.2f"),
                "margem_pct": st.column_config.NumberColumn("Margem (%)", format="%.1f%%"),
                "prazo_entrega": "Prazo",
                "estoque_baixado": st.column_config.CheckboxColumn("Baixa feita?"),
            },
        )

        if st.button("Aplicar alterações da tabela", type="primary", key="ped_btn_aplicar"):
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
                st.info("Nenhuma etapa foi alterada na tabela.")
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
    st.title("🧪 Estoque e Alertas")
    st.markdown(
        '<p class="p3d-section-hint">'
        "Veja rapidinho o que está <strong>acabando (vermelho)</strong>, o que pede "
        "<strong>atenção (amarelo)</strong> e reponha em poucos cliques."
        "</p>",
        unsafe_allow_html=True,
    )

    _, df_insumos, df_mov = carregar_dataframes(db_path)

    col_alert1, col_alert2 = st.columns([3, 1.3], vertical_alignment="center")
    criticos_qtd = (
        int((df_insumos["status_estoque"] == "Crítico").sum()) if not df_insumos.empty else 0
    )
    if criticos_qtd > 0:
        col_alert1.error(f"⚠️ **{criticos_qtd} material(is)** abaixo ou no nível mínimo.")
    else:
        col_alert1.success("🟢 Tudo tranquilo! Nenhum material está abaixo do mínimo.")

    if col_alert2.button(
        "📲 Verificar e Disparar Alertas WhatsApp",
        type="primary",
        use_container_width=True,
    ):
        resultado = disparar_alertas_whatsapp(db_path)
        st.session_state["ultimo_log_whatsapp"] = resultado

    ultimo_log = st.session_state.get("ultimo_log_whatsapp")
    if isinstance(ultimo_log, dict):
        status_alerta = ultimo_log["status"]
        if status_alerta == "enviado":
            st.success(ultimo_log["log"])
        elif status_alerta == "simulado":
            st.info(ultimo_log["log"])
        elif status_alerta == "sem_pendencias":
            st.success(ultimo_log["log"])
        else:
            st.error(ultimo_log["log"])
        if ultimo_log.get("mensagem"):
            with st.expander("Ver mensagem enviada / simulada", expanded=True):
                st.code(ultimo_log["mensagem"], language="text")
                st.json(ultimo_log["payload"])

    st.subheader("Como está cada material")
    if df_insumos.empty:
        st.info("Nenhum material cadastrado ainda.")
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
            if status_e == "Crítico":
                tag = "🔴 Acabando"
            elif status_e == "Atenção":
                tag = "🟡 Atenção"
            else:
                tag = "🟢 Tranquilo"

            with cols[idx % 2], st.container(border=True):
                topo_l, topo_r = st.columns([2.2, 1])
                topo_l.markdown(f"**{item['nome']}**")
                topo_r.markdown(
                    f"<div style='text-align:right;'>{tag}</div>",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f"<div class='p3d-card-sub'>{item['categoria']} · "
                    f"<b>{qtd:.0f} {unidade}</b> disponíveis "
                    f"(mínimo: {minimo:.0f} {unidade})</div>",
                    unsafe_allow_html=True,
                )
                alvo = max(minimo * 2.0, qtd, 1.0)
                st.progress(min(1.0, max(0.0, qtd / alvo)))

        with st.expander("📋 Ver tabela completa com preços de referência", expanded=False):
            tabela_view = pd.DataFrame(
                {
                    "ID": df_insumos["id"],
                    "Material": df_insumos["nome"],
                    "Categoria": df_insumos["categoria"],
                    "Unidade": df_insumos["unidade"],
                    "Disponível": df_insumos["quantidade_atual"],
                    "Mínimo": df_insumos["estoque_minimo"],
                    "Custo Ref. (R$)": df_insumos["custo_unitario"],
                    "Status": df_insumos["status_estoque"],
                }
            )
            estilizada = tabela_view.style.apply(_estilo_linha_estoque, axis=1).format(
                {
                    "Disponível": "{:.1f}",
                    "Mínimo": "{:.1f}",
                    "Custo Ref. (R$)": "R$ {:.2f}",
                }
            )
            st.dataframe(estilizada, hide_index=True, width="stretch")

    st.divider()
    sub_rep, sub_novo, sub_cfg, sub_hist = st.tabs(
        ["➕ Repor ou Dar Baixa", "🆕 Novo Material", "⚙️ Ajustar Mínimo / Preço", "📜 Histórico"]
    )

    insumos_lista = listar_insumos(db_path)

    with sub_rep:
        if not insumos_lista:
            st.info("Cadastre um material primeiro.")
        else:
            mapa = {
                f"{i['nome']} ({i['quantidade_atual']:.0f} {i['unidade']})": i
                for i in insumos_lista
            }
            sel_label = st.selectbox("Qual material?", list(mapa.keys()), key="mov_insumo")
            ins_sel = mapa[sel_label]
            c1, c2 = st.columns(2)
            tipo_mov = c1.selectbox(
                "O que aconteceu?",
                ["Entrada", "Saída"],
                format_func=lambda t: "➕ Comprei / Entrou" if t == "Entrada" else "➖ Usei / Saiu",
                key="mov_tipo",
            )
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
                "Anotação (opcional)",
                placeholder="Ex.: Compra rolo novo na loja",
                key="mov_obs",
            )
            if st.button("Salvar movimentação", type="primary", key="mov_btn"):
                try:
                    novo_saldo = registrar_movimentacao_insumo(
                        db_path,
                        insumo_id=int(ins_sel["id"]),
                        tipo=tipo_mov,
                        quantidade=qtd_mov,
                        observacao=obs_mov,
                    )
                    _flash_set(
                        f"{tipo_mov} registrada! Novo saldo de {ins_sel['nome']}: "
                        f"{novo_saldo:.0f} {ins_sel['unidade']}."
                    )
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    with sub_novo:
        with st.form("form_novo_insumo", clear_on_submit=True):
            n1, n2, n3 = st.columns([2, 1, 1])
            nome_ins = n1.text_input("Nome do material *", placeholder="Ex.: Filamento PLA Verde")
            cat_ins = n2.text_input("Tipo *", value="Filamento")
            un_ins = n3.selectbox("Medida *", list(UNIDADES_INSUMO))
            n4, n5, n6 = st.columns(3)
            qtd_ini = float(n4.number_input("Quanto tem hoje?", min_value=0.0, value=0.0))
            min_ins = float(n5.number_input("Avisar quando baixar de:", min_value=0.0, value=500.0))
            custo_ins = float(
                n6.number_input(
                    "Preço (R$/kg para g; R$/ml ou R$/un)",
                    min_value=0.0,
                    value=110.0,
                )
            )
            submit_ins = st.form_submit_button("Cadastrar material", type="primary")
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
                _flash_set(f"Material '{nome_ins}' cadastrado com sucesso!")
                st.rerun()
            except Exception as exc:
                st.error(f"Não foi possível cadastrar: {exc}")

    with sub_cfg:
        if not insumos_lista:
            st.info("Nenhum material cadastrado.")
        else:
            mapa_cfg = {f"{i['nome']} ({i['unidade']})": i for i in insumos_lista}
            sel_cfg_lbl = st.selectbox("Escolher material", list(mapa_cfg.keys()), key="cfg_ins")
            ins_cfg = mapa_cfg[sel_cfg_lbl]
            with st.form(f"form_cfg_ins_{ins_cfg['id']}"):
                cc1, cc2 = st.columns(2)
                novo_min = float(
                    cc1.number_input(
                        f"Avisar quando baixar de ({ins_cfg['unidade']})",
                        min_value=0.0,
                        value=float(ins_cfg["estoque_minimo"]),
                    )
                )
                novo_custo = float(
                    cc2.number_input(
                        "Preço de referência (R$)",
                        min_value=0.0,
                        value=float(ins_cfg["custo_unitario"]),
                    )
                )
                salvar_cfg = st.form_submit_button("Salvar alterações", type="primary")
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
                        "insumo_nome": "Material",
                        "tipo": "Tipo",
                        "quantidade": "Quantidade",
                        "unidade": "Unid.",
                        "pedido_id": "Pedido #",
                        "observacao": "Anotação",
                    }
                ),
                hide_index=True,
                width="stretch",
            )


# ---------------------------------------------------------------------------
# Aba 4 — Relatórios e Exportação
# ---------------------------------------------------------------------------


def _render_relatorios(db_path: Path) -> None:
    st.title("📑 Relatórios e Planilhas")
    st.markdown(
        '<p class="p3d-section-hint">'
        "Baixe tudo pronto para abrir no Excel ou enviar por WhatsApp / e-mail."
        "</p>",
        unsafe_allow_html=True,
    )

    df_pedidos, df_insumos, df_mov = carregar_dataframes(db_path)

    with st.expander("🔎 Escolher período (opcional — padrão mostra tudo)", expanded=False):
        c1, c2, c3 = st.columns([1, 1, 2])
        if not df_pedidos.empty:
            min_d = date.fromisoformat(str(df_pedidos["data_pedido"].min()))
            max_d = date.fromisoformat(str(df_pedidos["data_pedido"].max()))
        else:
            min_d = date.today() - timedelta(days=60)
            max_d = date.today()

        d_ini = c1.date_input("De", value=min_d, format="DD/MM/YYYY", key="rel_ini")
        d_fim = c2.date_input("Até", value=max_d, format="DD/MM/YYYY", key="rel_fim")
        st_sel = c3.multiselect(
            "Etapas incluídas",
            options=list(STATUS_PEDIDOS),
            default=list(STATUS_PEDIDOS),
            key="rel_status",
        )

    if d_ini > d_fim:
        st.warning("A data inicial não pode ser depois da data final.")
        return

    df_ped_f = filtrar_pedidos(
        df_pedidos,
        data_inicio=d_ini,
        data_fim=d_fim,
        status_selecionados=st_sel,
    )
    df_resumo = resumo_financeiro_mensal(df_ped_f)

    excel_bytes = gerar_excel_bytes(df_ped_f, df_resumo, df_insumos, df_mov)
    csv_pedidos = gerar_csv_bytes(df_ped_f)
    csv_resumo = gerar_csv_bytes(df_resumo)

    b1, b2, b3 = st.columns(3)
    with b1, st.container(border=True):
        st.markdown("**📊 Planilha Completa (Excel)**")
        st.caption("4 abas prontas: resumo do mês, pedidos, estoque e histórico.")
        st.download_button(
            "⬇️ Baixar Excel (.xlsx)",
            data=excel_bytes,
            file_name="gestao_paula3d_relatorio.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            use_container_width=True,
        )
    with b2, st.container(border=True):
        st.markdown("**📦 Lista de Pedidos (CSV)**")
        st.caption(f"{len(df_ped_f)} pedido(s) do período escolhido.")
        st.download_button(
            "⬇️ Baixar Pedidos (.csv)",
            data=csv_pedidos,
            file_name="gestao_paula3d_pedidos.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with b3, st.container(border=True):
        st.markdown("**💰 Resumo por Mês (CSV)**")
        st.caption("Total vendido, custos e lucro mês a mês.")
        st.download_button(
            "⬇️ Baixar Resumo (.csv)",
            data=csv_resumo,
            file_name="gestao_paula3d_resumo_financeiro.csv",
            mime="text/csv",
            use_container_width=True,
        )

    st.divider()
    st.subheader("Prévia: Resumo por mês")
    if df_resumo.empty:
        st.info("Sem dados no período escolhido.")
    else:
        st.dataframe(df_resumo, hide_index=True, width="stretch")

    st.subheader(f"Prévia: Pedidos ({len(df_ped_f)})")
    if df_ped_f.empty:
        st.info("Nenhum pedido no período escolhido.")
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
                    "id": "#",
                    "data_pedido": "Data",
                    "cliente": "Cliente",
                    "produto": "Produto",
                    "status": "Etapa",
                    "consumo_gramas": "Peso (g)",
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
    st.set_page_config(page_title="Gestão Paula 3D", page_icon="🖨️", layout="wide")
    _injetar_estilo()
    db_path = _inicializar_banco()

    # Aplica navegação pendente vinda dos botões de atalho antes de criar o widget
    destino = st.session_state.pop("nav_aba_destino", None)
    if destino in ABAS:
        st.session_state["nav_aba"] = destino

    with st.sidebar:
        st.markdown("## 🖨️ Gestão Paula 3D")
        st.caption("Controle simples do seu ateliê 3D")
        aba = st.radio("Menu", list(ABAS), index=0, key="nav_aba")
        st.divider()
        criticos_side = listar_insumos_criticos(db_path)
        if criticos_side:
            st.error(f"⚠️ {len(criticos_side)} material(is) acabando")
        else:
            st.success("🟢 Estoque em dia")
        with st.expander("Opções de demonstração", expanded=False):
            st.caption("Recarregar substitui os dados atuais por 2 meses de exemplo.")
            if st.button("Recarregar dados demo (2 meses)", key="btn_reset_demo"):
                popular_banco_demo(db_path, limpar_antes=True)
                _flash_set("Banco recarregado com 2 meses de dados de exemplo!")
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
