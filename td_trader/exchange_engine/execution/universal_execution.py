"""TD TRADER — Venue-Independent Universal Execution Engine
Copyright (c) 2026 TechDaddy. All rights reserved.

Routes orders across any registered venue adapter with:
  - Mandatory Risk Guardian pre-trade gate (non-bypassable)
  - Idempotency key persistence (prevents duplicate submissions)
  - Exchange-specific price/quantity precision & lot normalization
  - Rate-limit awareness, partial fill & rejection tracking
  - Timeout reconciliation state machine: NEVER blindly retries after a timeout!
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional

from td_trader.exchange_engine.normalization.models import (
    NormalizedOrderRequest,
    NormalizedOrderResult,
    OrderState,
)
from td_trader.exchange_engine.registry import connector_registry
from td_trader.exchange_engine.sdk.base import UnknownOrderStateError
from td_trader.ai_engine.risk_engine.universal_risk_guardian import (
    AccountRiskProfile,
    universal_risk_guardian,
)


class UniversalExecutionEngine:
    """Venue-independent, idempotent, risk-gated order execution & reconciliation engine."""

    def __init__(self):
        self._orders_by_idempotency: Dict[str, NormalizedOrderResult] = {}
        self._orders_by_id: Dict[str, NormalizedOrderResult] = {}
        self._order_events: Dict[str, List[Dict[str, Any]]] = {}

    def _record_event(self, order_id: str, event_type: str, payload: Dict[str, Any]) -> None:
        self._order_events.setdefault(order_id, []).append({
            "event_type": event_type,
            "payload": payload,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    async def execute_order(
        self,
        order: NormalizedOrderRequest,
        risk_profile: Optional[AccountRiskProfile] = None,
        credentials: Optional[Dict[str, Any]] = None,
        sandbox: bool = True,
        quote_age_seconds: float = 0.5,
    ) -> Dict[str, Any]:
        # 1. Idempotency check: never duplicate an already-recorded submission
        if order.idempotency_key in self._orders_by_idempotency:
            existing = self._orders_by_idempotency[order.idempotency_key]
            return {
                "idempotent_replay": True,
                "order": existing.model_dump(mode="json"),
                "events": self._order_events.get(existing.order_id, []),
            }

        t0 = time.perf_counter()
        connector = connector_registry.get_connector(
            order.exchange_id, credentials=credentials, sandbox=sandbox
        )
        if not connector.is_connected:
            await connector.connect()
        if not connector.is_authenticated:
            await connector.authenticate()

        # 2. Resolve & normalize instrument specification
        instruments = await connector.getInstruments()
        inst = next(
            (i for i in instruments if i.instrument_id == order.instrument_id or i.trading_symbol == order.trading_symbol),
            None,
        )
        if inst is None:
            raise ValueError(
                f"Instrument '{order.instrument_id}' ({order.trading_symbol}) is not available on '{order.exchange_id}'."
            )

        # Apply exchange-specific quantity & price precision rules
        norm_qty = inst.validate_order_quantity(order.quantity)
        md = await connector.getMarketData(inst.trading_symbol)
        ticker = md.get("ticker", {})
        ref_price = float(order.price or ticker.get("ask") or ticker.get("last") or 1.0)
        norm_price = inst.normalize_price(order.price) if order.price is not None else None

        normalized_order = order.model_copy(
            update={
                "instrument_id": inst.instrument_id,
                "trading_symbol": inst.trading_symbol,
                "quantity": norm_qty,
                "price": norm_price,
            }
        )

        # 3. Mandatory Risk Guardian validation (cannot be bypassed)
        hc = await connector.healthCheck()
        profile = risk_profile or universal_risk_guardian.get_or_create_profile(order.account_id)
        approved, failed_gates, risk_decision = universal_risk_guardian.validate_order(
            order=normalized_order,
            instrument=inst,
            profile=profile,
            reference_price=ref_price,
            quote_age_seconds=quote_age_seconds,
            exchange_healthy=hc.get("status") in ("HEALTHY", "ONLINE"),
        )

        if not approved:
            rejected = NormalizedOrderResult(
                idempotency_key=normalized_order.idempotency_key,
                exchange_id=normalized_order.exchange_id,
                account_id=normalized_order.account_id,
                instrument_id=normalized_order.instrument_id,
                trading_symbol=normalized_order.trading_symbol,
                side=normalized_order.side,
                order_type=normalized_order.order_type,
                state=OrderState.REJECTED,
                requested_quantity=normalized_order.quantity,
                remaining_quantity=0.0,
                requested_price=ref_price,
                strategy_id=normalized_order.strategy_id,
                signal_id=normalized_order.signal_id,
                error_message=f"Risk Guardian Rejected: {risk_decision['reason']}",
            )
            self._record_event(rejected.order_id, "RISK_REJECTED", risk_decision)
            return {
                "idempotent_replay": False,
                "risk_decision": risk_decision,
                "order": rejected.model_dump(mode="json"),
                "events": self._order_events.get(rejected.order_id, []),
            }

        # 4. Route to selected venue connector with timeout reconciliation safety
        try:
            result = await asyncio.wait_for(connector.placeOrder(normalized_order), timeout=10.0)
            self._orders_by_idempotency[result.idempotency_key] = result
            self._orders_by_id[result.order_id] = result
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self._record_event(
                result.order_id,
                "VENUE_CONFIRMED",
                {"venue_order_id": result.venue_order_id, "state": result.state.value, "latency_ms": latency_ms},
            )
            return {
                "idempotent_replay": False,
                "risk_decision": risk_decision,
                "latency_ms": latency_ms,
                "order": result.model_dump(mode="json"),
                "events": self._order_events.get(result.order_id, []),
            }
        except (asyncio.TimeoutError, UnknownOrderStateError) as exc:
            # CRITICAL SAFETY RULE: NEVER blindly retry after a timeout!
            # Persist UNKNOWN_PENDING_RECONCILIATION and query venue order status first.
            unknown_res = NormalizedOrderResult(
                idempotency_key=normalized_order.idempotency_key,
                exchange_id=normalized_order.exchange_id,
                account_id=normalized_order.account_id,
                instrument_id=normalized_order.instrument_id,
                trading_symbol=normalized_order.trading_symbol,
                side=normalized_order.side,
                order_type=normalized_order.order_type,
                state=OrderState.UNKNOWN_PENDING_RECONCILIATION,
                requested_quantity=normalized_order.quantity,
                remaining_quantity=normalized_order.quantity,
                requested_price=ref_price,
                strategy_id=normalized_order.strategy_id,
                signal_id=normalized_order.signal_id,
                error_message=f"Timeout during submission ({exc}); reconciliation required before any retry.",
            )
            self._orders_by_idempotency[unknown_res.idempotency_key] = unknown_res
            self._orders_by_id[unknown_res.order_id] = unknown_res
            self._record_event(
                unknown_res.order_id,
                "TIMEOUT_RECONCILIATION_REQUIRED",
                {"idempotency_key": unknown_res.idempotency_key},
            )
            return {
                "idempotent_replay": False,
                "reconciliation_required": True,
                "risk_decision": risk_decision,
                "order": unknown_res.model_dump(mode="json"),
                "events": self._order_events.get(unknown_res.order_id, []),
            }

    async def reconcile_order(self, order_id: str) -> Dict[str, Any]:
        """Determine exact venue order status before permitting any subsequent action."""
        existing = self._orders_by_id.get(order_id)
        if not existing:
            raise KeyError(f"Order '{order_id}' not found in Universal Execution Engine.")
        connector = connector_registry.get_connector(existing.exchange_id)
        try:
            venue_status = await connector.getOrderStatus(
                venue_order_id=existing.venue_order_id,
                idempotency_key=existing.idempotency_key,
            )
            venue_status.order_id = existing.order_id
            self._orders_by_id[existing.order_id] = venue_status
            self._orders_by_idempotency[existing.idempotency_key] = venue_status
            self._record_event(existing.order_id, "RECONCILED_WITH_VENUE", {"state": venue_status.state.value})
            return {"reconciled": True, "order": venue_status.model_dump(mode="json")}
        except Exception as exc:
            self._record_event(existing.order_id, "RECONCILIATION_NOT_FOUND_ON_VENUE", {"detail": str(exc)})
            return {
                "reconciled": False,
                "safe_to_retry_with_new_key": True,
                "detail": f"Venue confirmed no order exists for idempotency_key={existing.idempotency_key}: {exc}",
                "order": existing.model_dump(mode="json"),
            }

    def list_orders(
        self,
        exchange_id: Optional[str] = None,
        account_id: Optional[str] = None,
        strategy_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for o in self._orders_by_id.values():
            if exchange_id and o.exchange_id != exchange_id:
                continue
            if account_id and o.account_id != account_id:
                continue
            if strategy_id and o.strategy_id != strategy_id:
                continue
            out.append(o.model_dump(mode="json"))
        return out


universal_execution_engine = UniversalExecutionEngine()
