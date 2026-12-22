-- Paula 3D Gestão — Migração inicial (001_initial)
-- Convenções numéricas e temporais:
--   * Valores monetários: inteiros em centavos (BRL).
--   * Taxas percentuais: inteiros em pontos-base (10000 bps = 100%).
--   * Quantidades de estoque: inteiros em milésimos da unidade cadastrada
--     (1000 = 1 g, 1 ml ou 1 un). Unidade indivisível ('un') exige múltiplos de 1000.
--   * Custos unitários de materiais (materials.reference_unit_cost_cents e
--     stock_movements.unit_cost_cents): centavos por kg para 'g', por litro (L)
--     para 'ml' e por unidade para 'un'.
--   * Datas comerciais: ISO 8601 YYYY-MM-DD (calendário local).
--   * Instantes de auditoria: ISO 8601 em UTC.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    phone TEXT,
    notes TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
    current_stage TEXT NOT NULL CHECK (
        current_stage IN (
            'orcamento',
            'confirmado',
            'modelagem',
            'impressao',
            'pintura_acabamento',
            'embalagem',
            'pronto',
            'entregue',
            'cancelado'
        )
    ),
    ordered_on TEXT NOT NULL CHECK (
        ordered_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    ),
    confirmed_on TEXT CHECK (
        confirmed_on IS NULL
        OR confirmed_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    ),
    due_on TEXT CHECK (
        due_on IS NULL
        OR due_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    ),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (
        (current_stage = 'orcamento' AND confirmed_on IS NULL)
        OR (current_stage = 'cancelado')
        OR (current_stage NOT IN ('orcamento', 'cancelado') AND confirmed_on IS NOT NULL)
    )
);

CREATE TABLE order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    line_total_cents INTEGER NOT NULL CHECK (line_total_cents >= 0),
    quote_snapshot_json TEXT NOT NULL CHECK (length(trim(quote_snapshot_json)) > 0),
    cost_base_cents INTEGER NOT NULL CHECK (cost_base_cents >= 0),
    variable_rate_bps INTEGER NOT NULL CHECK (
        variable_rate_bps >= 0 AND variable_rate_bps < 10000
    ),
    estimated_fee_cents INTEGER NOT NULL CHECK (estimated_fee_cents >= 0)
);

CREATE TABLE stage_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
    from_stage TEXT CHECK (
        from_stage IS NULL
        OR from_stage IN (
            'orcamento',
            'confirmado',
            'modelagem',
            'impressao',
            'pintura_acabamento',
            'embalagem',
            'pronto',
            'entregue',
            'cancelado'
        )
    ),
    to_stage TEXT NOT NULL CHECK (
        to_stage IN (
            'orcamento',
            'confirmado',
            'modelagem',
            'impressao',
            'pintura_acabamento',
            'embalagem',
            'pronto',
            'entregue',
            'cancelado'
        )
    ),
    reason TEXT NOT NULL DEFAULT '',
    changed_at TEXT NOT NULL
);

CREATE TABLE materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    category TEXT NOT NULL DEFAULT 'outros' CHECK (length(trim(category)) > 0),
    unit TEXT NOT NULL CHECK (unit IN ('g', 'ml', 'un')),
    min_qty_milli INTEGER NOT NULL DEFAULT 0 CHECK (
        min_qty_milli >= 0 AND (unit != 'un' OR min_qty_milli % 1000 = 0)
    ),
    reference_unit_cost_cents INTEGER CHECK (
        reference_unit_cost_cents IS NULL OR reference_unit_cost_cents >= 0
    ),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE stock_movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    material_id INTEGER NOT NULL REFERENCES materials(id) ON DELETE RESTRICT,
    order_item_id INTEGER REFERENCES order_items(id) ON DELETE RESTRICT,
    kind TEXT NOT NULL CHECK (kind IN ('entrada', 'consumo', 'perda', 'ajuste')),
    signed_qty_milli INTEGER NOT NULL CHECK (signed_qty_milli != 0),
    unit_cost_cents INTEGER CHECK (unit_cost_cents IS NULL OR unit_cost_cents >= 0),
    reason TEXT NOT NULL DEFAULT '',
    occurred_at TEXT NOT NULL,
    CHECK (
        (kind = 'entrada' AND signed_qty_milli > 0)
        OR (kind IN ('consumo', 'perda') AND signed_qty_milli < 0)
        OR (kind = 'ajuste' AND signed_qty_milli != 0)
    )
);

CREATE TABLE payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
    kind TEXT NOT NULL CHECK (kind IN ('receipt', 'refund')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    method TEXT NOT NULL CHECK (length(trim(method)) > 0),
    occurred_on TEXT NOT NULL CHECK (
        occurred_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    ),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER REFERENCES orders(id) ON DELETE RESTRICT,
    category TEXT NOT NULL CHECK (length(trim(category)) > 0),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    paid_on TEXT NOT NULL CHECK (
        paid_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    ),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE settings (
    key TEXT PRIMARY KEY CHECK (length(trim(key)) > 0),
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Índices obrigatórios
CREATE INDEX idx_orders_customer_id ON orders(customer_id);
CREATE INDEX idx_orders_stage_due_on ON orders(current_stage, due_on);
CREATE INDEX idx_orders_confirmed_on ON orders(confirmed_on);
CREATE INDEX idx_order_items_order_id ON order_items(order_id);
CREATE INDEX idx_stage_events_order_changed ON stage_events(order_id, changed_at);
CREATE INDEX idx_stock_movements_material_occurred ON stock_movements(material_id, occurred_at);
CREATE INDEX idx_payments_order_occurred ON payments(order_id, occurred_on);
CREATE INDEX idx_expenses_paid_on ON expenses(paid_on);
