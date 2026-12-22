"""Script para popular o banco SQLite com 2 meses realistas de operação (portfólio)."""

from __future__ import annotations

import argparse
import random
import threading
from datetime import date, timedelta
from pathlib import Path

from src.database import (
    STATUS_PEDIDOS,
    banco_vazio,
    criar_insumo,
    criar_pedido,
    init_db,
    limpar_dados,
    listar_insumos,
    registrar_movimentacao_insumo,
)

# Evita corrida em inicializações simultâneas no Streamlit Community Cloud
_INIT_LOCK = threading.Lock()

CLIENTES_DEMO: tuple[str, ...] = (
    "Mariana Costa",
    "Rafael Mendes",
    "Camila Rocha",
    "Lucas Ferreira",
    "Beatriz Almeida",
    "Thiago Oliveira",
    "Juliana Santos",
    "Pedro Henrique",
    "Larissa Lima",
    "Gustavo Martins",
    "Fernanda Ribeiro",
    "Diego Carvalho",
)

# (produto, insumo_nome, consumo_g, custo_extra_mao_obra_pintura, preco_venda)
CATALOGO_DEMO: tuple[tuple[str, str, float, float, float], ...] = (
    ("Busto Colecionável Anime 18cm (Pintado)", "Filamento PLA Cinza", 190.0, 65.0, 189.90),
    ("Action Figure Chibi Personalizado", "Filamento PLA Branco", 145.0, 58.0, 159.90),
    ("Kit 5 Chaveiros Geek Personalizados", "Filamento PLA Preto", 95.0, 22.0, 69.90),
    ("Luminária Litofania Casal", "Filamento PLA Branco", 160.0, 38.0, 139.90),
    ("Suporte Controle Gamer Dragão", "Filamento PLA Preto", 210.0, 25.0, 119.90),
    ("Diorama Miniatura RPG (Pintado à mão)", "Filamento PLA Cinza", 230.0, 82.0, 239.00),
    ("Vaso Geométrico Seda Vermelho", "Filamento PLA Vermelho Seda", 175.0, 16.0, 94.90),
    ("Chaveiro Logo Empresa (Lote 10 un)", "Filamento PLA Preto", 120.0, 28.0, 99.90),
    ("Mascote Pet Personalizado 12cm", "Filamento PLA Branco", 130.0, 62.0, 169.00),
    ("Troféu Evento Local 20cm", "Filamento PLA Vermelho Seda", 220.0, 32.0, 149.90),
)


