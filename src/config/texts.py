"""
Bot Text Configuration - All texts, messages and buttons
"""
from dataclasses import dataclass


@dataclass
class BotTexts:
    """All bot messages and texts"""
    
    # Welcome message
    welcome: str = """
🤖 <b>Добро пожаловать в AI-Trading System!</b>

Я - профессиональный торговый бот с искусственным интеллектом для Bybit.

📈 <b>Возможности:</b>
• Автоматический анализ рынка с GPT-4o
• Торговые сигналы с высокой точностью
• Авто-трейдинг с настраиваемым плечом
• Real-time статистика и PnL

⚠️ <b>Риск-дисклеймер:</b>
Торговля криптовалютами несет высокие риски.
Торгуйте ответственно и только теми средствами, которые можете позволить себе потерять.

<code>Mode: {mode}</code>
"""
    
    # Stats
    stats_header: str = "📊 <b>Статистика Трейдинга</b>"
    balance_total: str = "💰 <b>Баланс (USDT):</b>"
    performance_header: str = "📈 <b>Performance (30 дней):</b>"
    periods_header: str = "📅 <b>PnL по периодам:</b>"
    recent_trades_header: str = "🛒 <b>Последние сделки:</b>"
    
    # Auto trading
    auto_trading_header: str = "🚀 <b>Авто-трейдинг</b>"
    leverage_header: str = "⚙️ <b>Выберите плечо:</b>"
    leverage_recommendation: str = """
⚠️ Рекомендация:
• 1-3x для консервативной торговли
• 5-10x для умеренной торговли
• 10-20x для агрессивной торговли
"""
    trading_status_label: str = "Статус: <b>{status}</b>"
    current_leverage_label: str = "Текущее плечо: <b>{leverage}x</b>"
    settings_label: str = "📋 <b>Настройки:</b>"
    
    # AI Recommendation
    ai_recommendation_header: str = "🧠 <b>Рекомендация ИИ</b>"
    analyzing: str = "🧠 Анализирую рынок..."
    sentiment_label: str = "📊 Рыночный сентимент: {emoji} <b>{sentiment}</b>"
    risk_label: str = "🎯 Уровень риска: {emoji} <b>{risk}</b>"
    analysis_label: str = "📝 <b>Анализ:</b>"
    signals_label: str = "📈 Сигналы ИИ: <code>{count}</code>"
    high_quality_label: str = "Высокое качество: <code>{count}</code>"
    
    # Panic Close
    panic_close_header: str = "🛑 <b>PANIC CLOSE Executed</b>"
    closing: str = "⚠️ Закрываю все позиции..."
    panic_closed: str = "✅ Все позиции закрыты"
    panic_orders: str = "✅ Все ордера отменены"
    no_positions: str = "✅ Нет открытых позиций для закрытия"
    closed_positions_count: str = "Закрыто позиций: <code>{count}</code>"
    total_pnl: str = "Общий PnL: <code>{emoji} {pnl}</code>"
    
    # Settings
    settings_header: str = "⚙️ <b>Настройки Системы</b>"
    settings_change_hint: str = "Измените настройки через конфигурацию .env файла"
    default_leverage_label: str = "🔧 Плечо по умолчанию: <code>{leverage}x</code>"
    min_confidence_label: str = "🎯 Мин. доверие: <code>{conf}%</code>"
    mode_label: str = "📊 Режим: <code>{mode}</code>"
    database_label: str = "📁 База данных: <code>{db}</code>"
    
    # Errors
    error_stats: str = "❌ Ошибка получения статистики"
    error_analysis: str = "❌ Ошибка анализа рынка"
    error_positions: str = "❌ Ошибка закрытия позиций"
    unknown_command: str = "Неизвестная команда. Используйте меню."
    back_to_menu: str = "🔙 Возврат в главное меню"
    
    # Status messages
    trading_enabled: str = "🟢 <b>ВКЛЮЧЕН</b>"
    trading_disabled: str = "🔴 <b>ВЫКЛЮЧЕН</b>"
    leverage_set: str = "⚙️ Плечо установлено: <b>{leverage}x</b>"
    
    # Misc
    avg_duration: str = "⏱️ Средняя длительность: <code>{hours} ч.</code>"
    
    # Trade notifications
    trade_opened: str = """✅ <b>СДЕЛКА ОТКРЫТА</b>

📈 <b>Пара:</b> #{symbol}
🚀 <b>Тип:</b> {side} {leverage}x
📍 <b>Вход:</b> {entry}
🎯 <b>TP:</b> {tp} | <b>SL:</b> {sl}
💡 {reasoning}
"""
    
    trade_closed: str = """{emoji} <b>СДЕЛКА ЗАКРЫТА: {result}</b>

💰 <b>Результат:</b> {pnl} USDT ({pnl_pct}%)
📈 <b>Пара:</b> #{symbol}
🚀 <b>Тип:</b> {side} {leverage}x
🏁 <b>Вход:</b> {entry} | <b>Выход:</b> {exit}
"""
    
    # Scanner messages
    scan_starting: str = "⏳ <b>Запускаю анализ рынка...</b>"
    scan_complete: str = """✅ <b>Авто-трейдинг ВКЛЮЧЕН!</b>

📊 <b>Анализ завершен:</b>
📈 Проанализировано: <code>{symbols}</code> пар
🎯 Сигналов: <code>{signals}</code>
💰 Открыто сделок: <code>{trades}</code>

Плечо: {leverage}x | Баланс: {balance:.2f} USDT"""
    
    scan_no_signals: str = """✅ <b>Авто-трейдинг ВКЛЮЧЕН!</b>

📊 <b>Анализ завершен:</b>
📈 Проанализировано: <code>{symbols}</code> пар
🎯 Сигналов: <b>0</b> (рынок спокоен)

Плечо: {leverage}x | Баланс: {balance:.2f} USDT

Сканер работает раз в {interval} минут."""
    
    # ==================== Admin Panel ====================
    
    admin_panel_main: str = """👑 <b>ПАНЕЛЬ АДМИНИСТРАТОРА</b>


👥 <b>Всего пользователей:</b> <code>{total_users}</code>
📊 <b>Активных сделок:</b> <code>{active_trades}</code>
💰 <b>Общий баланс:</b> <code>{total_balance:.2f}</code> USDT

⏰ <i>Обновлено: {update_time}</i>"""
    
    admin_users_header: str = """👥 <b>СПИСОК ТРЕЙДЕРОВ ({mode})</b>
"""
    
    admin_user_row: str = """{num}. {username} | Баланс: {balance} $ | {pnl_pct}% {pnl_emoji}"""
    
    admin_users_footer: str = """

📅 <i>Балансы обновлены: {update_time}</i>"""
    
    admin_no_users: str = """👥 <b>Нет зарегистрированных пользователей</b>

Пользователи появятся после регистрации API ключей."""
    
    trade_closed_admin: str = """🔔 <b>СДЕЛКА ЗАКРЫТА</b>

👤 <b>Пользователь:</b> @{username} (ID: <code>{user_id}</code>)
📋 <b>Режим:</b> {mode}

📈 <b>Пара:</b> #{symbol}
🎯 <b>Направление:</b> {side}
📊 <b>Плечо:</b> {leverage}x
💰 <b>Цена входа:</b> {entry}
🏁 <b>Цена выхода:</b> {exit}
💵 <b>Профит:</b> {pnl_emoji} {pnl} USDT ({pnl_pct}%)
⏰ <b>Время:</b> {close_time}"""
    
    broadcast_prompt: str = """📢 <b>РАССЫЛКА</b>


📝 Введите сообщение для рассылки всем пользователям.

💡 <i>Поддерживается: текст, фото, видео</i>

⚠️ Отправьте сообщение или нажмите "Отмена" для выхода."""
    
    broadcast_sending: str = "⏳ <b>Рассылаю сообщение...</b>"
    
    broadcast_result: str = """✅ <b>РАССЫЛКА ЗАВЕРШЕНА</b>


✅ <b>Успешно отправлено:</b> <code>{success}</code>
❌ <b>Ошибок:</b> <code>{errors}</code>
📊 <b>Всего получателей:</b> <code>{total}</code>"""
    
    broadcast_cancelled: str = "❌ Рассылка отменена."
    
    admin_access_denied: str = "⛔ <b>Доступ запрещён</b>\n\nЭта команда доступна только администратору."
    
    admin_stats_header: str = """📊 <b>ОБЩАЯ СТАТИСТИКА</b>
"""
    
    admin_stats_row: str = """👥 <b>Пользователей:</b> <code>{users}</code>
💰 <b>Общий баланс:</b> <code>{balance:.2f}</code> USDT
📈 <b>Открытых сделок:</b> <code>{open_trades}</code>
🏁 <b>Закрытых сделок:</b> <code>{closed_trades}</code>
📊 <b>Общий PnL:</b> {pnl_emoji} <code>{total_pnl:.2f}</code> USDT"""

    # ==================== Packages ====================
    
    packages_header: str = """📦 <b>ВЫБЕРИТЕ ПАКЕТ</b>


Выберите подходящий пакет для начала торговли с ИИ:
"""
    
    package_features_title: str = """

🎯 <b>Что входит в пакет:</b>
"""
    
    package_confirm_title: str = """💳 <b>ПОДТВЕРЖДЕНИЕ ОПЛАТЫ</b>


{confirm_text}

⏰ <i>После оплаты пакет активируется автоматически</i>"""
    
    package_selected: str = """✅ <b>ПАКЕТ ВЫБРАН</b>

📦 {package_name}
💰 Стоимость: {price_rub}₽ (${price_usd})

🎯 <b>Возможности:</b>
{features}

Оплатить?"""
    
    package_payment_pending: str = """💳 <b>ОПЛАТА</b>

📦 Пакет: <b>{package_name}</b>
💰 Сумма: <b>{amount} {currency}</b>

⚠️ Автоматическая ссылка недоступна.

📱 Напишите @admin для получения реквизитов"""
    
    package_payment_success: str = """✅ <b>ОПЛАТА УСПЕШНА!</b>✅ <b>ОПЛАТА УСПЕШНА!</b>


🎉 Поздравляем! Вы приобрели пакет:
📦 <b>{package_name}</b>
💰 Стоимость: <b>{price_rub}₽</b>

⏰ Активен до: <b>{expires_at}</b>


🚀 Теперь вы можете использовать все функции пакета!

<i>Приятного использования!</i>"""
    
    package_payment_cancelled: str = """❌ <b>ОПЛАТА ОТМЕНЕНА</b>

Вы можете выбрать другой пакет или вернуться в меню."""
    
    package_payment_invoice: str = """💳 <b>ОПЛАТА</b>

📦 Пакет: <b>{package_name}</b>
💰 Сумма: <b>{amount} {currency}</b>

🔗 <a href="{invoice_url}">Ссылка на оплату</a>

⏰ Срок: 30 минут

✅ Мы проверим оплату автоматически!
<i>После оплаты вы получите уведомление</i>"""
    
    package_payment_checking: str = """⏳ <b>ПРОВЕРКА ОПЛАТЫ...</b>

Пожалуйста, подождите..."""
    
    package_payment_received: str = """✅ <b>ОПЛАТА ПОЛУЧЕНА!</b>

🎉 Поздравляем! Пакет активирован:
📦 <b>{package_name}</b>

⏰ Активен до: {expires_at}

🚀 Приятного использования!"""
    
    package_payment_not_received: str = """❌ <b>ОПЛАТА НЕ ПОЛУЧЕНА</b>

Пожалуйста, произведите оплату по ссылке.

🔗 <a href="{invoice_url}">Ссылка на оплату</a>"""


# Singleton instance
bot_texts = BotTexts()
