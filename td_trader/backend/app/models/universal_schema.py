"""TD TRADER — Expanded 28-Table Universal Multi-Exchange Database Schema (SQLAlchemy ORM)
Copyright (c) 2026 TechDaddy. All rights reserved.

Implements UUID primary keys, indexed foreign keys, full order/position lineage
(account -> exchange -> strategy -> signal), and audit/health/AI usage tracking.
"""

from __future__ import annotations

from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import declarative_base

from td_trader.backend.app.models.entities import engine

UniversalBase = declarative_base()


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# 1. exchanges
class ExchangeRecord(UniversalBase):
    __tablename__ = "exchanges"
    id = Column(String(36), primary_key=True, default=_uuid)
    code = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    venue_type = Column(String(48), nullable=False)
    is_active = Column(Boolean, default=True)
    restricted_regions_json = Column(Text, default="[]")
    created_at = Column(DateTime, default=_utcnow)


# 2. brokers
class BrokerRecord(UniversalBase):
    __tablename__ = "brokers"
    id = Column(String(36), primary_key=True, default=_uuid)
    code = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    regulator = Column(String(128), nullable=True)
    supported_bridges_json = Column(Text, default="[]")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=_utcnow)


# 3. connector_definitions
class ConnectorDefinition(UniversalBase):
    __tablename__ = "connector_definitions"
    id = Column(String(36), primary_key=True, default=_uuid)
    venue_code = Column(String(64), unique=True, nullable=False, index=True)
    technology = Column(String(48), nullable=False)
    adapter_class = Column(String(255), nullable=False)
    is_certified = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_utcnow)


# 4. connector_versions
class ConnectorVersion(UniversalBase):
    __tablename__ = "connector_versions"
    id = Column(String(36), primary_key=True, default=_uuid)
    connector_id = Column(String(36), ForeignKey("connector_definitions.id"), nullable=False, index=True)
    semver = Column(String(32), nullable=False)
    certification_report_json = Column(Text, default="{}")
    released_at = Column(DateTime, default=_utcnow)


# 5. connector_capabilities
class ConnectorCapability(UniversalBase):
    __tablename__ = "connector_capabilities"
    id = Column(String(36), primary_key=True, default=_uuid)
    connector_id = Column(String(36), ForeignKey("connector_definitions.id"), nullable=False, index=True)
    capability_name = Column(String(64), nullable=False, index=True)
    is_supported = Column(Boolean, default=False)
    metadata_json = Column(Text, default="{}")


# 6. connected_accounts
class ConnectedAccount(UniversalBase):
    __tablename__ = "connected_accounts"
    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(64), nullable=False, index=True)
    exchange_id = Column(String(36), ForeignKey("exchanges.id"), nullable=True, index=True)
    broker_id = Column(String(36), ForeignKey("brokers.id"), nullable=True, index=True)
    venue_code = Column(String(64), nullable=False, index=True)
    account_label = Column(String(128), nullable=False)
    external_account_id = Column(String(128), nullable=False)
    environment = Column(String(24), default="SANDBOX")  # SANDBOX, PAPER, LIVE
    base_currency = Column(String(16), default="USD")
    is_auto_trading_enabled = Column(Boolean, default=False)
    is_live_authorized = Column(Boolean, default=False)
    connection_status = Column(String(32), default="CONNECTED")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


# 7. encrypted_credentials
class EncryptedCredential(UniversalBase):
    __tablename__ = "encrypted_credentials"
    id = Column(String(36), primary_key=True, default=_uuid)
    account_id = Column(String(36), ForeignKey("connected_accounts.id"), nullable=False, unique=True, index=True)
    auth_method = Column(String(48), nullable=False)
    ciphertext_payload = Column(Text, nullable=False)
    permissions_json = Column(Text, default='["read","trade"]')
    has_withdrawal_permission = Column(Boolean, default=False)  # Always False
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_utcnow)


# 8. instruments
class UniversalInstrumentRecord(UniversalBase):
    __tablename__ = "instruments"
    id = Column(String(36), primary_key=True, default=_uuid)
    instrument_id = Column(String(128), unique=True, nullable=False, index=True)
    exchange_code = Column(String(64), nullable=False, index=True)
    broker_code = Column(String(64), nullable=True)
    trading_symbol = Column(String(64), nullable=False, index=True)
    base_currency = Column(String(32), nullable=False)
    quote_currency = Column(String(32), nullable=False)
    asset_class = Column(String(32), nullable=False, index=True)
    contract_type = Column(String(32), nullable=False)
    contract_size = Column(Float, default=1.0)
    tick_size = Column(Float, default=0.01)
    lot_size = Column(Float, default=0.01)
    min_quantity = Column(Float, default=0.01)
    max_quantity = Column(Float, default=1000000.0)
    price_precision = Column(Integer, default=2)
    quantity_precision = Column(Integer, default=4)
    trading_status = Column(String(32), default="TRADING")
    raw_exchange_info_json = Column(Text, default="{}")


