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
    criar_insumo,
    criar_pedido,
    init_db,
    listar_insumos,
    listar_insumos_criticos,
    listar_movimentacoes,
)
from src.seed import popular_banco_demo

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_seed_cria_dados_realistas_com_alertas_criticos(tmp_path: Path) -> None:
    db_path = tmp_path / "demo.db"
    resumo = popular_banco_demo(db_path, limpar_antes=True)
    assert resumo["insumos"] == 8
    assert resumo["pedidos"] == 36

    criticos = listar_insumos_criticos(db_path)
    assert len(criticos) >= 2

    df_pedidos, df_insumos, df_mov = carregar_dataframes(db_path)
    assert len(df_pedidos) == 36
    assert (df_insumos["status_estoque"] == "Crítico").sum() >= 2
    assert (df_insumos["status_estoque"] == "Atenção").sum() >= 1
    assert not df_mov.empty

    kpis = calcular_kpis(df_pedidos)
    assert kpis["faturamento_total"] > 0
    assert kpis["lucro_liquido"] > 0
    assert 0 < kpis["margem_media_pct"] < 100
    assert kpis["filamento_consumido_kg"] > 0
    assert kpis["pedidos_em_aberto"] > 0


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
        "📊 Dashboard de BI",
        "📦 Gestão de Pedidos",
        "🧪 Estoque e Alertas",
        "📑 Relatórios",
    ):
        at.radio(key="nav_aba").set_value(aba).run(timeout=25)
        assert not at.exception, f"Erro na aba {aba}: {at.exception}"

    # Volta para Estoque e Alertas e testa o botão WhatsApp
    at.radio(key="nav_aba").set_value("🧪 Estoque e Alertas").run(timeout=25)
    btn_wa = next(b for b in at.button if "WhatsApp" in b.label)
    btn_wa.click().run(timeout=25)
    assert not at.exception
    assert any("MODO SIMULAÇÃO" in info.value for info in at.info)
