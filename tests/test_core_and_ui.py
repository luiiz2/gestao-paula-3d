"""Testes automatizados das regras de negócio, BI, alertas WhatsApp e UI (4 abas)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import openpyxl
import pytest
from streamlit.testing.v1 import AppTest

from src.alerts import disparar_alertas_whatsapp
from src.analytics import (
    calcular_kpis,
    carregar_dataframes,
    faturamento_lucro_por_mes,
    gerar_csv_bytes,
    gerar_excel_bytes,
    pedidos_por_status,
    resumo_financeiro_mensal,
    top_produtos_lucrativos,
)
from src.database import (
    atualizar_status_pedido,
    banco_vazio,
    criar_insumo,
    criar_pedido,
    init_db,
    listar_insumos,
    listar_insumos_criticos,
    listar_movimentacoes,
    listar_pedidos,
)
from src.seed import inicializar_banco_e_seed_se_vazio, popular_banco_demo

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_seed_cria_dados_realistas_com_alertas_criticos(tmp_path: Path) -> None:
    db_path = tmp_path / "demo.db"
    resumo = popular_banco_demo(db_path, limpar_antes=True)
    assert resumo["insumos"] == 8
    assert resumo["pedidos"] == 180

    criticos = listar_insumos_criticos(db_path)
    assert len(criticos) >= 2

    df_pedidos, df_insumos, df_mov = carregar_dataframes(db_path)
    assert len(df_pedidos) == 180
    assert df_pedidos["mes_ano"].nunique() >= 12
    assert (df_insumos["status_estoque"] == "Crítico").sum() >= 2
    assert (df_insumos["status_estoque"] == "Atenção").sum() >= 1
    assert not df_mov.empty

    kpis = calcular_kpis(df_pedidos)
    assert kpis["faturamento_total"] > 0
    assert kpis["lucro_liquido"] > 0
    assert 0 < kpis["margem_media_pct"] < 100
    assert kpis["ticket_medio"] > 0
    assert kpis["qtd_confirmados"] < len(df_pedidos)
    assert kpis["qtd_orcamentos"] >= 1
    assert kpis["pipeline_orcamento"] > 0
    assert kpis["filamento_consumido_kg"] > 0
    assert kpis["pedidos_em_aberto"] > 0


def test_orcamento_excluido_de_faturamento_e_curva_abc(tmp_path: Path) -> None:
    from datetime import date

    db_path = tmp_path / "regras_bi.db"
    init_db(db_path)
    ins_id = criar_insumo(
        db_path,
        nome="PLA Cinza",
        categoria="Filamento",
        unidade="g",
        quantidade_atual=1000.0,
        estoque_minimo=200.0,
        custo_unitario=100.0,
    )
    # 1 pedido confirmado e atrasado
    criar_pedido(
        db_path,
        data_pedido="2026-12-01",
        cliente="C1",
        produto="Item A",
        status="Fila de Impressão",
        insumo_principal_id=ins_id,
        consumo_gramas=100.0,
        custo_producao=40.0,
        preco_venda=100.0,
        prazo_entrega="2026-12-10",
    )
    # 1 orçamento (NÃO pode entrar no faturamento confirmado)
    criar_pedido(
        db_path,
        data_pedido="2026-12-05",
        cliente="C2",
        produto="Item Orcamento",
        status="Orçamento",
        insumo_principal_id=ins_id,
        consumo_gramas=50.0,
        custo_producao=20.0,
        preco_venda=250.0,
        prazo_entrega="2026-12-30",
    )
    df_pedidos, _, _ = carregar_dataframes(db_path)
    kpis = calcular_kpis(df_pedidos, data_referencia=date(2026, 12, 20))
    assert kpis["faturamento_total"] == 100.0
    assert kpis["lucro_liquido"] == 60.0
    assert kpis["ticket_medio"] == 100.0
    assert kpis["qtd_confirmados"] == 1
    assert kpis["qtd_orcamentos"] == 1
    assert kpis["pipeline_orcamento"] == 250.0
    assert kpis["pedidos_atrasados"] == 1

    df_top = top_produtos_lucrativos(df_pedidos)
    assert list(df_top["produto"]) == ["Item A"]
    assert list(df_top["curva_abc"]) == ["A"]
    assert round(float(df_top["participacao_pct"].sum()), 2) == 100.0
    assert resumo_financeiro_mensal(df_pedidos)["faturamento_total"].sum() == 100.0


def test_baixa_automatica_sem_duplicidade_e_bloqueio_saldo(tmp_path: Path) -> None:
    db_path = tmp_path / "estoque.db"
    init_db(db_path)
    pla_id = criar_insumo(
        db_path,
        nome="Filamento Teste",
        categoria="Filamento",
        unidade="g",
        quantidade_atual=300.0,
        estoque_minimo=100.0,
        custo_unitario=100.0,
    )

    ped_id, baixou = criar_pedido(
        db_path,
        data_pedido="2026-12-20",
        cliente="Cliente A",
        produto="Miniatura",
        status="Orçamento",
        insumo_principal_id=pla_id,
        consumo_gramas=150.0,
        custo_producao=40.0,
        preco_venda=120.0,
    )
    assert baixou is False
    assert listar_insumos(db_path)[0]["quantidade_atual"] == 300.0

    # Move para Fila de Impressão -> baixa única de 150 g
    baixou_fila, _ = atualizar_status_pedido(db_path, ped_id, "Fila de Impressão")
    assert baixou_fila is True
    assert listar_insumos(db_path)[0]["quantidade_atual"] == 150.0

    # Move para Pronto -> NÃO pode baixar novamente!
    baixou_pronto, msg_pronto = atualizar_status_pedido(db_path, ped_id, "Pronto")
    assert baixou_pronto is False
    assert "já havia sido baixado" in msg_pronto
    assert listar_insumos(db_path)[0]["quantidade_atual"] == 150.0

    saidas = [m for m in listar_movimentacoes(db_path) if m["tipo"] == "Saída"]
    assert len(saidas) == 1
    assert saidas[0]["quantidade"] == 150.0

    # Segundo pedido exigindo 200 g (disponível: 150 g) deve falhar com rollback
    ped2_id, _ = criar_pedido(
        db_path,
        data_pedido="2026-12-21",
        cliente="Cliente B",
        produto="Busto Grande",
        status="Orçamento",
        insumo_principal_id=pla_id,
        consumo_gramas=200.0,
        custo_producao=50.0,
        preco_venda=180.0,
    )
    with pytest.raises(ValueError, match="Saldo insuficiente"):
        atualizar_status_pedido(db_path, ped2_id, "Fila de Impressão")
    assert listar_insumos(db_path)[0]["quantidade_atual"] == 150.0


def test_analytics_exports_excel_e_csv(tmp_path: Path) -> None:
    db_path = tmp_path / "bi.db"
    popular_banco_demo(db_path)
    df_pedidos, df_insumos, df_mov = carregar_dataframes(db_path)

    assert not faturamento_lucro_por_mes(df_pedidos).empty
    assert not pedidos_por_status(df_pedidos).empty
    assert not top_produtos_lucrativos(df_pedidos).empty
    df_resumo = resumo_financeiro_mensal(df_pedidos)
    assert not df_resumo.empty

    xlsx_bytes = gerar_excel_bytes(df_pedidos, df_resumo, df_insumos, df_mov)
    xlsx_file = tmp_path / "relatorio.xlsx"
    xlsx_file.write_bytes(xlsx_bytes)
    wb = openpyxl.load_workbook(xlsx_file, data_only=True)
    assert set(wb.sheetnames) == {"Resumo_Financeiro", "Pedidos", "Estoque", "Movimentacoes"}
    wb.close()

    csv_bytes = gerar_csv_bytes(df_pedidos)
    assert csv_bytes.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM


def test_alertas_whatsapp_simulacao_e_webhook_real(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "alertas.db"
    popular_banco_demo(db_path)

    # Modo simulação (URL vazia)
    monkeypatch.setenv("WHATSAPP_WEBHOOK_URL", "")
    sim = disparar_alertas_whatsapp(db_path)
    assert sim["status"] == "simulado"
    assert sim["quantidade_itens"] >= 2
    assert "MODO SIMULAÇÃO" in sim["log"]
    assert "ALERTA DE ESTOQUE" in sim["mensagem"]

    # Modo envio real (mockado)
    monkeypatch.setenv("WHATSAPP_WEBHOOK_URL", "https://exemplo.local/webhook")
    monkeypatch.setenv("WHATSAPP_API_TOKEN", "token-teste")
    monkeypatch.setenv("WHATSAPP_RECIPIENT", "5511999999999")
    mock_resp = MagicMock(status_code=200)
    mock_resp.raise_for_status.return_value = None
    with patch("src.alerts.requests.post", return_value=mock_resp) as mock_post:
        enviado = disparar_alertas_whatsapp(db_path)
    assert enviado["status"] == "enviado"
    assert enviado["http_status"] == 200
    assert mock_post.called


def test_apptest_quatro_abas_e_disparo_alerta(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "app_demo.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("AUTO_SEED_IF_EMPTY", "true")
    monkeypatch.setenv("WHATSAPP_WEBHOOK_URL", "")

    at = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=25)
    assert not at.exception
    assert db_file.is_file()

    for aba in (
        "Visão Geral",
        "Pedidos",
        "Estoque e Alertas",
        "Relatórios",
    ):
        at.radio(key="nav_aba").set_value(aba).run(timeout=25)
        assert not at.exception, f"Erro na aba {aba}: {at.exception}"

    # Volta para Estoque e Alertas e testa o botão WhatsApp
    at.radio(key="nav_aba").set_value("Estoque e Alertas").run(timeout=25)
    btn_wa = next(b for b in at.button if "WhatsApp" in b.label)
    btn_wa.click().run(timeout=25)
    assert not at.exception
    assert any("MODO SIMULAÇÃO" in info.value for info in at.info)


def test_apptest_atalhos_rapidos_navegacao(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "app_atalhos.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("AUTO_SEED_IF_EMPTY", "true")
    monkeypatch.setenv("WHATSAPP_WEBHOOK_URL", "")

    at = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=25)
    assert not at.exception

    # Botão rápido "Novo pedido" navega direto para Pedidos
    at.button(key="home_novo_ped").click().run(timeout=25)
    assert not at.exception
    assert at.radio(key="nav_aba").value == "Pedidos"

    # Volta para Visão Geral e aciona "Gerenciar estoque"
    at.radio(key="nav_aba").set_value("Visão Geral").run(timeout=25)
    at.button(key="home_ir_estoque").click().run(timeout=25)
    assert not at.exception
    assert at.radio(key="nav_aba").value == "Estoque e Alertas"


def test_app_inicia_zerado_e_botao_carrega_e_limpa_demo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "zerado.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.delenv("AUTO_SEED_IF_EMPTY", raising=False)

    at = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=25)
    assert not at.exception
    assert listar_insumos(db_file) == []
    assert listar_pedidos(db_file) == []

    # Clica no botão para carregar dados de demonstração
    at.button(key="home_btn_demo").click().run(timeout=25)
    assert not at.exception
    assert len(listar_insumos(db_file)) == 8
    assert len(listar_pedidos(db_file)) == 180

    # Limpa a base novamente pela barra lateral
    at.button(key="btn_clear_demo").click().run(timeout=25)
    assert not at.exception
    assert listar_insumos(db_file) == []
    assert listar_pedidos(db_file) == []


def test_filtros_visao_geral_com_botao_aplicar_e_proximas_entregas(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import date, timedelta

    db_file = tmp_path / "filtros.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("AUTO_SEED_IF_EMPTY", "true")

    at = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=25)
    assert not at.exception
    fat_total = at.metric[0].value

    # Filtra apenas pedidos bem antigos (nenhum aberto -> Próximas entregas deve sumir)
    data_corte = date.today() - timedelta(days=30)
    at.date_input(key="bi_data_fim").set_value(data_corte)
    btn_aplicar = next(b for b in at.button if b.label == "Aplicar filtros")
    btn_aplicar.click().run(timeout=25)
    assert not at.exception
    assert at.metric[0].value != fat_total
    assert not any("Próximas entregas" in m.value for m in at.markdown)

    # Restaura filtros e volta ao total completo
    btn_restaurar = next(b for b in at.button if b.label == "Restaurar filtros")
    btn_restaurar.click().run(timeout=25)
    assert not at.exception
    assert at.metric[0].value == fat_total
    assert any("Próximas entregas" in m.value for m in at.markdown)


def test_auto_seed_popula_banco_novo_e_vazio_e_e_idempotente(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1) Banco ainda inexistente -> cria schema e popula automaticamente
    db_novo = tmp_path / "novo.db"
    assert not db_novo.exists()
    assert banco_vazio(db_novo) is True
    _, seeded_novo = inicializar_banco_e_seed_se_vazio(db_novo, auto_seed=True)
    assert seeded_novo is True
    assert len(listar_insumos(db_novo)) == 8
    assert len(listar_pedidos(db_novo)) == 180

    # 2) Segunda execução no mesmo banco não duplica nada
    _, seeded_rep = inicializar_banco_e_seed_se_vazio(db_novo, auto_seed=True)
    assert seeded_rep is False
    assert len(listar_insumos(db_novo)) == 8
    assert len(listar_pedidos(db_novo)) == 180

    # 3) Banco já criado com tabelas insumos e pedidos vazias -> popula uma vez
    db_vazio = tmp_path / "vazio.db"
    init_db(db_vazio)
    assert banco_vazio(db_vazio) is True
    _, seeded_vazio = inicializar_banco_e_seed_se_vazio(db_vazio, auto_seed=True)
    assert seeded_vazio is True
    assert len(listar_insumos(db_vazio)) == 8
    assert len(listar_pedidos(db_vazio)) == 180

    # 4) popular_banco_demo sem limpar_antes também é idempotente
    retorno_dup = popular_banco_demo(db_vazio, limpar_antes=False)
    assert retorno_dup["seeded"] is False
    assert len(listar_insumos(db_vazio)) == 8
    assert len(listar_pedidos(db_vazio)) == 180

    # 5) Banco com apenas 1 insumo do usuário (0 pedidos) NÃO recebe dados demo
    db_parcial = tmp_path / "parcial.db"
    init_db(db_parcial)
    criar_insumo(
        db_parcial,
        nome="Insumo Próprio",
        categoria="Filamento",
        unidade="g",
        quantidade_atual=1000.0,
        estoque_minimo=200.0,
        custo_unitario=105.0,
    )
    assert banco_vazio(db_parcial) is False
    _, seeded_parcial = inicializar_banco_e_seed_se_vazio(db_parcial, auto_seed=True)
    assert seeded_parcial is False
    assert [i["nome"] for i in listar_insumos(db_parcial)] == ["Insumo Próprio"]
    assert listar_pedidos(db_parcial) == []

    # 6) Reiniciar segunda sessão AppTest preserva dados criados pelo usuário sem duplicar
    db_sess = tmp_path / "sessoes.db"
    monkeypatch.setenv("DB_PATH", str(db_sess))
    monkeypatch.setenv("AUTO_SEED_IF_EMPTY", "true")
    at1 = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=25)
    assert not at1.exception
    assert len(listar_insumos(db_sess)) == 8
    assert len(listar_pedidos(db_sess)) == 180

    ins_usuario_id = criar_insumo(
        db_sess,
        nome="Filamento PETG Usuário",
        categoria="Filamento",
        unidade="g",
        quantidade_atual=900.0,
        estoque_minimo=200.0,
        custo_unitario=125.0,
    )
    criar_pedido(
        db_sess,
        data_pedido="2026-12-22",
        cliente="Cliente Real Teste",
        produto="Peça Personalizada",
        status="Orçamento",
        insumo_principal_id=ins_usuario_id,
        consumo_gramas=100.0,
        custo_producao=45.0,
        preco_venda=130.0,
    )

    at2 = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=25)
    assert not at2.exception
    assert len(listar_insumos(db_sess)) == 9
    assert len(listar_pedidos(db_sess)) == 181
    assert any(i["nome"] == "Filamento PETG Usuário" for i in listar_insumos(db_sess))
    assert any(p["cliente"] == "Cliente Real Teste" for p in listar_pedidos(db_sess))


def test_alertas_whatsapp_padrao_simulacao_sem_chamada_externa(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "sim_padrao.db"
    inicializar_banco_e_seed_se_vazio(db_path, auto_seed=True)
    monkeypatch.delenv("WHATSAPP_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("WHATSAPP_API_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_RECIPIENT", raising=False)

    with patch("src.alerts.requests.post") as mock_post:
        res = disparar_alertas_whatsapp(db_path)

    assert res["status"] == "simulado"
    assert not mock_post.called


def test_lancadores_windows_existem_e_sao_validos() -> None:
    bat_path = REPO_ROOT / "Abrir_Gestao_Paula_3D.bat"
    vbs_path = REPO_ROOT / "Criar_Atalho_Area_de_Trabalho.vbs"
    assert bat_path.is_file()
    assert vbs_path.is_file()

    bat_bytes = bat_path.read_bytes()
    assert not bat_bytes.startswith(b"\xef\xbb\xbf"), ".bat deve ser UTF-8 sem BOM"
    bat_text = bat_bytes.decode("utf-8")
    assert "chcp 65001" in bat_text
    assert 'cd /d "%~dp0"' in bat_text
    assert "8501" in bat_text
    assert "8502" in bat_text
    assert "Gestao_Paula_3D_Main" in bat_text
    assert "git worktree add" in bat_text
    assert "export_bi_dataset.py" in bat_text
    assert "--server.headless false" in bat_text
    assert "Mantenha esta janela aberta enquanto usa o sistema" in bat_text

    vbs_bytes = vbs_path.read_bytes()
    vbs_text = vbs_bytes.decode("ascii")
    assert 'SpecialFolders("Desktop")' in vbs_text
    assert "Abrir_Gestao_Paula_3D.bat" in vbs_text
