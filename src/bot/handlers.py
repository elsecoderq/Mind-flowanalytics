"""
Bot Handlers - Telegram command handlers
"""
import logging
import re
import asyncio
from datetime import datetime
from telegram import Update
from telegram.ext import ContextTypes

from ..config import settings, trading_config, bot_texts
from ..database import db_manager, UserAPIKeys
from ..exchange import BybitClient, market_data, order_executor
from ..services import market_scanner, task_scheduler
from ..utils.formatters import format_price, get_pnl_emoji
from .keyboards import (
    MAIN_KEYBOARD, get_main_keyboard, BACK_KEYBOARD, LEVERAGE_KEYBOARD, POSITION_TYPE_KEYBOARD,
    CONFIRM_TRADING_KEYBOARD, TRADING_TOGGLE_KEYBOARD, DEMO_KEYBOARD,
    TRADING_MODE_KEYBOARD, get_trading_mode_keyboard, get_deposit_amount_keyboard,
    get_settings_inline_keyboard, get_back_inline_keyboard,
    get_admin_main_keyboard, get_admin_users_keyboard, get_admin_back_keyboard,
    get_admin_broadcast_keyboard, get_user_agreement_keyboard, get_packages_keyboard,
    get_subscription_type_keyboard, get_leaderboard_settings_keyboard, get_ai_coins_keyboard,
    get_broadcast_confirm_keyboard, get_broadcast_constructor_kb, get_auto_profit_interval_keyboard
)
from .states import (
    STATE_REGISTRATION_START, STATE_REGISTRATION_DEMO_KEY, STATE_REGISTRATION_DEMO_SECRET,
    STATE_REGISTRATION_REAL_KEY, STATE_REGISTRATION_REAL_SECRET,
    STATE_MAIN_MENU, STATE_TRADING_MODE_SELECT, STATE_LEVERAGE_SELECT, STATE_POSITION_TYPE_SELECT, STATE_CONFIRM_TRADING, STATE_AUTO_TRADING_ACTIVE,
    STATE_SETTINGS_ADD_DEMO_KEY, STATE_SETTINGS_ADD_DEMO_SECRET,
    STATE_SETTINGS_ADD_REAL_KEY, STATE_SETTINGS_ADD_REAL_SECRET,
    STATE_ADMIN_PANEL, STATE_ADMIN_USERS, STATE_ADMIN_BROADCAST, STATE_ADMIN_STATS,
    STATE_DEPOSIT_AMOUNT_INPUT, STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME, STATE_ADMIN_GIVE_SUBSCRIPTION_SELECT,
    STATE_ADMIN_GIVE_BALANCE_USERNAME, STATE_ADMIN_GIVE_BALANCE_AMOUNT,
    STATE_WAITING_WITHDRAW_ADDRESS, STATE_CONFIRM_WITHDRAW,
    STATE_ADMIN_GENERATE_PROFIT_USERNAME, STATE_ADMIN_GENERATE_PROFIT_AMOUNT,
    STATE_ADMIN_EDIT_TOPS_SELECT_USER, STATE_ADMIN_EDIT_TOPS_PNL_AMOUNT,
    STATE_BROADCAST_WAITING_POST, STATE_BROADCAST_MENU,
    STATE_BROADCAST_EDITING_TEXT, STATE_BROADCAST_EDITING_MEDIA,
    STATE_BROADCAST_ADDING_BUTTON_TEXT, STATE_BROADCAST_ADDING_BUTTON_URL
)
from .sessions import check_subscription, validate_trading_mode, get_subscription_message, show_subscription_status, activate_user_subscription

logger = logging.getLogger(__name__)


# ==================== API Key Validation ====================

def validate_api_key(api_key: str) -> tuple[bool, str]:
    """
    Валидация API ключа Bybit.
    
    Возвращает (is_valid, error_message).
    Ключ должен быть:
    - Только буквенно-цифровым (A-Z, a-z, 0-9)
    - Длиной от 10 до 100 символов
    - Без пробелов, дефисов, спецсимволов
    - Без русских букв
    - Без слов типа "api", "demo", "secret", "key" и т.д.
    """
    if not api_key:
        return False, "API Key не может быть пустым."
    
    # Проверка на русские буквы
    if re.search(r'[а-яА-ЯёЁ]', api_key):
        return False, "API Key не должен содержать русские буквы. Введите только сам ключ."
    
    # Проверка на пробелы
    if ' ' in api_key:
        return False, "API Key не должен содержать пробелы. Введите только сам ключ без дополнительных слов."
    
    # Проверка на спецсимволы и знаки препинания (кроме букв и цифр ничего не должно быть)
    if not re.match(r'^[A-Za-z0-9]+$', api_key):
        return False, "API Key должен содержать только латинские буквы и цифры. Без дефисов, пробелов и спецсимволов."
    
    # Проверка длины
    if len(api_key) < 10:
        return False, "API Key слишком короткий. Обычно ключ Bybit содержит 20-40 символов."
    
    if len(api_key) > 100:
        return False, "API Key слишком длинный. Проверьте правильность ключа."
    
    # Проверка на наличие слов-маркеров (пользователь ввёл описание вместо ключа)
    lower_key = api_key.lower()
    forbidden_words = ['demo', 'api', 'secret', 'key', 'real', 'test', 'public', 'private']
    for word in forbidden_words:
        if word in lower_key:
            return False, f"Похоже, вы ввели описание, а не сам ключ. Введите только буквенно-цифровой ключ без слова '{word}'."
    
    return True, ""


def validate_api_secret(api_secret: str) -> tuple[bool, str]:
    """
    Валидация API Secret (Secret Key) от Bybit.
    
    Возвращает (is_valid, error_message).
    Secret должен быть:
    - Только буквенно-цифровым (A-Z, a-z, 0-9)
    - Длиной от 10 до 100 символов
    - Без пробелов, дефисов, спецсимволов
    - Без русских букв
    """
    if not api_secret:
        return False, "API Secret не может быть пустым."
    
    # Проверка на русские буквы
    if re.search(r'[а-яА-ЯёЁ]', api_secret):
        return False, "API Secret не должен содержать русские буквы. Введите только сам секрет."
    
    # Проверка на пробелы
    if ' ' in api_secret:
        return False, "API Secret не должен содержать пробелы. Введите только сам секрет без дополнительных слов."
    
    # Проверка на спецсимволы и знаки препинания (кроме букв и цифр ничего не должно быть)
    if not re.match(r'^[A-Za-z0-9]+$', api_secret):
        return False, "API Secret должен содержать только латинские буквы и цифры. Без дефисов, пробелов и спецсимволов."
    
    # Проверка длины
    if len(api_secret) < 10:
        return False, "API Secret слишком короткий. Обычно секрет Bybit содержит 20-60 символов."
    
    if len(api_secret) > 100:
        return False, "API Secret слишком длинный. Проверьте правильность секрета."
    
    # Проверка на наличие слов-маркеров
    lower_secret = api_secret.lower()
    forbidden_words = ['demo', 'api', 'secret', 'key', 'real', 'test', 'public', 'private', 'secrep']
    for word in forbidden_words:
        if word in lower_secret:
            return False, f"Похоже, вы ввели описание, а не сам секрет. Введите только буквенно-цифровой секрет без слова '{word}'."
    
    return True, ""


# ==================== Admin Notifications ====================

async def send_admin_notification(context: ContextTypes.DEFAULT_TYPE, message: str) -> bool:
    """
    Отправка уведомления всем администраторам.
    
    Возвращает True если сообщение отправлено успешно хотя бы одному админу.
    """
    admin_ids = settings.TELEGRAM_ADMIN_IDS
    
    if not admin_ids:
        logger.warning("Admin IDs not configured, skipping notification")
        return False
    
    success = False
    for admin_id in admin_ids:
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=message,
                parse_mode="HTML"
            )
            logger.info(f"Admin notification sent to {admin_id}")
            success = True
        except Exception as e:
            logger.error(f"Failed to send admin notification to {admin_id}: {e}")
    
    return success


# USD/RUB rate for display
USD_RUB_RATE = 96.5


def _get_user_client(user_keys: UserAPIKeys) -> BybitClient:
    """Create a new BybitClient instance with user's API keys"""
    client = BybitClient()
    return client


# ==================== Registration Handlers ====================

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start command - check registration or start registration"""
    user_id = update.effective_user.id
    username = update.effective_user.username or ""
    
    logger.info(f"/start command from user {user_id} (@{username})")
    
    # Check if user is new BEFORE ensuring user exists
    is_new = await db_manager.is_new_user(user_id)
    
    # Ensure user exists in database (for broadcasts to all users)
    try:
        await db_manager.ensure_user_exists(user_id, username)
        logger.info(f"User {user_id} ensured in database")
    except Exception as e:
        logger.error(f"Error ensuring user {user_id} exists: {e}")
    
    # Check for referral link
    args = context.args if context.args else []
    if args and args[0].startswith("ref_"):
        try:
            referrer_id = int(args[0].replace("ref_", ""))
            from .ref_system import handle_referral_start
            await handle_referral_start(user_id, referrer_id, username)
            logger.info(f"Referral link used: user {user_id} referred by {referrer_id}")
        except (ValueError, Exception) as e:
            logger.error(f"Error processing referral link: {e}")
    
    # Check if user is registered
    user_keys = await db_manager.get_user_keys(user_id)
    
    # Check if user is new and give welcome package (1 day trial)
    trial_given = False
    if is_new and not user_keys.is_registered:
        # Give 1 day trial subscription to new users
        try:
            await activate_user_subscription(user_id, "1 день")
            trial_given = True
            logger.info(f"Trial subscription (1 day) given to new user {user_id}")
        except Exception as e:
            logger.error(f"Error giving trial subscription to user {user_id}: {e}")
    
    if user_keys.is_registered and user_keys.is_ready():
        # User is registered, show main menu
        mode = "DEMO" if user_keys.demo_mode else "REAL"
        
        # Get subscription status for dynamic keyboard
        try:
            subscription = await check_subscription(user_id)
            has_subscription = subscription.get('is_active', False)
        except Exception:
            has_subscription = False
        
        welcome_text = f"""🤖 <b>MindFlow Analytics</b>

👋 Добро пожаловать, <code>{update.effective_user.username or user_id}</code>!

📊 <b>Ваш интеллектуальный помощник для трейдинга:</b>
├─ 🧠 AI-анализ рынка и рекомендации
├─ 🚀 Автоматическая торговля
├─ 📈 Свинг и скальп стратегии
└─ 💰 Demo и Real счета

📋 <b>Текущий режим:</b> <b>{mode}</b>

⚡️ Выберите действие в меню ниже."""
        if trial_given:
            welcome_text += "\n\n🎁 <b>БОНУС:</b> Вам выдана пробная подписка на 1 день! Используйте все функции бота, включая 🧠 Рекомендация ИИ"
        await update.message.reply_text(welcome_text, reply_markup=get_main_keyboard(has_subscription), parse_mode="HTML")
        
        # Send user agreement message with inline buttons
        agreement_text = """📋 <b>Пользовательское соглашение</b>

Ознакомьтесь с документацией перед использованием бота:"""
        await update.message.reply_text(agreement_text, reply_markup=get_user_agreement_keyboard(), parse_mode="HTML")
        return STATE_MAIN_MENU
    
    # User not registered, start registration
    registration_text = """
🔐 <b>Регистрация в MindFlow Analytics</b>

Для работы бота необходимы API ключи от Bybit.

📋 <b>Как получить API ключи:</b>
1. Войдите в аккаунт Bybit
2. Перейдите в API Management
3. Создайте новый API ключ
4. Скопируйте API Key и API Secret

⚠️ <b>Рекомендуется создать отдельные ключи для Demo и Real торговли.</b>

Нажмите кнопку ниже для начала регистрации.
"""
    from .keyboards import REGISTRATION_START_KEYBOARD
    await update.message.reply_text(registration_text, reply_markup=REGISTRATION_START_KEYBOARD, parse_mode="HTML")
    return STATE_REGISTRATION_START


async def registration_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start registration process"""
    text = update.message.text
    
    if text == "🔑 Зарегистрировать Demo ключи":
        context.user_data['registering_demo'] = True
        await update.message.reply_text(
            "📝 <b>Регистрация Demo API ключей</b>\n\n"
            "Введите ваш <b>Demo API Key</b> от Bybit:\n\n"
            "<i>(Формат: обычно начинается с букв...)</i>",
            parse_mode="HTML"
        )
        return STATE_REGISTRATION_DEMO_KEY
    
    elif text == "🔑 Зарегистрировать Real ключи":
        context.user_data['registering_demo'] = False
        await update.message.reply_text(
            "📝 <b>Регистрация Real API ключей</b>\n\n"
            "⚠️ <b>ВНИМАНИЕ:</b> Эти ключи будут использоваться для реальной торговли!\n\n"
            "Введите ваш <b>Real API Key</b> от Bybit:",
            parse_mode="HTML"
        )
        return STATE_REGISTRATION_REAL_KEY
    
    return STATE_REGISTRATION_START


async def registration_demo_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive demo API key"""
    api_key = update.message.text.strip()
    
    # Remove any extra whitespace
    api_key = ''.join(api_key.split())
    
    # Валидация API ключа
    is_valid, error_msg = validate_api_key(api_key)
    if not is_valid:
        await update.message.reply_text(f"❌ {error_msg}\n\nПопробуйте снова:")
        return STATE_REGISTRATION_DEMO_KEY
    
    context.user_data['demo_api_key'] = api_key
    
    logger.info(f"Registration Demo API Key received, length: {len(api_key)}")
    
    await update.message.reply_text(
        "✅ Demo API Key сохранён.\n\n"
        "Теперь введите <b>Demo API Secret</b>:",
        parse_mode="HTML"
    )
    return STATE_REGISTRATION_DEMO_SECRET


async def registration_demo_secret(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive demo API secret"""
    api_secret = update.message.text.strip()
    
    # Remove any extra whitespace
    api_secret = ''.join(api_secret.split())
    
    # Валидация API секрета
    is_valid, error_msg = validate_api_secret(api_secret)
    if not is_valid:
        await update.message.reply_text(f"❌ {error_msg}\n\nПопробуйте снова:")
        return STATE_REGISTRATION_DEMO_SECRET
    
    user_id = update.effective_user.id
    username = update.effective_user.username or ""
    
    # Проверка уникальности Demo API ключа
    demo_api_key = context.user_data.get('demo_api_key', '')
    key_exists, existing_type = await db_manager.check_api_key_exists_any(demo_api_key, exclude_user_id=user_id)
    if key_exists:
        await update.message.reply_text(
            f"❌ <b>Этот API Key уже используется другим пользователем!</b>\n\n"
            f"Ключ уже зарегистрирован как <b>{'Demo' if existing_type == 'demo' else 'Real'}</b> ключ.\n"
            f"Каждый API ключ может быть привязан только к одному аккаунту.\n\n"
            f"Введите другой Demo API Key:",
            parse_mode="HTML"
        )
        return STATE_REGISTRATION_DEMO_KEY
    
    # Save demo keys
    user_keys = UserAPIKeys(
        user_id=user_id,
        username=username,
        demo_api_key=demo_api_key,
        demo_api_secret=api_secret,
        demo_mode=True,
        is_registered=True
    )
    
    await db_manager.save_user_keys(user_keys)
    
    # Clear sensitive data from context
    context.user_data.pop('demo_api_key', None)
    
    # Check if user already has subscription, if not - give trial
    welcome_package_given = False
    try:
        subscription = await check_subscription(user_id)
        if not subscription['is_active']:
            await activate_user_subscription(user_id, "1 день")
            welcome_package_given = True
            logger.info(f"Trial subscription (1 day) given to user {user_id}")
    except Exception as e:
        logger.error(f"Error giving trial subscription to user {user_id}: {e}")
    
    # Отправка уведомления администратору о новой регистрации
    admin_message = f"""🔔 <b>Новая регистрация API ключей</b>

👤 <b>Пользователь:</b> @{username} (ID: <code>{user_id}</code>)
📋 <b>Тип счёта:</b> 🧪 DEMO
⏰ <b>Время:</b> {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"""
    await send_admin_notification(context, admin_message)
    
    # Send trial subscription message FIRST
    if welcome_package_given:
        trial_text = """🎁 <b>Вам выдана пробная подписка!</b>

✅ <b>Пакет:</b> 1 день
📊 <b>Доступны все функции:</b>
• 🧠 Рекомендация ИИ
• 🚀 Авто-трейдинг на реальном счете

⚡️ Используйте все возможности бота!"""
        await update.message.reply_text(
            trial_text,
            parse_mode="HTML"
        )
    
    # Then send welcome message
    welcome_text = """🤖 <b>MindFlow Analytics</b>

🔐 <b>Регистрация завершена!</b>
Вы можете начать использовать бота.

📊 <b>Ваш интеллектуальный помощник для трейдинга:</b>
├─ 🧠 AI-анализ рынка и рекомендации
├─ 🚀 Автоматическая торговля
├─ 📈 Свинг и скальп стратегии
└─ 💰 Demo и Real счета

💡 При желании вы можете добавить Real API ключи позже в настройках."""
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=MAIN_KEYBOARD,
        parse_mode="HTML"
    )
    
    return STATE_MAIN_MENU


