"""
Referral System - Complete implementation with 5% earnings
"""
import logging
from datetime import datetime
from telegram import Update
from telegram.ext import ContextTypes, CallbackContext
from telegram import InlineKeyboardMarkup, InlineKeyboardButton

from src.database.manager import db_manager
from src.config import settings
from src.bot.states import STATE_WAITING_WITHDRAW_ADDRESS, STATE_CONFIRM_WITHDRAW
from src.bot.keyboards import get_withdraw_cancel_keyboard

logger = logging.getLogger(__name__)

# Minimum withdrawal amount in USD
MIN_WITHDRAWAL_AMOUNT = 100.0

# Referral earnings percentage (5%)
REFERRAL_PERCENTAGE = 0.05

# Bot username for referral links (will be set from settings or config)
BOT_USERNAME = None


def set_bot_username(username: str):
    """Set bot username for generating referral links"""
    global BOT_USERNAME
    BOT_USERNAME = username


def get_referral_link(user_id: int) -> str:
    """Generate referral link for user"""
    if BOT_USERNAME:
        return f"https://t.me/{BOT_USERNAME}?start=ref_{user_id}"
    return f"https://t.me/your_bot?start=ref_{user_id}"


def get_referral_keyboard(balance: float) -> InlineKeyboardMarkup:
    """Get inline keyboard for referral menu"""
    buttons = []
    
    # Withdraw button - only if balance >= minimum
    if balance >= MIN_WITHDRAWAL_AMOUNT:
        buttons.append([
            InlineKeyboardButton(
                f"💸 Вывести ${balance:.2f}", 
                callback_data="ref_withdraw"
            )
        ])
    else:
        buttons.append([
            InlineKeyboardButton(
                f"💳 Вывести (мин. ${MIN_WITHDRAWAL_AMOUNT})", 
                callback_data="ref_withdraw_info"
            )
        ])
    
    # Refresh button
    buttons.append([
        InlineKeyboardButton("🔄 Обновить", callback_data="ref_refresh")
    ])
    
    return InlineKeyboardMarkup(buttons)


def get_withdraw_confirm_keyboard() -> InlineKeyboardMarkup:
    """Get keyboard for withdrawal confirmation"""
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Подтвердить", callback_data="ref_withdraw_confirm"),
            InlineKeyboardButton("❌ Отмена", callback_data="ref_menu")
        ]
    ])


async def referral_system_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handler for the Referral System button.
    Shows referral statistics and balance.
    """
    user = update.effective_user
    logger.info(f"User {user.id} accessed referral system")
    
    # Get referral stats
    stats = await db_manager.get_referral_stats(user.id)
    
    # Build message
    message = await build_referral_message(user.id, stats)
    
    # Get keyboard with current balance
    keyboard = get_referral_keyboard(stats['balance'])
    
    await update.message.reply_text(
        message,
        parse_mode="HTML",
        reply_markup=keyboard,
        disable_web_page_preview=True
    )


async def build_referral_message(user_id: int, stats: dict) -> str:
    """Build referral statistics message"""
    # Referrer info (who invited this user)
    referrer_line = ""
    if stats['referrer']:
        referrer = stats['referrer']
        if referrer['username']:
            referrer_line = f"👤 Пригласил: @{referrer['username']}\n"
        else:
            referrer_line = f"👤 Пригласил: Пользователь #{referrer['referrer_id']}\n"
    else:
        referrer_line = "👤 Вас никто не приглашал\n"
    
    # Referral link
    ref_link = get_referral_link(user_id)
    
    # Build message
    message = f"""<b>💎 РЕФЕРАЛЬНАЯ СИСТЕМА</b>

🎯 <b>Ваша реферальная ссылка:</b>
<code>{ref_link}</code>

📋 <b>Статистика:</b>
{referrer_line}👥 Всего рефералов: <b>{stats['total_referrals']}</b>
💰 Оплаченных рефералов: <b>{stats['paid_referrals']}</b>
💵 Общая сумма оплат: <b>${stats['total_paid_amount']:.2f}</b>

💰 <b>Баланс:</b>
✅ Доступно: <b>${stats['balance']:.2f}</b>
📈 Всего заработано: <b>${stats['total_earned']:.2f}</b>
📤 Всего выведено: <b>${stats['total_withdrawn']:.2f}</b>

💡 <b>Как это работает:</b>
Вы получаете <b>5%</b> от каждой покупки пакета вашими рефералами!
Минимальная сумма вывода: <b>${MIN_WITHDRAWAL_AMOUNT}</b>

