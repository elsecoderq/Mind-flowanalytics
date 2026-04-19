"""
Bot Middlewares - Custom middleware for Telegram bot
"""
import logging
from telegram import Update
from telegram.ext import ContextTypes

from ..config import settings

logger = logging.getLogger(__name__)


async def admin_only_middleware(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Middleware to check if user is admin"""
    user_id = update.effective_user.id
    
    if not settings.is_admin(user_id):
        logger.warning(f"Unauthorized access attempt from user {user_id}")
        await update.message.reply_text("⛔ Доступ запрещен.")
        return False
    
    return True


async def logging_middleware(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Middleware to log all messages"""
    user = update.effective_user
    message = update.message
    
    if message:
        logger.debug(f"Message from {user.id} ({user.username}): {message.text}")
    
    return True
