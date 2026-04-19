"""
Market Scanner - Scans market for trading opportunities
"""
import asyncio
import json
import logging
from datetime import datetime
from typing import List, Dict, Optional
from dataclasses import asdict

from ..config import trading_config, settings
from ..database import DualMarketData, TradingSignal, Trade, db_manager
from ..exchange import BybitClient, market_data, order_executor
from ..ai import ai_analyzer
from ..ai.prompts import ai_prompts
from ..ai.swing_prompts import ai_swing_prompts

logger = logging.getLogger(__name__)


class MarketScanner:
    """Market scanner for trading opportunities"""
    
    # Excluded patterns (stablecoins) - НЕ включаем USDT, так как мы торгуем USDT-перпетуами
    EXCLUDED_PATTERNS = ["DAI", "USDC", "EUR", "TUSD", "BUSD", "FDUSD"]
    
    # Жесткий список ТОП-30 ликвидных монет для реальной торговли
    # Используется вместо settings.TOP_30_COINS для надежности
    REAL_TRADING_COINS = frozenset([
        "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT",
        "DOGEUSDT", "ADAUSDT", "AVAXUSDT", "TRXUSDT", "LINKUSDT",
        "DOTUSDT", "MATICUSDT", "LTCUSDT", "BCHUSDT", "UNIUSDT",
        "XLMUSDT", "ATOMUSDT", "ETCUSDT", "FILUSDT", "APTUSDT",
        "ARBUSDT", "OPUSDT", "NEARUSDT", "QNTUSDT", "APEUSDT",
        "ALGOUSDT", "ICPUSDT", "STXUSDT", "SANDUSDT", "EOSUSDT"
    ])
    
    # Фильтры для реальной торговли с микро-депозитом
    MIN_REAL_VOLUME_USDT = 5_000_000  # Снижаем порог до 5 млн USDT для большего выбора
    MAX_REAL_VOLUME_USDT = 1_000_000_000  # Макс. объем для реальной торговли (1 млрд USDT)
    MIN_VOLATILITY_PERCENT = 2.0       # Минимальная волатильность для поиска активных монет
    MAX_VOLATILITY_PERCENT = 100.0     # Увеличиваем макс. порог до 100%, чтобы ловить резкие движения
    
    # RSI фильтры для отсечения глупых входов
    RSI_OVERBOUGHT = 75  # Выше этого RSI не даем сигнал LONG
    RSI_OVERSOLD = 25    # Ниже этого RSI не даем сигнал SHORT
    
    def __init__(self):
        self._client: Optional[BybitClient] = None
        self._user_api_key: Optional[str] = None
        self._user_api_secret: Optional[str] = None
        self._user_demo_mode: bool = False
        self._user_id: Optional[int] = None
        self._user_name: Optional[str] = None
        self._user_deposit_amount: float = 0.0
        self.market = market_data
        self.executor = order_executor
        self.analyzer = ai_analyzer
        
        self.trading_enabled = False
        self.current_leverage = trading_config.default_leverage
        self.demo_mode = False
        self.is_scanning = False
        
        # Position management state
        self.open_position_symbol: Optional[str] = None
        self.open_position_side: Optional[str] = None
        self.position_mode = "search"  # "search" or "manage"
        self.position_type = "Скальп"  # "Скальп" or "Свинг"
    
    def set_client(self, client: BybitClient):
        """Set the client for operations"""
        self._client = client
        self.market.set_client(client)
        self.executor.set_client(client)
    
    def set_user_keys(self, api_key: str, api_secret: str, demo_mode: bool = False, user_id: int = None, user_name: str = None, deposit_amount: float = None):
        """Set user's API keys for background tasks"""
        self._user_api_key = api_key
        self._user_api_secret = api_secret
        self._user_demo_mode = demo_mode
        self._user_id = user_id
        self._user_name = user_name
        # Set deposit amount (for real trading)
        if deposit_amount and deposit_amount > 0:
            self._user_deposit_amount = deposit_amount
        # Reset client so it will be re-initialized with new keys
        self._client = None
    
    def clear_user_keys(self):
        """Clear user's API keys (when trading is disabled)"""
        self._user_api_key = None
        self._user_api_secret = None
        self._user_id = None
        self._user_name = None
        self._user_deposit_amount = 0.0
        self._client = None
    
    def get_user_info(self) -> Dict:
        """Get current user info"""
        return {
            "user_id": self._user_id,
            "user_name": self._user_name,
            "demo_mode": self._user_demo_mode
        }
    
    async def _ensure_client(self) -> Optional[BybitClient]:
        """Ensure client is initialized with user's keys"""
        if self._client is None or not self._client.is_initialized:
            if not self._user_api_key or not self._user_api_secret:
                logger.warning("Cannot perform scan: no user API keys set")
                return None
            
            self._client = BybitClient()
            success = await self._client.initialize_with_keys(
                self._user_api_key, 
                self._user_api_secret, 
                demo_mode=self._user_demo_mode
            )
            if not success:
                logger.warning("Failed to initialize client with user keys")
                return None
            
            # Set client for market_data and order_executor
            self.market.set_client(self._client)
            self.executor.set_client(self._client)
        
        return self._client
    
    async def get_market_data(self, symbols: List[str] = None) -> List[DualMarketData]:
        """
        Smart scanner: Find top volatile coins with flexible filters for real trading.
        
        Для РЕАЛЬНОЙ торговли (not demo):
        - Анализирует любые монеты (без жесткого списка)
        - Фильтр объема: 5 млн - 1 млрд USDT
        - Фильтр волатильности: 2-100% за 24ч
        - Сортировка по волатильности (самые активные монеты в приоритете)
        - RSI фильтр: отсекает входы на пиках
        """
        
        # Ensure client is initialized
        client = await self._ensure_client()
        if client is None:
            logger.warning("No client available for market data")
            return []
        
        # Get all tickers
        all_symbols = await self.market.get_top_symbols(limit=250)
        
        if not all_symbols:
            logger.error("Failed to get tickers from Bybit!")
            return []
        
        logger.info(f"Received {len(all_symbols)} tickers from Bybit")
        
        # Determine if we're in real trading mode (need stricter filters)
        is_real_trading = not self._user_demo_mode
        
        # Для реальной торговли - гибкие фильтры (без жесткого списка монет)
        if is_real_trading:
            min_volume = self.MIN_REAL_VOLUME_USDT  # 10 млн
            max_volume = self.MAX_REAL_VOLUME_USDT  # 1 млрд
            # allowed_coins = self.REAL_TRADING_COINS  # Отключено - теперь анализируем любые монеты
            min_volatility = self.MIN_VOLATILITY_PERCENT
            max_volatility = self.MAX_VOLATILITY_PERCENT
            logger.info(f"REAL TRADING mode: using flexible filters (volume>{min_volume/1e6:.0f}M, volatility {min_volatility}-{max_volatility}%)")
        else:
            min_volume = trading_config.min_volume_usdt
            max_volume = trading_config.max_volume_usdt
            allowed_coins = None  # В демо разрешаем все монеты
            min_volatility = trading_config.min_price_change_24h
            max_volatility = 100.0  # В демо нет ограничения
        
        # Filter candidates - ONLY USDT Perpetual (linear futures)
        candidates = []
        for t in all_symbols:
            symbol = t["symbol"]
            
            # Exclude stablecoins
            if any(x in symbol for x in self.EXCLUDED_PATTERNS):
                continue
            
            # ONLY USDT Perpetual contracts (no spot, no inverse)
            if not symbol.endswith("USDT"):
                continue
            
            # ОТКЛЮЧЕНО: проверка по жесткому списку монет
            # Теперь бот анализирует любые монеты, прошедшие фильтры по объему и волатильности
            # if is_real_trading:
            #     if symbol not in allowed_coins:
            #         continue
            #     logger.debug(f"Real mode: {symbol} in allowed list, checking...")
            
            volume_usdt = float(t.get("turnover24h", 0) or 0)
            raw_change = float(t.get("price24hPcnt", 0) or 0)
            price_change_24h = raw_change * 100
            abs_change = abs(price_change_24h)
            
            # Filter by volume
            if volume_usdt < min_volume:
                logger.debug(f"{symbol}: volume {volume_usdt/1e6:.1f}M < {min_volume/1e6:.0f}M, skip")
                continue
            
            if volume_usdt > max_volume:
                logger.debug(f"{symbol}: volume {volume_usdt/1e6:.1f}M > {max_volume/1e6:.0f}M, skip")
                continue
            
            # Filter by volatility (для реальной торговли - строгий диапазон)
            if abs_change < min_volatility:
                logger.debug(f"{symbol}: volatility {abs_change:.1f}% < {min_volatility}%, skip (too slow)")
                continue
            
            if abs_change > max_volatility:
                logger.debug(f"{symbol}: volatility {abs_change:.1f}% > {max_volatility}%, skip (too dangerous)")
                continue
            
            candidates.append({
                "symbol": symbol,
                "volume": volume_usdt,
                "price_change_24h": price_change_24h,
                "abs_change": abs_change
            })
        
        logger.info(f"Candidates after filter: {len(candidates)} (real_mode={is_real_trading}, min_volume={min_volume/1_000_000:.0f}M)")
        
        if not candidates:
            logger.warning("No candidates after filtering, returning empty list")
            return []
        
        # СОРТИРОВКА: По волатильности (самые активные монеты в приоритете) - для ловли резких движений
        sorted_by_volatility = sorted(candidates, key=lambda x: x["abs_change"], reverse=True)
        
        # Берем топ по волатильности
        top_volatile = sorted_by_volatility[:trading_config.top_pairs_count]
        
        symbols_to_analyze = [t["symbol"] for t in top_volatile]
        logger.info(f"Analyzing {len(symbols_to_analyze)} symbols (sorted by volatility): {symbols_to_analyze}")
        
        if not symbols_to_analyze:
            return []
        
        # Get dual market data
        tasks = [self.market.get_dual_market_data(symbol) for symbol in symbols_to_analyze]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        market_data_list = []
        for r in results:
            if isinstance(r, DualMarketData):
                # RSI ФИЛЬТР для реальной торговли (отсекаем глупые входы на пиках)
                if is_real_trading:
                    rsi = r.rsi_15m  # Используем 15-минутный RSI
                    
                    # Если RSI > 75 (перекуплен) - помечаем что LONG запрещен
                    if rsi > self.RSI_OVERBOUGHT:
                        logger.info(f"{r.symbol}: RSI={rsi:.1f} > {self.RSI_OVERBOUGHT} (overbought), LONG blocked")
                        r.long_blocked = True
                        r.block_reason = f"RSI overbought ({rsi:.1f})"
                    
                    # Если RSI < 25 (перепродан) - помечаем что SHORT запрещен
                    elif rsi < self.RSI_OVERSOLD:
                        logger.info(f"{r.symbol}: RSI={rsi:.1f} < {self.RSI_OVERSOLD} (oversold), SHORT blocked")
                        r.short_blocked = True
                        r.block_reason = f"RSI oversold ({rsi:.1f})"
                
                market_data_list.append(r)
        
        logger.info(f"Got dual market data for {len(market_data_list)} symbols (with RSI filter)")
        
        return market_data_list
    
    async def execute_signals(self, signals: List[TradingSignal]) -> List[Trade]:
        """Execute trading signals"""
        executed_trades = []
        
        if not self.trading_enabled:
            logger.warning("Auto-trading is disabled")
            return executed_trades
        
        if not signals:
            return executed_trades
        
        signals_to_execute = signals[:trading_config.max_open_positions]
        
        # Check current positions from exchange
        current_positions = await self.market.get_positions()
        exchange_symbols = {p.symbol for p in current_positions}
        
        # Check open trades from database
        db_trades = await db_manager.get_open_trades()
        db_symbols = {t.symbol for t in db_trades}
        
        # Combined check
        all_open_symbols = exchange_symbols | db_symbols
        
        if len(current_positions) >= trading_config.max_open_positions:
            logger.warning(f"Maximum positions reached ({len(current_positions)}/{trading_config.max_open_positions})")
            return executed_trades
        
        # Get deposit amount for real trading
        trade_amount = 0.0
        if not self._user_demo_mode and self._user_id:
            user_keys = await db_manager.get_user_keys(self._user_id)
            trade_amount = user_keys.deposit_amount
        
        for signal in signals_to_execute:
            # Skip if already in position (exchange OR database)
            if signal.symbol in all_open_symbols:
                logger.info(f"Already in position for {signal.symbol} (exchange={signal.symbol in exchange_symbols}, db={signal.symbol in db_symbols})")
                continue
            
            logger.info(f"Executing: {signal.symbol} {signal.side}")
            
            trade = await self.executor.place_order(
                symbol=signal.symbol,
                side=signal.side,
                leverage=self.current_leverage,
                price=signal.entry,
                take_profit=signal.tp,
                stop_loss=signal.sl,
                confidence_score=signal.confidence_score,
                ai_reasoning=signal.reasoning,
                trade_amount=trade_amount,
                user_id=self._user_id
            )
            
            if trade:
                executed_trades.append(trade)
                all_open_symbols.add(signal.symbol)  # Prevent duplicate
                logger.info(f"Trade executed: {signal.symbol}")
                
                # Send swing notification if swing mode
                if self.position_type == "Свинг":
                    await self.send_swing_notification(trade, is_opening=True)
                
                # Activate position management (30-second AI analysis)
                await self.activate_position_management(signal.symbol, signal.side)
        
        return executed_trades
    
    async def run_scan(self) -> Dict:
        """Run complete market scan"""
        
        if not self.trading_enabled:
            logger.info("Scan skipped: trading disabled")
            return {
                "status": "disabled",
                "message": "Auto-trading is disabled",
                "symbols_analyzed": 0,
                "signals_generated": 0,
                "trades_executed": 0
            }
        
        if self.is_scanning:
            logger.warning("Scan already in progress")
            return {
                "status": "skipped",
                "message": "Scan already in progress",
                "symbols_analyzed": 0,
                "signals_generated": 0,
                "trades_executed": 0
            }
        
        self.is_scanning = True
        scan_start = datetime.now()
        
        try:
            logger.info(f"=== STARTING MARKET SCAN at {scan_start.isoformat()} ===")
            
            # Step 1: Get market data
            market_data_list = await self.get_market_data()
            
            if not market_data_list:
                return {
                    "status": "error",
                    "message": "No data for analysis",
                    "symbols_analyzed": 0,
                    "signals_generated": 0,
                    "trades_executed": 0
                }
            
            logger.info(f"Step 1: {len(market_data_list)} symbols analyzed")
            
            # Step 2: AI Analysis (pass position_type)
            signals = await self.analyzer.analyze_market(market_data_list, position_type=self.position_type)
            logger.info(f"Step 2: {len(signals)} signals generated (position_type: {self.position_type})")
            
            # Step 3: Execute signals
            executed_trades = await self.execute_signals(signals)
            logger.info(f"Step 3: {len(executed_trades)} trades executed")
            
            result = {
                "status": "success",
                "symbols_analyzed": len(market_data_list),
                "signals_generated": len(signals),
                "trades_executed": len(executed_trades),
                "signals": [asdict(s) for s in signals],
                "trades": [asdict(t) for t in executed_trades],
                "timestamp": datetime.now().isoformat(),
                "scan_duration_sec": (datetime.now() - scan_start).total_seconds()
            }
            
            logger.info(f"=== SCAN COMPLETE in {result['scan_duration_sec']:.1f}s ===")
            return result
        
        except Exception as e:
            logger.error(f"Error in market scan: {e}")
            return {
                "status": "error",
                "message": str(e),
                "symbols_analyzed": 0,
                "signals_generated": 0,
                "trades_executed": 0
            }
        
        finally:
            self.is_scanning = False
    
    async def manage_open_position(self, symbol: str) -> Dict:
        """
        Manage an open position using AI in "Сопровождение" (Manage) mode.
        This method analyzes the open position every 30 seconds and decides whether to:
        - hold: Continue holding the position
        - adjust_tpsl: Adjust take profit / stop loss levels
        - close_now: Close the position immediately
        
        Args:
            symbol: The trading symbol to manage
            
        Returns:
            Dict with action results
        """
        if not self.trading_enabled:
            logger.info("Position management skipped: trading disabled")
            return {"status": "disabled", "action": "none"}
        
        logger.info(f"=== MANAGING POSITION for {symbol} ===")
        
        try:
            # Ensure client is initialized
            client = await self._ensure_client()
            if client is None:
                logger.warning("No client available for position management")
                return {"status": "error", "action": "none", "reason": "no_client"}
            
            # Get current position data
            positions = await self.market.get_positions()
            position = next((p for p in positions if p.symbol == symbol), None)
            
            if not position:
                logger.info(f"Position for {symbol} not found - position may be closed")
                # Deactivate position management
                await self.deactivate_position_management()
                return {"status": "closed", "action": "none"}
            
            # Get market data for the symbol
            dual_data = await self.market.get_dual_market_data(symbol)
            
            if not dual_data:
                logger.warning(f"No market data for {symbol}, skipping manage")
                return {"status": "error", "action": "none", "reason": "no_market_data"}
            
            # Build analysis prompt for "Сопровождение" mode
            prompt = self._build_manage_prompt(symbol, position, dual_data)
            
            # Call AI with manage mode prompt
            from openai import OpenAI
            from ..config import settings
            
            ai_client = OpenAI(
                api_key=settings.OPENAI_API_KEY,
                base_url=settings.OPENROUTER_BASE_URL
            )
            
            response = await asyncio.to_thread(
                ai_client.chat.completions.create,
                model=settings.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": ai_prompts.market_analysis_system},
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"},
                temperature=0.2,
                max_tokens=2000
            )
            
            content = response.choices[0].message.content.strip()
            logger.info(f"AI Manage Response: {content[:300]}...")
            
            # Parse AI response
            result = json.loads(content)
            
            action = result.get("action", "hold")
            reasoning = result.get("reasoning", "")
            
            logger.info(f"AI Decision for {symbol}: {action} - {reasoning}")
            
            if action == "hold":
                return {"status": "success", "action": "hold", "reasoning": reasoning}
            
            elif action == "adjust_tpsl":
                new_tp = result.get("new_take_profit")
                new_sl = result.get("new_stop_loss")
                
                if new_tp or new_sl:
                    logger.info(f"Adjusting TP/SL for {symbol}: TP={new_tp}, SL={new_sl}")
                    await order_executor.modify_tpsl(
                        symbol=symbol,
                        take_profit=float(new_tp) if new_tp else None,
                        stop_loss=float(new_sl) if new_sl else None
                    )
                
                return {"status": "success", "action": "adjust_tpsl", "new_tp": new_tp, "new_sl": new_sl, "reasoning": reasoning}
            
            elif action == "close_now":
                logger.info(f"AI requested immediate close for {symbol}")
                close_result = await order_executor.close_position(symbol, position.side)
                
                if close_result:
                    # Deactivate position management
                    await self.deactivate_position_management()
                    
                return {"status": "success", "action": "close_now", "reasoning": reasoning}
            
            return {"status": "success", "action": action, "reasoning": reasoning}
        
        except Exception as e:
            logger.error(f"Error in manage_open_position for {symbol}: {e}")
            return {"status": "error", "action": "none", "reason": str(e)}
    
    def _build_manage_prompt(self, symbol: str, position, dual_data) -> str:
        """Build prompt for position management mode"""
        
        side = position.side.upper()
        entry_price = position.entry_price
        current_price = position.mark_price
        tp = position.take_profit
        sl = position.stop_loss
        
        # Calculate PnL
        if side == "LONG":
            pnl_pct = ((current_price - entry_price) / entry_price) * 100
        else:
            pnl_pct = ((entry_price - current_price) / entry_price) * 100
        
        prompt = f"""
## 🎯 РЕЖИМ СОПРОВОЖДЕНИЯ ПОЗИЦИИ

Текущая позиция:
- **Символ:** {symbol}
- **Направление:** {side}
- **Цена входа:** {entry_price:.6f}
- **Текущая цена:** {current_price:.6f}
- **Take Profit:** {tp:.6f} (если установлен)
- **Stop Loss:** {sl:.6f} (если установлен)
- **PnL:** {pnl_pct:+.2f}%

Рыночные данные:
- **Цена (Futures):** {dual_data.futures_price:.6f}
- **RSI (15M):** {dual_data.rsi_15m:.1f}
- **RSI (1H):** {dual_data.rsi_1h:.1f}
- **Изменение 1Ч:** {dual_data.price_change_1h:+.2f}%
- **Изменение 24Ч:** {dual_data.price_change_24h:+.2f}%
- **Объём 24Ч:** {dual_data.volume_24h/1_000_000:.1f}M USDT

---

Проанализируй позицию и прими решение:
1. **hold** - Держать позицию, если тренд и структура подтверждают сделку
2. **adjust_tpsl** - Изменить TP/SL, если изменилась карта ликвидности
3. **close_now** - Закрыть немедленно, если появились признаки разворота

Верни JSON:
{{
  "mode": "manage",
  "symbol": "{symbol}",
  "action": "hold" | "adjust_tpsl" | "close_now",
  "new_take_profit": number (только для adjust_tpsl),
  "new_stop_loss": number (только для adjust_tpsl),
  "reasoning": "твоё обоснование"
}}
"""
        return prompt
    
    async def activate_position_management(self, symbol: str, side: str):
        """Activate 30-second position management job"""
        from .scheduler import task_scheduler
        
        self.open_position_symbol = symbol
        self.open_position_side = side
        self.position_mode = "manage"
        
        # Tell scheduler to start the 30-second job
        await task_scheduler.start_position_management(symbol)
        
        logger.info(f"Position management ACTIVATED for {symbol} ({side})")
    
    async def deactivate_position_management(self):
        """Deactivate 30-second position management job"""
        from .scheduler import task_scheduler
        
        if self.open_position_symbol:
            logger.info(f"Position management DEACTIVATED for {self.open_position_symbol}")
        
        self.open_position_symbol = None
        self.open_position_side = None
        self.position_mode = "search"
        
        # Tell scheduler to stop the 30-second job
        await task_scheduler.stop_position_management()
    
    async def toggle_trading(self, enabled: bool) -> bool:
        """Toggle auto-trading mode"""
        self.trading_enabled = enabled
        await db_manager.save_setting("trading_enabled", "1" if enabled else "0")
        logger.info(f"Auto-trading {'ENABLED' if enabled else 'DISABLED'}")
        return enabled
    
    async def toggle_demo_mode(self, enabled: bool) -> bool:
        """Toggle demo mode"""
        self.demo_mode = enabled
        await db_manager.save_setting("demo_mode", "1" if enabled else "0")
        # Reset client so it will be re-initialized with new mode
        self._client = None
        logger.info(f"Demo mode {'enabled' if enabled else 'disabled'}")
        return enabled
    
    def set_leverage(self, leverage: int) -> bool:
        """Set current leverage"""
        if 1 <= leverage <= trading_config.max_leverage:
            self.current_leverage = leverage
            logger.info(f"Leverage set to {leverage}x")
            return True
        return False
    
    def set_position_type(self, position_type: str) -> bool:
        """Set position type (Скальп or Свинг)"""
        if position_type in ["Скальп", "Свинг"]:
            self.position_type = position_type
            logger.info(f"Position type set to {position_type}")
            return True
        return False
    
    async def send_swing_notification(self, trade, is_opening: bool = True, close_reason: str = None):
        """Send swing position notification"""
        from .scheduler import task_scheduler
        
        if not task_scheduler.bot:
            logger.warning("Bot not set for swing notification")
            return
        
        try:
            side = trade.side.upper() if hasattr(trade, 'side') else trade.get('side', 'UNKNOWN').upper()
            side_emoji = "🟢" if side == "LONG" else "🔴"
            symbol = trade.symbol if hasattr(trade, 'symbol') else trade.get('symbol', 'UNKNOWN')
            entry = trade.entry_price if hasattr(trade, 'entry_price') else trade.get('entry_price', 0)
            leverage = trade.leverage if hasattr(trade, 'leverage') else trade.get('leverage', 1)
            
            if is_opening:
                # Swing position opened
                message = f"""🌊 <b>СВИНГ ПОЗИЦИЯ ОТКРЫТА</b>

📈 <b>Пара:</b> #{symbol}
🚀 <b>Направление:</b> {side_emoji} {side} {leverage}x
📍 <b>Вход:</b> {entry:.6f}
⏱️ <b>Горизонт:</b> Среднесрок
"""
            else:
                # Swing position closed
                pnl = trade.pnl if hasattr(trade, 'pnl') else 0
                pnl_pct = trade.pnl_percentage if hasattr(trade, 'pnl_percentage') else 0
                exit_price = trade.exit_price if hasattr(trade, 'exit_price') else 0
                
                pnl_emoji = "🟢" if pnl >= 0 else "🔴"
                profit_text = "ПРОФИТ" if pnl >= 0 else "УБЫТОК"
                
                message = f"""🌊 <b>СВИНГ ПОЗИЦИЯ ЗАКРЫТА</b>

📈 <b>Пара:</b> #{symbol}
🎯 <b>Свинг позиция:</b> {side_emoji} {side} {leverage}x
💰 <b>{profit_text}:</b> {pnl_emoji} {pnl_pct:+.2f}% | {pnl:+.2f}$
📍 <b>Вход по цене:</b> {entry:.6f}
"""
            
            # Send to user if available
            if self._user_id:
                try:
                    await task_scheduler.bot.send_message(
                        chat_id=self._user_id,
                        text=message,
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.error(f"Error sending swing notification to user: {e}")
            
            logger.info(f"Swing notification sent: {'opened' if is_opening else 'closed'} {symbol}")
        
        except Exception as e:
            logger.error(f"Error sending swing notification: {e}")


# Singleton instance
market_scanner = MarketScanner()
