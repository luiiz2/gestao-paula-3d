"""Aplicação Streamlit — Gestão Paula 3D (BI, Pedidos, Estoque, Alertas e Relatórios)."""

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


def _formatar_brl(valor: float) -> str:
    """Formata número float como moeda brasileira (R$ 1.234,56)."""
    texto = f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {texto}"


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
                "Base inicial de demonstração carregada (2 meses de dados fictícios)."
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
        return ["background-color: rgba(239, 68, 68, 0.22); color: #fecaca;"] * len(row)
    if status == "Atenção":
        return ["background-color: rgba(245, 158, 11, 0.22); color: #fde68a;"] * len(row)
    return [""] * len(row)


# ---------------------------------------------------------------------------
# Aba 1 — Dashboard de BI
# ---------------------------------------------------------------------------


def _render_dashboard(db_path: Path) -> None:
    st.title("📊 Dashboard de BI — Gestão Paula 3D")
    st.caption(
        "Visão executiva de faturamento, margens, consumo de filamento e andamento da produção."
    )

    criticos = listar_insumos_criticos(db_path)
    if criticos:
        resumo = " · ".join(
            f"**{c['nome']}** ({c['quantidade_atual']:.1f}/"
            f"{c['estoque_minimo']:.1f} {c['unidade']})"
            for c in criticos
        )
        st.error(
            f"🚨 **Alerta de estoque mínimo:** {len(criticos)} insumo(s) em nível crítico — "
            f"{resumo}. Acesse **Estoque e Alertas** para repor ou disparar aviso no WhatsApp."
        )

    df_pedidos, _, _ = carregar_dataframes(db_path)

    with st.expander("Filtros de período e status", expanded=True):
        c_ini, c_fim, c_st = st.columns([1, 1, 2])
        if not df_pedidos.empty:
            min_data = date.fromisoformat(str(df_pedidos["data_pedido"].min()))
            max_data = date.fromisoformat(str(df_pedidos["data_pedido"].max()))
        else:
            min_data = date.today() - timedelta(days=60)
            max_data = date.today()

        data_inicio = c_ini.date_input(
            "Data inicial",
            value=min_data,
            format="DD/MM/YYYY",
            key="bi_data_ini",
        )
        data_fim = c_fim.date_input(
            "Data final",
            value=max_data,
            format="DD/MM/YYYY",
            key="bi_data_fim",
        )
        status_sel = c_st.multiselect(
            "Status dos pedidos",
            options=list(STATUS_PEDIDOS),
            default=list(STATUS_PEDIDOS),
            key="bi_status_sel",
        )

    if data_inicio > data_fim:
        st.warning("A data inicial não pode ser posterior à data final.")
        return

    df_filtrado = filtrar_pedidos(
        df_pedidos,
        data_inicio=data_inicio,
        data_fim=data_fim,
        status_selecionados=status_sel,
    )
    kpis = calcular_kpis(df_filtrado)

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Faturamento Total", _formatar_brl(float(kpis["faturamento_total"])))
    k2.metric("Lucro Líquido", _formatar_brl(float(kpis["lucro_liquido"])))
    k3.metric("Margem Média (%)", f"{float(kpis['margem_media_pct']):.1f}%".replace(".", ","))
    k4.metric(
        "Filamento Consumido",
        f"{float(kpis['filamento_consumido_kg']):.2f} kg".replace(".", ","),
        help="Soma de consumo_gramas (em kg) dos pedidos com baixa efetivada no estoque.",
    )
    k5.metric("Pedidos em Aberto", str(kpis["pedidos_em_aberto"]))

    if df_filtrado.empty:
        st.info("Nenhum pedido encontrado para os filtros selecionados.")
        return

    st.divider()
    g1, g2 = st.columns([3, 2])

    with g1:
        st.subheader("Faturamento vs. Lucro por mês")
        df_mensal = faturamento_lucro_por_mes(df_filtrado)
        fig_mes = px.bar(
            df_mensal,
            x="mes_ano",
            y="Valor",
            color="Indicador",
            barmode="group",
            text_auto=".2s",
            color_discrete_map={"Faturamento": "#38bdf8", "Lucro Líquido": "#22c55e"},
            labels={"mes_ano": "Mês", "Valor": "Valor (R$)", "Indicador": ""},
        )
        fig_mes.update_layout(margin=dict(t=20, b=20, l=10, r=10), legend_orientation="h")
        st.plotly_chart(fig_mes, width="stretch")

    with g2:
        st.subheader("Pedidos por Status")
        df_status = pedidos_por_status(df_filtrado)
        fig_status = px.pie(
            df_status,
            names="status",
            values="quantidade",
            hole=0.45,
            color_discrete_sequence=px.colors.qualitative.Set2,
        )
        fig_status.update_traces(textposition="inside", textinfo="percent+value")
        fig_status.update_layout(margin=dict(t=20, b=20, l=10, r=10))
        st.plotly_chart(fig_status, width="stretch")

    st.subheader("Top Produtos mais lucrativos")
    df_top = top_produtos_lucrativos(df_filtrado, top_n=8)
    fig_top = px.bar(
        df_top,
        x="lucro_liquido",
        y="produto",
        orientation="h",
        text_auto=".2f",
        color="lucro_liquido",
        color_continuous_scale="Tealgrn",
        labels={"lucro_liquido": "Lucro Líquido (R$)", "produto": "Produto"},
    )
    fig_top.update_layout(
        margin=dict(t=10, b=20, l=10, r=10),
        coloraxis_showscale=False,
        height=380,
    )
    st.plotly_chart(fig_top, width="stretch")


