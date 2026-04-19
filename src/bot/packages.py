"""
Packages System - Subscription packages for AI Trading Bot with CryptoPay
"""
import logging
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import ContextTypes, CallbackContext

from src.config.texts import bot_texts
from src.config.packages import PackageDuration, get_package
from src.config.settings import settings
from src.bot.keyboards import (
    get_packages_keyboard, 
    get_package_confirm_keyboard, 
    get_payment_check_keyboard,
    get_payment_method_keyboard,
    get_ton_pay_inline_keyboard,
    get_ton_payment_check_keyboard
)

logger = logging.getLogger(__name__)


async def send_admin_purchase_notification(user_id: int, username: str, package_name: str, amount: float, currency: str = "USDT"):
    """
    Отправить уведомление администраторам о покупке пакета.
    
    Args:
        user_id: ID пользователя
        username: Username пользователя
        package_name: Название пакета
        amount: Сумма покупки
        currency: Валюта (USDT, TON и т.д.)
    """
    global _bot_instance
    
    if not _bot_instance:
        logger.warning("Bot instance not set for admin notification")
        return
    
    admin_ids = settings.TELEGRAM_ADMIN_IDS
    if not admin_ids:
        logger.warning("No admin IDs configured for purchase notification")
        return
    
    # Формируем сообщение
    display_name = f"@{username}" if username else f"ID: {user_id}"
    message = f"""🔔 <b>НОВАЯ ПОКУПКА ПАКЕТА!</b>

👤 <b>Пользователь:</b> {display_name}
📦 <b>Пакет:</b> {package_name}
💰 <b>Сумма:</b> {amount:.2f} {currency}
⏰ <b>Время:</b> {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"""
    
    # Отправляем всем админам
    for admin_id in admin_ids:
        try:
            await _bot_instance.send_message(
                chat_id=admin_id,
                text=message,
                parse_mode="HTML"
            )
            logger.info(f"Purchase notification sent to admin {admin_id}")
        except Exception as e:
            logger.error(f"Failed to send purchase notification to admin {admin_id}: {e}")

# Pending payments storage (in production, use database)
pending_payments = {}

# Bot instance for sending notifications
_bot_instance = None


def set_bot_instance(bot):
    """Set bot instance for notifications"""
    global _bot_instance
    _bot_instance = bot


async def payment_success_callback(user_id: int, package_name: str, amount: str):
    """Callback when payment is successful - activates subscription and sends notification to user"""
    # Handle dict format from TonKeeper
    if isinstance(user_id, dict):
        payment_data = user_id
        user_id = payment_data.get("user_id")
        package_name = payment_data.get("package_name", "Пакет")
        amount = payment_data.get("amount", "0")
    
    global _bot_instance
    
    if not _bot_instance:
        logger.warning("Bot instance not set for payment notification")
        return
    
    try:
        logger.info(f"Processing payment success for user {user_id}, package: {package_name}")
        
        # Get username from database
        from src.database import db_manager
        user_keys = await db_manager.get_user_keys(user_id)
        username = user_keys.username if user_keys else None
        
        # ACTIVATE SUBSCRIPTION - this was missing!
        from src.bot.sessions import activate_user_subscription
        await activate_user_subscription(user_id, package_name)
        logger.info(f"Subscription activated for user {user_id}, package: {package_name}")
        
        # Calculate expiration
        from datetime import timedelta
        duration_map = {
            "5 часов": timedelta(hours=5),
            "1 день": timedelta(days=1),
            "1 Неделя": timedelta(weeks=1),
            "1 Месяц": timedelta(days=30),
        }
        
        expires_at = datetime.now() + duration_map.get(package_name, timedelta(days=1))
        expires_str = expires_at.strftime("%d.%m.%Y %H:%M")
        
        message = bot_texts.package_payment_received.format(
            package_name=package_name,
            expires_at=expires_str
        )
        
        await _bot_instance.send_message(
            chat_id=user_id,
            text=message,
            parse_mode="HTML"
        )
        logger.info(f"Payment notification sent to user {user_id}")
        
        # Send notification to admins about purchase
        try:
            # Get package price for notification
            package_price_map = {
                "5 часов": 0.78,
                "1 день": 1.43,
                "1 Неделя": 6.66,
                "1 Месяц": 28.88,
            }
            price = package_price_map.get(package_name, 0)
            await send_admin_purchase_notification(
                user_id=user_id,
                username=username or "",
                package_name=package_name,
                amount=price,
                currency="USDT"
            )
        except Exception as e:
            logger.error(f"Error sending admin purchase notification: {e}")
        
    except Exception as e:
        logger.error(f"Error sending payment notification: {e}")


