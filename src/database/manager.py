"""
Database Manager - SQLite operations with Singleton pattern
"""
import asyncio
import aiosqlite
import sqlite3
import logging
from datetime import datetime
from typing import Optional, List, Dict

from .models import Trade, PerformanceMetrics, UserAPIKeys
from ..config import settings

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Async database manager with Singleton pattern"""
    
    _instance = None
    _lock = asyncio.Lock()
    
    def __new__(cls, db_path: str = None):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self, db_path: str = None):
        if self._initialized:
            return
        
        # Lazy initialization - get path from settings only when needed
        if db_path:
            self.db_path = db_path
        else:
            # Import here to avoid circular import and ensure .env is loaded
            from ..config import settings
            self.db_path = settings.get_database_path()
        
        # Ensure directory exists
        import os
        db_dir = os.path.dirname(self.db_path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)
            logger.info(f"Created database directory: {db_dir}")
        
        self._async_lock = asyncio.Lock()
        self._init_db()
        self._initialized = True
    
    def _init_db(self):
        """Initialize database schema"""
        import os
        logger.info(f"Initializing database at: {self.db_path}")
        logger.info(f"Database file exists: {os.path.exists(self.db_path)}")
        logger.info(f"Database directory: {os.path.dirname(self.db_path) or 'current directory'}")
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Create trades table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                leverage INTEGER DEFAULT 1,
                entry_price REAL NOT NULL,
                exit_price REAL DEFAULT 0,
                quantity REAL NOT NULL,
                pnl REAL DEFAULT 0,
                pnl_percentage REAL DEFAULT 0,
                status TEXT DEFAULT 'open',
                open_time TEXT NOT NULL,
                close_time TEXT,
                confidence_score REAL DEFAULT 0,
                ai_reasoning TEXT,
                is_demo INTEGER DEFAULT 1,
                user_id INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Add is_demo column if not exists
        try:
            cursor.execute('ALTER TABLE trades ADD COLUMN is_demo INTEGER DEFAULT 1')
        except sqlite3.OperationalError:
            pass
        
        # Add user_id column to trades table if not exists
        try:
            cursor.execute('ALTER TABLE trades ADD COLUMN user_id INTEGER DEFAULT 0')
        except sqlite3.OperationalError:
            pass
        
        # Create balance history table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS balance_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                balance REAL NOT NULL,
                timestamp TEXT NOT NULL,
                source TEXT DEFAULT 'bybit'
            )
        ''')
        
        # Create settings table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Create user_api_keys table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_api_keys (
                user_id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                real_api_key TEXT DEFAULT '',
                real_api_secret TEXT DEFAULT '',
                demo_api_key TEXT DEFAULT '',
                demo_api_secret TEXT DEFAULT '',
                is_registered INTEGER DEFAULT 0,
                demo_mode INTEGER DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Add username column if not exists
        try:
            cursor.execute('ALTER TABLE user_api_keys ADD COLUMN username TEXT DEFAULT \'\'')
        except sqlite3.OperationalError:
            pass
        
        # Add deposit_amount column if not exists
        try:
            cursor.execute('ALTER TABLE user_api_keys ADD COLUMN deposit_amount REAL DEFAULT 0.0')
        except sqlite3.OperationalError:
            pass
        
        # Add subscription columns if not exists
        try:
            cursor.execute('ALTER TABLE user_api_keys ADD COLUMN subscription_end TEXT DEFAULT NULL')
        except sqlite3.OperationalError:
            pass
        
        try:
            cursor.execute('ALTER TABLE user_api_keys ADD COLUMN subscription_type TEXT DEFAULT NULL')
        except sqlite3.OperationalError:
            pass
        
        # Add hide_from_leaderboard column if not exists
        try:
            cursor.execute('ALTER TABLE user_api_keys ADD COLUMN hide_from_leaderboard INTEGER DEFAULT 0')
        except sqlite3.OperationalError:
            pass
        
        # Create referrals table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS referrals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER NOT NULL,
                referral_id INTEGER NOT NULL UNIQUE,
                referral_username TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (referrer_id) REFERENCES user_api_keys(user_id),
                FOREIGN KEY (referral_id) REFERENCES user_api_keys(user_id)
            )
        ''')
        
        # Create referral_balances table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS referral_balances (
                user_id INTEGER PRIMARY KEY,
                balance REAL DEFAULT 0.0,
                total_earned REAL DEFAULT 0.0,
                total_withdrawn REAL DEFAULT 0.0,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES user_api_keys(user_id)
            )
        ''')
        
        # Create referral_transactions table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS referral_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER NOT NULL,
                referral_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                package_name TEXT DEFAULT '',
                package_price_usd REAL DEFAULT 0.0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (referrer_id) REFERENCES user_api_keys(user_id),
                FOREIGN KEY (referral_id) REFERENCES user_api_keys(user_id)
            )
        ''')
        
        # Create referral_withdrawals table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS referral_withdrawals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                status TEXT DEFAULT 'pending',
                wallet_address TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                processed_at TEXT,
                FOREIGN KEY (user_id) REFERENCES user_api_keys(user_id)
            )
        ''')
        
        conn.commit()
        conn.close()
        logger.info("Database initialized successfully")
    
    async def add_trade(self, trade: Trade, user_id: int = 0) -> int:
        """Add a new trade to database"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute('''
                    INSERT INTO trades (symbol, side, leverage, entry_price, exit_price, 
                                       quantity, pnl, pnl_percentage, status, open_time, 
                                       close_time, confidence_score, ai_reasoning, is_demo, user_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    trade.symbol, trade.side, trade.leverage, trade.entry_price,
                    trade.exit_price, trade.quantity, trade.pnl, trade.pnl_percentage,
                    trade.status, trade.open_time, trade.close_time,
                    trade.confidence_score, trade.ai_reasoning, 1 if trade.is_demo else 0,
                    user_id
                ))
                
                trade_id = cursor.lastrowid
                await conn.commit()
                
                logger.info(f"Trade added: {trade.symbol} {trade.side} ID={trade_id} user_id={user_id}")
                return trade_id
    
    async def update_trade(self, trade_id: int, **kwargs):
        """Update trade fields"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                set_clause = ', '.join([f"{k} = ?" for k in kwargs.keys()])
                values = list(kwargs.values()) + [trade_id]
                
                await conn.execute(f'UPDATE trades SET {set_clause} WHERE id = ?', values)
                await conn.commit()
    
    async def get_open_trades(self) -> List[Trade]:
        """Get all open trades"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute('SELECT * FROM trades WHERE status = "open"')
                rows = await cursor.fetchall()
                
                return [self._row_to_trade(tuple(row)) for row in rows]
    
    async def get_recent_trades(self, limit: int = 5, is_demo: bool = None) -> List[Trade]:
        """Get recent closed trades with optional is_demo filter"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                
                if is_demo is not None:
                    cursor = await conn.execute('''
                        SELECT * FROM trades 
                        WHERE status = "closed" AND is_demo = ?
                        ORDER BY close_time DESC 
                        LIMIT ?
                    ''', (1 if is_demo else 0, limit))
                else:
                    cursor = await conn.execute('''
                        SELECT * FROM trades 
                        WHERE status = "closed" 
                        ORDER BY close_time DESC 
                        LIMIT ?
                    ''', (limit,))
                
                rows = await cursor.fetchall()
                return [self._row_to_trade(tuple(row)) for row in rows]
    
    async def get_trades_by_period(self, hours: int = None, days: int = None) -> List[Trade]:
        """Get trades by time period"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                
                if hours:
                    time_filter = f"open_time >= datetime('now', '-{hours} hours')"
                elif days:
                    time_filter = f"open_time >= datetime('now', '-{days} days')"
                else:
                    time_filter = "1=1"
                
                cursor = await conn.execute(
                    f'SELECT * FROM trades WHERE status = "closed" AND {time_filter}'
                )
                rows = await cursor.fetchall()
                return [self._row_to_trade(tuple(row)) for row in rows]
    
    async def get_user_trades(self, user_id: int, limit: int = 100) -> List[Trade]:
        """Get all trades for a specific user"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute('''
                    SELECT * FROM trades 
                    WHERE user_id = ? 
                    ORDER BY created_at DESC 
                    LIMIT ?
                ''', (user_id, limit))
                rows = await cursor.fetchall()
                return [self._row_to_trade(tuple(row)) for row in rows]
    
    async def get_all_trades_for_leaderboard(self, limit: int = 1000) -> List[Dict]:
        """Get all trades with user info for leaderboard calculation"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute('''
                    SELECT t.*, u.username, u.hide_from_leaderboard
                    FROM trades t
                    LEFT JOIN user_api_keys u ON t.user_id = u.user_id
                    WHERE t.status = "closed"
                    ORDER BY t.created_at DESC 
                    LIMIT ?
                ''', (limit,))
                rows = await cursor.fetchall()
                return [
                    {
                        'user_id': row['user_id'],
                        'username': row['username'] or f"user_{row['user_id']}",
                        'pnl': float(row['pnl'] or 0),
                        'symbol': row['symbol'],
                        'side': row['side'],
                        'is_demo': bool(row['is_demo']),
                        'hide_from_leaderboard': bool(row['hide_from_leaderboard'] or 0)
                    }
                    for row in rows
                ]
    
    async def get_total_pnl(self, hours: int = None, days: int = None) -> float:
        """Get total realized PnL"""
        trades = await self.get_trades_by_period(hours=hours, days=days)
        return sum(trade.pnl for trade in trades)
    
    async def get_performance_metrics(self, days: int = 30) -> PerformanceMetrics:
        """Calculate performance metrics for specified period"""
        trades = await self.get_trades_by_period(days=days)
        
        if not trades:
            return PerformanceMetrics()
        
        closed_trades = [t for t in trades if t.status == "closed"]
        
        if not closed_trades:
            return PerformanceMetrics()
        
        winning_trades = [t for t in closed_trades if t.pnl > 0]
        losing_trades = [t for t in closed_trades if t.pnl <= 0]
        
        metrics = PerformanceMetrics(
            total_trades=len(closed_trades),
            winning_trades=len(winning_trades),
            losing_trades=len(losing_trades),
            win_rate=len(winning_trades) / len(closed_trades) * 100 if closed_trades else 0,
            total_pnl=sum(t.pnl for t in closed_trades),
            average_pnl=sum(t.pnl for t in closed_trades) / len(closed_trades),
            best_trade=max(t.pnl for t in closed_trades) if closed_trades else 0,
            worst_trade=min(t.pnl for t in closed_trades) if closed_trades else 0
        )
        
        # Calculate average duration
        durations = []
        for trade in closed_trades:
            if trade.close_time:
                open_dt = datetime.fromisoformat(trade.open_time.replace('Z', '+00:00'))
                close_dt = datetime.fromisoformat(trade.close_time.replace('Z', '+00:00'))
                durations.append((close_dt - open_dt).total_seconds() / 3600)
        
        metrics.average_trade_duration_hours = sum(durations) / len(durations) if durations else 0
        
        return metrics
    
    async def save_balance(self, balance: float, source: str = "bybit"):
        """Save balance snapshot"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                await conn.execute('''
                    INSERT INTO balance_history (balance, timestamp, source)
                    VALUES (?, ?, ?)
                ''', (balance, datetime.now().isoformat(), source))
                await conn.commit()
    
    async def save_setting(self, key: str, value: str):
        """Save a setting"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                await conn.execute('''
                    INSERT OR REPLACE INTO settings (key, value, updated_at)
                    VALUES (?, ?, ?)
                ''', (key, value, datetime.now().isoformat()))
                await conn.commit()
    
    async def get_setting(self, key: str, default: str = None) -> str:
        """Get a setting"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute('SELECT value FROM settings WHERE key = ?', (key,))
                result = await cursor.fetchone()
                return result[0] if result else default
    
    # ==================== User API Keys Methods ====================
    
    async def get_user_keys(self, user_id: int) -> UserAPIKeys:
        """Get user API keys"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute(
                    'SELECT * FROM user_api_keys WHERE user_id = ?',
                    (user_id,)
                )
                row = await cursor.fetchone()
                
                if row:
                    # Check if deposit_amount column exists
                    deposit_amount = 0.0
                    try:
                        deposit_amount = float(row['deposit_amount']) if row['deposit_amount'] else 0.0
                    except (KeyError, TypeError, ValueError):
                        deposit_amount = 0.0
                    
                    # Get subscription fields
                    subscription_end = None
                    subscription_type = None
                    try:
                        subscription_end = row['subscription_end'] if row['subscription_end'] else None
                        subscription_type = row['subscription_type'] if row['subscription_type'] else None
                    except (KeyError, TypeError):
                        pass
                    
                    return UserAPIKeys(
                        user_id=row['user_id'],
                        username=row['username'] or '',
                        real_api_key=row['real_api_key'] or '',
                        real_api_secret=row['real_api_secret'] or '',
                        demo_api_key=row['demo_api_key'] or '',
                        demo_api_secret=row['demo_api_secret'] or '',
                        is_registered=bool(row['is_registered']),
                        demo_mode=bool(row['demo_mode']),
                        deposit_amount=deposit_amount,
                        subscription_end=subscription_end,
                        subscription_type=subscription_type,
                        created_at=row['created_at'] or '',
                        updated_at=row['updated_at'] or ''
                    )
                
                return UserAPIKeys(user_id=user_id)
    
    async def save_user_keys(self, user_keys: UserAPIKeys) -> bool:
        """Save or update user API keys"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                now = datetime.now().isoformat()
                
                await conn.execute('''
                    INSERT OR REPLACE INTO user_api_keys 
                    (user_id, username, real_api_key, real_api_secret, demo_api_key, demo_api_secret, 
                     is_registered, demo_mode, deposit_amount, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?,
                            COALESCE((SELECT created_at FROM user_api_keys WHERE user_id = ?), ?), 
                            ?)
                ''', (
                    user_keys.user_id,
                    user_keys.username,
                    user_keys.real_api_key,
                    user_keys.real_api_secret,
                    user_keys.demo_api_key,
                    user_keys.demo_api_secret,
                    1 if user_keys.is_registered else 0,
                    1 if user_keys.demo_mode else 0,
                    user_keys.deposit_amount,
                    user_keys.user_id, now,  # created_at
                    now  # updated_at
                ))
                
                await conn.commit()
                logger.info(f"Saved API keys for user {user_keys.user_id}")
                return True
    
    async def set_user_demo_mode(self, user_id: int, demo_mode: bool) -> bool:
        """Set user demo mode"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                await conn.execute('''
                    UPDATE user_api_keys 
                    SET demo_mode = ?, updated_at = ?
                    WHERE user_id = ?
                ''', (1 if demo_mode else 0, datetime.now().isoformat(), user_id))
                
                await conn.commit()
                return True
    
    async def set_user_deposit_amount(self, user_id: int, deposit_amount: float) -> bool:
        """Set user deposit amount for real trading"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                await conn.execute('''
                    UPDATE user_api_keys 
                    SET deposit_amount = ?, updated_at = ?
                    WHERE user_id = ?
                ''', (deposit_amount, datetime.now().isoformat(), user_id))
                
                await conn.commit()
                logger.info(f"Set deposit amount for user {user_id}: {deposit_amount} USDT")
                return True
    
    async def activate_subscription(self, user_id: int, package_type: str, duration_days: int) -> bool:
        """
        Activate subscription for user.
        
        Args:
            user_id: User ID
            package_type: Package type (e.g., "1_day", "1_week", "1_month")
            duration_days: Duration in days
        
        Returns:
            True if activated successfully
        """
        from datetime import timedelta
        
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                # Calculate new expiration date
                new_end = datetime.now() + timedelta(days=duration_days)
                
                # Get current subscription end
                cursor = await conn.execute(
                    'SELECT subscription_end FROM user_api_keys WHERE user_id = ?',
                    (user_id,)
                )
                row = await cursor.fetchone()
                
                current_end = None
                if row and row[0]:
                    try:
                        current_end = datetime.fromisoformat(row[0].replace('Z', '+00:00'))
                    except (ValueError, TypeError):
                        pass
                
                # If current subscription is still active, extend it
                if current_end and current_end > datetime.now():
                    # Extend from current end, not from now
                    new_end = current_end + timedelta(days=duration_days)
                
                await conn.execute('''
                    UPDATE user_api_keys 
                    SET subscription_end = ?, subscription_type = ?, updated_at = ?
                    WHERE user_id = ?
                ''', (new_end.isoformat(), package_type, datetime.now().isoformat(), user_id))
                
                await conn.commit()
                logger.info(f"Activated subscription for user {user_id}: {package_type}, ends at {new_end}")
                return True
    
    async def get_subscription_status(self, user_id: int) -> dict:
        """
        Get subscription status for user.
        
        Returns:
            dict with keys: is_active (bool), end_date (str or None), type (str or None)
        """
        user_keys = await self.get_user_keys(user_id)
        
        if not user_keys.subscription_end:
            return {
                'is_active': False,
                'end_date': None,
                'type': None
            }
        
        is_active = user_keys.is_subscription_active()
        
        return {
            'is_active': is_active,
            'end_date': user_keys.subscription_end,
            'type': user_keys.subscription_type
        }
    
    async def is_user_registered(self, user_id: int) -> bool:
        """Check if user is registered"""
        keys = await self.get_user_keys(user_id)
        return keys.is_registered and keys.is_ready()
    
    async def is_new_user(self, user_id: int) -> bool:
        """
        Check if user is completely new (never registered before).
        
        Returns True if user has no registration record or created_at is empty.
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute(
                    'SELECT created_at FROM user_api_keys WHERE user_id = ?',
                    (user_id,)
                )
                row = await cursor.fetchone()
                
                # If no row or created_at is empty/null, user is new
                if not row or not row[0]:
                    return True
                return False
    
    async def delete_demo_api_keys(self, user_id: int) -> bool:
        """Delete user demo API keys"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                await conn.execute('''
                    UPDATE user_api_keys 
                    SET demo_api_key = '', demo_api_secret = '', updated_at = ?
                    WHERE user_id = ?
                ''', (datetime.now().isoformat(), user_id))
                
                await conn.commit()
                logger.info(f"Deleted Demo API keys for user {user_id}")
                return True
    
    async def delete_real_api_keys(self, user_id: int) -> bool:
        """Delete user real API keys"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                await conn.execute('''
                    UPDATE user_api_keys 
                    SET real_api_key = '', real_api_secret = '', updated_at = ?
                    WHERE user_id = ?
                ''', (datetime.now().isoformat(), user_id))
                
                await conn.commit()
                logger.info(f"Deleted Real API keys for user {user_id}")
                return True
    
    async def check_api_key_exists(self, api_key: str, key_type: str, exclude_user_id: int = None) -> Optional[int]:
        """
        Check if API key already exists for another user.
        
        Args:
            api_key: The API key to check
            key_type: 'demo' or 'real' - which type of key to check
            exclude_user_id: User ID to exclude from check (current user)
        
        Returns:
            user_id of the user who already has this key, or None if key is free
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                if key_type == 'demo':
                    column = 'demo_api_key'
                elif key_type == 'real':
                    column = 'real_api_key'
                else:
                    # Check both demo and real keys
                    cursor = await conn.execute('''
                        SELECT user_id FROM user_api_keys 
                        WHERE (demo_api_key = ? OR real_api_key = ?) 
                        AND user_id != ?
                        LIMIT 1
                    ''', (api_key, api_key, exclude_user_id or 0))
                    row = await cursor.fetchone()
                    return row[0] if row else None
                
                cursor = await conn.execute(f'''
                    SELECT user_id FROM user_api_keys 
                    WHERE {column} = ? AND user_id != ?
                    LIMIT 1
                ''', (api_key, exclude_user_id or 0))
                row = await cursor.fetchone()
                return row[0] if row else None
    
    async def check_api_key_exists_any(self, api_key: str, exclude_user_id: int = None) -> tuple[bool, Optional[str]]:
        """
        Check if API key exists in any column (demo or real) for another user.
        
        Args:
            api_key: The API key to check
            exclude_user_id: User ID to exclude from check (current user)
        
        Returns:
            Tuple of (exists: bool, key_type: str or None)
            key_type will be 'demo', 'real', or None
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute('''
                    SELECT user_id, demo_api_key, real_api_key FROM user_api_keys 
                    WHERE (demo_api_key = ? OR real_api_key = ?) 
                    AND user_id != ?
                ''', (api_key, api_key, exclude_user_id or 0))
                row = await cursor.fetchone()
                
                if not row:
                    return False, None
                
                if row['demo_api_key'] == api_key:
                    return True, 'demo'
                elif row['real_api_key'] == api_key:
                    return True, 'real'
                
                return False, None
    
    # ==================== Admin Methods ====================
    
    async def get_all_users(self) -> List[UserAPIKeys]:
        """Get all registered users"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute(
                    'SELECT * FROM user_api_keys WHERE is_registered = 1'
                )
                rows = await cursor.fetchall()
                
                return [
                    UserAPIKeys(
                        user_id=row['user_id'],
                        username=row['username'] or '',
                        real_api_key=row['real_api_key'] or '',
                        real_api_secret=row['real_api_secret'] or '',
                        demo_api_key=row['demo_api_key'] or '',
                        demo_api_secret=row['demo_api_secret'] or '',
                        is_registered=bool(row['is_registered']),
                        demo_mode=bool(row['demo_mode']),
                        deposit_amount=float(row['deposit_amount']) if row['deposit_amount'] else 0.0,
                        created_at=row['created_at'] or '',
                        updated_at=row['updated_at'] or ''
                    )
                    for row in rows
                ]
    
    async def get_all_chat_users(self) -> List[UserAPIKeys]:
        """Get ALL users who ever started the bot (for broadcasts)"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute(
                    'SELECT * FROM user_api_keys'
                )
                rows = await cursor.fetchall()
                
                return [
                    UserAPIKeys(
                        user_id=row['user_id'],
                        username=row['username'] or '',
                        real_api_key=row['real_api_key'] or '',
                        real_api_secret=row['real_api_secret'] or '',
                        demo_api_key=row['demo_api_key'] or '',
                        demo_api_secret=row['demo_api_secret'] or '',
                        is_registered=bool(row['is_registered']),
                        demo_mode=bool(row['demo_mode']),
                        deposit_amount=float(row['deposit_amount']) if row['deposit_amount'] else 0.0,
                        created_at=row['created_at'] or '',
                        updated_at=row['updated_at'] or ''
                    )
                    for row in rows
                ]
    
    async def ensure_user_exists(self, user_id: int, username: str = '') -> bool:
        """Ensure user exists in database (for /start command)"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                now = datetime.now().isoformat()
                
                # Check if user exists first
                cursor = await conn.execute(
                    'SELECT user_id FROM user_api_keys WHERE user_id = ?',
                    (user_id,)
                )
                existing = await cursor.fetchone()
                
                if existing:
                    # Update username if provided
                    if username:
                        await conn.execute('''
                            UPDATE user_api_keys SET username = ?, updated_at = ?
                            WHERE user_id = ?
                        ''', (username, now, user_id))
                        await conn.commit()
                    logger.info(f"User {user_id} already exists in database")
                else:
                    # Insert new user
                    await conn.execute('''
                        INSERT INTO user_api_keys (user_id, username, created_at, updated_at)
                        VALUES (?, ?, ?, ?)
                    ''', (user_id, username, now, now))
                    await conn.commit()
                    logger.info(f"Created new user {user_id} (@{username}) in database")
                
                return True
    
    async def get_total_users_count(self) -> int:
        """Get total registered users count"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute(
                    'SELECT COUNT(*) FROM user_api_keys WHERE is_registered = 1'
                )
                result = await cursor.fetchone()
                return result[0] if result else 0
    
    async def get_active_trades_count(self) -> int:
        """Get count of active (open) trades"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute(
                    'SELECT COUNT(*) FROM trades WHERE status = "open"'
                )
                result = await cursor.fetchone()
                return result[0] if result else 0
    
    async def get_closed_trades_count(self) -> int:
        """Get count of closed trades"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute(
                    'SELECT COUNT(*) FROM trades WHERE status = "closed"'
                )
                result = await cursor.fetchone()
                return result[0] if result else 0
    
    async def get_total_pnl_all_users(self) -> float:
        """Get total PnL across all users"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute(
                    'SELECT SUM(pnl) FROM trades WHERE status = "closed"'
                )
                result = await cursor.fetchone()
                return result[0] if result and result[0] else 0.0
    
    def _row_to_trade(self, row: tuple) -> Trade:
        """Convert database row to Trade object"""
        is_demo = bool(row[13]) if len(row) >= 14 else True
        
        return Trade(
            id=row[0],
            symbol=row[1],
            side=row[2],
            leverage=row[3],
            entry_price=row[4],
            exit_price=row[5],
            quantity=row[6],
            pnl=row[7],
            pnl_percentage=row[8],
            status=row[9],
            open_time=row[10],
            close_time=row[11],
            confidence_score=row[12],
            ai_reasoning=row[13] if len(row) > 13 else "",
            is_demo=is_demo
        )
    
    # ==================== Referral System Methods ====================
    
    async def add_referral(self, referrer_id: int, referral_id: int, referral_username: str = '') -> bool:
        """
        Add a new referral relationship.
        
        Args:
            referrer_id: User who invited
            referral_id: User who was invited
            referral_username: Username of referral
            
        Returns:
            True if added successfully, False if already exists
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                try:
                    await conn.execute('''
                        INSERT INTO referrals (referrer_id, referral_id, referral_username)
                        VALUES (?, ?, ?)
                    ''', (referrer_id, referral_id, referral_username))
                    await conn.commit()
                    logger.info(f"Added referral: {referral_id} referred by {referrer_id}")
                    return True
                except sqlite3.IntegrityError:
                    # Referral already exists
                    return False
    
    async def get_referrer(self, user_id: int) -> Optional[int]:
        """
        Get the referrer for a user.
        
        Returns:
            Referrer user ID or None if user has no referrer
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute(
                    'SELECT referrer_id FROM referrals WHERE referral_id = ?',
                    (user_id,)
                )
                row = await cursor.fetchone()
                return row[0] if row else None
    
    async def get_referrer_info(self, user_id: int) -> Optional[Dict]:
        """
        Get referrer info (username) for a user.
        
        Returns:
            Dict with referrer info or None
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute('''
                    SELECT r.referrer_id, u.username 
                    FROM referrals r
                    LEFT JOIN user_api_keys u ON r.referrer_id = u.user_id
                    WHERE r.referral_id = ?
                ''', (user_id,))
                row = await cursor.fetchone()
                if row:
                    return {
                        'referrer_id': row['referrer_id'],
                        'username': row['username'] or ''
                    }
                return None
    
    async def get_referrals(self, referrer_id: int) -> List[Dict]:
        """
        Get all referrals for a user.
        
        Returns:
            List of referral dicts with user_id, username, created_at
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute('''
                    SELECT r.referral_id, r.referral_username, r.created_at,
                           u.username
                    FROM referrals r
                    LEFT JOIN user_api_keys u ON r.referral_id = u.user_id
                    WHERE r.referrer_id = ?
                    ORDER BY r.created_at DESC
                ''', (referrer_id,))
                rows = await cursor.fetchall()
                return [
                    {
                        'referral_id': row['referral_id'],
                        'username': row['username'] or row['referral_username'] or 'Unknown',
                        'created_at': row['created_at']
                    }
                    for row in rows
                ]
    
    async def get_referrals_count(self, referrer_id: int) -> int:
        """Get count of referrals for a user"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute(
                    'SELECT COUNT(*) FROM referrals WHERE referrer_id = ?',
                    (referrer_id,)
                )
                result = await cursor.fetchone()
                return result[0] if result else 0
    
    async def get_referral_balance(self, user_id: int) -> Dict:
        """
        Get referral balance for a user.
        
        Returns:
            Dict with balance, total_earned, total_withdrawn
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute(
                    'SELECT * FROM referral_balances WHERE user_id = ?',
                    (user_id,)
                )
                row = await cursor.fetchone()
                
                if row:
                    return {
                        'balance': float(row['balance'] or 0),
                        'total_earned': float(row['total_earned'] or 0),
                        'total_withdrawn': float(row['total_withdrawn'] or 0)
                    }
                
                return {'balance': 0.0, 'total_earned': 0.0, 'total_withdrawn': 0.0}
    
    async def add_referral_earnings(
        self, 
        referrer_id: int, 
        referral_id: int, 
        amount: float,
        package_name: str = '',
        package_price_usd: float = 0.0
    ) -> bool:
        """
        Add referral earnings (5% of package price).
        
        Args:
            referrer_id: User who receives earnings
            referral_id: User who paid
            amount: Amount to add (5% of package price)
            package_name: Name of purchased package
            package_price_usd: Package price in USD
            
        Returns:
            True if added successfully
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                now = datetime.now().isoformat()
                
                # Add transaction record
                await conn.execute('''
                    INSERT INTO referral_transactions 
                    (referrer_id, referral_id, amount, package_name, package_price_usd)
                    VALUES (?, ?, ?, ?, ?)
                ''', (referrer_id, referral_id, amount, package_name, package_price_usd))
                
                # Update or create balance record
                await conn.execute('''
                    INSERT INTO referral_balances (user_id, balance, total_earned, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        balance = balance + ?,
                        total_earned = total_earned + ?,
                        updated_at = ?
                ''', (referrer_id, amount, amount, now, amount, amount, now))
                
                await conn.commit()
                logger.info(f"Added referral earnings: {amount} USD to user {referrer_id} from {referral_id}")
                return True
    
    async def add_referral_balance(self, user_id: int, amount: float) -> bool:
        """
        Add referral balance directly (admin function).
        
        Args:
            user_id: User who receives balance
            amount: Amount to add
            
        Returns:
            True if added successfully
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                now = datetime.now().isoformat()
                
                # Update or create balance record
                await conn.execute('''
                    INSERT INTO referral_balances (user_id, balance, total_earned, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        balance = balance + ?,
                        total_earned = total_earned + ?,
                        updated_at = ?
                ''', (user_id, amount, amount, now, amount, amount, now))
                
                await conn.commit()
                logger.info(f"Admin added referral balance: {amount} USD to user {user_id}")
                return True
    
    async def get_referral_transactions(self, referrer_id: int, limit: int = 20) -> List[Dict]:
        """
        Get referral transactions for a user.
        
        Returns:
            List of transaction dicts
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute('''
                    SELECT t.*, u.username as referral_username
                    FROM referral_transactions t
                    LEFT JOIN user_api_keys u ON t.referral_id = u.user_id
                    WHERE t.referrer_id = ?
                    ORDER BY t.created_at DESC
                    LIMIT ?
                ''', (referrer_id, limit))
                rows = await cursor.fetchall()
                return [
                    {
                        'id': row['id'],
                        'referral_id': row['referral_id'],
                        'referral_username': row['referral_username'] or 'Unknown',
                        'amount': float(row['amount']),
                        'package_name': row['package_name'],
                        'package_price_usd': float(row['package_price_usd']),
                        'created_at': row['created_at']
                    }
                    for row in rows
                ]
    
    async def get_referral_stats(self, user_id: int) -> Dict:
        """
        Get complete referral statistics for a user.
        
        Returns:
            Dict with all referral stats
        """
        # Get referrer info
        referrer_info = await self.get_referrer_info(user_id)
        
        # Get referrals count
        referrals_count = await self.get_referrals_count(user_id)
        
        # Get balance
        balance_info = await self.get_referral_balance(user_id)
        
        # Get total paid referrals and amount
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute('''
                    SELECT COUNT(DISTINCT referral_id) as paid_count, 
                           SUM(package_price_usd) as total_amount
                    FROM referral_transactions
                    WHERE referrer_id = ?
                ''', (user_id,))
                row = await cursor.fetchone()
                paid_count = row[0] if row and row[0] else 0
                total_paid_amount = float(row[1]) if row and row[1] else 0.0
        
        return {
            'referrer': referrer_info,
            'total_referrals': referrals_count,
            'paid_referrals': paid_count,
            'total_paid_amount': total_paid_amount,
            'balance': balance_info['balance'],
            'total_earned': balance_info['total_earned'],
            'total_withdrawn': balance_info['total_withdrawn']
        }
    
    async def create_withdrawal_request(
        self, 
        user_id: int, 
        amount: float,
        wallet_address: str = ''
    ) -> int:
        """
        Create a withdrawal request.
        
        Returns:
            Withdrawal ID
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                # Deduct from balance
                await conn.execute('''
                    UPDATE referral_balances 
                    SET balance = balance - ?, 
                        total_withdrawn = total_withdrawn + ?,
                        updated_at = ?
                    WHERE user_id = ? AND balance >= ?
                ''', (amount, amount, datetime.now().isoformat(), user_id, amount))
                
                # Check if balance was sufficient
                cursor = await conn.execute(
                    'SELECT changes()'
                )
                changes = await cursor.fetchone()
                
                if changes[0] == 0:
                    return 0  # Insufficient balance
                
                # Create withdrawal request
                cursor = await conn.execute('''
                    INSERT INTO referral_withdrawals (user_id, amount, wallet_address)
                    VALUES (?, ?, ?)
                ''', (user_id, amount, wallet_address))
                
                withdrawal_id = cursor.lastrowid
                await conn.commit()
                logger.info(f"Created withdrawal request {withdrawal_id} for user {user_id}: {amount} USD")
                return withdrawal_id
    
    async def get_pending_withdrawals(self) -> List[Dict]:
        """Get all pending withdrawal requests"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute('''
                    SELECT w.*, u.username
                    FROM referral_withdrawals w
                    LEFT JOIN user_api_keys u ON w.user_id = u.user_id
                    WHERE w.status = 'pending'
                    ORDER BY w.created_at ASC
                ''')
                rows = await cursor.fetchall()
                return [
                    {
                        'id': row['id'],
                        'user_id': row['user_id'],
                        'username': row['username'] or 'Unknown',
                        'amount': float(row['amount']),
                        'wallet_address': row['wallet_address'],
                        'created_at': row['created_at']
                    }
                    for row in rows
                ]
    
    async def get_withdrawal_request(self, withdrawal_id: int) -> Optional[Dict]:
        """Get a specific withdrawal request by ID"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute('''
                    SELECT w.*, u.username
                    FROM referral_withdrawals w
                    LEFT JOIN user_api_keys u ON w.user_id = u.user_id
                    WHERE w.id = ?
                ''', (withdrawal_id,))
                row = await cursor.fetchone()
                if row:
                    return {
                        'id': row['id'],
                        'user_id': row['user_id'],
                        'username': row['username'] or 'Unknown',
                        'amount': float(row['amount']),
                        'wallet_address': row['wallet_address'],
                        'status': row['status'],
                        'created_at': row['created_at'],
                        'processed_at': row['processed_at']
                    }
                return None
    
    async def update_withdrawal_status(self, withdrawal_id: int, status: str) -> bool:
        """Update withdrawal request status"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                now = datetime.now().isoformat()
                await conn.execute('''
                    UPDATE referral_withdrawals 
                    SET status = ?, processed_at = ?
                    WHERE id = ?
                ''', (status, now, withdrawal_id))
                await conn.commit()
                logger.info(f"Updated withdrawal {withdrawal_id} status to {status}")
                return True
    
    async def get_user(self, user_id: int) -> Optional[Dict]:
        """Get user info by ID"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute(
                    'SELECT * FROM user_api_keys WHERE user_id = ?',
                    (user_id,)
                )
                row = await cursor.fetchone()
                if row:
                    return {
                        'user_id': row['user_id'],
                        'username': row['username'] or ''
                    }
                return None
    
    async def set_hide_from_leaderboard(self, user_id: int, hide: bool) -> bool:
        """Set user visibility in leaderboard"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                await conn.execute('''
                    UPDATE user_api_keys 
                    SET hide_from_leaderboard = ?, updated_at = ?
                    WHERE user_id = ?
                ''', (1 if hide else 0, datetime.now().isoformat(), user_id))
                
                await conn.commit()
                logger.info(f"Set hide_from_leaderboard={hide} for user {user_id}")
                return True
    
    async def get_user_leaderboard_settings(self, user_id: int) -> Dict:
        """Get user leaderboard settings"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                cursor = await conn.execute(
                    'SELECT hide_from_leaderboard FROM user_api_keys WHERE user_id = ?',
                    (user_id,)
                )
                row = await cursor.fetchone()
                if row:
                    return {
                        'hide_from_leaderboard': bool(row['hide_from_leaderboard'] or 0)
                    }
                return {'hide_from_leaderboard': False}
    
    async def set_user_leaderboard_pnl(self, user_id: int, pnl: float) -> bool:
        """
        Set user's total PnL for leaderboard (admin function).
        Creates a special trade record to adjust the user's PnL in the leaderboard.
        
        Args:
            user_id: User ID
            pnl: Total PnL to set (will create adjustment trade)
            
        Returns:
            True if successful
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                now = datetime.now().isoformat()
                
                # First, get current total PnL for user
                cursor = await conn.execute('''
                    SELECT SUM(pnl) as total_pnl FROM trades 
                    WHERE user_id = ? AND status = 'closed'
                ''', (user_id,))
                row = await cursor.fetchone()
                current_pnl = float(row[0]) if row and row[0] else 0.0
                
                # Calculate adjustment needed
                adjustment = pnl - current_pnl
                
                # Create adjustment trade
                await conn.execute('''
                    INSERT INTO trades (
                        symbol, side, leverage, entry_price, exit_price,
                        quantity, pnl, pnl_percentage, status, open_time,
                        close_time, confidence_score, ai_reasoning, is_demo, user_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    'ADMIN_ADJUST', 'long', 1, 0.0, 0.0,
                    0.0, adjustment, 0.0, 'closed', now,
                    now, 100, 'Admin PnL adjustment', 0, user_id
                ))
                
                await conn.commit()
                logger.info(f"Admin set leaderboard PnL for user {user_id}: {pnl} USD (adjustment: {adjustment})")
                return True
    
    async def get_user_total_pnl(self, user_id: int) -> float:
        """Get user's total PnL from closed trades"""
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                cursor = await conn.execute('''
                    SELECT SUM(pnl) as total_pnl FROM trades 
                    WHERE user_id = ? AND status = 'closed'
                ''', (user_id,))
                row = await cursor.fetchone()
                return float(row[0]) if row and row[0] else 0.0
    
    async def get_user_by_username(self, username: str) -> Optional[Dict]:
        """
        Get user by username (without @).
        
        Returns:
            Dict with user_id and username, or None if not found
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                conn.row_factory = aiosqlite.Row
                # Try exact match first
                cursor = await conn.execute(
                    'SELECT user_id, username FROM user_api_keys WHERE LOWER(username) = LOWER(?)',
                    (username.lstrip('@'),)
                )
                row = await cursor.fetchone()
                if row:
                    return {
                        'user_id': row['user_id'],
                        'username': row['username']
                    }
                return None
    
    async def add_pnl_to_user(self, username: str, pnl: float, symbol: str = "PROFIT", side: str = "long") -> bool:
        """
        Add PnL to a user by username for leaderboard.
        Creates a trade record for the user.
        
        If user doesn't exist, creates a virtual user entry.
        
        Args:
            username: Username (with or without @)
            pnl: Profit amount to add
            symbol: Trading pair (default: PROFIT)
            side: Trade direction (default: long)
            
        Returns:
            True if successful
        """
        async with self._async_lock:
            async with aiosqlite.connect(self.db_path) as conn:
                now = datetime.now().isoformat()
                username = username.lstrip('@')
                
                # Find user by username
                cursor = await conn.execute(
                    'SELECT user_id FROM user_api_keys WHERE LOWER(username) = LOWER(?)',
                    (username,)
                )
                row = await cursor.fetchone()
                
                user_id = None
                if row:
                    user_id = row[0]
                else:
                    # User not found - create virtual user for leaderboard
                    # Use negative user_id to avoid conflicts with real users
                    cursor = await conn.execute(
                        'SELECT MIN(user_id) as min_id FROM user_api_keys'
                    )
                    min_row = await cursor.fetchone()
                    min_id = min_row[0] if min_row and min_row[0] else 0
                    
                    # Use negative ID for virtual users (starting from -1)
                    virtual_user_id = -1
                    cursor = await conn.execute(
                        'SELECT user_id FROM user_api_keys WHERE user_id < 0 ORDER BY user_id ASC LIMIT 1'
                    )
                    existing_virtual = await cursor.fetchone()
                    if existing_virtual:
                        # Find next available negative ID
                        cursor = await conn.execute(
                            'SELECT user_id FROM user_api_keys WHERE user_id < 0 ORDER BY user_id DESC'
                        )
                        all_virtual = await cursor.fetchall()
                        if all_virtual:
                            virtual_user_id = min(v[0] for v in all_virtual) - 1
                        else:
                            virtual_user_id = -1
                    
                    # Create virtual user
                    await conn.execute('''
                        INSERT INTO user_api_keys (user_id, username, is_registered, created_at, updated_at)
                        VALUES (?, ?, 0, ?, ?)
                    ''', (virtual_user_id, username, now, now))
                    
                    user_id = virtual_user_id
                    logger.info(f"Created virtual user for leaderboard: {username} (ID: {user_id})")
                
                # Create trade record for the PnL
                await conn.execute('''
                    INSERT INTO trades (
                        symbol, side, leverage, entry_price, exit_price,
                        quantity, pnl, pnl_percentage, status, open_time,
                        close_time, confidence_score, ai_reasoning, is_demo, user_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    symbol, side, 1, 0.0, 0.0,
                    0.0, pnl, 0.0, 'closed', now,
                    now, 100, 'Admin profit notification', 0, user_id
                ))
                
                await conn.commit()
                logger.info(f"Added PnL {pnl} USD to user {username} (ID: {user_id}) for leaderboard")
                return True


# Singleton instance - created lazily
_db_manager_instance = None


class DatabaseManagerProxy:
    """Proxy class that lazily creates DatabaseManager on first use"""
    
    def __getattr__(self, name):
        global _db_manager_instance
        if _db_manager_instance is None:
            logger.info("Creating DatabaseManager instance on first use")
            _db_manager_instance = DatabaseManager()
        return getattr(_db_manager_instance, name)


# For backwards compatibility - proxy that creates real manager on first use
db_manager = DatabaseManagerProxy()
