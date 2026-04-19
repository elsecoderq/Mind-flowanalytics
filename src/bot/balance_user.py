"""
Balance User - Логика выдачи баланса пользователю через админ-панель
"""
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes

from ..database import db_manager
from ..config import settings

logger = logging.getLogger(__name__)


# Состояния для выдачи баланса
STATE_ADMIN_GIVE_BALANCE_USERNAME = 42
STATE_ADMIN_GIVE_BALANCE_AMOUNT = 43


def get_balance_type_keyboard() -> InlineKeyboardMarkup:
    """Получить клавиатуру для выбора типа баланса"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💰 Реальный баланс", callback_data="balance_type_real")
        ],
        [
            InlineKeyboardButton("🧪 Демо баланс", callback_data="balance_type_demo")
        ],
        [
            InlineKeyboardButton("🔙 Назад", callback_data="admin_back")
        ]
    ])


def get_balance_confirm_keyboard() -> InlineKeyboardMarkup:
    """Получить клавиатуру для подтверждения выдачи баланса"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Подтвердить", callback_data="balance_confirm")
        ],
        [
            InlineKeyboardButton("❌ Отмена", callback_data="balance_cancel")
        ]
    ])


async def handle_admin_give_balance_username(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Обработка ввода username пользователя для выдачи реферального баланса.
    
    Админ вводит username (без @) пользователя, которому нужно выдать баланс.
    """
    text = update.message.text.strip()
    user_id = update.effective_user.id
    
    logger.info(f"handle_admin_give_balance_username called with text: {text}, user_id: {user_id}")
    
    # Проверка прав администратора
    if not settings.is_admin(user_id):
        await update.message.reply_text("⛔ Доступ запрещён")
        return STATE_ADMIN_GIVE_BALANCE_USERNAME
    
    # Проверка состояния
    current_state = context.user_data.get('current_state')
    is_giving_balance = (current_state == STATE_ADMIN_GIVE_BALANCE_USERNAME or 
                         context.user_data.get('admin_give_balance_mode'))
    
    # Проверка на команду "Назад"
    if text == "🔙 Назад" or text == "❌ Отмена":
        context.user_data.pop('admin_give_balance_mode', None)
        context.user_data.pop('current_state', None)
        
        # Возврат в админ-панель
        total_users = await db_manager.get_total_users_count()
        active_trades = await db_manager.get_active_trades_count()
        update_time = datetime.now().strftime('%d.%m.%Y %H:%M')
        
        from .keyboards import get_admin_main_keyboard
        from ..config import bot_texts
        
        admin_text = bot_texts.admin_panel_main.format(
            total_users=total_users,
            active_trades=active_trades,
            total_balance=0.0,
            update_time=update_time
        )
        
        await update.message.reply_text(
            admin_text,
            reply_markup=get_admin_main_keyboard(),
            parse_mode="HTML"
        )
        return 30  # STATE_ADMIN_PANEL
    
    # Проверка на команды главного меню
    main_menu_commands = [
        "📊 Статистика", "🚀 Авто-трейдинг", 
        "🛑 PANIC CLOSE", "⚙️ Настройки", "👤 Профиль", 
        "🎁 Реферальная система", "📦 Пакеты"
    ]
    if text in main_menu_commands:
        context.user_data.pop('admin_give_balance_mode', None)
        context.user_data.pop('current_state', None)
        from .handlers import handle_text_message
        await handle_text_message(update, context)
        return 10  # STATE_MAIN_MENU
    
    # Удаление @ если есть
    username = text.lstrip('@')
    
    if not username or len(username) < 2:
        await update.message.reply_text(
            "❌ Введите username пользователя (без @)",
            parse_mode="HTML"
        )
        return STATE_ADMIN_GIVE_BALANCE_USERNAME
    
    # Поиск пользователя по username
    all_users = await db_manager.get_all_users()
    target_user = None
    for user in all_users:
        if user.username and user.username.lower() == username.lower():
            target_user = user
            break
    
    if not target_user:
        await update.message.reply_text(
            f"❌ Пользователь с username @{username} не найден.\n"
            "Пользователь должен быть зарегистрирован в боте.",
            parse_mode="HTML"
        )
        return STATE_ADMIN_GIVE_BALANCE_USERNAME
    
    # Сохранение данных пользователя для следующего шага
    context.user_data['balance_target_user_id'] = target_user.user_id
    context.user_data['balance_target_username'] = username
    context.user_data['admin_give_balance_mode'] = False  # Завершен ввод username
    
    # Получаем реферальный баланс пользователя
    ref_balance_info = await db_manager.get_referral_balance(target_user.user_id)
    current_ref_balance = ref_balance_info.get('balance', 0.0)
    
    # Сразу запрашиваем сумму (без выбора типа баланса)
    await update.message.reply_text(
        f"✅ Пользователь: @{username} (ID: {target_user.user_id})\n"
        f"💰 Текущий реферальный баланс: <b>{current_ref_balance:.2f} USDT</b>\n\n"
        "Введите сумму для добавления к реферальному балансу (в USDT):\n"
        "<i>Например: 100 или 50.50</i>",
        parse_mode="HTML"
    )
    return STATE_ADMIN_GIVE_BALANCE_AMOUNT


async def handle_admin_balance_type_select(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Обработка выбора типа баланса (реальный/демо).
    
    После выбора типа запрашиваем сумму.
    """
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data
    
    logger.info(f"handle_admin_balance_type_select called with data: {data}, user_id: {user_id}")
    
    # Проверка прав администратора
    if not settings.is_admin(user_id):
        await query.answer("⛔ Доступ запрещён", show_alert=True)
        return 30  # STATE_ADMIN_PANEL
    
    # Обработка кнопки "Назад"
    if data == "admin_back" or data == "balance_cancel":
        context.user_data.pop('admin_give_balance_mode', None)
        context.user_data.pop('current_state', None)
        context.user_data.pop('balance_target_user_id', None)
        context.user_data.pop('balance_target_username', None)
        context.user_data.pop('balance_type', None)
        
        # Возврат в админ-панель
        from .keyboards import get_admin_main_keyboard
        from ..config import bot_texts
        
        total_users = await db_manager.get_total_users_count()
        active_trades = await db_manager.get_active_trades_count()
        update_time = datetime.now().strftime('%d.%m.%Y %H:%M')
        
        admin_text = bot_texts.admin_panel_main.format(
            total_users=total_users,
            active_trades=active_trades,
            total_balance=0.0,
            update_time=update_time
        )
        
        await query.message.edit_text(admin_text, parse_mode="HTML")
        await query.message.edit_reply_markup(reply_markup=get_admin_main_keyboard())
        return 30  # STATE_ADMIN_PANEL
    
    # Получение данных целевого пользователя
    target_user_id = context.user_data.get('balance_target_user_id')
    target_username = context.user_data.get('balance_target_username', 'unknown')
    
    if not target_user_id:
        await query.message.edit_text(
            "❌ Ошибка: не выбран пользователь",
            parse_mode="HTML"
        )
        return 30  # STATE_ADMIN_PANEL
    
    # Сохранение типа баланса
    if data == "balance_type_real":
        context.user_data['balance_type'] = 'real'
        balance_type_text = "💰 Реальный баланс"
    elif data == "balance_type_demo":
        context.user_data['balance_type'] = 'demo'
        balance_type_text = "🧪 Демо баланс"
    else:
        await query.answer("Неизвестный тип баланса", show_alert=True)
        return STATE_ADMIN_GIVE_BALANCE_AMOUNT
    
    # Запрос суммы
    await query.message.edit_text(
        f"✅ Пользователь: @{target_username} (ID: {target_user_id})\n"
        f"📋 Тип: {balance_type_text}\n\n"
        "Введите сумму для установки (в USDT):\n"
        "<i>Например: 100 или 50.50</i>",
        parse_mode="HTML"
    )
    
    # Устанавливаем состояние для ввода суммы
    context.user_data['current_state'] = STATE_ADMIN_GIVE_BALANCE_AMOUNT
    context.user_data['waiting_for_balance_amount'] = True
    
    return STATE_ADMIN_GIVE_BALANCE_AMOUNT


async def handle_admin_balance_amount_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Обработка ввода суммы для реферального баланса.
    
    После ввода суммы показываем подтверждение.
    """
    text = update.message.text.strip()
    user_id = update.effective_user.id
    
    logger.info(f"handle_admin_balance_amount_input called with text: {text}, user_id: {user_id}")
    
    # Проверка прав администратора
    if not settings.is_admin(user_id):
        await update.message.reply_text("⛔ Доступ запрещён")
        return 30  # STATE_ADMIN_PANEL
    
    # Проверка состояния - должен быть выбран пользователь
    if not context.user_data.get('balance_target_user_id'):
        # Если еще не ввели username - не принимаем сумму
        await update.message.reply_text(
            "❌ Сначала введите username пользователя",
            parse_mode="HTML"
        )
        return STATE_ADMIN_GIVE_BALANCE_USERNAME
    
    # Проверка на команду "Назад"
    if text == "🔙 Назад" or text == "❌ Отмена":
        context.user_data.pop('admin_give_balance_mode', None)
        context.user_data.pop('current_state', None)
        context.user_data.pop('balance_target_user_id', None)
        context.user_data.pop('balance_target_username', None)
        
        # Возврат в админ-панель
        from .keyboards import get_admin_main_keyboard
        from ..config import bot_texts
        
        total_users = await db_manager.get_total_users_count()
        active_trades = await db_manager.get_active_trades_count()
        update_time = datetime.now().strftime('%d.%m.%Y %H:%M')
        
        admin_text = bot_texts.admin_panel_main.format(
            total_users=total_users,
            active_trades=active_trades,
            total_balance=0.0,
            update_time=update_time
        )
        
        await update.message.reply_text(
            admin_text,
            reply_markup=get_admin_main_keyboard(),
            parse_mode="HTML"
        )
        return 30  # STATE_ADMIN_PANEL
    
    # Парсинг суммы
    try:
        # Удаление лишних символов
        clean_text = text.replace(',', '.').strip()
        amount = float(clean_text)
        
        if amount < 0:
            await update.message.reply_text(
                "❌ Сумма не может быть отрицательной. Попробуйте снова:",
                parse_mode="HTML"
            )
            return STATE_ADMIN_GIVE_BALANCE_AMOUNT
        
        if amount > 10000000:
            await update.message.reply_text(
                "❌ Слишком большая сумма. Максимум 10,000,000 USDT. Попробуйте снова:",
                parse_mode="HTML"
            )
            return STATE_ADMIN_GIVE_BALANCE_AMOUNT
        
    except ValueError:
        await update.message.reply_text(
            "❌ Неверный формат. Введите число (например: 100 или 50.50):",
            parse_mode="HTML"
        )
        return STATE_ADMIN_GIVE_BALANCE_AMOUNT
    
    # Получение сохраненных данных
    target_user_id = context.user_data.get('balance_target_user_id')
    target_username = context.user_data.get('balance_target_username', 'unknown')
    
    # Сохранение суммы для подтверждения
    context.user_data['balance_amount'] = amount
    
    # Показ подтверждения
    await update.message.reply_text(
        f"⚠️ <b>Подтверждение выдачи реферального баланса</b>\n\n"
        f"👤 Пользователь: @{target_username} (ID: {target_user_id})\n"
        f"💵 Сумма: <b>{amount:.2f} USDT</b>\n\n"
        "Подтвердите действие:",
        parse_mode="HTML",
        reply_markup=get_balance_confirm_keyboard()
    )
    
    return STATE_ADMIN_GIVE_BALANCE_AMOUNT


async def handle_admin_balance_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Подтверждение и выполнение выдачи реферального баланса.
    """
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data
    
    logger.info(f"handle_admin_balance_confirm called with data: {data}, user_id: {user_id}")
    
    # Проверка прав администратора
    if not settings.is_admin(user_id):
        await query.answer("⛔ Доступ запрещён", show_alert=True)
        return 30  # STATE_ADMIN_PANEL
    
    # Обработка отмены
    if data == "balance_cancel":
        context.user_data.pop('waiting_for_balance_amount', None)
        context.user_data.pop('admin_give_balance_mode', None)
        context.user_data.pop('current_state', None)
        context.user_data.pop('balance_target_user_id', None)
        context.user_data.pop('balance_target_username', None)
        context.user_data.pop('balance_type', None)
        context.user_data.pop('balance_amount', None)
        
        await query.message.edit_text(
            "❌ Выдача баланса отменена",
            parse_mode="HTML"
        )
        return 30  # STATE_ADMIN_PANEL
    
    # Получение сохраненных данных
    target_user_id = context.user_data.get('balance_target_user_id')
    target_username = context.user_data.get('balance_target_username', 'unknown')
    amount = context.user_data.get('balance_amount', 0)
    
    if not target_user_id:
        await query.message.edit_text(
            "❌ Ошибка: не выбран пользователь",
            parse_mode="HTML"
        )
        return 30  # STATE_ADMIN_PANEL
    
    # Выполнение выдачи реферального баланса
    try:
        # Добавляем реферальный баланс
        await db_manager.add_referral_balance(target_user_id, amount)
        
        # Успешное сообщение
        await query.message.edit_text(
            f"✅ <b>Реферальный баланс успешно выдан!</b>\n\n"
            f"👤 Пользователь: @{target_username} (ID: {target_user_id})\n"
            f"💵 Сумма: <b>{amount:.2f} USDT</b>",
            parse_mode="HTML"
        )
        
        # Отправка уведомления пользователю
        try:
            await context.bot.send_message(
                chat_id=target_user_id,
                text=f"💰 <b>Вам начислен реферальный баланс!</b>\n\n"
                     f"Сумма: <b>{amount:.2f} USDT</b>\n\n"
                     "Теперь вы можете вывести эти средства через реферальную систему.",
                parse_mode="HTML"
            )
        except Exception as e:
            logger.warning(f"Could not notify user {target_user_id}: {e}")
        
        logger.info(f"Admin {user_id} gave referral balance {amount} USDT to user {target_user_id}")
        
    except Exception as e:
        logger.error(f"Error setting referral balance: {e}")
        await query.message.edit_text(
            f"❌ Ошибка при выдаче баланса: {str(e)}",
            parse_mode="HTML"
        )
    
    # Очистка контекста
    context.user_data.pop('waiting_for_balance_amount', None)
    context.user_data.pop('admin_give_balance_mode', None)
    context.user_data.pop('current_state', None)
    context.user_data.pop('balance_target_user_id', None)
    context.user_data.pop('balance_target_username', None)
    context.user_data.pop('balance_type', None)
    context.user_data.pop('balance_amount', None)
    
    return 30  # STATE_ADMIN_PANEL
