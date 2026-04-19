"""
Top Traders Leaderboard - Глобальный рейтинг трейдеров
Объединяет результаты авто-торговли и ручных сделок
"""
import logging
from datetime import datetime
from telegram import Update
from telegram.ext import ContextTypes

from ..database import db_manager
from .keyboards import MAIN_KEYBOARD

logger = logging.getLogger(__name__)

# USD/RUB курс (будет обновляться динамически)
USD_RUB_RATE = 96.5


async def get_usd_rub_rate() -> float:
    """
    Получить актуальный курс USD/RUB.
    В будущем можно подключить API ЦБ или Binance P2P.
    """
    # TODO: Подключить реальный API для курса
    # Например: https://www.cbr-xml-daily.ru/daily_json.js
    global USD_RUB_RATE
    return USD_RUB_RATE


async def update_usd_rub_rate():
    """
    Обновить курс USD/RUB из внешнего источника.
    При недоступности внешних API используется фиксированный курс.
    """
    global USD_RUB_RATE
    try:
        import aiohttp
        timeout = aiohttp.ClientTimeout(total=3)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            # Пробуем ЦБ РФ API
            async with session.get('https://www.cbr-xml-daily.ru/daily_json.js') as resp:
                if resp.status == 200:
                    data = await resp.json()
                    usd_rate = data.get('Valute', {}).get('USD', {}).get('Value', 96.5)
                    if usd_rate and usd_rate > 0:
                        USD_RUB_RATE = usd_rate
                        logger.info(f"Updated USD/RUB rate: {USD_RUB_RATE}")
                        return
    except Exception as e:
        # Игнорируем ошибки сети - используем дефолтный курс
        pass
    
    # Пробуем альтернативный источник
    try:
        import aiohttp
        timeout = aiohttp.ClientTimeout(total=3)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get('https://api.exchangerate-api.com/v4/latest/USD') as resp:
                if resp.status == 200:
                    data = await resp.json()
                    rub_rate = data.get('rates', {}).get('RUB', 0)
                    if rub_rate and rub_rate > 0:
                        USD_RUB_RATE = rub_rate
                        logger.info(f"Updated USD/RUB rate from fallback: {USD_RUB_RATE}")
                        return
    except Exception:
        # Игнорируем ошибки - используем дефолтный курс
        pass
    
    # Используем текущий курс (дефолтный или предыдущий)
    logger.debug(f"Using USD/RUB rate: {USD_RUB_RATE}")


async def get_user_total_pnl(user_id: int) -> dict:
    """
    Получить общий PnL пользователя из всех источников.
    
    Returns:
        dict с ключами:
        - auto_pnl: PnL от авто-торговли
        - manual_pnl: PnL от ручных сделок
        - total_pnl: Общий PnL
        - total_trades: Общее количество сделок
        - winning_trades: Количество прибыльных сделок
    """
    # Получаем сделки пользователя
    trades = await db_manager.get_user_trades(user_id, limit=1000)
    
    auto_pnl = 0.0
    manual_pnl = 0.0
    total_trades = 0
    winning_trades = 0
    
    for trade in trades:
        if trade.status != "closed":
            continue
        
        total_trades += 1
        pnl = trade.pnl or 0
        
        # Разделяем по источнику (is_demo = авто, real = может быть ручным)
        # TODO: Добавить поле source в Trade для различения авто/ручных
        if trade.is_demo:
            auto_pnl += pnl
        else:
            # Пока считаем все real сделки как ручные
            manual_pnl += pnl
        
        if pnl > 0:
            winning_trades += 1
    
    return {
        'auto_pnl': auto_pnl,
        'manual_pnl': manual_pnl,
        'total_pnl': auto_pnl + manual_pnl,
        'total_trades': total_trades,
        'winning_trades': winning_trades
    }


async def get_leaderboard_data(limit: int = 10) -> list:
    """
    Получить данные для рейтинга.
    
    Returns:
        List of dicts with user stats
    """
    # Получаем все закрытые сделки
    all_trades = await db_manager.get_all_trades_for_leaderboard(limit=10000)
    
    # Агрегируем по пользователям
    traders_stats = {}
    hidden_users = set()
    
    for trade in all_trades:
        user_id = trade['user_id']
        if user_id == 0:
            continue
        
        # Проверяем, скрыт ли пользователь из рейтинга
        if trade.get('hide_from_leaderboard', False):
            hidden_users.add(user_id)
            continue
        
        if user_id not in traders_stats:
            traders_stats[user_id] = {
                'username': trade['username'],
                'total_pnl': 0.0,
                'total_trades': 0,
                'winning_trades': 0
            }
        
        traders_stats[user_id]['total_pnl'] += trade['pnl']
        traders_stats[user_id]['total_trades'] += 1
        if trade['pnl'] > 0:
            traders_stats[user_id]['winning_trades'] += 1
    
    # Конвертируем в список и считаем win rate
    traders_data = []
    for user_id, stats in traders_stats.items():
        win_rate = (stats['winning_trades'] / stats['total_trades'] * 100) if stats['total_trades'] > 0 else 0
        traders_data.append({
            'user_id': user_id,
            'username': stats['username'],
            'total_pnl': stats['total_pnl'],
            'total_trades': stats['total_trades'],
            'win_rate': win_rate,
            'hidden': user_id in hidden_users
        })
    
    # Сортируем по PnL
    traders_data.sort(key=lambda x: x['total_pnl'], reverse=True)
    
    return traders_data[:limit], traders_data


