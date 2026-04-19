"""
Bot Keyboards - Telegram keyboard layouts
"""
from telegram import ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton


# ==================== Packages Keyboard ====================

def get_packages_keyboard() -> InlineKeyboardMarkup:
    """Get inline keyboard with package options"""
    from src.config.packages import PackageDuration, get_package
    
    buttons = []
    
    # Package buttons with callback data - compact format
    for duration in [
        PackageDuration.HOURS_5,
        PackageDuration.DAY_1,
        PackageDuration.WEEK_1,
        PackageDuration.MONTH_1
    ]:
        package = get_package(duration)
        # Short button text: "5 часов | 70₽ $0.78"
        button_text = f"{package.name_ru} | {int(package.price_rub)}₽ ${package.price_usd:.2f}"
        buttons.append([
            InlineKeyboardButton(
                button_text,
                callback_data=f"package_{duration.value}"
            )
        ])
    
    return InlineKeyboardMarkup(buttons)


def get_package_confirm_keyboard(package_id: str) -> InlineKeyboardMarkup:
    """Get confirmation keyboard for a package"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Оплатить", callback_data=f"pay_{package_id}"),
            InlineKeyboardButton("❌ Отмена", callback_data="pay_cancel")
        ]
    ])


def get_payment_method_keyboard(package_id: str) -> InlineKeyboardMarkup:
    """Get keyboard to choose payment method"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💎 CryptoBot (USDT)", callback_data=f"pay_cryptobot_{package_id}")
        ],
        [
            InlineKeyboardButton("🟣 TonKeeper (TON)", callback_data=f"pay_tonkeeper_{package_id}")
        ],
        [
            InlineKeyboardButton("❌ Отмена", callback_data="pay_cancel")
        ]
    ])


