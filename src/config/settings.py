"""
Configuration Module - System Settings
Environment variables and core configuration
"""
import os
from pathlib import Path
from dotenv import load_dotenv
from dataclasses import dataclass
from typing import Tuple, List

# Load environment variables
load_dotenv()

# Base directory (project root)
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load .env from base directory if not already loaded
env_path = BASE_DIR / ".env"
if env_path.exists():
    load_dotenv(env_path)


@dataclass(frozen=True)
class Settings:
    """Immutable system configuration from environment variables"""
    
    # Telegram Bot
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_ADMIN_IDS: tuple = tuple(
        int(id.strip()) for id in os.getenv("TELEGRAM_ADMIN_IDS", "0").split(",") if id.strip().isdigit()
    )
    
    @property
    def TELEGRAM_ADMIN_ID(self) -> int:
        """Get first admin ID for backwards compatibility"""
        return self.TELEGRAM_ADMIN_IDS[0] if self.TELEGRAM_ADMIN_IDS else 0
    
    def is_admin(self, user_id: int) -> bool:
        """Check if user is an admin"""
        return user_id in self.TELEGRAM_ADMIN_IDS
    
    # OpenAI / OpenRouter (required for AI analysis)
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o")
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    
    # Bybit API - optional, users will input their own keys
    BYBIT_TESTNET: bool = os.getenv("BYBIT_TESTNET", "True").lower() == "true"
    BYBIT_DEMO: bool = os.getenv("BYBIT_DEMO", "True").lower() == "true"
    BYBIT_API_KEY: str = os.getenv("BYBIT_API_KEY", "")
    BYBIT_API_SECRET: str = os.getenv("BYBIT_API_SECRET", "")
    BYBIT_DEMO_API_KEY: str = os.getenv("BYBIT_DEMO_API_KEY", "")
    BYBIT_DEMO_API_SECRET: str = os.getenv("BYBIT_DEMO_API_SECRET", "")
    
    # Trading defaults (from .env)
    DEFAULT_LEVERAGE: int = int(os.getenv("DEFAULT_LEVERAGE", "10"))
    MAX_LEVERAGE: int = int(os.getenv("MAX_LEVERAGE", "20"))
    TRADE_AMOUNT_USDT: float = float(os.getenv("TRADE_AMOUNT_USDT", "20.0"))
    MAX_OPEN_POSITIONS: int = int(os.getenv("MAX_OPEN_POSITIONS", "3"))
    DAILY_LOSS_LIMIT: float = float(os.getenv("DAILY_LOSS_LIMIT", "500"))
    
    # Scanner settings (from .env)
    SCAN_INTERVAL_MINUTES: float = float(os.getenv("SCAN_INTERVAL_MINUTES", "1.0"))
    TOP_PAIRS_COUNT: int = int(os.getenv("TOP_PAIRS_COUNT", "30"))
    MIN_VOLUME_USDT: float = float(os.getenv("MIN_VOLUME_USDT", "10000000"))  # 10M USDT min for real trading
    MAX_VOLUME_USDT: float = float(os.getenv("MAX_VOLUME_USDT", "500000000"))  # 500M USDT max
    MIN_PRICE_CHANGE_24H: float = float(os.getenv("MIN_PRICE_CHANGE_24H", "5.0"))
    
    # ТОП-30 монет по ликвидности (разрешены для торговли на реальном счете)
    # Обновлено на основе CoinMarketCap / Bybit (февраль 2025)
    # Только высоколиквидные активы с объемом > 100M USDT/сутки
    TOP_30_COINS: tuple = (
        # Топ-10 (самые ликвидные, объем > 500M USDT)
        "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT",
        "BNBUSDT", "PEPEUSDT", "SUIUSDT", "WLDUSDT", "TRXUSDT",
        # Топ-20 (высокая ликвидность, объем > 200M USDT)
        "ADAUSDT", "AVAXUSDT", "LINKUSDT", "NEARUSDT", "ARBUSDT",
        "TONUSDT", "APTUSDT", "OPUSDT", "MATICUSDT", "LTCUSDT",
        # Топ-30 (хорошая ликвидность, объем > 100M USDT)
        "ATOMUSDT", "ETCUSDT", "FILUSDT", "INJUSDT", "HBARUSDT",
        "TIAUSDT", "TAOUSDT", "RENDERUSDT", "WIFUSDT", "BONKUSDT"
    )
    
    # Минимальный объем торгов для реального счета (100M USDT для безопасности)
    MIN_REAL_VOLUME_USDT: float = float(os.getenv("MIN_REAL_VOLUME_USDT", "100000000"))  # 100M USDT
    
    # Настройки для малых балансов (до 20 USDT)
    SMALL_BALANCE_THRESHOLD: float = float(os.getenv("SMALL_BALANCE_THRESHOLD", "20.0"))  # USDT
    SMALL_BALANCE_MIN_LEVERAGE: int = int(os.getenv("SMALL_BALANCE_MIN_LEVERAGE", "3"))  # Минимальное плечо
    SMALL_BALANCE_MAX_LEVERAGE: int = int(os.getenv("SMALL_BALANCE_MAX_LEVERAGE", "5"))  # Максимальное плечо
    
    # Минимальные требования для входа в сделку
    MIN_ATR_PERCENT: float = float(os.getenv("MIN_ATR_PERCENT", "0.5"))  # Минимальная волатильность
    MAX_ATR_PERCENT: float = float(os.getenv("MAX_ATR_PERCENT", "8.0"))  # Максимальная волатильность
    MIN_RSI_EXTREME: float = float(os.getenv("MIN_RSI_EXTREME", "30.0"))  # RSI для LONG
    MAX_RSI_EXTREME: float = float(os.getenv("MAX_RSI_EXTREME", "70.0"))  # RSI для SHORT
    
    # AI settings (from .env)
    MIN_CONFIDENCE_SCORE: float = float(os.getenv("MIN_CONFIDENCE_SCORE", "75.0"))
    
    # Database path - will be set dynamically
    _db_path: str = ""
    
    @classmethod
    def get_database_path(cls) -> str:
        """Get database path - always returns absolute path"""
        import os
        if cls._db_path:
            return cls._db_path
        
        # BASE_DIR is already an absolute path (Path.resolve())
        base_dir = str(BASE_DIR)
        
        # Check if DATABASE_PATH is set in .env
        env_path = os.getenv("DATABASE_PATH")
        if env_path:
            # If path is relative, make it absolute relative to BASE_DIR
            if not os.path.isabs(env_path):
                cls._db_path = os.path.abspath(os.path.join(base_dir, env_path))
            else:
                cls._db_path = env_path
        else:
            # Default: database in project root
            cls._db_path = os.path.abspath(os.path.join(base_dir, "trading_data.db"))
        return cls._db_path
    
    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    
    # CryptoPay
    CRYPTOPAY_TOKEN: str = os.getenv("CRYPTOPAY_TOKEN", "")
    
    # TonAPI
    TONAPI_KEY: str = os.getenv("TONAPI_KEY", "")
    
    # Profit Notifications Channel
    PROFIT_CHANNEL_ID: str = os.getenv("PROFIT_CHANNEL_ID", "")
    PROFIT_IMAGE_ENABLED: bool = os.getenv("PROFIT_IMAGE_ENABLED", "True").lower() == "true"
    
    @classmethod
    def validate(cls) -> Tuple[bool, List[str]]:
        """Validate required configuration fields"""
        errors = []
        
        if not cls.TELEGRAM_BOT_TOKEN:
            errors.append("TELEGRAM_BOT_TOKEN is required")
        if not cls.OPENAI_API_KEY:
            errors.append("OPENAI_API_KEY is required")
        
        return len(errors) == 0, errors
    
    @classmethod
    def get_trading_mode(cls) -> str:
        """Get current trading mode as string"""
        if cls.BYBIT_DEMO:
            return "DEMO"
        elif cls.BYBIT_TESTNET:
            return "TESTNET"
        else:
            return "MAINNET"


# Singleton instance
settings = Settings()