async def registration_real_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive real API key"""
    api_key = update.message.text.strip()
    
    # Remove any extra whitespace
    api_key = ''.join(api_key.split())
    
    # Валидация API ключа
    is_valid, error_msg = validate_api_key(api_key)
    if not is_valid:
        await update.message.reply_text(f"❌ {error_msg}\n\nПопробуйте снова:")
        return STATE_REGISTRATION_REAL_KEY
    
    context.user_data['real_api_key'] = api_key
    
    logger.info(f"Registration Real API Key received, length: {len(api_key)}")
    
    await update.message.reply_text(
        "✅ Real API Key сохранён.\n\n"
        "Теперь введите <b>Real API Secret</b>:",
        parse_mode="HTML"
    )
    return STATE_REGISTRATION_REAL_SECRET


async def registration_real_secret(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive real API secret"""
    api_secret = update.message.text.strip()
    
    # Remove any extra whitespace
    api_secret = ''.join(api_secret.split())
    
    # Валидация API секрета
    is_valid, error_msg = validate_api_secret(api_secret)
    if not is_valid:
        await update.message.reply_text(f"❌ {error_msg}\n\nПопробуйте снова:")
        return STATE_REGISTRATION_REAL_SECRET
    
    user_id = update.effective_user.id
    username = update.effective_user.username or ""
    
    # Проверка уникальности Real API ключа
    real_api_key = context.user_data.get('real_api_key', '')
    key_exists, existing_type = await db_manager.check_api_key_exists_any(real_api_key, exclude_user_id=user_id)
    if key_exists:
        await update.message.reply_text(
            f"❌ <b>Этот API Key уже используется другим пользователем!</b>\n\n"
            f"Ключ уже зарегистрирован как <b>{'Demo' if existing_type == 'demo' else 'Real'}</b> ключ.\n"
            f"Каждый API ключ может быть привязан только к одному аккаунту.\n\n"
            f"Введите другой Real API Key:",
            parse_mode="HTML"
        )
        return STATE_REGISTRATION_REAL_KEY
    
    # Get existing keys and update
    user_keys = await db_manager.get_user_keys(user_id)
    user_keys.username = username  # Update username
    user_keys.real_api_key = real_api_key
    user_keys.real_api_secret = api_secret
    user_keys.is_registered = True
    user_keys.demo_mode = False  # Switch to REAL mode when registering REAL keys
    
    await db_manager.save_user_keys(user_keys)
    
    # Clear sensitive data
    context.user_data.pop('real_api_key', None)
    
    # Check if user already has subscription, if not - give trial
    welcome_package_given = False
    try:
        subscription = await check_subscription(user_id)
        if not subscription['is_active']:
            await activate_user_subscription(user_id, "1 день")
            welcome_package_given = True
            logger.info(f"Trial subscription (1 day) given to user {user_id}")
    except Exception as e:
        logger.error(f"Error giving trial subscription to user {user_id}: {e}")
    
    # Отправка уведомления администратору о новой регистрации
    admin_message = f"""🔔 <b>Новая регистрация API ключей</b>

👤 <b>Пользователь:</b> @{username} (ID: <code>{user_id}</code>)
📋 <b>Тип счёта:</b> 💰 REAL
⏰ <b>Время:</b> {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"""
    await send_admin_notification(context, admin_message)
    
    # Send trial subscription message FIRST
    if welcome_package_given:
        trial_text = """🎁 <b>Вам выдана пробная подписка!</b>

✅ <b>Пакет:</b> 1 день
📊 <b>Доступны все функции:</b>
• 🧠 Рекомендация ИИ
• 🚀 Авто-трейдинг на реальном счете

⚡️ Используйте все возможности бота!"""
        await update.message.reply_text(
            trial_text,
            parse_mode="HTML"
        )
    
    # Then send welcome message
    welcome_text = """🤖 <b>MindFlow Analytics</b>

🔐 <b>Регистрация завершена!</b>
Вы можете переключаться между Demo и Real режимами в настройках.

📊 <b>Ваш интеллектуальный помощник для трейдинга:</b>
├─ 🧠 AI-анализ рынка и рекомендации
├─ 🚀 Автоматическая торговля
├─ 📈 Свинг и скальп стратегии
└─ 💰 Demo и Real счета

⚡️ Теперь вы готовы к торговле!"""
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=MAIN_KEYBOARD,
        parse_mode="HTML"
    )
    
    return STATE_MAIN_MENU


# ==================== Main Menu Handlers ====================

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE, demo_mode: bool = False):
    """Handle statistics command"""
    user_id = update.effective_user.id
    user_keys = await db_manager.get_user_keys(user_id)
    
    if not user_keys.is_registered:
        await update.message.reply_text("❌ Вы не зарегистрированы. Используйте /start")
        return
    
    try:
        # Get user's API keys
        if demo_mode:
            api_key = user_keys.demo_api_key
            api_secret = user_keys.demo_api_secret
        else:
            api_key = user_keys.real_api_key
            api_secret = user_keys.real_api_secret
        
        logger.info(f"Stats command - User: {user_id}, Demo mode: {demo_mode}, Key exists: {bool(api_key)}, Secret exists: {bool(api_secret)}")
        
        if not api_key or not api_secret:
            await update.message.reply_text(
                f"❌ {'Demo' if demo_mode else 'Real'} API ключи не настроены.",
                reply_markup=MAIN_KEYBOARD
            )
            return
        
        # Create new client with user's keys
        client = BybitClient()
        success = await client.initialize_with_keys(api_key, api_secret, demo_mode=demo_mode)
        
        if not success:
            await update.message.reply_text(
                f"❌ Ошибка подключения к Bybit. Проверьте правильность {'Demo' if demo_mode else 'Real'} API ключей.",
                reply_markup=MAIN_KEYBOARD
            )
            return
        
        balance_info = await market_data.get_balance_with_client(client, "USDT")
        
        all_trades = await db_manager.get_recent_trades(100)
        
        if demo_mode:
            recent_trades = [t for t in all_trades if t.is_demo][:5]
        else:
            recent_trades = [t for t in all_trades if not t.is_demo][:5]
        
        if recent_trades:
            total_pnl = sum(t.pnl for t in recent_trades if t.pnl is not None)
            winning_trades = [t for t in recent_trades if t.pnl and t.pnl > 0]
            total_trades = len(recent_trades)
            win_rate = (len(winning_trades) / total_trades * 100) if total_trades > 0 else 0
            best_trade = max([t.pnl for t in recent_trades if t.pnl], default=0)
            worst_trade = min([t.pnl for t in recent_trades if t.pnl], default=0)
        else:
            total_pnl = 0
            total_trades = 0
            win_rate = 0
            best_trade = 0
            worst_trade = 0
        
        mode_label = "🧪 ДЕМО" if demo_mode else "💰 РЕАЛ"
        pnl_rub = total_pnl * USD_RUB_RATE
        
        stats_text = f"""
{mode_label} 📊 <b>Статистика Трейдинга</b>

💰 <b>Баланс (USDT):</b>
├─ Общий: <code>{balance_info.total_balance:.2f}</code>
├─ Доступно: <code>{balance_info.available_balance:.2f}</code>
└─ Unrealized PnL: <code>{balance_info.unrealized_pnl:.2f}</code>

📈 <b>Performance ({total_trades} сделок):</b>
├─ Win Rate: <code>{win_rate:.1f}%</code>
├─ Общая прибыль: {'🟢' if total_pnl >= 0 else '🔴'} {total_pnl:.2f} $ ({pnl_rub:+.2f} ₽)
├─ Лучшая сделка: <code>🟢 {best_trade:.2f}</code>
└─ Худшая сделка: <code>🔴 {worst_trade:.2f}</code>
"""
        
        if total_trades > 0 and recent_trades:
            trades_text = f"\n🛒 <b>Последние сделки:</b>\n"
            for i, trade in enumerate(recent_trades[:5], 1):
                emoji = "🟢" if trade.pnl and trade.pnl >= 0 else "🔴"
                trades_text += f"{i}. <code>{trade.symbol}</code> {trade.side} {emoji} <code>{trade.pnl:.2f}</code>\n"
            stats_text += trades_text
        
        await update.message.reply_text(stats_text, reply_markup=MAIN_KEYBOARD, parse_mode="HTML")
    
    except Exception as e:
        logger.error(f"Error in stats_command: {e}")
        await update.message.reply_text(bot_texts.error_stats, reply_markup=MAIN_KEYBOARD)


async def auto_trading_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle auto-trading submenu - first select trading mode (Demo/Real)"""
    user_id = update.effective_user.id
    
    try:
        user_keys = await db_manager.get_user_keys(user_id)
        
        if not user_keys.is_registered:
            await update.message.reply_text("❌ Вы не зарегистрированы. Используйте /start")
            return STATE_MAIN_MENU
        
        # Check which keys are available
        has_demo = user_keys.has_demo_keys()
        has_real = user_keys.has_real_keys()
        
        if not has_demo and not has_real:
            await update.message.reply_text(
                "❌ У вас нет настроенных API ключей. Добавьте их в настройках.",
                reply_markup=MAIN_KEYBOARD
            )
            return STATE_MAIN_MENU
        
        # IMPORTANT: Set state in BOTH context.user_data and context.chat_data
        context.user_data['current_state'] = STATE_TRADING_MODE_SELECT
        context.chat_data['conv_state'] = STATE_TRADING_MODE_SELECT
        
        # Build status text with connection info
        demo_status = "✅ Подключен" if has_demo else "❌ Не подключен"
        real_status = "✅ Подключен" if has_real else "❌ Не подключен"
        
        # Get subscription status for real mode (with error handling)
        try:
            subscription_status = await show_subscription_status(user_id)
        except Exception as e:
            logger.error(f"Error getting subscription status for user {user_id}: {e}")
            subscription_status = "📦 <b>Подписка:</b> ⚠️ Ошибка проверки"
        
        text = f"""
🚀 <b>Авто-трейдинг</b>

📋 <b>Статус счетов:</b>
• 🧪 DEMO: {demo_status}
• 💰 REAL: {real_status}

{subscription_status}

