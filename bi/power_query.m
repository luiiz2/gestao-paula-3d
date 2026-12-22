// =============================================================================
// Paula 3D Gestão — Snippets Power Query (M) para Power BI Desktop
// Ajuste o parâmetro PastaDataset para o caminho absoluto dos CSVs exportados
// (ex.: C:\...\sample_data\bi_synthetic ou uma pasta privada fora do Git).
// =============================================================================

// --- Parâmetro compartilhado ---
// PastaDataset = "C:\Caminho\Para\sample_data\bi_synthetic" meta [IsParameterQuery=true]

// --- Consulta: DimData ---
let
    Fonte = Csv.Document(
        File.Contents(PastaDataset & "\DimData.csv"),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    Cabecalhos = Table.PromoteHeaders(Fonte, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(
        Cabecalhos,
        {
            {"date_key", Int64.Type},
            {"date_iso", type date},
            {"year", Int64.Type},
            {"quarter", Int64.Type},
            {"month", Int64.Type},
            {"month_name_pt", type text},
            {"year_month", type text},
            {"day", Int64.Type},
            {"day_of_week", Int64.Type},
            {"day_name_pt", type text},
            {"is_weekend", Int64.Type}
        },
        "en-US"
    )
in
    Tipos

// --- Consulta: DimMaterial ---
let
    Fonte = Csv.Document(
        File.Contents(PastaDataset & "\DimMaterial.csv"),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    Cabecalhos = Table.PromoteHeaders(Fonte, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(
        Cabecalhos,
        {
            {"material_key", Int64.Type},
            {"name", type text},
            {"category", type text},
            {"unit", type text},
            {"min_qty_milli", Int64.Type},
            {"min_qty_unit", type number},
            {"reference_unit_cost_cents", Int64.Type},
            {"reference_unit_cost_brl", Currency.Type},
            {"active", Int64.Type}
        },
        "en-US"
    )
in
    Tipos

// --- Consulta: DimProduto ---
let
    Fonte = Csv.Document(
        File.Contents(PastaDataset & "\DimProduto.csv"),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    Cabecalhos = Table.PromoteHeaders(Fonte, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(
        Cabecalhos,
        {
            {"product_key", Int64.Type},
            {"standardized_description", type text},
            {"item_occurrences", Int64.Type}
        },
        "en-US"
    )
in
    Tipos

// --- Consulta: FatoPedidoItem ---
let
    Fonte = Csv.Document(
        File.Contents(PastaDataset & "\FatoPedidoItem.csv"),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    Cabecalhos = Table.PromoteHeaders(Fonte, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(
        Cabecalhos,
        {
            {"order_item_id", Int64.Type},
            {"order_id", Int64.Type},
            {"customer_key", type text},
            {"product_key", Int64.Type},
            {"ordered_date_key", Int64.Type},
            {"confirmed_date_key", Int64.Type},
            {"due_date_key", Int64.Type},
            {"current_stage", type text},
            {"stage_label_pt", type text},
            {"is_quote", Int64.Type},
            {"is_confirmed_effective", Int64.Type},
            {"was_confirmed", Int64.Type},
            {"is_cancelled", Int64.Type},
            {"is_delivered", Int64.Type},
            {"is_first_item_of_order", Int64.Type},
            {"quantity", Int64.Type},
            {"line_total_cents", Int64.Type},
            {"line_total_brl", Currency.Type},
            {"cost_base_cents", Int64.Type},
            {"cost_base_brl", Currency.Type},
            {"variable_rate_bps", Int64.Type},
            {"estimated_fee_cents", Int64.Type},
            {"estimated_fee_brl", Currency.Type},
            {"estimated_contribution_cents", Int64.Type},
            {"estimated_contribution_brl", Currency.Type}
        },
        "en-US"
    )
in
    Tipos

// --- Consulta: FatoPagamento ---
let
    Fonte = Csv.Document(
        File.Contents(PastaDataset & "\FatoPagamento.csv"),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    Cabecalhos = Table.PromoteHeaders(Fonte, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(
        Cabecalhos,
        {
            {"payment_id", Int64.Type},
            {"order_id", Int64.Type},
            {"customer_key", type text},
            {"occurred_date_key", Int64.Type},
            {"order_stage", type text},
            {"kind", type text},
            {"kind_label_pt", type text},
            {"method", type text},
            {"amount_cents", Int64.Type},
            {"signed_amount_cents", Int64.Type},
            {"signed_amount_brl", Currency.Type}
        },
        "en-US"
    )
in
    Tipos

// --- Consulta: FatoDespesa ---
let
    Fonte = Csv.Document(
        File.Contents(PastaDataset & "\FatoDespesa.csv"),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    Cabecalhos = Table.PromoteHeaders(Fonte, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(
        Cabecalhos,
        {
            {"expense_id", Int64.Type},
            {"order_id", Int64.Type},
            {"paid_date_key", Int64.Type},
            {"category", type text},
            {"description", type text},
            {"amount_cents", Int64.Type},
            {"amount_brl", Currency.Type}
        },
        "en-US"
    )
in
    Tipos

// --- Consulta: FatoEstoque ---
let
    Fonte = Csv.Document(
        File.Contents(PastaDataset & "\FatoEstoque.csv"),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    Cabecalhos = Table.PromoteHeaders(Fonte, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(
        Cabecalhos,
        {
            {"movement_id", Int64.Type},
            {"material_key", Int64.Type},
            {"order_item_id", Int64.Type},
            {"occurred_date_key", Int64.Type},
            {"kind", type text},
            {"signed_qty_milli", Int64.Type},
            {"signed_qty_unit", type number},
            {"unit_cost_cents", Int64.Type},
            {"unit_cost_brl", Currency.Type}
        },
        "en-US"
    )
in
    Tipos
