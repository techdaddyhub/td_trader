"""TD TRADER - Deriv Broker Native API Connector (v1 REST/OTP + Public WS + Legacy v3 Fallback)
Copyright (c) 2026 TechDaddy. All rights reserved.

Integrates directly with Deriv's production infrastructure:
  - Public Market Data WS: wss://api.derivws.com/trading/v1/options/ws/public (live ticks & OHLCV candles, zero auth)
  - Deriv v1 REST + OTP WS: https://api.derivws.com/trading/v1/options/accounts & /otp (Personal Access Token / OAuth2)
  - Legacy v3 WS fallback: wss://ws.derivws.com/websockets/v3?app_id=...
  - Unified symbol mapping between TD Trader catalog tickers and Deriv API symbols
"""

from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime
import json
import re
import httpx
import pandas as pd
import websockets

from td_trader.backend.app.core.security import decrypt_broker_credential
from td_trader.backend.app.models.entities import TradingAccount
from td_trader.ai_engine.market_scanner.market_data_feed import INSTRUMENT_CATALOG, market_data_feed

DERIV_API_BASE_URL = "https://api.derivws.com"
DERIV_PUBLIC_WS_URL = "wss://api.derivws.com/trading/v1/options/ws/public"
DERIV_WS_BASE_URL = "wss://ws.derivws.com/websockets/v3"
DEFAULT_DERIV_APP_ID = "1089"
DERIV_ORIGIN = "https://app.deriv.com"
DERIV_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

TIMEFRAME_GRANULARITY_SECONDS: Dict[str, int] = {
    "M1": 60,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
}

# Pre-build TD symbol <-> Deriv API symbol mappings from INSTRUMENT_CATALOG
DERIV_SYMBOL_MAP: Dict[str, str] = {
    sym: meta["deriv_symbol"]
    for sym, meta in INSTRUMENT_CATALOG.items()
    if "deriv_symbol" in meta
}
REVERSE_DERIV_SYMBOL_MAP: Dict[str, str] = {
    deriv_sym: td_sym for td_sym, deriv_sym in DERIV_SYMBOL_MAP.items()
}


