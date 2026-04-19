"""
Sessions Management - Subscription checking for trading modes

This module provides subscription validation logic when users select
DEMO or REAL trading modes.
"""
import logging
from datetime import datetime, timedelta
from typing import Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.database import db_manager
from src.config.packages import PackageDuration

logger = logging.getLogger(__name__)


# Package duration mapping (in days)
PACKAGE_DURATION_DAYS = {
    PackageDuration.HOURS_5: 0.208,  # ~5 hours (0.208 days)
    PackageDuration.DAY_1: 1,
    PackageDuration.DAY_3: 3,
    PackageDuration.WEEK_1: 7,
    PackageDuration.MONTH_1: 30,
}

# Package names to duration enum
PACKAGE_NAME_TO_DURATION = {
    "5 часов": PackageDuration.HOURS_5,
    "1 день": PackageDuration.DAY_1,
    "3 дня": PackageDuration.DAY_3,
    "1 Неделя": PackageDuration.WEEK_1,
    "1 Месяц": PackageDuration.MONTH_1,
}


async def check_subscription(user_id: int) -> dict:
    """
    Check user subscription status.
    
    Args:
        user_id: User ID to check
        
    Returns:
        dict with keys:
        - is_active: bool - whether subscription is active
        - end_date: str or None - ISO format end date
        - type: str or None - package type
        - days_left: int or None - days remaining (if active)
        - is_forever: bool - whether subscription is "forever"
    """
    try:
        user_keys = await db_manager.get_user_keys(user_id)
        
        if not user_keys.subscription_end:
            return {
                'is_active': False,
                'end_date': None,
                'type': None,
                'days_left': None,
                'is_forever': False,
                'reason': 'no_subscription'
            }
        
        # Check for "forever" subscription type
        is_forever = user_keys.subscription_type and user_keys.subscription_type.lower() == 'навсегда'
        
        if is_forever:
            # Forever subscription is always active
            logger.info(f"User {user_id} has forever subscription")
            return {
                'is_active': True,
                'end_date': user_keys.subscription_end,
                'type': user_keys.subscription_type,
                'days_left': 99999,  # Large number for "forever"
                'is_forever': True,
                'reason': None
            }
        
        try:
            end_date = datetime.fromisoformat(user_keys.subscription_end.replace('Z', '+00:00'))
            now = datetime.now()
            
            if end_date <= now:
                return {
                    'is_active': False,
                    'end_date': user_keys.subscription_end,
                    'type': user_keys.subscription_type,
                    'days_left': 0,
                    'is_forever': False,
                    'reason': 'expired'
                }
            
            # Calculate days left
            delta = end_date - now
            days_left = delta.days
            if delta.seconds > 0:
                days_left += 1  # Round up if there are remaining seconds
            
            return {
                'is_active': True,
                'end_date': user_keys.subscription_end,
                'type': user_keys.subscription_type,
                'days_left': days_left,
                'is_forever': False,
                'reason': None
            }
            
        except (ValueError, AttributeError) as e:
            logger.error(f"Error parsing subscription end date for user {user_id}: {e}")
            return {
                'is_active': False,
                'end_date': None,
                'type': None,
                'days_left': None,
                'is_forever': False,
                'reason': 'invalid_date'
            }
            
    except Exception as e:
        logger.error(f"Error checking subscription for user {user_id}: {e}")
        return {
            'is_active': False,
            'end_date': None,
            'type': None,
            'days_left': None,
            'is_forever': False,
            'reason': 'error'
        }


async def validate_trading_mode(user_id: int, mode: str) -> tuple[bool, Optional[str]]:
    """
    Validate if user can access the requested trading mode.
    
    DEMO mode is always free.
    REAL mode requires an active subscription.
    
    Args:
        user_id: User ID
        mode: Trading mode - "demo" or "real"
        
    Returns:
        tuple (is_valid: bool, error_message: str or None)
    """
    # DEMO mode is always free
    if mode.lower() == "demo":
        return True, None
    
    # REAL mode requires subscription
    if mode.lower() == "real":
        subscription = await check_subscription(user_id)
        
        if not subscription['is_active']:
            # Subscription is not active
            if subscription['reason'] == 'expired':
                # Subscription expired
                return False, "subscription_expired"
            elif subscription['reason'] == 'no_subscription':
                return False, "no_subscription"
            else:
                return False, "subscription_invalid"
        
        # Subscription is active
        return True, None
    
    # Unknown mode
    logger.warning(f"Unknown trading mode: {mode}")
    return False, "unknown_mode"