🚀 Делитесь ссылкой и зарабатывайте!"""
    
    return message


async def referral_callback_handler(update: Update, context: CallbackContext):
    """Handle referral system callbacks"""
    query = update.callback_query
    await query.answer()
    
    user = update.effective_user
    callback_data = query.data
    logger.info(f"User {user.id} referral callback: {callback_data}")
    
    if callback_data == "ref_menu":
        await show_referral_menu(query, user.id)
    
    elif callback_data == "ref_refresh":
        await show_referral_menu(query, user.id)
    
    elif callback_data == "ref_withdraw":
        await process_withdraw_request(query, user.id, context)
    
    elif callback_data == "ref_withdraw_info":
        await show_withdraw_info(query, user.id)
    
    elif callback_data == "ref_withdraw_confirm":
        await confirm_withdrawal(query, user.id, context)
    
    elif callback_data.startswith("ref_withdraw_wallet_"):
        # Wallet address input state
        await query.edit_message_text(
            "📩 Пожалуйста, отправьте адрес вашего кошелька USDT TRC-20 для вывода.\n\n"
            "Отмена: /cancel",
            parse_mode="HTML"
        )
        context.user_data['awaiting_wallet'] = True
    
    elif callback_data == "ref_withdraw_cancel":
        # Отмена вывода
        context.user_data.pop('withdraw_amount', None)
        context.user_data.pop('withdraw_wallet_address', None)
        context.user_data.pop('awaiting_wallet_address', None)
        context.user_data.pop('current_state', None)
        
        await show_referral_menu(query, user.id)


async def show_referral_menu(query, user_id: int):
    """Show referral menu with stats"""
    stats = await db_manager.get_referral_stats(user_id)
    message = await build_referral_message(user_id, stats)
    keyboard = get_referral_keyboard(stats['balance'])
    
    try:
        await query.edit_message_text(
            message,
            parse_mode="HTML",
            reply_markup=keyboard,
            disable_web_page_preview=True
        )
    except Exception as e:
        error_str = str(e)
        # Ignore "message is not modified" error - this is normal when refreshing
        if "Message is not modified" in error_str:
            await query.answer("✅ Данные актуальны")
        else:
            logger.error(f"Error updating referral menu: {e}")


async def show_withdraw_info(query, user_id: int):
    """Show withdrawal info when balance is below minimum"""
    stats = await db_manager.get_referral_stats(user_id)
    needed = MIN_WITHDRAWAL_AMOUNT - stats['balance']
    
    await query.answer(
        f"💸 Минимальная сумма вывода: ${MIN_WITHDRAWAL_AMOUNT}\n\n"
        f"💰 Ваш баланс: ${stats['balance']:.2f}\n"
        f"📈 Недостает: ${needed:.2f}",
        show_alert=True
    )


async def process_withdraw_request(query, user_id: int, context: CallbackContext):
    """Process withdrawal request"""
    stats = await db_manager.get_referral_stats(user_id)
    balance = stats['balance']
    
    if balance < MIN_WITHDRAWAL_AMOUNT:
        # Показать alert с сообщением об ошибке
        await query.answer(
            f"❌ Недостаточно баланса для вывода (минимум ${MIN_WITHDRAWAL_AMOUNT})",
            show_alert=True
        )
        return
    
    # Баланс >= лимита - запрашиваем адрес
    context.user_data['withdraw_amount'] = balance
    context.user_data['awaiting_wallet_address'] = True
    context.user_data['current_state'] = STATE_WAITING_WITHDRAW_ADDRESS
    
    # Изменяем текст сообщения и добавляем кнопку отмены
    await query.edit_message_text(
        "Укажите адрес получателя (USDT TRC-20):",
        parse_mode="HTML",
        reply_markup=get_withdraw_cancel_keyboard()
    )


async def confirm_withdrawal(query, user_id: int, context: CallbackContext):
    """Confirm and create withdrawal request"""
    # Проверяем, что пользователь ввел адрес
    wallet_address = context.user_data.get('withdraw_wallet_address')
    amount = context.user_data.get('withdraw_amount', 0)
    
    if not wallet_address or amount <= 0:
        await query.edit_message_text(
            "❌ Ошибка: Неверные данные. Попробуйте снова через меню реферальной системы.",
            parse_mode="HTML"
        )
        return
    
    # Создаем запрос на вывод
    withdrawal_id = await db_manager.create_withdrawal_request(
        user_id=user_id,
        amount=amount,
        wallet_address=wallet_address
    )
    
    if withdrawal_id:
        message = f"""<b>✅ ВЫВОД СОЗДАН</b>

