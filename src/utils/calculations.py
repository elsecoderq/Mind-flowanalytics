"""
Calculations Module - RSI, ATR, PnL calculations
"""
from typing import List


def calculate_rsi(klines: List, period: int = 14) -> float:
    """Calculate RSI from klines"""
    if not klines or len(klines) < period + 1:
        return 50.0
    
    try:
        closes = [float(k[4]) for k in klines[-period-1:]]
        
        gains = []
        losses = []
        
        for i in range(1, len(closes)):
            change = closes[i] - closes[i-1]
            gains.append(max(0, change))
            losses.append(max(0, -change))
        
        if not gains or not losses:
            return 50.0
        
        avg_gain = sum(gains) / len(gains)
        avg_loss = sum(losses) / len(losses)
        
        if avg_loss == 0:
            return 100.0
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        
        return round(rsi, 2)
    
    except Exception:
        return 50.0


def calculate_atr(klines: List, period: int = 14) -> float:
    """Calculate Average True Range"""
    if not klines or len(klines) < period + 1:
        return 0.0
    
    try:
        true_ranges = []
        
        for i in range(1, len(klines)):
            high = float(klines[i][2])
            low = float(klines[i][3])
            prev_close = float(klines[i-1][4])
            
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            true_ranges.append(tr)
        
        if len(true_ranges) < period:
            return sum(true_ranges) / len(true_ranges) if true_ranges else 0.0
        
        atr = sum(true_ranges[-period:]) / period
        return atr
    
    except Exception:
        return 0.0


def calculate_pnl(
    entry_price: float,
    exit_price: float,
    quantity: float,
    side: str,
    leverage: int = 1,
    fee_rate: float = 0.00055
) -> tuple:
    """Calculate PnL for a trade
    
    Returns:
        tuple: (pnl_usdt, pnl_percentage)
    """
    try:
        entry_value = entry_price * quantity
        exit_value = exit_price * quantity
        
        if side.lower() == "long":
            raw_pnl = exit_value - entry_value
            pnl_percentage = ((exit_price / entry_price) - 1) * 100 * leverage
        else:
            raw_pnl = entry_value - exit_value
            pnl_percentage = ((entry_price / exit_price) - 1) * 100 * leverage
        
        # Subtract fees
        fees = (entry_value * fee_rate) + (exit_value * fee_rate)
        pnl_usdt = raw_pnl - fees
        
        return pnl_usdt, pnl_percentage
    
    except Exception:
        return 0.0, 0.0


def calculate_tp_sl(
    entry_price: float,
    side: str,
    atr: float,
    tp_atr_multiplier: float = 2.0,
    sl_atr_multiplier: float = 1.5
) -> tuple:
    """Calculate Take Profit and Stop Loss based on ATR
    
    Returns:
        tuple: (take_profit, stop_loss)
    """
    try:
        if side.lower() == "long":
            tp = entry_price + (atr * tp_atr_multiplier)
            sl = entry_price - (atr * sl_atr_multiplier)
        else:
            tp = entry_price - (atr * tp_atr_multiplier)
            sl = entry_price + (atr * sl_atr_multiplier)
        
        return round(tp, 6), round(sl, 6)
    
    except Exception:
        return 0.0, 0.0


def calculate_trailing_sl(
    current_price: float,
    side: str,
    atr: float,
    atr_multiplier: float = 2.0
) -> float:
    """Calculate trailing stop loss based on ATR"""
    try:
        if side.lower() == "long":
            return current_price - (atr * atr_multiplier)
        else:
            return current_price + (atr * atr_multiplier)
    except Exception:
        return 0.0
