"""TD TRADER v3.0.0 — Universal Multi-Exchange Hybrid AI Platform REST API Endpoints
Copyright (c) 2026 TechDaddy. All rights reserved.

Exposes the venue-independent connector registry, capability directory, certification suite,
universal instrument normalization, least-privilege multi-exchange accounts, multi-currency
unified dashboard, Hybrid AI status/analysis, independent Risk Guardian & Global Shutdown,
idempotent Universal Execution & Reconciliation, and isolated Universal Backtester.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, List
import uuid
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from td_trader.backend.app.core.config import settings
from td_trader.backend.app.core.security import encrypt_broker_credential
from td_trader.backend.app.models.entities import SessionLocal
from td_trader.backend.app.models.universal_schema import (
    ConnectedAccount,
    EncryptedCredential,
    RiskProfileRecord,
    UNIVERSAL_TABLE_COUNT,
    UniversalAuditLogRecord,
)
from td_trader.exchange_engine.normalization.models import (
    CurrencyConverter,
    NormalizedBalance,
    NormalizedOrderRequest,
    OrderSide,
    OrderType,
)
from td_trader.exchange_engine.registry import connector_registry
from td_trader.exchange_engine.sdk.base import BaseVenueConnector, PermissionPolicyError, RegionalRestrictionError
from td_trader.exchange_engine.execution.universal_execution import universal_execution_engine
from td_trader.ai_engine.hybrid_ai.hybrid_engine import hybrid_ai_engine
from td_trader.ai_engine.market_scanner.universal_scanner import universal_ai_scanner
from td_trader.ai_engine.risk_engine.universal_risk_guardian import universal_risk_guardian
from td_trader.backtesting.simulation.universal_backtester import universal_backtester


# 1. CONNECTOR REGISTRY & CAPABILITY DIRECTORY
async def list_universal_connectors(request: Request):
    asset_class = request.query_params.get("asset_class")
    region = request.query_params.get("region")
    caps = connector_registry.list_capabilities(asset_class=asset_class, region=region)
    return JSONResponse({
        "platform": "TD TRADER Universal Multi-Exchange Hybrid AI Platform",
        "version": settings.VERSION,
        "universal_db_tables": UNIVERSAL_TABLE_COUNT,
        "total_connectors": len(caps),
        "connectors": caps,
    })


async def certify_universal_connectors(request: Request):
    try:
        data = await request.json() if await request.body() else {}
    except Exception:
        data = {}
    venue_id = data.get("venue_id")
    if venue_id:
        try:
            report = await connector_registry.certify_connector(str(venue_id))
            return JSONResponse(report)
        except KeyError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=404)
    summary = await connector_registry.certify_all()
    return JSONResponse(summary)


# 2. UNIVERSAL INSTRUMENT NORMALIZATION CATALOG
async def list_universal_instruments(request: Request):
    exchange_id = request.query_params.get("exchange")
    asset_class = request.query_params.get("asset_class")
    symbol_q = (request.query_params.get("symbol") or "").upper()
    items = await connector_registry.get_all_normalized_instruments(
        exchange_id=exchange_id,
        asset_class=asset_class,
    )
    if symbol_q:
        items = [i for i in items if symbol_q in i.trading_symbol.upper() or symbol_q in i.instrument_id.upper()]
    return JSONResponse({
        "count": len(items),
        "instruments": [i.model_dump(mode="json") for i in items],
    })


# 3. LEAST-PRIVILEGE MULTI-EXCHANGE ACCOUNT MANAGEMENT
async def list_universal_accounts(request: Request):
    db = SessionLocal()
    try:
        rows = db.query(ConnectedAccount).order_by(ConnectedAccount.created_at.desc()).all()
        return JSONResponse([
            {
                "id": r.id,
                "venue_code": r.venue_code,
                "account_label": r.account_label,
                "external_account_id": r.external_account_id,
                "environment": r.environment,
                "base_currency": r.base_currency,
                "is_auto_trading_enabled": r.is_auto_trading_enabled,
                "is_live_authorized": r.is_live_authorized,
                "connection_status": r.connection_status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ])
    finally:
        db.close()


async def connect_universal_account(request: Request):
    data = await request.json()
    venue_code = str(data.get("venue_code", "")).strip()
    account_label = str(data.get("account_label") or f"{venue_code} account").strip()
    external_id = str(data.get("external_account_id") or "acct-01").strip()
    environment = str(data.get("environment", "SANDBOX")).upper()
    base_currency = str(data.get("base_currency", "USD")).upper()
    permissions = data.get("permissions") or ["read", "trade"]
    region = data.get("region")
    credentials = data.get("credentials") or {}

    try:
        conn = connector_registry.get_connector(
            venue_code,
            credentials={**credentials, "permissions": permissions},
            sandbox=(environment != "LIVE"),
        )
        conn.check_region_allowed(region)
        BaseVenueConnector.validate_least_privilege(permissions, venue_id=venue_code)
        await conn.connect()
        auth_res = await conn.authenticate()
    except (KeyError, PermissionPolicyError, RegionalRestrictionError) as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"detail": f"Connection/Auth failed: {exc}"}, status_code=400)

    db = SessionLocal()
    try:
        acct = ConnectedAccount(
            user_id=str(data.get("user_id", "1")),
            venue_code=venue_code,
            account_label=account_label,
            external_account_id=external_id,
            environment=environment,
            base_currency=base_currency,
            is_auto_trading_enabled=bool(data.get("is_auto_trading_enabled", environment != "LIVE")),
            is_live_authorized=bool(data.get("is_live_authorized", False)),
            connection_status="CONNECTED",
        )
        db.add(acct)
        db.commit()
        db.refresh(acct)

        enc = EncryptedCredential(
            account_id=acct.id,
            auth_method=str(data.get("auth_method", "API_KEY")),
            ciphertext_payload=encrypt_broker_credential(json.dumps(credentials)),
            permissions_json=json.dumps(permissions),
            has_withdrawal_permission=False,
        )
        db.add(enc)

        rp = RiskProfileRecord(account_id=acct.id)
        db.add(rp)

        audit = UniversalAuditLogRecord(
            actor=f"user:{acct.user_id}",
            account_id=acct.id,
            exchange_code=venue_code,
            event_type="ACCOUNT_CONNECTED",
            action="CONNECT_EXCHANGE_ACCOUNT",
            details_json=json.dumps({"environment": environment, "least_privilege_verified": True}),
        )
        db.add(audit)
        db.commit()

        return JSONResponse({
            "id": acct.id,
            "venue_code": venue_code,
            "account_label": account_label,
            "environment": environment,
            "base_currency": base_currency,
            "auth_result": auth_res,
            "withdrawal_permission_blocked": True,
            "status": "CONNECTED",
        })
    finally:
        db.close()


async def revoke_universal_account(request: Request):
    acct_id = request.path_params["account_id"]
    db = SessionLocal()
    try:
        acct = db.query(ConnectedAccount).filter(ConnectedAccount.id == acct_id).first()
        if not acct:
            return JSONResponse({"detail": "Connected account not found"}, status_code=404)
        acct.connection_status = "REVOKED"
        acct.is_auto_trading_enabled = False
        acct.is_live_authorized = False
        cred = db.query(EncryptedCredential).filter(EncryptedCredential.account_id == acct_id).first()
        if cred:
            cred.ciphertext_payload = "REVOKED"
            cred.revoked_at = datetime.now(timezone.utc)
        db.add(UniversalAuditLogRecord(
            account_id=acct_id,
            exchange_code=acct.venue_code,
            event_type="CREDENTIALS_REVOKED",
            action="REVOKE_ACCOUNT",
            details_json=json.dumps({"revoked": True}),
        ))
        db.commit()
        return JSONResponse({"id": acct_id, "status": "REVOKED", "credentials_wiped": True})
    finally:
        db.close()


# 4. UNIFIED MULTI-EXCHANGE DASHBOARD (WITH EXPLICIT MULTI-CURRENCY FX CONVERSION)
async def get_universal_dashboard(request: Request):
    reporting_currency = (request.query_params.get("reporting_currency") or "USD").upper()
    filter_exchange = request.query_params.get("exchange")
    filter_asset_class = request.query_params.get("asset_class")
    filter_strategy = request.query_params.get("strategy")

    caps = connector_registry.list_capabilities(asset_class=filter_asset_class)
    if filter_exchange:
        caps = [c for c in caps if c["venue_id"] == filter_exchange]

    # Collect segregated multi-currency balances across active venues
    all_balances: List[NormalizedBalance] = []
    venue_health: List[Dict[str, Any]] = []
    for c in caps:
        vid = c["venue_id"]
        conn = connector_registry.get_connector(vid)
        try:
            bals = await conn.getBalances()
            all_balances.extend(bals)
            venue_health.append({"venue_id": vid, "display_name": c["display_name"], "status": "HEALTHY", "certified": c["certified"]})
        except Exception as exc:
            venue_health.append({"venue_id": vid, "display_name": c["display_name"], "status": "DEGRADED", "error": str(exc)})

    portfolio_fx = CurrencyConverter.aggregate_balances(all_balances, reporting_currency=reporting_currency)
    orders = universal_execution_engine.list_orders(exchange_id=filter_exchange, strategy_id=filter_strategy)

    return JSONResponse({
        "platform": "TD TRADER Universal Multi-Exchange Hybrid AI Platform",
        "version": settings.VERSION,
        "filters": {
            "reporting_currency": reporting_currency,
            "exchange": filter_exchange,
            "asset_class": filter_asset_class,
            "strategy": filter_strategy,
        },
        "portfolio": portfolio_fx,
        "connected_venues_count": len(caps),
        "venue_health": venue_health,
        "recent_orders": orders[-25:],
        "risk_guardian": universal_risk_guardian.get_status(),
        "hybrid_ai": hybrid_ai_engine.get_status(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


# 5. UNIVERSAL AI SCANNER & HYBRID AI
async def scan_universal_signals(request: Request):
    exchange_id = request.query_params.get("exchange")
    asset_class = request.query_params.get("asset_class")
    timeframe = request.query_params.get("timeframe", "H1")
    strategy = request.query_params.get("strategy", "Hybrid_MultiFactor_Confluence")
    signals = await universal_ai_scanner.scan_connected_markets(
        exchange_id=exchange_id,
        asset_class=asset_class,
        timeframe=timeframe,
        strategy=strategy,
    )
    return JSONResponse({
        "count": len(signals),
        "disclaimer": "AI confidence scores are analytical metrics only and never guarantee profit.",
        "signals": signals,
    })


async def get_hybrid_ai_status(request: Request):
    return JSONResponse(hybrid_ai_engine.get_status())


async def run_hybrid_ai_analysis(request: Request):
    data = await request.json()
    symbol = str(data.get("symbol", "BTC/USDT"))
    prompt = str(data.get("prompt", "Analyze market structure and volatility risk."))
    prefer_external = bool(data.get("prefer_external", True))
    res = await hybrid_ai_engine.analyze_with_hybrid_ai(
        symbol=symbol,
        market_context=data.get("market_context") or {"timeframe": data.get("timeframe", "H1")},
        prompt=prompt,
        prefer_external=prefer_external,
    )
    return JSONResponse(res)


# 6. INDEPENDENT RISK GUARDIAN & GLOBAL EMERGENCY SHUTDOWN
async def get_universal_risk_status(request: Request):
    return JSONResponse(universal_risk_guardian.get_status())


async def toggle_global_emergency_shutdown(request: Request):
    data = await request.json()
    enabled = bool(data.get("enabled", True))
    reason = str(data.get("reason", "User-triggered Emergency Global Trading Shutdown"))
    status = universal_risk_guardian.set_global_shutdown(enabled=enabled, reason=reason)
    return JSONResponse(status)


# 7. UNIVERSAL EXECUTION ENGINE & TIMEOUT RECONCILIATION
async def execute_universal_order(request: Request):
    data = await request.json()
    try:
        order_req = NormalizedOrderRequest(
            idempotency_key=str(data.get("idempotency_key") or uuid.uuid4()),
            account_id=str(data.get("account_id", "acct-sandbox-01")),
            exchange_id=str(data["exchange_id"]),
            instrument_id=str(data.get("instrument_id") or ""),
            trading_symbol=str(data["trading_symbol"]),
            side=OrderSide(str(data["side"]).upper()),
            order_type=OrderType(str(data.get("order_type", "MARKET")).upper()),
            quantity=float(data["quantity"]),
            price=float(data["price"]) if data.get("price") is not None else None,
            stop_loss=float(data["stop_loss"]) if data.get("stop_loss") is not None else None,
            take_profit=float(data["take_profit"]) if data.get("take_profit") is not None else None,
            leverage=float(data["leverage"]) if data.get("leverage") is not None else None,
            strategy_id=data.get("strategy_id"),
            signal_id=data.get("signal_id"),
        )
        res = await universal_execution_engine.execute_order(
            order=order_req,
            sandbox=bool(data.get("sandbox", True)),
            quote_age_seconds=float(data.get("quote_age_seconds", 0.5)),
        )
        return JSONResponse(res)
    except Exception as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)


async def reconcile_universal_order(request: Request):
    order_id = request.path_params["order_id"]
    try:
        res = await universal_execution_engine.reconcile_order(order_id)
        return JSONResponse(res)
    except KeyError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=404)


# 8. ISOLATED UNIVERSAL BACKTESTER
async def run_universal_backtest(request: Request):
    data = await request.json()
    res = universal_backtester.run(
        exchange_id=str(data.get("exchange_id", "binance")),
        asset_class=str(data.get("asset_class", "CRYPTO")),
        symbol=str(data.get("symbol", "BTC/USDT")),
        strategy=str(data.get("strategy", "MA_Crossover")),
        timeframe=str(data.get("timeframe", "H1")),
        initial_capital=float(data.get("initial_capital", 10000.0)),
        bars=int(data.get("bars", 240)),
        taker_fee_bps=float(data.get("taker_fee_bps", 5.0)),
        slippage_bps=float(data.get("slippage_bps", 2.0)),
        funding_rate_8h_bps=float(data.get("funding_rate_8h_bps", 1.0)),
        contract_size=float(data.get("contract_size", 1.0)),
        risk_per_trade_pct=float(data.get("risk_per_trade_pct", 1.0)),
    )
    return JSONResponse(res)


def build_universal_routes(api_prefix: str = settings.API_PREFIX) -> List[Route]:
    p = f"{api_prefix}/universal"
    return [
        Route(f"{p}/connectors", list_universal_connectors, methods=["GET"]),
        Route(f"{p}/connectors/certify", certify_universal_connectors, methods=["POST"]),
        Route(f"{p}/instruments", list_universal_instruments, methods=["GET"]),
        Route(f"{p}/accounts", list_universal_accounts, methods=["GET"]),
        Route(f"{p}/accounts/connect", connect_universal_account, methods=["POST"]),
        Route(f"{p}/accounts/{{account_id}}/revoke", revoke_universal_account, methods=["DELETE"]),
        Route(f"{p}/dashboard", get_universal_dashboard, methods=["GET"]),
        Route(f"{p}/scanner/signals", scan_universal_signals, methods=["GET"]),
        Route(f"{p}/ai/status", get_hybrid_ai_status, methods=["GET"]),
        Route(f"{p}/ai/analyze", run_hybrid_ai_analysis, methods=["POST"]),
        Route(f"{p}/risk/status", get_universal_risk_status, methods=["GET"]),
        Route(f"{p}/risk/global-shutdown", toggle_global_emergency_shutdown, methods=["POST"]),
        Route(f"{p}/orders/execute", execute_universal_order, methods=["POST"]),
        Route(f"{p}/orders/{{order_id}}/reconcile", reconcile_universal_order, methods=["POST"]),
        Route(f"{p}/backtest/run", run_universal_backtest, methods=["POST"]),
    ]
