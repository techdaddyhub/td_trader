"""TD TRADER — Independent Universal Risk Guardian Service (15 Mandatory Pre-Trade Gates)
Copyright (c) 2026 TechDaddy. All rights reserved.

Validates EVERY automated order across all exchanges, brokers, and DEXs before routing.
External AI or strategies can NEVER bypass Risk Guardian.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, Field

from td_trader.exchange_engine.normalization.models import NormalizedInstrument, NormalizedOrderRequest


class AccountRiskProfile(BaseModel):
    account_id: str
    equity_usd: float = 10000.0
    free_margin_usd: float = 10000.0
    current_daily_loss_usd: float = 0.0
    current_drawdown_pct: float = 0.0
    open_positions_count: int = 0
    current_exposure_usd: float = 0.0
    is_auto_trading_enabled: bool = True
    is_live_account: bool = False
    is_live_authorized: bool = False

    # Configurable independent account limits
    max_position_size_usd: float = 5000.0
    max_account_exposure_pct: float = 35.0
    max_daily_loss_pct: float = 3.0
    max_drawdown_pct: float = 8.0
    max_open_positions: int = 5
    max_leverage: float = 10.0
    max_volatility_pct: float = 4.0
    stale_price_max_seconds: int = 30
    per_strategy_exposure_limit_usd: Dict[str, float] = Field(default_factory=dict)
    per_exchange_exposure_limit_usd: Dict[str, float] = Field(default_factory=dict)
    restricted_sessions: List[str] = Field(default_factory=list)


class UniversalRiskGuardian:
    """Independent 15-gate pre-trade risk engine with global emergency shutdown."""

    def __init__(self):
        self.global_emergency_shutdown: bool = False
        self.global_shutdown_reason: Optional[str] = None
        self.global_shutdown_at: Optional[str] = None
        self._seen_idempotency_keys: Set[str] = set()
        self._account_profiles: Dict[str, AccountRiskProfile] = {}
        self.recent_decisions: List[Dict[str, Any]] = []

    def set_global_shutdown(self, enabled: bool, reason: str = "Manual emergency shutdown") -> Dict[str, Any]:
        self.global_emergency_shutdown = bool(enabled)
        self.global_shutdown_reason = reason if enabled else None
        self.global_shutdown_at = datetime.now(timezone.utc).isoformat() if enabled else None
        return self.get_status()

    def get_or_create_profile(self, account_id: str, **overrides: Any) -> AccountRiskProfile:
        if account_id not in self._account_profiles:
            self._account_profiles[account_id] = AccountRiskProfile(account_id=account_id, **overrides)
        elif overrides:
            current = self._account_profiles[account_id].model_dump()
            current.update(overrides)
            self._account_profiles[account_id] = AccountRiskProfile(**current)
        return self._account_profiles[account_id]

    def validate_order(
        self,
        order: NormalizedOrderRequest,
        instrument: NormalizedInstrument,
        profile: AccountRiskProfile,
        reference_price: float,
        quote_age_seconds: float = 0.5,
        exchange_healthy: bool = True,
        market_volatility_pct: float = 0.8,
        session_open: bool = True,
        current_strategy_exposure_usd: float = 0.0,
        current_exchange_exposure_usd: float = 0.0,
    ) -> Tuple[bool, List[str], Dict[str, Any]]:
        """Evaluate all 15 independent pre-trade risk gates. Returns (approved, failed_gates, decision_record)."""
        failed: List[str] = []

        # Gate 1: Emergency Global Shutdown
        if self.global_emergency_shutdown:
            failed.append(f"GLOBAL_SHUTDOWN: {self.global_shutdown_reason or 'Emergency halt active'}")

        # Gate 2: Explicit account automation & live capital authorization
        if not profile.is_auto_trading_enabled:
            failed.append("AUTOMATION_DISABLED: Automated trading is paused on this account.")
        if profile.is_live_account and not profile.is_live_authorized:
            failed.append("LIVE_UNAUTHORISED: Live real-capital execution requires explicit user authorization.")

        # Gate 3: Exchange connection health
        if not exchange_healthy:
            failed.append(f"EXCHANGE_UNHEALTHY: Venue '{order.exchange_id}' failed health check.")

        # Gate 4: Stale-price detection
        if quote_age_seconds > profile.stale_price_max_seconds:
            failed.append(
                f"STALE_PRICE: Market quote age ({quote_age_seconds:.1f}s) exceeds limit ({profile.stale_price_max_seconds}s)."
            )

        # Gate 5: Trading session restriction
        if not session_open or instrument.trading_status != "TRADING":
            failed.append(f"SESSION_RESTRICTED: Market {instrument.instrument_id} is not open ({instrument.trading_status}).")

        # Gate 6: Market volatility circuit breaker
        if market_volatility_pct > profile.max_volatility_pct:
            failed.append(
                f"VOLATILITY_SPIKE: Volatility {market_volatility_pct:.2f}% exceeds limit {profile.max_volatility_pct:.2f}%."
            )

        # Gate 7: Duplicate order protection
        if order.idempotency_key in self._seen_idempotency_keys:
            failed.append(f"DUPLICATE_ORDER: Idempotency key '{order.idempotency_key}' was already submitted.")

        # Compute notional & margin
        notional_usd = abs(order.quantity * reference_price * instrument.contract_size)
        leverage = max(1.0, float(order.leverage or 1.0))
        required_margin_usd = notional_usd / leverage

        # Gate 8: Maximum position size
        if notional_usd > profile.max_position_size_usd:
            failed.append(
                f"MAX_POSITION_SIZE: Order notional (${notional_usd:.2f}) exceeds max (${profile.max_position_size_usd:.2f})."
            )

        # Gate 9: Maximum account exposure
        max_exposure_usd = profile.equity_usd * (profile.max_account_exposure_pct / 100.0)
        if (profile.current_exposure_usd + notional_usd) > max_exposure_usd:
            failed.append(
                f"MAX_ACCOUNT_EXPOSURE: Projected exposure (${profile.current_exposure_usd + notional_usd:.2f}) "
                f"exceeds {profile.max_account_exposure_pct}% cap (${max_exposure_usd:.2f})."
            )

        # Gate 10: Maximum daily loss
        max_daily_loss_usd = profile.equity_usd * (profile.max_daily_loss_pct / 100.0)
        if profile.current_daily_loss_usd >= max_daily_loss_usd:
            failed.append(
                f"MAX_DAILY_LOSS: Daily loss (${profile.current_daily_loss_usd:.2f}) reached cap (${max_daily_loss_usd:.2f})."
            )

        # Gate 11: Maximum account drawdown
        if profile.current_drawdown_pct >= profile.max_drawdown_pct:
            failed.append(
                f"MAX_DRAWDOWN: Account drawdown ({profile.current_drawdown_pct:.2f}%) reached cap ({profile.max_drawdown_pct:.2f}%)."
            )

        # Gate 12: Maximum open positions
        if profile.open_positions_count >= profile.max_open_positions:
            failed.append(
                f"MAX_OPEN_POSITIONS: Open positions ({profile.open_positions_count}) reached cap ({profile.max_open_positions})."
            )

        # Gate 13: Maximum leverage & margin availability
        if leverage > profile.max_leverage:
            failed.append(f"MAX_LEVERAGE: Requested leverage ({leverage}x) exceeds cap ({profile.max_leverage}x).")
        if required_margin_usd > profile.free_margin_usd:
            failed.append(
                f"INSUFFICIENT_MARGIN: Required margin (${required_margin_usd:.2f}) exceeds free margin (${profile.free_margin_usd:.2f})."
            )

        # Gate 14: Per-strategy risk limit
        if order.strategy_id and order.strategy_id in profile.per_strategy_exposure_limit_usd:
            strat_cap = profile.per_strategy_exposure_limit_usd[order.strategy_id]
            if (current_strategy_exposure_usd + notional_usd) > strat_cap:
                failed.append(
                    f"PER_STRATEGY_LIMIT: Strategy '{order.strategy_id}' exposure exceeds ${strat_cap:.2f}."
                )

        # Gate 15: Per-exchange risk limit
        if order.exchange_id in profile.per_exchange_exposure_limit_usd:
            exch_cap = profile.per_exchange_exposure_limit_usd[order.exchange_id]
            if (current_exchange_exposure_usd + notional_usd) > exch_cap:
                failed.append(
                    f"PER_EXCHANGE_LIMIT: Venue '{order.exchange_id}' exposure exceeds ${exch_cap:.2f}."
                )

        approved = len(failed) == 0
        if approved:
            self._seen_idempotency_keys.add(order.idempotency_key)

        decision = {
            "account_id": order.account_id,
            "exchange_id": order.exchange_id,
            "instrument_id": order.instrument_id,
            "idempotency_key": order.idempotency_key,
            "approved": approved,
            "notional_usd": round(notional_usd, 2),
            "required_margin_usd": round(required_margin_usd, 2),
            "failed_gates": failed,
            "reason": "ALL_15_GATES_PASSED" if approved else "; ".join(failed),
            "decided_at": datetime.now(timezone.utc).isoformat(),
        }
        self.recent_decisions = ([decision] + self.recent_decisions)[:100]
        return approved, failed, decision

    def get_status(self) -> Dict[str, Any]:
        return {
            "service": "UniversalRiskGuardian",
            "active_gates": 15,
            "global_emergency_shutdown": self.global_emergency_shutdown,
            "global_shutdown_reason": self.global_shutdown_reason,
            "global_shutdown_at": self.global_shutdown_at,
            "protected_accounts": len(self._account_profiles),
            "recent_decisions_count": len(self.recent_decisions),
        }


universal_risk_guardian = UniversalRiskGuardian()
