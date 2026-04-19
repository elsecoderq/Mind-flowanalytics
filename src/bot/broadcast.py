"""
Broadcast Constructor - Admin broadcast message builder
"""
import asyncio
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from ..database import db_manager
from ..config import bot_texts
from .keyboards import get_broadcast_constructor_kb, get_admin_main_keyboard
from .states import (
    STATE_BROADCAST_WAITING_POST, STATE_BROADCAST_MENU,
    STATE_BROADCAST_EDITING_TEXT, STATE_BROADCAST_EDITING_MEDIA,
    STATE_BROADCAST_ADDING_BUTTON_TEXT, STATE_BROADCAST_ADDING_BUTTON_URL,
    STATE_ADMIN_PANEL
)

logger = logging.getLogger(__name__)


async def show_broadcast_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, message_id: int = None):
    """Show broadcast constructor menu"""
    data = context.user_data.get('broadcast_data', {})
    text = "📢 <b>Конструктор рассылки</b>\n\nВы можете изменить любой элемент поста перед отправкой."
    kb = get_broadcast_constructor_kb(data)
    
    try:
        if message_id:
            await context.bot.edit_message_text(
                chat_id=update.effective_chat.id,
                message_id=message_id,
                text=text,
                reply_markup=kb,
                parse_mode="HTML"
            )
        elif update.message:
            await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
        elif update.callback_query and update.callback_query.message:
            await update.callback_query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Error showing broadcast menu: {e}")


async def broadcast_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start broadcast constructor - ask for initial post"""
    query = update.callback_query
    await query.answer()
    
    # Clear previous broadcast data
    context.user_data.pop('broadcast_data', None)
    context.user_data['admin_broadcast_mode'] = True
    context.user_data['current_state'] = STATE_BROADCAST_WAITING_POST
    
    text = """📢 <b>Новая рассылка</b>

Отправьте сообщение, которое станет основой для рассылки. Это может быть:
• Текст
• Фото с подписью
• Видео с подписью"""
    
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ Отмена", callback_data="broadcast_cancel")]
    ])
    
    await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    return STATE_BROADCAST_WAITING_POST


async def broadcast_receive_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive initial post for broadcast"""
    # Initialize broadcast data
    broadcast_data = {
        "text": None,
        "photo_id": None,
        "video_id": None,
        "button_text": None,
        "button_url": None
    }
    
    # Check message type and save appropriate data
    if update.message.photo:
        # Photo message - save the largest photo file_id
        broadcast_data['photo_id'] = update.message.photo[-1].file_id
        broadcast_data['text'] = update.message.caption or ""
    elif update.message.video:
        # Video message
        broadcast_data['video_id'] = update.message.video.file_id
        broadcast_data['text'] = update.message.caption or ""
    elif update.message.text:
        # Text message
        broadcast_data['text'] = update.message.text
    else:
        await update.message.reply_text(
            "❌ Неподдерживаемый тип сообщения. Отправьте текст, фото или видео.",
            parse_mode="HTML"
        )
        return STATE_BROADCAST_WAITING_POST
    
    # Save broadcast data
    context.user_data['broadcast_data'] = broadcast_data
    
    # Delete user's message
    try:
        await update.message.delete()
    except:
        pass
    
    # Show constructor menu
    await show_broadcast_menu(update, context)
    return STATE_BROADCAST_MENU


async def broadcast_edit_text_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start editing broadcast text"""
    query = update.callback_query
    await query.answer()
    
    text = "✏️ Отправьте новый текст для рассылки:"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Назад", callback_data="broadcast_back_to_menu")]
    ])
    
    await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    return STATE_BROADCAST_EDITING_TEXT


async def broadcast_edit_text_receive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive edited text for broadcast"""
    broadcast_data = context.user_data.get('broadcast_data', {})
    broadcast_data['text'] = update.message.text
    context.user_data['broadcast_data'] = broadcast_data
    
    try:
        await update.message.delete()
    except:
        pass
    
    await update.message.reply_text("✅ Текст обновлён.", parse_mode="HTML")
    await show_broadcast_menu(update, context)
    return STATE_BROADCAST_MENU


