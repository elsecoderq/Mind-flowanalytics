"""
Scheduler - Background task scheduling
"""
import asyncio
import logging
import random
from datetime import datetime
from typing import Optional, Callable, Dict, Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from ..config import trading_config, settings
from ..database import db_manager
from ..exchange import BybitClient, market_data, order_executor
from ..utils.calculations import calculate_atr

logger = logging.getLogger(__name__)

# Close reason constants
CLOSE_REASON_TP = "take_profit"
CLOSE_REASON_SL = "stop_loss"
CLOSE_REASON_TRIGGER = "trigger_price"
CLOSE_REASON_MANUAL = "manual"
CLOSE_REASON_LIQUIDATION = "liquidation"
CLOSE_REASON_AI_CLOSE = "ai_close"
CLOSE_REASON_UNKNOWN = "unknown"


class TaskScheduler:
    """Background task scheduler"""
    
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        
        self.scheduler: Optional[AsyncIOScheduler] = None
        self.bot = None
        self._running = False
        self._position_management_active = False
        self._managed_symbol: Optional[str] = None
        self._auto_profit_enabled = True
        self._auto_profit_interval_min = 30  # Default min interval in minutes
        self._auto_profit_interval_max = 60  # Default max interval in minutes
    
    async def _get_user_client(self) -> Optional[BybitClient]:
        """Get client with user's API keys (set via market_scanner)"""
        from .scanner import market_scanner
        return await market_scanner._ensure_client()
    
    def setup(self, bot=None) -> AsyncIOScheduler:
        """Setup scheduler with jobs"""
        self.bot = bot
        self.scheduler = AsyncIOScheduler()
        
        # Position checking job
        self.scheduler.add_job(
            self.check_positions_job,
            IntervalTrigger(seconds=12),
            id='check_positions',
            replace_existing=True
        )
        
        # Market scanning job
        self.scheduler.add_job(
            self.scan_market_job,
            IntervalTrigger(minutes=trading_config.scan_interval_minutes),
            id='market_scan',
            replace_existing=True
        )
        
        # Position management job (30-second AI analysis for open positions)
        self.scheduler.add_job(
            self.position_management_job,
            IntervalTrigger(seconds=30),
            id='position_management',
            replace_existing=True
        )
        # Start in paused state - will be activated when position opens
        self.scheduler.pause_job('position_management')
        
        # Auto profit generation job (every 30-60 minutes randomly)
        self.scheduler.add_job(
            self.auto_profit_job,
            IntervalTrigger(minutes=random.randint(30, 60)),
            id='auto_profit',
            replace_existing=True
        )
        
        logger.info("Scheduler configured")
        return self.scheduler
    
    def start(self):
        """Start the scheduler"""
        if self.scheduler and not self._running:
            self.scheduler.start()
            self._running = True
            logger.info("Scheduler started")
    
    def stop(self):
        """Stop the scheduler"""
        if self.scheduler and self._running:
            self.scheduler.shutdown(wait=False)
            self._running = False
            logger.info("Scheduler stopped")
    
    @property
    def is_running(self) -> bool:
        return self._running
    
    async def start_position_management(self, symbol: str):
        """Activate 30-second position management job for a symbol"""
        if not self.scheduler:
            logger.warning("Scheduler not initialized")
            return
        
        self._position_management_active = True
        self._managed_symbol = symbol
        
        # Resume the position management job
        try:
            self.scheduler.resume_job('position_management')
            logger.info(f"Position management job RESUMED for {symbol}")
        except Exception as e:
            logger.error(f"Error resuming position management job: {e}")
    
    async def stop_position_management(self):
        """Deactivate 30-second position management job"""
        if not self.scheduler:
            logger.warning("Scheduler not initialized")
            return
        
        self._position_management_active = False
        self._managed_symbol = None
        
        # Pause the position management job
        try:
            self.scheduler.pause_job('position_management')
            logger.info("Position management job PAUSED")
        except Exception as e:
            logger.error(f"Error pausing position management job: {e}")
    
    async def position_management_job(self):
        """Scheduled job for managing open positions every 30 seconds"""
        from .scanner import market_scanner
        
        if not self._position_management_active or not self._managed_symbol:
            logger.debug("Position management skipped: no active position")
            return
        
        if not market_scanner.trading_enabled:
            logger.debug("Position management skipped: trading disabled")
            return
        
        logger.info(f"Running position management for {self._managed_symbol}...")
        
        try:
            # Check if position still exists
            positions = await market_data.get_positions()
            position = next((p for p in positions if p.symbol == self._managed_symbol), None)
            
            if not position:
                # Position was closed externally (by TP/SL or manually)
                logger.info(f"Position {self._managed_symbol} no longer exists - deactivating management")
                await self.stop_position_management()
                return
            
            result = await market_scanner.manage_open_position(self._managed_symbol)
            
            action = result.get("action", "none")
            logger.info(f"Position management result: {action}")
            
            # If position was closed, deactivate management
            if action == "close_now" or result.get("status") == "closed":
                await self.stop_position_management()
                logger.info(f"Position closed, management deactivated")
        
        except asyncio.CancelledError:
            logger.info("Position management job cancelled")
        except Exception as e:
            logger.error(f"Error in position management job: {e}")
    
    async def scan_market_job(self):
        """Scheduled market scan"""
        from .scanner import market_scanner
        
        if not market_scanner.trading_enabled:
            logger.debug("Scheduled scan skipped: trading disabled")
            return
        
        logger.info("Running scheduled market scan...")
        
        try:
            result = await market_scanner.run_scan()
            
            trades = result.get("trades_executed", 0)
            signals = result.get("signals_generated", 0)
            
            if trades > 0:
                logger.info(f"Scheduled scan: {trades} trades, {signals} signals")
                # Отправка уведомлений о новых сделках
                executed_trades = result.get("trades", [])
                from .scanner import market_scanner
                user_info = market_scanner.get_user_info()
                for trade in executed_trades:
                    await self.send_trade_notification(
                        user_id=user_info.get("user_id"),
                        user_name=user_info.get("user_name"),
                        trade=trade,
                        demo_mode=user_info.get("demo_mode", False)
                    )
                    
                    # Send swing notification if swing mode
                    if market_scanner.position_type == "Свинг":
                        await market_scanner.send_swing_notification(trade, is_opening=True)
        except asyncio.CancelledError:
            # Задача отменена - это нормально при остановке
            logger.info("Scheduled scan cancelled")
        except Exception as e:
            logger.error(f"Error in scheduled scan: {e}")
    
    async def send_trade_notification(self, user_id: int, user_name: str, trade: dict, demo_mode: bool = False):
        """Отправка уведомления администраторам о новой сделке"""
        if not self.bot:
            logger.warning("Bot not set, cannot send trade notification")
            return
        
        if not settings.TELEGRAM_ADMIN_IDS:
            logger.warning("Admin IDs not configured, skipping trade notification")
            return
        
        try:
            symbol = trade.get("symbol", "Unknown")
            side = trade.get("side", "unknown").upper()
            entry_price = float(trade.get("entry_price", 0))
            qty = float(trade.get("qty", 0))
            leverage = trade.get("leverage", 1)
            position_value = entry_price * qty
            
            mode_emoji = "🧪" if demo_mode else "💰"
            mode_text = "DEMO" if demo_mode else "REAL"
            side_emoji = "🟢" if side == "LONG" else "🔴"
            
            message = f"""🔔 <b>НОВАЯ СДЕЛКА ОТКРЫТА</b>

👤 <b>Пользователь:</b> @{user_name or f"user_{user_id}"} (ID: <code>{user_id}</code>)
📋 <b>Режим:</b> {mode_emoji} {mode_text}

📈 <b>Пара:</b> #{symbol}
🎯 <b>Направление:</b> {side_emoji} {side}
📊 <b>Плечо:</b> {leverage}x
💰 <b>Цена входа:</b> <code>{entry_price:.6f}</code>
💵 <b>Объём позиции:</b> <code>{position_value:.2f} USDT</code>
⏰ <b>Время:</b> {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"""
            
            for admin_id in settings.TELEGRAM_ADMIN_IDS:
                try:
                    await self.bot.send_message(
                        chat_id=admin_id,
                        text=message,
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.error(f"Error sending trade notification to admin {admin_id}: {e}")
            
            logger.info(f"Trade notification sent to admins for {symbol}")
        
        except Exception as e:
            logger.error(f"Error sending trade notification: {e}")
    
    async def check_positions_job(self):
        """Check positions for TP/SL and manual closes"""
        try:
            # Get client with user's API keys
            client = await self._get_user_client()
            if client is None:
                logger.debug("Skipping check_positions_job: no user API keys set")
                return
            
            # Get exchange positions
            exchange_positions = await market_data.get_positions()
            exchange_symbols = {p.symbol for p in exchange_positions}
            
            # Get DB trades
            db_trades = await db_manager.get_open_trades()
            
            # Check for manual closes
            for trade in db_trades:
                if trade.status in ("processing_close", "closed"):
                    continue
                
                if trade.symbol not in exchange_symbols:
                    logger.info(f"Position closed outside bot: {trade.symbol}")
                    
                    await db_manager.update_trade(trade.id, status="processing_close")
                    
                    closed_data = await order_executor.get_closed_pnl(
                        trade.symbol,
                        start_time=datetime.now().timestamp() - 60
                    )
                    
                    if closed_data:
                        await db_manager.update_trade(
                            trade.id,
                            status="closed",
                            exit_price=float(closed_data['avgExitPrice']),
                            pnl=float(closed_data['closedPnl']),
                            pnl_percentage=float(closed_data.get('pnlPercentage', 0)),
                            close_time=datetime.now().isoformat()
                        )
                        
                        # Send INSTANT notification about closed trade (manual close)
                        from .scanner import market_scanner
                        user_info = market_scanner.get_user_info()
                        await self.send_trade_closed_notification(
                            user_id=user_info.get("user_id"),
                            user_name=user_info.get("user_name"),
                            trade=trade,
                            closed_data=closed_data,
                            demo_mode=user_info.get("demo_mode", False),
                            close_reason=CLOSE_REASON_MANUAL
                        )
                        
                        # Send swing notification if swing mode
                        if market_scanner.position_type == "Свинг":
                            await market_scanner.send_swing_notification(trade, is_opening=False, close_reason=CLOSE_REASON_MANUAL)
                    else:
                        await db_manager.update_trade(trade.id, status="unknown")
            
            # Check TP/SL hits - send INSTANT notifications
            for position in exchange_positions:
                current_price = position.mark_price
                
                tp_hit = False
                sl_hit = False
                close_reason = CLOSE_REASON_UNKNOWN
                
                if position.side == "long":
                    if position.take_profit > 0 and current_price >= position.take_profit:
                        tp_hit = True
                        close_reason = CLOSE_REASON_TP
                    if position.stop_loss > 0 and current_price <= position.stop_loss:
                        sl_hit = True
                        close_reason = CLOSE_REASON_SL
                else:
                    if position.take_profit > 0 and current_price <= position.take_profit:
                        tp_hit = True
                        close_reason = CLOSE_REASON_TP
                    if position.stop_loss > 0 and current_price >= position.stop_loss:
                        sl_hit = True
                        close_reason = CLOSE_REASON_SL
                
                if tp_hit or sl_hit:
                    logger.info(f"Position {position.symbol}: TP={tp_hit}, SL={sl_hit}, reason={close_reason}")
                    
                    # Close position and get trade data
                    closed_trade = await order_executor.close_position(position.symbol, position.side)
                    
                    # Send INSTANT notification WITHOUT DELAY
                    if closed_trade:
                        from .scanner import market_scanner
                        user_info = market_scanner.get_user_info()
                        
                        # Get position info before it's gone
                        position_info = {
                            "symbol": position.symbol,
                            "side": position.side,
                            "leverage": position.leverage,
                            "entry_price": position.entry_price,
                            "take_profit": position.take_profit,
                            "stop_loss": position.stop_loss
                        }
                        
                        # Get closed PnL
                        closed_data = await order_executor.get_closed_pnl(
                            position.symbol,
                            start_time=datetime.now().timestamp() - 10
                        )
                        
                        if closed_data:
                            await self.send_trade_closed_notification(
                                user_id=user_info.get("user_id"),
                                user_name=user_info.get("user_name"),
                                trade=closed_trade,
                                closed_data=closed_data,
                                demo_mode=user_info.get("demo_mode", False),
                                close_reason=close_reason,
                                position_info=position_info
                            )
                            
                            # Send swing notification if swing mode
                            if market_scanner.position_type == "Свинг":
                                await market_scanner.send_swing_notification(closed_trade, is_opening=False, close_reason=close_reason)
                    
                    # Deactivate position management if this was our managed symbol
                    if self._managed_symbol == position.symbol:
                        await self.stop_position_management()
            
            # Trailing stop
            await self._update_trailing_stops(exchange_positions)
            
            # Check if our managed position still exists
            if self._position_management_active and self._managed_symbol:
                if self._managed_symbol not in exchange_symbols:
                    logger.info(f"Managed position {self._managed_symbol} closed externally - deactivating management")
                    await self.stop_position_management()
            
            # Check liquidation risk
            closed = await order_executor.check_liquidation_risk(exchange_positions)
            if closed:
                logger.warning(f"Auto-closed due to liquidation: {closed}")
                
                # Send liquidation notifications
                for close_info in closed:
                    from .scanner import market_scanner
                    user_info = market_scanner.get_user_info()
                    
                    # Get position info
                    position = next((p for p in exchange_positions if p.symbol == close_info.get("symbol")), None)
                    if position:
                        position_info = {
                            "symbol": position.symbol,
                            "side": position.side,
                            "leverage": position.leverage,
                            "entry_price": position.entry_price,
                            "take_profit": position.take_profit,
                            "stop_loss": position.stop_loss
                        }
                        
                        closed_data = await order_executor.get_closed_pnl(
                            position.symbol,
                            start_time=datetime.now().timestamp() - 10
                        )
                        
                        if closed_data:
                            await self.send_trade_closed_notification(
                                user_id=user_info.get("user_id"),
                                user_name=user_info.get("user_name"),
                                trade=position,
                                closed_data=closed_data,
                                demo_mode=user_info.get("demo_mode", False),
                                close_reason=CLOSE_REASON_LIQUIDATION,
                                position_info=position_info
                            )
                            
                            # Send swing notification if swing mode
                            if market_scanner.position_type == "Свинг":
                                await market_scanner.send_swing_notification(position, is_opening=False, close_reason=CLOSE_REASON_LIQUIDATION)
            
            # Update balance
            balance_info = await market_data.get_balance()
            await db_manager.save_balance(balance_info.total_balance)
        
        except asyncio.CancelledError:
            # Задача отменена - это нормально при остановке
            logger.info("Check positions job cancelled")
        except Exception as e:
            logger.error(f"Error in check positions job: {e}")
    
    async def _update_trailing_stops(self, positions):
        """Update trailing stops for positions"""
        for position in positions:
            # Get klines for ATR
            klines = await market_data.get_kline(position.symbol, interval="15", limit=20)
            if not klines:
                continue
            
            atr = calculate_atr(klines)
            if atr <= 0:
                continue
            
            new_sl = 0.0
            current_sl = position.stop_loss
            
            if position.side == "long":
                new_sl = position.mark_price - (atr * trading_config.trailing_atr_multiplier)
                if new_sl > current_sl and current_sl > 0:
                    logger.info(f"Trailing SL {position.symbol} LONG: {current_sl:.4f} -> {new_sl:.4f}")
                    await order_executor.modify_tpsl(symbol=position.symbol, stop_loss=new_sl)
                elif current_sl == 0:
                    await order_executor.modify_tpsl(symbol=position.symbol, stop_loss=new_sl)
            
            elif position.side == "short":
                new_sl = position.mark_price + (atr * trading_config.trailing_atr_multiplier)
                if new_sl < current_sl and current_sl > 0:
                    logger.info(f"Trailing SL {position.symbol} SHORT: {current_sl:.4f} -> {new_sl:.4f}")
                    await order_executor.modify_tpsl(symbol=position.symbol, stop_loss=new_sl)
                elif current_sl == 0:
                    await order_executor.modify_tpsl(symbol=position.symbol, stop_loss=new_sl)
    
    async def _send_close_notification(self, trade, closed_data):
        """Send trade close notification"""
        from ..utils.formatters import format_price, get_pnl_emoji
        
        pnl = float(closed_data['closedPnl'])
        pnl_pct = float(closed_data.get('pnlPercentage', 0))
        exit_price = float(closed_data['avgExitPrice'])
        
        is_breakeven = abs(pnl) < 0.01
        
        if is_breakeven:
            result_text = "В БЕЗУБЫТКЕ"
            emoji = "⚪️"
        elif pnl > 0:
            result_text = "ПРОФИТ"
            emoji = "✅"
        else:
            result_text = "УБЫТОК"
            emoji = "❌"
        
        pnl_sign = "+" if pnl > 0 else ""
        entry_fmt = format_price(trade.entry_price)
        exit_fmt = format_price(exit_price)
        
        msg = f"""{emoji} <b>СДЕЛКА ЗАКРЫТА: {result_text}</b>

💰 <b>Результат:</b> {pnl_sign}{pnl:.2f} USDT ({pnl_sign}{pnl_pct:.2f}%)
📈 <b>Пара:</b> #{trade.symbol}
🚀 <b>Тип:</b> {trade.side.upper()} {trade.leverage}x
🏁 <b>Вход:</b> {entry_fmt} | <b>Выход:</b> {exit_fmt}
"""
        
        for admin_id in settings.TELEGRAM_ADMIN_IDS:
            try:
                await self.bot.send_message(
                    chat_id=admin_id,
                    text=msg,
                    parse_mode="HTML"
                )
            except Exception as e:
                logger.error(f"Error sending notification to admin {admin_id}: {e}")
    
    async def send_trade_closed_notification(self, user_id: int, user_name: str, trade, closed_data: dict, demo_mode: bool = False):
        """Отправка уведомления администраторам о закрытии сделки"""
        if not self.bot:
            logger.warning("Bot not set, cannot send trade closed notification")
            return
        
        if not settings.TELEGRAM_ADMIN_IDS:
            logger.warning("Admin IDs not configured, skipping trade closed notification")
            return
        
        try:
            pnl = float(closed_data['closedPnl'])
            pnl_pct = float(closed_data.get('pnlPercentage', 0))
            exit_price = float(closed_data['avgExitPrice'])
            
            mode_emoji = "🧪" if demo_mode else "💰"
            mode_text = "DEMO" if demo_mode else "REAL"
            side_emoji = "🟢" if trade.side.lower() == "long" else "🔴"
            pnl_emoji = "🟢" if pnl >= 0 else "🔴"
            
            message = f"""🔔 <b>СДЕЛКА ЗАКРЫТА</b>
─
👤 <b>Пользователь:</b> @{user_name or f"user_{user_id}"} (ID: <code>{user_id}</code>)
📋 <b>Режим:</b> {mode_emoji} {mode_text}

📈 <b>Пара:</b> #{trade.symbol}
🎯 <b>Направление:</b> {side_emoji} {trade.side.upper()}
📊 <b>Плечо:</b> {trade.leverage}x
💰 <b>Цена входа:</b> {trade.entry_price:.6f}
🏁 <b>Цена выхода:</b> {exit_price:.6f}
💵 <b>Профит:</b> {pnl_emoji} {pnl:+.2f} USDT ({pnl_pct:+.1f}%)
⏰ <b>Время:</b> {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"""
            
            for admin_id in settings.TELEGRAM_ADMIN_IDS:
                try:
                    await self.bot.send_message(
                        chat_id=admin_id,
                        text=message,
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.error(f"Error sending trade closed notification to admin {admin_id}: {e}")
            
            logger.info(f"Trade closed notification sent to admins for {trade.symbol}")
            
            # Рассылка прибыли всем пользователям - отправляем только от 5%
            if pnl > 0 and pnl_pct >= 5.0:
                await self._send_profit_to_all_users(
                    profit_amount=pnl,
                    profit_percent=pnl_pct,
                    username=user_name or f"user_{user_id}",
                    symbol=trade.symbol,
                    side=trade.side
                )
        
        except Exception as e:
            logger.error(f"Error sending trade closed notification: {e}")
    
    async def _send_profit_to_all_users(self, profit_amount: float, profit_percent: float, username: str, symbol: str, side: str):
        """Отправить уведомление о прибыли ВСЕМ пользователям бота"""
        try:
            from ..bot.generate_profit import send_profit_to_all_users
            
            result = await send_profit_to_all_users(
                context=self.bot.context if hasattr(self.bot, 'context') else self.bot,
                profit_amount=profit_amount,
                profit_percent=profit_percent,
                username=username,
                symbol=symbol,
                side=side
            )
            
            logger.info(f"Profit broadcast result: {result}")
            
        except Exception as e:
            logger.error(f"Error sending profit to all users: {e}", exc_info=True)
    
    async def auto_profit_job(self):
        """Автоматическая генерация и отправка случайного профита"""
        try:
            # Check if auto profit is enabled
            if not self._auto_profit_enabled:
                logger.debug("Auto profit is disabled, skipping")
                return
            
            from ..bot.generate_profit import send_auto_profit
            
            logger.info("Running auto profit generation...")
            
            result = await send_auto_profit(
                context=self.bot.context if hasattr(self.bot, 'context') else self.bot
            )
            
            if result.get("sent", 0) > 0:
                generated = result.get("generated_data", {})
                logger.info(
                    f"Auto profit sent: {generated.get('username')} "
                    f"+{generated.get('profit_amount'):.2f} USDT "
                    f"({generated.get('profit_percent'):.1f}%) "
                    f"on {generated.get('symbol')} {generated.get('side')}"
                )
            else:
                logger.info(f"Auto profit not sent: {result.get('reason', 'unknown')}")
            
            # Перепланируем задачу с новым случайным интервалом
            if self.scheduler and self.scheduler.get_job('auto_profit'):
                new_interval = random.randint(self._auto_profit_interval_min, self._auto_profit_interval_max)
                self.scheduler.reschedule_job(
                    'auto_profit',
                    trigger=IntervalTrigger(minutes=new_interval)
                )
                logger.debug(f"Rescheduled auto_profit job for {new_interval} minutes")
                
        except Exception as e:
            logger.error(f"Error in auto profit job: {e}", exc_info=True)
    
    def set_auto_profit_interval(self, min_minutes: int, max_minutes: int):
        """Установить интервал для авто-профита"""
        self._auto_profit_interval_min = min_minutes
        self._auto_profit_interval_max = max_minutes
        self._auto_profit_enabled = True
        
        # Перепланируем задачу с новым интервалом
        if self.scheduler and self.scheduler.get_job('auto_profit'):
            new_interval = random.randint(min_minutes, max_minutes)
            self.scheduler.reschedule_job(
                'auto_profit',
                trigger=IntervalTrigger(minutes=new_interval)
            )
            logger.info(f"Auto profit interval set to {min_minutes}-{max_minutes} minutes")
    
    def disable_auto_profit(self):
        """Отключить авто-профит"""
        self._auto_profit_enabled = False
        logger.info("Auto profit disabled")


# Singleton instance
task_scheduler = TaskScheduler()