Выберите режим торговли:
"""
        
        # Create dynamic keyboard based on available keys
        keyboard = get_trading_mode_keyboard(has_demo, has_real)
        
        await update.message.reply_text(text, reply_markup=keyboard, parse_mode="HTML")
        
        logger.info(f"User {user_id} entered TRADING_MODE_SELECT state")
        return STATE_TRADING_MODE_SELECT
        
    except Exception as e:
        logger.error(f"Error in auto_trading_command for user {user_id}: {e}")
        await update.message.reply_text(
            "❌ Произошла ошибка. Попробуйте позже или обратитесь к администратору.",
            reply_markup=MAIN_KEYBOARD
        )
        return STATE_MAIN_MENU


async def trading_mode_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle trading mode selection (Demo/Real)"""
    text = update.message.text
    user_id = update.effective_user.id
    
    logger.info(f"trading_mode_selected called by user {user_id} with text: {text}")
    
    try:
        user_keys = await db_manager.get_user_keys(user_id)
        
        if text == "🔙 Назад":
            context.user_data['current_state'] = STATE_MAIN_MENU
            context.chat_data['conv_state'] = STATE_MAIN_MENU
            await back_to_menu(update, context)
            return STATE_MAIN_MENU
        
        if text == "🧪 Demo Трейдинг":
            if not user_keys.has_demo_keys():
                await update.message.reply_text(
                    "❌ Demo API ключи не настроены. Добавьте их в настройках.",
                    reply_markup=MAIN_KEYBOARD
                )
                return STATE_MAIN_MENU
            
            context.user_data['trading_demo_mode'] = True
            context.user_data['current_state'] = STATE_LEVERAGE_SELECT
            context.chat_data['conv_state'] = STATE_LEVERAGE_SELECT
            
            logger.info(f"User {user_id} selected DEMO trading mode")
            
            await update.message.reply_text(
                "🧪 <b>Выбран Demo режим</b>\n\nВыберите плечо для торговли:",
                reply_markup=LEVERAGE_KEYBOARD,
                parse_mode="HTML"
            )
            return STATE_LEVERAGE_SELECT
        
        elif text == "💰 Real Трейдинг":
            if not user_keys.has_real_keys():
                await update.message.reply_text(
                    "❌ Real API ключи не настроены. Добавьте их в настройках.",
                    reply_markup=MAIN_KEYBOARD
                )
                return STATE_MAIN_MENU
            
            # Проверка подписки для REAL режима (with error handling)
            try:
                is_valid, error = await validate_trading_mode(user_id, "real")
            except Exception as e:
                logger.error(f"Error validating trading mode for user {user_id}: {e}")
                await update.message.reply_text(
                    "❌ Ошибка проверки подписки. Попробуйте позже.",
                    reply_markup=MAIN_KEYBOARD
                )
                return STATE_MAIN_MENU
            
            if not is_valid:
                # Подписка не активна - показываем сообщение о покупке
                try:
                    message = await get_subscription_message(user_id, "real")
                except Exception as e:
                    logger.error(f"Error getting subscription message: {e}")
                    message = "❌ Подписка не активна. Приобретите подписку в разделе 📦 Пакеты."
                
                await update.message.reply_text(
                    message,
                    parse_mode="HTML",
                    reply_markup=get_packages_keyboard()
                )
                return STATE_TRADING_MODE_SELECT
            
            # Для Real режима - сначала проверяем баланс и запрашиваем депозит
            context.user_data['trading_demo_mode'] = False
            context.user_data['current_state'] = STATE_DEPOSIT_AMOUNT_INPUT
            context.chat_data['conv_state'] = STATE_DEPOSIT_AMOUNT_INPUT
            
            logger.info(f"User {user_id} selected REAL trading mode")
            
            # Получаем баланс пользователя (with error handling)
            balance_text = ""
            try:
                client = BybitClient()
                success = await client.initialize_with_keys(
                    user_keys.real_api_key,
                    user_keys.real_api_secret,
                    demo_mode=False
                )
                if success:
                    balance_info = await market_data.get_balance_with_client(client, "USDT")
                    balance_text = f"\n💰 Ваш баланс: <b>{balance_info.available_balance:.2f} USDT</b>\n"
                    
                    # Проверяем достаточно ли баланса для мин. ордера
                    if balance_info.available_balance < 5:
                        balance_text += "\n⚠️ <b>ВНИМАНИЕ:</b> Ваш баланс меньше минимальной суммы ордера (5 USDT). Торговля может быть недоступна.\n"
            except Exception as e:
                logger.error(f"Error getting balance for user {user_id}: {e}")
                balance_text = "\n⚠️ Не удалось получить баланс. Введите сумму вручную.\n"
            
            await update.message.reply_text(
                "💰 <b>Укажите сумму депозита</b>" + balance_text + "\n"
                "📋 <b>Минимальная сумма ордера на Bybit: 5 USDT</b>\n\n"
                "Введите сумму в USDT для расчета позиции.",
                reply_markup=get_deposit_amount_keyboard(),
                parse_mode="HTML"
            )
            return STATE_DEPOSIT_AMOUNT_INPUT
        
        # Handle main menu buttons - return to main menu and process the command
        if text == "📊 Статистика":
            context.user_data['current_state'] = STATE_MAIN_MENU
            context.chat_data['conv_state'] = STATE_MAIN_MENU
            await stats_command(update, context, demo_mode=user_keys.demo_mode)
            return STATE_MAIN_MENU
        elif text == "🧠 Рекомендация ИИ":
            context.user_data['current_state'] = STATE_MAIN_MENU
            context.chat_data['conv_state'] = STATE_MAIN_MENU
            await ai_recommendation(update, context)
            return STATE_MAIN_MENU
        elif text == "🛑 PANIC CLOSE":
            context.user_data['current_state'] = STATE_MAIN_MENU
            context.chat_data['conv_state'] = STATE_MAIN_MENU
            await panic_close(update, context)
            return STATE_MAIN_MENU
        elif text == "⚙️ Настройки":
            context.user_data['current_state'] = STATE_MAIN_MENU
            context.chat_data['conv_state'] = STATE_MAIN_MENU
            demo_status = "🧪 DEMO" if user_keys.demo_mode else "💰 REAL"
            demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
            real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
            
            settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> {demo_status}
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
            inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), user_keys.demo_mode)
            await update.message.reply_text(settings_text, reply_markup=MAIN_KEYBOARD, parse_mode="HTML")
            await update.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
            return STATE_MAIN_MENU
        elif text == "🔙 Назад в меню":
            context.user_data['current_state'] = STATE_MAIN_MENU
            context.chat_data['conv_state'] = STATE_MAIN_MENU
            await back_to_menu(update, context)
            return STATE_MAIN_MENU
        
        await update.message.reply_text("Выберите режим из меню.")
        return STATE_TRADING_MODE_SELECT
        
    except Exception as e:
        logger.error(f"Error in trading_mode_selected for user {user_id}: {e}")
        await update.message.reply_text(
            "❌ Произошла ошибка. Попробуйте позже.",
            reply_markup=MAIN_KEYBOARD
        )
        return STATE_MAIN_MENU


async def leverage_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle leverage selection"""
    text = update.message.text
    user_id = update.effective_user.id
    user_keys = await db_manager.get_user_keys(user_id)
    
    if text == "🔙 Назад":
        context.chat_data['conv_state'] = STATE_TRADING_MODE_SELECT
        # Show status of accounts
        has_demo = user_keys.has_demo_keys()
        has_real = user_keys.has_real_keys()
        demo_status = "✅ Подключен" if has_demo else "❌ Не подключен"
        real_status = "✅ Подключен" if has_real else "❌ Не подключен"
        await update.message.reply_text(
            f"🚀 <b>Авто-трейдинг</b>\n\n"
            f"📋 <b>Статус счетов:</b>\n"
            f"• 🧪 DEMO: {demo_status}\n"
            f"• 💰 REAL: {real_status}\n\n"
            f"Выберите режим торговли:",
            reply_markup=get_trading_mode_keyboard(has_demo, has_real),
            parse_mode="HTML"
        )
        return STATE_TRADING_MODE_SELECT
    
    # Handle main menu buttons - return to main menu and process the command
    if text == "📊 Статистика":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await stats_command(update, context, demo_mode=user_keys.demo_mode)
        return STATE_MAIN_MENU
    elif text == "🧠 Рекомендация ИИ":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await ai_recommendation(update, context)
        return STATE_MAIN_MENU
    elif text == "🛑 PANIC CLOSE":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await panic_close(update, context)
        return STATE_MAIN_MENU
    elif text == "⚙️ Настройки":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        demo_status = "🧪 DEMO" if user_keys.demo_mode else "💰 REAL"
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> {demo_status}
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), user_keys.demo_mode)
        await update.message.reply_text(settings_text, reply_markup=MAIN_KEYBOARD, parse_mode="HTML")
        await update.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
        return STATE_MAIN_MENU
    elif text == "🔙 Назад в меню":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await back_to_menu(update, context)
        return STATE_MAIN_MENU
    
    if text.endswith("x") and text[:-1].isdigit():
        leverage = int(text[:-1])
        if 1 <= leverage <= 20:
            # Проверяем баланс для Real режима
            demo_mode = context.user_data.get('trading_demo_mode', True)
            if not demo_mode:
                user_keys = await db_manager.get_user_keys(user_id)
                deposit_amount = user_keys.deposit_amount
                
                # Проверяем минимальную сумму
                if deposit_amount < 5:
                    await update.message.reply_text(
                        f"❌ <b>Недостаточно средств для торговли</b>\n\n"
                        f"Ваш депозит: <b>{deposit_amount} USDT</b>\n"
                        f"Минимальная сумма ордера на Bybit: <b>5 USDT</b>\n\n"
                        "Пополните баланс и попробуйте снова.",
                        reply_markup=get_deposit_amount_keyboard(),
                        parse_mode="HTML"
                    )
                    return STATE_DEPOSIT_AMOUNT_INPUT
            
            context.user_data['selected_leverage'] = leverage
            
            # Get selected trading mode
            mode_label = "🧪 DEMO" if demo_mode else "💰 REAL"
            
            # Для Real режима показываем депозит
            deposit_info = ""
            if not demo_mode:
                user_keys = await db_manager.get_user_keys(user_id)
                deposit_info = f"\n💵 Депозит: <b>{user_keys.deposit_amount} USDT</b>"
            
            # Переходим к выбору типа позиции
            context.chat_data['conv_state'] = STATE_POSITION_TYPE_SELECT
            await update.message.reply_text(
                f"✅ <b>Плечо {leverage}x установлено</b>\n\n"
                f"📊 <b>Режим: {mode_label}</b>{deposit_info}\n\n"
                "Выберите тип позиции:",
                reply_markup=POSITION_TYPE_KEYBOARD,
                parse_mode="HTML"
            )
            return STATE_POSITION_TYPE_SELECT
    
    await update.message.reply_text("Выберите плечо из меню (1x, 2x, 5x, 10x, 20x)")
    return STATE_LEVERAGE_SELECT


async def position_type_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle position type selection (Swing/Scalp)"""
    text = update.message.text
    user_id = update.effective_user.id
    user_keys = await db_manager.get_user_keys(user_id)
    
    if text == "🔙 Назад":
        context.chat_data['conv_state'] = STATE_LEVERAGE_SELECT
        demo_mode = context.user_data.get('trading_demo_mode', True)
        mode_label = "🧪 DEMO" if demo_mode else "💰 REAL"
        await update.message.reply_text(
            f"{mode_label} <b>Выбран режим</b>\n\nВыберите плечо для торговли:",
            reply_markup=LEVERAGE_KEYBOARD,
            parse_mode="HTML"
        )
        return STATE_LEVERAGE_SELECT
    
    # Handle main menu buttons - return to main menu and process the command
    if text == "📊 Статистика":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await stats_command(update, context, demo_mode=user_keys.demo_mode)
        return STATE_MAIN_MENU
    elif text == "🧠 Рекомендация ИИ":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await ai_recommendation(update, context)
        return STATE_MAIN_MENU
    elif text == "🛑 PANIC CLOSE":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await panic_close(update, context)
        return STATE_MAIN_MENU
    elif text == "⚙️ Настройки":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        demo_status = "🧪 DEMO" if user_keys.demo_mode else "💰 REAL"
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> {demo_status}
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), user_keys.demo_mode)
        await update.message.reply_text(settings_text, reply_markup=MAIN_KEYBOARD, parse_mode="HTML")
        await update.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
        return STATE_MAIN_MENU
    elif text == "🔙 Назад в меню":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await back_to_menu(update, context)
        return STATE_MAIN_MENU
    
    # Handle position type selection
    if "Свинг" in text or "Swing" in text:
        position_type = "Свинг"
        position_emoji = "📈"
    elif "Скальп" in text or "Scalp" in text:
        position_type = "Скальп"
        position_emoji = "⚡"
    else:
        await update.message.reply_text("Выберите тип позиции из меню.")
        return STATE_POSITION_TYPE_SELECT
    
    # Save selected position type
    context.user_data['selected_position_type'] = position_type
    
    # Get selected leverage
    leverage = context.user_data.get('selected_leverage', 5)
    
    # Get selected trading mode
    demo_mode = context.user_data.get('trading_demo_mode', True)
    mode_label = "🧪 DEMO" if demo_mode else "💰 REAL"
    
    # Для Real режима показываем депозит
    deposit_info = ""
    if not demo_mode:
        user_keys = await db_manager.get_user_keys(user_id)
        deposit_info = f"\n💵 Депозит: <b>{user_keys.deposit_amount} USDT</b>"
    
    confirm_text = f"""✅ <b>Плечо {leverage}x установлено</b>
{position_emoji} <b>Тип позиции: {position_type}</b>

📊 <b>Режим: {mode_label}</b>{deposit_info}
⏱️ Быстрый вход при сигнале ИИ

Нажмите «🟢 ВКЛЮЧИТЬ АВТО-ТРЕЙДИНГ» для запуска."""
    
    context.chat_data['conv_state'] = STATE_CONFIRM_TRADING
    await update.message.reply_text(confirm_text, reply_markup=CONFIRM_TRADING_KEYBOARD, parse_mode="HTML")
    return STATE_CONFIRM_TRADING


