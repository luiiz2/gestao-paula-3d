"""Script para popular o banco SQLite com dados de janeiro até hoje (12 meses de operação)."""

from __future__ import annotations

import argparse
import calendar
import random
import threading
from datetime import date, timedelta
from pathlib import Path

from src.database import (
    STATUS_PEDIDOS,
    atualizar_status_pedido,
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
    "Patrícia Gomes",
    "Eduardo Nunes",
    "Renata Souza",
    "André Barbosa",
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

# Peso sazonal de pedidos por mês (1=Jan..12=Dez) totalizando 180 pedidos em um ano completo
PESOS_MENSAIS: tuple[int, ...] = (10, 11, 12, 13, 14, 14, 15, 16, 17, 18, 21, 19)


def _gerar_datas_pedidos(hoje: date, total_pedidos: int = 180) -> list[date]:
    """Distribui os pedidos de 01/01 do ano atual até hoje com crescimento sazonal."""
    rng = random.Random(2026)
    inicio_ano = date(hoje.year, 1, 1)
    # Garante pelo menos 60 dias de janela se hoje for início de janeiro
    if (hoje - inicio_ano).days < 60:
        inicio_ano = date(hoje.year - 1, 1, 1)

    datas: list[date] = []
    mes_cur = date(inicio_ano.year, inicio_ano.month, 1)
    meses: list[tuple[int, int, int]] = []
    while mes_cur <= hoje:
        peso = PESOS_MENSAIS[mes_cur.month - 1]
        meses.append((mes_cur.year, mes_cur.month, peso))
        if mes_cur.month == 12:
            mes_cur = date(mes_cur.year + 1, 1, 1)
        else:
            mes_cur = date(mes_cur.year, mes_cur.month + 1, 1)

    soma_pesos = sum(p for _, _, p in meses)
    alocacoes = [max(1, round(total_pedidos * p / soma_pesos)) for _, _, p in meses]
    # Ajusta diferença exata para somar total_pedidos
    diff = total_pedidos - sum(alocacoes)
    idx = len(alocacoes) - 1
    while diff != 0:
        if diff > 0:
            alocacoes[idx % len(alocacoes)] += 1
            diff -= 1
        elif alocacoes[idx % len(alocacoes)] > 1:
            alocacoes[idx % len(alocacoes)] -= 1
            diff += 1
        idx -= 1

    for (ano, mes, _), qtd in zip(meses, alocacoes, strict=True):
        ultimo_dia = calendar.monthrange(ano, mes)[1]
        limite_dia = hoje.day if (ano == hoje.year and mes == hoje.month) else ultimo_dia
        for _ in range(qtd):
            dia = rng.randint(1, max(1, limite_dia))
            datas.append(date(ano, mes, dia))

    datas.sort()
    return datas


def popular_banco_demo(
    db_path: Path | None = None,
    *,
    limpar_antes: bool = False,
) -> dict[str, int | bool]:
    """Popula 8 insumos e 180 pedidos desde janeiro de forma idempotente."""
    target = init_db(db_path)
    if limpar_antes:
        limpar_dados(target)
    elif not banco_vazio(target):
        return {"insumos": 0, "pedidos": 0, "seeded": False}

    rng = random.Random(42)
    hoje = date.today()
    datas_pedidos = _gerar_datas_pedidos(hoje, total_pedidos=180)
    inicio_data = datas_pedidos[0]
    data_entrada_inicial = f"{inicio_data.isoformat()} 09:00:00"

    # Custo de referência: R$/kg para 'g', R$/ml para 'ml', R$/un para 'un'
    definicao_insumos = [
        ("Filamento PLA Preto", "Filamento", "g", 16000.0, 500.0, 108.00),
        ("Filamento PLA Branco", "Filamento", "g", 15000.0, 500.0, 112.00),
        ("Filamento PLA Cinza", "Filamento", "g", 15000.0, 500.0, 115.00),
        ("Filamento PLA Vermelho Seda", "Filamento", "g", 11000.0, 400.0, 138.00),
        ("Resina/Primer Cinza", "Acabamento", "ml", 420.0, 150.0, 0.24),
        ("Tinta Acrílica Kit Pintura", "Pintura", "ml", 180.0, 150.0, 0.35),  # Atenção (<= 125%)
        ("Verniz Fosco Spray", "Acabamento", "ml", 380.0, 120.0, 0.19),
        ("Embalagem Caixa Kraft + Bolha", "Embalagem", "un", 180.0, 15.0, 4.80),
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

    # Distribui 180 pedidos de janeiro até hoje (mais recentes nos status em aberto)
    for data_ped in datas_pedidos:
        dias_atras = (hoje - data_ped).days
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

        status_criacao = "Orçamento" if status == "Orçamento" else "Fila de Impressão"
        pid, _ = criar_pedido(
            target,
            data_pedido=data_ped.isoformat(),
            cliente=cliente,
            produto=produto,
            status=status_criacao,
            insumo_principal_id=ids_insumos[insumo_nome],
            consumo_gramas=consumo_g,
            custo_producao=custo_producao,
            preco_venda=preco_venda,
            prazo_entrega=prazo.isoformat(),
            data_mov=f"{data_ped.isoformat()} {rng.randint(10, 19):02d}:15:00",
        )
        if status != status_criacao:
            atualizar_status_pedido(target, pid, status)

    # Ajusta baixas de expedição/perdas para deixar 2 itens abaixo do mínimo (Crítico)
    # e Tinta Acrílica em Atenção logo na abertura do painel.
    data_ajuste = f"{(hoje - timedelta(days=2)).isoformat()} 17:30:00"
    registrar_movimentacao_insumo(
        target,
        insumo_id=ids_insumos["Embalagem Caixa Kraft + Bolha"],
        tipo="Saída",
        quantidade=169.0,  # Saldo final: 11 un (mínimo: 15 un -> Crítico)
        observacao="Expedição dos pedidos entregues no ano",
        data_mov=data_ajuste,
    )
    insumos_atuais = {i["nome"]: i for i in listar_insumos(target)}
    for nome_fil, saldo_alvo in (
        ("Filamento PLA Preto", 340.0),  # Crítico (mínimo 500 g)
        ("Filamento PLA Branco", 2850.0),
        ("Filamento PLA Cinza", 2420.0),
        ("Filamento PLA Vermelho Seda", 1980.0),
    ):
        baixa = max(0.0, float(insumos_atuais[nome_fil]["quantidade_atual"]) - saldo_alvo)
        if baixa > 0:
            registrar_movimentacao_insumo(
                target,
                insumo_id=ids_insumos[nome_fil],
                tipo="Saída",
                quantidade=baixa,
                observacao="Protótipos internos, calibração e ajustes do ano",
                data_mov=data_ajuste,
            )

    return {"insumos": len(definicao_insumos), "pedidos": len(datas_pedidos), "seeded": True}


def inicializar_banco_e_seed_se_vazio(
    db_path: Path | None = None,
    *,
    auto_seed: bool = True,
) -> tuple[Path, bool]:
    """Cria schema se necessário e popula 12 meses demo apenas quando o banco estiver vazio."""
    with _INIT_LOCK:
        target = init_db(db_path)
        if auto_seed and banco_vazio(target):
            resultado = popular_banco_demo(target, limpar_antes=False)
            return target, bool(resultado["seeded"])
        return target, False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Popula o banco SQLite com dados de janeiro até hoje (Gestão Paula 3D)."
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
            f"{resumo['pedidos']} pedidos (de janeiro até hoje)."
        )
    else:
        print("Banco já contém dados. Nada foi alterado (use --reset para recriar).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