🆔 Заявка #{withdrawal_id}
💵 Сумма: <b>${amount:.2f}</b>
📍 Кошелёк: <code>{wallet_address}</code>

⏳ Ваш вывод будет обработан в течение 24 часов.
Вы получите уведомление о завершении.

🙏 Спасибо за использование реферальной программы!"""
        
        # Очищаем данные
        context.user_data.pop('withdraw_amount', None)
        context.user_data.pop('withdraw_wallet_address', None)
        context.user_data.pop('awaiting_wallet_address', None)
        context.user_data.pop('current_state', None)
        
        await query.edit_message_text(
            message,
            parse_mode="HTML"
        )
        
        # Уведомляем админа о выводе
        await notify_admin_withdrawal(user_id, amount, withdrawal_id, context.bot)
    else:
        await query.edit_message_text(
            "❌ Ошибка: Недостаточный баланс или системная ошибка. Попробуйте снова.",
            parse_mode="HTML"
        )


async def notify_admin_withdrawal(user_id: int, amount: float, withdrawal_id: int, bot=None):
    """Notify admin about new withdrawal request with accept/reject buttons"""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from src.config import settings
    from src.database.manager import db_manager
    
    # Get user info
    user = await db_manager.get_user(user_id)
    if user:
        username = user.get('username', '') or f"ID: {user_id}"
    else:
        username = f"ID: {user_id}"
    
    # Get withdrawal request info
    withdrawal = await db_manager.get_withdrawal_request(withdrawal_id)
    if not withdrawal:
        logger.error(f"Withdrawal request {withdrawal_id} not found")
        return
    
    wallet_address = withdrawal['wallet_address']
    
    # Build admin notification message
    admin_message = f"""💸 <b>НОВАЯ ЗАЯВКА НА ВЫВОД</b>

👤 <b>Пользователь:</b> @{username} (ID: <code>{user_id}</code>)
💵 <b>Сумма:</b> <code>${amount:.2f}</code>
📍 <b>Кошелёк:</b> <code>{wallet_address}</code>
🆔 <b>Заявка:</b> #{withdrawal_id}

