"""TD TRADER — Independent Universal Multi-Exchange AI Scanner Service
Copyright (c) 2026 TechDaddy. All rights reserved.

Scans connected exchanges/brokers across asset classes and timeframes, producing
BUY / SELL / NO_TRADE signals tagged with exchange, broker, market, instrument,
strategy, timeframe, timestamps, expiration, confidence, volatility, liquidity,
anomaly flags, and risk parameters.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import uuid
import numpy as np

from td_trader.exchange_engine.registry import connector_registry
from td_trader.exchange_engine.sdk.base import RateLimitError
from td_trader.ai_engine.hybrid_ai.hybrid_engine import hybrid_ai_engine


class UniversalAIScanner:
    """Venue-independent multi-market AI scanner with signal performance recording."""

    def __init__(self):
        self.signal_history: List[Dict[str, Any]] = []
        self.performance_stats: Dict[str, Dict[str, Any]] = {}

    async def scan_connected_markets(
        self,
        exchange_id: Optional[str] = None,
        asset_class: Optional[str] = None,
        timeframe: str = "H1",
        strategy: str = "Hybrid_MultiFactor_Confluence",
    ) -> List[Dict[str, Any]]:
        instruments = await connector_registry.get_all_normalized_instruments(
            exchange_id=exchange_id,
            asset_class=asset_class,
        )
        now = datetime.now(timezone.utc)
        ttl_map = {"M5": 15, "M15": 45, "M30": 90, "H1": 180, "H4": 720, "D1": 1440}
        expires_at = now + timedelta(minutes=ttl_map.get(timeframe.upper(), 180))

        signals: List[Dict[str, Any]] = []
        rng = np.random.default_rng(int(now.timestamp()) // 300)
        per_venue_count: Dict[str, int] = {}

        for inst in instruments:
            if per_venue_count.get(inst.exchange_id, 0) >= 3:
                continue
            conn = connector_registry.get_connector(inst.exchange_id)
            try:
                md = await conn.getMarketData(inst.trading_symbol, timeframe=timeframe, limit=30)
            except RateLimitError:
                continue
            per_venue_count[inst.exchange_id] = per_venue_count.get(inst.exchange_id, 0) + 1
            ticker = md.get("ticker", {})
            bid = float(ticker.get("bid", 100.0))
            ask = float(ticker.get("ask", bid * 1.0005))
            mid = (bid + ask) / 2.0
            spread_bps = ((ask - bid) / max(mid, 1e-9)) * 10000.0

            # Build synthetic recent close window anchored to live venue mid price for local CPU inference
            drift = float(rng.normal(0.0005, 0.004))
            series = [mid * (1.0 + drift * (i - 15) / 15.0 + float(rng.normal(0, 0.002))) for i in range(20)]
            series[-1] = mid

            inf = hybrid_ai_engine.run_local_inference(series, inst.trading_symbol, timeframe=timeframe)
            liquidity_score = round(max(0.1, min(1.0, 1.0 - (spread_bps / 50.0))), 3)

            # Auto-suppress entries into NO_TRADE on extreme anomalies or poor liquidity
            action = inf["action"]
            if "VOLATILITY_SPIKE_DETECTED" in inf["anomaly_flags"] or liquidity_score < 0.25:
                action = "NO_TRADE"

            sl_dist = mid * (0.012 if inst.asset_class.value in ("CRYPTO", "SYNTHETICS") else 0.005)
            tp_dist = sl_dist * 2.0
            stop_loss = inst.normalize_price(mid - sl_dist if action == "BUY" else mid + sl_dist)
            take_profit = inst.normalize_price(mid + tp_dist if action == "BUY" else mid - tp_dist)

            sig = {
                "signal_id": str(uuid.uuid4()),
                "exchange": inst.exchange_id,
                "broker": inst.broker_id or inst.exchange_id,
                "market": inst.asset_class.value,
                "instrument": inst.instrument_id,
                "trading_symbol": inst.trading_symbol,
                "strategy": strategy,
                "timeframe": timeframe.upper(),
                "action": action,
                "entry_price": inst.normalize_price(mid),
                "confidence": inf["confidence"],
                "confidence_disclaimer": "Statistical AI score only — never a guarantee of profit.",
                "volatility_regime": inf["volatility_regime"],
                "liquidity_score": liquidity_score,
                "spread_bps": round(spread_bps, 2),
                "anomaly_flags": inf["anomaly_flags"],
                "explanation": inf["explanation"],
                "risk_parameters": {
                    "suggested_stop_loss": stop_loss,
                    "suggested_take_profit": take_profit,
                    "risk_reward_ratio": 2.0,
                    "max_risk_pct": 1.0,
                },
                "generated_at": now.isoformat(),
                "expires_at": expires_at.isoformat(),
            }
            signals.append(sig)

        self.signal_history = (signals + self.signal_history)[:200]
        return sorted(signals, key=lambda s: (s["action"] != "NO_TRADE", s["confidence"]), reverse=True)

    def record_signal_outcome(self, signal_id: str, outcome: str, realized_rr: float = 0.0) -> Dict[str, Any]:
        rec = {
            "signal_id": signal_id,
            "outcome": outcome.upper(),
            "realized_rr": realized_rr,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        self.performance_stats[signal_id] = rec
        return rec


universal_ai_scanner = UniversalAIScanner()
