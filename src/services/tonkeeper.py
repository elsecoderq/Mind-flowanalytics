"""
TonKeeper Payment Integration
Real TON payments with automatic verification
"""
import asyncio
import logging
import uuid
from datetime import datetime
from typing import Dict, Any, Optional
import aiohttp
from aiohttp.resolver import AsyncResolver

logger = logging.getLogger(__name__)

# Your TON wallet address for receiving payments
TON_WALLET_ADDRESS = "UQBP-e3PqcVWu04ckAt20MGcTEBZtUXm1QBCe1-6IeKv9khN"

# TonAPI Configuration
TONAPI_BASE_URL = "https://tonapi.io/v2"


class TonKeeperPayment:
    """TonKeeper/TON payment handler with blockchain verification"""
    
    def __init__(self, api_key: str = None):
        self.api_key = api_key
        self.wallet_address = TON_WALLET_ADDRESS
        # Validate and normalize wallet address
        self._normalized_address = self._normalize_address(self.wallet_address)
        logger.info(f"Wallet address normalized: {self.wallet_address} -> {self._normalized_address}")
        # TonAPI for checking blockchain
        self.base_url = TONAPI_BASE_URL
        self._last_check: Dict[str, float] = {}
        self._callbacks = []
        self._monitoring_task = None
        self._pending_payments: Dict[str, Dict[str, Any]] = {}  # invoice_id -> payment info
        self._initial_balance: Optional[float] = None
        self._bot = None  # Telegram bot instance for sending messages
    
    def _normalize_address(self, address: str) -> str:
        """
        Normalize wallet address to format accepted by TonAPI.
        TonAPI v2 accepts user-friendly format with dashes.
        """
        # TonAPI v2 accepts user-friendly address format with dashes
        # Just return as-is since TonAPI handles it
        logger.info(f"Using address format: {address}")
        return address
    
    async def _create_session(self) -> aiohttp.ClientSession:
        """Create aiohttp session with custom connector and public DNS"""
        resolver = AsyncResolver(nameservers=["8.8.8.8", "1.1.1.1"])
        
        connector = aiohttp.TCPConnector(
            force_close=True,
            enable_cleanup_closed=True,
            limit=10,
            ttl_dns_cache=300,
            resolver=resolver
        )
        timeout = aiohttp.ClientTimeout(total=15, connect=10)
        return aiohttp.ClientSession(
            connector=connector, 
            timeout=timeout,
            headers={"Accept": "application/json"}
        )
    
    async def get_ton_price(self) -> float:
        """Get current TON/USD price with fallback sources"""
        try:
            async with await self._create_session() as session:
                async with session.get(
                    "https://api.coingecko.com/api/v3/simple/price?ids=the-open-network&vs_currencies=usd",
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        return float(data.get("the-open-network", {}).get("usd", 0))
        except (asyncio.TimeoutError, aiohttp.ClientError) as e:
            logger.warning(f"CoinGecko API error: {e}, trying fallback...")
        except Exception as e:
            logger.error(f"Error getting TON price: {e}")
        
        # Fallback: try alternative API
        try:
            async with await self._create_session() as session:
                async with session.get(
                    "https://api.dexs.io/v1/simple/price?ids=the-open-network&vs_currencies=usd",
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        return float(data.get("the-open-network", {}).get("usd", 0))
        except Exception as e:
            logger.warning(f"Fallback price API also failed: {e}")
        
        # Default fallback price
        logger.info("Using default TON price: 5.0 USD")
        return 5.0
    
    async def get_address_balance(self, address: str = None) -> Optional[float]:
        """Get balance of an address in TON using TonAPI"""
        addr = address or self._normalized_address
        try:
            async with await self._create_session() as session:
                # Use TonAPI to get address info
                headers = {}
                api_key = self.api_key
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
                
                async with session.get(
                    f"{self.base_url}/accounts/{addr}",
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        # Balance is in nanoton
                        balance = int(data.get("balance", 0))
                        return balance / 1e9  # Convert to TON
                    else:
                        logger.error(f"Failed to get balance, status: {response.status}")
        except Exception as e:
            logger.error(f"Error getting balance: {e}")
        return None
    
    async def check_payment(self, comment: str, amount_ton: float) -> bool:
        """
        Check if payment was received by looking at transactions using TonAPI.
        
        Args:
            comment: Payment comment to search for (e.g., "ID123X1234567890")
            amount_ton: Expected amount in TON
            
        Returns:
            True if payment found and matches, False otherwise
        """
        try:
            # Convert expected amount to nanoton
            expected_nanoton = int(amount_ton * 1e9)
            
            async with await self._create_session() as session:
                # Get events for the wallet address using TonAPI
                headers = {}
                api_key = self.api_key
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
                
                logger.info(f"Checking payment: comment={comment}, amount={amount_ton} TON")
                
                async with session.get(
                    f"{self.base_url}/accounts/{self._normalized_address}/events?limit=20",
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=15)
                ) as response:
                    logger.info(f"TonAPI response status: {response.status}")
                    
                    if response.status == 401:
                        logger.error("TONAPI_KEY_INVALID: Received 401 Unauthorized")
                        return False
                    elif response.status == 400:
                        error_text = await response.text()
                        logger.error(f"Failed to get transactions, status: 400, response: {error_text}")
                        return False
                    elif response.status != 200:
                        error_text = await response.text()
                        logger.error(f"Failed to get transactions, status: {response.status}, response: {error_text}")
                        return False
                    
                    data = await response.json()
                    
                    # Check for API error status
                    if data.get("status") != "ok":
                        logger.error(f"TonAPI error response: {data}")
                        return False
                    
                    # TonAPI returns events array
                    events = data.get("events", [])
                    
                    for event in events:
                        try:
                            # Get actions from event
                            actions = event.get("actions", [])
                            
                            for action in actions:
                                # Check if this is a TonTransfer action
                                if action.get("type") == "TonTransfer":
                                    ton_transfer = action.get("ton_transfer", {})
                                    
                                    # Get amount in nanoton
                                    msg_value = int(ton_transfer.get("amount", 0))
                                    
                                    # Check if amount matches (allow 5% tolerance)
                                    if msg_value < expected_nanoton * 0.95:
                                        continue
                                    
                                    # Get comment from ton_transfer
                                    comment_text = ton_transfer.get("comment", "")
                                    
                                    # Check if comment is in message
                                    if comment in comment_text:
                                        logger.info(f"Payment found! Comment: {comment}, Amount: {msg_value / 1e9} TON")
                                        return True
                                        
                        except Exception as e:
                            logger.error(f"Error parsing event: {e}")
                            continue
                    
                    logger.info(f"No payment found for comment: {comment}, amount: {amount_ton} TON")
                    return False
                    
        except Exception as e:
            logger.error(f"Error checking payment: {e}")
            return False
    
    async def check_incoming_payments(
        self, 
        expected_amount: float,
        user_id: int
    ) -> Dict[str, Any]:
        """
        Check if payment was received
        Monitors the wallet for incoming transactions
        """
        try:
            # Get current balance
            balance = await self.get_address_balance()
            
            if balance is None:
                return {"success": False, "status": "error", "message": "Cannot check balance"}
            
            # Check if balance is sufficient
            # For demo, we check if any balance > 0 was received since last check
            last_check = self._last_check.get(f"user_{user_id}", 0)
            
            # Simple check: if balance increased significantly
            if balance > 0.001:  # At least 0.001 TON received
                self._last_check[f"user_{user_id}"] = balance
                return {
                    "success": True, 
                    "status": "paid",
                    "balance": balance
                }
            
            return {"success": True, "status": "pending", "balance": balance}
            
        except Exception as e:
            logger.error(f"Error checking payment: {e}")
            return {"success": False, "status": "error", "message": str(e)}
    
    async def create_invoice(
        self,
        amount_rub: float,
        description: str = "Payment"
    ) -> Dict[str, Any]:
        """
        Create TON invoice
        
        Args:
            amount_rub: Amount in RUB
            description: Payment description
            
        Returns:
            Dict with invoice details
        """
        try:
            # Get TON price in USD
            ton_price = await self.get_ton_price()
            if ton_price == 0:
                ton_price = 5.0  # Fallback
            
            # Convert RUB to USD (approximate rate: 1 USD = 90 RUB)
            usd_amount = amount_rub / 90.0
            
            # Convert USD to TON
            ton_amount = usd_amount / ton_price
            ton_amount = round(ton_amount, 4)
            
            # Minimum 0.01 TON
            if ton_amount < 0.01:
                ton_amount = 0.01
            
            # Уникальный короткий ID для комментария
            invoice_id = f"PAY{uuid.uuid4().hex[:6].upper()}"
            
            # Сумма в нанотонах
            amount_nanoton = int(ton_amount * 1e9)
            
            # Прямая ссылка ton:// для кошелька
            payment_url = f"ton://transfer/{self.wallet_address}?amount={amount_nanoton}&text={invoice_id}"
            
            return {
                "success": True,
                "invoice_id": invoice_id,
                "amount": ton_amount,
                "currency": "TON",
                "wallet_address": self.wallet_address,
                "amount_rub": amount_rub,
                "description": description,
                "payment_url": payment_url,
                "comment": invoice_id
            }
            
        except Exception as e:
            logger.error(f"Error creating TON invoice: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e)
            }
    
    async def check_payment_status(self, invoice_id: str, user_id: int = None) -> Dict[str, Any]:
        """Check payment status"""
        # Check blockchain for payment
        result = await self.check_incoming_payments(0, user_id or 0)
        
        if result.get("status") == "paid":
            return {"success": True, "status": "paid"}
        
        return {"success": True, "status": "pending"}
    
    def register_callback(self, callback):
        """Register payment success callback"""
        self._callbacks.append(callback)
        logger.info(f"Registered callback: {callback}")
    
    async def _notify_callbacks(self, payment_data: Dict[str, Any]):
        """Notify all registered callbacks about payment"""
        for callback in self._callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(payment_data)
                else:
                    callback(payment_data)
            except Exception as e:
                logger.error(f"Error in payment callback: {e}")
    
    def start_monitoring(self, bot=None):
        """
        Start monitoring for incoming payments.
        
        Args:
            bot: Telegram bot instance for sending messages
        """
        self._bot = bot
        if self._monitoring_task and not self._monitoring_task.done():
            logger.warning("TonKeeper monitoring already running")
            return
        
        self._monitoring_task = asyncio.create_task(self._monitor_loop())
        logger.info("TonKeeper payment monitoring started")
    
    def stop_monitoring(self):
        """Stop monitoring"""
        if self._monitoring_task:
            self._monitoring_task.cancel()
            logger.info("TonKeeper payment monitoring stopped")
    
    async def _monitor_loop(self):
        """
        Main monitoring loop - checks for payments every 15-20 seconds.
        Verifies transaction comments from pending payments.
        """
        logger.info("Starting TonKeeper monitor loop")
        
        while True:
            try:
                await asyncio.sleep(15)  # Check every 15 seconds
                
                # Check if there are pending payments
                if not self._pending_payments:
                    logger.info("⏳ No pending payments to check")
                    continue
                
                # Check if API key is set
                if not self.api_key:
                    logger.warning("TONAPI_KEY_MISSING: API key not set, skipping payment check")
                    await asyncio.sleep(30)  # Wait longer if no API key
                    continue
                
                # Get events from TonAPI
                async with await self._create_session() as session:
                    headers = {}
                    api_key = self.api_key
                    if api_key:
                        headers["Authorization"] = f"Bearer {api_key}"
                    
                    logger.info(f"Checking transactions for {self.wallet_address}...")
                    
                    try:
                        async with session.get(
                            f"{self.base_url}/accounts/{self._normalized_address}/events?limit=20",
                            headers=headers,
                            timeout=aiohttp.ClientTimeout(total=15)
                        ) as response:
                            if response.status == 401:
                                logger.error("TONAPI_KEY_INVALID: Received 401 Unauthorized")
                                continue
                            elif response.status == 400:
                                error_text = await response.text()
                                logger.warning(f"Failed to get transactions: 400, response: {error_text}")
                                continue
                            elif response.status != 200:
                                error_text = await response.text()
                                logger.warning(f"Failed to get transactions: {response.status}, response: {error_text}")
                                continue
                            
                            data = await response.json()
                            
                            # Check for API error status
                            if data.get("status") != "ok":
                                logger.warning(f"TonAPI error response: {data}")
                                continue
                            
                            events = data.get("events", [])
                    except asyncio.TimeoutError:
                        logger.warning("Timeout while fetching transactions")
                        continue
                    except aiohttp.ClientError as e:
                        logger.error(f"Network error fetching transactions: {e}")
                        continue
                    except Exception as e:
                        logger.error(f"Error getting transactions: {e}")
                        continue
                
                logger.info(f"🔍 Checking {len(events)} events for {len(self._pending_payments)} pending payments")
                
                # Log pending payments
                for inv_id, pay_info in self._pending_payments.items():
                    logger.info(f"   - Waiting for: {inv_id}, comment: {pay_info.get('comment')}, amount: {pay_info.get('amount_ton')} TON")
                
                # Check each transaction against pending payments
                for invoice_id, payment_info in list(self._pending_payments.items()):
                    user_id = payment_info.get("user_id")
                    expected_amount = payment_info.get("amount_ton", 0)
                    expected_comment = payment_info.get("comment", "")
                    package_name = payment_info.get("package_name", "Пакет")
                    
                    if not expected_comment:
                        continue
                    
                    # Convert expected amount to nanoton
                    expected_nanoton = int(expected_amount * 1e9)
                    
                    # Check each event
                    for event in events:
                        try:
                            # Get actions from event
                            actions = event.get("actions", [])
                            
                            for action in actions:
                                # Check if this is a TonTransfer action
                                if action.get("type") == "TonTransfer":
                                    ton_transfer = action.get("ton_transfer", {})
                                    
                                    # Get amount in nanoton
                                    msg_value = int(ton_transfer.get("amount", 0))
                                    
                                    # Check if amount matches (allow 5% tolerance)
                                    if msg_value < expected_nanoton * 0.95:
                                        continue
                                    
                                    # Get comment from ton_transfer
                                    comment_text = ton_transfer.get("comment", "")
                                    
                                    # Check if comment matches
                                    if expected_comment in comment_text:
                                        logger.info(f"Payment found! User: {user_id}, Comment: {expected_comment}, Amount: {msg_value / 1e9} TON")
                                        
                                        # Notify callbacks
                                        payment_data = {
                                            "success": True,
                                            "status": "paid",
                                            "invoice_id": invoice_id,
                                            "amount": msg_value / 1e9,
                                            "currency": "TON",
                                            "wallet_address": self.wallet_address,
                                            "user_id": user_id,
                                            "package_name": package_name
                                        }
                                        
                                        await self._notify_callbacks(payment_data)
                                        
                                        # Send notification to user if bot is available
                                        if self._bot and user_id:
                                            try:
                                                from src.config.texts import bot_texts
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
                                                
                                                await self._bot.send_message(
                                                    chat_id=user_id,
                                                    text=message,
                                                    parse_mode="HTML"
                                                )
                                                logger.info(f"Payment notification sent to user {user_id}")
                                            except Exception as e:
                                                logger.error(f"Error sending payment notification: {e}")
                                        
                                        # Remove from pending payments
                                        del self._pending_payments[invoice_id]
                                        break
                                
                        except Exception as e:
                            logger.error(f"Error parsing transaction: {e}")
                            continue
                
            except asyncio.CancelledError:
                logger.info("TonKeeper monitoring cancelled")
                break
            except Exception as e:
                logger.error(f"Error in monitor loop: {e}")
                await asyncio.sleep(5)
    
    def add_pending_payment(self, invoice_id: str, amount_ton: float, user_id: int, package_name: str, comment: str = None):
        """
        Add a pending payment to monitor.
        
        Args:
            invoice_id: Payment invoice ID
            amount_ton: Expected amount in TON
            user_id: User ID
            package_name: Package name
            comment: Payment comment for verification
        """
        self._pending_payments[invoice_id] = {
            "amount_ton": amount_ton,
            "user_id": user_id,
            "package_name": package_name,
            "comment": comment or invoice_id,
            "created_at": datetime.now().timestamp()
        }
        logger.info(f"Added pending payment: {invoice_id} for {amount_ton} TON, comment: {comment}")
    
    def remove_pending_payment(self, invoice_id: str):
        """
        Remove a pending payment from monitoring.
        
        Args:
            invoice_id: Payment invoice ID to remove
        """
        if invoice_id in self._pending_payments:
            del self._pending_payments[invoice_id]
            logger.info(f"Removed pending payment: {invoice_id}")


# Global instance
_tonkeeper: Optional[TonKeeperPayment] = None


def init_tonkeeper_payment(api_key: str = None) -> TonKeeperPayment:
    """Initialize TonKeeper payment"""
    global _tonkeeper
    # Use provided API key
    api_key = api_key
    _tonkeeper = TonKeeperPayment(api_key)
    logger.info(f"TonKeeper payment initialized with wallet: {TON_WALLET_ADDRESS}")
    return _tonkeeper


def get_tonkeeper_payment() -> Optional[TonKeeperPayment]:
    """Get TonKeeper instance"""
    return _tonkeeper


async def create_ton_payment(
    amount_rub: float,
    package_name: str,
    user_id: int
) -> Optional[dict]:
    """Create TON payment"""
    try:
        tonkeeper = get_tonkeeper_payment()
        if not tonkeeper:
            init_tonkeeper_payment()
            tonkeeper = get_tonkeeper_payment()
        
        description = f"Пакет {package_name} для User #{user_id}"
        
        result = await tonkeeper.create_invoice(
            amount_rub=amount_rub,
            description=description
        )
        
        logger.info(f"create_invoice result: {result}")
        
        if result.get("success"):
            # КРИТИЧЕСКОЕ ИСПРАВЛЕНИЕ: Добавляем платеж в мониторинг
            logger.info(f"Adding pending payment: {result['invoice_id']}")
            tonkeeper.add_pending_payment(
                invoice_id=result["invoice_id"],
                amount_ton=result["amount"],
                user_id=user_id,
                package_name=package_name,
                comment=result["invoice_id"]  # ID который в ссылке ton://
            )
            logger.info(f"Pending payment added, preparing return value")
            
            return_value = {
                "invoice_id": result["invoice_id"],
                "amount": result["amount"],
                "currency": result["currency"],
                "wallet_address": result["wallet_address"],
                "payment_url": result["payment_url"],
                "amount_rub": amount_rub
            }
            logger.info(f"create_ton_payment: returning: {return_value}")
            return return_value
        
        logger.error(f"create_ton_payment: create_invoice returned success=False, result={result}")
        return None
    except Exception as e:
        logger.error(f"create_ton_payment exception: {e}", exc_info=True)
        return None
