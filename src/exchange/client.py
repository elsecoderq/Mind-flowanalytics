"""
Bybit API Client - Regular class for API connections
"""
import asyncio
import logging
from typing import Optional, Set

from pybit.unified_trading import HTTP

from ..config import settings

logger = logging.getLogger(__name__)


class BybitClient:
    """Bybit API client - can be instantiated as needed"""
    
    def __init__(self):
        self.session: Optional[HTTP] = None
        self.demo_mode: bool = False
        self._spot_symbols: Set[str] = set()
        self._spot_loaded: bool = False
        self._initialized: bool = False
    
    async def initialize_with_keys(self, api_key: str, api_secret: str, demo_mode: bool = False) -> bool:
        """Initialize Bybit session with provided keys"""
        return await self._init_session(api_key, api_secret, demo_mode)
    
    async def initialize_from_env(self, demo_mode: bool = False) -> bool:
        """Initialize Bybit session with .env keys (for background tasks)"""
        api_key = settings.BYBIT_API_KEY
        api_secret = settings.BYBIT_API_SECRET
        
        if not api_key or not api_secret:
            logger.warning("No Bybit API keys in .env - initializing without keys for public data")
            return await self.initialize_public()
        
        return await self._init_session(api_key, api_secret, demo_mode)
    
    async def initialize_public(self) -> bool:
        """Initialize Bybit session without API keys for public data (tickers, etc.)"""
        try:
            logger.info("Initializing Bybit client for public data (no API keys)")
            
            # Create session without API keys - works for public endpoints
            self.session = HTTP(
                testnet=False,
                demo=False
            )
            
            # Test connection with a simple public request
            response = await asyncio.to_thread(
                self.session.get_tickers,
                category="spot"
            )
            
            if response.get("retCode") == 0:
                self._initialized = True
                logger.info("Bybit public client initialized successfully")
                
                # Cache spot symbols
                await self._cache_spot_symbols()
                return True
            else:
                logger.error(f"Bybit API error: {response.get('retMsg')}, Code: {response.get('retCode')}")
                return False
        
        except Exception as e:
            logger.error(f"Failed to initialize Bybit public client: {e}")
            self._initialized = False
            return False
    
    async def _init_session(self, api_key: str, api_secret: str, demo_mode: bool) -> bool:
        """Internal method to initialize session"""
        try:
            self.demo_mode = demo_mode
            
            logger.info(f"Initializing Bybit client - Demo: {demo_mode}, Key length: {len(api_key) if api_key else 0}")
            
            # For Demo trading: demo=True, testnet doesn't matter
            # For Real trading: demo=False, testnet=False (always use mainnet for real money)
            self.session = HTTP(
                api_key=api_key,
                api_secret=api_secret,
                testnet=False,  # Never use testnet for actual trading
                demo=self.demo_mode,  # True for Demo, False for Real
                recv_window=60000
            )
            
            # Test connection
            response = await asyncio.to_thread(
                self.session.get_wallet_balance,
                accountType="UNIFIED",
                coin="USDT"
            )
            
            if response.get("retCode") == 0:
                self._initialized = True
                mode = "DEMO" if self.demo_mode else "REAL"
                logger.info(f"Bybit client initialized successfully (mode: {mode})")
                
                # Cache spot symbols
                await self._cache_spot_symbols()
                return True
            else:
                logger.error(f"Bybit API error: {response.get('retMsg')}, Code: {response.get('retCode')}")
                return False
        
        except Exception as e:
            logger.error(f"Failed to initialize Bybit client: {e}")
            self._initialized = False
            return False
    
    async def _cache_spot_symbols(self):
        """Cache all available Spot symbols"""
        try:
            response = await asyncio.to_thread(
                self.session.get_instruments_info,
                category="spot"
            )
            
            if response.get("retCode") == 0:
                instruments = response.get("result", {}).get("list", [])
                self._spot_symbols = {
                    inst.get("symbol") for inst in instruments
                    if inst.get("symbol", "").endswith("USDT")
                }
                self._spot_loaded = True
                logger.info(f"Cached {len(self._spot_symbols)} Spot symbols")
        
        except Exception as e:
            logger.warning(f"Error caching Spot symbols: {e}")
    
    def is_spot_available(self, futures_symbol: str) -> bool:
        """Check if Spot pair exists for futures symbol"""
        if not self._spot_loaded:
            return True
        
        from .market import format_spot_symbol
        spot_symbol = format_spot_symbol(futures_symbol)
        return spot_symbol in self._spot_symbols
    
    def get_session(self) -> HTTP:
        """Get current session"""
        return self.session
    
    @property
    def is_initialized(self) -> bool:
        """Check if client is initialized"""
        return self._initialized