⏰ <b>Дата:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}"""
    
    # Create keyboard with accept/reject buttons
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Принять", callback_data=f"admin_withdraw_accept_{withdrawal_id}"),
            InlineKeyboardButton("❌ Отклонить", callback_data=f"admin_withdraw_reject_{withdrawal_id}")
        ]
    ])
    
    # Send to all admins
    admin_ids = settings.TELEGRAM_ADMIN_IDS
    for admin_id in admin_ids:
        try:
            if bot:
                await bot.send_message(
                    chat_id=admin_id,
                    text=admin_message,
                    parse_mode="HTML",
                    reply_markup=keyboard
                )
                logger.info(f"Admin notification sent to {admin_id} for withdrawal {withdrawal_id}")
            else:
                logger.info(f"No bot instance - withdrawal {withdrawal_id} needs manual approval")
        except Exception as e:
            logger.error(f"Error notifying admin {admin_id}: {e}")


async def process_referral_payment(referral_id: int, package_name: str, package_price_usd: float):
    """
    Process referral payment - add 5% earnings to referrer.
    
    This function should be called when a user pays for a package.
    
    Args:
        referral_id: User ID who made the payment
        package_name: Name of the purchased package
        package_price_usd: Package price in USD
    """
    # Get referrer
    referrer_id = await db_manager.get_referrer(referral_id)
    
    if not referrer_id:
        logger.info(f"User {referral_id} has no referrer, no referral earnings")
        return
    
    # Calculate 5% earnings
    earnings = package_price_usd * REFERRAL_PERCENTAGE
    
    # Add earnings to referrer
    success = await db_manager.add_referral_earnings(
        referrer_id=referrer_id,
        referral_id=referral_id,
        amount=earnings,
        package_name=package_name,
        package_price_usd=package_price_usd
    )
    
    if success:
        logger.info(f"Added ${earnings:.2f} referral earnings to user {referrer_id} from {referral_id}")
        
        # Notify referrer about earnings
        await notify_referrer_earnings(referrer_id, earnings, package_name)
    else:
        logger.error(f"Failed to add referral earnings for user {referrer_id}")


async def notify_referrer_earnings(referrer_id: int, earnings: float, package_name: str):
    """Notify referrer about new earnings"""
    # This would require bot instance to send messages
    # For now, just log it
    logger.info(f"Referrer {referrer_id} earned ${earnings:.2f} from {package_name} purchase")


async def handle_withdraw_address_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Обработка ввода адреса кошелька для вывода.
    Срабатывает когда пользователь вводит адрес в состоянии STATE_WAITING_WITHDRAW_ADDRESS.
    """
    user_id = update.effective_user.id
    text = update.message.text.strip()
    
    # Проверка на отмену
    if text == "❌ Отмена":
        context.user_data.pop('withdraw_amount', None)
        context.user_data.pop('awaiting_wallet_address', None)
        context.user_data.pop('current_state', None)
        
        await update.message.reply_text(
            "❌ Вывод отменён",
            parse_mode="HTML"
        )
        
        # Показываем меню реферальной системы
        stats = await db_manager.get_referral_stats(user_id)
        message = await build_referral_message(user_id, stats)
        keyboard = get_referral_keyboard(stats['balance'])
        
        await update.message.reply_text(
            message,
            parse_mode="HTML",
            reply_markup=keyboard,
            disable_web_page_preview=True
        )
        return 10  # STATE_MAIN_MENU
    
    # Валидация адреса (базовая проверка - адрес должен быть не слишком коротким)
    if len(text) < 26:
        await update.message.reply_text(
            "❌ Неверный адрес кошелька. Адрес USDT TRC-20 обычно содержит от 26 символов. Попробуйте снова:",
            parse_mode="HTML"
        )
        return STATE_WAITING_WITHDRAW_ADDRESS
    
    # Сохраняем адрес и запрашиваем подтверждение
    context.user_data['withdraw_wallet_address'] = text
    context.user_data['awaiting_wallet_address'] = False
    context.user_data['current_state'] = STATE_CONFIRM_WITHDRAW
    
    amount = context.user_data.get('withdraw_amount', 0)
    
    # Показываем подтверждение
    confirm_message = f"""<b>💸 ПОДТВЕРЖДЕНИЕ ВЫВОДА</b>

💵 Сумма: <b>${amount:.2f}</b>
📍 Адрес: <code>{text}</code>

❓ Подтверждаете вывод?"""
    
    await update.message.reply_text(
        confirm_message,
        parse_mode="HTML",
        reply_markup=get_withdraw_confirm_keyboard()
    )
    
    return STATE_CONFIRM_WITHDRAW
    """
    Handle referral when user starts bot with referral link.
    
    Args:
        user_id: New user ID
        referrer_id: Referrer user ID
        username: New user's username
        
    Returns:
        True if referral was added, False otherwise
    """
    # Don't allow self-referral
    if user_id == referrer_id:
        logger.info(f"User {user_id} tried to self-refer")
        return False
    
    # Check if user already has a referrer
    existing_referrer = await db_manager.get_referrer(user_id)
    if existing_referrer:
        logger.info(f"User {user_id} already has referrer {existing_referrer}")
        return False
    
    # Add referral
    success = await db_manager.add_referral(
        referrer_id=referrer_id,
        referral_id=user_id,
        referral_username=username
    )
    
    if success:
        logger.info(f"User {user_id} referred by {referrer_id}")
    else:
        logger.info(f"Failed to add referral for user {user_id}")
    
    return success


# Export functions for use in other modules
__all__ = [
    'referral_system_command',
    'referral_callback_handler',
    'process_withdraw_request',
    'handle_withdraw_address_input',
    'process_referral_payment',
    'handle_referral_start',
    'set_bot_username',
    'get_referral_link',
    'MIN_WITHDRAWAL_AMOUNT',
    'REFERRAL_PERCENTAGE',
    'admin_withdrawals_command',
    'handle_admin_withdraw_callback'
]