def format_username(username: str, hide: bool = False) -> str:
    """
    Форматировать юзернейм для отображения.
    Если hide=True, частично скрывает имя.
    """
    if hide or not username:
        return "👤 Аноним"
    
    # Если имя слишком короткое, показываем как есть
    if len(username) <= 3:
        return f"@{username}"
    
    # Частичное скрытие: i***n_trade
    # Показываем первую букву, *** и последние 4 символа
    if len(username) > 6:
        return f"@{username[0]}***{username[-4:]}"
    
    return f"@{username}"


async def top_traders_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Показать глобальный рейтинг трейдеров.
    Объединяет авто-торговлю и ручные сделки.
    """
    user_id = update.effective_user.id
    
    try:
        # Обновляем курс
        await update_usd_rub_rate()
        
        # Получаем данные для рейтинга
        top_traders, all_traders = await get_leaderboard_data(limit=10)
        
        if not top_traders:
            await update.message.reply_text(
                "🏆 <b>ТОП ТРЕЙДЕРОВ</b>\n\n"
                "📊 Пока нет данных для отображения.\n"
                "Начните торговать, чтобы попасть в рейтинг!",
                reply_markup=MAIN_KEYBOARD,
                parse_mode="HTML"
            )
            return
        
        # Строим текст рейтинга
        leaderboard_text = "🏆 <b>ТОП-10 ТРЕЙДЕРОВ ЗА ВСЕ ВРЕМЯ</b>\n\n"
        
        # Медали для топ-3
        medals = ["🥇", "🥈", "🥉"]
        
        for i, trader in enumerate(top_traders):
            place = i + 1
            
            # Форматируем имя
            username = format_username(trader['username'])
            
            # PnL в USD и RUB
            pnl_usd = trader['total_pnl']
            pnl_rub = pnl_usd * USD_RUB_RATE
            
            # Знак для PnL
            pnl_sign = "+" if pnl_usd >= 0 else ""
            pnl_emoji = "🟢" if pnl_usd >= 0 else "🔴"
            
            # Форматирование строки
            if place <= 3:
                medal = medals[i]
                leaderboard_text += f"{medal} <b>{username}</b>  —  "
            else:
                leaderboard_text += f"{place}. <b>{username}</b>  —  "
            
            # PnL с эмодзи
            leaderboard_text += f"{pnl_emoji} <code>{pnl_sign}{pnl_usd:,.0f}</code> $  "
            leaderboard_text += f"(<code>{pnl_sign}{pnl_rub:,.0f}</code> ₽)\n"
        
        # Находим позицию текущего пользователя
        user_position = None
        user_pnl = 0
        for i, trader in enumerate(all_traders):
            if trader['user_id'] == user_id:
                user_position = i + 1
                user_pnl = trader['total_pnl']
                break
        
        # Футер
        leaderboard_text += "\n━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        
        # Время обновления
        update_time = datetime.now().strftime('%d.%m.%Y %H:%M')
        leaderboard_text += f"🔄 Обновлено: <code>{update_time}</code>\n"
        
        # Позиция пользователя
        if user_position:
            if user_position <= 10:
                leaderboard_text += f"👤 Ты в ТОПе! Место: <b>#{user_position}</b>\n"
            else:
                pnl_sign = "+" if user_pnl >= 0 else ""
                leaderboard_text += f"👤 Твой результат: <b>#{user_position}</b> место "
                leaderboard_text += f"(<code>{pnl_sign}{user_pnl:,.0f}</code> $)\n"
        else:
            leaderboard_text += "👤 Твой результат: пока нет сделок\n"
        
        # Курс валют
        leaderboard_text += f"💱 Курс: <code>1$ = {USD_RUB_RATE:.1f}₽</code>"
        
        await update.message.reply_text(
            leaderboard_text,
            reply_markup=MAIN_KEYBOARD,
            parse_mode="HTML"
        )
    
    except Exception as e:
        logger.error(f"Error in top_traders_command: {e}")
        await update.message.reply_text(
            "⚠️ Ошибка при получении данных рейтинга.",
            reply_markup=MAIN_KEYBOARD
        )


async def get_user_rank(user_id: int) -> dict:
    """
    Получить позицию пользователя в рейтинге.
    
    Returns:
        dict с ключами: position, total_pnl, total_traders
    """
    _, all_traders = await get_leaderboard_data(limit=1000)
    
    for i, trader in enumerate(all_traders):
        if trader['user_id'] == user_id:
            return {
                'position': i + 1,
                'total_pnl': trader['total_pnl'],
                'total_traders': len(all_traders),
                'win_rate': trader['win_rate']
            }
    
    return {
        'position': None,
        'total_pnl': 0,
        'total_traders': len(all_traders),
        'win_rate': 0
    }