def get_payment_check_keyboard(invoice_id: int) -> InlineKeyboardMarkup:
    """Get keyboard for payment completion"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Отлично, жду оплату!", callback_data=f"paid_{invoice_id}")
        ]
    ])


def get_ton_payment_check_keyboard(invoice_id: str, amount: float) -> InlineKeyboardMarkup:
    """
    Get keyboard for TonKeeper payment check.
    
    Args:
        invoice_id: Invoice ID (string like "PAY123ABC")
        amount: Amount in TON
        
    Returns:
        InlineKeyboardMarkup with check button
    """
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Я оплатил(а)", callback_data=f"check_ton:{invoice_id}:{amount}")
        ]
    ])


def get_ton_pay_inline_keyboard(amount_ton: float, comment: str) -> InlineKeyboardMarkup:
    """
    Get inline keyboard for TonKeeper payment with Deeplink.
    
    Args:
        amount_ton: Amount in TON (will be converted to nanoton)
        comment: Payment comment (user ID + timestamp)
        
    Returns:
        InlineKeyboardMarkup with payment button
    """
    # Convert TON to nanoton (1 TON = 1,000,000,000 nanoton)
    amount_nanoton = int(amount_ton * 1_000_000_000)
    
    # Generate Tonkeeper deeplink URL
    # Format: ton://transfer/<address>?amount=<nanoton>&text=<comment>
    deeplink_url = f"ton://transfer/UQBP-e3PqcVWu04ckAt20MGcTEBZtUXm1QBCe1-6IeKv9khN?amount={amount_nanoton}&text={comment}"
    
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💎 Оплатить через Tonkeeper", url=deeplink_url)
        ],
        [
            InlineKeyboardButton("❌ Отмена", callback_data="pay_cancel")
        ]
    ])


# Registration start keyboard
REGISTRATION_START_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🔑 Зарегистрировать Demo ключи"],
        ["🔑 Зарегистрировать Real ключи"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)

# Main menu keyboard (without subscription)
MAIN_KEYBOARD_NO_SUB = ReplyKeyboardMarkup(
    [
        ["📊 Статистика", "🚀 Авто-трейдинг"],
        ["🛑 PANIC CLOSE"],
        ["⚙️ Настройки", "👤 Профиль"],
        ["🎁 Реферальная система", "📦 Пакеты"],
        ["🏆 Топ трейдеров", "📡 Сигналы от команды"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)

# Main menu keyboard (with subscription - includes AI Recommendation)
MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["📊 Статистика", "🚀 Авто-трейдинг"],
        ["🧠 Рекомендация ИИ", "🛑 PANIC CLOSE"],
        ["⚙️ Настройки", "👤 Профиль"],
        ["🎁 Реферальная система", "📦 Пакеты"],
        ["🏆 Топ трейдеров", "📡 Сигналы от команды"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)


def get_main_keyboard(has_subscription: bool = False) -> ReplyKeyboardMarkup:
    """
    Get main menu keyboard based on subscription status.
    
    Args:
        has_subscription: Whether user has active subscription
        
    Returns:
        ReplyKeyboardMarkup with appropriate buttons
    """
    if has_subscription:
        return MAIN_KEYBOARD
    else:
        return MAIN_KEYBOARD_NO_SUB

# Back button keyboard
BACK_KEYBOARD = ReplyKeyboardMarkup(
    [["🔙 Назад в меню"]],
    resize_keyboard=True,
    one_time_keyboard=False
)

# Leverage selection keyboard
LEVERAGE_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["1x", "2x", "5x", "10x"],
        ["20x"],
        ["🔙 Назад"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)

# Position type selection keyboard
POSITION_TYPE_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["📈 Свинг (Swing)", "⚡ Скальп (Scalp)"],
        ["🔙 Назад"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)

# Confirm trading keyboard
CONFIRM_TRADING_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🟢 ВКЛЮЧИТЬ АВТО-ТРЕЙДИНГ"],
        ["🔙 Назад"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)

# Trading toggle keyboard
TRADING_TOGGLE_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🟢 ВКЛ", "🔴 ВЫКЛ"],
        ["🔙 Назад в меню"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)

# Demo mode keyboard
DEMO_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🟢 ВКЛ ДЕМО", "🔴 ВЫКЛ ДЕМО"],
        ["🔙 Назад в меню"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)

# Trading mode selection keyboard
TRADING_MODE_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🧪 Demo Трейдинг"],
        ["💰 Real Трейдинг"],
        ["🔙 Назад"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False
)


def get_deposit_amount_keyboard() -> ReplyKeyboardMarkup:
    """Get keyboard for deposit amount input with Max button"""
    return ReplyKeyboardMarkup(
        [
            ["🔙 Назад"]
        ],
        resize_keyboard=True,
        one_time_keyboard=False
    )


def get_trading_mode_keyboard(has_demo_keys: bool, has_real_keys: bool) -> ReplyKeyboardMarkup:
    """Get trading mode keyboard with only available options"""
    buttons = []
    
    if has_demo_keys:
        buttons.append(["🧪 Demo Трейдинг"])
    
    if has_real_keys:
        buttons.append(["💰 Real Трейдинг"])
    
    buttons.append(["🔙 Назад"])
    
    return ReplyKeyboardMarkup(buttons, resize_keyboard=True, one_time_keyboard=False)


def get_settings_inline_keyboard(has_demo_keys: bool, has_real_keys: bool, demo_mode: bool = True) -> InlineKeyboardMarkup:
    """Get settings inline keyboard with Add/Delete API buttons and mode selection"""
    buttons = []
    
    # Mode selection buttons
    if has_demo_keys and has_real_keys:
        if demo_mode:
            buttons.append([InlineKeyboardButton("💰 Переключиться на REAL", callback_data="switch_to_real")])
        else:
            buttons.append([InlineKeyboardButton("🧪 Переключиться на DEMO", callback_data="switch_to_demo")])
    
    # Add/Delete API keys buttons
    if has_demo_keys:
        buttons.append([InlineKeyboardButton("🗑️ Удалить DEMO API", callback_data="delete_demo_api")])
    else:
        buttons.append([InlineKeyboardButton("➕ Добавить DEMO API", callback_data="add_demo_api")])
    
    if has_real_keys:
        buttons.append([InlineKeyboardButton("🗑️ Удалить REAL API", callback_data="delete_real_api")])
    else:
        buttons.append([InlineKeyboardButton("➕ Добавить REAL API", callback_data="add_real_api")])
    
    return InlineKeyboardMarkup(buttons)


def get_back_inline_keyboard() -> InlineKeyboardMarkup:
    """Get inline keyboard with back button"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Назад", callback_data="settings_back")]
    ])


