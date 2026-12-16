"""TD TRADER — Universal Paper Trading Adapter (Live Market Data Without Real Order Broadcast)
Copyright (c) 2026 TechDaddy. All rights reserved.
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
    VenueType,
)
from td_trader.exchange_engine.sdk.base import BaseVenueConnector, CapabilitySet, OrderRejectedError
from td_trader.ai_engine.market_scanner.market_data_feed import market_data_feed, INSTRUMENT_CATALOG


class UniversalPaperConnector(BaseVenueConnector):
    """Multi-asset Paper Trading engine using live market quotes without sending real broker orders."""

    def __init__(self, credentials: Optional[Dict[str, Any]] = None, sandbox: bool = True):
        self._orders: Dict[str, NormalizedOrderResult] = {}
        self._positions: Dict[str, NormalizedPosition] = {}
        super().__init__(credentials=credentials, sandbox=True)

    def getCapabilities(self) -> CapabilitySet:
        return CapabilitySet(
            venue_id="td_paper_universal",
            display_name="TD Universal Paper Engine (Live Feeds, Zero Capital Risk)",
            venue_type=VenueType.PAPER_SIMULATOR,
            technology=ConnectorTechnology.PAPER,
            supported_asset_classes=[
                AssetClass.CRYPTO,
                AssetClass.FOREX,
                AssetClass.STOCKS,
                AssetClass.ETF,
                AssetClass.FUTURES,
                AssetClass.COMMODITIES,
                AssetClass.INDICES,
                AssetClass.SYNTHETICS,
            ],
            spot=True,
            margin=True,
            futures=True,
            perpetuals=True,
            options=False,
            market_orders=True,
            limit_orders=True,
            stop_orders=True,
            trailing_stops=True,
            modify_orders=True,
            position_mode=True,
            leverage_controls=True,
            ws_market_data=True,
            private_account_streams=True,
            auth_methods=["NONE_SANDBOX"],
            max_requests_per_second=100.0,
        )

    async def connect(self) -> Dict[str, Any]:
        self.is_connected = True
        return {"connected": True, "venue_id": self.venue_id, "endpoint": "internal://td-paper"}

    async def authenticate(self) -> Dict[str, Any]:
        self.validate_least_privilege(self.credentials.get("permissions"), venue_id=self.venue_id)
        self.is_authenticated = True
        return {"authenticated": True, "venue_id": self.venue_id, "mode": "PAPER_SIMULATION"}

    async def disconnect(self) -> Dict[str, Any]:
        self.is_connected = False
        self.is_authenticated = False
        return {"disconnected": True, "venue_id": self.venue_id}

    async def getAccount(self) -> Dict[str, Any]:
        return {"venue_id": self.venue_id, "account_id": "PAPER-UNIV-01", "simulated": True}

    async def getBalances(self) -> List[NormalizedBalance]:
        return [NormalizedBalance(currency="USD", total=10000.0, free=10000.0, exchange_id=self.venue_id, account_id="PAPER-UNIV-01")]

    async def getMarkets(self) -> List[Dict[str, Any]]:
        return [{"symbol": sym, "category": meta["category"]} for sym, meta in INSTRUMENT_CATALOG.items()]

    async def getInstruments(self) -> List[NormalizedInstrument]:
        items: List[NormalizedInstrument] = []
        for sym, meta in INSTRUMENT_CATALOG.items():
            cat = meta["category"].upper()
            ac = AssetClass[cat] if cat in AssetClass.__members__ else AssetClass.FOREX
            items.append(
                NormalizedInstrument(
                    exchange_id=self.venue_id,
                    instrument_id=f"{self.venue_id}:SPOT:{sym}",
                    trading_symbol=sym,
                    base_currency=sym[:3],
                    quote_currency="USD",
                    asset_class=ac,
                    contract_type=ContractType.SPOT,
                    contract_size=1.0,
                    tick_size=float(meta["pip_size"]),
                    lot_size=0.01,
                    min_quantity=0.01,
                    max_quantity=100.0,
                    price_precision=int(meta["digits"]),
                    quantity_precision=2,
                    raw_exchange_info=meta,
                )
            )
        return items

    async def getMarketData(self, symbol: str, timeframe: str = "H1", limit: int = 100) -> Dict[str, Any]:
        q = market_data_feed.get_latest_quote(symbol)
        if q:
            return {"ticker": {"exchange_id": self.venue_id, "symbol": symbol, "bid": q["bid"], "ask": q["ask"], "last": q["bid"]}, "timeframe": timeframe}
        return {"ticker": {"exchange_id": self.venue_id, "symbol": symbol, "bid": 100.0, "ask": 100.1, "last": 100.05}, "timeframe": timeframe}

    async def getOpenOrders(self, symbol: Optional[str] = None) -> List[NormalizedOrderResult]:
        return []

    async def getPositions(self) -> List[NormalizedPosition]:
        return list(self._positions.values())

    async def placeOrder(self, order: NormalizedOrderRequest) -> NormalizedOrderResult:
        md = await self.getMarketData(order.trading_symbol)
        fill_px = order.price or md["ticker"]["ask"]
        oid = f"PAPER-{uuid.uuid4().hex[:10].upper()}"
        res = NormalizedOrderResult(
            idempotency_key=order.idempotency_key,
            venue_order_id=oid,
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
            average_fill_price=fill_px,
            fee_amount=round(order.quantity * 2.5, 4),
            fee_currency="USD",
            slippage_bps=0.5,
            strategy_id=order.strategy_id,
            signal_id=order.signal_id,
            raw_venue_response={"simulated": True, "order_id": oid},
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
        raise OrderRejectedError(f"Paper order not found: {venue_order_id}", venue_id=self.venue_id)

    async def getTradeHistory(self, symbol: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        return [o.model_dump(mode="json") for o in list(self._orders.values())[-limit:]]

    async def getFees(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        return {"venue_id": self.venue_id, "simulated_fee_per_lot": 2.5}

    async def healthCheck(self) -> Dict[str, Any]:
        return {"venue_id": self.venue_id, "status": "HEALTHY", "mode": "PAPER_SIMULATION"}
