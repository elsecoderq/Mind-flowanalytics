"""
Database Models - Dataclasses for trading data
"""
from dataclasses import dataclass, asdict
from typing import Optional


@dataclass
class Trade:
    """Trade data model"""
    id: Optional[int] = None
    symbol: str = ""
    side: str = ""  # "long" or "short"
    leverage: int = 1
    entry_price: float = 0.0
    exit_price: float = 0.0
    quantity: float = 0.0
    pnl: float = 0.0
    pnl_percentage: float = 0.0
    status: str = "open"  # "open", "closed", "cancelled"
    open_time: str = ""
    close_time: Optional[str] = None
    confidence_score: float = 0.0
    ai_reasoning: str = ""
    is_demo: bool = True
    
    def to_dict(self) -> dict:
        """Convert to dictionary"""
        data = asdict(self)
        data.pop('id', None)
        return data


@dataclass
class BalanceInfo:
    """Balance information"""
    total_balance: float = 0.0
    available_balance: float = 0.0
    used_balance: float = 0.0
    unrealized_pnl: float = 0.0


@dataclass
class PositionInfo:
    """Position information"""
    symbol: str = ""
    side: str = ""
    size: float = 0.0
    entry_price: float = 0.0
    mark_price: float = 0.0
    liq_price: float = 0.0
    leverage: int = 1
    unrealized_pnl: float = 0.0
    take_profit: float = 0.0
    stop_loss: float = 0.0


@dataclass
class OrderbookData:
    """Orderbook data for analysis"""
    symbol: str = ""
    category: str = ""
    bids: list = None
    asks: list = None
    bid_volume: float = 0.0
    ask_volume: float = 0.0
    bid_ask_ratio: float = 1.0
    spread: float = 0.0
    spread_pct: float = 0.0
    
    def __post_init__(self):
        if self.bids is None:
            self.bids = []
        if self.asks is None:
            self.asks = []


@dataclass
class DualMarketData:
    """Combined Spot and Futures data with Multi-Timeframe Analysis"""
    symbol: str = ""
    # Futures data
    futures_price: float = 0.0
    futures_imbalance: float = 1.0
    futures_bid_vol: float = 0.0
    futures_ask_vol: float = 0.0
    # Spot data
    spot_price: float = 0.0
    spot_imbalance: float = 1.0
    spot_bid_vol: float = 0.0
    spot_ask_vol: float = 0.0
    # Calculated
    premium: float = 0.0
    price_spread_pct: float = 0.0
    # Multi-Timeframe RSI
    rsi_15m: float = 50.0
    rsi_1h: float = 50.0
    rsi_4h: float = 50.0
    # ATR for TP/SL
    atr_15m: float = 0.0
    atr_percent: float = 0.0
    # Price changes
    price_change_1h: float = 0.0
    price_change_24h: float = 0.0
    volume_24h: float = 0.0
    funding_rate: float = 0.0
    # Availability
    spot_available: bool = True
    # RSI Filter flags (for real trading safety)
    long_blocked: bool = False   # True if RSI > 75 (overbought)
    short_blocked: bool = False  # True if RSI < 25 (oversold)
    block_reason: str = ""       # Reason for blocking


@dataclass
class TradingSignal:
    """AI Trading signal"""
    symbol: str = ""
    side: str = ""
    leverage: int = 1
    entry: float = 0.0
    tp: float = 0.0
    sl: float = 0.0
    confidence_score: float = 0.0
    reasoning: str = ""
    current_price: float = 0.0
    strategy: str = "SCALPING"
    error_prevention: str = ""


@dataclass
class PerformanceMetrics:
    """Performance metrics data model"""
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    total_pnl: float = 0.0
    average_pnl: float = 0.0
    best_trade: float = 0.0
    worst_trade: float = 0.0
    average_trade_duration_hours: float = 0.0


@dataclass
class UserAPIKeys:
    """User API keys for Bybit exchange"""
    user_id: int = 0
    username: str = ""  # Telegram username
    # Real trading keys
    real_api_key: str = ""
    real_api_secret: str = ""
    # Demo trading keys
    demo_api_key: str = ""
    demo_api_secret: str = ""
    # User settings
    is_registered: bool = False
    demo_mode: bool = True  # Default to demo mode
    # Real trading deposit amount (USDT)
    deposit_amount: float = 0.0
    # Subscription
    subscription_end: str = None  # ISO format datetime
    subscription_type: str = None  # Package type (e.g., "1_day", "1_week")
    # Leaderboard settings
    hide_from_leaderboard: bool = False  # Hide from public rating
    created_at: str = ""
    updated_at: str = ""
    
    def has_real_keys(self) -> bool:
        """Check if user has real trading keys"""
        return bool(self.real_api_key and self.real_api_secret)
    
    def has_demo_keys(self) -> bool:
        """Check if user has demo trading keys"""
        return bool(self.demo_api_key and self.demo_api_secret)
    
    def is_ready(self) -> bool:
        """Check if user can trade"""
        if self.demo_mode:
            return self.has_demo_keys()
        return self.has_real_keys()
    
    def is_subscription_active(self) -> bool:
        """Check if user has active subscription"""
        if not self.subscription_end:
            return False
        try:
            from datetime import datetime
            end_date = datetime.fromisoformat(self.subscription_end.replace('Z', '+00:00'))
            return end_date > datetime.now()
        except (ValueError, AttributeError):
            return False
    
    def get_subscription_status(self) -> str:
        """Get subscription status text"""
        if self.is_subscription_active():
            return "✅ Активна"
        return "❌ Не активна"
    
    def get_display_name(self) -> str:
        """Get display name for user"""
        if self.username:
            return f"@{self.username}"
        return f"user_{self.user_id}"