# ==================== Admin Panel Keyboards ====================

def get_admin_main_keyboard() -> InlineKeyboardMarkup:
    """Get admin panel main keyboard"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👥 Пользователи", callback_data="admin_users")],
        [InlineKeyboardButton("📢 Рассылка", callback_data="admin_broadcast")],
        [InlineKeyboardButton("📊 Общая статистика", callback_data="admin_stats")],
        [InlineKeyboardButton("🎁 Выдать подписку", callback_data="admin_give_subscription")],
        [InlineKeyboardButton("💰 Выдать баланс", callback_data="admin_give_balance")],
        [InlineKeyboardButton("📢 Отправить профит всем", callback_data="admin_generate_profit")],
        [InlineKeyboardButton("🎲 Авто-профит (рандом)", callback_data="admin_auto_profit")],
        [InlineKeyboardButton("🏆 Редактирование Топов", callback_data="admin_edit_tops")],
        [InlineKeyboardButton("🔄 Обновить", callback_data="admin_refresh")]
    ])


def get_admin_users_keyboard() -> InlineKeyboardMarkup:
    """Get admin users list keyboard"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🧪 DEMO", callback_data="admin_users_demo"),
            InlineKeyboardButton("💰 REAL", callback_data="admin_users_real")
        ],
        [InlineKeyboardButton("🔄 Обновить", callback_data="admin_users_refresh")],
        [InlineKeyboardButton("🔙 Назад", callback_data="admin_back")]
    ])


def get_admin_back_keyboard() -> InlineKeyboardMarkup:
    """Get admin back button keyboard"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Назад", callback_data="admin_back")]
    ])


def get_admin_broadcast_keyboard() -> InlineKeyboardMarkup:
    """Get admin broadcast keyboard"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ Отмена", callback_data="admin_broadcast_cancel")]
    ])


def get_broadcast_confirm_keyboard() -> InlineKeyboardMarkup:
    """Get keyboard for broadcast confirmation with preview"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Подтвердить отправку", callback_data="broadcast_confirm"),
            InlineKeyboardButton("❌ Отмена", callback_data="broadcast_cancel")
        ]
    ])


def get_broadcast_constructor_kb(data: dict) -> InlineKeyboardMarkup:
    """Get keyboard for broadcast constructor menu"""
    button_text = data.get("button_text")
    button_url = data.get("button_url")
    
    kb = []
    
    # Edit text and media buttons
    kb.append([
        InlineKeyboardButton("📝 Изменить текст", callback_data="broadcast_edit_text"),
        InlineKeyboardButton("🖼️ Изменить медиа", callback_data="broadcast_edit_media")
    ])
    
    # Button management
    add_edit_button = InlineKeyboardButton(
        text="🔗 Изменить кнопку" if button_text else "🔗 Добавить кнопку",
        callback_data="broadcast_add_button"
    )
    button_row = [add_edit_button]
    if button_text:
        button_row.append(InlineKeyboardButton("🗑️ Удалить кнопку", callback_data="broadcast_delete_button"))
    kb.append(button_row)
    
    # Preview and send
    kb.extend([
        [InlineKeyboardButton("👀 Предпросмотр", callback_data="broadcast_preview")],
        [InlineKeyboardButton("✅ Отправить рассылку", callback_data="broadcast_send")],
        [InlineKeyboardButton("❌ Отменить рассылку", callback_data="broadcast_cancel")]
    ])
    
    return InlineKeyboardMarkup(kb)


def get_user_agreement_keyboard() -> InlineKeyboardMarkup:
    """Get user agreement inline keyboard with documentation links"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📄 Документация MindFlow", url="https://telegra.ph/Dokumentaciya-MindFlow-Analytics-02-15")],
        [InlineKeyboardButton("🔐 Инструкция API Bybit", url="https://telegra.ph/Instrukciya-API-Bybit-02-15")]
    ])


