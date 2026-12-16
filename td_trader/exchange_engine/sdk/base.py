"""TD TRADER — Universal Connector Developer SDK (Base Interface, Capabilities, Errors & Rate Limiter)
Copyright (c) 2026 TechDaddy. All rights reserved.

Every exchange, broker, FIX venue, MetaTrader bridge, or DEX integrates through an
independent adapter subclassing BaseVenueConnector without modifying the core engine.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from td_trader.exchange_engine.normalization.models import (
    AssetClass,
    ConnectorTechnology,
    NormalizedBalance,
    NormalizedInstrument,
    NormalizedOrderBook,
    NormalizedOrderRequest,
    NormalizedOrderResult,
    NormalizedPosition,
    NormalizedTicker,
    VenueType,
)


# ==========================================
# STANDARDIZED CONNECTOR ERROR HIERARCHY
# ==========================================
class ConnectorError(Exception):
    """Base error raised by all venue connectors."""

    def __init__(self, message: str, code: str = "CONNECTOR_ERROR", venue_id: str = ""):
        super().__init__(message)
        self.code = code
        self.venue_id = venue_id


class UnsupportedCapabilityError(ConnectorError):
    """Raised whenever a caller invokes a feature not declared supported by the venue."""

    def __init__(self, venue_id: str, feature: str):
        super().__init__(
            f"Venue '{venue_id}' does not support capability '{feature}'.",
            code="UNSUPPORTED_CAPABILITY",
            venue_id=venue_id,
        )


class AuthenticationError(ConnectorError):
    def __init__(self, message: str, venue_id: str = ""):
        super().__init__(message, code="AUTHENTICATION_FAILED", venue_id=venue_id)


class RateLimitError(ConnectorError):
    def __init__(self, message: str, venue_id: str = "", retry_after_seconds: float = 1.0):
        super().__init__(message, code="RATE_LIMIT_EXCEEDED", venue_id=venue_id)
        self.retry_after_seconds = retry_after_seconds


class OrderRejectedError(ConnectorError):
    def __init__(self, message: str, venue_id: str = ""):
        super().__init__(message, code="ORDER_REJECTED", venue_id=venue_id)


class UnknownOrderStateError(ConnectorError):
    """Raised on network timeout during order placement so execution reconciles before retrying."""

    def __init__(self, message: str, venue_id: str = "", idempotency_key: str = ""):
        super().__init__(message, code="UNKNOWN_ORDER_STATE", venue_id=venue_id)
        self.idempotency_key = idempotency_key


class RegionalRestrictionError(ConnectorError):
    def __init__(self, venue_id: str, region: str):
        super().__init__(
            f"Venue '{venue_id}' is unavailable in region '{region}' due to regulatory restrictions.",
            code="REGIONAL_RESTRICTION",
            venue_id=venue_id,
        )


class PermissionPolicyError(ConnectorError):
    """Enforces least-privilege API security: withdrawal permissions are strictly forbidden."""

    def __init__(self, message: str, venue_id: str = ""):
        super().__init__(message, code="FORBIDDEN_PERMISSION", venue_id=venue_id)


# ==========================================
# CAPABILITY DECLARATION SCHEMA
# ==========================================
class CapabilitySet(BaseModel):
    """Explicit declaration of features supported by a venue connector."""

    venue_id: str
    display_name: str
    venue_type: VenueType
    technology: ConnectorTechnology
    supported_asset_classes: List[AssetClass]

    # Market types
    spot: bool = False
    margin: bool = False
    futures: bool = False
    perpetuals: bool = False
    options: bool = False

    # Order types & controls
    market_orders: bool = True
    limit_orders: bool = False
    stop_orders: bool = False
    trailing_stops: bool = False
    modify_orders: bool = False
    position_mode: bool = False
    leverage_controls: bool = False

    # Streaming & on-chain features
    ws_market_data: bool = False
    private_account_streams: bool = False
    transaction_simulation: bool = False
    on_chain_verification: bool = False

    # Security, compliance & operational constraints
    auth_methods: List[str] = Field(default_factory=lambda: ["API_KEY"])
    requires_withdrawal_permission: bool = False  # MUST ALWAYS BE FALSE
    restricted_regions: List[str] = Field(default_factory=list)
    max_requests_per_second: float = 10.0
    supports_sandbox: bool = True
    sdk_version: str = "3.0.0"


# ==========================================
# SLIDING-WINDOW VENUE RATE LIMITER
# ==========================================
class VenueRateLimiter:
    """Per-venue sliding-window rate limiter to protect API quotas."""

    def __init__(self, max_per_second: float = 10.0):
        self.max_per_second = max(1.0, float(max_per_second))
        self._timestamps: deque[float] = deque()

    def acquire(self, venue_id: str = "") -> None:
        now = time.monotonic()
        cutoff = now - 1.0
        while self._timestamps and self._timestamps[0] < cutoff:
            self._timestamps.popleft()
        if len(self._timestamps) >= self.max_per_second:
            retry_after = max(0.05, 1.0 - (now - self._timestamps[0]))
            raise RateLimitError(
                f"Rate limit exceeded for {venue_id} ({self.max_per_second} req/s)",
                venue_id=venue_id,
                retry_after_seconds=retry_after,
            )
        self._timestamps.append(now)


# ==========================================
# STANDARD CONNECTOR INTERFACE (19 METHODS)
# ==========================================
class BaseVenueConnector(ABC):
    """Standardized adapter interface implemented by every exchange, broker, and DEX connector."""

    def __init__(self, credentials: Optional[Dict[str, Any]] = None, sandbox: bool = True):
        self.credentials: Dict[str, Any] = credentials or {}
        self.sandbox: bool = sandbox
        self.is_connected: bool = False
        self.is_authenticated: bool = False
        self.last_heartbeat: Optional[datetime] = None
        caps = self.getCapabilities()
        self.rate_limiter = VenueRateLimiter(max_per_second=caps.max_requests_per_second)

    @property
    def venue_id(self) -> str:
        return self.getCapabilities().venue_id

    @staticmethod
    def validate_least_privilege(permissions: Optional[List[str]], venue_id: str = "") -> None:
        """Reject credentials that grant fund withdrawal or transfer authority."""
        if not permissions:
            return
        forbidden = {"withdraw", "withdrawal", "transfer", "fund_transfer", "admin_withdraw"}
        lowered = {str(p).strip().lower() for p in permissions}
        violating = lowered.intersection(forbidden)
        if violating:
            raise PermissionPolicyError(
                f"Least-privilege policy violation: API key for '{venue_id}' includes forbidden "
                f"withdrawal permissions ({', '.join(sorted(violating))}). "
                "Create a read+trade-only API key with withdrawals disabled.",
                venue_id=venue_id,
            )

    def check_region_allowed(self, region_code: Optional[str]) -> None:
        if not region_code:
            return
        caps = self.getCapabilities()
        if region_code.upper() in {r.upper() for r in caps.restricted_regions}:
            raise RegionalRestrictionError(self.venue_id, region_code.upper())

    def _require_capability(self, feature: str, supported: bool) -> None:
        if not supported:
            raise UnsupportedCapabilityError(self.venue_id, feature)

    # --- 19 MANDATORY STANDARD INTERFACE METHODS ---
    @abstractmethod
    async def connect(self) -> Dict[str, Any]:
        """Establish transport connectivity with the venue."""

    @abstractmethod
    async def authenticate(self) -> Dict[str, Any]:
        """Validate credentials and enforce least-privilege API scopes."""

    @abstractmethod
    async def disconnect(self) -> Dict[str, Any]:
        """Gracefully close transport connections and clear in-memory session state."""

    @abstractmethod
    async def getAccount(self) -> Dict[str, Any]:
        """Return normalized account profile, permissions, margin mode, and status."""

    @abstractmethod
    async def getBalances(self) -> List[NormalizedBalance]:
        """Return currency-segregated account balances."""

    @abstractmethod
    async def getMarkets(self) -> List[Dict[str, Any]]:
        """Return supported market metadata for this venue."""

    @abstractmethod
    async def getInstruments(self) -> List[NormalizedInstrument]:
        """Return normalized universal instrument catalog for this venue."""

    @abstractmethod
    async def getMarketData(self, symbol: str, timeframe: str = "H1", limit: int = 100) -> Dict[str, Any]:
        """Return normalized ticker and OHLCV candle data."""

    async def getOrderBook(self, symbol: str, depth: int = 10) -> NormalizedOrderBook:
        """Return normalized L2 order book if supported by the venue."""
        raise UnsupportedCapabilityError(self.venue_id, "order_book")

    @abstractmethod
    async def getOpenOrders(self, symbol: Optional[str] = None) -> List[NormalizedOrderResult]:
        """Return currently active/open orders on the venue."""

    @abstractmethod
    async def getPositions(self) -> List[NormalizedPosition]:
        """Return currently open positions on the venue."""

    @abstractmethod
    async def placeOrder(self, order: NormalizedOrderRequest) -> NormalizedOrderResult:
        """Validate, normalize, and submit an order to the venue."""

    async def modifyOrder(self, venue_order_id: str, updates: Dict[str, Any]) -> NormalizedOrderResult:
        """Modify an existing order if supported by the venue."""
        self._require_capability("modify_orders", self.getCapabilities().modify_orders)
        raise UnsupportedCapabilityError(self.venue_id, "modify_orders")

    @abstractmethod
    async def cancelOrder(self, venue_order_id: str, symbol: Optional[str] = None) -> Dict[str, Any]:
        """Cancel an open order on the venue."""

    @abstractmethod
    async def getOrderStatus(
        self, venue_order_id: Optional[str] = None, idempotency_key: Optional[str] = None
    ) -> NormalizedOrderResult:
        """Query exact venue order status (mandatory for timeout reconciliation)."""

    @abstractmethod
    async def getTradeHistory(self, symbol: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        """Return historical executed fills/trades."""

    @abstractmethod
    async def getFees(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """Return maker/taker fees, commissions, and funding/swap rate metadata."""

    @abstractmethod
    def getCapabilities(self) -> CapabilitySet:
        """Return explicit CapabilitySet identifying all supported venue features."""

    @abstractmethod
    async def healthCheck(self) -> Dict[str, Any]:
        """Return live latency, connectivity, and API health telemetry."""
