"""
Order Executor - Placing and managing orders on Bybit
"""
import asyncio
import logging
from datetime import datetime
from typing import Optional, List, Callable

from ..config import trading_config
from ..database import Trade, db_manager
from ..database.models import PositionInfo
from .client import BybitClient
from .market import market_data

logger = logging.getLogger(__name__)

# Минимальная стоимость ордера на Bybit (с небольшим запасом)
MIN_ORDER_VALUE_USDT = 5.0
# Буфер для комиссий и проскальзывания (2% - увеличен для покрытия комиссии закрытия)
ORDER_BUFFER_PERCENT = 0.02
# Фиксированный вычет для покрытия комиссий (Bybit блокирует часть средств под комиссию закрытия)
ORDER_BUFFER_FIXED_USDT = 0.1


class OrderExecutor:
    """Order execution operations"""
    
    def __init__(self):
        self._client: Optional[BybitClient] = None
        self.market = market_data
        self.trade_closed_callback: Optional[Callable] = None
        # Кэш максимального плеча по символам
        self._max_leverage_cache: dict = {}
    
    def set_client(self, client: BybitClient):
        """Set the client for operations"""
        self._client = client
    
    async def _ensure_client(self) -> Optional[BybitClient]:
        """Ensure client is initialized (from .env for background tasks)"""
        if self._client is None or not self._client.is_initialized:
            self._client = BybitClient()
            success = await self._client.initialize_from_env()
            if not success:
                logger.warning("Cannot perform operation: no .env keys available")
                return None
        return self._client
    
    async def get_max_leverage(self, symbol: str) -> int:
        """Get maximum allowed leverage for a symbol from Bybit API"""
        # Проверяем кэш
        if symbol in self._max_leverage_cache:
            return self._max_leverage_cache[symbol]
        
        client = await self._ensure_client()
        if client is None:
            return 100  # Дефолтное значение если клиент недоступен
        
        try:
            response = await asyncio.to_thread(
                client.get_session().get_instruments_info,
                category="linear",
                symbol=symbol
            )
            
            if response["retCode"] == 0 and response.get("result", {}).get("list"):
                instrument = response["result"]["list"][0]
                # Получаем максимальное плечо из leverageFilter
                leverage_filter = instrument.get("leverageFilter", {})
                # API может вернуть строку "25.00" или число, поэтому сначала float, потом int
                max_leverage_raw = leverage_filter.get("maxLeverage", 100)
                max_leverage = int(float(max_leverage_raw))
                
                # Кэшируем результат
                self._max_leverage_cache[symbol] = max_leverage
                logger.debug(f"Max leverage for {symbol}: {max_leverage}x")
                return max_leverage
            
            return 100  # Дефолтное значение
        
        except Exception as e:
            logger.error(f"Error getting max leverage for {symbol}: {e}")
            return 100  # Дефолтное значение при ошибке
    
    async def set_leverage(self, symbol: str, leverage: int) -> bool:
        """Set leverage for a symbol with max leverage check"""
        client = await self._ensure_client()
        if client is None:
            return False
        
        try:
            # Получаем максимальное допустимое плечо
            max_leverage = await self.get_max_leverage(symbol)
            
            # Если запрашиваемое плечо больше максимального, используем максимальное
            actual_leverage = min(leverage, max_leverage)
            if actual_leverage != leverage:
                logger.warning(f"Requested leverage {leverage}x exceeds max {max_leverage}x for {symbol}, using {actual_leverage}x")
            
            response = await asyncio.to_thread(
                client.get_session().set_leverage,
                category="linear",
                symbol=symbol,
                buyLeverage=str(actual_leverage),
                sellLeverage=str(actual_leverage)
            )
            
            if response["retCode"] == 0:
                logger.info(f"Leverage set for {symbol}: {actual_leverage}x")
                return True
            
            # Ignore "leverage not modified" error (110043) - it's not critical
            if response.get("retCode") == 110043:
                logger.debug(f"Leverage already set for {symbol}: {actual_leverage}x")
                return True
            
            logger.warning(f"Failed to set leverage for {symbol}: {response.get('retMsg')}")
            return True  # Continue anyway - not critical
        
        except Exception as e:
            error_msg = str(e)
            # Ignore "leverage not modified" error
            if "110043" in error_msg or "leverage not modified" in error_msg.lower():
                logger.debug(f"Leverage already set for {symbol}: {leverage}x")
                return True
            # Check for max leverage exceeded error
            if "gt maxLeverage" in error_msg or "110044" in error_msg:
                logger.warning(f"Leverage {leverage}x exceeds max for {symbol}, will use available balance without high leverage")
                return True  # Continue anyway
            logger.error(f"Error setting leverage: {e}")
            return True  # Continue anyway - not critical
    
    async def get_symbol_info(self, symbol: str) -> Optional[dict]:
        """Get symbol information"""
        client = await self._ensure_client()
        if client is None:
            return None
        
        try:
            response = await asyncio.to_thread(
                client.get_session().get_instruments_info,
                category="linear",
                symbol=symbol
            )
            
            if response["retCode"] == 0 and response.get("result", {}).get("list"):
                return response["result"]["list"][0]
            return None
        
        except Exception as e:
            logger.error(f"Error getting symbol info: {e}")
            return None
    
    def _calculate_valid_qty(self, qty: float, symbol_info: dict, entry_price: float = None) -> float:
        """Calculate valid quantity based on lot size and minimum order value"""
        try:
            lot_size = float(symbol_info.get("lotSizeFilter", {}).get("qtyStep", 1))
            min_qty = float(symbol_info.get("lotSizeFilter", {}).get("minOrderQty", 0))
            max_qty = float(symbol_info.get("lotSizeFilter", {}).get("maxOrderQty", float('inf')))
            
            valid_qty = (qty // lot_size) * lot_size
            
            if valid_qty < min_qty:
                valid_qty = min_qty
            if valid_qty > max_qty:
                valid_qty = max_qty
            
            # Определяем количество десятичных знаков
            decimals = 0
            if lot_size < 1:
                decimals = len(str(lot_size).split('.')[-1].rstrip('0'))
            
            # Используем format для избежания ошибок float
            valid_qty = float(f"{valid_qty:.{decimals}f}") if decimals > 0 else float(valid_qty)
            
            # Проверка минимальной стоимости позиции (5.1 USDT с запасом)
            MIN_ORDER_VALUE = 5
            if entry_price and valid_qty > 0:
                order_value = entry_price * valid_qty
                if order_value < MIN_ORDER_VALUE:
                    # Увеличиваем qty до минимальной стоимости
                    valid_qty = MIN_ORDER_VALUE / entry_price
                    # Округляем до шага лота
                    valid_qty = (valid_qty // lot_size) * lot_size
                    if valid_qty < min_qty:
                        valid_qty = min_qty
                    # Используем format для избежания ошибок float
                    valid_qty = float(f"{valid_qty:.{decimals}f}") if decimals > 0 else float(valid_qty)
                    
                    # Проверяем снова после корректировки
                    order_value = entry_price * valid_qty
                    if order_value < MIN_ORDER_VALUE:
                        valid_qty = min_qty if min_qty > 0 else lot_size
            
            return valid_qty
        
        except Exception as e:
            logger.error(f"Error calculating qty: {e}")
            return qty
    
    async def _get_available_balance(self) -> float:
        """Get available USDT balance for trading"""
        try:
            balance_info = await self.market.get_balance("USDT")
            available = balance_info.available_balance
            logger.info(f"Available balance: {available:.4f} USDT")
            return available
        except Exception as e:
            logger.error(f"Error getting available balance: {e}")
            return 0.0
    
    def _calculate_qty_for_amount(
        self, 
        amount_usdt: float, 
        price: float, 
        symbol_info: dict
    ) -> float:
        """Calculate valid quantity for a given USDT amount"""
        try:
            lot_size = float(symbol_info.get("lotSizeFilter", {}).get("qtyStep", 1))
            min_qty = float(symbol_info.get("lotSizeFilter", {}).get("minOrderQty", 0))
            max_qty = float(symbol_info.get("lotSizeFilter", {}).get("maxOrderQty", float('inf')))
            
            # Базовое количество
            base_qty = amount_usdt / price
            
            # Округляем до шага лота
            valid_qty = (base_qty // lot_size) * lot_size
            
            # Проверяем границы
            if valid_qty < min_qty:
                valid_qty = min_qty
            if valid_qty > max_qty:
                valid_qty = max_qty
            
            # Определяем количество десятичных знаков
            decimals = 0
            if lot_size < 1:
                lot_str = str(lot_size).rstrip('0')
                if '.' in lot_str:
                    decimals = len(lot_str.split('.')[-1])
            
            # Используем format для избежания ошибок float (5215.5599999999995 -> 5215.56)
            valid_qty = float(f"{valid_qty:.{decimals}f}") if decimals > 0 else float(valid_qty)
            
            return valid_qty
        
        except Exception as e:
            logger.error(f"Error calculating qty for amount: {e}")
            return 0.0
    
    async def place_order(
        self,
        symbol: str,
        side: str,
        leverage: int = 1,
        qty: float = None,
        price: float = None,
        take_profit: float = None,
        stop_loss: float = None,
        confidence_score: float = 0.0,
        ai_reasoning: str = "",
        trade_amount: float = None,
        user_id: int = 0
    ) -> Optional[Trade]:
        """
        Place a new order with All-In logic for small balances.
        
        Logic:
        1. If qty is provided, use it directly
        2. Otherwise, calculate position size based on trade_amount or risk
        3. If calculated order value < MIN_ORDER_VALUE_USDT:
           - Get available balance
           - If balance >= MIN_ORDER_VALUE_USDT, use All-In (entire balance)
           - Otherwise, reject the order
        """
        client = await self._ensure_client()
        if client is None:
            return None
        
        try:
            symbol_info = await self.get_symbol_info(symbol)
            
            # Set leverage with max leverage check
            await self.set_leverage(symbol, leverage)
            
            # Get current price
            ticker = await self.market.get_ticker(symbol, "linear")
            if not ticker:
                logger.error(f"Cannot get ticker for {symbol}")
                return None
            
            current_price = float(ticker["lastPrice"])
            price = price or current_price
            
            # Calculate quantity if not provided
            if qty is None:
                # Determine the amount to trade
                if trade_amount and trade_amount > 0:
                    # Use user-specified amount
                    amount = trade_amount
                    # Если плечо > 1, рассчитываем с учетом маржи и баланса
                    if leverage > 1:
                        # Получаем доступный баланс
                        available_balance = await self._get_available_balance()
                        # Максимальная сумма ордера = баланс * плечо (это маржинальная торговля)
                        max_amount = available_balance * leverage
                        # Но минимальный ордер = 5 USDT, поэтому берем максимум от суммы и 5 USDT
                        amount = min(max_amount, amount * leverage)
                        # Если рассчитанная сумма меньше минимальной, пробуем использовать весь баланс
                        if amount < MIN_ORDER_VALUE_USDT:
                            amount = max_amount  # Используем весь баланс с плечом
                        logger.info(f"Using trade_amount with leverage: {amount:.4f} USDT (balance {available_balance:.4f} x {leverage}x)")
                    else:
                        logger.info(f"Using trade_amount: {amount:.4f} USDT")
                else:
                    # Use config default
                    amount = trading_config.trade_amount_usdt
                    # Если плечо > 1, рассчитываем с учетом баланса
                    if leverage > 1:
                        available_balance = await self._get_available_balance()
                        max_amount = available_balance * leverage
                        amount = min(max_amount, amount * leverage)
                        if amount < MIN_ORDER_VALUE_USDT:
                            amount = max_amount
                        logger.info(f"Using config trade_amount with leverage: {amount:.4f} USDT (balance {available_balance:.4f} x {leverage}x)")
                    else:
                        logger.info(f"Using config trade_amount: {amount:.4f} USDT")
                
                # Calculate order value
                order_value = amount
                
                # ALL-IN LOGIC: Check if order value is below minimum
                if order_value < MIN_ORDER_VALUE_USDT:
                    logger.warning(
                        f"Calculated order value {order_value:.4f} USDT < minimum {MIN_ORDER_VALUE_USDT} USDT. "
                        f"Activating All-In mode for small balance."
                    )
                    
                    # Get available balance with forced sync
                    available_balance = await self.market.get_balance("USDT")
                    available_balance = available_balance.available_balance
                    
                    # Apply buffer for fees and slippage (smaller buffer for small balances)
                    # For very small balances (< 10 USDT), use minimal buffer
                    if available_balance < 10:
                        buffer_multiplier = 0.99  # 1% buffer for tiny balances
                    else:
                        buffer_multiplier = (1 - ORDER_BUFFER_PERCENT)
                    
                    # Apply fixed buffer for fees (Bybit blocks some funds for closing commission)
                    safe_balance = available_balance * buffer_multiplier - ORDER_BUFFER_FIXED_USDT
                    
                    # Calculate max order value with leverage: available_balance * leverage * (1 - buffer)
                    # For linear contracts (USDT), max order size = available_balance * leverage * (1 - buffer)
                    if leverage > 1:
                        max_order_value = available_balance * leverage * buffer_multiplier - ORDER_BUFFER_FIXED_USDT
                        safe_balance = min(safe_balance, max_order_value)
                    
                    logger.info(f"Available balance: {available_balance:.4f} USDT, leverage: {leverage}x, safe amount: {safe_balance:.4f} USDT")
                    
                    if safe_balance < MIN_ORDER_VALUE_USDT:
                        logger.error(
                            f"Insufficient balance for minimum order: {safe_balance:.4f} USDT < {MIN_ORDER_VALUE_USDT} USDT. "
                            f"Cannot place order."
                        )
                        return None
                    
                    # Use entire available balance (All-In)
                    amount = safe_balance
                    logger.warning(
                        f"ALL-IN MODE: Using entire available balance: {amount:.4f} USDT "
                        f"(this is {amount/available_balance*100:.1f}% of your balance with {leverage}x leverage)"
                    )
                
                # Проверка: не превышает ли сумма с плечом доступный баланс
                # Для фьючерсов плечо умножает маржу, но не сумму ордера
                # Поэтому проверяем только если плечо = 1 (без плеча)
                if leverage == 1:
                    # Forced balance sync
                    balance_info = await self.market.get_balance("USDT")
                    available_balance = balance_info.available_balance
                    if amount > available_balance:
                        amount = available_balance
                        logger.info(f"Adjusted amount to {amount:.4f} USDT (available balance)")
                
                # Calculate quantity from amount
                if symbol_info:
                    qty = self._calculate_qty_for_amount(amount, price, symbol_info)
                else:
                    # Используем format для избежания ошибок float
                    qty = float(f"{amount / price:.4f}")
            
            # Final validation
            if qty <= 0:
                logger.error(f"Invalid quantity for {symbol}: {qty}")
                return None
            
            # Final check: ensure order meets minimum value
            final_order_value = price * qty
            if final_order_value < MIN_ORDER_VALUE_USDT:
                logger.warning(
                    f"Final order value {final_order_value:.4f} USDT still below minimum. "
                    f"Attempting to adjust quantity."
                )
                
                # Try to increase qty to meet minimum
                if symbol_info:
                    lot_size = float(symbol_info.get("lotSizeFilter", {}).get("qtyStep", 1))
                    min_qty = float(symbol_info.get("lotSizeFilter", {}).get("minOrderQty", 0))
                    
                    # Calculate qty needed for minimum order
                    needed_qty = MIN_ORDER_VALUE_USDT / price
                    needed_qty = (needed_qty // lot_size + 1) * lot_size  # Round up
                    
                    if needed_qty < min_qty:
                        needed_qty = min_qty
                    
                    # Check if we have enough balance
                    # Forced balance sync
                    balance_info = await self.market.get_balance("USDT")
                    available_balance = balance_info.available_balance
                    needed_amount = needed_qty * price * (1 + ORDER_BUFFER_PERCENT)
                    
                    if needed_amount <= available_balance:
                        qty = needed_qty
                        logger.info(f"Adjusted qty to {qty} to meet minimum order value")
                    else:
                        logger.error(
                            f"Cannot meet minimum order value. Need {needed_amount:.4f} USDT, "
                            f"but only have {available_balance:.4f} USDT"
                        )
                        return None
                else:
                    logger.error("No symbol info available for qty adjustment")
                    return None
            
            logger.info(f"Placing order: {symbol} {side} qty={qty} @ ~{price:.4f} USDT (value: {price*qty:.4f} USDT)")
            
            # Final logging with balance, leverage and order_value
            balance_info = await self.market.get_balance("USDT")
            logger.info(
                f"ORDER DETAILS: available_balance={balance_info.available_balance:.4f} USDT, "
                f"leverage={leverage}x, order_value={price*qty:.4f} USDT, qty={qty}"
            )
            
            # Определяем decimals для корректного форматирования qty
            qty_decimals = 0
            if symbol_info:
                lot_size = float(symbol_info.get("lotSizeFilter", {}).get("qtyStep", 1))
                if lot_size < 1:
                    lot_str = str(lot_size).rstrip('0')
                    if '.' in lot_str:
                        qty_decimals = len(lot_str.split('.')[-1])
            
            # Форматируем qty с правильной точностью для избежания ошибок float
            qty_str = f"{qty:.{qty_decimals}f}" if qty_decimals > 0 else str(int(qty) if qty == int(qty) else qty)
            
            order_params = {
                "category": "linear",
                "symbol": symbol,
                "side": "Buy" if side == "long" else "Sell",
                "orderType": "Market",
                "qty": qty_str,
                "timeInForce": "GTC"
            }
            
            if take_profit:
                order_params["takeProfit"] = str(take_profit)
            if stop_loss:
                order_params["stopLoss"] = str(stop_loss)
            
            # Try to place order with retry logic for error 110007
            # Strategy: Try with TP/SL first, if fails - try without and set separately
            response = None
            retry_count = 0
            max_retries = 1  # One retry after the initial attempt
            need_tpsl_separately = False  # Flag to track if we need to set TP/SL separately
            
            while retry_count <= max_retries:
                try:
                    response = await asyncio.to_thread(
                        client.get_session().place_order,
                        **order_params
                    )
                    
                    # Check for error 110007 (insufficient balance for fees)
                    if response.get("retCode") == 110007:
                        if retry_count == 0 and not need_tpsl_separately:
                            logger.warning(
                                f"Error 110007: Insufficient balance for fees. "
                                f"Retrying with 2% reduced qty (attempt {retry_count + 1}/{max_retries + 1})"
                            )
                            # Reduce qty by 2%
                            reduced_qty = float(order_params["qty"]) * 0.98
                            order_params["qty"] = f"{reduced_qty:.{qty_decimals}f}" if qty_decimals > 0 else str(reduced_qty)
                            qty = reduced_qty
                            retry_count += 1
                            continue
                        else:
                            logger.error("Error 110007 persists after retry, trying without TP/SL")
                            # Try without TP/SL - they will be set separately
                            if take_profit or stop_loss:
                                logger.info("Retrying order WITHOUT TP/SL - will set them separately after opening")
                                # Remove TP/SL from order params
                                order_params_without_tpsl = order_params.copy()
                                if "takeProfit" in order_params_without_tpsl:
                                    del order_params_without_tpsl["takeProfit"]
                                if "stopLoss" in order_params_without_tpsl:
                                    del order_params_without_tpsl["stopLoss"]
                                
                                response = await asyncio.to_thread(
                                    client.get_session().place_order,
                                    **order_params_without_tpsl
                                )
                                
                                if response.get("retCode") == 0:
                                    # Order placed successfully without TP/SL
                                    # Now set TP/SL separately
                                    need_tpsl_separately = True
                                    logger.info("Order placed without TP/SL, will set them separately...")
                                    break
                                else:
                                    # Still failed
                                    logger.error(f"Order still failed even without TP/SL: {response.get('retMsg')}")
                                    break
                            else:
                                logger.error("Error 110007 persists after retry, giving up")
                                break
                    else:
                        # Success or other error - break the loop
                        break
                        
                except Exception as e:
                    error_msg = str(e)
                    if "110007" in error_msg and retry_count == 0 and not need_tpsl_separately:
                        logger.warning(
                            f"Exception with error 110007: {error_msg}. "
                            f"Retrying with 2% reduced qty (attempt {retry_count + 1}/{max_retries + 1})"
                        )
                        # Reduce qty by 2%
                        reduced_qty = float(order_params["qty"]) * 0.98
                        order_params["qty"] = f"{reduced_qty:.{qty_decimals}f}" if qty_decimals > 0 else str(reduced_qty)
                        qty = reduced_qty
                        retry_count += 1
                        continue
                    else:
                        raise
            
            if response["retCode"] == 0:
                order_id = response["result"]["orderId"]
                logger.info(f"Order placed successfully: {symbol} {side} {order_id}")
                
                entry_price = price or float((await self.market.get_ticker(symbol, "linear"))["lastPrice"])
                
                # If order was placed without TP/SL (due to insufficient balance), set them now
                if (take_profit or stop_loss) and need_tpsl_separately:
                    logger.info(f"Setting TP/SL separately for {symbol}...")
                    # Small delay to ensure position is opened on exchange
                    await asyncio.sleep(1)
                    
                    # Retry logic for setting TP/SL
                    tpsl_success = False
                    for attempt in range(3):
                        tpsl_success = await self.modify_tpsl(
                            symbol=symbol,
                            take_profit=take_profit,
                            stop_loss=stop_loss,
                            side=side
                        )
                        if tpsl_success:
                            break
                        logger.warning(f"TP/SL attempt {attempt + 1} failed, retrying in 2s...")
                        await asyncio.sleep(2)
                    
                    if tpsl_success:
                        logger.info(f"TP/SL set successfully for {symbol}")
                    else:
                        logger.warning(f"Failed to set TP/SL for {symbol} after 3 attempts - position opened without protection!")
                
                trade = Trade(
                    symbol=symbol,
                    side=side,
                    leverage=leverage,
                    entry_price=entry_price,
                    quantity=qty,
                    status="open",
                    open_time=datetime.now().isoformat(),
                    confidence_score=confidence_score,
                    ai_reasoning=ai_reasoning,
                    is_demo=client.demo_mode
                )
                
                trade_id = await db_manager.add_trade(trade, user_id=user_id)
                trade.id = trade_id
                
                return trade
            
            else:
                error_msg = response.get('retMsg', 'Unknown error')
                error_code = response.get('retCode', 'N/A')
                logger.error(f"Failed to place order: [{error_code}] {error_msg}")
                return None
        
        except Exception as e:
            logger.error(f"Error placing order: {e}")
            return None
    
    async def close_position(self, symbol: str, side: str) -> Optional[Trade]:
        """Close a position"""
        client = await self._ensure_client()
        if client is None:
            return None
        
        try:
            positions = await self.market.get_positions()
            position = next((p for p in positions if p.symbol == symbol and p.side == side), None)
            
            if not position:
                logger.warning(f"No position found for {symbol} {side}")
                return None
            
            close_side = "Sell" if side == "long" else "Buy"
            
            # Форматируем size для избежания ошибок float
            size_str = str(int(position.size)) if position.size == int(position.size) else str(position.size)
            
            response = await asyncio.to_thread(
                client.get_session().place_order,
                category="linear",
                symbol=symbol,
                side=close_side,
                orderType="Market",
                qty=size_str,
                timeInForce="GTC",
                reduceOnly=True
            )
            
            if response["retCode"] == 0:
                logger.info(f"Position closed: {symbol} {side}")
                
                trades = await db_manager.get_open_trades()
                trade = next((t for t in trades if t.symbol == symbol), None)
                
                if trade:
                    await db_manager.update_trade(
                        trade.id,
                        exit_price=exit_price,
                        pnl=pnl,
                        pnl_percentage=pnl_percentage,
                        status="closed",
                        close_time=datetime.now().isoformat()
                    )
                    
                    trade.exit_price = exit_price
                    trade.pnl = pnl
                    trade.pnl_percentage = pnl_percentage
                    trade.status = "closed"
                    trade.close_time = datetime.now().isoformat()
                    
                    # Send instant notification WITHOUT DELAY
                    if self.trade_closed_callback:
                        try:
                            await self.trade_closed_callback(trade)
                        except Exception as e:
                            logger.error(f"Error in callback: {e}")
                    
                    return trade
            
            return None
        
        except Exception as e:
            logger.error(f"Error closing position: {e}")
            return None
    
    async def get_closed_pnl(self, symbol: str, start_time: int = None) -> Optional[dict]:
        """Get realized PnL from API"""
        client = await self._ensure_client()
        if client is None:
            return None
        
        try:
            params = {"category": "linear", "symbol": symbol, "limit": 5, "execType": "Trade"}
            if start_time:
                params["startTime"] = int(start_time * 1000)
            
            response = await asyncio.to_thread(
                client.get_session().get_closed_pnl,
                **params
            )
            
            if response.get("retCode") == 0:
                trades = response.get("result", {}).get("list", [])
                if trades:
                    trade = trades[0]
                    return {
                        'closedPnl': float(trade.get("closedPnl", 0)),
                        'pnlPercentage': float(trade.get("pnlPercentage", 0)),
                        'avgExitPrice': float(trade.get("avgExitPrice", 0)),
                        'side': "long" if trade.get("side") == "Sell" else "short"
                    }
            return None
        
        except Exception as e:
            logger.error(f"Error fetching PnL: {e}")
            return None
    
    async def modify_tpsl(self, symbol: str, take_profit: float = None, stop_loss: float = None, side: str = None) -> bool:
        """Modify TP/SL for position"""
        client = await self._ensure_client()
        if client is None:
            return False
        
        try:
            params = {"category": "linear", "symbol": symbol}
            if take_profit is not None:
                params["takeProfit"] = str(take_profit)
            if stop_loss is not None:
                params["stopLoss"] = str(stop_loss)
            
            # Add side if provided for better position identification
            if side:
                params["side"] = "Buy" if side == "long" else "Sell"
            
            logger.info(f"Setting TP/SL via API: {params}")
            
            response = await asyncio.to_thread(
                client.get_session().set_trading_stop,
                **params
            )
            
            if response.get("retCode") == 0:
                logger.info(f"Modified TP/SL for {symbol}")
                return True
            else:
                logger.warning(f"Failed to set TP/SL for {symbol}: [{response.get('retCode')}] {response.get('retMsg')}")
                return False
        
        except Exception as e:
            logger.error(f"Error modifying TP/SL: {e}")
            return False
    
    async def panic_close_all(self) -> List[Trade]:
        """Close all positions using .env keys (for background tasks)"""
        client = await self._ensure_client()
        if client is None:
            return []
        
        closed_trades = []
        positions = await self.market.get_positions()
        
        for position in positions:
            trade = await self.close_position(position.symbol, position.side)
            if trade:
                closed_trades.append(trade)
        
        try:
            await asyncio.to_thread(
                client.get_session().cancel_all_orders,
                category="linear"
            )
            logger.info("All orders cancelled")
        except Exception as e:
            logger.error(f"Error cancelling orders: {e}")
        
        return closed_trades
    
    async def panic_close_all_with_client(self, client: BybitClient) -> List[Trade]:
        """Close all positions with provided client"""
        if not client.is_initialized:
            logger.error("Client not initialized")
            return []
        
        self._client = client
        closed_trades = []
        
        try:
            # Get positions with the provided client
            response = await asyncio.to_thread(
                client.get_session().get_positions,
                category="linear",
                settleCoin="USDT"
            )
            
            positions = []
            if response.get("retCode") == 0:
                for pos in response.get("result", {}).get("list", []):
                    if float(pos["size"]) > 0:
                        positions.append(PositionInfo(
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
                        ))
            
            for position in positions:
                close_side = "Sell" if position.side == "long" else "Buy"
                
                # Форматируем size для избежания ошибок float
                size_str = str(int(position.size)) if position.size == int(position.size) else str(position.size)
                
                response = await asyncio.to_thread(
                    client.get_session().place_order,
                    category="linear",
                    symbol=position.symbol,
                    side=close_side,
                    orderType="Market",
                    qty=size_str,
                    timeInForce="GTC",
                    reduceOnly=True
                )
                
                if response.get("retCode") == 0:
                    logger.info(f"Position closed: {position.symbol} {position.side}")
                    
                    # Create a Trade object for the result
                    trade = Trade(
                        symbol=position.symbol,
                        side=position.side,
                        leverage=position.leverage,
                        entry_price=position.entry_price,
                        quantity=position.size,
                        status="closed",
                        close_time=datetime.now().isoformat(),
                        is_demo=client.demo_mode
                    )
                    closed_trades.append(trade)
            
            # Cancel all orders
            await asyncio.to_thread(
                client.get_session().cancel_all_orders,
                category="linear"
            )
            logger.info("All orders cancelled")
            
        except Exception as e:
            logger.error(f"Error in panic_close_all_with_client: {e}")
        
        return closed_trades
    
    async def check_liquidation_risk(self, positions: List[PositionInfo] = None) -> List[dict]:
        """Check positions for liquidation risk"""
        if positions is None:
            positions = await self.market.get_positions()
        
        closed = []
        
        for pos in positions:
            if pos.size <= 0 or pos.liq_price <= 0:
                continue
            
            if pos.side == "long":
                if pos.mark_price <= pos.liq_price * 1.03:
                    trade = await self.close_position(pos.symbol, pos.side)
                    if trade:
                        closed.append({"symbol": pos.symbol, "pnl": trade.pnl})
            else:
                if pos.mark_price >= pos.liq_price * 0.97:
                    trade = await self.close_position(pos.symbol, pos.side)
                    if trade:
                        closed.append({"symbol": pos.symbol, "pnl": trade.pnl})
        
        return closed


# Singleton instance
order_executor = OrderExecutor()
