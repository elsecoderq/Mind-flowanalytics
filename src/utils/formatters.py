"""
Formatters Module - Text formatting utilities
"""
from typing import Optional


def format_price(price: Optional[float]) -> str:
    """Format price for display"""
    if price is None or price == 0:
        return "N/A"
    
    if price < 0.001:
        return f"{price:.8f}".rstrip('0').rstrip('.')
    elif price < 1:
        return f"{price:.5f}".rstrip('0').rstrip('.')
    else:
        return f"{price:.3f}".rstrip('0').rstrip('.')


def format_pnl(pnl: float, include_sign: bool = True) -> str:
    """Format PnL for display"""
    if pnl == 0:
        return "0.00"
    
    sign = "+" if pnl > 0 and include_sign else ""
    return f"{sign}{pnl:.2f}"


def format_percentage(value: float, include_sign: bool = True) -> str:
    """Format percentage for display"""
    if value == 0:
        return "0.00%"
    
    sign = "+" if value > 0 and include_sign else ""
    return f"{sign}{value:.2f}%"


def format_volume(volume: float, in_millions: bool = True) -> str:
    """Format volume for display"""
    if in_millions:
        return f"{volume / 1_000_000:.1f}M"
    return f"{volume:,.0f}"


def format_duration(hours: float) -> str:
    """Format duration in hours to human readable"""
    if hours < 1:
        return f"{int(hours * 60)} мин."
    elif hours < 24:
        return f"{hours:.1f} ч."
    else:
        days = hours / 24
        return f"{days:.1f} дн."


def get_pnl_emoji(pnl: float) -> str:
    """Get emoji for PnL"""
    if pnl > 0:
        return "🟢"
    elif pnl < 0:
        return "🔴"
    return "⚪️"


def get_side_emoji(side: str) -> str:
    """Get emoji for trade side"""
    return "🟢" if side.lower() == "long" else "🔴"


def truncate_text(text: str, max_length: int = 60) -> str:
    """Truncate text with ellipsis"""
    if len(text) <= max_length:
        return text
    return text[:max_length-3] + "..."