async def confirm_trading(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle trading confirmation"""
    text = update.message.text
    user_id = update.effective_user.id
    user_keys = await db_manager.get_user_keys(user_id)
    
    if text == "🔙 Назад":
        context.chat_data['conv_state'] = STATE_LEVERAGE_SELECT
        demo_mode = context.user_data.get('trading_demo_mode', True)
        mode_label = "🧪 DEMO" if demo_mode else "💰 REAL"
        await update.message.reply_text(
            f"{mode_label} <b>Выбран режим</b>\n\nВыберите плечо для торговли:",
            reply_markup=LEVERAGE_KEYBOARD,
            parse_mode="HTML"
        )
        return STATE_LEVERAGE_SELECT
    
    # Handle main menu buttons - return to main menu and process the command
    if text == "📊 Статистика":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await stats_command(update, context, demo_mode=user_keys.demo_mode)
        return STATE_MAIN_MENU
    elif text == "🧠 Рекомендация ИИ":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await ai_recommendation(update, context)
        return STATE_MAIN_MENU
    elif text == "🛑 PANIC CLOSE":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await panic_close(update, context)
        return STATE_MAIN_MENU
    elif text == "⚙️ Настройки":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        demo_status = "🧪 DEMO" if user_keys.demo_mode else "💰 REAL"
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> {demo_status}
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), user_keys.demo_mode)
        await update.message.reply_text(settings_text, reply_markup=MAIN_KEYBOARD, parse_mode="HTML")
        await update.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
        return STATE_MAIN_MENU
    elif text == "🔙 Назад в меню":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await back_to_menu(update, context)
        return STATE_MAIN_MENU
    
    if "ВКЛЮЧИТЬ" in text:
        leverage = context.user_data.get('selected_leverage', 5)
        
        # Get selected trading mode from context
        demo_mode = context.user_data.get('trading_demo_mode', True)
        
        # Для Real режима проверяем депозит перед запуском
        if not demo_mode:
            user_keys = await db_manager.get_user_keys(user_id)
            deposit_amount = user_keys.deposit_amount
            if deposit_amount < 5:
                await update.message.reply_text(
                    f"❌ <b>Недостаточно средств для торговли</b>\n\n"
                    f"Ваш депозит: <b>{deposit_amount} USDT</b>\n"
                    f"Минимальная сумма ордера на Bybit: <b>5 USDT</b>\n\n"
                    "Пополните баланс и попробуйте снова.",
                    reply_markup=get_deposit_amount_keyboard(),
                    parse_mode="HTML"
                )
                return STATE_DEPOSIT_AMOUNT_INPUT
        
        # Get user info for notifications
        user_id = update.effective_user.id
        username = update.effective_user.username or f"user_{user_id}"
        
        # Get user's API keys based on selected mode
        if demo_mode:
            api_key = user_keys.demo_api_key
            api_secret = user_keys.demo_api_secret
        else:
            api_key = user_keys.real_api_key
            api_secret = user_keys.real_api_secret
        
        if not api_key or not api_secret:
            mode_name = "Demo" if demo_mode else "Real"
            await update.message.reply_text(
                f"❌ {mode_name} API ключи не настроены.",
                reply_markup=MAIN_KEYBOARD
            )
            return STATE_MAIN_MENU
        
        # Create new client with user's keys
        client = BybitClient()
        await client.initialize_with_keys(api_key, api_secret, demo_mode=demo_mode)
        
        # Get balance
        balance_info = await market_data.get_balance_with_client(client, "USDT")
        
        # Check margin
        required_margin = (trading_config.min_order_usdt / leverage) * trading_config.margin_buffer
        
        if balance_info.available_balance < required_margin:
            error_text = f"""❌ <b>Недостаточно средств.</b>

Для работы с плечом {leverage}x нужно минимум {required_margin:.2f} USDT.
Ваш баланс: {balance_info.available_balance:.2f} USDT"""
            await update.message.reply_text(error_text, reply_markup=CONFIRM_TRADING_KEYBOARD, parse_mode="HTML")
            return STATE_CONFIRM_TRADING
        
        # Set leverage
        market_scanner.set_leverage(leverage)
        
        # Set position type from user's selection
        position_type = context.user_data.get('selected_position_type', 'Скальп')
        market_scanner.set_position_type(position_type)
        
        # Set user's API keys for background tasks (with user info for notifications)
        # Get deposit amount for real trading
        deposit_amount = 0.0
        if not demo_mode:
            user_keys = await db_manager.get_user_keys(user_id)
            deposit_amount = user_keys.deposit_amount
        
        market_scanner.set_user_keys(api_key, api_secret, demo_mode=demo_mode, user_id=user_id, user_name=username, deposit_amount=deposit_amount)
        
        # Enable trading
        await market_scanner.toggle_trading(True)
        context.chat_data['conv_state'] = STATE_AUTO_TRADING_ACTIVE
        
        # Start scheduler
        task_scheduler.start()
        
        # Send starting message
        await update.message.reply_text("⏳ <b>Запускаю анализ рынка...</b>", parse_mode="HTML")
        
        # Run scan
        scan_result = await market_scanner.run_scan()
        
        # Report results
        symbols_count = scan_result.get("symbols_analyzed", 0)
        signals_count = scan_result.get("signals_generated", 0)
        trades_count = scan_result.get("trades_executed", 0)
        
        mode_label = "🧪 DEMO" if demo_mode else "💰 REAL"
        
        if trades_count > 0:
            trades = scan_result.get("trades", [])
            trades_list = ""
            for t in trades:
                trades_list += f"• {t['symbol']} {t['side'].upper()} @ {t.get('entry_price', 0):.4f}\n"
            
            success_text = f"""✅ <b>Авто-трейдинг ВКЛЮЧЕН!</b>

📊 <b>Режим: {mode_label}</b>
📈 Проанализировано: <code>{symbols_count}</code> пар
💰 <b>ОТКРЫТО СДЕЛОК: <code>{trades_count}</code></b>

{trades_list}
Плечо: {leverage}x | Баланс: {balance_info.available_balance:.2f} USDT"""
        else:
            success_text = f"""✅ <b>Авто-трейдинг ВКЛЮЧЕН!</b>

📊 <b>Режим: {mode_label}</b>
📈 Проанализировано: <code>{symbols_count}</code> пар
🎯 Сигналов: <code>{signals_count}</code>

Плечо: {leverage}x | Баланс: {balance_info.available_balance:.2f} USDT

Сканер работает раз в {trading_config.scan_interval_minutes:.0f} минут."""
        
        await update.message.reply_text(success_text, reply_markup=TRADING_TOGGLE_KEYBOARD, parse_mode="HTML")
        return STATE_AUTO_TRADING_ACTIVE
    
    await update.message.reply_text("Выберите действие из меню.")
    return STATE_CONFIRM_TRADING


async def handle_trading_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle toggle in auto-trading mode"""
    text = update.message.text
    
    if "ВЫКЛ" in text:
        await market_scanner.toggle_trading(False)
        market_scanner.clear_user_keys()  # Clear user keys when trading is disabled
        task_scheduler.stop()
        
        await update.message.reply_text(
            "🔴 <b>Авто-трейдинг ВЫКЛЮЧЕН</b>\n\nСканер остановлен.",
            reply_markup=MAIN_KEYBOARD,
            parse_mode="HTML"
        )
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        return STATE_MAIN_MENU
    
    elif text == "🔙 Назад в меню":
        await back_to_menu(update, context)
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        return STATE_MAIN_MENU
    
    return STATE_AUTO_TRADING_ACTIVE


async def panic_close(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Panic close all positions"""
    user_id = update.effective_user.id
    user_keys = await db_manager.get_user_keys(user_id)
    
    if not user_keys.is_registered:
        await update.message.reply_text("❌ Вы не зарегистрированы. Используйте /start")
        return
    
    # Get user's API keys
    if user_keys.demo_mode:
        api_key = user_keys.demo_api_key
        api_secret = user_keys.demo_api_secret
    else:
        api_key = user_keys.real_api_key
        api_secret = user_keys.real_api_secret
    
    if not api_key or not api_secret:
        await update.message.reply_text(
            "❌ API ключи не настроены для текущего режима.",
            reply_markup=MAIN_KEYBOARD
        )
        return
    
    await update.message.reply_text("🛑 <b>Закрываю все позиции...</b>", reply_markup=BACK_KEYBOARD)
    
    try:
        # Create new client with user's keys
        client = BybitClient()
        await client.initialize_with_keys(api_key, api_secret, demo_mode=user_keys.demo_mode)
        
        closed_trades = await order_executor.panic_close_all_with_client(client)
        
        if closed_trades:
            total_pnl = sum(t.pnl for t in closed_trades)
            text = f"""✅ <b>Все позиции закрыты!</b>

Закрыто позиций: <code>{len(closed_trades)}</code>
Общий PnL: {'🟢' if total_pnl >= 0 else '🔴'} <code>{total_pnl:.2f}</code> USDT
"""
        else:
            text = "ℹ️ Открытых позиций не найдено."
        
        await update.message.reply_text(text, reply_markup=BACK_KEYBOARD, parse_mode="HTML")
    
    except Exception as e:
        logger.error(f"Error in panic close: {e}")
        await update.message.reply_text("⚠️ Ошибка при закрытии позиций.", reply_markup=BACK_KEYBOARD)


async def demo_trading_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle demo trading mode"""
    user_id = update.effective_user.id
    user_keys = await db_manager.get_user_keys(user_id)
    
    if not user_keys.is_registered:
        await update.message.reply_text("❌ Вы не зарегистрированы. Используйте /start")
        return
    
    status = "ВКЛЮЧЕН 🟢" if user_keys.demo_mode else "ВЫКЛЮЧЕН 🔴"
    
    demo_status = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не настроены"
    real_status = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не настроены"
    
    text = f"""🧪 <b>Настройки режима</b>

Текущий режим: <b>{status}</b>

📋 <b>API ключи:</b>
• Demo: {demo_status}
• Real: {real_status}

Выберите действие:"""
    await update.message.reply_text(text, reply_markup=DEMO_KEYBOARD, parse_mode="HTML")


async def handle_demo_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle demo mode toggle"""
    text = update.message.text
    user_id = update.effective_user.id
    user_keys = await db_manager.get_user_keys(user_id)
    
    if text == "🔙 Назад в меню":
        await back_to_menu(update, context)
        return
    
    if "ВКЛ ДЕМО" in text:
        if not user_keys.has_demo_keys():
            await update.message.reply_text(
                "❌ Demo API ключи не настроены. Используйте /start для регистрации.",
                reply_markup=MAIN_KEYBOARD
            )
            return
        
        await db_manager.set_user_demo_mode(user_id, True)
        await update.message.reply_text(
            """✅ <b>Demo режим ВКЛЮЧЕН!</b>

Все ордера отправляются на Demo Account.""",
            reply_markup=MAIN_KEYBOARD,
            parse_mode="HTML"
        )
    
    elif "ВЫКЛ ДЕМО" in text:
        if not user_keys.has_real_keys():
            await update.message.reply_text(
                "❌ Real API ключи не настроены. Используйте /start для регистрации.",
                reply_markup=MAIN_KEYBOARD
            )
            return
        
        await db_manager.set_user_demo_mode(user_id, False)
        await update.message.reply_text(
            """🔴 <b>Demo режим ВЫКЛЮЧЕН</b>

Все ордера отправляются на реальный счет.

⚠️ Внимание: торговля несет риски!""",
            reply_markup=MAIN_KEYBOARD,
            parse_mode="HTML"
        )


async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Return to main menu"""
    user_id = update.effective_user.id
    
    # Get subscription status for dynamic keyboard
    try:
        subscription = await check_subscription(user_id)
        has_subscription = subscription.get('is_active', False)
    except Exception:
        has_subscription = False
    
    await update.message.reply_text(bot_texts.back_to_menu, reply_markup=get_main_keyboard(has_subscription))


async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle text messages and button presses"""
    # Check if we're in a special state - check both user_data and chat_data for compatibility
    current_state = context.user_data.get('current_state') or context.chat_data.get('conv_state')
    
    # Broadcast constructor states
    if current_state == STATE_BROADCAST_WAITING_POST:
        from .broadcast import broadcast_receive_post
        return await broadcast_receive_post(update, context)
    elif current_state == STATE_BROADCAST_EDITING_TEXT:
        from .broadcast import broadcast_edit_text_receive
        return await broadcast_edit_text_receive(update, context)
    elif current_state == STATE_BROADCAST_EDITING_MEDIA:
        from .broadcast import broadcast_edit_media_receive
        return await broadcast_edit_media_receive(update, context)
    elif current_state == STATE_BROADCAST_ADDING_BUTTON_TEXT:
        from .broadcast import broadcast_add_button_text_receive
        return await broadcast_add_button_text_receive(update, context)
    elif current_state == STATE_BROADCAST_ADDING_BUTTON_URL:
        from .broadcast import broadcast_add_button_url_receive
        return await broadcast_add_button_url_receive(update, context)
    
    if current_state == STATE_SETTINGS_ADD_DEMO_KEY:
        return await settings_add_demo_key(update, context)
    elif current_state == STATE_SETTINGS_ADD_DEMO_SECRET:
        return await settings_add_demo_secret(update, context)
    elif current_state == STATE_SETTINGS_ADD_REAL_KEY:
        return await settings_add_real_key(update, context)
    elif current_state == STATE_SETTINGS_ADD_REAL_SECRET:
        return await settings_add_real_secret(update, context)
    elif current_state == STATE_DEPOSIT_AMOUNT_INPUT:
        return await handle_deposit_amount_input(update, context)
    elif current_state == STATE_ADMIN_BROADCAST:
        return await admin_broadcast_message(update, context)
    elif current_state == STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME:
        return await handle_admin_give_subscription_username(update, context)
    elif current_state == STATE_ADMIN_GIVE_BALANCE_USERNAME:
        from .balance_user import handle_admin_give_balance_username
        return await handle_admin_give_balance_username(update, context)
    elif current_state == STATE_ADMIN_GIVE_BALANCE_AMOUNT:
        from .balance_user import handle_admin_balance_amount_input
        return await handle_admin_balance_amount_input(update, context)
    elif current_state == STATE_WAITING_WITHDRAW_ADDRESS:
        from .ref_system import handle_withdraw_address_input
        return await handle_withdraw_address_input(update, context)
    elif current_state == STATE_CONFIRM_WITHDRAW:
        # Check for text input in confirm state - handle as callback answer
        from .ref_system import referral_callback_handler, get_withdraw_confirm_keyboard
        # If user sends text instead of pressing button, ask them to use buttons
        await update.message.reply_text(
            "Пожалуйста, используйте кнопки для подтверждения или отмены.",
            reply_markup=get_withdraw_confirm_keyboard(),
            parse_mode="HTML"
        )
        return STATE_CONFIRM_WITHDRAW
    elif current_state == STATE_ADMIN_GENERATE_PROFIT_USERNAME:
        return await handle_admin_generate_profit_username(update, context)
    elif current_state == STATE_ADMIN_GENERATE_PROFIT_AMOUNT:
        return await handle_admin_generate_profit_amount(update, context)
    elif current_state == STATE_ADMIN_EDIT_TOPS_SELECT_USER:
        return await handle_admin_edit_tops_username(update, context)
    elif current_state == STATE_ADMIN_EDIT_TOPS_PNL_AMOUNT:
        return await handle_admin_edit_tops_pnl_amount(update, context)
    
    # Check if in admin broadcast mode (legacy support)
    if context.user_data.get('admin_broadcast_mode'):
        from .broadcast import broadcast_receive_post
        return await broadcast_receive_post(update, context)
    
    # Check if in admin give balance mode
    if context.user_data.get('admin_give_balance_mode'):
        from .balance_user import handle_admin_give_balance_username
        return await handle_admin_give_balance_username(update, context)
    
    text = update.message.text
    user_id = update.effective_user.id
    user_keys = await db_manager.get_user_keys(user_id)
    
    if text == "📊 Статистика":
        # Use current user's demo_mode setting
        await stats_command(update, context, demo_mode=user_keys.demo_mode)
    elif text == "🚀 Авто-трейдинг":
        # This triggers the conversation handler, but we need to handle it here too
        # for when the user is in STATE_MAIN_MENU
        return await auto_trading_command(update, context)
    elif text == "🧠 Рекомендация ИИ":
        await ai_recommendation(update, context)
    elif text == "🛑 PANIC CLOSE":
        await panic_close(update, context)
    elif text == "🏆 Топ трейдеров":
        from .top_traders import top_traders_command
        await top_traders_command(update, context)
    elif text == "📡 Сигналы от команды":
        # Get subscription status
        try:
            subscription = await check_subscription(user_id)
            has_subscription = subscription.get('is_active', False)
        except Exception:
            has_subscription = False
            
        await update.message.reply_text(
            "📡 <b>Сигналы от команды</b>\n\n"
            "Здесь будут публиковаться сигналы от команды MindFlow.\n\n"
            "Скоро...",
            reply_markup=get_main_keyboard(has_subscription),
            parse_mode="HTML"
        )
    elif text == "⚙️ Настройки":
        demo_status = "🧪 DEMO" if user_keys.demo_mode else "💰 REAL"
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        
        # Get subscription status
        try:
            subscription = await check_subscription(user_id)
            has_subscription = subscription.get('is_active', False)
        except Exception:
            has_subscription = False
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> {demo_status}
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), user_keys.demo_mode)
        await update.message.reply_text(settings_text, reply_markup=get_main_keyboard(has_subscription), parse_mode="HTML")
        # Send inline buttons
        await update.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
    elif text == "🔙 Назад в меню":
        await back_to_menu(update, context)
    else:
        # Get subscription status
        try:
            subscription = await check_subscription(user_id)
            has_subscription = subscription.get('is_active', False)
        except Exception:
            has_subscription = False
        await update.message.reply_text(bot_texts.unknown_command, reply_markup=get_main_keyboard(has_subscription))


async def ai_recommendation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Get AI market recommendation - show coin selection keyboard"""
    user_id = update.effective_user.id
    
    # Check subscription for AI recommendation
    try:
        subscription = await check_subscription(user_id)
        if not subscription['is_active']:
            # No active subscription - show message to buy
            from .packages import get_packages_keyboard
            await update.message.reply_text(
                "🧠 <b>Рекомендация ИИ</b>\n\n"
                "❌ <b>Функция доступна только при активной подписке!</b>\n\n"
                "Приобретите подписку для доступа к ИИ-рекомендациям:",
                reply_markup=get_packages_keyboard(),
                parse_mode="HTML"
            )
            return
    except Exception as e:
        logger.error(f"Error checking subscription for AI recommendation: {e}")
        # Allow access if error (don't block user)
    
    # Show keyboard with top 15 coins for selection
    await update.message.reply_text(
        "🧠 <b>Рекомендация ИИ</b>\n\n"
        "Выберите монету для анализа:\n",
        reply_markup=get_ai_coins_keyboard(),
        parse_mode="HTML"
    )


async def ai_coin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle AI coin selection callback"""
    query = update.callback_query
    await query.answer()
    
    data = query.data
    user_id = update.effective_user.id
    
    # Handle back button
    if data == "ai_back":
        user_id = update.effective_user.id
        
        # Get subscription status for dynamic keyboard
        try:
            subscription = await check_subscription(user_id)
            has_subscription = subscription.get('is_active', False)
        except Exception:
            has_subscription = False
            
        await query.message.edit_text(
            "🧠 <b>Рекомендация ИИ</b>\n\n"
            "Выберите монету для анализа:\n",
            reply_markup=get_ai_coins_keyboard(),
            parse_mode="HTML"
        )
        return
    
    # Handle coin analysis
    if data.startswith("ai_analyze_"):
        symbol = data.replace("ai_analyze_", "")
        
        await query.message.edit_text(
            f"🔍 <b>Анализирую {symbol}...</b>",
            parse_mode="HTML"
        )
        
        try:
            # Analyze the selected coin
            from ..ai import analyze_single_coin_signal
            signal = await analyze_single_coin_signal(symbol)
            
            if signal:
                emoji = "🟢" if signal.side == "long" else "🔴"
                side_text = "LONG 🐂" if signal.side == "long" else "SHORT 🐻"
                
                # Escape HTML entities in reasoning to prevent parsing errors
                reasoning = signal.reasoning[:200] if signal.reasoning else "Нет описания"
                reasoning = reasoning.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                
                result_text = f"""🧠 <b>Анализ {signal.symbol}</b>

💎 <b>{side_text}</b> {emoji}

📊 <b>Вход:</b> <code>{signal.entry:.6f}</code>
🎯 <b>Take Profit:</b> <code>{signal.tp:.6f}</code>
🛡️ <b>Stop Loss:</b> <code>{signal.sl:.6f}</code>

📈 <b>Плечо:</b> {signal.leverage}x
💡 <b>Уверенность:</b> {signal.confidence_score}%

💬 {reasoning}..."""
            else:
                result_text = f"""🧠 <b>Анализ {symbol}</b>

⚠️ <b>Нет сигнала</b>

По монете {symbol} сейчас нет четкого сигнала.
Рынок в неопределенности."""
            
            # Show result with keyboard
            await query.message.edit_text(
                result_text,
                reply_markup=get_ai_coins_keyboard(),
                parse_mode="HTML"
            )
            
        except Exception as e:
            logger.error(f"Error analyzing {symbol}: {e}")
            # Escape error message to prevent HTML parsing issues
            error_msg = str(e)[:100].replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            await query.message.edit_text(
                f"⚠️ <b>Ошибка анализа</b>\n\nНе удалось проанализировать {symbol}.\nОшибка: {error_msg}",
                reply_markup=get_ai_coins_keyboard(),
                parse_mode="HTML"
            )
        
        return
    
    return


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    """Handle telegram errors"""
    logger.error(f"Telegram error: {context.error}")


async def withdrawals_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /withdrawals command - show withdrawal requests for admins"""
    from .ref_system import admin_withdrawals_command
    return await admin_withdrawals_command(update, context)


# ==================== Callback Query Handlers ====================

async def settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle settings inline button callbacks"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data
    
    # Handle open packages button from subscription error message
    if data == "open_packages":
        from .packages import packages_command
        await packages_command(update, context)
        return STATE_MAIN_MENU
    
    if data == "switch_to_real":
        user_keys = await db_manager.get_user_keys(user_id)
        if not user_keys.has_real_keys():
            await query.answer("❌ Real API ключи не настроены!", show_alert=True)
            return STATE_MAIN_MENU
        
        # Проверка подписки для REAL режима
        is_valid, error = await validate_trading_mode(user_id, "real")
        if not is_valid:
            # Подписка не активна - показываем сообщение о покупке
            message = await get_subscription_message(user_id, "real")
            await query.message.edit_text(message, parse_mode="HTML", reply_markup=get_packages_keyboard())
            return STATE_MAIN_MENU
        
        await db_manager.set_user_demo_mode(user_id, False)
        await query.answer("✅ Переключено на REAL режим!", show_alert=True)
        
        # Update message
        user_keys = await db_manager.get_user_keys(user_id)
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> 💰 REAL
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), False)
        await query.message.edit_text(settings_text, parse_mode="HTML")
        await query.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
        return STATE_MAIN_MENU
    
    elif data == "switch_to_demo":
        user_keys = await db_manager.get_user_keys(user_id)
        if not user_keys.has_demo_keys():
            await query.answer("❌ Demo API ключи не настроены!", show_alert=True)
            return STATE_MAIN_MENU
        
        await db_manager.set_user_demo_mode(user_id, True)
        await query.answer("✅ Переключено на DEMO режим!", show_alert=True)
        
        # Update message
        user_keys = await db_manager.get_user_keys(user_id)
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> 🧪 DEMO
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), True)
        await query.message.edit_text(settings_text, parse_mode="HTML")
        await query.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
        return STATE_MAIN_MENU
    
    elif data == "add_demo_api":
        context.user_data['adding_demo_from_settings'] = True
        context.user_data['current_state'] = STATE_SETTINGS_ADD_DEMO_KEY
        await query.message.edit_text(
            "📝 <b>Добавление Demo API ключей</b>\n\n"
            "Введите ваш <b>Demo API Key</b> от Bybit:\n\n"
            "<i>(Формат: обычно начинается с букв...)</i>",
            parse_mode="HTML",
            reply_markup=get_back_inline_keyboard()
        )
        return STATE_SETTINGS_ADD_DEMO_KEY
    
    elif data == "add_real_api":
        context.user_data['adding_real_from_settings'] = True
        context.user_data['current_state'] = STATE_SETTINGS_ADD_REAL_KEY
        await query.message.edit_text(
            "📝 <b>Добавление Real API ключей</b>\n\n"
            "⚠️ <b>ВНИМАНИЕ:</b> Эти ключи будут использоваться для реальной торговли!\n\n"
            "Введите ваш <b>Real API Key</b> от Bybit:",
            parse_mode="HTML",
            reply_markup=get_back_inline_keyboard()
        )
        return STATE_SETTINGS_ADD_REAL_KEY
    
    elif data == "delete_demo_api":
        user_keys = await db_manager.get_user_keys(user_id)
        if not user_keys.has_demo_keys():
            await query.answer("❌ Demo API ключи не настроены!", show_alert=True)
            return STATE_MAIN_MENU
        
        # Delete demo keys
        await db_manager.delete_demo_api_keys(user_id)
        await query.answer("✅ Demo API ключи удалены!", show_alert=True)
        
        # Update message
        user_keys = await db_manager.get_user_keys(user_id)
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        demo_status = "🧪 DEMO" if user_keys.demo_mode else "💰 REAL"
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> {demo_status}
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), user_keys.demo_mode)
        await query.message.edit_text(settings_text, parse_mode="HTML")
        await query.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
        return STATE_MAIN_MENU
    
    elif data == "delete_real_api":
        user_keys = await db_manager.get_user_keys(user_id)
        if not user_keys.has_real_keys():
            await query.answer("❌ Real API ключи не настроены!", show_alert=True)
            return STATE_MAIN_MENU
        
        # Delete real keys
        await db_manager.delete_real_api_keys(user_id)
        await query.answer("✅ Real API ключи удалены!", show_alert=True)
        
        # Update message
        user_keys = await db_manager.get_user_keys(user_id)
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        demo_status = "🧪 DEMO" if user_keys.demo_mode else "💰 REAL"
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> {demo_status}
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), user_keys.demo_mode)
        await query.message.edit_text(settings_text, parse_mode="HTML")
        await query.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
        return STATE_MAIN_MENU
    
    elif data == "settings_back":
        user_keys = await db_manager.get_user_keys(user_id)
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        demo_status = "🧪 DEMO" if user_keys.demo_mode else "💰 REAL"
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> {demo_status}
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), user_keys.demo_mode)
        await query.message.edit_text(settings_text, parse_mode="HTML")
        await query.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
        context.user_data['current_state'] = STATE_MAIN_MENU
        return STATE_MAIN_MENU
    
    # Handle leaderboard visibility settings
    elif data == "leaderboard_show":
        # Show user in leaderboard
        await db_manager.set_hide_from_leaderboard(user_id, False)
        await query.answer("✅ Теперь вы видны в рейтинге!", show_alert=True)
        
        # Update keyboard
        hide_status = await db_manager.get_user_leaderboard_settings(user_id)
        await query.message.edit_reply_markup(reply_markup=get_leaderboard_settings_keyboard(hide_status))
        return STATE_MAIN_MENU
    
    elif data == "leaderboard_hide":
        # Hide user from leaderboard
        await db_manager.set_hide_from_leaderboard(user_id, True)
        await query.answer("✅ Вы скрыты из рейтинга!", show_alert=True)
        
        # Update keyboard
        hide_status = await db_manager.get_user_leaderboard_settings(user_id)
        await query.message.edit_reply_markup(reply_markup=get_leaderboard_settings_keyboard(hide_status))
        return STATE_MAIN_MENU
    
    return STATE_MAIN_MENU


