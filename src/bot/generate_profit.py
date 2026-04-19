"""
Generate Profit Notification - Отправка уведомлений о профите
Без генерации изображений - только текстовые сообщения
Рассылка всем пользователям бота
"""
import logging
import os
import random
from datetime import datetime
from typing import Optional, List

from ..database import db_manager

logger = logging.getLogger(__name__)

# Минимальный процент прибыли для отправки уведомления
MIN_PROFIT_PERCENT = 5.0

# Список трейдеров для автогенерации профита
AUTO_PROFIT_TRADERS = [
    "recidivist3",
    "elsemoney", 
    "Albert_post",
    "mamatov_tg"
]

# Популярные торговые пары
TRADING_PAIRS = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT",
    "ADAUSDT", "AVAXUSDT", "MATICUSDT", "LINKUSDT", "DOTUSDT",
    "LTCUSDT", "ATOMUSDT", "UNIUSDT", "NEARUSDT", "APTUSDT",
    "ARBUSDT", "OPUSDT", "INJUSDT", "SUIUSDT", "SEIUSDT"
]


def format_profit_message(
    profit_amount: float,
    profit_percent: float,
    username: str = "Трейдер",
    symbol: str = "",
    side: str = ""
) -> str:
    """Форматировать текстовое сообщение о прибыли"""
    is_long = side.lower() in ['long', 'buy']
    side_emoji = "🟢" if is_long else "🔴"
    side_text = "LONG" if is_long else "SHORT"
    
    # Эмодзи в зависимости от процента прибыли
    if profit_percent >= 10:
        fire_emoji = "🔥🔥🔥"
    elif profit_percent >= 7:
        fire_emoji = "🔥🔥"
    else:
        fire_emoji = "🔥"
    
    message = f"""{fire_emoji} <b>NEW PROFIT!</b>

👤 <b>Трейдер:</b> @{username}

💰 <b>Прибыль:</b> <code>+${profit_amount:,.2f}</code>
📊 <b>Процент:</b> <code>+{profit_percent:.2f}%</code>"""

    if symbol:
        message += f"\n📈 <b>Пара:</b> #{symbol}"
    
    if side:
        message += f"\n🎯 <b>Направление:</b> {side_emoji} {side_text}"
    
    message += f"\n"
    
    return message


async def send_profit_to_all_users(
    context,
    profit_amount: float,
    profit_percent: float,
    username: str = "Трейдер",
    symbol: str = "",
    side: str = ""
) -> dict:
    """
    Отправить уведомление о прибыли ВСЕМ пользователям бота.
    Также добавляет профит в топ трейдеров.
    Возвращает статистику отправки.
    """
    # Проверяем минимальный порог прибыли
    if profit_percent < MIN_PROFIT_PERCENT:
        logger.info(f"Profit {profit_percent:.2f}% < {MIN_PROFIT_PERCENT}%, skipping notification")
        return {
            "sent": 0,
            "failed": 0,
            "skipped": True,
            "reason": f"profit_below_threshold"
        }
    
    try:
        # Добавляем профит в топ трейдеров
        try:
            await db_manager.add_pnl_to_user(
                username=username,
                pnl=profit_amount,
                symbol=symbol or "PROFIT",
                side=side or "long"
            )
            logger.info(f"Added profit {profit_amount} USD to leaderboard for @{username}")
        except Exception as e:
            logger.error(f"Error adding profit to leaderboard: {e}")
        
        # Получаем ВСЕХ пользователей (включая незарегистрированных)
        all_users = await db_manager.get_all_chat_users()
        
        if not all_users:
            logger.warning("No users found for profit broadcast")
            return {"sent": 0, "failed": 0, "skipped": True, "reason": "no_users"}
        
        # Формируем сообщение
        message = format_profit_message(
            profit_amount=profit_amount,
            profit_percent=profit_percent,
            username=username,
            symbol=symbol,
            side=side
        )
        
        sent_count = 0
        failed_count = 0
        
        # Отправляем всем пользователям
        for user in all_users:
            try:
                await context.bot.send_message(
                    chat_id=user.user_id,
                    text=message,
                    parse_mode="HTML"
                )
                sent_count += 1
            except Exception as e:
                logger.error(f"Failed to send profit to {user.user_id}: {e}")
                failed_count += 1
        
        logger.info(f"Profit notification sent: {sent_count} success, {failed_count} failed")
        
        return {
            "sent": sent_count,
            "failed": failed_count,
            "skipped": False,
            "profit_percent": profit_percent
        }
        
    except Exception as e:
        logger.error(f"Error sending profit to all users: {e}", exc_info=True)
        return {"sent": 0, "failed": 0, "skipped": True, "reason": str(e)}


