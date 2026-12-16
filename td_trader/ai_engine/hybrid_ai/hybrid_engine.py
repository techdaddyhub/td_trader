"""TD TRADER — Hybrid AI Engine (Local VPS AI + Configurable External AI Router)
Copyright (c) 2026 TechDaddy. All rights reserved.

Architectural Rules:
  - LOCAL VPS AI runs continuously on CPU (no GPU required) for scanning, technicals,
    lightweight ML inference, volatility, trend, and risk calculations.
  - EXTERNAL AI handles deep market research, sentiment, pattern classification, and
    strategy explanations with strict timeouts, daily cost limits, and automatic fallback.
  - External AI NEVER directly executes trades and NEVER bypasses Risk Guardian.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
import time
from typing import Any, Dict, List, Optional
import httpx
import numpy as np


class HybridAIEngine:
    """Two-tier AI orchestration engine with strict cost caps, timeouts, and local fallback."""

    DIRECT_EXECUTION_ALLOWED: bool = False  # Hard architectural invariant

    def __init__(self):
        self.daily_budget_usd: float = float(os.getenv("TD_EXTERNAL_AI_DAILY_BUDGET_USD", "5.0"))
        self.daily_spend_usd: float = 0.0
        self.external_timeout_seconds: float = float(os.getenv("TD_EXTERNAL_AI_TIMEOUT_SEC", "6.0"))
        self.active_external_provider: str = os.getenv("TD_EXTERNAL_AI_PROVIDER", "gemini")
        self.provider_health: Dict[str, Dict[str, Any]] = {
            "local_vps_ai": {
                "provider": "local_vps_ai",
                "mode": "LOCAL_CPU",
                "status": "HEALTHY",
                "gpu_required": False,
                "calls_today": 0,
            },
            "gemini": {
                "provider": "gemini",
                "mode": "EXTERNAL_API",
                "status": "CONFIGURED" if os.getenv("GEMINI_API_KEY") else "FALLBACK_LOCAL_ONLY",
                "calls_today": 0,
                "failures_today": 0,
                "spend_usd": 0.0,
            },
            "openai": {
                "provider": "openai",
                "mode": "EXTERNAL_API",
                "status": "CONFIGURED" if os.getenv("OPENAI_API_KEY") else "UNCONFIGURED",
                "calls_today": 0,
                "failures_today": 0,
                "spend_usd": 0.0,
            },
        }

    def run_local_inference(
        self,
        closes: List[float],
        symbol: str,
        timeframe: str = "H1",
    ) -> Dict[str, Any]:
        """Zero-GPU Local VPS AI: trend, volatility regime, anomaly detection & lightweight ML score."""
        self.provider_health["local_vps_ai"]["calls_today"] += 1
        arr = np.array(closes, dtype=float) if len(closes) >= 5 else np.array([100.0, 100.2, 100.4, 100.3, 100.6])
        returns = np.diff(arr) / np.maximum(arr[:-1], 1e-9)
        vol = float(np.std(returns)) if len(returns) > 1 else 0.002
        mom = float((arr[-1] - arr[0]) / max(arr[0], 1e-9))

        # Lightweight logistic probability model (pure NumPy, <1ms on CPU)
        z = (mom * 25.0) - (max(0.0, vol - 0.015) * 10.0)
        bullish_prob = float(1.0 / (1.0 + np.exp(-np.clip(z, -10.0, 10.0))))

        if bullish_prob >= 0.60:
            action = "BUY"
            confidence = round(bullish_prob * 100.0, 1)
        elif bullish_prob <= 0.40:
            action = "SELL"
            confidence = round((1.0 - bullish_prob) * 100.0, 1)
        else:
            action = "NO_TRADE"
            confidence = round((1.0 - abs(bullish_prob - 0.5) * 2.0) * 100.0, 1)

        if vol > 0.025:
            vol_regime = "EXTREME"
        elif vol > 0.012:
            vol_regime = "HIGH"
        elif vol < 0.002:
            vol_regime = "LOW"
        else:
            vol_regime = "NORMAL"

        anomalies: List[str] = []
        if vol_regime == "EXTREME":
            anomalies.append("VOLATILITY_SPIKE_DETECTED")
        if len(returns) > 0 and abs(float(returns[-1])) > max(vol * 3.5, 0.03):
            anomalies.append("ABNORMAL_SINGLE_BAR_MOVE")

        return {
            "engine": "local_vps_ai",
            "symbol": symbol,
            "timeframe": timeframe,
            "action": action,
            "confidence": confidence,
            "is_profit_guarantee": False,
            "volatility_regime": vol_regime,
            "realized_volatility": round(vol, 6),
            "momentum_pct": round(mom * 100.0, 3),
            "anomaly_flags": anomalies,
            "can_directly_execute": False,
            "explanation": (
                f"Local VPS AI ({timeframe}) evaluated {symbol}: momentum {mom*100:+.2f}%, "
                f"volatility regime {vol_regime}, directional bias {action} (confidence {confidence}%). "
                "Confidence is a statistical indicator and never guarantees profit."
            ),
        }

    async def analyze_with_hybrid_ai(
        self,
        symbol: str,
        market_context: Dict[str, Any],
        prompt: str = "",
        prefer_external: bool = True,
    ) -> Dict[str, Any]:
        """Combines Local VPS AI with External AI; automatically falls back locally on error/timeout/budget."""
        local_res = self.run_local_inference(
            closes=market_context.get("closes", []),
            symbol=symbol,
            timeframe=market_context.get("timeframe", "H1"),
        )

        # Enforce cost budget & availability before calling external AI
        fallback_reason: Optional[str] = None
        external_analysis: Optional[str] = None
        provider_used = "local_vps_ai"

        if prefer_external:
            if self.daily_spend_usd >= self.daily_budget_usd:
                fallback_reason = f"Daily external AI cost cap (${self.daily_budget_usd:.2f}) reached."
            else:
                api_key = os.getenv("GEMINI_API_KEY", "").strip()
                if not api_key:
                    fallback_reason = "External AI API key not configured; operating seamlessly on Local VPS AI."
                else:
                    t0 = time.perf_counter()
                    try:
                        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
                        payload = {
                            "contents": [{
                                "parts": [{
                                    "text": (
                                        f"Provide concise institutional market analysis for {symbol}. "
                                        f"Local quantitative metrics: {local_res}. User query: {prompt or 'Market structure & risk overview'}. "
                                        "Never guarantee profit."
                                    )
                                }]
                            }]
                        }
                        async with httpx.AsyncClient(timeout=self.external_timeout_seconds) as client:
                            resp = await client.post(url, json=payload)
                        if resp.status_code == 200:
                            data = resp.json()
                            cands = data.get("candidates", [])
                            if cands:
                                external_analysis = cands[0]["content"]["parts"][0]["text"]
                                provider_used = "gemini"
                                est_cost = 0.0005
                                self.daily_spend_usd += est_cost
                                self.provider_health["gemini"]["calls_today"] += 1
                                self.provider_health["gemini"]["spend_usd"] = round(
                                    self.provider_health["gemini"]["spend_usd"] + est_cost, 6
                                )
                                self.provider_health["gemini"]["status"] = "HEALTHY"
                                self.provider_health["gemini"]["last_latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
                        else:
                            fallback_reason = f"External AI HTTP {resp.status_code}; fell back to Local VPS AI."
                            self.provider_health["gemini"]["failures_today"] += 1
                    except Exception as exc:
                        fallback_reason = f"External AI unavailable ({type(exc).__name__}); fell back to Local VPS AI."
                        self.provider_health["gemini"]["failures_today"] += 1
                        self.provider_health["gemini"]["status"] = "DEGRADED_FALLBACK_ACTIVE"

        return {
            "symbol": symbol,
            "provider_used": provider_used,
            "fallback_triggered": provider_used == "local_vps_ai" and prefer_external,
            "fallback_reason": fallback_reason,
            "direct_execution_blocked": True,
            "risk_guardian_required": True,
            "local_quant_analysis": local_res,
            "external_ai_narrative": external_analysis or local_res["explanation"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def get_status(self) -> Dict[str, Any]:
        return {
            "hybrid_mode": "ACTIVE",
            "local_vps_ai_operational": True,
            "external_ai_provider": self.active_external_provider,
            "daily_budget_usd": self.daily_budget_usd,
            "daily_spend_usd": round(self.daily_spend_usd, 6),
            "timeout_seconds": self.external_timeout_seconds,
            "external_can_execute_trades": False,
            "external_can_bypass_risk_guardian": False,
            "providers": self.provider_health,
        }


hybrid_ai_engine = HybridAIEngine()