# ---------------------------------------------------------------------------
# Aba 2 — Gestão de Pedidos
# ---------------------------------------------------------------------------


def _render_pedidos(db_path: Path) -> None:
    st.title("📦 Gestão de Pedidos")
    st.caption(
        "Ao mover um pedido para **Fila de Impressão** ou **Pronto**, o filamento principal é "
        "baixado automaticamente do estoque (uma única vez por pedido, sem dupla contagem)."
    )

    insumos = listar_insumos(db_path)
    filamentos = [i for i in insumos if i["unidade"] == "g"] or insumos

    with st.expander(
        "➕ Cadastrar novo pedido (cálculo automático de custo e margem)",
        expanded=True,
    ):
        c1, c2, c3 = st.columns([2, 2, 1])
        cliente = c1.text_input("Cliente *", placeholder="Ex.: Mariana Costa", key="ped_cliente")
        produto = c2.text_input(
            "Produto *",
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
            f"{i['nome']} ({i['quantidade_atual']:.0f} {i['unidade']})": i for i in filamentos
        }
        if opcoes_insumo:
            insumo_label = c4.selectbox(
                "Insumo principal (filamento)",
                list(opcoes_insumo.keys()),
                key="ped_insumo",
            )
            insumo_sel = opcoes_insumo[insumo_label]
            insumo_id = int(insumo_sel["id"])
            custo_kg = float(insumo_sel["custo_unitario"])
        else:
            insumo_id = None
            custo_kg = 0.0
            c4.warning("Cadastre insumos na aba Estoque.")

        consumo_g = float(
            c5.number_input(
                "Consumo estimado (g)",
                min_value=0.0,
                value=120.0,
                step=10.0,
                key="ped_consumo",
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
                "Outros custos (pintura, energia, emb.) R$",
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

        # Cálculo em tempo real fora de st.form
        custo_filamento = (consumo_g / 1000.0) * custo_kg
        custo_total = round(custo_filamento + custo_extra, 2)
        lucro_est = round(preco_venda - custo_total, 2)
        margem_est = (lucro_est / preco_venda) * 100.0 if preco_venda > 0 else 0.0

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Custo do filamento", _formatar_brl(custo_filamento))
        m2.metric("Custo de produção est.", _formatar_brl(custo_total))
        m3.metric("Lucro estimado", _formatar_brl(lucro_est))
        m4.metric("Margem estimada", f"{margem_est:.1f}%".replace(".", ","))

        if st.button("Cadastrar Pedido", type="primary", key="ped_btn_criar"):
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
                extra_msg = " (baixa automática realizada no estoque)" if baixou else ""
                _flash_set(f"Pedido #{pid} cadastrado com sucesso{extra_msg}!")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    st.divider()
    st.subheader("Tabela interativa de pedidos e atualização de status")
    df_pedidos, _, _ = carregar_dataframes(db_path)
    if df_pedidos.empty:
        st.info("Nenhum pedido cadastrado até o momento.")
        return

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
                "Status (editável)",
                options=list(STATUS_PEDIDOS),
                required=True,
            ),
            "insumo_nome": "Filamento principal",
            "consumo_gramas": st.column_config.NumberColumn("Consumo (g)", format="%.1f g"),
            "custo_producao": st.column_config.NumberColumn("Custo (R$)", format="R$ %.2f"),
            "preco_venda": st.column_config.NumberColumn("Venda (R$)", format="R$ %.2f"),
            "margem_pct": st.column_config.NumberColumn("Margem (%)", format="%.1f%%"),
            "prazo_entrega": "Prazo",
            "estoque_baixado": st.column_config.CheckboxColumn("Baixa feita?"),
        },
    )

    if st.button("Aplicar alterações de status", type="primary", key="ped_btn_aplicar"):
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
            st.info("Nenhum status foi alterado na tabela.")
        else:
            if erros:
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
    st.caption(
        "Destaque em **vermelho** para itens abaixo/no mínimo e **amarelo** para itens em "
        "atenção (até 25% acima do mínimo)."
    )

    _, df_insumos, df_mov = carregar_dataframes(db_path)

    # Botão principal de alertas WhatsApp
    col_alert1, col_alert2 = st.columns([3, 1])
    criticos_qtd = (
        int((df_insumos["status_estoque"] == "Crítico").sum()) if not df_insumos.empty else 0
    )
    if criticos_qtd > 0:
        col_alert1.warning(f"Há **{criticos_qtd}** insumo(s) abaixo ou no estoque mínimo.")
    else:
        col_alert1.success("Todos os insumos estão acima do estoque mínimo.")

    if col_alert2.button("📲 Verificar e Disparar Alertas WhatsApp", type="primary"):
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
            with st.expander("Ver mensagem e log completo do disparo WhatsApp", expanded=True):
                st.code(ultimo_log["mensagem"], language="text")
                st.json(ultimo_log["payload"])

    st.subheader("Posição atual do estoque")
    if df_insumos.empty:
        st.info("Nenhum insumo cadastrado.")
    else:
        tabela_view = pd.DataFrame(
            {
                "ID": df_insumos["id"],
                "Insumo": df_insumos["nome"],
                "Categoria": df_insumos["categoria"],
                "Unidade": df_insumos["unidade"],
                "Qtd Atual": df_insumos["quantidade_atual"],
                "Estoque Mínimo": df_insumos["estoque_minimo"],
                "Custo Ref. (R$)": df_insumos["custo_unitario"],
                "Status": df_insumos["status_estoque"],
            }
        )
        estilizada = tabela_view.style.apply(_estilo_linha_estoque, axis=1).format(
            {
                "Qtd Atual": "{:.1f}",
                "Estoque Mínimo": "{:.1f}",
                "Custo Ref. (R$)": "R$ {:.2f}",
            }
        )
        st.dataframe(estilizada, hide_index=True, width="stretch")

    st.divider()
    sub_rep, sub_novo, sub_cfg, sub_hist = st.tabs(
        ["Reposição / Saída Manual", "Cadastrar Insumo", "Editar Mínimo/Custo", "Movimentações"]
    )

    insumos_lista = listar_insumos(db_path)

    with sub_rep:
        if not insumos_lista:
            st.info("Cadastre um insumo primeiro.")
        else:
            mapa = {
                f"{i['nome']} ({i['quantidade_atual']:.1f} {i['unidade']})": i
                for i in insumos_lista
            }
            sel_label = st.selectbox("Insumo", list(mapa.keys()), key="mov_insumo")
            ins_sel = mapa[sel_label]
            c1, c2 = st.columns(2)
            tipo_mov = c1.selectbox("Tipo de movimentação", ["Entrada", "Saída"], key="mov_tipo")
            qtd_mov = float(
                c2.number_input(
                    f"Quantidade ({ins_sel['unidade']})",
                    min_value=0.1,
                    value=100.0 if ins_sel["unidade"] != "un" else 10.0,
                    step=10.0 if ins_sel["unidade"] != "un" else 1.0,
                    key="mov_qtd",
                )
            )
            obs_mov = st.text_input(
                "Observação",
                placeholder="Ex.: Compra rolo novo",
                key="mov_obs",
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
                        f"{tipo_mov} registrada! Novo saldo de {ins_sel['nome']}: "
                        f"{novo_saldo:.1f} {ins_sel['unidade']}."
                    )
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    with sub_novo:
        with st.form("form_novo_insumo", clear_on_submit=True):
            n1, n2, n3 = st.columns([2, 1, 1])
            nome_ins = n1.text_input("Nome do insumo *")
            cat_ins = n2.text_input("Categoria *", value="Filamento")
            un_ins = n3.selectbox("Unidade *", list(UNIDADES_INSUMO))
            n4, n5, n6 = st.columns(3)
            qtd_ini = float(n4.number_input("Quantidade inicial", min_value=0.0, value=0.0))
            min_ins = float(n5.number_input("Estoque mínimo", min_value=0.0, value=500.0))
            custo_ins = float(
                n6.number_input(
                    "Custo ref. (R$/kg para g; R$/ml ou R$/un)",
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
                _flash_set(f"Insumo '{nome_ins}' cadastrado com sucesso!")
                st.rerun()
            except Exception as exc:
                st.error(f"Não foi possível cadastrar: {exc}")

    with sub_cfg:
        if not insumos_lista:
            st.info("Nenhum insumo cadastrado.")
        else:
            mapa_cfg = {f"{i['nome']} ({i['unidade']})": i for i in insumos_lista}
            sel_cfg_lbl = st.selectbox("Selecionar insumo", list(mapa_cfg.keys()), key="cfg_ins")
            ins_cfg = mapa_cfg[sel_cfg_lbl]
            with st.form(f"form_cfg_ins_{ins_cfg['id']}"):
                cc1, cc2 = st.columns(2)
                novo_min = float(
                    cc1.number_input(
                        f"Novo estoque mínimo ({ins_cfg['unidade']})",
                        min_value=0.0,
                        value=float(ins_cfg["estoque_minimo"]),
                    )
                )
                novo_custo = float(
                    cc2.number_input(
                        "Novo custo unitário / ref. (R$)",
                        min_value=0.0,
                        value=float(ins_cfg["custo_unitario"]),
                    )
                )
                salvar_cfg = st.form_submit_button("Salvar parâmetros")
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
                        "id",
                        "data",
                        "insumo_nome",
                        "tipo",
                        "quantidade",
                        "unidade",
                        "pedido_id",
                        "observacao",
                    ]
                ],
                hide_index=True,
                width="stretch",
            )