# 9. normalized_markets
class NormalizedMarketRecord(UniversalBase):
    __tablename__ = "normalized_markets"
    id = Column(String(36), primary_key=True, default=_uuid)
    instrument_uuid = Column(String(36), ForeignKey("instruments.id"), nullable=False, index=True)
    fee_structure_json = Column(Text, default="{}")
    margin_requirements_json = Column(Text, default="{}")
    time_zone = Column(String(64), default="UTC")
    updated_at = Column(DateTime, default=_utcnow)


# 10. market_data
class MarketDataRecord(UniversalBase):
    __tablename__ = "market_data"
    id = Column(String(36), primary_key=True, default=_uuid)
    instrument_id = Column(String(128), nullable=False, index=True)
    timeframe = Column(String(16), nullable=False, index=True)
    open_price = Column(Float, nullable=False)
    high_price = Column(Float, nullable=False)
    low_price = Column(Float, nullable=False)
    close_price = Column(Float, nullable=False)
    volume = Column(Float, default=0.0)
    candle_timestamp = Column(DateTime, nullable=False, index=True)


# 11. market_sessions
class MarketSessionRecord(UniversalBase):
    __tablename__ = "market_sessions"
    id = Column(String(36), primary_key=True, default=_uuid)
    exchange_code = Column(String(64), nullable=False, index=True)
    asset_class = Column(String(32), nullable=False)
    trading_hours = Column(String(128), nullable=False)
    time_zone = Column(String(64), default="UTC")
    is_open_now = Column(Boolean, default=True)


# 12. trading_strategies
class TradingStrategyRecord(UniversalBase):
    __tablename__ = "trading_strategies"
    id = Column(String(36), primary_key=True, default=_uuid)
    code = Column(String(96), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    supported_asset_classes_json = Column(Text, default="[]")
    parameters_json = Column(Text, default="{}")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=_utcnow)


# 13. strategy_assignments
class StrategyAssignmentRecord(UniversalBase):
    __tablename__ = "strategy_assignments"
    id = Column(String(36), primary_key=True, default=_uuid)
    account_id = Column(String(36), ForeignKey("connected_accounts.id"), nullable=False, index=True)
    strategy_id = Column(String(36), ForeignKey("trading_strategies.id"), nullable=False, index=True)
    max_risk_pct = Column(Float, default=1.0)
    is_enabled = Column(Boolean, default=True)
    assigned_at = Column(DateTime, default=_utcnow)


# 14. ai_signals
class AISignalRecord(UniversalBase):
    __tablename__ = "ai_signals"
    id = Column(String(36), primary_key=True, default=_uuid)
    exchange_code = Column(String(64), nullable=False, index=True)
    broker_code = Column(String(64), nullable=True)
    market_category = Column(String(32), nullable=False, index=True)
    instrument_id = Column(String(128), nullable=False, index=True)
    strategy_code = Column(String(96), nullable=False, index=True)
    timeframe = Column(String(16), nullable=False)
    action = Column(String(16), nullable=False)  # BUY, SELL, NO_TRADE
    confidence = Column(Float, nullable=False)
    volatility_regime = Column(String(32), default="NORMAL")
    liquidity_score = Column(Float, default=1.0)
    risk_parameters_json = Column(Text, default="{}")
    explanation = Column(Text, nullable=False)
    generated_at = Column(DateTime, default=_utcnow, index=True)
    expires_at = Column(DateTime, nullable=False)


# 15. signal_evaluations
class SignalEvaluationRecord(UniversalBase):
    __tablename__ = "signal_evaluations"
    id = Column(String(36), primary_key=True, default=_uuid)
    signal_id = Column(String(36), ForeignKey("ai_signals.id"), nullable=False, index=True)
    outcome = Column(String(32), default="PENDING")  # HIT_TP, HIT_SL, EXPIRED, SKIPPED
    realized_rr = Column(Float, default=0.0)
    evaluated_at = Column(DateTime, default=_utcnow)