def get_subscription_type_keyboard() -> InlineKeyboardMarkup:
    """Get keyboard for selecting subscription type to give"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⏰ 5 часов", callback_data="sub_give_5_hours")
        ],
        [
            InlineKeyboardButton("📅 1 день", callback_data="sub_give_1_day")
        ],
        [
            InlineKeyboardButton("📆 1 неделя", callback_data="sub_give_1_week")
        ],
        [
            InlineKeyboardButton("📆 1 месяц", callback_data="sub_give_1_month")
        ],
        [
            InlineKeyboardButton("♾️ Навсегда", callback_data="sub_give_forever")
        ],
        [
            InlineKeyboardButton("🔙 Назад", callback_data="admin_back")
        ]
    ])


def get_withdraw_cancel_keyboard() -> InlineKeyboardMarkup:
    """Get keyboard for withdrawal with cancel button"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ Отмена", callback_data="ref_withdraw_cancel")]
    ])


def get_leaderboard_settings_keyboard(hide: bool = False) -> InlineKeyboardMarkup:
    """Get keyboard for leaderboard visibility settings"""
    if hide:
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("👁 Показать меня в рейтинге", callback_data="leaderboard_show")]
        ])
    else:
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🙈 Скрыть меня из рейтинга", callback_data="leaderboard_hide")]
        ])


def get_auto_profit_interval_keyboard() -> InlineKeyboardMarkup:
    """Get keyboard for selecting auto profit interval"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⏱️ 10-15 мин", callback_data="auto_profit_interval_10_15"),
            InlineKeyboardButton("⏱️ 30-50 мин", callback_data="auto_profit_interval_30_50")
        ],
        [
            InlineKeyboardButton("⏱️ 1 час", callback_data="auto_profit_interval_60"),
            InlineKeyboardButton("⏱️ 2 часа", callback_data="auto_profit_interval_120")
        ],
        [
            InlineKeyboardButton("❌ Отключить авто-профит", callback_data="auto_profit_disable")
        ],
        [
            InlineKeyboardButton("🔙 Назад", callback_data="admin_back")
        ]
    ])


# ==================== AI Coin Selection Keyboard ====================

# Top 15 coins for AI analysis
TOP_15_COINS = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT",
    "DOGEUSDT", "ADAUSDT", "AVAXUSDT", "TRXUSDT", "LINKUSDT",
    "DOTUSDT", "MATICUSDT", "LTCUSDT", "UNIUSDT", "ATOMUSDT"
]


def get_ai_coins_keyboard() -> InlineKeyboardMarkup:
    """Get inline keyboard with top 15 coins for AI analysis"""
    buttons = []
    
    # Create rows with 3 coins each
    for i in range(0, len(TOP_15_COINS), 3):
        row = []
        for coin in TOP_15_COINS[i:i+3]:
            # Remove USDT suffix for shorter display
            display_name = coin.replace("USDT", "")
            row.append(InlineKeyboardButton(
                display_name,
                callback_data=f"ai_analyze_{coin}"
            ))
        buttons.append(row)
    
    # Add back button
    buttons.append([InlineKeyboardButton("🔙 Назад", callback_data="ai_back")])
    
    return InlineKeyboardMarkup(buttons)
