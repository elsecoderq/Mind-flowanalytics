"""
AI-Trading System - Main Entry Point
Modular trading bot with AI-powered market analysis
"""
import asyncio
import logging
from datetime import datetime

from telegram.ext import Application, CommandHandler, MessageHandler, ConversationHandler, CallbackQueryHandler, filters

from .config import settings, Settings
from .database import db_manager
from .ai import ai_analyzer
from .services import market_scanner, task_scheduler
from .bot import (
    start_command, stats_command, auto_trading_command,
    leverage_selected, position_type_selected, confirm_trading, handle_trading_toggle,
    trading_mode_selected,
    panic_close, back_to_menu, handle_text_message, error_handler,
    registration_start, registration_demo_key, registration_demo_secret,
    registration_real_key, registration_real_secret,
    settings_callback, settings_add_demo_key, settings_add_demo_secret,
    settings_add_real_key, settings_add_real_secret,
    admin_command, admin_callback, admin_broadcast_message,
    handle_admin_give_subscription_username, handle_admin_give_subscription_select,
    handle_admin_edit_tops_username, handle_admin_edit_tops_pnl_amount,
    ai_recommendation, ai_coin_callback,
    STATE_MAIN_MENU, STATE_TRADING_MODE_SELECT, STATE_LEVERAGE_SELECT, STATE_POSITION_TYPE_SELECT, STATE_CONFIRM_TRADING, STATE_AUTO_TRADING_ACTIVE,
    STATE_REGISTRATION_START, STATE_REGISTRATION_DEMO_KEY, STATE_REGISTRATION_DEMO_SECRET,
    STATE_REGISTRATION_REAL_KEY, STATE_REGISTRATION_REAL_SECRET,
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
from .bot.broadcast import (
    broadcast_start, broadcast_receive_post, broadcast_edit_text_start,
    broadcast_edit_text_receive, broadcast_edit_media_start, broadcast_edit_media_receive,
    broadcast_add_button_start, broadcast_add_button_text_receive, broadcast_add_button_url_receive,
    broadcast_delete_button, broadcast_preview, broadcast_send, broadcast_cancel,
    broadcast_back_to_menu
)
from .bot.ref_system import (
    referral_system_command, 
    referral_callback_handler, 
    handle_withdraw_address_input,
    admin_withdrawals_command,
    handle_admin_withdraw_callback
)
from .bot.packages import packages_command, packages_callback_handler
from .bot.profile import profile_command
from .utils import setup_logging

# Setup logging
setup_logging()
logger = logging.getLogger(__name__)


async def post_init(application: Application):
    """Post-initialization after bot startup"""
    logger.info("Initializing bot...")
    
    # Explicitly initialize database before anything else
    from .database import db_manager
    from .config.settings import Settings, BASE_DIR
    logger.info(f"BASE_DIR: {BASE_DIR}")
    logger.info(f"Database path: {Settings.get_database_path()}")
    
    # Force database initialization by accessing any method
    # This triggers DatabaseManagerProxy to create the real instance
    _ = db_manager.db_path  # This triggers initialization
    logger.info("Database initialized explicitly")
    
    # Set bot instance for payment notifications
    from .bot.packages import set_bot_instance
    set_bot_instance(application.bot)
    
    # Load saved settings
    demo_set = await db_manager.get_setting("demo_mode")
    market_scanner.demo_mode = (demo_set == "1")
    
    trading_set = await db_manager.get_setting("trading_enabled")
    market_scanner.trading_enabled = (trading_set == "1")
    
    logger.info(f"Settings loaded: Demo={market_scanner.demo_mode}, Trading={market_scanner.trading_enabled}")
    
    # Initialize AI analyzer
    ai_analyzer.initialize()
    
    # Setup scheduler (but don't start it - user must enable trading manually)
    task_scheduler.setup(bot=application.bot)
    
    # Initialize CryptoBot payment if token is provided
    from .config.settings import settings
    logger.info(f"CRYPTOPAY_TOKEN present: {bool(settings.CRYPTOPAY_TOKEN)}")
    if settings.CRYPTOPAY_TOKEN:
        from .services.payment import init_crypto_payment, get_crypto_payment
        from .bot.packages import payment_success_callback
        
        cryptobot = init_crypto_payment(settings.CRYPTOPAY_TOKEN)
        logger.info(f"CryptoBot instance created: {cryptobot is not None}")
        cryptobot.register_callback(payment_success_callback)
        logger.info("Callback registered")
        cryptobot.start_monitoring()
        logger.info("🚀 CryptoBot payment monitoring started!")
    else:
        logger.warning("CRYPTOPAY_TOKEN is not set - CryptoBot payments disabled")
    
    # Initialize TonKeeper payment (always available)
    from .services.tonkeeper import init_tonkeeper_payment, get_tonkeeper_payment
    
    tonapi_key = settings.TONAPI_KEY if hasattr(settings, 'TONAPI_KEY') else ""
    tonkeeper = init_tonkeeper_payment(tonapi_key)
    tonkeeper.register_callback(payment_success_callback)
    tonkeeper.start_monitoring(application.bot)
    logger.info("TonKeeper payment monitoring started")
    
    # Cleanup stale positions
    await cleanup_stale_positions()
    
    logger.info("Bot initialized successfully (cold start - no auto-trading)")


async def cleanup_stale_positions():
    """Cleanup stale positions on startup"""
    try:
        exchange_positions = await market_scanner.market.get_positions()
        exchange_symbols = {p.symbol for p in exchange_positions}
        open_trades = await db_manager.get_open_trades()
        
        for trade in open_trades:
            if trade.symbol not in exchange_symbols:
                await db_manager.update_trade(
                    trade.id,
                    status="unknown",
                    close_time=datetime.now().isoformat()
                )
                logger.info(f"Marked {trade.symbol} as unknown")
        
        logger.info("Startup cleanup complete")
    
    except Exception as e:
        logger.error(f"Error during startup cleanup: {e}")


def create_application() -> Application:
    """Create and configure bot application"""
    
    # Create application
    application = (
        Application.builder()
        .token(settings.TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .build()
    )
    
    # Add command handlers
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("panic", panic_close))
    application.add_handler(CommandHandler("menu", back_to_menu))
    application.add_handler(CommandHandler("admin", admin_command))
    application.add_handler(CommandHandler("withdrawals", admin_withdrawals_command))
    
    # Add message handler for referral system button
    application.add_handler(MessageHandler(filters.Regex("^🎁 Реферальная система$"), referral_system_command))
    
    # Add message handler for packages button
    application.add_handler(MessageHandler(filters.Regex("^📦 Пакеты$"), packages_command))
    
    # Add message handler for profile button
    application.add_handler(MessageHandler(filters.Regex("^👤 Профиль$"), profile_command))
    
    # Add callback query handler for settings (BEFORE conversation handlers)
    # This ensures callback queries are handled regardless of conversation state
    application.add_handler(CallbackQueryHandler(settings_callback, pattern="^(add_demo_api|add_real_api|delete_demo_api|delete_real_api|settings_back|switch_to_demo|switch_to_real)$"))
    
    # Add callback query handler for subscription selection (give subscription) - MUST BE BEFORE admin_callback
    application.add_handler(CallbackQueryHandler(
        handle_admin_give_subscription_select,
        pattern="^(sub_give_.+|admin_back)$"
    ))
    
    # Add callback query handler for balance operations (give balance) - MUST BE BEFORE admin_callback
    from .bot.balance_user import (
    handle_admin_give_balance_username,
    handle_admin_balance_type_select,
    handle_admin_balance_confirm,
    handle_admin_balance_amount_input
)
    application.add_handler(CallbackQueryHandler(
        handle_admin_balance_type_select,
        pattern="^(balance_type_.+|balance_cancel)$"
    ))
    application.add_handler(CallbackQueryHandler(
        handle_admin_balance_confirm,
        pattern="^balance_confirm$"
    ))
    
    # Note: handle_admin_give_subscription_username is handled in registration_handler 
    # ConversationHandler with STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME state
    
    # Add callback query handler for admin panel (exclude admin_broadcast - it's handled by ConversationHandler)
    application.add_handler(CallbackQueryHandler(admin_callback, pattern="^admin_(?!broadcast)"))
    
    # Add callback query handler for auto-profit interval selection
    application.add_handler(CallbackQueryHandler(
        admin_callback,
        pattern="^auto_profit_interval_|^auto_profit_disable$"
    ))
    
    # Add callback query handler for packages
    application.add_handler(CallbackQueryHandler(
        packages_callback_handler,
        pattern="^(package_|pay_|check_)"
    ))
    
    # Add callback query handler for AI coin analysis
    application.add_handler(CallbackQueryHandler(
        ai_coin_callback,
        pattern="^ai_analyze_.+$|^ai_back$"
    ))
    
    # Add callback query handler for referral system
    application.add_handler(CallbackQueryHandler(
        referral_callback_handler,
        pattern="^ref_"
    ))
    
    # Admin withdrawal management
    application.add_handler(CallbackQueryHandler(
        handle_admin_withdraw_callback,
        pattern="^admin_withdraw_"
    ))
    
    # Add single conversation handler for all states (registration, settings, auto-trading)
    main_handler = ConversationHandler(
        entry_points=[
            CommandHandler("start", start_command),
            # Broadcast entry point - admin_broadcast callback starts the broadcast flow
            CallbackQueryHandler(broadcast_start, pattern="^admin_broadcast$"),
            # Note: "🚀 Авто-трейдинг" is handled via handle_text_message in STATE_MAIN_MENU
            # to avoid conflict with entry_points
        ],
        states={
            # Registration states
            STATE_REGISTRATION_START: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, registration_start)
            ],
            STATE_REGISTRATION_DEMO_KEY: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, registration_demo_key)
            ],
            STATE_REGISTRATION_DEMO_SECRET: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, registration_demo_secret)
            ],
            STATE_REGISTRATION_REAL_KEY: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, registration_real_key)
            ],
            STATE_REGISTRATION_REAL_SECRET: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, registration_real_secret)
            ],
            # Main menu - handles "🚀 Авто-трейдинг" button
            STATE_MAIN_MENU: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)
            ],
            # Settings states
            STATE_SETTINGS_ADD_DEMO_KEY: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, settings_add_demo_key)
            ],
            STATE_SETTINGS_ADD_DEMO_SECRET: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, settings_add_demo_secret)
            ],
            STATE_SETTINGS_ADD_REAL_KEY: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, settings_add_real_key)
            ],
            STATE_SETTINGS_ADD_REAL_SECRET: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, settings_add_real_secret)
            ],
            # Auto-trading states
            STATE_TRADING_MODE_SELECT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, trading_mode_selected)
            ],
            STATE_LEVERAGE_SELECT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, leverage_selected)
            ],
            STATE_POSITION_TYPE_SELECT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, position_type_selected)
            ],
            STATE_CONFIRM_TRADING: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, confirm_trading)
            ],
            STATE_AUTO_TRADING_ACTIVE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_trading_toggle)
            ],
            STATE_DEPOSIT_AMOUNT_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)
            ],
            # Admin states
            STATE_ADMIN_PANEL: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message),
                # Handle admin_broadcast callback from admin panel
                CallbackQueryHandler(broadcast_start, pattern="^admin_broadcast$")
            ],
            STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)
            ],
            STATE_ADMIN_GIVE_BALANCE_USERNAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_admin_give_balance_username)
            ],
            STATE_ADMIN_GIVE_BALANCE_AMOUNT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_admin_balance_amount_input)
            ],
            # Withdrawal states
            STATE_WAITING_WITHDRAW_ADDRESS: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_withdraw_address_input)
            ],
            STATE_CONFIRM_WITHDRAW: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_withdraw_address_input)
            ],
            # Generate profit states
            STATE_ADMIN_GENERATE_PROFIT_USERNAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)
            ],
            STATE_ADMIN_GENERATE_PROFIT_AMOUNT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)
            ],
            # Edit tops (PnL) states
            STATE_ADMIN_EDIT_TOPS_SELECT_USER: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)
            ],
            STATE_ADMIN_EDIT_TOPS_PNL_AMOUNT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)
            ],
            # Broadcast constructor states
            STATE_BROADCAST_WAITING_POST: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, broadcast_receive_post),
                MessageHandler(filters.PHOTO, broadcast_receive_post),
                MessageHandler(filters.VIDEO, broadcast_receive_post),
                # Handle "Cancel" button to return to admin panel
                CallbackQueryHandler(broadcast_cancel, pattern="^broadcast_cancel$")
            ],
            STATE_BROADCAST_MENU: [
                CallbackQueryHandler(broadcast_edit_text_start, pattern="^broadcast_edit_text$"),
                CallbackQueryHandler(broadcast_edit_media_start, pattern="^broadcast_edit_media$"),
                CallbackQueryHandler(broadcast_add_button_start, pattern="^broadcast_add_button$"),
                CallbackQueryHandler(broadcast_delete_button, pattern="^broadcast_delete_button$"),
                CallbackQueryHandler(broadcast_preview, pattern="^broadcast_preview$"),
                CallbackQueryHandler(broadcast_send, pattern="^broadcast_send$"),
                CallbackQueryHandler(broadcast_cancel, pattern="^broadcast_cancel$"),
                CallbackQueryHandler(broadcast_back_to_menu, pattern="^broadcast_back_to_menu$"),
            ],
            STATE_BROADCAST_EDITING_TEXT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, broadcast_edit_text_receive)
            ],
            STATE_BROADCAST_EDITING_MEDIA: [
                MessageHandler(filters.PHOTO, broadcast_edit_media_receive),
                MessageHandler(filters.VIDEO, broadcast_edit_media_receive)
            ],
            STATE_BROADCAST_ADDING_BUTTON_TEXT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, broadcast_add_button_text_receive)
            ],
            STATE_BROADCAST_ADDING_BUTTON_URL: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, broadcast_add_button_url_receive)
            ],
        },
        fallbacks=[
            CommandHandler("start", start_command),
            MessageHandler(filters.Regex("^🔙 Назад"), back_to_menu)
        ]
    )
    
    application.add_handler(main_handler)
    
    # Add error handler
    application.add_error_handler(error_handler)
    
    return application


def main():
    """Main entry point"""
    # Validate configuration
    valid, errors = Settings.validate()
    if not valid:
        logger.error(f"Configuration errors: {errors}")
        return
    
    logger.info("Starting AI-Trading System v2.0...")
    
    # Create and run application
    application = create_application()
    
    application.run_polling(
        allowed_updates=["message", "callback_query"],
        drop_pending_updates=True
    )


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.critical(f"Unexpected error: {e}")