# 16. risk_profiles
class RiskProfileRecord(UniversalBase):
    __tablename__ = "risk_profiles"
    id = Column(String(36), primary_key=True, default=_uuid)
    account_id = Column(String(36), ForeignKey("connected_accounts.id"), nullable=False, unique=True, index=True)
    max_position_size_usd = Column(Float, default=5000.0)
    max_account_exposure_pct = Column(Float, default=25.0)
    max_daily_loss_pct = Column(Float, default=3.0)
    max_drawdown_pct = Column(Float, default=8.0)
    max_open_positions = Column(Integer, default=5)
    max_leverage = Column(Float, default=10.0)
    per_strategy_limit_json = Column(Text, default="{}")
    per_exchange_limit_json = Column(Text, default="{}")
    stale_price_max_seconds = Column(Integer, default=30)
    updated_at = Column(DateTime, default=_utcnow)


# 17. risk_decisions
class RiskDecisionRecord(UniversalBase):
    __tablename__ = "risk_decisions"
    id = Column(String(36), primary_key=True, default=_uuid)
    account_id = Column(String(64), nullable=False, index=True)
    exchange_code = Column(String(64), nullable=False, index=True)
    signal_id = Column(String(64), nullable=True, index=True)
    idempotency_key = Column(String(96), nullable=False, index=True)
    approved = Column(Boolean, nullable=False)
    failed_gates_json = Column(Text, default="[]")
    reason = Column(Text, nullable=False)
    decided_at = Column(DateTime, default=_utcnow, index=True)


# 18. trading_orders
class TradingOrderRecord(UniversalBase):
    __tablename__ = "trading_orders"
    id = Column(String(36), primary_key=True, default=_uuid)
    idempotency_key = Column(String(96), unique=True, nullable=False, index=True)
    venue_order_id = Column(String(128), nullable=True, index=True)
    account_id = Column(String(64), nullable=False, index=True)
    exchange_code = Column(String(64), nullable=False, index=True)
    strategy_id = Column(String(96), nullable=True, index=True)
    signal_id = Column(String(64), nullable=True, index=True)
    instrument_id = Column(String(128), nullable=False, index=True)
    side = Column(String(16), nullable=False)
    order_type = Column(String(24), nullable=False)
    state = Column(String(40), nullable=False, index=True)
    requested_quantity = Column(Float, nullable=False)
    filled_quantity = Column(Float, default=0.0)
    average_fill_price = Column(Float, nullable=True)
    fee_amount = Column(Float, default=0.0)
    fee_currency = Column(String(16), default="USD")
    slippage_bps = Column(Float, default=0.0)
    created_at = Column(DateTime, default=_utcnow, index=True)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


# 19. order_events
class OrderEventRecord(UniversalBase):
    __tablename__ = "order_events"
    id = Column(String(36), primary_key=True, default=_uuid)
    order_id = Column(String(36), ForeignKey("trading_orders.id"), nullable=False, index=True)
    event_type = Column(String(48), nullable=False)
    payload_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=_utcnow)


# 20. order_fills
class OrderFillRecord(UniversalBase):
    __tablename__ = "order_fills"
    id = Column(String(36), primary_key=True, default=_uuid)
    order_id = Column(String(36), ForeignKey("trading_orders.id"), nullable=False, index=True)
    fill_price = Column(Float, nullable=False)
    fill_quantity = Column(Float, nullable=False)
    fee_amount = Column(Float, default=0.0)
    fee_currency = Column(String(16), default="USD")
    filled_at = Column(DateTime, default=_utcnow)


# 21. positions (mapped to universal_positions in shared SQLite; canonical `positions` in PostgreSQL DDL)
class UniversalPositionRecord(UniversalBase):
    __tablename__ = "universal_positions"
    id = Column(String(36), primary_key=True, default=_uuid)
    account_id = Column(String(64), nullable=False, index=True)
    exchange_code = Column(String(64), nullable=False, index=True)
    strategy_id = Column(String(96), nullable=True, index=True)
    signal_id = Column(String(64), nullable=True, index=True)
    instrument_id = Column(String(128), nullable=False, index=True)
    side = Column(String(16), nullable=False)
    quantity = Column(Float, nullable=False)
    entry_price = Column(Float, nullable=False)
    mark_price = Column(Float, nullable=False)
    unrealized_pnl = Column(Float, default=0.0)
    currency = Column(String(16), default="USD")
    status = Column(String(24), default="OPEN", index=True)
    opened_at = Column(DateTime, default=_utcnow)
    closed_at = Column(DateTime, nullable=True)


