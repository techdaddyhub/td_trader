-- TD TRADER v3.0.0 — Universal Multi-Exchange PostgreSQL 16 Production Schema (28 Tables)
-- Copyright (c) 2026 TechDaddy. All rights reserved.
-- Uses UUID primary keys, indexed foreign keys, order/position lineage, and retention notes.

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TABLE IF NOT EXISTS exchanges (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(64) UNIQUE NOT NULL,
    name VARCHAR(128) NOT NULL,
    venue_type VARCHAR(48) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    restricted_regions JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS brokers (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(64) UNIQUE NOT NULL,
    name VARCHAR(128) NOT NULL,
    regulator VARCHAR(128),
    supported_bridges JSONB DEFAULT '[]'::jsonb,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS connector_definitions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    venue_code VARCHAR(64) UNIQUE NOT NULL,
    technology VARCHAR(48) NOT NULL,
    adapter_class VARCHAR(255) NOT NULL,
    is_certified BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS connector_versions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    connector_id UUID NOT NULL REFERENCES connector_definitions(id) ON DELETE CASCADE,
    semver VARCHAR(32) NOT NULL,
    certification_report JSONB DEFAULT '{}'::jsonb,
    released_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS connector_capabilities (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    connector_id UUID NOT NULL REFERENCES connector_definitions(id) ON DELETE CASCADE,
    capability_name VARCHAR(64) NOT NULL,
    is_supported BOOLEAN DEFAULT FALSE,
    metadata JSONB DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS idx_connector_capabilities_lookup ON connector_capabilities(connector_id, capability_name);

CREATE TABLE IF NOT EXISTS connected_accounts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id VARCHAR(64) NOT NULL,
    exchange_id UUID REFERENCES exchanges(id),
    broker_id UUID REFERENCES brokers(id),
    venue_code VARCHAR(64) NOT NULL,
    account_label VARCHAR(128) NOT NULL,
    external_account_id VARCHAR(128) NOT NULL,
    environment VARCHAR(24) DEFAULT 'SANDBOX',
    base_currency VARCHAR(16) DEFAULT 'USD',
    is_auto_trading_enabled BOOLEAN DEFAULT FALSE,
    is_live_authorized BOOLEAN DEFAULT FALSE,
    connection_status VARCHAR(32) DEFAULT 'CONNECTED',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_connected_accounts_user_venue ON connected_accounts(user_id, venue_code);

CREATE TABLE IF NOT EXISTS encrypted_credentials (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    account_id UUID UNIQUE NOT NULL REFERENCES connected_accounts(id) ON DELETE CASCADE,
    auth_method VARCHAR(48) NOT NULL,
    ciphertext_payload TEXT NOT NULL,
    permissions JSONB DEFAULT '["read","trade"]'::jsonb,
    has_withdrawal_permission BOOLEAN NOT NULL DEFAULT FALSE CHECK (has_withdrawal_permission = FALSE),
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS instruments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    instrument_id VARCHAR(128) UNIQUE NOT NULL,
    exchange_code VARCHAR(64) NOT NULL,
    broker_code VARCHAR(64),
    trading_symbol VARCHAR(64) NOT NULL,
    base_currency VARCHAR(32) NOT NULL,
    quote_currency VARCHAR(32) NOT NULL,
    asset_class VARCHAR(32) NOT NULL,
    contract_type VARCHAR(32) NOT NULL,
    contract_size DOUBLE PRECISION DEFAULT 1.0,
    tick_size DOUBLE PRECISION DEFAULT 0.01,
    lot_size DOUBLE PRECISION DEFAULT 0.01,
    min_quantity DOUBLE PRECISION DEFAULT 0.01,
    max_quantity DOUBLE PRECISION DEFAULT 1000000.0,
    price_precision INT DEFAULT 2,
    quantity_precision INT DEFAULT 4,
    trading_status VARCHAR(32) DEFAULT 'TRADING',
    raw_exchange_info JSONB DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS idx_instruments_venue_asset ON instruments(exchange_code, asset_class, trading_symbol);

CREATE TABLE IF NOT EXISTS normalized_markets (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    instrument_uuid UUID NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
    fee_structure JSONB DEFAULT '{}'::jsonb,
    margin_requirements JSONB DEFAULT '{}'::jsonb,
    time_zone VARCHAR(64) DEFAULT 'UTC',
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS market_data (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    instrument_id VARCHAR(128) NOT NULL,
    timeframe VARCHAR(16) NOT NULL,
    open_price DOUBLE PRECISION NOT NULL,
    high_price DOUBLE PRECISION NOT NULL,
    low_price DOUBLE PRECISION NOT NULL,
    close_price DOUBLE PRECISION NOT NULL,
    volume DOUBLE PRECISION DEFAULT 0.0,
    candle_timestamp TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_market_data_series ON market_data(instrument_id, timeframe, candle_timestamp DESC);

CREATE TABLE IF NOT EXISTS market_sessions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    exchange_code VARCHAR(64) NOT NULL,
    asset_class VARCHAR(32) NOT NULL,
    trading_hours VARCHAR(128) NOT NULL,
    time_zone VARCHAR(64) DEFAULT 'UTC',
    is_open_now BOOLEAN DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS trading_strategies (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code VARCHAR(96) UNIQUE NOT NULL,
    name VARCHAR(128) NOT NULL,
    supported_asset_classes JSONB DEFAULT '[]'::jsonb,
    parameters JSONB DEFAULT '{}'::jsonb,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS strategy_assignments (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    account_id UUID NOT NULL REFERENCES connected_accounts(id) ON DELETE CASCADE,
    strategy_id UUID NOT NULL REFERENCES trading_strategies(id) ON DELETE CASCADE,
    max_risk_pct DOUBLE PRECISION DEFAULT 1.0,
    is_enabled BOOLEAN DEFAULT TRUE,
    assigned_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ai_signals (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    exchange_code VARCHAR(64) NOT NULL,
    broker_code VARCHAR(64),
    market_category VARCHAR(32) NOT NULL,
    instrument_id VARCHAR(128) NOT NULL,
    strategy_code VARCHAR(96) NOT NULL,
    timeframe VARCHAR(16) NOT NULL,
    action VARCHAR(16) NOT NULL,
    confidence DOUBLE PRECISION NOT NULL,
    volatility_regime VARCHAR(32) DEFAULT 'NORMAL',
    liquidity_score DOUBLE PRECISION DEFAULT 1.0,
    risk_parameters JSONB DEFAULT '{}'::jsonb,
    explanation TEXT NOT NULL,
    generated_at TIMESTAMPTZ DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_signals_lookup ON ai_signals(exchange_code, market_category, generated_at DESC);

CREATE TABLE IF NOT EXISTS signal_evaluations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    signal_id UUID NOT NULL REFERENCES ai_signals(id) ON DELETE CASCADE,
    outcome VARCHAR(32) DEFAULT 'PENDING',
    realized_rr DOUBLE PRECISION DEFAULT 0.0,
    evaluated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS risk_profiles (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    account_id UUID UNIQUE NOT NULL REFERENCES connected_accounts(id) ON DELETE CASCADE,
    max_position_size_usd DOUBLE PRECISION DEFAULT 5000.0,
    max_account_exposure_pct DOUBLE PRECISION DEFAULT 25.0,
    max_daily_loss_pct DOUBLE PRECISION DEFAULT 3.0,
    max_drawdown_pct DOUBLE PRECISION DEFAULT 8.0,
    max_open_positions INT DEFAULT 5,
    max_leverage DOUBLE PRECISION DEFAULT 10.0,
    per_strategy_limit JSONB DEFAULT '{}'::jsonb,
    per_exchange_limit JSONB DEFAULT '{}'::jsonb,
    stale_price_max_seconds INT DEFAULT 30,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS risk_decisions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    account_id VARCHAR(64) NOT NULL,
    exchange_code VARCHAR(64) NOT NULL,
    signal_id VARCHAR(64),
    idempotency_key VARCHAR(96) NOT NULL,
    approved BOOLEAN NOT NULL,
    failed_gates JSONB DEFAULT '[]'::jsonb,
    reason TEXT NOT NULL,
    decided_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS trading_orders (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    idempotency_key VARCHAR(96) UNIQUE NOT NULL,
    venue_order_id VARCHAR(128),
    account_id VARCHAR(64) NOT NULL,
    exchange_code VARCHAR(64) NOT NULL,
    strategy_id VARCHAR(96),
    signal_id VARCHAR(64),
    instrument_id VARCHAR(128) NOT NULL,
    side VARCHAR(16) NOT NULL,
    order_type VARCHAR(24) NOT NULL,
    state VARCHAR(40) NOT NULL,
    requested_quantity DOUBLE PRECISION NOT NULL,
    filled_quantity DOUBLE PRECISION DEFAULT 0.0,
    average_fill_price DOUBLE PRECISION,
    fee_amount DOUBLE PRECISION DEFAULT 0.0,
    fee_currency VARCHAR(16) DEFAULT 'USD',
    slippage_bps DOUBLE PRECISION DEFAULT 0.0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_trading_orders_lineage ON trading_orders(account_id, exchange_code, strategy_id, signal_id);

CREATE TABLE IF NOT EXISTS order_events (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES trading_orders(id) ON DELETE CASCADE,
    event_type VARCHAR(48) NOT NULL,
    payload JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS order_fills (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES trading_orders(id) ON DELETE CASCADE,
    fill_price DOUBLE PRECISION NOT NULL,
    fill_quantity DOUBLE PRECISION NOT NULL,
    fee_amount DOUBLE PRECISION DEFAULT 0.0,
    fee_currency VARCHAR(16) DEFAULT 'USD',
    filled_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS positions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    account_id VARCHAR(64) NOT NULL,
    exchange_code VARCHAR(64) NOT NULL,
    strategy_id VARCHAR(96),
    signal_id VARCHAR(64),
    instrument_id VARCHAR(128) NOT NULL,
    side VARCHAR(16) NOT NULL,
    quantity DOUBLE PRECISION NOT NULL,
    entry_price DOUBLE PRECISION NOT NULL,
    mark_price DOUBLE PRECISION NOT NULL,
    unrealized_pnl DOUBLE PRECISION DEFAULT 0.0,
    currency VARCHAR(16) DEFAULT 'USD',
    status VARCHAR(24) DEFAULT 'OPEN',
    opened_at TIMESTAMPTZ DEFAULT NOW(),
    closed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_positions_lineage ON positions(account_id, exchange_code, status);

CREATE TABLE IF NOT EXISTS account_balances (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    account_id VARCHAR(64) NOT NULL,
    exchange_code VARCHAR(64) NOT NULL,
    currency VARCHAR(16) NOT NULL,
    total DOUBLE PRECISION NOT NULL,
    free DOUBLE PRECISION NOT NULL,
    locked DOUBLE PRECISION DEFAULT 0.0,
    snapshot_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS execution_reports (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    order_id UUID NOT NULL REFERENCES trading_orders(id) ON DELETE CASCADE,
    exchange_code VARCHAR(64) NOT NULL,
    latency_ms DOUBLE PRECISION DEFAULT 0.0,
    slippage_bps DOUBLE PRECISION DEFAULT 0.0,
    reconciliation_attempts INT DEFAULT 0,
    raw_report JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS backtest_results (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    exchange_code VARCHAR(64) NOT NULL,
    asset_class VARCHAR(32) NOT NULL,
    instrument_id VARCHAR(128) NOT NULL,
    strategy_code VARCHAR(96) NOT NULL,
    timeframe VARCHAR(16) NOT NULL,
    net_profit DOUBLE PRECISION NOT NULL,
    max_drawdown_pct DOUBLE PRECISION NOT NULL,
    sharpe_ratio DOUBLE PRECISION NOT NULL,
    win_rate DOUBLE PRECISION NOT NULL,
    profit_factor DOUBLE PRECISION NOT NULL,
    total_trades INT DEFAULT 0,
    funding_and_fees_usd DOUBLE PRECISION DEFAULT 0.0,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS model_providers (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    provider_name VARCHAR(64) UNIQUE NOT NULL,
    model_id VARCHAR(128) NOT NULL,
    is_local BOOLEAN DEFAULT FALSE,
    daily_budget_usd DOUBLE PRECISION DEFAULT 5.0,
    timeout_seconds DOUBLE PRECISION DEFAULT 8.0,
    health_status VARCHAR(32) DEFAULT 'HEALTHY',
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS model_usage (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    provider_name VARCHAR(64) NOT NULL,
    task_type VARCHAR(64) NOT NULL,
    tokens_used INT DEFAULT 0,
    estimated_cost_usd DOUBLE PRECISION DEFAULT 0.0,
    latency_ms DOUBLE PRECISION DEFAULT 0.0,
    fallback_triggered BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS api_health_checks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    service_or_venue VARCHAR(96) NOT NULL,
    status VARCHAR(32) NOT NULL,
    latency_ms DOUBLE PRECISION DEFAULT 0.0,
    details JSONB DEFAULT '{}'::jsonb,
    checked_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    actor VARCHAR(96) DEFAULT 'SYSTEM',
    account_id VARCHAR(64),
    exchange_code VARCHAR(64),
    event_type VARCHAR(64) NOT NULL,
    action VARCHAR(96) NOT NULL,
    details JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_time ON audit_logs(created_at DESC);
