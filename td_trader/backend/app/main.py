"""TD TRADER - Main ASGI Application
Production ASGI server with CORS, WebSockets, background scanner tasks, and API route routing.
"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.routing import Route, WebSocketRoute
from starlette.responses import JSONResponse

from td_trader.backend.app.core.config import settings
from td_trader.backend.app.models.entities import init_db
from td_trader.backend.app.models.universal_schema import init_universal_db
from td_trader.backend.app.api.universal_endpoints import build_universal_routes
from td_trader.ai_engine.market_scanner.scanner import ai_market_scanner
from td_trader.ai_engine.auto_trader.smart_autopilot import smart_autopilot_engine
from td_trader.backend.app.websocket.connection_manager import ws_manager
from td_trader.backend.app.api.endpoints import (
    register_user, login_user, get_current_user_profile,
    get_scanner_opportunities, trigger_scanner_refresh, get_live_quotes, get_ohlcv_data,
    voice_query_handler, get_voice_personalities, test_voice_announcement,
    get_risk_config, update_risk_config, execute_emergency_control,
    run_backtest_handler, compare_strategies_handler, list_available_strategies,
    list_trading_accounts, create_trading_account, toggle_auto_trading, authorize_live_account,
    get_portfolio_summary_handler, submit_order_handler, get_positions_handler, close_position_handler,
    verify_deriv_token_handler, list_deriv_instruments_handler, sync_deriv_market_data_handler,
    mt_bridge_heartbeat_handler, mt_bridge_confirm_handler, mt_bridge_status_handler,
    get_autopilot_status_handler, update_autopilot_config_handler, run_autopilot_cycle_handler,
    list_journal_entries, websocket_endpoint
)

async def root_status(request):
    return JSONResponse({
        "project": settings.PROJECT_NAME,
        "tagline": settings.TAGLINE,
        "version": settings.VERSION,
        "owner": settings.OWNER,
        "organization": settings.ORGANIZATION,
        "copyright": settings.COPYRIGHT,
        "status": "OPERATIONAL",
        "core_modules": [
            "1. Universal Multi-Exchange Integration Engine & SDK",
            "2. AI Multi-Market Scanner & Hybrid Local/External AI",
            "3. Independent Risk Guardian & Global Emergency Shutdown",
            "4. Venue-Independent Idempotent Execution Engine",
            "5. Isolated Multi-Exchange Backtester & Paper Trading",
            "6. Unified Multi-Currency Portfolio & Account Manager"
        ],
        "endpoints": {
            "api_prefix": settings.API_PREFIX,
            "websocket": "/ws"
        }
    })

routes = [
    # System Status
    Route("/", root_status, methods=["GET"]),
    Route("/health", root_status, methods=["GET"]),
    
    # Auth
    Route(f"{settings.API_PREFIX}/auth/register", register_user, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/auth/login", login_user, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/auth/me", get_current_user_profile, methods=["GET"]),
    
    # Module 1: AI Multi-Market Scanner
    Route(f"{settings.API_PREFIX}/scanner/opportunities", get_scanner_opportunities, methods=["GET"]),
    Route(f"{settings.API_PREFIX}/scanner/scan-now", trigger_scanner_refresh, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/scanner/quotes", get_live_quotes, methods=["GET"]),
    Route(f"{settings.API_PREFIX}/scanner/ohlcv/{{symbol}}", get_ohlcv_data, methods=["GET"]),
    
    # Module 2: TD AI Voice
    Route(f"{settings.API_PREFIX}/voice/query", voice_query_handler, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/voice/personalities", get_voice_personalities, methods=["GET"]),
    Route(f"{settings.API_PREFIX}/voice/test-announcement/{{type}}", test_voice_announcement, methods=["POST"]),
    
    # Module 3: Smart Risk Guardian
    Route(f"{settings.API_PREFIX}/risk/config/{{account_id:int}}", get_risk_config, methods=["GET"]),
    Route(f"{settings.API_PREFIX}/risk/config/{{account_id:int}}", update_risk_config, methods=["PUT"]),
    Route(f"{settings.API_PREFIX}/risk/emergency-action/{{account_id:int}}", execute_emergency_control, methods=["POST"]),
    
    # Module 4: AI Strategy Backtester
    Route(f"{settings.API_PREFIX}/backtest/run", run_backtest_handler, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/backtest/compare", compare_strategies_handler, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/backtest/strategies", list_available_strategies, methods=["GET"]),
    
    # Module 5: Multi-Account Manager & Trading
    Route(f"{settings.API_PREFIX}/accounts/", list_trading_accounts, methods=["GET"]),
    Route(f"{settings.API_PREFIX}/accounts/", create_trading_account, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/accounts/{{id:int}}/toggle-auto-trading", toggle_auto_trading, methods=["PUT"]),
    Route(f"{settings.API_PREFIX}/accounts/{{id:int}}/authorize-live", authorize_live_account, methods=["PUT"]),
    Route(f"{settings.API_PREFIX}/accounts/portfolio/summary", get_portfolio_summary_handler, methods=["GET"]),
    Route(f"{settings.API_PREFIX}/trading/execute", submit_order_handler, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/trading/positions/{{account_id:int}}", get_positions_handler, methods=["GET"]),
    Route(f"{settings.API_PREFIX}/trading/positions/close/{{position_id:int}}", close_position_handler, methods=["POST"]),
    
    # Trading Journal
    Route(f"{settings.API_PREFIX}/journal/", list_journal_entries, methods=["GET"]),

    # Deriv Broker Integration
    Route(f"{settings.API_PREFIX}/brokers/deriv/verify-token", verify_deriv_token_handler, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/brokers/deriv/instruments", list_deriv_instruments_handler, methods=["GET"]),
    Route(f"{settings.API_PREFIX}/brokers/deriv/sync-ticks", sync_deriv_market_data_handler, methods=["POST"]),

    # MetaTrader 4/5 Real EA Bridge Integration
    Route(f"{settings.API_PREFIX}/bridge/mt/heartbeat", mt_bridge_heartbeat_handler, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/bridge/mt/confirm", mt_bridge_confirm_handler, methods=["POST"]),
    Route(f"{settings.API_PREFIX}/bridge/status", mt_bridge_status_handler, methods=["GET"]),

    # Smart Auto-Pilot Autonomous Trading & Capital Shield
    Route(f"{settings.API_PREFIX}/autopilot/status", get_autopilot_status_handler, methods=["GET"]),
    Route(f"{settings.API_PREFIX}/autopilot/config", update_autopilot_config_handler, methods=["PUT"]),
    Route(f"{settings.API_PREFIX}/autopilot/run-cycle", run_autopilot_cycle_handler, methods=["POST"]),

    # WebSocket Real-Time Event Bus
    WebSocketRoute("/ws", websocket_endpoint),
    # Universal Multi-Exchange Hybrid AI Platform Endpoints (v3.0.0)
    *build_universal_routes(settings.API_PREFIX),
]

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
        allow_credentials=True
    )
]

logger = logging.getLogger("td_trader")


async def validation_exception_handler(request, exc: ValidationError):
    return JSONResponse(
        {"detail": "Invalid request payload", "errors": exc.errors()},
        status_code=422,
    )


async def unhandled_exception_handler(request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        {"detail": "Internal server error. Please retry shortly."},
        status_code=500,
    )


async def _autonomous_live_market_loop():
    """Continuous background engine: keeps market feeds live, updates signals, protects open positions & runs Smart Auto-Pilot."""
    interval_sec = max(5, int(os.getenv("TD_AUTOPILOT_INTERVAL_SEC", "15")))
    cycle_num = 0
    await asyncio.sleep(2)
    while True:
        try:
            cycle_num += 1
            sync_public = (cycle_num == 1) or (cycle_num % 3 == 0)
            result = await smart_autopilot_engine.run_cycle(
                advance_market=True,
                sync_public_prices=sync_public,
            )
            if ai_market_scanner.current_opportunities:
                await ws_manager.broadcast_event(
                    "NEW_MARKET_SIGNAL",
                    ai_market_scanner.current_opportunities[0].model_dump(mode="json"),
                )
            for trade in result.get("opened_trades", []):
                await ws_manager.broadcast_event("AUTOPILOT_TRADE_OPENED", trade)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Autonomous market loop cycle error: %s", exc)
        await asyncio.sleep(interval_sec)


@asynccontextmanager
async def lifespan(app):
    init_db()
    init_universal_db()
    # Initial fast scan
    await asyncio.to_thread(ai_market_scanner.scan_all_markets)
    bg_task = None
    if os.getenv("TD_DISABLE_BG_LOOP", "false").lower() != "true":
        bg_task = asyncio.create_task(_autonomous_live_market_loop())
    try:
        yield
    finally:
        if bg_task is not None:
            bg_task.cancel()
            try:
                await bg_task
            except asyncio.CancelledError:
                pass


app = Starlette(
    debug=os.getenv("TD_DEBUG", "false").lower() == "true",
    routes=routes,
    middleware=middleware,
    exception_handlers={
        ValidationError: validation_exception_handler,
        Exception: unhandled_exception_handler,
    },
    lifespan=lifespan
)