class DerivConnector:
    """Bi-directional connector for Deriv Native API (v1 REST/OTP + Public WS + Legacy v3)."""

    @staticmethod
    def _clean_app_id(app_id: str = DEFAULT_DERIV_APP_ID) -> str:
        return re.sub(r"[^0-9]", "", str(app_id or "")) or DEFAULT_DERIV_APP_ID

    @classmethod
    def build_ws_url(cls, app_id: str = DEFAULT_DERIV_APP_ID, base_url: str = DERIV_WS_BASE_URL) -> str:
        clean_id = cls._clean_app_id(app_id)
        return f"{base_url}?app_id={clean_id}&l=EN&brand=deriv"

    @classmethod
    def _ws_connect(cls, url: str, timeout: float = 6.0):
        headers = {
            "Origin": DERIV_ORIGIN,
            "User-Agent": DERIV_USER_AGENT,
        }
        kwargs = {
            "origin": DERIV_ORIGIN,
            "user_agent_header": DERIV_USER_AGENT,
            "open_timeout": timeout,
            "close_timeout": 4,
            "ping_interval": 20,
            "ping_timeout": 10,
        }
        try:
            return websockets.connect(url, additional_headers=headers, **kwargs)
        except TypeError:
            return websockets.connect(url, extra_headers=headers, **kwargs)

    @classmethod
    def _v1_headers(cls, api_token: str, app_id: str = DEFAULT_DERIV_APP_ID) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {api_token.strip()}",
            "Deriv-App-ID": cls._clean_app_id(app_id),
            "Accept": "application/json",
            "User-Agent": DERIV_USER_AGENT,
        }

    @staticmethod
    def to_deriv_symbol(symbol: str) -> str:
        upper = symbol.strip().upper()
        if upper in DERIV_SYMBOL_MAP:
            return DERIV_SYMBOL_MAP[upper]
        return symbol.strip()

    @staticmethod
    def to_td_symbol(deriv_symbol: str) -> str:
        if deriv_symbol in REVERSE_DERIV_SYMBOL_MAP:
            return REVERSE_DERIV_SYMBOL_MAP[deriv_symbol]
        return deriv_symbol

    @staticmethod
    def unpack_credentials(account: TradingAccount) -> Tuple[str, str]:
        """Decrypt and extract (api_token, app_id) strictly in-memory."""
        if not account.encrypted_credentials:
            return "", DEFAULT_DERIV_APP_ID
        decrypted = decrypt_broker_credential(account.encrypted_credentials)
        app_id = DEFAULT_DERIV_APP_ID

        # Extract App ID hint from server string if stored like "api.derivws.com (AppID: 12345)"
        if account.server:
            m = re.search(r"AppID:\s*(\d+)", account.server, re.IGNORECASE)
            if m:
                app_id = m.group(1)

        try:
            parsed = json.loads(decrypted)
            if isinstance(parsed, dict):
                return str(parsed.get("api_token", "")).strip(), str(
                    parsed.get("app_id", app_id)
                ).strip() or DEFAULT_DERIV_APP_ID
        except (ValueError, TypeError):
            pass

        return decrypted.strip(), app_id

    @staticmethod
    def get_supported_instruments() -> List[Dict[str, Any]]:
        """Return list of catalog instruments mapped to Deriv WebSocket symbols."""
        items = []
        for sym, meta in INSTRUMENT_CATALOG.items():
            if "deriv_symbol" in meta:
                items.append({
                    "td_symbol": sym,
                    "deriv_symbol": meta["deriv_symbol"],
                    "display_name": meta.get("display_name", sym),
                    "category": meta["category"],
                    "digits": meta["digits"],
                    "pip_size": meta["pip_size"],
                })
        return items

    async def _send_ws_sequence(
        self,
        payloads: List[Dict[str, Any]],
        app_id: str = DEFAULT_DERIV_APP_ID,
        timeout: float = 6.0,
        ws_url: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Execute a sequential list of Deriv WebSocket RPC messages on one session."""
        url = ws_url or self.build_ws_url(app_id)
        responses: List[Dict[str, Any]] = []
        async with self._ws_connect(url, timeout=timeout) as ws:
            for payload in payloads:
                await ws.send(json.dumps(payload))
                raw = await ws.recv()
                msg = json.loads(raw)
                if "error" in msg:
                    err = msg["error"]
                    raise RuntimeError(
                        f"Deriv API Error ({err.get('code', 'UNKNOWN')}): {err.get('message', 'Request rejected')}"
                    )
                responses.append(msg)
        return responses

    async def _fetch_v1_accounts(
        self,
        api_token: str,
        app_id: str = DEFAULT_DERIV_APP_ID,
        timeout: float = 6.0,
    ) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
        """Query Deriv v1 REST /trading/v1/options/accounts. Returns (accounts_list, error_message)."""
        url = f"{DERIV_API_BASE_URL}/trading/v1/options/accounts"
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(url, headers=self._v1_headers(api_token, app_id))
            if resp.status_code == 200:
                body = resp.json()
                data = body.get("data", body) if isinstance(body, dict) else body
                if isinstance(data, dict):
                    data = [data]
                if isinstance(data, list) and len(data) > 0:
                    return data, None
                return [], "No Deriv options accounts found for this token."
            # Parse error text/json
            err_text = resp.text.strip()
            try:
                err_json = resp.json()
                if isinstance(err_json, dict) and err_json.get("errors"):
                    first_err = err_json["errors"][0]
                    err_text = first_err.get("message") or first_err.get("code") or err_text
            except Exception:
                pass
            return None, f"HTTP {resp.status_code}: {err_text}"
        except Exception as exc:
            return None, str(exc)

    async def _request_v1_otp_ws_url(
        self,
        account_id: str,
        api_token: str,
        app_id: str = DEFAULT_DERIV_APP_ID,
        is_virtual: bool = True,
        timeout: float = 6.0,
    ) -> Optional[str]:
        """Request a single-use Deriv v1 OTP WebSocket URL for authenticated trading."""
        if not account_id:
            return None
        url = f"{DERIV_API_BASE_URL}/trading/v1/options/accounts/{account_id}/otp"
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, headers=self._v1_headers(api_token, app_id))
            if resp.status_code in (200, 201):
                body = resp.json()
                data = body.get("data", body) if isinstance(body, dict) else {}
                if isinstance(data, dict):
                    if data.get("url"):
                        return str(data["url"])
                    if data.get("otp"):
                        scope = "demo" if is_virtual else "real"
                        return f"{DERIV_API_BASE_URL.replace('https://', 'wss://')}/trading/v1/options/ws/{scope}?otp={data['otp']}"
        except Exception:
            pass
        return None

    async def authorize_token(
        self,
        api_token: str,
        app_id: str = DEFAULT_DERIV_APP_ID,
    ) -> Dict[str, Any]:
        """Verify Deriv API Token (v1 REST PAT/OAuth first, then legacy v3 WS fallback)."""
        token = api_token.strip()
        if not token:
            raise ValueError("Deriv API token cannot be empty.")
        clean_app_id = self._clean_app_id(app_id)

        # 1. Try Deriv 2026 Production REST API v1 first (api.derivws.com)
        accounts, v1_err = await self._fetch_v1_accounts(token, clean_app_id)
        if accounts is not None and len(accounts) > 0:
            primary = next(
                (a for a in accounts if str(a.get("status", "active")).lower() == "active"),
                accounts[0],
            )
            loginid = str(primary.get("account_id") or primary.get("loginid") or "")
            acct_type = str(primary.get("account_type", "")).lower()
            is_virtual = (
                acct_type == "demo"
                or bool(primary.get("is_virtual", False))
                or loginid.upper().startswith(("VRTC", "DOT"))
            )
            sub_accounts = [
                {
                    "loginid": str(a.get("account_id") or a.get("loginid") or ""),
                    "currency": str(a.get("currency", "USD")).upper(),
                    "is_virtual": str(a.get("account_type", "")).lower() == "demo" or bool(a.get("is_virtual", False)),
                    "account_category": a.get("group") or a.get("account_category") or "options",
                    "platform": "deriv_options_v1",
                }
                for a in accounts
            ]
            return {
                "verified": True,
                "api_version": "v1",
                "loginid": loginid,
                "is_virtual": is_virtual,
                "recommended_platform": "DERIV_API_DEMO" if is_virtual else "DERIV_API_LIVE",
                "balance": float(primary.get("balance", 0.0)),
                "currency": str(primary.get("currency", "USD")).upper(),
                "email": str(primary.get("email", "")),
                "fullname": str(primary.get("fullname", "")),
                "app_id": clean_app_id,
                "server": f"api.derivws.com (AppID: {clean_app_id})",
                "sub_accounts": sub_accounts,
            }

        # 2. Fallback to Legacy Deriv WebSocket v3 (ws.derivws.com) with fast 5s timeout
        try:
            responses = await self._send_ws_sequence([{"authorize": token}], app_id=clean_app_id, timeout=5.0)
        except RuntimeError:
            raise
        except Exception as ws_exc:
            # Give a clear, actionable message when legacy v3 gateway returns HTTP 520 or times out
            if v1_err and "Invalid token format" in v1_err:
                raise RuntimeError(
                    f"Deriv legacy gateway unavailable ({ws_exc}). "
                    "Please create a Deriv Personal Access Token (PAT) + App ID at developers.deriv.com "
                    "with 'trade' scope for instant v1 API connection."
                )
            raise RuntimeError(
                f"Deriv verification failed ({v1_err or ws_exc}). "
                "Verify your Deriv API Token and App ID at developers.deriv.com."
            )

        auth = responses[0].get("authorize", {})
        is_virtual = bool(auth.get("is_virtual", 1))
        loginid = auth.get("loginid", "")
        sub_accounts = [
            {
                "loginid": a.get("loginid"),
                "currency": a.get("currency"),
                "is_virtual": bool(a.get("is_virtual", 0)),
                "account_category": a.get("account_category"),
                "platform": a.get("platform"),
            }
            for a in auth.get("account_list", [])
        ]

        return {
            "verified": True,
            "api_version": "v3",
            "loginid": loginid,
            "is_virtual": is_virtual,
            "recommended_platform": "DERIV_API_DEMO" if is_virtual else "DERIV_API_LIVE",
            "balance": float(auth.get("balance", 0.0)),
            "currency": auth.get("currency", "USD"),
            "email": auth.get("email", ""),
            "fullname": auth.get("fullname", ""),
            "app_id": clean_app_id,
            "server": f"ws.derivws.com (AppID: {clean_app_id})",
            "sub_accounts": sub_accounts,
        }

    async def fetch_live_tick(
        self,
        symbol: str,
        app_id: str = DEFAULT_DERIV_APP_ID,
    ) -> Dict[str, Any]:
        """Fetch latest live Deriv tick snapshot via Deriv v1 Public WS and update MarketDataFeed."""
        deriv_sym = self.to_deriv_symbol(symbol)
        try:
            responses = await self._send_ws_sequence(
                [{"ticks": deriv_sym}],
                ws_url=DERIV_PUBLIC_WS_URL,
                timeout=6.0,
            )
        except Exception:
            responses = await self._send_ws_sequence([{"ticks": deriv_sym}], app_id=app_id, timeout=5.0)

        tick = responses[0].get("tick", {})
        quote_price = float(tick.get("quote", 0.0))

        meta = INSTRUMENT_CATALOG.get(symbol, {"pip_size": 0.01, "typical_spread": 2.0, "digits": 2})
        half_spread = (meta["typical_spread"] * meta["pip_size"]) / 2.0
        bid = float(tick.get("bid") or (quote_price - half_spread))
        ask = float(tick.get("ask") or (quote_price + half_spread))

        if symbol in INSTRUMENT_CATALOG:
            market_data_feed.update_tick(
                symbol=symbol,
                bid=bid,
                ask=ask,
                is_real_time=True,
                delay_seconds=0,
                source="DERIV_WS",
            )

        return {
            "symbol": symbol,
            "deriv_symbol": deriv_sym,
            "bid": round(bid, meta["digits"]),
            "ask": round(ask, meta["digits"]),
            "quote": quote_price,
            "epoch": tick.get("epoch"),
            "source": "DERIV_WS",
        }

    async def fetch_candles(
        self,
        symbol: str,
        timeframe: str = "H1",
        count: int = 150,
        app_id: str = DEFAULT_DERIV_APP_ID,
    ) -> pd.DataFrame:
        """Fetch historical OHLCV candles from Deriv v1 Public WS and update MarketDataFeed cache."""
        deriv_sym = self.to_deriv_symbol(symbol)
        granularity = TIMEFRAME_GRANULARITY_SECONDS.get(timeframe.upper(), 3600)
        req = {
            "ticks_history": deriv_sym,
            "adjust_start_time": 1,
            "count": min(max(int(count), 10), 1000),
            "end": "latest",
            "granularity": granularity,
            "style": "candles",
        }
        try:
            responses = await self._send_ws_sequence(
                [req],
                ws_url=DERIV_PUBLIC_WS_URL,
                timeout=6.0,
            )
        except Exception:
            responses = await self._send_ws_sequence([req], app_id=app_id, timeout=5.0)

        raw_candles = responses[0].get("candles", [])
        if not raw_candles:
            raise RuntimeError(f"No candle history returned by Deriv for {deriv_sym}")

        rows = []
        for c in raw_candles:
            rows.append({
                "timestamp": pd.to_datetime(int(c["epoch"]), unit="s"),
                "open": float(c["open"]),
                "high": float(c["high"]),
                "low": float(c["low"]),
                "close": float(c["close"]),
                "volume": 1000,
            })
        df = pd.DataFrame(rows).set_index("timestamp")
        if symbol in INSTRUMENT_CATALOG:
            market_data_feed.update_candles(symbol, timeframe.upper(), df)
        return df

    async def dispatch_deriv_order_async(
        self,
        account: TradingAccount,
        order_payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Authorize (v1 OTP WS or legacy v3 WS), request Deriv Multiplier proposal, and buy contract."""
        # Strict Live Capital Protection
        if "LIVE" in account.platform and not account.is_authorized_live:
            return {
                "confirmed": False,
                "status": "REJECTED_UNAUTHORIZED",
                "error": "Live Deriv automated trading requires explicit user authorization.",
            }

        api_token, app_id = self.unpack_credentials(account)
        if not api_token:
            return {
                "confirmed": False,
                "status": "MISSING_CREDENTIALS",
                "error": "No encrypted Deriv API token found on this account.",
            }

        symbol = order_payload["instrument"]
        deriv_sym = self.to_deriv_symbol(symbol)
        direction = order_payload["direction"].upper()
        contract_type = "MULTUP" if direction == "BUY" else "MULTDOWN"
        lots = float(order_payload.get("lots", 0.1))
        stake = max(1.0, round(lots * 100.0, 2))
        entry_price = float(order_payload.get("requested_price", 1.0))
        sl_price = order_payload.get("stop_loss")
        tp_price = order_payload.get("take_profit")

        # Derive Multiplier risk thresholds in account currency from SL/TP distance ratio
        limit_order: Dict[str, float] = {}
        if sl_price and entry_price > 0:
            sl_pct = abs(entry_price - float(sl_price)) / entry_price
            sl_usd = round(max(0.5, min(stake, stake * sl_pct * 100.0)), 2)
            limit_order["stop_loss"] = sl_usd
        if tp_price and entry_price > 0:
            tp_pct = abs(float(tp_price) - entry_price) / entry_price
            tp_usd = round(max(0.5, stake * tp_pct * 100.0), 2)
            limit_order["take_profit"] = tp_usd

        proposal_req: Dict[str, Any] = {
            "proposal": 1,
            "amount": stake,
            "basis": "stake",
            "contract_type": contract_type,
            "currency": account.currency or "USD",
            "multiplier": 100,
            "symbol": deriv_sym,
        }
        if limit_order:
            proposal_req["limit_order"] = limit_order

        # 1. Prefer Deriv v1 OTP authenticated WebSocket when available
        is_virtual = "LIVE" not in (account.platform or "").upper()
        otp_ws_url = await self._request_v1_otp_ws_url(
            account_id=account.account_number,
            api_token=api_token,
            app_id=app_id,
            is_virtual=is_virtual,
        )

        target_url = otp_ws_url or self.build_ws_url(app_id)
        needs_legacy_auth = otp_ws_url is None

        try:
            async with self._ws_connect(target_url, timeout=8.0) as ws:
                if needs_legacy_auth:
                    # Legacy v3 handshake requires explicit authorize frame
                    await ws.send(json.dumps({"authorize": api_token}))
                    auth_msg = json.loads(await ws.recv())
                    if "error" in auth_msg:
                        err = auth_msg["error"]
                        return {
                            "confirmed": False,
                            "status": "AUTH_FAILED",
                            "error": f"{err.get('code', 'AUTH')}: {err.get('message', 'Unauthorized token')}",
                        }

                # Request live executable quote proposal
                await ws.send(json.dumps(proposal_req))
                prop_msg = json.loads(await ws.recv())
                if "error" in prop_msg:
                    err = prop_msg["error"]
                    return {
                        "confirmed": False,
                        "status": "PROPOSAL_REJECTED",
                        "error": f"{err.get('code', 'PROPOSAL')}: {err.get('message', 'Proposal rejected by Deriv')}",
                    }

                proposal = prop_msg.get("proposal", {})
                prop_id = proposal.get("id")
                ask_price = float(proposal.get("ask_price", stake))
                spot_price = float(proposal.get("spot", entry_price))

                # Execute Buy Contract
                await ws.send(json.dumps({"buy": prop_id, "price": ask_price}))
                buy_msg = json.loads(await ws.recv())
                if "error" in buy_msg:
                    err = buy_msg["error"]
                    return {
                        "confirmed": False,
                        "status": "EXECUTION_REJECTED",
                        "error": f"{err.get('code', 'BUY')}: {err.get('message', 'Buy rejected by Deriv')}",
                    }

                buy_data = buy_msg.get("buy", {})
                contract_id = str(buy_data.get("contract_id", ""))
                ticket = f"DERIV_{contract_id}"

                return {
                    "confirmed": True,
                    "status": "CONFIRMED",
                    "broker_ticket": ticket,
                    "deriv_contract_id": contract_id,
                    "deriv_transaction_id": str(buy_data.get("transaction_id", "")),
                    "fill_price": spot_price,
                    "slippage_pips": 0.0,
                    "balance_after": buy_data.get("balance_after"),
                    "confirmed_at": datetime.utcnow().isoformat(),
                    "lots_filled": lots,
                }
        except Exception as exc:
            return {
                "confirmed": False,
                "status": "CONNECTION_ERROR",
                "error": f"Deriv WebSocket execution failed: {exc}",
            }

    async def close_contract_async(
        self,
        account: TradingAccount,
        position_ticket: str,
    ) -> Dict[str, Any]:
        """Close an active Deriv contract at market price via v1 OTP WS or legacy v3 WS sell endpoint."""
        api_token, app_id = self.unpack_credentials(account)
        if not api_token:
            raise ValueError("Missing encrypted Deriv API token on account.")

        contract_id = position_ticket.replace("DERIV_", "").strip()
        if not contract_id.isdigit():
            raise ValueError(f"Invalid Deriv contract ticket format: {position_ticket}")

        is_virtual = "LIVE" not in (account.platform or "").upper()
        otp_ws_url = await self._request_v1_otp_ws_url(
            account_id=account.account_number,
            api_token=api_token,
            app_id=app_id,
            is_virtual=is_virtual,
        )

        if otp_ws_url:
            responses = await self._send_ws_sequence(
                [{"sell": int(contract_id), "price": 0}],
                ws_url=otp_ws_url,
                timeout=8.0,
            )
            sell_data = responses[0].get("sell", {})
        else:
            responses = await self._send_ws_sequence(
                [
                    {"authorize": api_token},
                    {"sell": int(contract_id), "price": 0},
                ],
                app_id=app_id,
                timeout=8.0,
            )
            sell_data = responses[1].get("sell", {})

        return {
            "confirmed": True,
            "contract_id": contract_id,
            "sold_for": float(sell_data.get("sold_for", 0.0)),
            "transaction_id": sell_data.get("transaction_id"),
        }


deriv_connector = DerivConnector()
