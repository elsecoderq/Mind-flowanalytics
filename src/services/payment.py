"""
CryptoBot Payment Integration - Robust implementation with polling
"""
import asyncio
import logging
import uuid
import time
from typing import Dict, Any, Optional, Callable, Awaitable
import aiohttp
from aiohttp.resolver import AsyncResolver
from dataclasses import dataclass, field
from datetime import datetime

logger = logging.getLogger(__name__)


# Type for payment success callback
PaymentSuccessCallback = Callable[[int, str, str], Awaitable[None]]


@dataclass
class Invoice:
    """Invoice data class"""
    invoice_id: str  # CryptoBot invoice ID (e.g., "IV45156183")
    user_id: int
    package_name: str
    amount_rub: float
    amount_crypto: float
    asset: str
    status: str = "pending"
    payload: str = ""  # Our internal payload for matching (e.g., "cryptobot_xxx")
    created_at: datetime = field(default_factory=datetime.now)


class CryptoBotPayment:
    """CryptoBot payment handler with robust networking and polling"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://pay.crypt.bot/api"
        self._rates_cache: Optional[list] = None
        self._cache_timestamp: float = 0
        self._cache_ttl: float = 300  # 5 minutes
        
        # Active invoices for polling
        self._active_invoices: Dict[str, Invoice] = {}
        
        # Polling task
        self._polling_task: Optional[asyncio.Task] = None
        self._payment_callback: Optional[PaymentSuccessCallback] = None
    
    async def _create_session(self) -> aiohttp.ClientSession:
        """Create aiohttp session with custom connector and public DNS"""
        # Use public DNS servers to bypass broken system DNS
        resolver = AsyncResolver(nameservers=["8.8.8.8", "1.1.1.1"])
        
        connector = aiohttp.TCPConnector(
            force_close=True,
            enable_cleanup_closed=True,
            limit=10,
            ttl_dns_cache=300,
            resolver=resolver
        )
        timeout = aiohttp.ClientTimeout(total=30, connect=10)
        return aiohttp.ClientSession(connector=connector, timeout=timeout)
    
    async def _request_with_retry(
        self, 
        method: str, 
        endpoint: str, 
        max_retries: int = 3,
        **kwargs
    ) -> Optional[Dict]:
        """Make HTTP request with retry logic"""
        last_error = None
        
        for attempt in range(max_retries):
            try:
                async with await self._create_session() as session:
                    url = f"{self.base_url}{endpoint}"
                    headers = {
                        "Crypto-Pay-API-Token": self.api_key,
                        "Content-Type": "application/json"
                    }
                    kwargs.setdefault("headers", headers)
                    
                    async with session.request(method, url, **kwargs) as response:
                        if response.status == 200:
                            result = await response.json()
                            if result.get("ok"):
                                return result.get("result")
                            logger.error(f"API error: {result}")
                            return None
                        else:
                            logger.warning(f"HTTP {response.status}, attempt {attempt + 1}")
                            
            except aiohttp.ClientConnectorError as e:
                last_error = e
                logger.warning(f"Connection error (attempt {attempt + 1}/{max_retries}): {e}")
            except asyncio.TimeoutError as e:
                last_error = e
                logger.warning(f"Timeout (attempt {attempt + 1}/{max_retries}): {e}")
            except Exception as e:
                last_error = e
                logger.error(f"Unexpected error: {e}")
            
            # Exponential backoff
            if attempt < max_retries - 1:
                await asyncio.sleep(2 ** attempt)
        
        logger.error(f"All retries failed: {last_error}")
        return None
    
    async def create_invoice(
        self, 
        amount: float, 
        asset: str = "USDT", 
        description: str = "Payment"
    ) -> Dict[str, Any]:
        """Create CryptoBot invoice"""
        # Convert RUB to crypto
        crypto_amount = await self.convert_rub_to_crypto(amount, asset)
        if crypto_amount is None:
            # Use fixed rate as fallback
            crypto_amount = round(amount / 92.0, 2)
            logger.info(f"Using fallback rate: {amount} RUB = {crypto_amount} {asset}")
        
        invoice_id = f"cryptobot_{uuid.uuid4().hex[:12]}"
        
        data = {
            "asset": asset,
            "amount": str(crypto_amount),
            "description": description,
            "payload": invoice_id
        }
        
        result = await self._request_with_retry("POST", "/createInvoice", json=data)
        
        if result:
            return {
                "success": True,
                "invoice_id": str(result.get("invoice_id", invoice_id)),
                "payload": invoice_id,
                "payment_url": result.get("pay_url", ""),
                "amount": amount,
                "asset": asset,
                "crypto_amount": crypto_amount
            }
        
        # Fallback: return manual payment info
        return {
            "success": False,
            "invoice_id": invoice_id,
            "error": "API unavailable",
            "amount": amount,
            "asset": asset,
            "crypto_amount": crypto_amount
        }
    
    async def get_exchange_rates(self, force_refresh: bool = False) -> Optional[list]:
        """Get exchange rates with caching"""
        current_time = time.time()
        
        # Use cache
        if not force_refresh and self._rates_cache:
            if (current_time - self._cache_timestamp) < self._cache_ttl:
                return self._rates_cache
        
        result = await self._request_with_retry("GET", "/getExchangeRates")
        
        if result:
            valid_rates = [r for r in result if r.get("is_valid", False)]
            self._rates_cache = valid_rates
            self._cache_timestamp = current_time
            return valid_rates
        
        return self._rates_cache
    
    async def convert_rub_to_crypto(self, rub_amount: float, target_asset: str) -> Optional[float]:
        """Convert RUB to crypto"""
        rates = await self.get_exchange_rates()
        
        if not rates:
            return None
        
        for rate in rates:
            if (rate.get("source") == target_asset and 
                rate.get("target") == "RUB" and 
                rate.get("is_valid", False)):
                
                rate_value = float(rate.get("rate", 0))
                if rate_value > 0:
                    crypto_amount = rub_amount / rate_value
                    
                    # Precision mapping
                    precision_map = {
                        "BTC": 8, "ETH": 6, "USDT": 2, "USDC": 2,
                        "TON": 4, "SOL": 6, "BNB": 4, "TRX": 2,
                        "LTC": 6, "DOGE": 4
                    }
                    precision = precision_map.get(target_asset, 4)
                    return round(crypto_amount, precision)
        
        return None
    
    async def check_payment_status(self, invoice_id: str) -> Dict[str, Any]:
        """Check payment status"""
        if invoice_id.isdigit():
            result = await self._request_with_retry(
                "GET", 
                f"/getInvoice?invoice_id={invoice_id}"
            )
            if result:
                status = result.get("status", "active")
                return {
                    "success": True,
                    "status": "paid" if status == "paid" else "pending",
                    "invoice_data": result
                }
        
        # Fallback: get recent invoices
        result = await self._request_with_retry("GET", "/getInvoices?count=100")
        
        if result and result.get("items"):
            for invoice in result["items"]:
                if (str(invoice.get("invoice_id")) == invoice_id or 
                    invoice.get("payload", "").startswith("cryptobot_")):
                    status = invoice.get("status", "active")
                    return {
                        "success": True,
                        "status": "paid" if status == "paid" else "pending",
                        "invoice_data": invoice
                    }
        
        return {"success": True, "status": "pending"}
    
    # ==================== Polling System ====================
    
    def register_callback(self, callback: PaymentSuccessCallback):
        """Register callback for successful payments"""
        self._payment_callback = callback
    
    def add_invoice(self, invoice: Invoice):
        """Add invoice to monitoring"""
        self._active_invoices[invoice.invoice_id] = invoice
        logger.info(f"📋 Added invoice to monitoring:")
        logger.info(f"   - invoice_id: {invoice.invoice_id}")
        logger.info(f"   - payload: {invoice.payload}")
        logger.info(f"   - user_id: {invoice.user_id}")
        logger.info(f"   - package: {invoice.package_name}")
        logger.info(f"   - Total active invoices: {len(self._active_invoices)}")
    
    async def _polling_loop(self):
        """Background polling loop - checks for paid invoices"""
        logger.info("🔄 Payment polling loop started!")
        
        while True:
            try:
                logger.info(f"Polling... Active invoices: {len(self._active_invoices)}")
                
                # Get only paid invoices - more efficient
                result = await self._request_with_retry(
                    "GET", 
                    "/getInvoices?status=paid&count=50"
                )
                
                if result:
                    paid_invoices = result.get("items", [])
                    logger.info(f"API returned {len(paid_invoices)} paid invoices")
                    
                    if paid_invoices:
                        for paid in paid_invoices:
                            paid_invoice_id = str(paid.get("invoice_id"))
                            payload = paid.get("payload", "")
                            
                            logger.info(f"Checking paid invoice {paid_invoice_id}, payload: {payload}")
                            
                            # Check all active invoices for matching
                            for inv_id, invoice in list(self._active_invoices.items()):
                                if invoice.status == "paid":
                                    continue
                                
                                logger.info(f"Comparing: paid_id={paid_invoice_id} vs inv_id={inv_id} vs invoice.invoice_id={invoice.invoice_id} vs payload={payload} vs invoice.payload={invoice.payload}")
                                
                                # Match by: invoice_id (key in dict), invoice.invoice_id (CryptoBot ID), or payload
                                is_match = (
                                    paid_invoice_id == inv_id or
                                    paid_invoice_id == invoice.invoice_id or
                                    (payload and payload == invoice.payload) or
                                    (payload and payload == inv_id)
                                )
                                
                                if is_match:
                                    invoice.status = "paid"
                                    logger.info(f"✅ Payment confirmed! Invoice {paid_invoice_id} matched, user: {invoice.user_id}, package: {invoice.package_name}")
                                    
                                    if self._payment_callback:
                                        try:
                                            await self._payment_callback(
                                                invoice.user_id,
                                                invoice.package_name,
                                                invoice.amount_crypto
                                            )
                                        except Exception as e:
                                            logger.error(f"Payment callback error: {e}")
                                    break
                else:
                    logger.warning("API returned no result")
                
            except Exception as e:
                logger.error(f"Polling error: {e}")
            
            # Wait 10 seconds between checks for faster response
            await asyncio.sleep(10)
    
    def start_monitoring(self):
        """Start background payment monitoring"""
        if self._polling_task is None or self._polling_task.done():
            self._polling_task = asyncio.create_task(self._polling_loop())
            logger.info("🚀 Payment monitoring task created and started!")
        else:
            logger.warning("Payment monitoring already running")
    
    def stop_monitoring(self):
        """Stop background monitoring"""
        if self._polling_task:
            self._polling_task.cancel()
            self._polling_task = None
            logger.info("Payment monitoring stopped")


# Global instance
_cryptobot: Optional[CryptoBotPayment] = None


def init_crypto_payment(token: str) -> CryptoBotPayment:
    """Initialize CryptoBot payment (singleton - returns existing instance if already initialized)"""
    global _cryptobot
    if _cryptobot is not None:
        logger.info("CryptoBot payment already initialized, returning existing instance")
        return _cryptobot
    _cryptobot = CryptoBotPayment(token)
    logger.info("CryptoBot payment initialized")
    return _cryptobot


def get_crypto_payment() -> Optional[CryptoBotPayment]:
    """Get CryptoBot instance"""
    return _cryptobot


async def create_payment_invoice(
    amount_rub: float,
    amount_usd: float,
    package_name: str,
    user_id: int,
    username: str = None
) -> Optional[dict]:
    """Create payment invoice"""
    cryptobot = get_crypto_payment()
    if not cryptobot:
        logger.error("CryptoBot not initialized")
        return None
    
    # Format username for description
    user_label = f"@{username}" if username else f"User #{user_id}"
    description = f"Пакет {package_name} для {user_label}"
    
    result = await cryptobot.create_invoice(
        amount=amount_rub,
        asset="USDT",
        description=description
    )
    
    if result:
        logger.info(f"create_payment_invoice result: {result}")
        
        # Add to monitoring if successful
        if result.get("success") or result.get("crypto_amount"):
            invoice = Invoice(
                invoice_id=result.get("invoice_id", "unknown"),
                user_id=user_id,
                package_name=package_name,
                amount_rub=amount_rub,
                amount_crypto=result.get("crypto_amount", amount_rub / 92),
                asset="USDT",
                status="pending",
                payload=result.get("payload", "")  # Store payload for matching
            )
            cryptobot.add_invoice(invoice)
            logger.info(f"Invoice created: ID={result.get('invoice_id')}, payload={result.get('payload')}, user={user_id}")
        else:
            logger.warning(f"Invoice creation failed or returned no crypto amount! result={result}")
        
        return {
            "invoice_id": result.get("invoice_id"),
            "invoice_url": result.get("payment_url", ""),
            "amount": result.get("crypto_amount", amount_rub / 92),
            "currency": result.get("asset", "USDT"),
            "status": result.get("status", "pending")
        }
    
    return None


async def check_payment_status(invoice_id: int) -> Optional[str]:
    """Check payment status"""
    cryptobot = get_crypto_payment()
    if not cryptobot:
        return None
    
    result = await cryptobot.check_payment_status(str(invoice_id))
    
    if result.get("success"):
        return result.get("status")
    
    return None