async def broadcast_edit_media_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start editing broadcast media"""
    query = update.callback_query
    await query.answer()
    
    text = "🖼️ Отправьте новое фото или видео:"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Назад", callback_data="broadcast_back_to_menu")]
    ])
    
    await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    return STATE_BROADCAST_EDITING_MEDIA


async def broadcast_edit_media_receive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive edited media for broadcast"""
    broadcast_data = context.user_data.get('broadcast_data', {})
    
    if update.message.photo:
        broadcast_data['photo_id'] = update.message.photo[-1].file_id
        broadcast_data['video_id'] = None  # Clear video if photo is sent
    elif update.message.video:
        broadcast_data['video_id'] = update.message.video.file_id
        broadcast_data['photo_id'] = None  # Clear photo if video is sent
    
    context.user_data['broadcast_data'] = broadcast_data
    
    try:
        await update.message.delete()
    except:
        pass
    
    await update.message.reply_text("✅ Медиа обновлено.", parse_mode="HTML")
    await show_broadcast_menu(update, context)
    return STATE_BROADCAST_MENU


async def broadcast_add_button_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start adding button - ask for button text"""
    query = update.callback_query
    await query.answer()
    
    text = "🔗 Введите текст для кнопки:"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Назад", callback_data="broadcast_back_to_menu")]
    ])
    
    await query.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    return STATE_BROADCAST_ADDING_BUTTON_TEXT


async def broadcast_add_button_text_receive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive button text and ask for URL"""
    broadcast_data = context.user_data.get('broadcast_data', {})
    broadcast_data['button_text'] = update.message.text
    context.user_data['broadcast_data'] = broadcast_data
    
    try:
        await update.message.delete()
    except:
        pass
    
    text = "🔗 Теперь введите URL-ссылку для кнопки (например, https://google.com):"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Назад", callback_data="broadcast_back_to_menu")]
    ])
    
    await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
    return STATE_BROADCAST_ADDING_BUTTON_URL


async def broadcast_add_button_url_receive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Receive button URL and complete button setup"""
    url = update.message.text.strip()
    
    if not url.startswith('http'):
        await update.message.reply_text(
            "❌ URL должен начинаться с http:// или https://. Попробуйте снова:",
            parse_mode="HTML"
        )
        return STATE_BROADCAST_ADDING_BUTTON_URL
    
    broadcast_data = context.user_data.get('broadcast_data', {})
    broadcast_data['button_url'] = url
    context.user_data['broadcast_data'] = broadcast_data
    
    try:
        await update.message.delete()
    except:
        pass
    
    await update.message.reply_text("✅ Кнопка добавлена.", parse_mode="HTML")
    await show_broadcast_menu(update, context)
    return STATE_BROADCAST_MENU


async def broadcast_delete_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Delete button from broadcast"""
    query = update.callback_query
    await query.answer()
    
    broadcast_data = context.user_data.get('broadcast_data', {})
    broadcast_data['button_text'] = None
    broadcast_data['button_url'] = None
    context.user_data['broadcast_data'] = broadcast_data
    
    await query.answer("✅ Кнопка удалена.", show_alert=True)
    await show_broadcast_menu(update, context)
    return STATE_BROADCAST_MENU


