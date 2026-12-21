"""TD TRADER v3.0.0 — Universal Multi-Exchange Platform & Connector Certification Test Suite
Copyright (c) 2026 TechDaddy. All rights reserved.

Verifies all 10 pluggable venue adapters, Connector Certification Suite, 28-table UUID schema,
universal instrument normalization, multi-currency FX conversion, Hybrid AI local fallback,
Universal AI Scanner, 15-gate Risk Guardian + Global Shutdown, Idempotent Execution + Timeout
Reconciliation (no blind retries), and Isolated Look-Ahead-Free Backtester.
"""

import asyncio
import os
import sys
import unittest
from unittest.mock import AsyncMock, patch
import uuid

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

from starlette.testclient import TestClient
from td_trader.backend.app.main import app
from td_trader.backend.app.models.entities import init_db
from td_trader.backend.app.models.universal_schema import (
    UNIVERSAL_TABLE_COUNT,
    init_universal_db,
)
from td_trader.exchange_engine.normalization.models import (
    CurrencyConverter,
    NormalizedBalance,
    NormalizedOrderRequest,
    OrderSide,
    OrderState,
    OrderType,
)
from td_trader.exchange_engine.registry import connector_registry
from td_trader.exchange_engine.sdk.base import UnknownOrderStateError
from td_trader.exchange_engine.execution.universal_execution import universal_execution_engine
from td_trader.ai_engine.risk_engine.universal_risk_guardian import universal_risk_guardian


class UniversalMultiExchangePlatformTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        init_universal_db()
        cls.client = TestClient(app)

    def tearDown(self):
        # Always reset global shutdown after each test
        universal_risk_guardian.set_global_shutdown(False)

    def test_01_28_table_universal_database_schema(self):
        self.assertEqual(UNIVERSAL_TABLE_COUNT, 28, "Universal DB schema must define all 28 required tables")

    def test_02_certify_all_10_venue_connectors(self):
        res = self.client.post("/api/v1/universal/connectors/certify", json={})
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertTrue(data["all_certified"], f"Certification failures: {data}")
        self.assertGreaterEqual(data["certified_count"], 10)
        for vid in [
            "binance",
            "bybit",
            "deriv",
            "metatrader5",
            "metatrader4",
            "fix_institutional",
            "alpaca_stocks",
            "ibkr_futures",
            "uniswap_v3_dex",
            "td_paper_universal",
        ]:
            self.assertIn(vid, data["reports"])
            self.assertTrue(data["reports"][vid]["certified"], f"{vid} failed certification")

    def test_03_instrument_normalization_and_regional_filtering(self):
        res = self.client.get("/api/v1/universal/instruments")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertGreater(data["count"], 10)
        first = data["instruments"][0]
        for key in [
            "exchange_id",
            "instrument_id",
            "trading_symbol",
            "base_currency",
            "quote_currency",
            "asset_class",
            "contract_type",
            "contract_size",
            "tick_size",
            "lot_size",
            "price_precision",
            "quantity_precision",
            "raw_exchange_info",
        ]:
            self.assertIn(key, first)

        # Verify regional compliance flagging (Binance unavailable in US)
        reg = self.client.get("/api/v1/universal/connectors?region=US").json()
        binance_cap = next(c for c in reg["connectors"] if c["venue_id"] == "binance")
        self.assertFalse(binance_cap["available_in_region"])

    def test_04_least_privilege_blocks_withdrawal_keys(self):
        bad = self.client.post(
            "/api/v1/universal/accounts/connect",
            json={
                "venue_code": "binance",
                "account_label": "Bad Withdraw Key",
                "external_account_id": "BIN-999",
                "environment": "SANDBOX",
                "permissions": ["read", "trade", "withdraw"],
                "credentials": {"api_key": "k", "api_secret": "s"},
            },
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIn("withdrawal", bad.text.lower())

        # Valid read+trade key succeeds and can be revoked
        ok = self.client.post(
            "/api/v1/universal/accounts/connect",
            json={
                "venue_code": "bybit",
                "account_label": "Bybit Sandbox",
                "external_account_id": "BYB-101",
                "environment": "SANDBOX",
                "permissions": ["read", "trade"],
                "credentials": {"api_key": "k", "api_secret": "s"},
            },
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        acct_id = ok.json()["id"]
        self.assertTrue(ok.json()["withdrawal_permission_blocked"])

        rev = self.client.delete(f"/api/v1/universal/accounts/{acct_id}/revoke")
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(rev.json()["status"], "REVOKED")

    def test_05_multi_currency_fx_dashboard_never_blindly_sums(self):
        bals = [
            NormalizedBalance(currency="USD", total=1000.0, free=1000.0, exchange_id="alpaca_stocks", account_id="a1"),
            NormalizedBalance(currency="EUR", total=1000.0, free=1000.0, exchange_id="metatrader5", account_id="a2"),
        ]
        agg = CurrencyConverter.aggregate_balances(bals, reporting_currency="USD")
        self.assertEqual(agg["reporting_currency"], "USD")
        # 1000 USD + 1000 EUR (~1085 USD) != 2000 (blind sum would be wrong!)
        self.assertGreater(agg["total_in_reporting_currency"], 2000.0)
        self.assertEqual(len(agg["currency_breakdown"]), 2)

        dash = self.client.get("/api/v1/universal/dashboard?reporting_currency=EUR")
        self.assertEqual(dash.status_code, 200, dash.text)
        self.assertEqual(dash.json()["portfolio"]["reporting_currency"], "EUR")

    def test_06_hybrid_ai_local_fallback_and_scanner_tags(self):
        ai_res = self.client.post(
            "/api/v1/universal/ai/analyze",
            json={"symbol": "BTC/USDT", "prompt": "Check volatility and trend", "prefer_external": True},
        )
        self.assertEqual(ai_res.status_code, 200)
        adata = ai_res.json()
        self.assertTrue(adata["direct_execution_blocked"])
        self.assertTrue(adata["risk_guardian_required"])
        self.assertFalse(adata["local_quant_analysis"]["is_profit_guarantee"])

        scan_res = self.client.get("/api/v1/universal/scanner/signals?timeframe=H1")
        self.assertEqual(scan_res.status_code, 200)
        sdata = scan_res.json()
        self.assertGreater(sdata["count"], 0)
        sig = sdata["signals"][0]
        for field in ["exchange", "broker", "market", "instrument", "strategy", "timeframe", "generated_at", "expires_at", "confidence", "risk_parameters"]:
            self.assertIn(field, sig)

    def test_07_risk_guardian_global_shutdown_and_stale_price_block(self):
        # Activate Global Emergency Shutdown
        shut = self.client.post(
            "/api/v1/universal/risk/global-shutdown",
            json={"enabled": True, "reason": "Emergency drill"},
        )
        self.assertEqual(shut.status_code, 200)
        self.assertTrue(shut.json()["global_emergency_shutdown"])

        blocked = self.client.post(
            "/api/v1/universal/orders/execute",
            json={
                "account_id": "acct-risk-test",
                "exchange_id": "binance",
                "trading_symbol": "BTC/USDT",
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": 0.01,
            },
        )
        self.assertEqual(blocked.status_code, 200)
        self.assertEqual(blocked.json()["order"]["state"], "REJECTED")
        self.assertIn("GLOBAL_SHUTDOWN", blocked.json()["order"]["error_message"])

        # Lift shutdown and test stale-price gate rejection
        universal_risk_guardian.set_global_shutdown(False)
        stale = self.client.post(
            "/api/v1/universal/orders/execute",
            json={
                "account_id": "acct-risk-test",
                "exchange_id": "binance",
                "trading_symbol": "BTC/USDT",
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": 0.01,
                "quote_age_seconds": 120.0,
            },
        )
        self.assertEqual(stale.status_code, 200)
        self.assertEqual(stale.json()["order"]["state"], "REJECTED")
        self.assertIn("STALE_PRICE", stale.json()["order"]["error_message"])

    def test_08_idempotency_and_timeout_reconciliation_no_blind_retry(self):
        idem_key = f"idem-{uuid.uuid4().hex[:10]}"
        payload = {
            "idempotency_key": idem_key,
            "account_id": "acct-exec-test",
            "exchange_id": "alpaca_stocks",
            "trading_symbol": "AAPL",
            "side": "BUY",
            "order_type": "MARKET",
            "quantity": 2.0,
            "strategy_id": "MA_Crossover",
        }
        r1 = self.client.post("/api/v1/universal/orders/execute", json=payload)
        self.assertEqual(r1.status_code, 200, r1.text)
        self.assertEqual(r1.json()["order"]["state"], "FILLED")
        self.assertFalse(r1.json()["idempotent_replay"])

        # Second submission with same idempotency_key MUST replay, never double-fill!
        r2 = self.client.post("/api/v1/universal/orders/execute", json=payload)
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["idempotent_replay"])
        self.assertEqual(r1.json()["order"]["venue_order_id"], r2.json()["order"]["venue_order_id"])

        # Timeout must transition to UNKNOWN_PENDING_RECONCILIATION rather than blindly retrying
        timeout_idem = f"timeout-{uuid.uuid4().hex[:10]}"
        binance_conn = connector_registry.get_connector("binance")
        with patch.object(
            binance_conn,
            "placeOrder",
            new=AsyncMock(side_effect=UnknownOrderStateError("Socket timed out", venue_id="binance", idempotency_key=timeout_idem)),
        ):
            res_timeout = asyncio.run(
                universal_execution_engine.execute_order(
                    NormalizedOrderRequest(
                        idempotency_key=timeout_idem,
                        account_id="acct-exec-test",
                        exchange_id="binance",
                        instrument_id="binance:SPOT:BTC/USDT",
                        trading_symbol="BTC/USDT",
                        side=OrderSide.BUY,
                        order_type=OrderType.MARKET,
                        quantity=0.01,
                    )
                )
            )
            self.assertTrue(res_timeout["reconciliation_required"])
            self.assertEqual(res_timeout["order"]["state"], OrderState.UNKNOWN_PENDING_RECONCILIATION.value)

    def test_09_isolated_universal_backtester(self):
        bt = self.client.post(
            "/api/v1/universal/backtest/run",
            json={
                "exchange_id": "bybit",
                "asset_class": "CRYPTO",
                "symbol": "BTC/USDT:USDT",
                "strategy": "MA_Crossover",
                "timeframe": "H1",
                "initial_capital": 10000.0,
                "bars": 180,
                "taker_fee_bps": 5.5,
                "slippage_bps": 2.0,
                "funding_rate_8h_bps": 1.0,
            },
        )
        self.assertEqual(bt.status_code, 200, bt.text)
        bdata = bt.json()
        self.assertTrue(bdata["look_ahead_bias_prevented"])
        self.assertTrue(bdata["isolated_execution"])
        self.assertGreater(bdata["total_trades"], 0)
        self.assertGreater(bdata["total_fees_and_funding_usd"], 0.0)

    def test_10_live_signals_and_smart_autopilot_protection(self):
        from td_trader.ai_engine.market_scanner.market_data_feed import market_data_feed
        from td_trader.ai_engine.auto_trader.smart_autopilot import smart_autopilot_engine
        from td_trader.backend.app.models.entities import SessionLocal, Position

        # 1. Market quotes evolve dynamically (never frozen/stagnant)
        before_bid = market_data_feed.get_latest_quote("EURUSD")["bid"]
        market_data_feed.advance_live_ticks(roll_candle=True)
        after_bid = market_data_feed.get_latest_quote("EURUSD")["bid"]
        self.assertNotEqual(before_bid, after_bid)

        # 2. Switch flexible profile & verify status endpoint
        cfg_res = self.client.put(
            "/api/v1/autopilot/config",
            json={"profile": "ACTIVE", "enabled": True, "cooldown_minutes": 0},
        )
        self.assertEqual(cfg_res.status_code, 200, cfg_res.text)
        self.assertEqual(cfg_res.json()["profile"], "ACTIVE")

        # 3. Run autonomous cycle -> verifies Smart Auto-Pilot opens a Risk-Guarded trade on default PAPER-1001
        cycle_res = self.client.post(
            "/api/v1/autopilot/run-cycle",
            json={"sync_public_prices": False},
        )
        self.assertEqual(cycle_res.status_code, 200, cycle_res.text)
        cdata = cycle_res.json()
        self.assertGreater(cdata["opportunities_found"], 0)

        # Ensure at least one trade opens across up to 3 cycles if first cycle had no high-score setup
        opened = list(cdata["opened_trades"])
        for _ in range(3):
            if opened:
                break
            r = self.client.post("/api/v1/autopilot/run-cycle", json={"sync_public_prices": False})
            opened.extend(r.json().get("opened_trades", []))
        self.assertGreaterEqual(len(opened), 1, "Smart Auto-Pilot should open a protected paper trade automatically")

        # 4. Simulate favorable +2R price move and confirm Breakeven Shield + Trailing Stop locks profit!
        first_trade = opened[0]
        sym = first_trade["instrument"]
        direction = first_trade["direction"]
        entry = first_trade["entry_price"]
        orig_sl = first_trade["stop_loss"]
        risk_dist = abs(entry - orig_sl)
        favorable_px = entry + (risk_dist * 1.8) if direction == "BUY" else entry - (risk_dist * 1.8)
        market_data_feed.update_tick(sym, bid=favorable_px, ask=favorable_px)

        db = SessionLocal()
        try:
            prot = smart_autopilot_engine.protect_open_positions(db)
            self.assertGreaterEqual(prot["breakeven_moves"], 1)
            pos = db.query(Position).filter(Position.position_ticket == first_trade["ticket"]).first()
            if pos and pos.status == "OPEN":
                if direction == "BUY":
                    self.assertGreater(pos.stop_loss, entry, "BUY SL must lock above entry at breakeven+")
                else:
                    self.assertLess(pos.stop_loss, entry, "SELL SL must lock below entry at breakeven+")
        finally:
            db.close()

        # Reset profile back to BALANCED default
        self.client.put("/api/v1/autopilot/config", json={"profile": "BALANCED", "enabled": True})


if __name__ == "__main__":
    unittest.main()