# 22. account_balances
class AccountBalanceRecord(UniversalBase):
    __tablename__ = "account_balances"
    id = Column(String(36), primary_key=True, default=_uuid)
    account_id = Column(String(64), nullable=False, index=True)
    exchange_code = Column(String(64), nullable=False, index=True)
    currency = Column(String(16), nullable=False)
    total = Column(Float, nullable=False)
    free = Column(Float, nullable=False)
    locked = Column(Float, default=0.0)
    snapshot_at = Column(DateTime, default=_utcnow, index=True)


# 23. execution_reports
class ExecutionReportRecord(UniversalBase):
    __tablename__ = "execution_reports"
    id = Column(String(36), primary_key=True, default=_uuid)
    order_id = Column(String(36), ForeignKey("trading_orders.id"), nullable=False, index=True)
    exchange_code = Column(String(64), nullable=False)
    latency_ms = Column(Float, default=0.0)
    slippage_bps = Column(Float, default=0.0)
    reconciliation_attempts = Column(Integer, default=0)
    raw_report_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=_utcnow)


# 24. backtest_results
class BacktestResultRecord(UniversalBase):
    __tablename__ = "backtest_results"
    id = Column(String(36), primary_key=True, default=_uuid)
    exchange_code = Column(String(64), nullable=False, index=True)
    asset_class = Column(String(32), nullable=False)
    instrument_id = Column(String(128), nullable=False)
    strategy_code = Column(String(96), nullable=False)
    timeframe = Column(String(16), nullable=False)
    net_profit = Column(Float, nullable=False)
    max_drawdown_pct = Column(Float, nullable=False)
    sharpe_ratio = Column(Float, nullable=False)
    win_rate = Column(Float, nullable=False)
    profit_factor = Column(Float, nullable=False)
    total_trades = Column(Integer, default=0)
    funding_and_fees_usd = Column(Float, default=0.0)
    created_at = Column(DateTime, default=_utcnow)


# 25. model_providers
class ModelProviderRecord(UniversalBase):
    __tablename__ = "model_providers"
    id = Column(String(36), primary_key=True, default=_uuid)
    provider_name = Column(String(64), unique=True, nullable=False)
    model_id = Column(String(128), nullable=False)
    is_local = Column(Boolean, default=False)
    daily_budget_usd = Column(Float, default=5.0)
    timeout_seconds = Column(Float, default=8.0)
    health_status = Column(String(32), default="HEALTHY")
    updated_at = Column(DateTime, default=_utcnow)


# 26. model_usage
class ModelUsageRecord(UniversalBase):
    __tablename__ = "model_usage"
    id = Column(String(36), primary_key=True, default=_uuid)
    provider_name = Column(String(64), nullable=False, index=True)
    task_type = Column(String(64), nullable=False)
    tokens_used = Column(Integer, default=0)
    estimated_cost_usd = Column(Float, default=0.0)
    latency_ms = Column(Float, default=0.0)
    fallback_triggered = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_utcnow, index=True)


# 27. api_health_checks
class APIHealthCheckRecord(UniversalBase):
    __tablename__ = "api_health_checks"
    id = Column(String(36), primary_key=True, default=_uuid)
    service_or_venue = Column(String(96), nullable=False, index=True)
    status = Column(String(32), nullable=False)
    latency_ms = Column(Float, default=0.0)
    details_json = Column(Text, default="{}")
    checked_at = Column(DateTime, default=_utcnow, index=True)


# 28. audit_logs (mapped to universal_audit_logs in shared SQLite; canonical `audit_logs` in PostgreSQL DDL)
class UniversalAuditLogRecord(UniversalBase):
    __tablename__ = "universal_audit_logs"
    id = Column(String(36), primary_key=True, default=_uuid)
    actor = Column(String(96), default="SYSTEM")
    account_id = Column(String(64), nullable=True, index=True)
    exchange_code = Column(String(64), nullable=True, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    action = Column(String(96), nullable=False)
    details_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=_utcnow, index=True)


Index("idx_universal_orders_lineage", TradingOrderRecord.account_id, TradingOrderRecord.exchange_code, TradingOrderRecord.strategy_id)
Index("idx_universal_positions_lineage", UniversalPositionRecord.account_id, UniversalPositionRecord.exchange_code, UniversalPositionRecord.status)


UNIVERSAL_TABLE_COUNT = len(UniversalBase.metadata.tables)


def init_universal_db() -> None:
    """Create all 28 universal multi-exchange tables with indexes and foreign keys."""
    UniversalBase.metadata.create_all(bind=engine)