async def packages_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handler for the Packages button.
    Shows available subscription packages.
    """
    user = update.effective_user
    logger.info(f"User {user.id} opened packages menu")
    
    packages_text = """📦 <b>ВЫБОР ПАКЕТА</b>

Выберите пакет для торговли с ИИ:

├ 📦 5 часов — 70₽ ($0.78)
├ 📦 1 день — 129₽ ($1.43)
├ 📦 1 Неделя — 599₽ ($6.66)
└ 📦 1 Месяц — 2599₽ ($28.88)

👆 Нажмите на нужный пакет"""
    
    await update.message.reply_text(
        packages_text,
        parse_mode="HTML",
        reply_markup=get_packages_keyboard()
    )


async def packages_callback_handler(update: Update, context: CallbackContext):
    """
    Handle inline keyboard callbacks for package selection and payment.
    """
    query = update.callback_query
    await query.answer()
    
    user = update.effective_user
    callback_data = query.data
    logger.info(f"User {user.id} callback: {callback_data}")
    
    # Handle package selection
    if callback_data.startswith("package_"):
        package_id = callback_data[len("package_"):]
        await show_package_confirm(query, package_id)
    
    # Handle payment initiation - CryptoBot
    elif callback_data.startswith("pay_cryptobot_"):
        package_id = callback_data[len("pay_cryptobot_"):]
        username = user.username or user.full_name or f"User{user.id}"
        await process_payment(query, user.id, package_id, username, method="cryptobot")
    
    # Handle payment initiation - TonKeeper
    elif callback_data.startswith("pay_tonkeeper_"):
        package_id = callback_data[len("pay_tonkeeper_"):]
        username = user.username or user.full_name or f"User{user.id}"
        await process_payment(query, user.id, package_id, username, method="tonkeeper")
    
    # Handle payment check - TonKeeper
    elif callback_data.startswith("check_pay:"):
        # Format: check_pay:<comment>:<amount>
        parts = callback_data.split(":")
        if len(parts) >= 3:
            comment = parts[1]
            amount = float(parts[2])
            await check_ton_payment(query, user.id, comment, amount)
        else:
            await query.answer("Ошибка данных платежа", show_alert=True)
    
    # Handle TonKeeper payment check button
    elif callback_data.startswith("check_ton:"):
        # Format: check_ton:<invoice_id>:<amount>
        parts = callback_data.split(":")
        if len(parts) >= 3:
            invoice_id = parts[1]
            amount = float(parts[2])
            await check_ton_payment(query, user.id, invoice_id, amount)
        else:
            await query.answer("Ошибка данных платежа", show_alert=True)
    
    # Handle payment check
    elif callback_data.startswith("check_"):
        invoice_id = int(callback_data[len("check_"):])
        await check_payment(query, user.id, invoice_id)
    
    # Handle payment cancellation
    elif callback_data == "pay_cancel":
        await query.edit_message_text(
            bot_texts.package_payment_cancelled,
            parse_mode="HTML"
        )


async def show_package_confirm(query, package_id: str):
    """
    Show package confirmation with features and payment method selection.
    """
    try:
        duration_map = {
            "5_hours": PackageDuration.HOURS_5,
            "1_day": PackageDuration.DAY_1,
            "1_week": PackageDuration.WEEK_1,
            "1_month": PackageDuration.MONTH_1,
        }
        
        duration = duration_map.get(package_id)
        if not duration:
            await query.edit_message_text("❌ Пакет не найден")
            return
            
        package = get_package(duration)
        if not package:
            await query.edit_message_text("❌ Пакет не найден")
            return
        
        features_text = "\n".join([f"• {feature}" for feature in package.features])
        
        message = bot_texts.package_selected.format(
            package_name=package.name_ru,
            price_rub=int(package.price_rub),
            price_usd=package.price_usd,
            features=features_text
        )
        
        await query.edit_message_text(
            message,
            parse_mode="HTML",
            reply_markup=get_payment_method_keyboard(package_id)
        )
        
    except Exception as e:
        logger.error(f"Error showing package confirm: {e}")
        await query.edit_message_text("❌ Произошла ошибка. Попробуйте снова.")


async def process_payment(query, user_id: int, package_id: str, username: str = None, method: str = "cryptobot"):
    """
    Process payment - create invoice based on payment method
    """
    try:
        from src.services.payment import init_crypto_payment, create_payment_invoice
        from src.services.tonkeeper import create_ton_payment
        
        # Initialize crypto payment if not done
        init_crypto_payment(settings.CRYPTOPAY_TOKEN)
        
        # Parse package
        duration_map = {
            "5_hours": PackageDuration.HOURS_5,
            "1_day": PackageDuration.DAY_1,
            "1_week": PackageDuration.WEEK_1,
            "1_month": PackageDuration.MONTH_1,
        }
        
        duration = duration_map.get(package_id)
        if not duration:
            await query.edit_message_text("❌ Пакет не найден")
            return
            
        package = get_package(duration)
        if not package:
            await query.edit_message_text("❌ Пакет не найден")
            return
        
        # Show processing message
        await query.edit_message_text(
            bot_texts.package_payment_checking,
            parse_mode="HTML"
        )
        
        # Create invoice based on payment method
        if method == "tonkeeper":
            # Create TonKeeper invoice - get proper invoice_id with correct comment
            from src.services.tonkeeper import get_tonkeeper_payment
            tonkeeper = get_tonkeeper_payment()
            
            if not tonkeeper:
                await query.edit_message_text("❌ Ошибка: сервис оплаты TON не инициализирован", parse_mode="HTML")
                return
            
            # Create invoice using the tonkeeper module (returns invoice_id with short PAY prefix)
            from src.services.tonkeeper import create_ton_payment
            ton_invoice = await create_ton_payment(
                amount_rub=package.price_rub,
                package_name=package.name_ru,
                user_id=user_id
            )
            
            if not ton_invoice:
                await query.edit_message_text("❌ Ошибка создания счёта TON", parse_mode="HTML")
                return
            
            # Get invoice_id and payment_url from the created invoice
            invoice_id = ton_invoice.get("invoice_id", "")
            ton_amount = ton_invoice.get("amount", 0)
            payment_url = ton_invoice.get("payment_url", "")
            
            # Store pending payment
            pending_payments[user_id] = {
                "invoice_id": invoice_id,
                "package_id": package_id,
                "package_name": package.name_ru,
                "amount": ton_amount,
                "comment": invoice_id,
                "method": "tonkeeper",
                "created_at": datetime.now()
            }
            
            # Add to TonKeeper monitoring with the invoice_id as comment
            tonkeeper.add_pending_payment(
                invoice_id=invoice_id,
                amount_ton=ton_amount,
                user_id=user_id,
                package_name=package.name_ru,
                comment=invoice_id
            )
            
            # Show TON payment info with link
            message = f"""💎 <b>ОПЛАТА ЧЕРЕЗ TONKEEPER</b>