async def admin_withdrawals_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show admin panel for withdrawal requests"""
    from src.config import settings
    
    user_id = update.effective_user.id
    
    # Check admin access
    if not settings.is_admin(user_id):
        await update.message.reply_text("⛔ Доступ запрещён")
        return STATE_MAIN_MENU
    
    # Get pending withdrawals
    pending_withdrawals = await db_manager.get_pending_withdrawals()
    
    if not pending_withdrawals:
        await update.message.reply_text(
            "💸 <b>Заявки на вывод</b>\n\nНет ожидающих заявок на вывод.",
            parse_mode="HTML"
        )
        return
    
    message = "💸 <b>Заявки на вывод</b>\n\n"
    
    for w in pending_withdrawals:
        # Get username
        user = await db_manager.get_user(w.user_id)
        username = user.username if user and user.username else f"ID: {w.user_id}"
        
        message += f"🆔 <b>Заявка #{w.id}</b>\n"
        message += f"👤 Пользователь: @{username}\n"
        message += f"💵 Сумма: <code>${w.amount:.2f}</code>\n"
        message += f"📍 Кошелёк: <code>{w.wallet_address}</code>\n"
        message += f"📅 Дата: {w.created_at.strftime('%d.%m.%Y %H:%M')}\n"
        message += "\n"
    
    await update.message.reply_text(message, parse_mode="HTML")


async def handle_admin_withdraw_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle admin accept/reject withdrawal callbacks"""
    from src.config import settings
    
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data
    
    # Check admin access
    if not settings.is_admin(user_id):
        await query.answer("⛔ Доступ запрещён", show_alert=True)
        return
    
    # Parse callback data
    if data.startswith("admin_withdraw_accept_"):
        withdrawal_id = int(data.replace("admin_withdraw_accept_", ""))
        await process_withdrawal_approval(update, context, withdrawal_id, approved=True)
    elif data.startswith("admin_withdraw_reject_"):
        withdrawal_id = int(data.replace("admin_withdraw_reject_", ""))
        await process_withdrawal_approval(update, context, withdrawal_id, approved=False)


async def process_withdrawal_approval(update: Update, context: ContextTypes.DEFAULT_TYPE, withdrawal_id: int, approved: bool):
    """Process withdrawal approval or rejection"""
    query = update.callback_query
    await query.answer()
    
    # Get withdrawal request
    withdrawal = await db_manager.get_withdrawal_request(withdrawal_id)
    
    if not withdrawal:
        await query.edit_message_text(
            "❌ Заявка не найдена.",
            parse_mode="HTML"
        )
        return
    
    if withdrawal['status'] != 'pending':
        await query.answer("Заявка уже обработана!", show_alert=True)
        return
    
    user_id = withdrawal['user_id']
    username = withdrawal.get('username', '') or f"ID: {user_id}"
    amount = withdrawal['amount']
    wallet_address = withdrawal['wallet_address']
    
    if approved:
        # Update withdrawal status
        await db_manager.update_withdrawal_status(withdrawal_id, 'approved')
        
        # Notify user
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=f"✅ <b>ВАШ ВЫВОД ОБРАБОТАН</b>\n\n"
                     f"🆔 Заявка #{withdrawal_id}\n"
                     f"💵 Сумма: <code>${amount:.2f}</code>\n"
                     f"📍 Кошелёк: <code>{wallet_address}</code>\n\n"
                     f"✅ Средства отправлены на ваш кошелёк!\n"
                     f"Спасибо за использование реферальной программы!",
                parse_mode="HTML"
            )
        except Exception as e:
            logger.error(f"Error notifying user {user_id}: {e}")
        
        # Update admin message
        await query.edit_message_text(
            f"✅ <b>ВЫВОД ПРИНЯТ</b>\n\n"
            f"🆔 Заявка #{withdrawal_id}\n"
            f"👤 Пользователь: @{username}\n"
            f"💵 Сумма: <code>${amount:.2f}</code>\n"
            f"📍 Кошелёк: <code>{wallet_address}</code>\n\n"
            f"✅ Средства отправлены пользователю.",
            parse_mode="HTML"
        )
    else:
        # Reject withdrawal - return balance to user
        await db_manager.update_withdrawal_status(withdrawal_id, 'rejected')
        
        # Return balance to user
        await db_manager.add_referral_balance(user_id, amount)
        
        # Notify user
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=f"❌ <b>ВАШ ВЫВОД ОТКЛОНЁН</b>\n\n"
                     f"🆔 Заявка #{withdrawal_id}\n"
                     f"💵 Сумма: <code>${amount:.2f}</code>\n\n"
                     f"❌ К сожалению, ваша заявка на вывод была отклонена.\n"
                     f"Баланс возвращён на ваш счёт.\n"
                     f"Пожалуйста, свяжитесь с администратором для уточнения причин.",
                parse_mode="HTML"
            )
        except Exception as e:
            logger.error(f"Error notifying user {user_id}: {e}")
        
        # Update admin message
        await query.edit_message_text(
            f"❌ <b>ВЫВОД ОТКЛОНЁН</b>\n\n"
            f"🆔 Заявка #{withdrawal_id}\n"
            f"👤 Пользователь: @{username}\n"
            f"💵 Сумма: <code>${amount:.2f}</code>\n"
            f"📍 Кошелёк: <code>{wallet_address}</code>\n\n"
            f"❌ Заявка отклонена. Баланс возвращён пользователю.",
            parse_mode="HTML"
        )