async def get_subscription_message(user_id: int, mode: str) -> str:
    """
    Get appropriate message for subscription status.
    
    Args:
        user_id: User ID
        mode: Trading mode that was attempted ("demo" or "real")
        
    Returns:
        Formatted message string
    """
    subscription = await check_subscription(user_id)
    
    if mode.lower() == "real":
        if not subscription['is_active']:
            if subscription['reason'] == 'expired':
                end_date = subscription.get('end_date')
                if end_date:
                    try:
                        end_dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
                        end_str = end_dt.strftime("%d.%m.%Y %H:%M")
                    except:
                        end_str = "неизвестно"
                    
                    return f"""❌ <b>Подписка истекла</b>

Ваша подписка закончилась {end_str}.

Для торговли на реальном счете необходимо приобрести подписку.

📦 <b>Доступные пакеты:</b>
• 5 часов — 70₽
• 1 день — 129₽
• 1 Неделя — 599₽
• 1 Месяц — 2599₽

Нажмите «📦 Пакеты» для оформления."""
                else:
                    return """❌ <b>Нет активной подписки</b>

Для торговли на реальном счете необходимо приобрести подписку.

📦 <b>Доступные пакеты:</b>
• 5 часов — 70₽
• 1 день — 129₽
• 1 Неделя — 599₽
• 1 Месяц — 2599₽

Нажмите «📦 Пакеты» для оформления."""
            
            elif subscription['reason'] == 'no_subscription':
                return """❌ <b>Нет активной подписки</b>

Для торговли на реальном счете необходимо приобрести подписку.

📦 <b>Доступные пакеты:</b>
• 5 часов — 70₽
• 1 день — 129₽
• 1 Неделя — 599₽
• 1 Месяц — 2599₽

Нажмите «📦 Пакеты» для оформления."""
    
    # Default message
    return """❌ Ошибка проверки подписки. Свяжитесь с администратором."""


async def activate_user_subscription(user_id: int, package_name: str) -> bool:
    """
    Activate user subscription based on package name.
    
    Args:
        user_id: User ID
        package_name: Package name in Russian (e.g., "1 день", "1 Неделя")
        
    Returns:
        True if activated successfully
    """
    duration = PACKAGE_NAME_TO_DURATION.get(package_name)
    
    if not duration:
        logger.error(f"Unknown package name: {package_name}")
        return False
    
    duration_days = PACKAGE_DURATION_DAYS.get(duration)
    
    if not duration_days:
        logger.error(f"Unknown duration for package: {package_name}")
        return False
    
    try:
        # Pass days directly to db_manager.activate_subscription
        await db_manager.activate_subscription(user_id, package_name, int(duration_days))
        logger.info(f"Subscription activated for user {user_id}: {package_name} for {duration_days} days")
        return True
    except Exception as e:
        logger.error(f"Error activating subscription: {e}")
        return False


def get_subscription_keyboard():
    """Get keyboard with subscription purchase option"""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    
    keyboard = [
        [InlineKeyboardButton("📦 Купить подписку", callback_data="open_packages")]
    ]
    
    return InlineKeyboardMarkup(keyboard)


async def show_subscription_status(user_id: int) -> str:
    """
    Get formatted subscription status text for display.
    
    Args:
        user_id: User ID
        
    Returns:
        Formatted status string
    """
    try:
        subscription = await check_subscription(user_id)
        
        if not subscription['is_active']:
            return "📦 <b>Подписка:</b> ❌ Не активна"
        
        # Active subscription
        days_left = subscription.get('days_left', 0)
        package_type = subscription.get('type', 'Пакет')
        is_forever = subscription.get('is_forever', False)
        
        # Format for "forever" subscription
        if is_forever:
            return f"""📦 <b>Подписка:</b> ✅ Активна
• Пакет: {package_type}
• Статус: ♾️ Навсегда"""
        
        # Format end date for regular subscriptions
        end_date = subscription.get('end_date')
        if end_date:
            try:
                end_dt = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
                end_str = end_dt.strftime("%d.%m.%Y %H:%M")
            except:
                end_str = "неизвестно"
        else:
            end_str = "неизвестно"
        
        return f"""📦 <b>Подписка:</b> ✅ Активна
• Пакет: {package_type}
• Осталось: ~{days_left} дн.
• Истекает: {end_str}"""
        
    except Exception as e:
        logger.error(f"Error showing subscription status for user {user_id}: {e}")
        return "📦 <b>Подписка:</b> ⚠️ Ошибка проверки"
