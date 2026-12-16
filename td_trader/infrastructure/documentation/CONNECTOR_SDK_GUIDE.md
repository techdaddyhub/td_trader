# TD TRADER v3.0.0 — Connector Developer SDK Guide

**Copyright © 2026 TechDaddy. All rights reserved.**

TD TRADER is a **venue-independent, multi-exchange hybrid AI trading platform**. No single exchange, broker, asset class, or API controls the core engine. Every new exchange, broker, FIX gateway, MetaTrader bridge, or DEX is added as an independent adapter plugin.

---

## 1. Standard Connector Interface (19 Mandatory Methods)

Every connector subclasses `BaseVenueConnector` in `td_trader/exchange_engine/sdk/base.py`:

- **Session & Auth:** `connect()`, `authenticate()`, `disconnect()`, `healthCheck()`
- **Account & Balances:** `getAccount()`, `getBalances()`, `getFees()`
- **Markets & Normalization:** `getMarkets()`, `getInstruments()`, `getMarketData()`, `getOrderBook()`
- **Order Lifecycle & Reconciliation:** `getOpenOrders()`, `getPositions()`, `placeOrder()`, `modifyOrder()`, `cancelOrder()`, `getOrderStatus()`, `getTradeHistory()`
- **Capabilities:** `getCapabilities() -> CapabilitySet`

> **Strict Capability Rule:** Only implement methods actually supported by the venue. Unsupported features MUST raise `UnsupportedCapabilityError`. Never assume all exchanges share the same order types or precision rules.

---

## 2. Quickstart: Adding a New Venue Connector

1. Copy `td_trader/exchange_engine/sdk/template_connector.py` to `td_trader/exchange_engine/adapters/<venue>_adapter.py`.
2. Declare exact capabilities in `getCapabilities()` (`spot`, `margin`, `futures`, `perpetuals`, `options`, `market_orders`, `limit_orders`, `stop_orders`, `trailing_stops`, `leverage_controls`, `ws_market_data`, `transaction_simulation`, `on_chain_verification`, `restricted_regions`).
3. Ensure `requires_withdrawal_permission = False` and call `self.validate_least_privilege(...)` inside `authenticate()`.
4. Preserve raw exchange metadata inside `NormalizedInstrument.raw_exchange_info` alongside all 20 normalized fields.
5. Register the adapter in `td_trader/exchange_engine/registry.py`.
6. Run the **Connector Certification Suite** before production promotion:

```bash
PYTHONPATH=. python3 -m unittest td_trader/infrastructure/tests/test_universal_platform.py -v
```

---

## 3. Built-In Certified Adapters (v3.0.0)

| Venue ID | Market Category | Technology | Key Capabilities |
| :--- | :--- | :--- | :--- |
| `binance` | Crypto (Spot, Margin, Perpetuals) | CCXT / Native REST+WS | Market, Limit, Stop, Trailing, Leverage |
| `bybit` | Crypto (Spot, Perpetuals, Options) | CCXT / Native v5 REST | Market, Limit, Stop, Trailing, Options |
| `deriv` | Synthetics, Forex, Commodities | Deriv API v1 REST/OTP WS | Market, Multipliers, Live Public WS |
| `metatrader5` / `metatrader4` | Forex, Metals, Indices, CFDs | MT5 / MT4 EA Bridge | Market, Limit, Stop, Trailing, Modify |
| `fix_institutional` | Institutional Forex, Futures, Bonds | FIX 4.4 Gateway | Market, Limit, Stop, Modify |
| `alpaca_stocks` | US Equities & ETFs | Alpaca REST v2 | Market, Limit, Stop, Trailing, Reg-T Margin |
| `ibkr_futures` | Futures, Indices, Bonds, Commodities | IBKR Client Portal / FIX | Contract Specs, Initial/Maint Margin |
| `uniswap_v3_dex` | DeFi / EVM AMM Swaps | JSON-RPC + Aggregator | Pre-Trade `eth_call` Simulation + On-Chain Verification |
| `td_paper_universal` | All Asset Classes | Live-Feed Paper Simulator | Zero-Risk Paper Execution |

---

## 4. Safety, Security & Execution Invariants

- **Least Privilege:** API keys with withdrawal permissions are rejected immediately (`PermissionPolicyError`).
- **Non-Bypassable Risk Guardian:** External AI can NEVER directly execute trades or bypass the 15-gate Risk Guardian or Global Emergency Shutdown.
- **No Blind Retries After Timeout:** On any network timeout during `placeOrder()`, the execution engine persists `UNKNOWN_PENDING_RECONCILIATION` and queries `getOrderStatus()` before allowing any retry.
- **Multi-Currency Integrity:** Different account currencies are never summed into a single total without explicit FX conversion and disclosed reporting currency.