async def settings_add_demo_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive demo API key from settings"""
    api_key = update.message.text.strip()
    
    # Remove any extra whitespace
    api_key = ''.join(api_key.split())
    
    # Валидация API ключа
    is_valid, error_msg = validate_api_key(api_key)
    if not is_valid:
        await update.message.reply_text(
            f"❌ {error_msg}\n\nПопробуйте снова:",
            reply_markup=get_back_inline_keyboard()
        )
        return STATE_SETTINGS_ADD_DEMO_KEY
    
    context.user_data['settings_demo_api_key'] = api_key
    context.user_data['current_state'] = STATE_SETTINGS_ADD_DEMO_SECRET
    
    logger.info(f"Demo API Key received, length: {len(api_key)}")
    
    await update.message.reply_text(
        "✅ Demo API Key сохранён.\n\n"
        "Теперь введите <b>Demo API Secret</b>:",
        parse_mode="HTML",
        reply_markup=get_back_inline_keyboard()
    )
    return STATE_SETTINGS_ADD_DEMO_SECRET


async def settings_add_demo_secret(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive demo API secret from settings"""
    api_secret = update.message.text.strip()
    
    # Remove any extra whitespace
    api_secret = ''.join(api_secret.split())
    
    # Валидация API секрета
    is_valid, error_msg = validate_api_secret(api_secret)
    if not is_valid:
        await update.message.reply_text(
            f"❌ {error_msg}\n\nПопробуйте снова:",
            reply_markup=get_back_inline_keyboard()
        )
        return STATE_SETTINGS_ADD_DEMO_SECRET
    
    user_id = update.effective_user.id
    username = update.effective_user.username or ""
    
    # Проверка уникальности Demo API ключа
    demo_api_key = context.user_data.get('settings_demo_api_key', '')
    key_exists, existing_type = await db_manager.check_api_key_exists_any(demo_api_key, exclude_user_id=user_id)
    if key_exists:
        await update.message.reply_text(
            f"❌ <b>Этот API Key уже используется другим пользователем!</b>\n\n"
            f"Ключ уже зарегистрирован как <b>{'Demo' if existing_type == 'demo' else 'Real'}</b> ключ.\n"
            f"Каждый API ключ может быть привязан только к одному аккаунту.\n\n"
            f"Введите другой Demo API Key:",
            parse_mode="HTML",
            reply_markup=get_back_inline_keyboard()
        )
        context.user_data['current_state'] = STATE_SETTINGS_ADD_DEMO_KEY
        return STATE_SETTINGS_ADD_DEMO_KEY
    
    # Get existing keys and update
    user_keys = await db_manager.get_user_keys(user_id)
    user_keys.username = username  # Update username
    user_keys.demo_api_key = demo_api_key
    user_keys.demo_api_secret = api_secret
    user_keys.is_registered = True
    user_keys.demo_mode = True  # Switch to DEMO mode when adding DEMO keys
    
    logger.info(f"Saving Demo API keys for user {user_id}, key length: {len(user_keys.demo_api_key)}")
    
    await db_manager.save_user_keys(user_keys)
    
    # Clear sensitive data
    context.user_data.pop('settings_demo_api_key', None)
    context.user_data.pop('adding_demo_from_settings', None)
    context.user_data['current_state'] = STATE_MAIN_MENU
    
    # Check if user already has subscription, if not - give trial
    welcome_package_given = False
    try:
        subscription = await check_subscription(user_id)
        if not subscription['is_active']:
            await activate_user_subscription(user_id, "1 день")
            welcome_package_given = True
            logger.info(f"Trial subscription (1 day) given to user {user_id}")
    except Exception as e:
        logger.error(f"Error giving trial subscription to user {user_id}: {e}")
    
    # Send trial subscription message FIRST
    if welcome_package_given:
        trial_text = """🎁 <b>Вам выдана пробная подписка!</b>

✅ <b>Пакет:</b> 1 день
📊 <b>Доступны все функции:</b>
• 🧠 Рекомендация ИИ
• 🚀 Авто-трейдинг на реальном счете

⚡️ Используйте все возможности бота!"""
        await update.message.reply_text(
            trial_text,
            parse_mode="HTML"
        )
    
    # Then send welcome message
    welcome_text = """🤖 <b>MindFlow Analytics</b>

✅ <b>Demo API ключи успешно добавлены!</b>

📊 <b>Ваш интеллектуальный помощник для трейдинга:</b>
├─ 🧠 AI-анализ рынка и рекомендации
├─ 🚀 Автоматическая торговля
├─ 📈 Свинг и скальп стратегии
└─ 💰 Demo и Real счета

🔐 Теперь вы можете использовать Demo режим для торговли."""
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=MAIN_KEYBOARD,
        parse_mode="HTML"
    )
    
    return STATE_MAIN_MENU


