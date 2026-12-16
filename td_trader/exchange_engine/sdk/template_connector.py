"""TD TRADER — Developer Template for Building a New Exchange or Broker Connector
Copyright (c) 2026 TechDaddy. All rights reserved.

Copy this template into `td_trader/exchange_engine/adapters/<venue>_adapter.py`,
declare exact capabilities in `getCapabilities()`, implement only supported methods
(leaving unsupported methods to raise `UnsupportedCapabilityError`), and pass
`ConnectorCertificationSuite.certify(connector)` before registering in production.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

from td_trader.exchange_engine.normalization.models import (
    AssetClass,
    ConnectorTechnology,
    ContractType,
    NormalizedBalance,
    NormalizedInstrument,
    NormalizedOrderRequest,
    NormalizedOrderResult,
    NormalizedPosition,
    OrderState,
    OrderType,
    VenueType,
)
from td_trader.exchange_engine.sdk.base import (
    BaseVenueConnector,
    CapabilitySet,
    UnsupportedCapabilityError,
)


class TemplateVenueConnector(BaseVenueConnector):
    """Minimal reference connector demonstrating all 19 SDK methods."""

    def __init__(self, credentials: Optional[Dict[str, Any]] = None, sandbox: bool = True):
        self._orders: Dict[str, NormalizedOrderResult] = {}
        super().__init__(credentials=credentials, sandbox=sandbox)

    def getCapabilities(self) -> CapabilitySet:
        return CapabilitySet(
            venue_id="template_venue",
            display_name="Template Venue (SDK Example)",
            venue_type=VenueType.CEX,
            technology=ConnectorTechnology.NATIVE_REST_WS,
            supported_asset_classes=[AssetClass.CRYPTO],
            spot=True,
            margin=False,
            futures=False,
            perpetuals=False,
            options=False,
            market_orders=True,
            limit_orders=True,
            stop_orders=False,
            trailing_stops=False,
            modify_orders=False,
            ws_market_data=True,
            private_account_streams=False,
            restricted_regions=["KP", "IR"],
            max_requests_per_second=10.0,
        )

    async def connect(self) -> Dict[str, Any]:
        self.is_connected = True
        self.last_heartbeat = datetime.now(timezone.utc)
        return {"connected": True, "venue_id": self.venue_id, "endpoint": "https://sandbox.template.example"}

    async def authenticate(self) -> Dict[str, Any]:
        self.validate_least_privilege(self.credentials.get("permissions"), venue_id=self.venue_id)
        self.is_authenticated = True
        return {"authenticated": True, "venue_id": self.venue_id, "mode": "SANDBOX" if self.sandbox else "LIVE"}

    async def disconnect(self) -> Dict[str, Any]:
        self.is_connected = False
        self.is_authenticated = False
        return {"disconnected": True, "venue_id": self.venue_id}

    async def getAccount(self) -> Dict[str, Any]:
        return {"venue_id": self.venue_id, "account_id": "tpl-001", "status": "ACTIVE", "sandbox": self.sandbox}

    async def getBalances(self) -> List[NormalizedBalance]:
        return [NormalizedBalance(currency="USDT", total=10000.0, free=10000.0, exchange_id=self.venue_id, account_id="tpl-001")]

    async def getMarkets(self) -> List[Dict[str, Any]]:
        return [{"symbol": "BTC/USDT", "type": "spot", "active": True}]

    async def getInstruments(self) -> List[NormalizedInstrument]:
        return [
            NormalizedInstrument(
                exchange_id=self.venue_id,
                instrument_id=f"{self.venue_id}:SPOT:BTC/USDT",
                trading_symbol="BTC/USDT",
                base_currency="BTC",
                quote_currency="USDT",
                asset_class=AssetClass.CRYPTO,
                contract_type=ContractType.SPOT,
                contract_size=1.0,
                tick_size=0.01,
                lot_size=0.0001,
                min_quantity=0.0001,
                max_quantity=100.0,
                price_precision=2,
                quantity_precision=4,
                raw_exchange_info={"symbol": "BTCUSDT", "status": "TRADING"},
            )
        ]

    async def getMarketData(self, symbol: str, timeframe: str = "H1", limit: int = 100) -> Dict[str, Any]:
        self.rate_limiter.acquire(self.venue_id)
        return {
            "ticker": {"exchange_id": self.venue_id, "symbol": symbol, "bid": 69000.0, "ask": 69005.0, "last": 69002.5},
            "timeframe": timeframe,
            "candles": [],
        }

    async def getOpenOrders(self, symbol: Optional[str] = None) -> List[NormalizedOrderResult]:
        return [o for o in self._orders.values() if o.state in (OrderState.SUBMITTED, OrderState.PARTIALLY_FILLED)]

    async def getPositions(self) -> List[NormalizedPosition]:
        return []

    async def placeOrder(self, order: NormalizedOrderRequest) -> NormalizedOrderResult:
        self.rate_limiter.acquire(self.venue_id)
        if order.order_type == OrderType.TRAILING_STOP:
            raise UnsupportedCapabilityError(self.venue_id, "trailing_stops")
        venue_oid = f"TPL-{uuid.uuid4().hex[:10].upper()}"
        res = NormalizedOrderResult(
            idempotency_key=order.idempotency_key,
            venue_order_id=venue_oid,
            exchange_id=self.venue_id,
            account_id=order.account_id,
            instrument_id=order.instrument_id,
            trading_symbol=order.trading_symbol,
            side=order.side,
            order_type=order.order_type,
            state=OrderState.FILLED,
            requested_quantity=order.quantity,
            filled_quantity=order.quantity,
            remaining_quantity=0.0,
            average_fill_price=order.price or 69002.5,
            fee_amount=round(order.quantity * 69002.5 * 0.001, 4),
            fee_currency="USDT",
            strategy_id=order.strategy_id,
            signal_id=order.signal_id,
        )
        self._orders[order.idempotency_key] = res
        return res

    async def cancelOrder(self, venue_order_id: str, symbol: Optional[str] = None) -> Dict[str, Any]:
        return {"cancelled": True, "venue_order_id": venue_order_id}

    async def getOrderStatus(
        self, venue_order_id: Optional[str] = None, idempotency_key: Optional[str] = None
    ) -> NormalizedOrderResult:
        if idempotency_key and idempotency_key in self._orders:
            return self._orders[idempotency_key]
        for o in self._orders.values():
            if o.venue_order_id == venue_order_id:
                return o
        raise ValueError(f"Order not found on {self.venue_id}")

    async def getTradeHistory(self, symbol: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        return [o.model_dump(mode="json") for o in list(self._orders.values())[-limit:]]

    async def getFees(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        return {"venue_id": self.venue_id, "maker_bps": 10.0, "taker_bps": 10.0}

    async def healthCheck(self) -> Dict[str, Any]:
        return {"venue_id": self.venue_id, "status": "HEALTHY", "latency_ms": 18.0}