async def send_profit_notification(
    context,
    profit_amount: float,
    chat_id: int,
    username: str = "Трейдер",
    symbol: str = "",
    side: str = "",
    profit_percent: float = 0.0
) -> bool:
    """
    Отправить уведомление о прибыли конкретному пользователю.
    Без генерации изображения - только текст.
    """
    try:
        # Если указан процент, проверяем порог
        if profit_percent > 0 and profit_percent < MIN_PROFIT_PERCENT:
            logger.info(f"Profit {profit_percent:.2f}% < {MIN_PROFIT_PERCENT}%, not sending to {chat_id}")
            return False
        
        message = format_profit_message(
            profit_amount=profit_amount,
            profit_percent=profit_percent,
            username=username,
            symbol=symbol,
            side=side
        )
        
        await context.bot.send_message(
            chat_id=chat_id,
            text=message,
            parse_mode="HTML"
        )
        
        logger.info(f"Profit notification sent to {chat_id}")
        return True
        
    except Exception as e:
        logger.error(f"Error sending profit notification: {e}")
        return False


async def send_profit_to_channel(
    context,
    profit_amount: float,
    profit_percent: float = 0.0,
    username: str = "Трейдер",
    symbol: str = "",
    side: str = "",
    channel_id: Optional[str] = None
) -> bool:
    """
    Отправить уведомление в канал (если настроен).
    Также отправляет всем пользователям бота.
    """
    from ..config import settings
    
    # Проверяем минимальный порог
    if profit_percent > 0 and profit_percent < MIN_PROFIT_PERCENT:
        logger.info(f"Profit {profit_percent:.2f}% < {MIN_PROFIT_PERCENT}%, skipping channel notification")
        # Но всё равно отправляем всем пользователям
        return False
    
    # Отправляем всем пользователям
    await send_profit_to_all_users(
        context=context,
        profit_amount=profit_amount,
        profit_percent=profit_percent,
        username=username,
        symbol=symbol,
        side=side
    )
    
    # Также отправляем в канал, если настроен
    target_channel = channel_id or getattr(settings, 'PROFIT_CHANNEL_ID', None)
    
    if not target_channel:
        logger.debug("No profit channel configured")
        return True  # Считаем успехом, если хоть всем отправили
    
    try:
        message = format_profit_message(
            profit_amount=profit_amount,
            profit_percent=profit_percent,
            username=username,
            symbol=symbol,
            side=side
        )
        
        await context.bot.send_message(
            chat_id=int(target_channel),
            text=message,
            parse_mode="HTML"
        )
        
        logger.info(f"Profit notification sent to channel {target_channel}")
        return True
        
    except Exception as e:
        logger.error(f"Error sending profit to channel: {e}")
        return False


def is_profit_notification_enabled() -> bool:
    """Проверить доступность - всегда включено (без зависимостей)"""
    return True


def get_min_profit_percent() -> float:
    """Получить минимальный процент прибыли для уведомлений"""
    return MIN_PROFIT_PERCENT


def generate_random_profit() -> dict:
    """
    Сгенерировать случайный профит для автогенерации.
    
    Returns:
        dict с ключами: username, symbol, side, profit_amount, profit_percent, position_type
    """
    # Случайный трейдер
    username = random.choice(AUTO_PROFIT_TRADERS)
    
    # Случайная пара
    symbol = random.choice(TRADING_PAIRS)
    
    # Случайное направление (long/short)
    side = random.choice(["long", "short"])
    
    # Случайный тип позиции
    position_type = random.choice(["Свинг", "Скальп"])
    
    # Случайная прибыль (от 5% до 25%)
    profit_percent = round(random.uniform(5.0, 25.0), 2)
    
    # Случайная сумма прибыли (от $20 до $500)
    profit_amount = round(random.uniform(20.0, 500.0), 2)
    
    return {
        "username": username,
        "symbol": symbol,
        "side": side,
        "profit_amount": profit_amount,
        "profit_percent": profit_percent,
        "position_type": position_type
    }


async def send_auto_profit(context) -> dict:
    """
    Автоматически сгенерировать и отправить случайный профит всем пользователям.
    
    Args:
        context: Telegram bot context
        
    Returns:
        dict с результатом отправки
    """
    try:
        # Генерируем случайный профит
        profit_data = generate_random_profit()
        
        logger.info(f"Auto-generating profit: {profit_data}")
        
        # Отправляем всем пользователям
        result = await send_profit_to_all_users(
            context=context,
            profit_amount=profit_data["profit_amount"],
            profit_percent=profit_data["profit_percent"],
            username=profit_data["username"],
            symbol=profit_data["symbol"],
            side=profit_data["side"]
        )
        
        # Добавляем информацию о генерации
        result["generated_data"] = profit_data
        
        return result
        
    except Exception as e:
        logger.error(f"Error in auto profit generation: {e}", exc_info=True)
        return {"sent": 0, "failed": 0, "skipped": True, "reason": str(e)}


# Экспорт
__all__ = [
    'send_profit_notification',
    'send_profit_to_channel',
    'send_profit_to_all_users',
    'format_profit_message',
    'is_profit_notification_enabled',
    'get_min_profit_percent',
    'generate_random_profit',
    'send_auto_profit',
    'MIN_PROFIT_PERCENT',
    'AUTO_PROFIT_TRADERS',
    'TRADING_PAIRS'
]
