"""TD TRADER — Connector Certification Test Suite
Copyright (c) 2026 TechDaddy. All rights reserved.

No venue connector may be promoted to production status until it passes certification
verifying authentication, least-privilege enforcement, market data, instrument
normalization, order execution, status reconciliation, and declared capabilities.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List
import uuid

from td_trader.exchange_engine.normalization.models import (
    NormalizedOrderRequest,
    OrderSide,
    OrderType,
)
from td_trader.exchange_engine.sdk.base import (
    BaseVenueConnector,
    PermissionPolicyError,
    UnsupportedCapabilityError,
)


class ConnectorCertificationSuite:
    """Automated certification verifier for every exchange, broker, and DEX adapter."""

    @staticmethod
    async def certify(connector: BaseVenueConnector) -> Dict[str, Any]:
        checks: List[Dict[str, Any]] = []
        venue_id = connector.venue_id
        caps = connector.getCapabilities()

        def record(name: str, passed: bool, detail: str = "") -> None:
            checks.append({"check": name, "passed": passed, "detail": detail})

        # 1. Capability declaration & least-privilege invariant
        record(
            "capability_declaration_no_withdrawal",
            caps.requires_withdrawal_permission is False and len(caps.supported_asset_classes) > 0,
            f"Asset classes: {[a.value for a in caps.supported_asset_classes]}",
        )

        # 2. Least-privilege policy enforcement test
        try:
            connector.validate_least_privilege(["read", "trade", "withdraw"], venue_id=venue_id)
            record("least_privilege_blocks_withdrawal", False, "Failed to reject withdrawal scope!")
        except PermissionPolicyError:
            record("least_privilege_blocks_withdrawal", True, "Correctly rejected withdrawal permission")

        # 3. Connect & Authenticate
        try:
            conn_res = await connector.connect()
            record("connect", bool(conn_res.get("connected", False)), str(conn_res.get("endpoint", "")))
        except Exception as exc:
            record("connect", False, str(exc))

        try:
            auth_res = await connector.authenticate()
            record("authenticate", bool(auth_res.get("authenticated", False)), str(auth_res.get("mode", "")))
        except Exception as exc:
            record("authenticate", False, str(exc))

        # 4. Health check
        try:
            hc = await connector.healthCheck()
            record("health_check", hc.get("status") in ("HEALTHY", "DEGRADED", "ONLINE"), f"status={hc.get('status')}")
        except Exception as exc:
            record("health_check", False, str(exc))

        # 5. Instrument normalization & original venue preservation
        instruments = []
        try:
            instruments = await connector.getInstruments()
            valid_norm = (
                len(instruments) > 0
                and all(i.exchange_id == venue_id and bool(i.instrument_id) and bool(i.raw_exchange_info) for i in instruments)
            )
            record("instrument_normalization", valid_norm, f"{len(instruments)} normalized instruments")
        except Exception as exc:
            record("instrument_normalization", False, str(exc))

        # 6. Market data & balances & account ops
        sample_inst = instruments[0] if instruments else None
        try:
            acct = await connector.getAccount()
            bals = await connector.getBalances()
            record("account_and_balances", bool(acct) and isinstance(bals, list), f"{len(bals)} balance entries")
        except Exception as exc:
            record("account_and_balances", False, str(exc))

        if sample_inst:
            try:
                md = await connector.getMarketData(sample_inst.trading_symbol, timeframe="H1", limit=10)
                record("market_data", "ticker" in md and md["ticker"]["bid"] > 0, f"symbol={sample_inst.trading_symbol}")
            except Exception as exc:
                record("market_data", False, str(exc))

            # 7. Order execution + reconciliation (sandbox/paper verification)
            try:
                idem = f"cert-{uuid.uuid4().hex[:12]}"
                order_req = NormalizedOrderRequest(
                    idempotency_key=idem,
                    account_id="cert_sandbox_acct",
                    exchange_id=venue_id,
                    instrument_id=sample_inst.instrument_id,
                    trading_symbol=sample_inst.trading_symbol,
                    side=OrderSide.BUY,
                    order_type=OrderType.MARKET,
                    quantity=max(sample_inst.min_quantity, sample_inst.lot_size),
                )
                placed = await connector.placeOrder(order_req)
                status = await connector.getOrderStatus(
                    venue_order_id=placed.venue_order_id, idempotency_key=idem
                )
                record(
                    "order_execution_and_reconciliation",
                    bool(placed.venue_order_id) and status.idempotency_key == idem,
                    f"venue_order_id={placed.venue_order_id}, state={status.state.value}",
                )
            except Exception as exc:
                record("order_execution_and_reconciliation", False, str(exc))

        # 8. Unsupported capability guard test (if trailing_stops is False, must reject cleanly)
        if not caps.trailing_stops and sample_inst:
            try:
                await connector.placeOrder(
                    NormalizedOrderRequest(
                        account_id="cert_sandbox_acct",
                        exchange_id=venue_id,
                        instrument_id=sample_inst.instrument_id,
                        trading_symbol=sample_inst.trading_symbol,
                        side=OrderSide.BUY,
                        order_type=OrderType.TRAILING_STOP,
                        quantity=sample_inst.min_quantity,
                        trailing_offset=1.0,
                    )
                )
                record("unsupported_capability_guard", False, "Accepted unsupported TRAILING_STOP order")
            except UnsupportedCapabilityError:
                record("unsupported_capability_guard", True, "Correctly rejected unsupported TRAILING_STOP")
            except Exception as exc:
                record("unsupported_capability_guard", False, f"Unexpected exception: {exc}")

        # 9. Fees & clean disconnect
        try:
            fees = await connector.getFees(sample_inst.trading_symbol if sample_inst else None)
            disc = await connector.disconnect()
            record("fees_and_disconnect", bool(fees) and disc.get("disconnected") is True, "Clean shutdown")
        except Exception as exc:
            record("fees_and_disconnect", False, str(exc))

        passed_all = all(c["passed"] for c in checks)
        return {
            "venue_id": venue_id,
            "display_name": caps.display_name,
            "certified": passed_all,
            "passed_count": sum(1 for c in checks if c["passed"]),
            "total_checks": len(checks),
            "certified_at": datetime.now(timezone.utc).isoformat(),
            "checks": checks,
        }
