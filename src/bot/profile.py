"""
Profile System - User profile display
"""
import logging
from datetime import datetime, timedelta

from telegram import Update
from telegram.ext import ContextTypes

from ..database import db_manager
from ..exchange import BybitClient, market_data

logger = logging.getLogger(__name__)

# USD/RUB rate for display
USD_RUB_RATE = 96.5


async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handler for the Profile button.
    Shows user profile with portfolio, balance, and trading statistics.
    """
    user = update.effective_user
    user_id = user.id
    username = user.username or f"user_{user_id}"
    
    logger.info(f"User {user_id} accessed profile")
    
    # Get user keys
    user_keys = await db_manager.get_user_keys(user_id)
    
    if not user_keys.is_registered:
        await update.message.reply_text(
            "❌ Вы не зарегистрированы. Используйте /start",
            reply_markup=None
        )
        return
    
    # Get user's API keys based on current mode
    demo_mode = user_keys.demo_mode
    if demo_mode:
        api_key = user_keys.demo_api_key
        api_secret = user_keys.demo_api_secret
    else:
        api_key = user_keys.real_api_key
        api_secret = user_keys.real_api_secret
    
    mode_label = "🧪 DEMO" if demo_mode else "💰 REAL"
    mode_status = "Demo Mode" if demo_mode else "Real Trading"
    
    # Initialize client and get balance
    balance_info = None
    api_error = None
    if api_key and api_secret:
        try:
            client = BybitClient()
            success = await client.initialize_with_keys(api_key, api_secret, demo_mode=demo_mode)
            if success:
                balance_info = await market_data.get_balance_with_client(client, "USDT")
            else:
                api_error = "Не удалось подключиться к API. Проверьте правильность ключей."
        except Exception as e:
            logger.error(f"Error getting balance for user {user_id}: {e}")
            api_error = "Ошибка подключения к API. Ключи могут быть неверными."
    
    # Если API ключи не работают - показываем ошибку вместо профиля
    if api_error:
        await update.message.reply_text(
            f"❌ <b>Ошибка загрузки профиля</b>\n\n"
            f"{api_error}\n\n"
            f"Перейдите в ⚙️ <b>Настройки</b> и проверьте или обновите ваши API ключи.",
            parse_mode="HTML"
        )
        return
    
    # Get trades data
    all_trades = await db_manager.get_recent_trades(limit=100)
    
    # Filter trades by mode
    if demo_mode:
        user_trades = [t for t in all_trades if t.is_demo]
    else:
        user_trades = [t for t in all_trades if not t.is_demo]
    
    # Get today's trades
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    today_trades = [
        t for t in user_trades 
        if t.close_time and datetime.fromisoformat(t.close_time.replace('Z', '+00:00')) >= today_start
    ]
    
    # Calculate statistics
    total_trades = len(user_trades)
    today_trades_count = len(today_trades)
    
    closed_trades = [t for t in user_trades if t.status == "closed" and t.pnl is not None]
    winning_trades = [t for t in closed_trades if t.pnl > 0]
    losing_trades = [t for t in closed_trades if t.pnl < 0]
    
    win_rate = (len(winning_trades) / len(closed_trades) * 100) if closed_trades else 0
    total_pnl = sum(t.pnl for t in closed_trades)
    today_pnl = sum(t.pnl for t in today_trades if t.status == "closed" and t.pnl is not None)
    
    # Get open positions count
    open_positions = len([t for t in user_trades if t.status == "open"])
    
    # Format the profile message
    profile_text = f"""
<b>👤 ПРОФИЛЬ ТРЕЙДЕРА</b>          

👤 <b>Пользователь:</b> @{username}
🆔 <b>ID:</b> <code>{user_id}</code>
📊 <b>Режим:</b> {mode_label}


<b>💰 ПОРТФЕЛЬ</b>                 

"""
    
    if balance_info:
        balance_rub = balance_info.total_balance * USD_RUB_RATE
        available_rub = balance_info.available_balance * USD_RUB_RATE
        unrealized_rub = balance_info.unrealized_pnl * USD_RUB_RATE
        
        profile_text += f"""💵 <b>Баланс USDT:</b>
├─ Общий: <code>{balance_info.total_balance:.2f}</code> $ ({balance_rub:,.0f} ₽)
├─ Доступно: <code>{balance_info.available_balance:.2f}</code> $ ({available_rub:,.0f} ₽)
└─ Unrealized PnL: {'🟢' if balance_info.unrealized_pnl >= 0 else '🔴'} <code>{balance_info.unrealized_pnl:.2f}</code> $ ({unrealized_rub:+.0f} ₽)

"""
    else:
        profile_text += """💵 <b>Баланс USDT:</b>
└─ ❌ Не удалось получить данные

"""
    
    profile_text += f"""
<b>📈 СТАТИСТИКА СДЕЛОК</b>          


📊 <b>Всего сделок:</b> <code>{total_trades}</code>
📅 <b>За сегодня:</b> <code>{today_trades_count}</code>
📂 <b>Открытых позиций:</b> <code>{open_positions}</code>

✅ <b>Прибыльных:</b> <code>{len(winning_trades)}</code>
❌ <b>Убыточных:</b> <code>{len(losing_trades)}</code>
📈 <b>Win Rate:</b> <code>{win_rate:.1f}%</code>

💰 <b>Общий PnL:</b> {'🟢' if total_pnl >= 0 else '🔴'} <code>{total_pnl:+.2f}</code> $ ({total_pnl * USD_RUB_RATE:+.0f} ₽)
📅 <b>PnL за сегодня:</b> {'🟢' if today_pnl >= 0 else '🔴'} <code>{today_pnl:+.2f}</code> $ ({today_pnl * USD_RUB_RATE:+.0f} ₽)


"""
    
    await update.message.reply_text(profile_text, parse_mode="HTML")