async def broadcast_preview(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show broadcast preview"""
    query = update.callback_query
    await query.answer()
    
    broadcast_data = context.user_data.get('broadcast_data', {})
    text = broadcast_data.get('text', '')
    photo_id = broadcast_data.get('photo_id')
    video_id = broadcast_data.get('video_id')
    button_text = broadcast_data.get('button_text')
    button_url = broadcast_data.get('button_url')
    
    # Create keyboard with button if exists
    kb = None
    if button_text and button_url:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(button_text, url=button_url)]
        ])
    
    # Send preview
    await query.message.reply_text("👀 <b>Предпросмотр:</b>", parse_mode="HTML")
    
    try:
        if photo_id:
            await context.bot.send_photo(
                query.from_user.id,
                photo_id,
                caption=text,
                reply_markup=kb,
                parse_mode="HTML"
            )
        elif video_id:
            await context.bot.send_video(
                query.from_user.id,
                video_id,
                caption=text,
                reply_markup=kb,
                parse_mode="HTML"
            )
        else:
            await context.bot.send_message(
                query.from_user.id,
                text,
                reply_markup=kb,
                parse_mode="HTML",
                disable_web_page_preview=True
            )
    except Exception as e:
        await query.message.reply_text(f"❌ Ошибка предпросмотра: {e}", parse_mode="HTML")
    
    return STATE_BROADCAST_MENU


async def broadcast_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send broadcast to all users"""
    query = update.callback_query
    await query.answer("✅ Рассылка запущена в фоновом режиме.", show_alert=True)
    
    await query.message.edit_text("⏳ Рассылка запущена... Отчет придет по завершению.", parse_mode="HTML")
    
    broadcast_data = context.user_data.get('broadcast_data', {})
    text = broadcast_data.get('text', '')
    photo_id = broadcast_data.get('photo_id')
    video_id = broadcast_data.get('video_id')
    button_text = broadcast_data.get('button_text')
    button_url = broadcast_data.get('button_url')
    
    # Create keyboard with button if exists
    kb = None
    if button_text and button_url:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(button_text, url=button_url)]
        ])
    
    # Get all users
    all_users = await db_manager.get_all_users()
    
    count = 0
    errors = 0
    
    for user in all_users:
        try:
            if photo_id:
                await context.bot.send_photo(
                    user.user_id,
                    photo_id,
                    caption=text,
                    reply_markup=kb,
                    parse_mode="HTML"
                )
            elif video_id:
                await context.bot.send_video(
                    user.user_id,
                    video_id,
                    caption=text,
                    reply_markup=kb,
                    parse_mode="HTML"
                )
            else:
                await context.bot.send_message(
                    user.user_id,
                    text,
                    reply_markup=kb,
                    parse_mode="HTML",
                    disable_web_page_preview=True
                )
            count += 1
        except Exception as e:
            logger.error(f"Broadcast error for user {user.user_id}: {e}")
            errors += 1
        
        await asyncio.sleep(0.05)  # Rate limiting
    
    # Clear broadcast data
    context.user_data.pop('broadcast_data', None)
    context.user_data.pop('admin_broadcast_mode', None)
    
    # Send report
    await context.bot.send_message(
        query.from_user.id,
        f"📢 <b>Рассылка завершена!</b>\n\n✅ Успешно: {count}\n❌ Ошибок: {errors}",
        parse_mode="HTML"
    )
    
    # Return to admin panel
    total_users = await db_manager.get_total_users_count()
    active_trades = await db_manager.get_active_trades_count()
    from datetime import datetime
    update_time = datetime.now().strftime('%d.%m.%Y %H:%M')
    
    admin_text = bot_texts.admin_panel_main.format(
        total_users=total_users,
        active_trades=active_trades,
        total_balance=0.0,
        update_time=update_time
    )
    
    await context.bot.send_message(
        query.from_user.id,
        admin_text,
        reply_markup=get_admin_main_keyboard(),
        parse_mode="HTML"
    )
    
    return STATE_ADMIN_PANEL


async def broadcast_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel broadcast"""
    query = update.callback_query
    await query.answer()
    
    # Clear broadcast data
    context.user_data.pop('broadcast_data', None)
    context.user_data.pop('admin_broadcast_mode', None)
    
    await query.message.edit_text(
        "❌ Рассылка отменена.",
        parse_mode="HTML"
    )
    
    # Return to admin panel
    total_users = await db_manager.get_total_users_count()
    active_trades = await db_manager.get_active_trades_count()
    from datetime import datetime
    update_time = datetime.now().strftime('%d.%m.%Y %H:%M')
    
    admin_text = bot_texts.admin_panel_main.format(
        total_users=total_users,
        active_trades=active_trades,
        total_balance=0.0,
        update_time=update_time
    )
    
    await query.message.reply_text(
        admin_text,
        reply_markup=get_admin_main_keyboard(),
        parse_mode="HTML"
    )
    
    return STATE_ADMIN_PANEL


async def broadcast_back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Go back to broadcast menu"""
    query = update.callback_query
    await query.answer()
    
    await show_broadcast_menu(update, context)
    return STATE_BROADCAST_MENU
