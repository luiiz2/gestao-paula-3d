# Roteiro e Registro do Piloto Operacional (M4 / Etapa E)

Este documento apoia a validação presencial com o operador da **Paula Personalizados 3D**,
conforme exigido por [TECH_SPEC.md](TECH_SPEC.md) (Seções 8 e 10) e [RFC-001.md](RFC-001.md)
(Seções 8 e 9). Preencha somente em cópia local privada se contiver dados comerciais reais —
**nunca** publique nomes ou telefones reais no GitHub.

## 1. Preparação inicial (antes do primeiro pedido real)

- [ ] Confirmar que o banco operacional está fora de pastas sincronizadas em nuvem
      (`%LOCALAPPDATA%\Paula3DGestao\data\paula3d.db` ou diretório definido em `PAULA3D_DATA_DIR`).
- [ ] Definir o destino externo protegido para cópias de backup consistentes finalizadas
      (ex.: HD externo ou pasta protegida fora do diretório ativo).
- [ ] Preencher os parâmetros reais na aba **Configurações/backup → Parâmetros e listas**:
  - Potência média da impressora Bambu Lab A1 (W)
  - Tarifa de energia (R\$/kWh)
  - Taxa horária de mão de obra (R\$/h)
  - Taxa horária de desgaste da máquina (R\$/h)
  - Margem alvo padrão (%) e taxa variável padrão (%)
  - Lista de métodos de pagamento e categorias de despesa utilizadas
- [ ] Cadastrar os insumos iniciais (filamentos em `g`, tintas em `ml`, embalagens em `un`) com
      estoque mínimo e custo de referência opcional.

## 2. Roteiro de 1 encomenda real de ponta a ponta

- [ ] Cadastrar ou localizar o cliente na página **Clientes**.
- [ ] Criar o orçamento na página **Pedidos → Novo / editar orçamento**, conferindo ao vivo custo
      base, preço sugerido, preço acordado do lote, unitário derivado e margem estimada.
- [ ] Salvar e confirmar o pedido (registrando `confirmed_on` e eventual sinal).
- [ ] Atualizar etapas em **Produção** (testando justificativa quando pular ou reabrir etapa).
- [ ] Registrar consumo efetivo (e eventuais perdas) em **Materiais** vinculados ao item do pedido.
- [ ] Registrar pagamento final em **Financeiro** e marcar o pedido como **Entregue**.
- [ ] Gerar o relatório `.xlsx` em **Relatórios** e conferir totais contra o painel e o banco.
- [ ] Criar um backup consistente em **Configurações/backup** e clicar em
      **Testar restauração em cópia isolada**.
- [ ] Copiar o arquivo de backup validado para o destino externo protegido definido no item 1.
- [ ] Fechar e reabrir a aplicação e confirmar que pedido, histórico e saldos seguem intactos.

## 3. Medição dos tempos de lançamento e retrabalho (TECH_SPEC Seção 8)

Preencher nos primeiros pedidos reais do piloto:

| Pedido (ID) | Tempo p/ registrar sinal | Tempo p/ atualizar etapa | Tempo p/ lançar consumo | Dificuldade ou retrabalho observado | Ajuste sugerido |
|---|---|---|---|---|---|
| 1 | ___ s | ___ s | ___ s | | |
| 2 | ___ s | ___ s | ___ s | | |
| 3 | ___ s | ___ s | ___ s | | |

## 4. Critério de encerramento do piloto

- [ ] Pelo menos 1 encomenda completa concluída sem planilha paralela.
- [ ] Tempos acima registrados e eventuais ajustes de ergonomia priorizados.
- [ ] Teste de restauração em cópia isolada concluído com `PRAGMA integrity_check = ok` e
      `0` violações de chave estrangeira.
- [ ] Nenhum arquivo real (`.db`, `.xlsx`, backup ou log) presente no repositório Git.