def popular_banco_demo(
    db_path: Path | None = None,
    *,
    limpar_antes: bool = False,
) -> dict[str, int | bool]:
    """Popula 8 insumos e 36 pedidos de forma idempotente (não duplica se já houver dados)."""
    target = init_db(db_path)
    if limpar_antes:
        limpar_dados(target)
    elif not banco_vazio(target):
        return {"insumos": 0, "pedidos": 0, "seeded": False}

    rng = random.Random(42)
    hoje = date.today()
    inicio_data = hoje - timedelta(days=60)
    data_entrada_inicial = f"{inicio_data.isoformat()} 09:00:00"

    # Custo de referência: R$/kg para 'g', R$/ml para 'ml', R$/un para 'un'
    definicao_insumos = [
        ("Filamento PLA Preto", "Filamento", "g", 3400.0, 500.0, 108.00),
        ("Filamento PLA Branco", "Filamento", "g", 3200.0, 500.0, 112.00),
        ("Filamento PLA Cinza", "Filamento", "g", 3000.0, 500.0, 115.00),
        ("Filamento PLA Vermelho Seda", "Filamento", "g", 2200.0, 400.0, 138.00),
        ("Resina/Primer Cinza", "Acabamento", "ml", 420.0, 150.0, 0.24),
        ("Tinta Acrílica Kit Pintura", "Pintura", "ml", 180.0, 150.0, 0.35),  # Atenção (<= 125%)
        ("Verniz Fosco Spray", "Acabamento", "ml", 380.0, 120.0, 0.19),
        ("Embalagem Caixa Kraft + Bolha", "Embalagem", "un", 42.0, 15.0, 4.80),
    ]

    ids_insumos: dict[str, int] = {}
    custos_kg: dict[str, float] = {}
    for nome, categoria, unidade, qtd_ini, minimo, custo in definicao_insumos:
        ids_insumos[nome] = criar_insumo(
            target,
            nome=nome,
            categoria=categoria,
            unidade=unidade,
            quantidade_atual=qtd_ini,
            estoque_minimo=minimo,
            custo_unitario=custo,
            data_mov=data_entrada_inicial,
        )
        custos_kg[nome] = custo

    # Distribui 36 pedidos nos últimos 60 dias (mais recentes nos status em aberto)
    total_pedidos = 36
    for idx in range(total_pedidos):
        dias_atras = int(round(60 - (idx * 60 / (total_pedidos - 1))))
        data_ped = hoje - timedelta(days=dias_atras)
        prazo = data_ped + timedelta(days=rng.randint(5, 12))

        if dias_atras > 20:
            status = "Entregue"
        elif dias_atras > 12:
            status = rng.choice(["Entregue", "Entregue", "Pronto"])
        elif dias_atras > 7:
            status = rng.choice(["Pintura/Acabamento", "Pronto", "Entregue"])
        elif dias_atras > 3:
            status = rng.choice(["Fila de Impressão", "Pintura/Acabamento"])
        else:
            status = rng.choice(["Orçamento", "Orçamento", "Fila de Impressão"])

        assert status in STATUS_PEDIDOS
        produto, insumo_nome, consumo_g, custo_extra, preco_base = rng.choice(CATALOGO_DEMO)
        cliente = rng.choice(CLIENTES_DEMO)
        variacao_preco = rng.choice([-5.0, 0.0, 0.0, 10.0, 15.0])
        preco_venda = round(max(preco_base + variacao_preco, 35.0), 2)
        custo_filamento = (consumo_g / 1000.0) * custos_kg[insumo_nome]
        custo_producao = round(custo_filamento + custo_extra + 5.50, 2)

        criar_pedido(
            target,
            data_pedido=data_ped.isoformat(),
            cliente=cliente,
            produto=produto,
            status=status,
            insumo_principal_id=ids_insumos[insumo_nome],
            consumo_gramas=consumo_g,
            custo_producao=custo_producao,
            preco_venda=preco_venda,
            prazo_entrega=prazo.isoformat(),
            data_mov=f"{data_ped.isoformat()} {rng.randint(10, 19):02d}:15:00",
        )

    # Ajusta baixas de embalagem/perdas para deixar 2 itens abaixo do mínimo (alerta vermelho)
    # e Tinta Acrílica em faixa de atenção (amarelo) logo na primeira abertura do dashboard.
    data_ajuste = f"{(hoje - timedelta(days=2)).isoformat()} 17:30:00"
    registrar_movimentacao_insumo(
        target,
        insumo_id=ids_insumos["Embalagem Caixa Kraft + Bolha"],
        tipo="Saída",
        quantidade=31.0,  # Saldo final: 11 un (mínimo: 15 un -> Crítico)
        observacao="Expedição dos pedidos entregues no período",
        data_mov=data_ajuste,
    )
    pla_preto = next(i for i in listar_insumos(target) if i["nome"] == "Filamento PLA Preto")
    baixa_pla_preto = max(0.0, float(pla_preto["quantidade_atual"]) - 340.0)
    if baixa_pla_preto > 0:
        registrar_movimentacao_insumo(
            target,
            insumo_id=ids_insumos["Filamento PLA Preto"],
            tipo="Saída",
            quantidade=baixa_pla_preto,  # Saldo final: 340g (mínimo: 500g -> Crítico)
            observacao="Protótipos internos e calibração de bico/suportes",
            data_mov=data_ajuste,
        )

    return {"insumos": len(definicao_insumos), "pedidos": total_pedidos, "seeded": True}


def inicializar_banco_e_seed_se_vazio(
    db_path: Path | None = None,
    *,
    auto_seed: bool = True,
) -> tuple[Path, bool]:
    """Cria schema se necessário e popula 2 meses demo apenas quando o banco estiver vazio."""
    with _INIT_LOCK:
        target = init_db(db_path)
        if auto_seed and banco_vazio(target):
            resultado = popular_banco_demo(target, limpar_antes=False)
            return target, bool(resultado["seeded"])
        return target, False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Popula o banco SQLite com 2 meses de dados fictícios (Gestão Paula 3D)."
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Limpa os registros existentes antes de popular novamente.",
    )
    args = parser.parse_args()
    resumo = popular_banco_demo(limpar_antes=args.reset)
    if resumo["seeded"]:
        print(
            f"Carga de demonstração concluída: {resumo['insumos']} insumos e "
            f"{resumo['pedidos']} pedidos (últimos 2 meses)."
        )
    else:
        print("Banco já contém dados. Nada foi alterado (use --reset para recriar).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