async def settings_add_real_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive real API key from settings"""
    api_key = update.message.text.strip()
    
    # Remove any extra whitespace
    api_key = ''.join(api_key.split())
    
    # Валидация API ключа
    is_valid, error_msg = validate_api_key(api_key)
    if not is_valid:
        await update.message.reply_text(
            f"❌ {error_msg}\n\nПопробуйте снова:",
            reply_markup=get_back_inline_keyboard()
        )
        return STATE_SETTINGS_ADD_REAL_KEY
    
    context.user_data['settings_real_api_key'] = api_key
    context.user_data['current_state'] = STATE_SETTINGS_ADD_REAL_SECRET
    
    logger.info(f"Real API Key received, length: {len(api_key)}")
    
    await update.message.reply_text(
        "✅ Real API Key сохранён.\n\n"
        "Теперь введите <b>Real API Secret</b>:",
        parse_mode="HTML",
        reply_markup=get_back_inline_keyboard()
    )
    return STATE_SETTINGS_ADD_REAL_SECRET


async def settings_add_real_secret(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive real API secret from settings"""
    api_secret = update.message.text.strip()
    
    # Remove any extra whitespace
    api_secret = ''.join(api_secret.split())
    
    # Валидация API секрета
    is_valid, error_msg = validate_api_secret(api_secret)
    if not is_valid:
        await update.message.reply_text(
            f"❌ {error_msg}\n\nПопробуйте снова:",
            reply_markup=get_back_inline_keyboard()
        )
        return STATE_SETTINGS_ADD_REAL_SECRET
    
    user_id = update.effective_user.id
    username = update.effective_user.username or ""
    
    # Проверка уникальности Real API ключа
    real_api_key = context.user_data.get('settings_real_api_key', '')
    key_exists, existing_type = await db_manager.check_api_key_exists_any(real_api_key, exclude_user_id=user_id)
    if key_exists:
        await update.message.reply_text(
            f"❌ <b>Этот API Key уже используется другим пользователем!</b>\n\n"
            f"Ключ уже зарегистрирован как <b>{'Demo' if existing_type == 'demo' else 'Real'}</b> ключ.\n"
            f"Каждый API ключ может быть привязан только к одному аккаунту.\n\n"
            f"Введите другой Real API Key:",
            parse_mode="HTML",
            reply_markup=get_back_inline_keyboard()
        )
        context.user_data['current_state'] = STATE_SETTINGS_ADD_REAL_KEY
        return STATE_SETTINGS_ADD_REAL_KEY
    
    # Get existing keys and update
    user_keys = await db_manager.get_user_keys(user_id)
    user_keys.username = username  # Update username
    user_keys.real_api_key = real_api_key
    user_keys.real_api_secret = api_secret
    user_keys.is_registered = True
    user_keys.demo_mode = False  # Switch to REAL mode when adding REAL keys
    
    logger.info(f"Saving Real API keys for user {user_id}, key length: {len(user_keys.real_api_key)}")
    
    await db_manager.save_user_keys(user_keys)
    
    # Clear sensitive data
    context.user_data.pop('settings_real_api_key', None)
    context.user_data.pop('adding_real_from_settings', None)
    context.user_data['current_state'] = STATE_MAIN_MENU
    
    # Check if user already has subscription, if not - give trial
    welcome_package_given = False
    try:
        subscription = await check_subscription(user_id)
        if not subscription['is_active']:
            await activate_user_subscription(user_id, "1 день")
            welcome_package_given = True
            logger.info(f"Trial subscription (1 day) given to user {user_id}")
    except Exception as e:
        logger.error(f"Error giving trial subscription to user {user_id}: {e}")
    
    # Send trial subscription message FIRST
    if welcome_package_given:
        trial_text = """🎁 <b>Вам выдана пробная подписка!</b>

✅ <b>Пакет:</b> 1 день
📊 <b>Доступны все функции:</b>
• 🧠 Рекомендация ИИ
• 🚀 Авто-трейдинг на реальном счете

⚡️ Используйте все возможности бота!"""
        await update.message.reply_text(
            trial_text,
            parse_mode="HTML"
        )
    
    # Then send welcome message
    welcome_text = """🤖 <b>MindFlow Analytics</b>

✅ <b>Real API ключи успешно добавлены!</b>

📊 <b>Ваш интеллектуальный помощник для трейдинга:</b>
├─ 🧠 AI-анализ рынка и рекомендации
├─ 🚀 Автоматическая торговля
├─ 📈 Свинг и скальп стратегии
└─ 💰 Demo и Real счета

🔐 Теперь вы можете торговать на реальном счете."""
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=MAIN_KEYBOARD,
        parse_mode="HTML"
    )
    
    return STATE_MAIN_MENU


async def handle_deposit_amount_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle deposit amount input for real trading"""
    text = update.message.text
    user_id = update.effective_user.id
    user_keys = await db_manager.get_user_keys(user_id)
    
    # Handle main menu buttons - return to main menu and process the command
    if text == "📊 Статистика":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await stats_command(update, context, demo_mode=user_keys.demo_mode)
        return STATE_MAIN_MENU
    elif text == "🚀 Авто-трейдинг":
        return await auto_trading_command(update, context)
    elif text == "🧠 Рекомендация ИИ":
        await ai_recommendation(update, context)
    elif text == "🛑 PANIC CLOSE":
        await panic_close(update, context)
    elif text == "⚙️ Настройки":
        demo_status = "🧪 DEMO" if user_keys.demo_mode else "💰 REAL"
        demo_keys = "✅ Настроены" if user_keys.has_demo_keys() else "❌ Не добавлены"
        real_keys = "✅ Настроены" if user_keys.has_real_keys() else "❌ Не добавлены"
        
        settings_text = f"""
⚙️ <b>Настройки</b>

📊 <b>Текущий режим:</b> {demo_status}
Плечо: <b>{market_scanner.current_leverage}x</b>
Мин. уверенность: <b>{trading_config.min_confidence_score}%</b>

📋 <b>API ключи:</b>
• Demo: {demo_keys}
• Real: {real_keys}
"""
        inline_keyboard = get_settings_inline_keyboard(user_keys.has_demo_keys(), user_keys.has_real_keys(), user_keys.demo_mode)
        await update.message.reply_text(settings_text, reply_markup=MAIN_KEYBOARD, parse_mode="HTML")
        await update.message.reply_text("🔧 <b>Действия:</b>", reply_markup=inline_keyboard, parse_mode="HTML")
        return STATE_MAIN_MENU
    elif text == "🔙 Назад в меню":
        context.chat_data['conv_state'] = STATE_MAIN_MENU
        await back_to_menu(update, context)
        return STATE_MAIN_MENU
    
    # Handle back button
    if text == "🔙 Назад":
        context.chat_data['conv_state'] = STATE_TRADING_MODE_SELECT
        user_keys = await db_manager.get_user_keys(user_id)
        has_demo = user_keys.has_demo_keys()
        has_real = user_keys.has_real_keys()
        demo_status = "✅ Подключен" if has_demo else "❌ Не подключен"
        real_status = "✅ Подключен" if has_real else "❌ Не подключен"
        await update.message.reply_text(
            f"🚀 <b>Авто-трейдинг</b>\n\n"
            f"📋 <b>Статус счетов:</b>\n"
            f"• 🧪 DEMO: {demo_status}\n"
            f"• 💰 REAL: {real_status}\n\n"
            f"Выберите режим торговли:",
            reply_markup=get_trading_mode_keyboard(has_demo, has_real),
            parse_mode="HTML"
        )
        return STATE_TRADING_MODE_SELECT
    
    # Handle max button - get balance from exchange
    if text == "📊 Макксимум":
        user_keys = await db_manager.get_user_keys(user_id)
        
        if not user_keys.has_real_keys():
            await update.message.reply_text(
                "❌ Real API ключи не настроены.",
                reply_markup=get_deposit_amount_keyboard()
            )
            return STATE_DEPOSIT_AMOUNT_INPUT
        
        try:
            # Get balance from Bybit
            client = BybitClient()
            success = await client.initialize_with_keys(
                user_keys.real_api_key,
                user_keys.real_api_secret,
                demo_mode=False
            )
            
            if success:
                balance_info = await market_data.get_balance_with_client(client, "USDT")
                max_amount = balance_info.available_balance
                
                # Проверяем что баланс >= 5 USDT
                if max_amount < 5:
                    await update.message.reply_text(
                        f"❌ <b>Недостаточно средств для торговли</b>\n\n"
                        f"Ваш баланс на Bybit: <b>{max_amount:.2f} USDT</b>\n"
                        f"Минимальная сумма ордера: <b>5 USDT</b>\n\n"
                        "Пополните баланс на Bybit и попробуйте снова.",
                        reply_markup=get_deposit_amount_keyboard(),
                        parse_mode="HTML"
                    )
                    return STATE_DEPOSIT_AMOUNT_INPUT
                
                # Save deposit amount
                await db_manager.set_user_deposit_amount(user_id, max_amount)
                
                # Clear the input state
                context.user_data.pop('current_state', None)
                context.chat_data.pop('conv_state', None)
                
                # Переходим к выбору плеча (Депозит → Плечо → Подтверждение)
                context.user_data['current_state'] = STATE_LEVERAGE_SELECT
                context.chat_data['conv_state'] = STATE_LEVERAGE_SELECT
                
                balance_warning = ""
                if max_amount < 5:
                    balance_warning = "\n⚠️ <b>ВНИМАНИЕ:</b> Сумма меньше минимальной (5 USDT)!"
                
                await update.message.reply_text(
                    f"✅ <b>Сумма депозита установлена: {max_amount:.2f} USDT</b>{balance_warning}\n\n"
                    "Теперь выберите плечо для торговли:",
                    reply_markup=LEVERAGE_KEYBOARD,
                    parse_mode="HTML"
                )
                return STATE_LEVERAGE_SELECT
            else:
                await update.message.reply_text(
                    "❌ Не удалось подключиться к Bybit. Введите сумму вручную:",
                    reply_markup=get_deposit_amount_keyboard()
                )
                return STATE_DEPOSIT_AMOUNT_INPUT
        except Exception as e:
            logger.error(f"Error getting balance: {e}")
            await update.message.reply_text(
                "❌ Ошибка при получении баланса. Введите сумму вручную:",
                reply_markup=get_deposit_amount_keyboard()
            )
            return STATE_DEPOSIT_AMOUNT_INPUT
    
    # Parse deposit amount
    try:
        # Remove any non-numeric characters except dot
        clean_text = text.replace(',', '.').strip()
        deposit_amount = float(clean_text)
        
        if deposit_amount <= 0:
            await update.message.reply_text(
                "❌ Сумма должна быть больше 0. Попробуйте снова:",
                reply_markup=get_deposit_amount_keyboard()
            )
            return STATE_DEPOSIT_AMOUNT_INPUT
        
        if deposit_amount > 1000000:
            await update.message.reply_text(
                "❌ Слишком большая сумма. Максимум 1,000,000 USDT. Попробуйте снова:",
                reply_markup=get_deposit_amount_keyboard()
            )
            return STATE_DEPOSIT_AMOUNT_INPUT
        
    except ValueError:
        await update.message.reply_text(
            "❌ Неверный формат. Введите число (например: 100 или 50.50):",
            reply_markup=get_deposit_amount_keyboard()
        )
        return STATE_DEPOSIT_AMOUNT_INPUT
    
    # Проверяем реальный баланс на бирже
    try:
        user_keys = await db_manager.get_user_keys(user_id)
        client = BybitClient()
        success = await client.initialize_with_keys(
            user_keys.real_api_key,
            user_keys.real_api_secret,
            demo_mode=False
        )
        
        if success:
            balance_info = await market_data.get_balance_with_client(client, "USDT")
            real_balance = balance_info.available_balance
            
            # Проверяем что баланс >= 5 USDT
            if real_balance < 5:
                await update.message.reply_text(
                    f"❌ <b>Недостаточно средств на бирже</b>\n\n"
                    f"Ваш баланс на Bybit: <b>{real_balance:.2f} USDT</b>\n"
                    f"Минимальная сумма ордера: <b>5 USDT</b>\n\n"
                    "Пополните баланс на Bybit и попробуйте снова.",
                    reply_markup=get_deposit_amount_keyboard(),
                    parse_mode="HTML"
                )
                return STATE_DEPOSIT_AMOUNT_INPUT
            
            # Если введенная сумма больше реального баланса - используем баланс
            if deposit_amount > real_balance:
                deposit_amount = real_balance
                await update.message.reply_text(
                    f"⚠️ <b>Скорректировано до вашего баланса</b>\n\n"
                    f"Ваш баланс: <b>{real_balance:.2f} USDT</b>\n"
                    f"Установленная сумма: <b>{deposit_amount:.2f} USDT</b>",
                    parse_mode="HTML"
                )
    except Exception as e:
        logger.error(f"Error checking balance: {e}")
    
    # Save deposit amount
    await db_manager.set_user_deposit_amount(user_id, deposit_amount)
    
    # Clear the input state
    context.user_data.pop('current_state', None)
    context.chat_data.pop('conv_state', None)
    
    # Переходим к выбору плеча (Депозит → Плечо → Подтверждение)
    context.user_data['current_state'] = STATE_LEVERAGE_SELECT
    context.chat_data['conv_state'] = STATE_LEVERAGE_SELECT
    
    # Проверяем баланс для предупреждения
    user_keys = await db_manager.get_user_keys(user_id)
    balance_warning = ""
    if not user_keys.demo_mode and deposit_amount < 5:
        balance_warning = "\n⚠️ <b>ВНИМАНИЕ:</b> Сумма меньше минимальной (5 USDT)!"
    
    await update.message.reply_text(
        f"✅ <b>Сумма депозита установлена: {deposit_amount} USDT</b>{balance_warning}\n\n"
        "Теперь выберите плечо для торговли:",
        reply_markup=LEVERAGE_KEYBOARD,
        parse_mode="HTML"
    )
    return STATE_LEVERAGE_SELECT


# ==================== Admin Panel Handlers ====================

async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /admin command - show admin panel"""
    user_id = update.effective_user.id
    
    # Check if user is admin
    if not settings.is_admin(user_id):
        await update.message.reply_text(bot_texts.admin_access_denied, parse_mode="HTML")
        return STATE_MAIN_MENU
    
    # Get stats
    total_users = await db_manager.get_total_users_count()
    active_trades = await db_manager.get_active_trades_count()
    
    # Calculate total balance (approximate)
    total_balance = 0.0
    try:
        all_users = await db_manager.get_all_users()
        for user in all_users:
            if user.has_demo_keys():
                client = BybitClient()
                success = await client.initialize_with_keys(
                    user.demo_api_key, user.demo_api_secret, demo_mode=True
                )
                if success:
                    balance_info = await market_data.get_balance_with_client(client, "USDT")
                    total_balance += balance_info.total_balance
    except Exception as e:
        logger.error(f"Error calculating total balance: {e}")
    
    update_time = datetime.now().strftime('%d.%m.%Y %H:%M')
    
    admin_text = bot_texts.admin_panel_main.format(
        total_users=total_users,
        active_trades=active_trades,
        total_balance=total_balance,
        update_time=update_time
    )
    
    await update.message.reply_text(
        admin_text,
        reply_markup=get_admin_main_keyboard(),
        parse_mode="HTML"
    )
    return STATE_ADMIN_PANEL


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle admin panel callbacks"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data
    
    # Check admin access
    if not settings.is_admin(user_id):
        await query.answer("⛔ Доступ запрещён", show_alert=True)
        return STATE_MAIN_MENU
    
    if data == "admin_back":
        # Return to admin panel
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
        return STATE_ADMIN_PANEL
    
    elif data == "admin_refresh":
        # Refresh admin panel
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
        return STATE_ADMIN_PANEL
    
    elif data == "admin_users":
        # Show users selection keyboard
        await query.message.edit_text(
            "👥 <b>Выберите тип пользователей:</b>",
            parse_mode="HTML",
            reply_markup=get_admin_users_keyboard()
        )
        return STATE_ADMIN_USERS
    
    elif data in ("admin_users_demo", "admin_users_real"):
        demo_mode = data == "admin_users_demo"
        await _show_users_list(query, context, demo_mode)
        return STATE_ADMIN_USERS
    
    elif data == "admin_users_refresh":
        # Refresh current users list
        demo_mode = context.user_data.get('admin_users_demo_mode', True)
        await _show_users_list(query, context, demo_mode)
        return STATE_ADMIN_USERS
    
    elif data == "admin_stats":
        # Show overall statistics
        total_users = await db_manager.get_total_users_count()
        open_trades = await db_manager.get_active_trades_count()
        closed_trades = await db_manager.get_closed_trades_count()
        total_pnl = await db_manager.get_total_pnl_all_users()
        
        pnl_emoji = "🟢" if total_pnl >= 0 else "🔴"
        
        stats_text = bot_texts.admin_stats_row.format(
            users=total_users,
            balance=0.0,
            open_trades=open_trades,
            closed_trades=closed_trades,
            pnl_emoji=pnl_emoji,
            total_pnl=total_pnl
        )
        
        await query.message.edit_text(
            bot_texts.admin_stats_header + "\n" + stats_text,
            parse_mode="HTML",
            reply_markup=get_admin_back_keyboard()
        )
        return STATE_ADMIN_STATS
    
    elif data == "admin_give_subscription":
        # Start give subscription flow - ask for username
        context.user_data['admin_give_subscription_mode'] = True
        context.user_data['current_state'] = STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME
        await query.message.edit_text(
            "🎁 <b>Выдать подписку</b>\n\n"
            "Введите username пользователя (без @):",
            parse_mode="HTML",
            reply_markup=get_admin_back_keyboard()
        )
        return STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME
    
    elif data == "admin_give_balance":
        # Start give balance flow - ask for username
        context.user_data['admin_give_balance_mode'] = True
        context.user_data['current_state'] = STATE_ADMIN_GIVE_BALANCE_USERNAME
        await query.message.edit_text(
            "💰 <b>Выдать баланс</b>\n\n"
            "Введите username пользователя (без @):",
            parse_mode="HTML",
            reply_markup=get_admin_back_keyboard()
        )
        return STATE_ADMIN_GIVE_BALANCE_USERNAME
    
    elif data in ("balance_type_real", "balance_type_demo", "balance_confirm", "balance_cancel"):
        # Handle balance type selection and confirmation
        from .balance_user import handle_admin_balance_type_select, handle_admin_balance_confirm
        if data in ("balance_type_real", "balance_type_demo", "balance_cancel"):
            return await handle_admin_balance_type_select(update, context)
        elif data == "balance_confirm":
            return await handle_admin_balance_confirm(update, context)
    
    elif data == "admin_generate_profit":
        # Start generate profit flow - sends to ALL users
        context.user_data['admin_generate_profit_mode'] = True
        context.user_data['current_state'] = STATE_ADMIN_GENERATE_PROFIT_USERNAME
        await query.message.edit_text(
            "📢 <b>Отправить профит всем</b>\n\n"
            "Введите username трейдера (без @):",
            parse_mode="HTML",
            reply_markup=get_admin_back_keyboard()
        )
        return STATE_ADMIN_GENERATE_PROFIT_USERNAME
    
    elif data == "admin_auto_profit":
        # Show interval selection keyboard for auto-profit
        await query.message.edit_text(
            "🎲 <b>Авто-профит (рандом)</b>\n\n"
            "Выберите интервал для автоматической отправки случайного профита:",
            parse_mode="HTML",
            reply_markup=get_auto_profit_interval_keyboard()
        )
        return STATE_ADMIN_PANEL
    
    elif data.startswith("auto_profit_interval_"):
        # Handle interval selection
        from .generate_profit import send_auto_profit
        
        # Parse interval from callback data
        if data == "auto_profit_interval_10_15":
            interval_min, interval_max = 10, 15
            interval_text = "10-15 минут"
        elif data == "auto_profit_interval_30_50":
            interval_min, interval_max = 30, 50
            interval_text = "30-50 минут"
        elif data == "auto_profit_interval_60":
            interval_min, interval_max = 60, 60
            interval_text = "1 час"
        elif data == "auto_profit_interval_120":
            interval_min, interval_max = 120, 120
            interval_text = "2 часа"
        else:
            await query.answer("❌ Неизвестный интервал", show_alert=True)
            return STATE_ADMIN_PANEL
        
        # Set interval in scheduler
        task_scheduler.set_auto_profit_interval(interval_min, interval_max)
        
        await query.message.edit_text(
            f"✅ <b>Авто-профит настроен!</b>\n\n"
            f"⏱️ Интервал: <b>{interval_text}</b>\n"
            f"🎲 Профит будет отправляться автоматически всем пользователям.\n\n"
            f"Для отключения нажмите кнопку ниже.",
            parse_mode="HTML",
            reply_markup=get_auto_profit_interval_keyboard()
        )
        return STATE_ADMIN_PANEL
    
    elif data == "auto_profit_disable":
        # Disable auto-profit
        task_scheduler.disable_auto_profit()
        
        await query.message.edit_text(
            "🔴 <b>Авто-профит отключён</b>\n\n"
            "Автоматическая отправка профита остановлена.",
            parse_mode="HTML",
            reply_markup=get_admin_back_keyboard()
        )
        return STATE_ADMIN_PANEL
    
    elif data == "admin_edit_tops":
        # Start edit tops flow - ask for username
        context.user_data['admin_edit_tops_mode'] = True
        context.user_data['current_state'] = STATE_ADMIN_EDIT_TOPS_SELECT_USER
        await query.message.edit_text(
            "🏆 <b>Редактирование Топов</b>\n\n"
            "Введите username пользователя (без @) для изменения PnL:",
            parse_mode="HTML",
            reply_markup=get_admin_back_keyboard()
        )
        return STATE_ADMIN_EDIT_TOPS_SELECT_USER
    
    return STATE_ADMIN_PANEL