# ---------------------------------------------------------------------------
# Aba 4 — Relatórios
# ---------------------------------------------------------------------------


def _render_relatorios(db_path: Path) -> None:
    st.title("📑 Relatórios e Exportação")
    st.caption(
        "Exporte a base completa de pedidos, o resumo financeiro mensal e a posição de estoque "
        "em **Excel (.xlsx)** ou **CSV**."
    )

    df_pedidos, df_insumos, df_mov = carregar_dataframes(db_path)

    c1, c2, c3 = st.columns([1, 1, 2])
    if not df_pedidos.empty:
        min_d = date.fromisoformat(str(df_pedidos["data_pedido"].min()))
        max_d = date.fromisoformat(str(df_pedidos["data_pedido"].max()))
    else:
        min_d = date.today() - timedelta(days=60)
        max_d = date.today()

    d_ini = c1.date_input("Data inicial", value=min_d, format="DD/MM/YYYY", key="rel_ini")
    d_fim = c2.date_input("Data final", value=max_d, format="DD/MM/YYYY", key="rel_fim")
    st_sel = c3.multiselect(
        "Status",
        options=list(STATUS_PEDIDOS),
        default=list(STATUS_PEDIDOS),
        key="rel_status",
    )

    if d_ini > d_fim:
        st.warning("A data inicial não pode ser posterior à data final.")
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
    b1.download_button(
        "⬇️ Exportar Relatório Completo (.xlsx)",
        data=excel_bytes,
        file_name="gestao_paula3d_relatorio.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
    )
    b2.download_button(
        "⬇️ Exportar Base de Pedidos (.csv)",
        data=csv_pedidos,
        file_name="gestao_paula3d_pedidos.csv",
        mime="text/csv",
    )
    b3.download_button(
        "⬇️ Exportar Resumo Financeiro (.csv)",
        data=csv_resumo,
        file_name="gestao_paula3d_resumo_financeiro.csv",
        mime="text/csv",
    )

    st.divider()
    st.subheader("Resumo Financeiro Mensal")
    if df_resumo.empty:
        st.info("Sem dados no período selecionado.")
    else:
        st.dataframe(df_resumo, hide_index=True, width="stretch")

    st.subheader(f"Pedidos no recorte ({len(df_ped_f)})")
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
            ],
            hide_index=True,
            width="stretch",
        )


def main() -> None:
    st.set_page_config(page_title="Gestão Paula 3D", page_icon="🖨️", layout="wide")
    db_path = _inicializar_banco()

    with st.sidebar:
        st.title("🖨️ Gestão Paula 3D")
        st.caption("BI & Controle de Produção 3D")
        aba = st.radio("Navegação", list(ABAS), index=0, key="nav_aba")
        st.divider()
        st.caption("Dados fictícios carregados automaticamente se o banco iniciar vazio.")
        if st.button("Recarregar dados demo (2 meses)", key="btn_reset_demo"):
            popular_banco_demo(db_path, limpar_antes=True)
            _flash_set("Banco recarregado com 2 meses de dados fictícios!")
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
