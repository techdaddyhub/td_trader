"""TD TRADER — Smart Flexible Autonomous Trading & Capital Protection Engine
Copyright (c) 2026 TechDaddy. All rights reserved.

Automatically evaluates live AI scanner setups, validates every trade through the
16-gate Smart Risk Guardian + Universal Global Shutdown, applies adaptive drawdown
position throttling, and actively protects open positions with:
  1. Automatic Breakeven Shield (locks SL at entry + buffer once profit hits trigger R)
  2. Dynamic Profit-Locking Trailing Stop (trails SL behind price to secure gains)
  3. Anti-Loss Drawdown Throttling (scales down risk after consecutive losses)
  4. Duplicate-Symbol & Cooldown Protection (prevents over-trading / stacking)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import asyncio
import logging

from td_trader.backend.app.models.entities import (
    SessionLocal,
    TradingAccount,
    RiskConfiguration,
    Position,
)
from td_trader.backend.app.schemas.schemas import OrderSubmitRequest
from td_trader.ai_engine.market_scanner.market_data_feed import (
    market_data_feed,
    INSTRUMENT_CATALOG,
    get_pip_value_per_lot,
)
from td_trader.ai_engine.market_scanner.scanner import ai_market_scanner
from td_trader.ai_engine.risk_engine.risk_guardian import smart_risk_guardian
from td_trader.ai_engine.risk_engine.universal_risk_guardian import universal_risk_guardian
from td_trader.backend.app.services.paper_trading_service import paper_trading_engine
from td_trader.metatrader_bridge.execution.execution_service import order_execution_service
from td_trader.metatrader_bridge.connectors.bridge_connector import bridge_connector

logger = logging.getLogger("td_trader.autopilot")

AUTOPILOT_PROFILES: Dict[str, Dict[str, Any]] = {
    "CONSERVATIVE": {
        "label": "Capital Shield (Conservative)",
        "description": "Strictest capital protection: high AI confluence (75+), tiny 0.5% risk, fast breakeven lock at +0.8R.",
        "min_confluence_score": 75.0,
        "min_risk_reward": 1.8,
        "risk_per_trade_pct": 0.5,
        "max_open_trades": 2,
        "breakeven_shield": True,
        "breakeven_trigger_r": 0.8,
        "trailing_stop": True,
        "trailing_stop_trigger_r": 1.2,
        "trailing_distance_r": 0.5,
        "cooldown_minutes": 10,
    },
    "BALANCED": {
        "label": "Smart Adaptive (Balanced)",
        "description": "Balanced smart automation: 68+ AI confluence, 1.0% adaptive risk, automatic breakeven (+1.0R) & trailing profit lock.",
        "min_confluence_score": 68.0,
        "min_risk_reward": 1.5,
        "risk_per_trade_pct": 1.0,
        "max_open_trades": 3,
        "breakeven_shield": True,
        "breakeven_trigger_r": 1.0,
        "trailing_stop": True,
        "trailing_stop_trigger_r": 1.4,
        "trailing_distance_r": 0.6,
        "cooldown_minutes": 4,
    },
    "ACTIVE": {
        "label": "Dynamic Scalper (Active)",
        "description": "More frequent flexible entries (62+ AI score), 1.5% risk cap, tight +0.7R breakeven & fast trailing stop.",
        "min_confluence_score": 62.0,
        "min_risk_reward": 1.3,
        "risk_per_trade_pct": 1.5,
        "max_open_trades": 4,
        "breakeven_shield": True,
        "breakeven_trigger_r": 0.7,
        "trailing_stop": True,
        "trailing_stop_trigger_r": 1.0,
        "trailing_distance_r": 0.45,
        "cooldown_minutes": 2,
    },
}


class SmartAutoPilotEngine:
    """Autonomous, flexible, capital-protecting trade execution & position shield engine."""

    def __init__(self):
        self.enabled: bool = True
        self.profile: str = "BALANCED"
        self.config: Dict[str, Any] = dict(AUTOPILOT_PROFILES["BALANCED"])
        self.allowed_categories: List[str] = ["ALL"]
        self.symbol_cooldowns: Dict[str, datetime] = {}
        self.initial_risk_distance: Dict[str, float] = {}
        self.breakeven_locked_tickets: set[str] = set()
        self.recent_actions: List[Dict[str, Any]] = []
        self.cycles_run: int = 0
        self.total_auto_trades_opened: int = 0
        self.total_breakeven_locks: int = 0
        self.total_trailing_moves: int = 0
        self.last_cycle_at: Optional[datetime] = None

    def _log_action(self, action_type: str, summary: str, details: Optional[Dict[str, Any]] = None):
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "type": action_type,
            "summary": summary,
            "details": details or {},
        }
        self.recent_actions.insert(0, entry)
        self.recent_actions = self.recent_actions[:50]

    def update_config(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Flexibly switch protection profile or tune individual safety parameters."""
        if "profile" in payload and payload["profile"]:
            prof = str(payload["profile"]).upper()
            if prof not in AUTOPILOT_PROFILES:
                raise ValueError(f"Unknown profile '{prof}'. Choose from: {list(AUTOPILOT_PROFILES.keys())}")
            self.profile = prof
            self.config = dict(AUTOPILOT_PROFILES[prof])

        if "enabled" in payload and payload["enabled"] is not None:
            self.enabled = bool(payload["enabled"])

        numeric_bounds = {
            "min_confluence_score": (55.0, 95.0),
            "min_risk_reward": (1.0, 5.0),
            "risk_per_trade_pct": (0.1, 3.0),
            "max_open_trades": (1, 8),
            "breakeven_trigger_r": (0.4, 3.0),
            "trailing_stop_trigger_r": (0.6, 4.0),
            "trailing_distance_r": (0.25, 2.0),
            "cooldown_minutes": (0, 120),
        }
        for key, (lo, hi) in numeric_bounds.items():
            if key in payload and payload[key] is not None:
                val = float(payload[key])
                val = max(lo, min(hi, val))
                self.config[key] = int(val) if key in ("max_open_trades", "cooldown_minutes") else round(val, 2)

        for bkey in ("breakeven_shield", "trailing_stop"):
            if bkey in payload and payload[bkey] is not None:
                self.config[bkey] = bool(payload[bkey])

        if "allowed_categories" in payload and isinstance(payload["allowed_categories"], list) and payload["allowed_categories"]:
            self.allowed_categories = [str(c).upper() for c in payload["allowed_categories"]]

        self._log_action(
            "CONFIG_UPDATED",
            f"Auto-Pilot {'ENABLED' if self.enabled else 'PAUSED'} | Profile: {self.profile} (min score {self.config['min_confluence_score']}, risk {self.config['risk_per_trade_pct']}%)",
        )
        return self.get_status()

    def protect_open_positions(self, db_session) -> Dict[str, Any]:
        """Mark-to-market all open positions and apply Breakeven Shield + Trailing Stop Profit Lock."""
        open_positions = db_session.query(Position).filter(Position.status == "OPEN").all()
        breakeven_moves = 0
        trailing_moves = 0
        closed_count = 0

        # Track accounts needing summary refresh
        touched_account_ids = set()

        for pos in open_positions:
            quote = market_data_feed.get_latest_quote(pos.instrument)
            if not quote:
                continue

            meta = INSTRUMENT_CATALOG.get(pos.instrument, {"pip_size": 0.0001, "digits": 5, "category": "FOREX"})
            digits = meta["digits"]
            pip_size = meta["pip_size"]
            pip_factor = get_pip_value_per_lot(pos.instrument, default_other=1.0)
            touched_account_ids.add(pos.account_id)

            curr_price = quote["bid"] if pos.direction == "BUY" else quote["ask"]
            pos.current_price = round(curr_price, digits)

            # Calculate live floating PnL
            if pos.direction == "BUY":
                pips = (curr_price - pos.open_price) / pip_size
            else:
                pips = (pos.open_price - curr_price) / pip_size
            pos.floating_pnl = round((pips * pos.lots * pip_factor) - (pos.commission or 0.0), 2)

            # Determine initial 1R risk distance for breakeven/trailing math
            init_r = self.initial_risk_distance.get(pos.position_ticket)
            if not init_r or init_r <= 0:
                if pos.stop_loss and pos.stop_loss > 0:
                    init_r = abs(pos.open_price - pos.stop_loss)
                else:
                    init_r = max(pos.open_price * 0.004, pip_size * 20)
                self.initial_risk_distance[pos.position_ticket] = init_r

            # Profit progress in R multiples
            profit_dist = (curr_price - pos.open_price) if pos.direction == "BUY" else (pos.open_price - curr_price)
            r_multiple = profit_dist / max(init_r, 1e-9)

            # 1. BREAKEVEN SHIELD — locks SL slightly past entry once trade reaches +breakeven_trigger_r
            if (
                self.config.get("breakeven_shield", True)
                and r_multiple >= float(self.config.get("breakeven_trigger_r", 1.0))
                and pos.position_ticket not in self.breakeven_locked_tickets
            ):
                lock_buffer = max(init_r * 0.08, pip_size * 2)
                if pos.direction == "BUY":
                    be_sl = round(pos.open_price + lock_buffer, digits)
                    if not pos.stop_loss or be_sl > pos.stop_loss:
                        pos.stop_loss = be_sl
                        self.breakeven_locked_tickets.add(pos.position_ticket)
                        breakeven_moves += 1
                        self.total_breakeven_locks += 1
                        self._log_action(
                            "BREAKEVEN_SHIELD",
                            f"Locked {pos.instrument} ({pos.position_ticket}) to risk-free Breakeven SL @ {be_sl} (+{r_multiple:.2f}R)",
                        )
                else:
                    be_sl = round(pos.open_price - lock_buffer, digits)
                    if not pos.stop_loss or be_sl < pos.stop_loss:
                        pos.stop_loss = be_sl
                        self.breakeven_locked_tickets.add(pos.position_ticket)
                        breakeven_moves += 1
                        self.total_breakeven_locks += 1
                        self._log_action(
                            "BREAKEVEN_SHIELD",
                            f"Locked {pos.instrument} ({pos.position_ticket}) to risk-free Breakeven SL @ {be_sl} (+{r_multiple:.2f}R)",
                        )

            # 2. DYNAMIC PROFIT-LOCKING TRAILING STOP
            if (
                self.config.get("trailing_stop", True)
                and r_multiple >= float(self.config.get("trailing_stop_trigger_r", 1.4))
            ):
                trail_dist = init_r * float(self.config.get("trailing_distance_r", 0.6))
                if pos.direction == "BUY":
                    new_trail_sl = round(curr_price - trail_dist, digits)
                    if pos.stop_loss and new_trail_sl > pos.stop_loss + (pip_size * 1.5):
                        pos.stop_loss = new_trail_sl
                        trailing_moves += 1
                        self.total_trailing_moves += 1
                        self._log_action(
                            "TRAILING_STOP_PROFIT_LOCK",
                            f"Trailed BUY {pos.instrument} SL up to {new_trail_sl} (floating +${pos.floating_pnl:.2f})",
                        )
                else:
                    new_trail_sl = round(curr_price + trail_dist, digits)
                    if pos.stop_loss and new_trail_sl < pos.stop_loss - (pip_size * 1.5):
                        pos.stop_loss = new_trail_sl
                        trailing_moves += 1
                        self.total_trailing_moves += 1
                        self._log_action(
                            "TRAILING_STOP_PROFIT_LOCK",
                            f"Trailed SELL {pos.instrument} SL down to {new_trail_sl} (floating +${pos.floating_pnl:.2f})",
                        )

            # 3. Check Stop Loss / Take Profit fills on Paper positions
            acct = db_session.query(TradingAccount).filter(TradingAccount.id == pos.account_id).first()
            if acct and acct.platform == "PAPER_TRADING":
                hit_sl = bool(
                    pos.stop_loss
                    and (
                        (pos.direction == "BUY" and curr_price <= pos.stop_loss)
                        or (pos.direction == "SELL" and curr_price >= pos.stop_loss)
                    )
                )
                hit_tp = bool(
                    pos.take_profit
                    and (
                        (pos.direction == "BUY" and curr_price >= pos.take_profit)
                        or (pos.direction == "SELL" and curr_price <= pos.take_profit)
                    )
                )
                if hit_sl:
                    reason = "TRAILING_STOP_PROFIT_LOCK" if pos.floating_pnl >= 0 else "STOP_LOSS_PROTECTED"
                    res = paper_trading_engine.close_paper_position(db_session, pos, reason)
                    closed_count += 1
                    self._log_action(
                        "AUTO_POSITION_CLOSED",
                        f"Closed {pos.instrument} via {reason} | Net P&L: ${res['realized_pnl']:+.2f}",
                    )
                    continue
                if hit_tp:
                    res = paper_trading_engine.close_paper_position(db_session, pos, "TAKE_PROFIT_TARGET")
                    closed_count += 1
                    self._log_action(
                        "AUTO_POSITION_CLOSED",
                        f"Take Profit hit on {pos.instrument} | Net P&L: ${res['realized_pnl']:+.2f}",
                    )
                    continue

        # Recompute floating PnL / equity / free margin for touched accounts
        for acct_id in touched_account_ids:
            acct = db_session.query(TradingAccount).filter(TradingAccount.id == acct_id).first()
            if not acct:
                continue
            still_open = db_session.query(Position).filter(
                Position.account_id == acct_id, Position.status == "OPEN"
            ).all()
            total_flt = round(sum(p.floating_pnl or 0.0 for p in still_open), 2)
            acct.floating_pnl = total_flt
            acct.equity = round(acct.balance + total_flt, 2)
            acct.free_margin = max(0.0, round(acct.equity - acct.used_margin, 2))

        db_session.commit()
        return {
            "monitored_positions": len(open_positions),
            "breakeven_moves": breakeven_moves,
            "trailing_moves": trailing_moves,
            "closed_positions": closed_count,
        }

    def _is_account_execution_ready(self, account: TradingAccount) -> tuple[bool, str]:
        """Verify whether an account can safely receive autonomous executions."""
        if not account.is_auto_trading_enabled:
            return False, "Auto-trading disabled on account"
        if "LIVE" in account.platform and not account.is_authorized_live:
            return False, "Live account requires explicit live trading authorization"
        if account.platform == "PAPER_TRADING":
            return True, "PAPER_READY"
        if account.platform.startswith("DERIV_API"):
            return (True, "DERIV_READY") if account.encrypted_credentials else (False, "Missing Deriv token")
        if account.platform.startswith(("MT4", "MT5")):
            if bridge_connector.is_terminal_online(account.account_number):
                return True, "MT_BRIDGE_READY"
            return False, f"MT EA Bridge offline for #{account.account_number}"
        return False, f"Unsupported platform {account.platform}"

    async def run_cycle(
        self,
        advance_market: bool = True,
        sync_public_prices: bool = False,
    ) -> Dict[str, Any]:
        """Full autonomous cycle: refresh prices -> rescan -> protect open trades -> open smart setups."""
        now = datetime.now(timezone.utc)
        self.cycles_run += 1
        self.last_cycle_at = now

        if sync_public_prices:
            await market_data_feed.sync_public_live_prices_async()
        if advance_market:
            market_data_feed.advance_live_ticks(roll_candle=True)

        # Always scan fresh opportunities off the event loop so HTTP stays responsive
        opportunities = await asyncio.to_thread(ai_market_scanner.scan_all_markets)

        db = SessionLocal()
        opened_trades: List[Dict[str, Any]] = []
        skipped_reasons: List[str] = []
        try:
            # Step 1: Always protect open positions first (even if Auto-Pilot new entries are paused!)
            protection_summary = self.protect_open_positions(db)

            # Step 2: Check global emergency shutdown & autopilot enabled flag
            if universal_risk_guardian.global_emergency_shutdown:
                skipped_reasons.append("Global Emergency Shutdown is active — no new trades opened.")
                return {
                    "status": "GLOBAL_SHUTDOWN_ACTIVE",
                    "cycle": self.cycles_run,
                    "opportunities_found": len(opportunities),
                    "protection": protection_summary,
                    "opened_trades": [],
                    "skipped_reasons": skipped_reasons,
                }

            if not self.enabled:
                skipped_reasons.append("Auto-Pilot is currently paused by user.")
                return {
                    "status": "AUTOPILOT_PAUSED",
                    "cycle": self.cycles_run,
                    "opportunities_found": len(opportunities),
                    "protection": protection_summary,
                    "opened_trades": [],
                    "skipped_reasons": skipped_reasons,
                }

            # Step 3: Evaluate every connected account with auto-trading enabled
            accounts = db.query(TradingAccount).filter(
                TradingAccount.is_auto_trading_enabled == True  # noqa: E712
            ).all()

            for account in accounts:
                ready, ready_msg = self._is_account_execution_ready(account)
                if not ready:
                    skipped_reasons.append(f"{account.account_number}: {ready_msg}")
                    continue

                risk_cfg = db.query(RiskConfiguration).filter(
                    RiskConfiguration.account_id == account.id
                ).first()
                if not risk_cfg:
                    risk_cfg = RiskConfiguration(
                        account_id=account.id,
                        daily_starting_equity=account.balance or 10000.0,
                    )
                    db.add(risk_cfg)
                    db.commit()
                    db.refresh(risk_cfg)

                if risk_cfg.emergency_paused or risk_cfg.is_risk_guardian_tripped:
                    skipped_reasons.append(
                        f"{account.account_number}: Risk Guardian paused/tripped ({risk_cfg.trip_reason or 'manual pause'})"
                    )
                    continue

                open_positions = db.query(Position).filter(
                    Position.account_id == account.id,
                    Position.status == "OPEN",
                ).all()

                effective_max_open = min(int(self.config["max_open_trades"]), int(risk_cfg.max_open_trades))
                if len(open_positions) >= effective_max_open:
                    skipped_reasons.append(
                        f"{account.account_number}: Max open positions ({len(open_positions)}/{effective_max_open}) reached"
                    )
                    continue

                # Adaptive Anti-Loss Shield: scale down risk and demand higher confluence after losses
                consec_losses = int(risk_cfg.current_consecutive_losses or 0)
                base_risk_pct = min(float(self.config["risk_per_trade_pct"]), float(risk_cfg.risk_per_trade_pct))
                effective_min_score = float(self.config["min_confluence_score"])
                if consec_losses >= 2:
                    effective_risk_pct = round(base_risk_pct * 0.50, 2)
                    effective_min_score = min(90.0, effective_min_score + 8.0)
                elif consec_losses == 1:
                    effective_risk_pct = round(base_risk_pct * 0.65, 2)
                    effective_min_score = min(88.0, effective_min_score + 3.0)
                else:
                    effective_risk_pct = base_risk_pct

                open_symbols = {p.instrument for p in open_positions}
                cooldown_delta = timedelta(minutes=int(self.config["cooldown_minutes"]))

                # Pick top-ranked eligible setup (at most 1 new trade per account per cycle for smooth pacing)
                for sig in opportunities:
                    if sig.score < effective_min_score:
                        continue
                    if sig.risk_reward_ratio < float(self.config["min_risk_reward"]):
                        continue
                    if "ALL" not in self.allowed_categories and sig.market_category.upper() not in self.allowed_categories:
                        continue
                    if sig.instrument in open_symbols:
                        continue

                    cd_key = f"{account.id}:{sig.instrument}"
                    last_t = self.symbol_cooldowns.get(cd_key)
                    if last_t and (now - last_t) < cooldown_delta:
                        continue

                    # Live quote directional SL/TP verification
                    quote = market_data_feed.get_latest_quote(sig.instrument)
                    if not quote:
                        continue
                    entry_px = quote["ask"] if sig.direction == "BUY" else quote["bid"]
                    sl_dist = abs(sig.entry_price - sig.stop_loss)
                    tp_dist = abs(sig.take_profit_1 - sig.entry_price)
                    if sl_dist <= 0 or tp_dist <= 0:
                        continue

                    meta = INSTRUMENT_CATALOG.get(sig.instrument, {"digits": 5})
                    digits = meta["digits"]
                    # Anchor SL/TP cleanly to live execution price preserving exact setup R:R
                    live_sl = round(entry_px - sl_dist if sig.direction == "BUY" else entry_px + sl_dist, digits)
                    live_tp = round(entry_px + tp_dist if sig.direction == "BUY" else entry_px - tp_dist, digits)

                    # Compute adaptive protective lot size
                    lots = smart_risk_guardian.calculate_lot_size(
                        equity=account.equity,
                        risk_pct=effective_risk_pct,
                        entry_price=entry_px,
                        stop_loss=live_sl,
                        symbol=sig.instrument,
                        max_lot_size=risk_cfg.max_lot_size,
                    )

                    order_req = OrderSubmitRequest(
                        account_id=account.id,
                        instrument=sig.instrument,
                        direction=sig.direction,
                        lots=lots,
                        stop_loss=live_sl,
                        take_profit=live_tp,
                        signal_id=sig.id,
                    )

                    try:
                        receipt = await order_execution_service.execute_order_async(db, order_req)
                        ticket = receipt.get("ticket", "")
                        if ticket:
                            self.initial_risk_distance[ticket] = sl_dist
                        self.symbol_cooldowns[cd_key] = now
                        self.total_auto_trades_opened += 1
                        trade_info = {
                            "account_id": account.id,
                            "account_number": account.account_number,
                            "platform": account.platform,
                            "ticket": ticket,
                            "instrument": sig.instrument,
                            "direction": sig.direction,
                            "lots": lots,
                            "entry_price": receipt.get("fill_price", entry_px),
                            "stop_loss": live_sl,
                            "take_profit": live_tp,
                            "score": sig.score,
                            "strategy": sig.strategy_name,
                            "timeframe": sig.timeframe,
                            "adaptive_risk_pct": effective_risk_pct,
                        }
                        opened_trades.append(trade_info)
                        self._log_action(
                            "AUTO_TRADE_OPENED",
                            f"Auto-opened {sig.direction} {sig.instrument} ({lots} lots, AI {sig.score:.0f}/100, risk {effective_risk_pct}%) on {account.account_number}",
                            trade_info,
                        )
                        break  # Open at most 1 smart trade per account per cycle
                    except Exception as exc:
                        skipped_reasons.append(f"{account.account_number} {sig.instrument}: {exc}")
                        continue

            return {
                "status": "CYCLE_COMPLETE",
                "cycle": self.cycles_run,
                "timestamp": now.isoformat(),
                "opportunities_found": len(opportunities),
                "protection": protection_summary,
                "opened_trades": opened_trades,
                "skipped_reasons": skipped_reasons[:10],
            }
        finally:
            db.close()

    def get_status(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "profile": self.profile,
            "available_profiles": {
                k: {"label": v["label"], "description": v["description"]}
                for k, v in AUTOPILOT_PROFILES.items()
            },
            "config": self.config,
            "allowed_categories": self.allowed_categories,
            "global_emergency_shutdown": universal_risk_guardian.global_emergency_shutdown,
            "cycles_run": self.cycles_run,
            "scanner_cycles": ai_market_scanner.scan_cycle_count,
            "active_signals_count": len(ai_market_scanner.current_opportunities),
            "last_cycle_at": self.last_cycle_at.isoformat() if self.last_cycle_at else None,
            "last_scan_at": ai_market_scanner.last_scan_time.isoformat() if ai_market_scanner.last_scan_time else None,
            "stats": {
                "total_auto_trades_opened": self.total_auto_trades_opened,
                "total_breakeven_locks": self.total_breakeven_locks,
                "total_trailing_moves": self.total_trailing_moves,
            },
            "recent_actions": self.recent_actions[:15],
        }


smart_autopilot_engine = SmartAutoPilotEngine()
