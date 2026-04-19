"""
Market Data Module - Fetching market data from Bybit
"""
import asyncio
import logging
import re
from typing import Optional, List, Dict

from ..database.models import BalanceInfo, PositionInfo, OrderbookData, DualMarketData
from ..utils.calculations import calculate_rsi, calculate_atr
from .client import BybitClient

logger = logging.getLogger(__name__)


def format_spot_symbol(futures_symbol: str) -> str:
    """Convert futures symbol to spot symbol format
    
    Examples:
    - "BTCUSDT" -> "BTCUSDT"
    - "1000LUNC-USDT" -> "LUNCUSDT"
    - "10000PEPEUSDT" -> "PEPEUSDT"
    """
    base = futures_symbol.replace("USDT", "")
    base = re.sub(r'^\d+', '', base)
    return base + "USDT"


class MarketData:
    """Market data fetching operations"""
    
    def __init__(self):
        self._client: Optional[BybitClient] = None
    
    def set_client(self, client: BybitClient):
        """Set the client for operations"""
        self._client = client
    
    async def get_balance(self, coin: str = "USDT", force_demo: bool = None) -> BalanceInfo:
        """Get account balance using .env keys (for background tasks)"""
        if self._client is None or not self._client.is_initialized:
            # Create client from .env for background tasks
            self._client = BybitClient()
            success = await self._client.initialize_from_env(demo_mode=force_demo or False)
            if not success:
                logger.warning("Cannot get balance: no .env keys available")
                return BalanceInfo()
        
        return await self.get_balance_with_client(self._client, coin)
    
    async def get_balance_with_client(self, client: BybitClient, coin: str = "USDT") -> BalanceInfo:
        """Get account balance with provided client"""
        if not client.is_initialized:
            logger.error("Client not initialized")
            return BalanceInfo()
        
        # Пробуем разные типы счетов
        account_types = ["UNIFIED", "CONTRACT", "SPOT"]
        
        for account_type in account_types:
            try:
                response = await asyncio.to_thread(
                    client.get_session().get_wallet_balance,
                    accountType=account_type,
                    coin=coin
                )
                
                logger.info(f"Balance response ({account_type}): retCode={response.get('retCode')}")
                
                if response.get("retCode") == 0 and response.get("result", {}).get("list"):
                    data = response["result"]["list"][0]
                    logger.info(f"Balance data ({account_type}): {data}")
                    
                    wallet_balance = float(data.get("totalWalletBalance") or data.get("walletBalance") or 0)
                    
                    available_balance = 0.0
                    unrealized_pnl = 0.0
                    
                    for c in data.get("coin", []):
                        if c.get("coin") == coin:
                            available_balance = float(c.get("availableToWithdraw") or c.get("walletBalance") or 0)
                            unrealized_pnl = float(c.get("unrealisedPnl") or 0)
                            break
                    
                    return BalanceInfo(
                        total_balance=wallet_balance,
                        available_balance=available_balance,
                        used_balance=max(0, wallet_balance - available_balance),
                        unrealized_pnl=unrealized_pnl
                    )
                else:
                    # Пробуем следующий тип счета
                    logger.warning(f"Balance API error ({account_type}): retCode={response.get('retCode')}, retMsg={response.get('retMsg')}")
                    continue
            
            except Exception as e:
                logger.error(f"Error getting balance ({account_type}): {e}")
                continue
        
        # Если ничего не сработало
        logger.error("Failed to get balance from any account type")
        return BalanceInfo()
    
    async def get_positions(self) -> List[PositionInfo]:
        """Get all open positions using .env keys (for background tasks)"""
        if self._client is None or not self._client.is_initialized:
            self._client = BybitClient()
            success = await self._client.initialize_from_env()
            if not success:
                logger.warning("Cannot get positions: no .env keys available")
                return []
        
        try:
            response = await asyncio.to_thread(
                self._client.get_session().get_positions,
                category="linear",
                settleCoin="USDT"
            )
            
            if response["retCode"] == 0:
                positions = []
                for pos in response["result"]["list"]:
                    if float(pos["size"]) > 0:
                        position = PositionInfo(
                            symbol=pos["symbol"],
                            side="long" if pos["side"] == "Buy" else "short",
                            size=float(pos["size"]),
                            entry_price=float(pos["avgPrice"]),
                            mark_price=float(pos["markPrice"]),
                            liq_price=float(pos["liqPrice"]) if pos["liqPrice"] else 0,
                            leverage=int(pos["leverage"]),
                            unrealized_pnl=float(pos["unrealisedPnl"]),
                            take_profit=float(pos["takeProfit"]) if pos["takeProfit"] else 0,
                            stop_loss=float(pos["stopLoss"]) if pos["stopLoss"] else 0
                        )
                        positions.append(position)
                return positions
            return []
        
        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []
    
    async def get_ticker(self, symbol: str, category: str = "linear") -> Optional[Dict]:
        """Get ticker information"""
        if self._client is None or not self._client.is_initialized:
            self._client = BybitClient()
            success = await self._client.initialize_from_env()
            if not success:
                logger.warning("Cannot get ticker: no .env keys available")
                return None
        
        try:
            response = await asyncio.to_thread(
                self._client.get_session().get_tickers,
                category=category,
                symbol=symbol
            )
            
            if response["retCode"] == 0:
                return response["result"]["list"][0]
            return None
        
        except Exception:
            return None
    
    async def get_top_symbols(self, limit: int = 100) -> List[Dict]:
        """Get top traded symbols by volume"""
        if self._client is None or not self._client.is_initialized:
            self._client = BybitClient()
            success = await self._client.initialize_from_env()
            if not success:
                logger.warning("Cannot get top symbols: no .env keys available")
                return []
        
        try:
            response = await asyncio.to_thread(
                self._client.get_session().get_tickers,
                category="linear"
            )
            
            if response["retCode"] == 0:
                tickers = response["result"]["list"]
                usdt_pairs = [t for t in tickers if t["symbol"].endswith("USDT")]
                sorted_pairs = sorted(
                    usdt_pairs,
                    key=lambda x: float(x.get("volume24h", 0)),
                    reverse=True
                )
                return sorted_pairs[:limit]
            return []
        
        except Exception as e:
            logger.error(f"Error getting top symbols: {e}")
            return []
    
    async def get_kline(self, symbol: str, interval: str = "15", 
                        limit: int = 100, category: str = "linear") -> List:
        """Get candlestick data"""
        if self._client is None or not self._client.is_initialized:
            self._client = BybitClient()
            success = await self._client.initialize_from_env()
            if not success:
                logger.warning("Cannot get kline: no .env keys available")
                return []
        
        try:
            response = await asyncio.to_thread(
                self._client.get_session().get_kline,
                category=category,
                symbol=symbol,
                interval=interval,
                limit=limit
            )
            
            if response["retCode"] == 0:
                return response["result"]["list"]
            return []
        
        except asyncio.CancelledError:
            # Задача отменена - это нормально при остановке
            logger.info("Kline request cancelled (scanner stopped)")
            return []
        except Exception:
            return []
    
    async def get_orderbook(self, symbol: str, category: str = "linear", 
                           limit: int = 50) -> OrderbookData:
        """Get orderbook data"""
        if self._client is None or not self._client.is_initialized:
            self._client = BybitClient()
            success = await self._client.initialize_from_env()
            if not success:
                logger.warning("Cannot get orderbook: no .env keys available")
                return OrderbookData(symbol=symbol, category=category)
        
        try:
            response = await asyncio.to_thread(
                self._client.get_session().get_orderbook,
                category=category,
                symbol=symbol,
                limit=limit
            )
            
            if response.get("retCode") == 0:
                return self._parse_orderbook(symbol, category, response.get("result", {}))
            return OrderbookData(symbol=symbol, category=category)
        
        except asyncio.CancelledError:
            logger.info("Orderbook request cancelled (scanner stopped)")
            return OrderbookData(symbol=symbol, category=category)
        except Exception:
            return OrderbookData(symbol=symbol, category=category)
    
    def _parse_orderbook(self, symbol: str, category: str, data: Dict) -> OrderbookData:
        """Parse orderbook data"""
        bids_raw = data.get("b", [])
        asks_raw = data.get("a", [])
        
        bids = [{"price": float(b[0]), "size": float(b[1])} for b in bids_raw[:20]]
        asks = [{"price": float(a[0]), "size": float(a[1])} for a in asks_raw[:20]]
        
        bid_volume = sum(b["size"] for b in bids)
        ask_volume = sum(a["size"] for a in asks)
        
        spread = 0.0
        spread_pct = 0.0
        if bids and asks:
            top_bid = bids[0]["price"]
            top_ask = asks[0]["price"]
            spread = top_ask - top_bid
            mid_price = (top_bid + top_ask) / 2
            spread_pct = (spread / mid_price) * 100 if mid_price > 0 else 0
        
        bid_ask_ratio = bid_volume / ask_volume if ask_volume > 0 else 1.0
        
        return OrderbookData(
            symbol=symbol,
            category=category,
            bids=bids,
            asks=asks,
            bid_volume=bid_volume,
            ask_volume=ask_volume,
            bid_ask_ratio=bid_ask_ratio,
            spread=spread,
            spread_pct=spread_pct
        )
    
    async def get_funding_rate(self, symbol: str) -> Optional[float]:
        """Get current funding rate"""
        if self._client is None or not self._client.is_initialized:
            self._client = BybitClient()
            success = await self._client.initialize_from_env()
            if not success:
                logger.warning("Cannot get funding rate: no .env keys available")
                return None
        
        try:
            response = await asyncio.to_thread(
                self._client.get_session().get_tickers,
                category="linear",
                symbol=symbol
            )
            
            if response["retCode"] == 0 and response.get("result", {}).get("list"):
                funding_rate = response["result"]["list"][0].get("fundingRate")
                if funding_rate is not None:
                    return float(funding_rate)
            return None
        
        except Exception:
            return None
    
    async def get_dual_market_data(self, symbol: str) -> Optional[DualMarketData]:
        """Get Spot AND Futures data with Multi-Timeframe analysis"""
        try:
            # Fetch all data in parallel
            tasks = {
                "futures_ticker": self.get_ticker(symbol, "linear"),
                "spot_ticker": self.get_ticker(format_spot_symbol(symbol), "spot"),
                "futures_orderbook": self.get_orderbook(symbol, "linear", 50),
                "spot_orderbook": self.get_orderbook(format_spot_symbol(symbol), "spot", 50),
                "funding": self.get_funding_rate(symbol),
                "kline_15m": self.get_kline(symbol, "15", 100, "linear"),
                "kline_1h": self.get_kline(symbol, "60", 100, "linear"),
                "kline_4h": self.get_kline(symbol, "240", 100, "linear")
            }
            
            results = await asyncio.gather(*tasks.values(), return_exceptions=True)
            data = dict(zip(tasks.keys(), results))
            
            futures_ticker = data.get("futures_ticker")
            spot_ticker = data.get("spot_ticker")
            
            if isinstance(futures_ticker, Exception) or futures_ticker is None:
                return None
            
            if isinstance(spot_ticker, Exception) or spot_ticker is None:
                return None
            
            futures_price = float(futures_ticker.get("lastPrice", 0))
            spot_price = float(spot_ticker.get("lastPrice", 0))
            
            # Calculate premium
            premium = 0.0
            if spot_price > 0:
                premium = ((futures_price - spot_price) / spot_price) * 100
            
            # Calculate spread
            price_spread_pct = 0.0
            if spot_price > 0 and futures_price > 0:
                price_spread_pct = abs(futures_price - spot_price) / spot_price * 100
            
            # Get orderbook data
            futures_ob = data.get("futures_orderbook")
            spot_ob = data.get("spot_orderbook")
            
            spot_imbalance = spot_ob.bid_ask_ratio if isinstance(spot_ob, OrderbookData) else 1.0
            futures_imbalance = futures_ob.bid_ask_ratio if isinstance(futures_ob, OrderbookData) else 1.0
            
            # MTF RSI
            kline_15m = data.get("kline_15m")
            kline_1h = data.get("kline_1h")
            kline_4h = data.get("kline_4h")
            
            rsi_15m = calculate_rsi(kline_15m) if kline_15m and not isinstance(kline_15m, Exception) else 50.0
            rsi_1h = calculate_rsi(kline_1h) if kline_1h and not isinstance(kline_1h, Exception) else 50.0
            rsi_4h = calculate_rsi(kline_4h) if kline_4h and not isinstance(kline_4h, Exception) else 50.0
            
            # ATR
            atr_15m = calculate_atr(kline_15m) if kline_15m and not isinstance(kline_15m, Exception) else 0.0
            atr_percent = (atr_15m / futures_price) * 100 if futures_price > 0 else 0
            
            # Price changes
            price_change_1h = 0.0
            if kline_15m and len(kline_15m) >= 4 and not isinstance(kline_15m, Exception):
                price_1h_ago = float(kline_15m[-4][4])
                price_change_1h = ((futures_price - price_1h_ago) / price_1h_ago) * 100
            
            price_change_24h = float(futures_ticker.get("price24hPct", 0)) * 100
            volume_24h = float(futures_ticker.get("volume24h", 0))
            funding = data.get("funding")
            
            return DualMarketData(
                symbol=symbol,
                futures_price=futures_price,
                futures_imbalance=futures_imbalance,
                futures_bid_vol=futures_ob.bid_volume if isinstance(futures_ob, OrderbookData) else 0,
                futures_ask_vol=futures_ob.ask_volume if isinstance(futures_ob, OrderbookData) else 0,
                spot_price=spot_price,
                spot_imbalance=spot_imbalance,
                spot_bid_vol=spot_ob.bid_volume if isinstance(spot_ob, OrderbookData) else 0,
                spot_ask_vol=spot_ob.ask_volume if isinstance(spot_ob, OrderbookData) else 0,
                premium=premium,
                price_spread_pct=price_spread_pct,
                rsi_15m=rsi_15m,
                rsi_1h=rsi_1h,
                rsi_4h=rsi_4h,
                atr_15m=atr_15m,
                atr_percent=atr_percent,
                price_change_1h=price_change_1h,
                price_change_24h=price_change_24h,
                volume_24h=volume_24h,
                funding_rate=funding if isinstance(funding, float) else 0.0,
                spot_available=True
            )
        
        except Exception as e:
            logger.error(f"Error getting dual market data for {symbol}: {e}")
            return None


# Singleton instance
market_data = MarketData()
