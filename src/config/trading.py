"""
Trading Configuration - Risk and trading settings
"""
from dataclasses import dataclass

from .settings import settings


@dataclass
class TradingConfig:
    """Trading configuration with strategy parameters"""
    
    # Leverage settings (from settings)
    @property
    def default_leverage(self) -> int:
        return settings.DEFAULT_LEVERAGE
    
    @property
    def max_leverage(self) -> int:
        return settings.MAX_LEVERAGE
    
    @property
    def min_confidence_score(self) -> float:
        return settings.MIN_CONFIDENCE_SCORE
    
    @property
    def trade_amount_usdt(self) -> float:
        return settings.TRADE_AMOUNT_USDT
    
    @property
    def max_open_positions(self) -> int:
        return settings.MAX_OPEN_POSITIONS
    
    # Scanner settings (from settings)
    @property
    def scan_interval_minutes(self) -> float:
        return settings.SCAN_INTERVAL_MINUTES
    
    @property
    def top_pairs_count(self) -> int:
        return settings.TOP_PAIRS_COUNT
    
    @property
    def min_volume_usdt(self) -> float:
        return settings.MIN_VOLUME_USDT
    
    @property
    def max_volume_usdt(self) -> float:
        return settings.MAX_VOLUME_USDT
    
    @property
    def min_price_change_24h(self) -> float:
        return settings.MIN_PRICE_CHANGE_24H
    
    # Spot Imbalance thresholds (strategy tuning)
    spot_imbalance_long: float = 1.2    # LONG when > 1.2
    spot_imbalance_short: float = 0.8   # SHORT when < 0.8
    
    # Dynamic TP/SL bounds based on ATR (SCALP)
    min_tp_percent: float = 0.5
    max_tp_percent: float = 15.0
    min_sl_percent: float = 0.3
    max_sl_percent: float = 5.0
    
    # ATR multipliers for TP/SL (SCALP)
    sl_atr_multiplier: float = 1.5
    tp_atr_multiplier: float = 2.0
    
    # === SWING POSITION SETTINGS ===
    # Swing позиции: от 30 минут до нескольких часов
    # TP/SL значительно больше для среднесрочной торговли
    
    # Swing TP/SL bounds (в процентах от цены)
    swing_min_tp_percent: float = 3.0      # Минимум 3% для TP
    swing_max_tp_percent: float = 25.0     # Максимум 25% для TP
    swing_min_sl_percent: float = 1.5      # Минимум 1.5% для SL
    swing_max_sl_percent: float = 10.0     # Максимум 10% для SL
    
    # Swing ATR multipliers (больше для среднесрочных позиций)
    swing_sl_atr_multiplier: float = 3.0   # SL = 3x ATR
    swing_tp_atr_multiplier: float = 6.0   # TP = 6x ATR (RR 1:2 минимум)
    
    # Trailing stop
    trailing_atr_multiplier: float = 2.0
    
    # Trading config
    min_order_usdt: float = 10.0
    margin_buffer: float = 1.2
    
    # Fee rate
    fee_rate: float = 0.00055


# Singleton instance
trading_config = TradingConfig()