async def _show_users_list(query, context: ContextTypes.DEFAULT_TYPE, demo_mode: bool):
    """Show list of users with their balances"""
    context.user_data['admin_users_demo_mode'] = demo_mode
    mode = "DEMO" if demo_mode else "REAL"
    
    all_users = await db_manager.get_all_users()
    
    if not all_users:
        await query.message.edit_text(
            bot_texts.admin_no_users,
            parse_mode="HTML",
            reply_markup=get_admin_back_keyboard()
        )
        return
    
    # Filter users by mode
    filtered_users = []
    for user in all_users:
        if demo_mode and user.has_demo_keys():
            filtered_users.append(user)
        elif not demo_mode and user.has_real_keys():
            filtered_users.append(user)
    
    if not filtered_users:
        await query.message.edit_text(
            f"👥 <b>Нет пользователей с {mode} ключами</b>",
            parse_mode="HTML",
            reply_markup=get_admin_back_keyboard()
        )
        return
    
    # Fetch balances in parallel
    async def get_user_balance(user: UserAPIKeys):
        try:
            client = BybitClient()
            if demo_mode:
                success = await client.initialize_with_keys(
                    user.demo_api_key, user.demo_api_secret, demo_mode=True
                )
            else:
                success = await client.initialize_with_keys(
                    user.real_api_key, user.real_api_secret, demo_mode=False
                )
            
            if success:
                balance_info = await market_data.get_balance_with_client(client, "USDT")
                return {
                    'user_id': user.user_id,
                    'balance': balance_info.total_balance,
                    'unrealized_pnl': balance_info.unrealized_pnl
                }
        except Exception as e:
            logger.error(f"Error getting balance for user {user.user_id}: {e}")
        return {'user_id': user.user_id, 'balance': 0.0, 'unrealized_pnl': 0.0}
    
    # Use asyncio.gather for parallel requests
    balance_tasks = [get_user_balance(user) for user in filtered_users]
    balances = await asyncio.gather(*balance_tasks)
    
    # Create balance map
    balance_map = {b['user_id']: b for b in balances}
    
    # Build users list text
    users_text = bot_texts.admin_users_header.format(mode=mode) + "\n"
    
    for i, user in enumerate(filtered_users, 1):
        balance_info = balance_map.get(user.user_id, {'balance': 0.0, 'unrealized_pnl': 0.0})
        balance = balance_info['balance']
        pnl = balance_info['unrealized_pnl']
        
        # Calculate PnL percentage (approximate)
        pnl_pct = 0.0
        if balance > 0:
            pnl_pct = (pnl / balance) * 100
        
        pnl_emoji = "🟢+" if pnl >= 0 else "🔴-"
        
        # Get display name from user object
        display_name = user.get_display_name()
        
        users_text += bot_texts.admin_user_row.format(
            num=i,
            username=display_name,
            balance=f"{balance:,.0f}",
            pnl_pct=f"{abs(pnl_pct):.0f}",
            pnl_emoji=pnl_emoji
        ) + "\n"
    
    update_time = datetime.now().strftime('%d.%m.%Y %H:%M')
    users_text += bot_texts.admin_users_footer.format(update_time=update_time)
    
    await query.message.edit_text(
        users_text,
        parse_mode="HTML",
        reply_markup=get_admin_users_keyboard()
    )


async def admin_broadcast_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle broadcast message from admin - save data and show preview"""
    # Check if in broadcast mode
    if not context.user_data.get('admin_broadcast_mode'):
        return STATE_MAIN_MENU
    
    # Save broadcast data in context.user_data
    broadcast_data = {
        'text': None,
        'photo_file_id': None,
        'video_file_id': None,
        'caption': None
    }
    
    # Check message type and save appropriate data
    if update.message.photo:
        # Photo message - save the largest photo file_id
        broadcast_data['photo_file_id'] = update.message.photo[-1].file_id
        broadcast_data['caption'] = update.message.caption or ""
        broadcast_data['text'] = update.message.caption or ""
        msg_type = "📷 Фото"
    elif update.message.video:
        # Video message
        broadcast_data['video_file_id'] = update.message.video.file_id
        broadcast_data['caption'] = update.message.caption or ""
        broadcast_data['text'] = update.message.caption or ""
        msg_type = "🎬 Видео"
    elif update.message.text:
        # Text message
        broadcast_data['text'] = update.message.text
        msg_type = "📝 Текст"
    else:
        await update.message.reply_text(
            "❌ Неподдерживаемый тип сообщения. Отправьте текст, фото или видео.",
            parse_mode="HTML"
        )
        return STATE_ADMIN_BROADCAST
    
    # Save broadcast data to context
    context.user_data['broadcast_data'] = broadcast_data
    
    # Get user count for preview
    all_users = await db_manager.get_all_users()
    users_count = len(all_users)
    
    # Show preview to admin
    preview_header = f"""📢 <b>Превью рассылки</b>

📋 <b>Тип:</b> {msg_type}
👥 <b>Получателей:</b> {users_count}

━━━━━━━━━━━━━━━━━━━━━
<b>Сообщение:</b>
"""
    
    # Send preview based on message type
    if broadcast_data['photo_file_id']:
        # Send photo preview
        await update.message.reply_photo(
            photo=broadcast_data['photo_file_id'],
            caption=preview_header + (broadcast_data['caption'] or ""),
            parse_mode="HTML",
            reply_markup=get_broadcast_confirm_keyboard()
        )
    elif broadcast_data['video_file_id']:
        # Send video preview
        await update.message.reply_video(
            video=broadcast_data['video_file_id'],
            caption=preview_header + (broadcast_data['caption'] or ""),
            parse_mode="HTML",
            reply_markup=get_broadcast_confirm_keyboard()
        )
    else:
        # Send text preview
        await update.message.reply_text(
            preview_header + broadcast_data['text'],
            parse_mode="HTML",
            reply_markup=get_broadcast_confirm_keyboard()
        )
    
    return STATE_ADMIN_BROADCAST


async def handle_admin_give_subscription_username(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle username input for giving subscription"""
    text = update.message.text.strip()
    user_id = update.effective_user.id
    
    logger.info(f"handle_admin_give_subscription_username called with text: {text}, user_id: {user_id}")
    
    # Check admin access
    if not settings.is_admin(user_id):
        await update.message.reply_text("⛔ Доступ запрещён")
        return STATE_MAIN_MENU
    
    # Check if we are in the right state - either explicitly set or via user_data flag
    current_state = context.user_data.get('current_state')
    is_giving_subscription = (current_state == STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME or 
                              context.user_data.get('admin_give_subscription_mode'))
    
    # If not in the right state and not a command, ignore or return to admin
    if not is_giving_subscription and current_state != STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME:
        # Check if this looks like a username (not a command)
        if text.startswith('/') or text in ["📊 Статистика", "🚀 Авто-трейдинг", "🧠 Рекомендация ИИ", "🛑 PANIC CLOSE", "⚙️ Настройки", "👤 Профиль", "🎁 Реферальная система", "📦 Пакеты", "🏆 Топ трейдеров"]:
            # Handle as main menu command
            await handle_text_message(update, context)
            return STATE_MAIN_MENU
        # Otherwise assume it's a username input for subscription
    
    # Set the flag to ensure we stay in this flow
    context.user_data['admin_give_subscription_mode'] = True
    context.user_data['current_state'] = STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME
    
    # Check if this is a back command
    if text == "🔙 Назад" or text == "❌ Отмена":
        context.user_data.pop('admin_give_subscription_mode', None)
        context.user_data.pop('current_state', None)
        # Return to admin panel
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
        return STATE_ADMIN_PANEL
    
    # Check if this is a main menu command
    if text in ["📊 Статистика", "🚀 Авто-трейдинг", "🧠 Рекомендация ИИ", "🛑 PANIC CLOSE", "⚙️ Настройки", "👤 Профиль", "🎁 Реферальная система", "📦 Пакеты", "🏆 Топ трейдеров"]:
        context.user_data.pop('admin_give_subscription_mode', None)
        context.user_data.pop('current_state', None)
        # Return to main menu
        await update.message.reply_text(
            bot_texts.back_to_menu,
            reply_markup=MAIN_KEYBOARD,
            parse_mode="HTML"
        )
        return STATE_MAIN_MENU
    
    # Remove @ if present
    username = text.lstrip('@')
    
    if not username or len(username) < 2:
        await update.message.reply_text(
            "❌ Введите username пользователя (без @)",
            parse_mode="HTML"
        )
        return STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME
    
    # Find user by username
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
        return STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME
    
    # Save target user_id for next step
    context.user_data['subscription_target_user_id'] = target_user.user_id
    context.user_data['subscription_target_username'] = username
    context.user_data['admin_give_subscription_mode'] = False  # Done with username
    
    await update.message.reply_text(
        f"✅ Пользователь: @{username} (ID: {target_user.user_id})\n\n"
        "Выберите тип подписки для выдачи:",
        parse_mode="HTML",
        reply_markup=get_subscription_type_keyboard()
    )
    return STATE_ADMIN_GIVE_SUBSCRIPTION_SELECT


