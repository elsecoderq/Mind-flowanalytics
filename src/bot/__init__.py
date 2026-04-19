"""
Bot Package - Telegram bot handlers and utilities
"""
from .keyboards import (
    MAIN_KEYBOARD, MAIN_KEYBOARD_NO_SUB, get_main_keyboard, BACK_KEYBOARD, LEVERAGE_KEYBOARD, POSITION_TYPE_KEYBOARD,
    CONFIRM_TRADING_KEYBOARD, TRADING_TOGGLE_KEYBOARD, DEMO_KEYBOARD,
    TRADING_MODE_KEYBOARD, get_deposit_amount_keyboard,
    get_settings_inline_keyboard, get_back_inline_keyboard,
    get_admin_main_keyboard, get_admin_users_keyboard, get_admin_back_keyboard,
    get_admin_broadcast_keyboard, get_packages_keyboard, get_package_confirm_keyboard,
    get_subscription_type_keyboard
)
from .states import (
    BotState, STATE_MAIN_MENU, STATE_TRADING_MODE_SELECT, STATE_LEVERAGE_SELECT, STATE_POSITION_TYPE_SELECT, STATE_CONFIRM_TRADING, STATE_AUTO_TRADING_ACTIVE,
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
from .handlers import (
    start_command, stats_command, auto_trading_command,
    leverage_selected, position_type_selected, confirm_trading, handle_trading_toggle,
    trading_mode_selected,
    panic_close, demo_trading_command, handle_demo_toggle,
    back_to_menu, handle_text_message, ai_recommendation, ai_coin_callback, error_handler,
    registration_start, registration_demo_key, registration_demo_secret,
    registration_real_key, registration_real_secret,
    settings_callback, settings_add_demo_key, settings_add_demo_secret,
    settings_add_real_key, settings_add_real_secret,
    admin_command, admin_callback, admin_broadcast_message,
    handle_admin_give_subscription_username, handle_admin_give_subscription_select,
    handle_admin_edit_tops_username, handle_admin_edit_tops_pnl_amount
)
from .middlewares import admin_only_middleware, logging_middleware

__all__ = [
    'MAIN_KEYBOARD', 'MAIN_KEYBOARD_NO_SUB', 'get_main_keyboard', 'BACK_KEYBOARD', 'LEVERAGE_KEYBOARD', 'POSITION_TYPE_KEYBOARD',
    'CONFIRM_TRADING_KEYBOARD', 'TRADING_TOGGLE_KEYBOARD', 'DEMO_KEYBOARD',
    'TRADING_MODE_KEYBOARD', 'get_deposit_amount_keyboard',
    'get_settings_inline_keyboard', 'get_back_inline_keyboard',
    'get_admin_main_keyboard', 'get_admin_users_keyboard', 'get_admin_back_keyboard',
    'get_admin_broadcast_keyboard', 'get_packages_keyboard', 'get_package_confirm_keyboard',
    'get_subscription_type_keyboard',
    'BotState', 'STATE_MAIN_MENU', 'STATE_TRADING_MODE_SELECT', 'STATE_LEVERAGE_SELECT', 'STATE_POSITION_TYPE_SELECT',
    'STATE_CONFIRM_TRADING', 'STATE_AUTO_TRADING_ACTIVE',
    'STATE_REGISTRATION_START', 'STATE_REGISTRATION_DEMO_KEY', 'STATE_REGISTRATION_DEMO_SECRET',
    'STATE_REGISTRATION_REAL_KEY', 'STATE_REGISTRATION_REAL_SECRET',
    'STATE_SETTINGS_ADD_DEMO_KEY', 'STATE_SETTINGS_ADD_DEMO_SECRET',
    'STATE_SETTINGS_ADD_REAL_KEY', 'STATE_SETTINGS_ADD_REAL_SECRET',
    'STATE_ADMIN_PANEL', 'STATE_ADMIN_USERS', 'STATE_ADMIN_BROADCAST', 'STATE_ADMIN_STATS',
    'STATE_DEPOSIT_AMOUNT_INPUT', 'STATE_ADMIN_GIVE_SUBSCRIPTION_USERNAME', 'STATE_ADMIN_GIVE_SUBSCRIPTION_SELECT',
    'STATE_ADMIN_GIVE_BALANCE_USERNAME', 'STATE_ADMIN_GIVE_BALANCE_AMOUNT',
    'STATE_WAITING_WITHDRAW_ADDRESS', 'STATE_CONFIRM_WITHDRAW',
    'STATE_ADMIN_GENERATE_PROFIT_USERNAME', 'STATE_ADMIN_GENERATE_PROFIT_AMOUNT',
    'STATE_ADMIN_EDIT_TOPS_SELECT_USER', 'STATE_ADMIN_EDIT_TOPS_PNL_AMOUNT',
    'STATE_BROADCAST_WAITING_POST', 'STATE_BROADCAST_MENU',
    'STATE_BROADCAST_EDITING_TEXT', 'STATE_BROADCAST_EDITING_MEDIA',
    'STATE_BROADCAST_ADDING_BUTTON_TEXT', 'STATE_BROADCAST_ADDING_BUTTON_URL',
    'start_command', 'stats_command', 'auto_trading_command',
    'leverage_selected', 'position_type_selected', 'confirm_trading', 'handle_trading_toggle',
    'trading_mode_selected',
    'panic_close', 'demo_trading_command', 'handle_demo_toggle',
    'back_to_menu', 'handle_text_message', 'ai_recommendation', 'ai_coin_callback', 'error_handler',
    'registration_start', 'registration_demo_key', 'registration_demo_secret',
    'registration_real_key', 'registration_real_secret',
    'settings_callback', 'settings_add_demo_key', 'settings_add_demo_secret',
    'settings_add_real_key', 'settings_add_real_secret',
    'admin_command', 'admin_callback', 'admin_broadcast_message',
    'handle_admin_give_subscription_username', 'handle_admin_give_subscription_select',
    'handle_admin_edit_tops_username', 'handle_admin_edit_tops_pnl_amount',
    'admin_only_middleware', 'logging_middleware'
]