📦 Пакет: <b>{package.name_ru}</b>
💰 Сумма: <b>{ton_amount} TON</b>

📝 <b>Комментарий (встроен в ссылку):</b>
<code>{invoice_id}</code>

⏰ Срок: 30 минут

👇 <b>Нажмите на ссылку ниже для оплаты:</b>
{payment_url}

Система проверит платеж автоматически. <b>Не закрывайте это окно!</b>"""
            
            await query.edit_message_text(
                message,
                parse_mode="HTML",
                reply_markup=get_ton_payment_check_keyboard(invoice_id, ton_amount),
                disable_web_page_preview=True
            )
            return
        
        # Default: Create CryptoBot invoice
        invoice = await create_payment_invoice(
            amount_rub=package.price_rub,
            amount_usd=package.price_usd,
            package_name=package.name_ru,
            user_id=user_id,
            username=username
        )
        
        if invoice and (invoice.get("invoice_url") or invoice.get("crypto_amount")):
            # Store pending payment
            pending_payments[user_id] = {
                "invoice_id": invoice["invoice_id"],
                "package_id": package_id,
                "package_name": package.name_ru,
                "amount": package.price_usd,
                "created_at": datetime.now()
            }
            
            # Show payment link if available
            if invoice.get("invoice_url"):
                message = bot_texts.package_payment_invoice.format(
                    package_name=package.name_ru,
                    amount=invoice["amount"],
                    currency=invoice["currency"],
                    invoice_url=invoice["invoice_url"]
                )
                
                await query.edit_message_text(
                    message,
                    parse_mode="HTML",
                    reply_markup=get_payment_check_keyboard(invoice["invoice_id"]),
                    disable_web_page_preview=True
                )
            else:
                # Fallback: show amount without link
                message = bot_texts.package_payment_pending.format(
                    package_name=package.name_ru,
                    amount=invoice.get("crypto_amount", package.price_usd),
                    currency=invoice.get("currency", "USDT")
                )
                await query.edit_message_text(
                    message,
                    parse_mode="HTML"
                )
        else:
            # Fallback - show manual payment message
            message = bot_texts.package_payment_pending.format(
                package_name=package.name_ru,
                price_rub=int(package.price_rub),
                price_usd=package.price_usd
            )
            await query.edit_message_text(
                message,
                parse_mode="HTML"
            )
        
    except Exception as e:
        logger.error(f"Error processing payment: {e}")
        # Show fallback message
        duration_map = {
            "5_hours": PackageDuration.HOURS_5,
            "1_day": PackageDuration.DAY_1,
            "1_week": PackageDuration.WEEK_1,
            "1_month": PackageDuration.MONTH_1,
        }
        package = get_package(duration_map.get(package_id, PackageDuration.DAY_1))
        if package:
            message = bot_texts.package_payment_pending.format(
                package_name=package.name_ru,
                price_rub=int(package.price_rub),
                price_usd=package.price_usd
            )
        else:
            message = "❌ Ошибка оплаты. Свяжитесь с администратором."
        await query.edit_message_text(message, parse_mode="HTML")


async def check_payment(query, user_id: int, invoice_id: int):
    """
    Check payment status with CryptoPay
    """
    try:
        from src.services.payment import check_payment_status
        
        # Show checking message
        await query.edit_message_text(
            bot_texts.package_payment_checking,
            parse_mode="HTML"
        )
        
        # Check payment status
        status = await check_payment_status(invoice_id)
        
        if status == "paid" or status == "completed":
            # Get payment info
            payment = pending_payments.get(user_id)
            
            # Calculate expiration
            duration_map = {
                "5_hours": timedelta(hours=5),
                "1_day": timedelta(days=1),
                "1_week": timedelta(weeks=1),
                "1_month": timedelta(days=30),
            }
            
            if payment:
                expires_at = datetime.now() + duration_map.get(payment["package_id"], timedelta(days=1))
                expires_str = expires_at.strftime("%d.%m.%Y %H:%M")
                
                # Activate subscription in database
                from src.bot.sessions import activate_user_subscription
                package_name = payment.get("package_name", "Пакет")
                await activate_user_subscription(user_id, package_name)
                
                message = bot_texts.package_payment_received.format(
                    package_name=payment["package_name"],
                    expires_at=expires_str
                )
                
                # Send notification to admins about purchase
                try:
                    from src.database import db_manager
                    user_keys = await db_manager.get_user_keys(user_id)
                    username = user_keys.username if user_keys else None
                    await send_admin_purchase_notification(
                        user_id=user_id,
                        username=username or "",
                        package_name=package_name,
                        amount=payment.get("amount", 0),
                        currency="USDT"
                    )
                except Exception as e:
                    logger.error(f"Error sending admin purchase notification: {e}")
                
                # Clear pending payment
                del pending_payments[user_id]
            else:
                message = "✅ Оплата подтверждена!"
            
            await query.edit_message_text(
                message,
                parse_mode="HTML"
            )
        else:
            # Payment not received yet
            payment = pending_payments.get(user_id)
            if payment:
                message = bot_texts.package_payment_not_received.format(
                    invoice_url=f"https://cryptopay.me/invoice/{invoice_id}"
                )
            else:
                message = "❌ Оплата не найдена"
            
            await query.edit_message_text(
                message,
                parse_mode="HTML",
                disable_web_page_preview=True
            )
            
    except Exception as e:
        logger.error(f"Error checking payment: {e}")
        await query.edit_message_text(f"❌ Ошибка проверки: {str(e)}")


async def check_ton_payment(query, user_id: int, comment: str, amount: float):
    """
    Check TON payment via TonCenter API.
    
    Args:
        query: Callback query
        user_id: User ID
        comment: Payment comment (ID<user_id>X<timestamp>)
        amount: Expected amount in TON
    """
    try:
        from src.services.tonkeeper import get_tonkeeper_payment
        
        # Show checking message
        await query.edit_message_text(
            "🔍 Проверяем платёж...",
            parse_mode="HTML"
        )
        
        # Get TonKeeper instance
        tonkeeper = get_tonkeeper_payment()
        if not tonkeeper:
            await query.edit_message_text(
                "❌ Ошибка: сервис оплаты не инициализирован",
                parse_mode="HTML"
            )
            return
        
        # Check payment using comment
        result = await tonkeeper.check_payment(comment=comment, amount_ton=amount)
        
        if result:
            # Payment found - activate subscription
            payment = pending_payments.get(user_id)
            
            # Get invoice_id for removing from monitoring
            invoice_id = comment  # comment is the invoice_id
            
            if payment:
                package_name = payment.get("package_name", "Пакет")
                
                # Calculate expiration
                duration_map = {
                    "5_hours": timedelta(hours=5),
                    "1_day": timedelta(days=1),
                    "1_week": timedelta(weeks=1),
                    "1_month": timedelta(days=30),
                }
                
                # Map package name to duration
                package_duration_map = {
                    "5 часов": timedelta(hours=5),
                    "1 день": timedelta(days=1),
                    "1 Неделя": timedelta(weeks=1),
                    "1 Месяц": timedelta(days=30),
                }
                
                expires_at = datetime.now() + package_duration_map.get(package_name, timedelta(days=1))
                expires_str = expires_at.strftime("%d.%m.%Y %H:%M")
                
                # Activate subscription in database
                from src.bot.sessions import activate_user_subscription
                await activate_user_subscription(user_id, package_name)
                
                message = bot_texts.package_payment_received.format(
                    package_name=package_name,
                    expires_at=expires_str
                )
                
                # Send notification to admins about purchase
                try:
                    from src.database import db_manager
                    user_keys = await db_manager.get_user_keys(user_id)
                    username = user_keys.username if user_keys else None
                    await send_admin_purchase_notification(
                        user_id=user_id,
                        username=username or "",
                        package_name=package_name,
                        amount=amount,
                        currency="TON"
                    )
                except Exception as e:
                    logger.error(f"Error sending admin purchase notification: {e}")
                
                # Clear pending payment from local storage and TonKeeper monitoring
                if user_id in pending_payments:
                    del pending_payments[user_id]
                
                # Remove from TonKeeper monitoring
                try:
                    tonkeeper.remove_pending_payment(invoice_id)
                except Exception as e:
                    logger.error(f"Error removing from monitoring: {e}")
            else:
                message = "✅ Оплата подтверждена!"
            
            await query.edit_message_text(
                message,
                parse_mode="HTML"
            )
        else:
            # Payment not found
            await query.answer("Платёж не найден. Попробуйте через минуту", show_alert=True)
            
    except Exception as e:
        logger.error(f"Error checking TON payment: {e}")
        await query.edit_message_text(f"❌ Ошибка проверки: {str(e)}", parse_mode="HTML")
