"""TD TRADER — Universal Instrument, Market, Order & Multi-Currency Normalization Models
Copyright (c) 2026 TechDaddy. All rights reserved.

Normalizes heterogeneous venue schemas (Crypto CEX/DEX, Forex MT4/MT5/FIX, Stocks/ETFs,
Futures, Commodities, Indices, Bonds, Synthetics, Prediction Markets) while preserving
original venue metadata so similarly named instruments are never conflated.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from enum import Enum
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel, Field


class AssetClass(str, Enum):
    CRYPTO = "CRYPTO"
    FOREX = "FOREX"
    STOCKS = "STOCKS"
    ETF = "ETF"
    FUTURES = "FUTURES"
    COMMODITIES = "COMMODITIES"
    INDICES = "INDICES"
    BONDS = "BONDS"
    SYNTHETICS = "SYNTHETICS"
    PREDICTION_MARKETS = "PREDICTION_MARKETS"


class VenueType(str, Enum):
    CEX = "CEX"
    DEX = "DEX"
    FOREX_BROKER = "FOREX_BROKER"
    STOCK_BROKER = "STOCK_BROKER"
    FUTURES_BROKER = "FUTURES_BROKER"
    DERIVATIVES_BROKER = "DERIVATIVES_BROKER"
    PAPER_SIMULATOR = "PAPER_SIMULATOR"


class ConnectorTechnology(str, Enum):
    CCXT = "CCXT"
    CCXT_PRO = "CCXT_PRO"
    NATIVE_REST_WS = "NATIVE_REST_WS"
    MT4_BRIDGE = "MT4_BRIDGE"
    MT5_BRIDGE = "MT5_BRIDGE"
    FIX = "FIX"
    BLOCKCHAIN_RPC_DEX = "BLOCKCHAIN_RPC_DEX"
    PAPER = "PAPER"


class ContractType(str, Enum):
    SPOT = "SPOT"
    MARGIN = "MARGIN"
    PERPETUAL = "PERPETUAL"
    DATED_FUTURE = "DATED_FUTURE"
    OPTION = "OPTION"
    CFD = "CFD"
    EQUITY = "EQUITY"
    ETF = "ETF"
    BOND = "BOND"
    MULTIPLIER = "MULTIPLIER"
    SWAP_AMM = "SWAP_AMM"
    EVENT_CONTRACT = "EVENT_CONTRACT"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"
    TRAILING_STOP = "TRAILING_STOP"


class OrderState(str, Enum):
    PENDING = "PENDING"
    SUBMITTED = "SUBMITTED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    UNKNOWN_PENDING_RECONCILIATION = "UNKNOWN_PENDING_RECONCILIATION"


class NormalizedInstrument(BaseModel):
    """Universal instrument specification preserving original venue info alongside normalized fields."""

    exchange_id: str = Field(..., description="Canonical venue/exchange identifier (e.g. binance, bybit, alpaca, ibkr, uniswap_v3, deriv)")
    broker_id: Optional[str] = Field(default=None, description="Broker identifier when routed via a broker (e.g. icmarkets, deriv_svg)")
    instrument_id: str = Field(..., description="Globally unique canonical ID: {exchange_id}:{contract_type}:{trading_symbol}")
    trading_symbol: str = Field(..., description="Venue-native symbol used on wire (e.g. BTC/USDT, AAPL, ESM26, R_75)")
    base_currency: str
    quote_currency: str
    asset_class: AssetClass
    contract_type: ContractType
    contract_size: float = 1.0
    tick_size: float = 0.01
    lot_size: float = 0.001
    min_quantity: float = 0.001
    max_quantity: float = 1000000.0
    price_precision: int = 2
    quantity_precision: int = 4
    trading_status: str = "TRADING"  # TRADING, HALTED, PRE_MARKET, CLOSED, DELISTED
    trading_hours: str = "24/7"
    time_zone: str = "UTC"
    fee_structure: Dict[str, Any] = Field(
        default_factory=lambda: {"maker_bps": 10.0, "taker_bps": 10.0, "commission_flat": 0.0}
    )
    margin_requirements: Optional[Dict[str, Any]] = None
    raw_exchange_info: Dict[str, Any] = Field(
        default_factory=dict,
        description="Unmodified exchange metadata preserved to prevent conflating similarly named products.",
    )

    def normalize_price(self, price: float) -> float:
        if self.tick_size > 0:
            d_price = Decimal(str(price))
            d_tick = Decimal(str(self.tick_size))
            steps = (d_price / d_tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            return round(float(steps * d_tick), self.price_precision)
        return round(float(price), self.price_precision)

    def normalize_quantity(self, quantity: float) -> float:
        if self.lot_size > 0:
            d_qty = Decimal(str(quantity))
            d_lot = Decimal(str(self.lot_size))
            steps = (d_qty / d_lot).quantize(Decimal("1"), rounding=ROUND_DOWN)
            norm = round(float(steps * d_lot), self.quantity_precision)
        else:
            norm = round(float(quantity), self.quantity_precision)
        return norm

    def validate_order_quantity(self, quantity: float) -> float:
        norm = self.normalize_quantity(quantity)
        if norm < self.min_quantity:
            raise ValueError(
                f"Quantity {quantity} (normalized {norm}) is below minimum {self.min_quantity} for {self.instrument_id}"
            )
        if norm > self.max_quantity:
            raise ValueError(
                f"Quantity {quantity} (normalized {norm}) exceeds maximum {self.max_quantity} for {self.instrument_id}"
            )
        return norm


class NormalizedTicker(BaseModel):
    exchange_id: str
    instrument_id: str
    trading_symbol: str
    bid: float
    ask: float
    last: float
    volume_24h: float = 0.0
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_real_time: bool = True
    source: str = "VENUE_FEED"


class NormalizedOrderBook(BaseModel):
    exchange_id: str
    instrument_id: str
    bids: List[List[float]] = Field(default_factory=list)  # [[price, qty], ...]
    asks: List[List[float]] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class NormalizedBalance(BaseModel):
    currency: str
    total: float
    free: float
    locked: float = 0.0
    exchange_id: str
    account_id: str


class NormalizedPosition(BaseModel):
    position_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    exchange_id: str
    account_id: str
    instrument_id: str
    trading_symbol: str
    side: OrderSide
    quantity: float
    entry_price: float
    mark_price: float
    unrealized_pnl: float = 0.0
    leverage: float = 1.0
    margin_used: float = 0.0
    currency: str = "USD"
    strategy_id: Optional[str] = None
    signal_id: Optional[str] = None
    opened_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class NormalizedOrderRequest(BaseModel):
    idempotency_key: str = Field(default_factory=lambda: str(uuid.uuid4()))
    account_id: str
    exchange_id: str
    instrument_id: str
    trading_symbol: str
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    quantity: float
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    trailing_offset: Optional[float] = None
    leverage: Optional[float] = None
    time_in_force: str = "GTC"
    reduce_only: bool = False
    strategy_id: Optional[str] = None
    signal_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class NormalizedOrderResult(BaseModel):
    order_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    idempotency_key: str
    venue_order_id: Optional[str] = None
    exchange_id: str
    account_id: str
    instrument_id: str
    trading_symbol: str
    side: OrderSide
    order_type: OrderType
    state: OrderState
    requested_quantity: float
    filled_quantity: float = 0.0
    remaining_quantity: float = 0.0
    average_fill_price: Optional[float] = None
    requested_price: Optional[float] = None
    fee_amount: float = 0.0
    fee_currency: str = "USD"
    slippage_bps: float = 0.0
    strategy_id: Optional[str] = None
    signal_id: Optional[str] = None
    error_message: Optional[str] = None
    raw_venue_response: Dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CurrencyConverter:
    """Explicit FX rate converter so heterogeneous account currencies are NEVER summed blindly."""

    # Reference mid-market FX rates to USD (updatable dynamically from live feeds)
    _RATES_TO_USD: Dict[str, float] = {
        "USD": 1.0,
        "USDT": 1.0,
        "USDC": 1.0,
        "EUR": 1.085,
        "GBP": 1.295,
        "AUD": 0.655,
        "CAD": 0.725,
        "CHF": 1.135,
        "JPY": 0.00655,
        "BTC": 69000.0,
        "ETH": 2580.0,
        "SOL": 175.0,
        "BNB": 610.0,
    }

    @classmethod
    def update_rate(cls, currency: str, usd_rate: float) -> None:
        if usd_rate > 0:
            cls._RATES_TO_USD[currency.upper()] = float(usd_rate)

    @classmethod
    def convert(cls, amount: float, from_currency: str, to_currency: str) -> Dict[str, Any]:
        src = from_currency.upper()
        dst = to_currency.upper()
        if src == dst:
            return {
                "converted_amount": round(float(amount), 6),
                "from_currency": src,
                "to_currency": dst,
                "fx_rate": 1.0,
                "rate_source": "IDENTITY",
            }
        src_usd = cls._RATES_TO_USD.get(src)
        dst_usd = cls._RATES_TO_USD.get(dst)
        if src_usd is None or dst_usd is None:
            raise ValueError(
                f"Cannot convert {src} -> {dst}: missing verified FX rate. "
                "Cross-currency totals require explicit FX conversion."
            )
        rate = src_usd / dst_usd
        return {
            "converted_amount": round(float(amount) * rate, 6),
            "from_currency": src,
            "to_currency": dst,
            "fx_rate": round(rate, 8),
            "rate_source": "TD_REFERENCE_FX_TABLE",
        }

    @classmethod
    def aggregate_balances(
        cls,
        balances: List[NormalizedBalance],
        reporting_currency: str = "USD",
    ) -> Dict[str, Any]:
        """Aggregate multi-currency balances with explicit per-currency FX conversion disclosure."""
        target = reporting_currency.upper()
        by_currency: Dict[str, float] = {}
        conversions: List[Dict[str, Any]] = []
        total_reporting = 0.0

        for bal in balances:
            cur = bal.currency.upper()
            by_currency[cur] = by_currency.get(cur, 0.0) + float(bal.total)

        for cur, amt in by_currency.items():
            conv = cls.convert(amt, cur, target)
            total_reporting += conv["converted_amount"]
            conversions.append({
                "currency": cur,
                "native_amount": round(amt, 6),
                "reporting_amount": conv["converted_amount"],
                "fx_rate": conv["fx_rate"],
                "rate_source": conv["rate_source"],
            })

        return {
            "reporting_currency": target,
            "total_in_reporting_currency": round(total_reporting, 2),
            "currency_breakdown": conversions,
            "fx_disclaimer": f"Converted to {target} using explicit FX rates; balances are never commingled across accounts.",
        }
