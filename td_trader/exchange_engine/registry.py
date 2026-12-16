"""TD TRADER — Universal Connector Registry & Capability Directory
Copyright (c) 2026 TechDaddy. All rights reserved.

Central registry for independent exchange, broker, FIX, MT4/MT5, and DEX connectors.
Tracks declared capabilities, certification results, and regional availability.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional
from td_trader.exchange_engine.normalization.models import AssetClass, NormalizedInstrument
from td_trader.exchange_engine.sdk.base import BaseVenueConnector
from td_trader.exchange_engine.sdk.certification import ConnectorCertificationSuite
from td_trader.exchange_engine.adapters.ccxt_crypto_adapter import BinanceConnector, BybitConnector
from td_trader.exchange_engine.adapters.forex_deriv_adapter import (
    DerivUniversalConnector,
    FIXBrokerConnector,
    MT5UniversalConnector,
)
from td_trader.exchange_engine.adapters.stocks_futures_adapter import (
    AlpacaStocksConnector,
    IBKRFuturesConnector,
)
from td_trader.exchange_engine.adapters.dex_evm_adapter import UniswapDEXConnector
from td_trader.exchange_engine.adapters.paper_adapter import UniversalPaperConnector


class ConnectorRegistry:
    """Extensible plugin registry — new venues register without modifying core engine code."""

    def __init__(self):
        self._factories: Dict[str, Callable[..., BaseVenueConnector]] = {}
        self._instances: Dict[str, BaseVenueConnector] = {}
        self._certifications: Dict[str, Dict[str, Any]] = {}
        self._register_builtin_adapters()

    def _register_builtin_adapters(self) -> None:
        self.register("binance", lambda **kw: BinanceConnector(**kw))
        self.register("bybit", lambda **kw: BybitConnector(**kw))
        self.register("deriv", lambda **kw: DerivUniversalConnector(**kw))
        self.register("metatrader5", lambda **kw: MT5UniversalConnector(platform_code="mt5", **kw))
        self.register("metatrader4", lambda **kw: MT5UniversalConnector(platform_code="mt4", **kw))
        self.register("fix_institutional", lambda **kw: FIXBrokerConnector(**kw))
        self.register("alpaca_stocks", lambda **kw: AlpacaStocksConnector(**kw))
        self.register("ibkr_futures", lambda **kw: IBKRFuturesConnector(**kw))
        self.register("uniswap_v3_dex", lambda **kw: UniswapDEXConnector(**kw))
        self.register("td_paper_universal", lambda **kw: UniversalPaperConnector(**kw))

    def register(self, venue_id: str, factory: Callable[..., BaseVenueConnector]) -> None:
        self._factories[venue_id] = factory
        self._instances[venue_id] = factory(sandbox=True)

    def get_connector(
        self,
        venue_id: str,
        credentials: Optional[Dict[str, Any]] = None,
        sandbox: bool = True,
    ) -> BaseVenueConnector:
        if venue_id not in self._factories:
            raise KeyError(
                f"Venue connector '{venue_id}' is not registered. "
                f"Available connectors: {', '.join(sorted(self._factories.keys()))}"
            )
        if credentials is not None or not sandbox:
            return self._factories[venue_id](credentials=credentials, sandbox=sandbox)
        return self._instances[venue_id]

    def list_capabilities(
        self,
        asset_class: Optional[str] = None,
        region: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for venue_id, inst in self._instances.items():
            caps = inst.getCapabilities()
            if asset_class:
                ac_upper = asset_class.upper()
                if ac_upper not in {a.value for a in caps.supported_asset_classes}:
                    continue
            available_in_region = True
            if region and region.upper() in {r.upper() for r in caps.restricted_regions}:
                available_in_region = False
            cert = self._certifications.get(venue_id)
            results.append({
                **caps.model_dump(mode="json"),
                "available_in_region": available_in_region,
                "certified": bool(cert and cert.get("certified")),
                "certification_summary": cert,
            })
        return results

    async def certify_connector(self, venue_id: str) -> Dict[str, Any]:
        conn = self.get_connector(venue_id, sandbox=True)
        report = await ConnectorCertificationSuite.certify(conn)
        self._certifications[venue_id] = report
        return report

    async def certify_all(self) -> Dict[str, Any]:
        reports: Dict[str, Any] = {}
        for venue_id in list(self._factories.keys()):
            reports[venue_id] = await self.certify_connector(venue_id)
        all_passed = all(r["certified"] for r in reports.values())
        return {
            "all_certified": all_passed,
            "total_connectors": len(reports),
            "certified_count": sum(1 for r in reports.values() if r["certified"]),
            "reports": reports,
        }

    async def get_all_normalized_instruments(
        self,
        exchange_id: Optional[str] = None,
        asset_class: Optional[str] = None,
    ) -> List[NormalizedInstrument]:
        instruments: List[NormalizedInstrument] = []
        for vid, conn in self._instances.items():
            if exchange_id and vid != exchange_id:
                continue
            venue_insts = await conn.getInstruments()
            for item in venue_insts:
                if asset_class and item.asset_class.value != asset_class.upper():
                    continue
                instruments.append(item)
        return instruments


connector_registry = ConnectorRegistry()