async def handle_admin_give_subscription_select(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle subscription type selection for giving subscription"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data
    
    logger.info(f"handle_admin_give_subscription_select called with data: {data}, user_id: {user_id}")
    
    # Check admin access
    if not settings.is_admin(user_id):
        await query.answer("⛔ Доступ запрещён", show_alert=True)
        return STATE_ADMIN_PANEL
    
    # Handle back button
    if data == "admin_back":
        context.user_data.pop('admin_give_subscription_mode', None)
        context.user_data.pop('current_state', None)
        context.user_data.pop('subscription_target_user_id', None)
        context.user_data.pop('subscription_target_username', None)
        
        # Return to admin panel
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
        return STATE_ADMIN_PANEL
    
    # Get target user from context
    target_user_id = context.user_data.get('subscription_target_user_id')
    target_username = context.user_data.get('subscription_target_username', 'unknown')
    
    if not target_user_id:
        await query.message.edit_text(
            "❌ Ошибка: не выбран пользователь",
            parse_mode="HTML"
        )
        return STATE_ADMIN_PANEL
    
    # Package duration mapping (in DAYS)
    package_map = {
        "sub_give_5_hours": ("5 часов", 1),  # 5 hours -> 1 day
        "sub_give_1_day": ("1 день", 1),
        "sub_give_1_week": ("1 неделя", 7),
        "sub_give_1_month": ("1 месяц", 30),
    }
    
    if data == "sub_give_forever":
        # For forever, set a very far future date
        await db_manager.activate_subscription(target_user_id, "Навсегда", 36500)  # 100 years in days
        
        await query.message.edit_text(
            f"✅ <b>Подписка выдана!</b>\n\n"
            f"Пользователь: @{target_username}\n"
            f"Тип подписки: <b>Навсегда</b>",
            parse_mode="HTML"
        )
        
        # Send notification to user
        try:
            await context.bot.send_message(
                chat_id=target_user_id,
                text="🎁 <b>Вам выдана подписка!</b>\n\n"
                     "Тип: <b>Навсегда</b>\n\n"
                     "Теперь вы можете торговать на реальном счете!",
                parse_mode="HTML"
            )
        except:
            pass
        
    elif data in package_map:
        package_name, days = package_map[data]
        
        # Activate subscription
        await db_manager.activate_subscription(target_user_id, package_name, days)
        
        await query.message.edit_text(
            f"✅ <b>Подписка выдана!</b>\n\n"
            f"Пользователь: @{target_username}\n"
            f"Тип подписки: <b>{package_name}</b>\n"
            f"Длительность: {days} дней",
            parse_mode="HTML"
        )
        
        # Send notification to user
        try:
            await context.bot.send_message(
                chat_id=target_user_id,
                text=f"🎁 <b>Вам выдана подписка!</b>\n\n"
                     f"Тип: <b>{package_name}</b>\n"
                     f"Длительность: {days} дней\n\n"
                     "Теперь вы можете торговать на реальном счете!",
                parse_mode="HTML"
            )
        except:
            pass
    else:
        await query.answer("Неизвестное действие", show_alert=True)
        return STATE_ADMIN_PANEL
    
    # Clear context
    context.user_data.pop('subscription_target_user_id', None)
    context.user_data.pop('subscription_target_username', None)
    
    return STATE_ADMIN_PANEL


# ==================== Admin Generate Profit Handlers ====================

async def handle_admin_generate_profit_username(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle username input for profit generation"""
    text = update.message.text.strip()
    user_id = update.effective_user.id
    
    # Check admin access
    if not settings.is_admin(user_id):
        await update.message.reply_text("⛔ Доступ запрещён")
        return STATE_MAIN_MENU
    
    # Check if we are in the right state
    current_state = context.user_data.get('current_state')
    is_generate_profit = (current_state == STATE_ADMIN_GENERATE_PROFIT_USERNAME or 
                          context.user_data.get('admin_generate_profit_mode'))
    
    if not is_generate_profit and current_state != STATE_ADMIN_GENERATE_PROFIT_USERNAME:
        await handle_text_message(update, context)
        return STATE_MAIN_MENU
    
    # Set the flag to ensure we stay in this flow
    context.user_data['admin_generate_profit_mode'] = True
    context.user_data['current_state'] = STATE_ADMIN_GENERATE_PROFIT_USERNAME
    
    # Check if this is a back command
    if text == "🔙 Назад" or text == "❌ Отмена":
        context.user_data.pop('admin_generate_profit_mode', None)
        context.user_data.pop('current_state', None)
        # Return to admin panel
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
        return STATE_ADMIN_PANEL
    
    # Remove @ if present
    username = text.lstrip('@')
    
    if not username or len(username) < 2:
        await update.message.reply_text(
            "❌ Введите username пользователя (без @)",
            parse_mode="HTML"
        )
        return STATE_ADMIN_GENERATE_PROFIT_USERNAME
    
    # Find user by username (search ALL users who ever started the bot, not just registered)
    all_users = await db_manager.get_all_chat_users()
    target_user = None
    for user in all_users:
        if user.username and user.username.lower() == username.lower():
            target_user = user
            break
    
    if not target_user:
        await update.message.reply_text(
            f"❌ Пользователь с username @{username} не найден.\n"
            "Пользователь должен был хотя бы раз запустить бота командой /start.",
            parse_mode="HTML"
        )
        return STATE_ADMIN_GENERATE_PROFIT_USERNAME
    
    # Save target user_id for next step
    context.user_data['profit_target_user_id'] = target_user.user_id
    context.user_data['profit_target_username'] = username
    context.user_data['current_state'] = STATE_ADMIN_GENERATE_PROFIT_AMOUNT
    
    await update.message.reply_text(
        f"✅ Пользователь: @{username} (ID: {target_user.user_id})\n\n"
        "Введите данные профита в формате:\n"
        "<code>СУММА ПРОЦЕНТ ПАРА НАПРАВЛЕНИЕ</code>\n\n"
        "Примеры:\n"
        "• <code>534 5 XRPUSDT short</code>\n"
        "• <code>461 20.96 BTCUSDT long</code>\n"
        "• <code>100 5</code> (без пары)",
        parse_mode="HTML"
    )
    return STATE_ADMIN_GENERATE_PROFIT_AMOUNT


async def handle_admin_generate_profit_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle profit amount input and send profit to ALL users"""
    text = update.message.text.strip()
    user_id = update.effective_user.id
    
    # Check admin access
    if not settings.is_admin(user_id):
        await update.message.reply_text("⛔ Доступ запрещён")
        return STATE_MAIN_MENU
    
    # Check if we are in the right state
    current_state = context.user_data.get('current_state')
    if current_state != STATE_ADMIN_GENERATE_PROFIT_AMOUNT:
        await handle_text_message(update, context)
        return STATE_MAIN_MENU
    
    # Check if this is a back command
    if text == "🔙 Назад" or text == "❌ Отмена":
        context.user_data.pop('admin_generate_profit_mode', None)
        context.user_data.pop('current_state', None)
        context.user_data.pop('profit_target_user_id', None)
        context.user_data.pop('profit_target_username', None)
        # Return to admin panel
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
        return STATE_ADMIN_PANEL
    
    # Parse profit amount, percentage, symbol and side
    # Format: "100 5 BTCUSDT long" or "100 5 BTCUSDT short" or "100 5" (auto-generate)
    try:
        parts = text.replace(',', '.').split()
        profit_amount = float(parts[0].strip())
        profit_percent = float(parts[1].strip()) if len(parts) > 1 else 5.0  # Default 5%
        
        # Parse symbol and side if provided
        symbol = ""
        side = ""
        if len(parts) > 2:
            symbol = parts[2].strip().upper()
        if len(parts) > 3:
            side = parts[3].strip().lower()
        
        if profit_amount <= 0:
            await update.message.reply_text(
                "❌ Сумма должна быть больше 0. Попробуйте снова:",
                parse_mode="HTML"
            )
            return STATE_ADMIN_GENERATE_PROFIT_AMOUNT
        
        if profit_percent <= 0:
            await update.message.reply_text(
                "❌ Процент должен быть больше 0. Попробуйте снова:",
                parse_mode="HTML"
            )
            return STATE_ADMIN_GENERATE_PROFIT_AMOUNT
            
    except ValueError:
        await update.message.reply_text(
            "❌ Неверный формат. Введите данные в формате:\n"
            "<code>СУММА ПРОЦЕНТ ПАРА НАПРАВЛЕНИЕ</code>\n\n"
            "Примеры:\n"
            "<code>100 5 BTCUSDT long</code>\n"
            "<code>500 10 ETHUSDT short</code>\n"
            "<code>100 5</code> (без пары)",
            parse_mode="HTML"
        )
        return STATE_ADMIN_GENERATE_PROFIT_AMOUNT
    
    # Get target user from context
    target_username = context.user_data.get('profit_target_username', 'unknown')
    
    # Build status message
    status_msg = f"📢 <b>Отправляю профит ВСЕМ пользователям...</b>\n\n"
    status_msg += f"Сумма: <b>{profit_amount:.2f} USDT</b>\n"
    status_msg += f"Процент: <b>{profit_percent:.2f}%</b>"
    if symbol:
        status_msg += f"\nПара: <b>#{symbol}</b>"
    if side:
        side_emoji = "🟢" if side.lower() == "long" else "🔴"
        status_msg += f"\nНаправление: <b>{side_emoji} {side.upper()}</b>"
    
    await update.message.reply_text(status_msg, parse_mode="HTML")
    
    try:
        # Import profit function - sends to ALL users
        from .generate_profit import send_profit_to_all_users
        
        result = await send_profit_to_all_users(
            context=context,
            profit_amount=profit_amount,
            profit_percent=profit_percent,
            username=target_username,
            symbol=symbol,
            side=side
        )
        
        if result.get('sent', 0) > 0:
            success_msg = f"✅ <b>Профит успешно разослан!</b>\n\n"
            success_msg += f"👤 Трейдер: @{target_username}\n"
            success_msg += f"💰 Сумма: <b>+${profit_amount:.2f}</b>\n"
            success_msg += f"📊 Процент: <b>+{profit_percent:.2f}%</b>\n"
            if symbol:
                success_msg += f"📈 Пара: <b>#{symbol}</b>\n"
            if side:
                side_emoji = "🟢" if side.lower() == "long" else "🔴"
                success_msg += f"🎯 Направление: <b>{side_emoji} {side.upper()}</b>\n"
            success_msg += f"\n📤 Отправлено: <b>{result['sent']}</b> пользователей\n"
            success_msg += f"❌ Ошибок: <b>{result.get('failed', 0)}</b>"
            
            await update.message.reply_text(success_msg, parse_mode="HTML")
        else:
            reason = result.get('reason', 'unknown')
            await update.message.reply_text(
                f"⚠️ <b>Профит не отправлен</b>\n\n"
                f"Причина: {reason}\n\n"
                f"Минимальный порог: 5%",
                parse_mode="HTML"
            )
            
    except Exception as e:
        logger.error(f"Error sending profit: {e}")
        await update.message.reply_text(
            f"❌ <b>Ошибка отправки профита</b>\n\n"
            f"Ошибка: {str(e)[:100]}",
            parse_mode="HTML"
        )
    
    # Clear context
    context.user_data.pop('admin_generate_profit_mode', None)
    context.user_data.pop('current_state', None)
    context.user_data.pop('profit_target_user_id', None)
    context.user_data.pop('profit_target_username', None)
    
    # Return to admin panel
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
    return STATE_ADMIN_PANEL


# ==================== Admin Edit Tops Handlers ====================

async def handle_admin_edit_tops_username(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle username input for editing tops PnL"""
    text = update.message.text.strip()
    user_id = update.effective_user.id
    
    # Check admin access
    if not settings.is_admin(user_id):
        await update.message.reply_text("⛔ Доступ запрещён")
        return STATE_MAIN_MENU
    
    # Check if we are in the right state
    current_state = context.user_data.get('current_state')
    is_edit_tops = (current_state == STATE_ADMIN_EDIT_TOPS_SELECT_USER or 
                    context.user_data.get('admin_edit_tops_mode'))
    
    if not is_edit_tops and current_state != STATE_ADMIN_EDIT_TOPS_SELECT_USER:
        await handle_text_message(update, context)
        return STATE_MAIN_MENU
    
    # Set the flag to ensure we stay in this flow
    context.user_data['admin_edit_tops_mode'] = True
    context.user_data['current_state'] = STATE_ADMIN_EDIT_TOPS_SELECT_USER
    
    # Check if this is a back command
    if text == "🔙 Назад" or text == "❌ Отмена":
        context.user_data.pop('admin_edit_tops_mode', None)
        context.user_data.pop('current_state', None)
        # Return to admin panel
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
        return STATE_ADMIN_PANEL
    
    # Remove @ if present
    username = text.lstrip('@')
    
    if not username or len(username) < 2:
        await update.message.reply_text(
            "❌ Введите username пользователя (без @)",
            parse_mode="HTML"
        )
        return STATE_ADMIN_EDIT_TOPS_SELECT_USER
    
    # Find user by username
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
        return STATE_ADMIN_EDIT_TOPS_SELECT_USER
    
    # Save target user_id for next step
    context.user_data['edit_tops_target_user_id'] = target_user.user_id
    context.user_data['edit_tops_target_username'] = username
    context.user_data['current_state'] = STATE_ADMIN_EDIT_TOPS_PNL_AMOUNT
    
    await update.message.reply_text(
        f"✅ Пользователь: @{username} (ID: {target_user.user_id})\n\n"
        "Введите новое значение PnL в USDT:\n"
        "(Положительное число для прибыли, отрицательное для убытка)",
        parse_mode="HTML"
    )
    return STATE_ADMIN_EDIT_TOPS_PNL_AMOUNT


async def handle_admin_edit_tops_pnl_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle PnL amount input for editing tops"""
    text = update.message.text.strip()
    user_id = update.effective_user.id
    
    # Check admin access
    if not settings.is_admin(user_id):
        await update.message.reply_text("⛔ Доступ запрещён")
        return STATE_MAIN_MENU
    
    # Check if we are in the right state
    current_state = context.user_data.get('current_state')
    if current_state != STATE_ADMIN_EDIT_TOPS_PNL_AMOUNT:
        await handle_text_message(update, context)
        return STATE_MAIN_MENU
    
    # Check if this is a back command
    if text == "🔙 Назад" or text == "❌ Отмена":
        context.user_data.pop('admin_edit_tops_mode', None)
        context.user_data.pop('current_state', None)
        context.user_data.pop('edit_tops_target_user_id', None)
        context.user_data.pop('edit_tops_target_username', None)
        # Return to admin panel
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
        return STATE_ADMIN_PANEL
    
    # Parse PnL amount
    try:
        pnl_amount = float(text.replace(',', '.').strip())
    except ValueError:
        await update.message.reply_text(
            "❌ Неверный формат. Введите число (например: 100 или -50.50):",
            parse_mode="HTML"
        )
        return STATE_ADMIN_EDIT_TOPS_PNL_AMOUNT
    
    # Get target user from context
    target_user_id = context.user_data.get('edit_tops_target_user_id')
    target_username = context.user_data.get('edit_tops_target_username', 'unknown')
    
    if not target_user_id:
        await update.message.reply_text(
            "❌ Ошибка: не выбран пользователь",
            parse_mode="HTML"
        )
        return STATE_ADMIN_PANEL
    
    try:
        # Update user's PnL in the database using existing function
        await db_manager.set_user_leaderboard_pnl(target_user_id, pnl_amount)
        
        pnl_emoji = "🟢" if pnl_amount >= 0 else "🔴"
        
        await update.message.reply_text(
            f"✅ <b>PnL успешно обновлён!</b>\n\n"
            f"Пользователь: @{target_username}\n"
            f"Новый PnL: {pnl_emoji} <b>{pnl_amount:.2f} USDT</b>",
            parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"Error updating user PnL: {e}")
        await update.message.reply_text(
            f"❌ <b>Ошибка обновления PnL</b>\n\n"
            f"Ошибка: {str(e)[:100]}",
            parse_mode="HTML"
        )
    
    # Clear context
    context.user_data.pop('admin_edit_tops_mode', None)
    context.user_data.pop('current_state', None)
    context.user_data.pop('edit_tops_target_user_id', None)
    context.user_data.pop('edit_tops_target_username', None)
    
    # Return to admin panel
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
    return STATE_ADMIN_PANEL
