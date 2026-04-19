"""
AI Analyzer - Market analysis engine using OpenRouter
Enhanced with News Sentiment, Order Book Depth, and Price Action analysis
"""
import asyncio
import json
import logging
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, asdict
from datetime import datetime

from openai import OpenAI

from ..config import settings, trading_config
from ..database import DualMarketData, TradingSignal
from .prompts import ai_prompts
from .swing_prompts import ai_swing_prompts

logger = logging.getLogger(__name__)


@dataclass
class CandleData:
    """Candlestick data for Price Action analysis"""
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    
    def to_dict(self) -> Dict:
        return {
            "time": datetime.fromtimestamp(self.timestamp / 1000).strftime("%H:%M"),
            "open": round(self.open, 6),
            "high": round(self.high, 6),
            "low": round(self.low, 6),
            "close": round(self.close, 6),
            "volume": round(self.volume, 2),
            "body": round(abs(self.close - self.open), 6),
            "upper_wick": round(self.high - max(self.open, self.close), 6),
            "lower_wick": round(min(self.open, self.close) - self.low, 6),
            "is_bullish": self.close > self.open
        }


@dataclass
class OrderBookLevel:
    """Single order book level"""
    price: float
    volume: float


@dataclass
class OrderBookDepth:
    """Order book depth analysis"""
    bid_wall: Optional[OrderBookLevel] = None  # Largest bid
    ask_wall: Optional[OrderBookLevel] = None  # Largest ask
    total_bid_volume: float = 0.0
    total_ask_volume: float = 0.0
    bid_ask_ratio: float = 1.0
    top_5_bids: List[Dict] = None
    top_5_asks: List[Dict] = None
    
    def __post_init__(self):
        if self.top_5_bids is None:
            self.top_5_bids = []
        if self.top_5_asks is None:
            self.top_5_asks = []
    
    def to_dict(self) -> Dict:
        return {
            "bid_wall": {"price": round(self.bid_wall.price, 4), "volume": round(self.bid_wall.volume, 2)} if self.bid_wall else None,
            "ask_wall": {"price": round(self.ask_wall.price, 4), "volume": round(self.ask_wall.volume, 2)} if self.ask_wall else None,
            "total_bid_volume": round(self.total_bid_volume, 2),
            "total_ask_volume": round(self.total_ask_volume, 2),
            "bid_ask_ratio": round(self.bid_ask_ratio, 3),
            "top_5_bids": self.top_5_bids,
            "top_5_asks": self.top_5_asks
        }


@dataclass
class NewsData:
    """News data for sentiment analysis"""
    title: str
    sentiment: str  # POSITIVE, NEGATIVE, NEUTRAL
    impact: str  # HIGH, MEDIUM, LOW
    source: str
    timestamp: str


class AIAnalyzer:
    """AI-powered market analysis engine with News + Order Book + Price Action"""
    
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        
        self.client: Optional[OpenAI] = None
        self._market_data_client = None  # Will be set from scanner
    
    def set_market_data_client(self, client):
        """Set market data client for fetching candles and order book"""
        self._market_data_client = client
    
    def initialize(self) -> bool:
        """Initialize OpenAI client for OpenRouter"""
        if self._initialized:
            return True
        
        try:
            self.client = OpenAI(
                api_key=settings.OPENAI_API_KEY,
                base_url=settings.OPENROUTER_BASE_URL
            )
            self._initialized = True
            logger.info(f"AI Analyzer initialized with model: {settings.OPENAI_MODEL}")
            return True
        
        except Exception as e:
            logger.error(f"Failed to initialize AI Analyzer: {e}")
            return False
    
    async def analyze_market(
        self, 
        market_data: List[DualMarketData],
        global_news: str = None,
        specific_coin_news: List[Dict] = None,
        position_type: str = "Скальп"
    ) -> List[TradingSignal]:
        """
        Analyze market data and generate trading signals.
        
        Args:
            market_data: List of dual market data (spot + futures)
            global_news: Global crypto news summary (optional)
            specific_coin_news: List of coin-specific news (optional)
            position_type: Type of position ("Скальп" or "Свинг")
        """
        if not self._initialized:
            self.initialize()
        
        if self.client is None:
            logger.error("AI client not initialized")
            return []
        
        if not market_data:
            logger.warning("No market data to analyze")
            return []
        
        # Выбор промта в зависимости от типа позиции
        is_swing = position_type == "Свинг"
        prompts = ai_swing_prompts if is_swing else ai_prompts
        
        if is_swing:
            logger.info("Using SWING prompts for analysis")
        else:
            logger.info("Using SCALP prompts for analysis")
        
        try:
            # Step 1: Get news sentiment (simulated if no real API)
            news_analysis = await self._get_news_sentiment(global_news, specific_coin_news)
            
            # Step 2: Build enhanced analysis input with candles and order book
            analysis_input = await self._build_enhanced_analysis_input(market_data)
            
            # Step 3: Build structured prompt
            prompt = self._build_enhanced_prompt(analysis_input, news_analysis)
            
            logger.info(f"Sending enhanced analysis for {len(analysis_input)} symbols to AI (position_type: {position_type})...")
            
            response = await asyncio.to_thread(
                self.client.chat.completions.create,
                model=settings.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": prompts.market_analysis_system},
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"},
                temperature=prompts.temperature,
                max_tokens=prompts.max_tokens
            )
            
            content = response.choices[0].message.content.strip()
            logger.info(f"AI Response: {content[:300]}...")
            
            result = self._parse_json(content)
            if not result:
                logger.warning("AI returned invalid JSON, using fallback...")
                return self._create_fallback_signal(market_data, news_analysis)
            
            signals = self._parse_signals(result, market_data, position_type)
            
            # If AI returned no signals, use fallback
            if not signals:
                logger.info("AI returned 0 signals, using fallback...")
                return self._create_fallback_signal(market_data, news_analysis, position_type)
            
            logger.info(f"AI: {len(signals)} signals generated")
            return signals
        
        except Exception as e:
            logger.error(f"Error in AI analysis: {e}")
            # Use fallback on error
            return self._create_fallback_signal(market_data, news_analysis, position_type)
    
    async def _get_news_sentiment(
        self, 
        global_news: str = None, 
        specific_coin_news: List[Dict] = None
    ) -> Dict[str, Any]:
        """
        Get news sentiment analysis.
        This is a placeholder for real news API integration.
        """
        # Default neutral sentiment if no news provided
        default_sentiment = {
            "global_sentiment": "NEUTRAL",
            "global_summary": "Нет значимых новостей. Рынок в состоянии ожидания.",
            "impact_level": "LOW",
            "coin_specific": []
        }
        
        if global_news:
            # In real implementation, this would analyze the news
            default_sentiment["global_summary"] = global_news
            # Simple keyword-based sentiment (replace with real NLP)
            positive_keywords = ["bull", "rally", "surge", "adoption", "approval", "etf", "partnership"]
            negative_keywords = ["bear", "crash", "hack", "ban", "sec", "investigation", "fraud"]
            
            lower_news = global_news.lower()
            pos_count = sum(1 for kw in positive_keywords if kw in lower_news)
            neg_count = sum(1 for kw in negative_keywords if kw in lower_news)
            
            if pos_count > neg_count:
                default_sentiment["global_sentiment"] = "BULLISH"
                default_sentiment["impact_level"] = "HIGH" if pos_count >= 2 else "MEDIUM"
            elif neg_count > pos_count:
                default_sentiment["global_sentiment"] = "BEARISH"
                default_sentiment["impact_level"] = "HIGH" if neg_count >= 2 else "MEDIUM"
        
        if specific_coin_news:
            default_sentiment["coin_specific"] = specific_coin_news
        
        return default_sentiment
    
    async def _build_enhanced_analysis_input(self, market_data: List[DualMarketData]) -> List[Dict]:
        """
        Build enhanced analysis input with candles and order book data.
        """
        analysis_input = []
        
        for item in market_data:
            # Get candles for Price Action analysis
            candles = await self._get_candles(item.symbol)
            
            # Get order book depth
            orderbook = await self._get_orderbook_depth(item.symbol)
            
            # Analyze price action patterns
            price_action = self._analyze_price_action(candles)
            
            entry = {
                "symbol": item.symbol,
                
                # Basic price data
                "futures_price": round(item.futures_price, 6),
                "spot_price": round(item.spot_price, 6),
                "premium": round(item.premium, 4),
                "price_spread_pct": round(item.price_spread_pct, 4),
                
                # Volatility metrics
                "change_1h": round(item.price_change_1h, 2),
                "change_24h": round(item.price_change_24h, 2),
                "atr_pct": round(item.atr_percent, 2),
                "volume_24h_m": round(item.volume_24h / 1_000_000, 1),
                
                # RSI multi-timeframe
                "rsi_15m": round(item.rsi_15m, 1),
                "rsi_1h": round(item.rsi_1h, 1),
                "rsi_4h": round(item.rsi_4h, 1),
                
                # Order flow
                "spot_imbalance": round(item.spot_imbalance, 3),
                "futures_imbalance": round(item.futures_imbalance, 3),
                
                # Enhanced: Order Book Depth
                "orderbook": orderbook.to_dict() if orderbook else {},
                
                # Enhanced: Last 5 candles for Price Action
                "last_candles": [c.to_dict() for c in candles[-5:]] if candles else [],
                
                # Enhanced: Price Action Analysis
                "price_action": price_action
            }
            
            analysis_input.append(entry)
        
        return analysis_input
    
    async def _get_candles(self, symbol: str, interval: str = "15", limit: int = 10) -> List[CandleData]:
        """Get candlestick data for Price Action analysis"""
        candles = []
        
        try:
            if self._market_data_client:
                klines = await self._market_data_client.get_kline(symbol, interval=interval, limit=limit)
                
                if klines:
                    for k in klines:
                        candles.append(CandleData(
                            timestamp=int(k[0]),
                            open=float(k[1]),
                            high=float(k[2]),
                            low=float(k[3]),
                            close=float(k[4]),
                            volume=float(k[5])
                        ))
        except Exception as e:
            logger.warning(f"Failed to get candles for {symbol}: {e}")
        
        return candles
    
    async def _get_orderbook_depth(self, symbol: str, limit: int = 5) -> Optional[OrderBookDepth]:
        """Get order book depth for analysis"""
        try:
            if self._market_data_client:
                # This would call the actual orderbook API
                # For now, return a placeholder
                # In real implementation: orderbook = await self._market_data_client.get_orderbook(symbol, limit)
                pass
        except Exception as e:
            logger.warning(f"Failed to get orderbook for {symbol}: {e}")
        
        # Return placeholder with imbalance-based estimation
        return None
    
    def _analyze_price_action(self, candles: List[CandleData]) -> Dict[str, Any]:
        """Analyze price action patterns from candles"""
        if len(candles) < 3:
            return {"pattern": "INSUFFICIENT_DATA", "trend": "UNKNOWN"}
        
        patterns = []
        trend = "NEUTRAL"
        
        # Check last 3 candles for patterns
        last = candles[-1]
        prev = candles[-2]
        prev2 = candles[-3] if len(candles) >= 3 else None
        
        # Trend detection (Higher Highs / Lower Lows)
        closes = [c.close for c in candles[-5:]]
        if all(closes[i] < closes[i+1] for i in range(len(closes)-1)):
            trend = "UPTREND"
            patterns.append("HIGHER_HIGHS")
        elif all(closes[i] > closes[i+1] for i in range(len(closes)-1)):
            trend = "DOWNTREND"
            patterns.append("LOWER_LOWS")
        
        # Bullish Engulfing
        if (prev and last and 
            not prev.is_bullish and last.is_bullish and
            last.close > prev.open and last.open < prev.close):
            patterns.append("BULLISH_ENGULFING")
        
        # Bearish Engulfing
        if (prev and last and 
            prev.is_bullish and not last.is_bullish and
            last.close < prev.open and last.open > prev.close):
            patterns.append("BEARISH_ENGULFING")
        
        # Pin Bar (long wick)
        if last:
            body = abs(last.close - last.open)
            upper_wick = last.high - max(last.open, last.close)
            lower_wick = min(last.open, last.close) - last.low
            
            if lower_wick > body * 2 and last.is_bullish:
                patterns.append("BULLISH_PIN_BAR")
            elif upper_wick > body * 2 and not last.is_bullish:
                patterns.append("BEARISH_PIN_BAR")
        
        return {
            "pattern": patterns[0] if patterns else "NO_PATTERN",
            "all_patterns": patterns,
            "trend": trend,
            "last_candle_bullish": last.is_bullish if last else None
        }
    
    def _build_enhanced_prompt(self, analysis_input: List[Dict], news_analysis: Dict) -> str:
        """Build enhanced prompt with quality-focused analysis"""
        
        # Section 1: News
        news_section = f"""
## 📰 NEWS SENTIMENT
**Sentiment:** {news_analysis.get('global_sentiment', 'NEUTRAL')}
**Summary:** {news_analysis.get('global_summary', 'No significant news')}
"""
        
        # Section 2: Market Data - focused on key metrics
        data_section = "\n## 📊 USDT PERPETUAL MARKET DATA\n\n"
        
        for item in analysis_input[:15]:  # Analyze up to 15 symbols
            # Determine signal quality indicators (relaxed conditions)
            rsi_long_signal = item['rsi_1h'] < 55
            rsi_short_signal = item['rsi_1h'] > 45
            ob_long_signal = item['spot_imbalance'] > 1.0
            ob_short_signal = item['spot_imbalance'] < 1.0
            
            data_section += f"""### {item['symbol']}
**Price:** {item['futures_price']} | **Change:** 1h={item['change_1h']:+.1f}% | 24h={item['change_24h']:+.1f}%
**RSI:** 15m={item['rsi_15m']:.0f} | 1h={item['rsi_1h']:.0f} | 4h={item['rsi_4h']:.0f}
**Order Flow:** Spot Imb={item['spot_imbalance']:.2f} | Futures Imb={item['futures_imbalance']:.2f}
**Signals:** {'🟢 LONG' if rsi_long_signal and ob_long_signal else '🔴 SHORT' if rsi_short_signal and ob_short_signal else '⚪ NEUTRAL'}

"""
        
        # Section 3: Instructions
        instructions = """
## 🎯 ANALYSIS INSTRUCTIONS

**FIND TRADING OPPORTUNITIES:**

1. **RSI Analysis:**
   - LONG: RSI 1h < 55 (preferably < 50)
   - SHORT: RSI 1h > 45 (preferably > 50)

2. **Order Flow:**
   - LONG: Spot Imbalance > 1.0
   - SHORT: Spot Imbalance < 1.0

3. **Trend:**
   - LONG: Price Change 1h > -1%
   - SHORT: Price Change 1h < 1%

**Return JSON:**
{
  "market_sentiment": "BULLISH|BEARISH|NEUTRAL",
  "news_impact": "Brief summary",
  "signals": [
    {
      "symbol": "BTCUSDT",
      "side": "long",
      "confidence": 70,
      "tp_atr": 2.5,
      "sl_atr": 1.2,
      "reasoning": "Brief explanation"
    }
  ]
}

**FIND AT LEAST 1 SIGNAL! Analyze RSI and find opportunities.**
"""
        
        return f"{news_section}\n{data_section}\n{instructions}"
    
    def _parse_json(self, content: str) -> Optional[Dict]:
        """Parse JSON from AI response"""
        try:
            if content.startswith("```json"):
                content = content[7:-3]
            elif content.startswith("```"):
                content = content[3:-3]
            
            return json.loads(content)
        
        except json.JSONDecodeError as e:
            logger.error(f"JSON decode error: {e}, content: {content[:200]}...")
            return None
        except Exception as e:
            logger.error(f"JSON parse error: {e}")
            return None
    
    def _parse_signals(self, result: Dict, market_data: List[DualMarketData], position_type: str = "Скальп") -> List[TradingSignal]:
        """Parse signals from AI response with RSI filter check"""
        signals = []
        
        # Определяем тип торговли
        is_swing = position_type == "Свинг"
        
        for s in result.get("signals", []):
            try:
                symbol = s.get("symbol", "")
                if not symbol:
                    continue
                
                market_item = next((m for m in market_data if m.symbol == symbol), None)
                if not market_item:
                    logger.warning(f"Market data not found for {symbol}")
                    continue
                
                entry_price = s.get("entry", market_item.futures_price)
                side = s.get("side", "long").lower()
                
                # RSI ФИЛЬТР: Проверяем блокировки по RSI
                if side == "long" and getattr(market_item, 'long_blocked', False):
                    logger.warning(f"LONG signal for {symbol} BLOCKED: {getattr(market_item, 'block_reason', 'RSI overbought')}")
                    continue
                
                if side == "short" and getattr(market_item, 'short_blocked', False):
                    logger.warning(f"SHORT signal for {symbol} BLOCKED: {getattr(market_item, 'block_reason', 'RSI oversold')}")
                    continue
                
                # ATR-based TP/SL
                atr_value = entry_price * (market_item.atr_percent / 100)
                
                # Для свинга используем большие множители ATR, для скальпа - стандартные
                if is_swing:
                    # Swing: используем большие ATR множители для среднесрочных позиций
                    # TP = 6x ATR (примерно 5-15% от цены), SL = 3x ATR (примерно 2-7% от цены)
                    tp_atr_mult = s.get("tp_atr", trading_config.swing_tp_atr_multiplier)
                    sl_atr_mult = s.get("sl_atr", trading_config.swing_sl_atr_multiplier)
                    
                    # Проверяем, передал ли AI структурные уровни
                    ai_take_profit = s.get("take_profit")
                    ai_stop_loss = s.get("stop_loss")
                    
                    if side == "long":
                        # Если AI передал конкретные уровни - используем их, иначе ATR
                        if ai_take_profit and isinstance(ai_take_profit, list) and len(ai_take_profit) > 0:
                            tp = float(ai_take_profit[0])
                        elif ai_take_profit:
                            tp = float(ai_take_profit)
                        else:
                            tp = entry_price + (atr_value * tp_atr_mult)
                        
                        if ai_stop_loss:
                            sl = float(ai_stop_loss)
                        else:
                            sl = entry_price - (atr_value * sl_atr_mult)
                    else:
                        if ai_take_profit and isinstance(ai_take_profit, list) and len(ai_take_profit) > 0:
                            tp = float(ai_take_profit[0])
                        elif ai_take_profit:
                            tp = float(ai_take_profit)
                        else:
                            tp = entry_price - (atr_value * tp_atr_mult)
                        
                        if ai_stop_loss:
                            sl = float(ai_stop_loss)
                        else:
                            sl = entry_price + (atr_value * sl_atr_mult)
                    
                    # Валидация: TP должен быть дальше от входа чем SL (RR минимум 1:1.5)
                    tp_distance = abs(tp - entry_price)
                    sl_distance = abs(sl - entry_price)
                    
                    if tp_distance < sl_distance * 1.5:
                        logger.warning(f"Swing {symbol}: TP too close, adjusting for RR 1:2")
                        if side == "long":
                            tp = entry_price + (sl_distance * 2.0)
                        else:
                            tp = entry_price - (sl_distance * 2.0)
                else:
                    # Для скальпа используем ATR
                    tp_atr_mult = s.get("tp_atr", trading_config.tp_atr_multiplier)
                    sl_atr_mult = s.get("sl_atr", trading_config.sl_atr_multiplier)
                    
                    if side == "long":
                        tp = entry_price + (atr_value * tp_atr_mult)
                        sl = entry_price - (atr_value * sl_atr_mult)
                    else:
                        tp = entry_price - (atr_value * tp_atr_mult)
                        sl = entry_price + (atr_value * sl_atr_mult)
                
                confidence = s.get("confidence", s.get("confidence_score", 70))
                
                # Проверка минимального confidence (от 70 до 90)
                if confidence < 70:
                    logger.warning(f"Signal {symbol} has confidence {confidence} < 70, skipping")
                    continue
                
                # Динамический выбор плеча на основе объема
                # Для монет с объемом < 20M USDT снижаем плечо до 10x
                volume_24h = market_item.volume_24h
                leverage = s.get("leverage", trading_config.default_leverage)
                
                if volume_24h < 20_000_000 and leverage > 10:
                    logger.info(f"Reducing leverage for {symbol} from {leverage}x to 10x (volume={volume_24h/1_000_000:.1f}M)")
                    leverage = 10
                
                # Ограничиваем максимальное плечо
                leverage = min(leverage, trading_config.max_leverage)
                
                signal = TradingSignal(
                    symbol=symbol,
                    side=side,
                    leverage=leverage,
                    entry=entry_price,
                    tp=round(tp, 6),
                    sl=round(sl, 6),
                    confidence_score=float(confidence),
                    reasoning=s.get("reasoning", s.get("comment", "AI signal")),
                    current_price=entry_price,
                    strategy=s.get("strategy", "NEWS_OB_PA"),
                    error_prevention=s.get("error_prevention", "")
                )
                signals.append(signal)
            
            except Exception as e:
                logger.error(f"Error parsing signal: {e}")
                continue
        
        return signals
    
    def _create_fallback_signal(
        self, 
        market_data: List[DualMarketData], 
        news_analysis: Dict = None,
        position_type: str = "Скальп"
    ) -> List[TradingSignal]:
        """Create fallback signal with relaxed conditions"""
        if not market_data:
            return []
        
        is_swing = position_type == "Свинг"
        news_sentiment = news_analysis.get('global_sentiment', 'NEUTRAL') if news_analysis else 'NEUTRAL'
        
        best_long = None
        best_long_score = 0
        best_short = None
        best_short_score = 0
        
        for item in market_data:
            # RSI FILTER: Skip if blocked
            long_blocked = getattr(item, 'long_blocked', False)
            short_blocked = getattr(item, 'short_blocked', False)
            
            # Score for LONG (higher is better) - relaxed conditions
            if not long_blocked:
                long_score = 0
                if item.rsi_1h < 55:  # RSI not overbought
                    long_score += 25
                if item.rsi_1h < 45:  # Oversold
                    long_score += 15
                if item.spot_imbalance > 1.0:  # Buyers active
                    long_score += 20
                if item.price_change_1h > -1:  # Not crashing
                    long_score += 20
                if item.price_change_24h > -5:  # Not in deep downtrend
                    long_score += 20
                
                if long_score > best_long_score:
                    best_long = item
                    best_long_score = long_score
            
            # Score for SHORT (higher is better) - relaxed conditions
            if not short_blocked:
                short_score = 0
                if item.rsi_1h > 45:  # RSI not oversold
                    short_score += 25
                if item.rsi_1h > 55:  # Overbought
                    short_score += 15
                if item.spot_imbalance < 1.0:  # Sellers active
                    short_score += 20
                if item.price_change_1h < 1:  # Not pumping
                    short_score += 20
                if item.price_change_24h < 5:  # Not in deep uptrend
                    short_score += 20
                
                if short_score > best_short_score:
                    best_short = item
                    best_short_score = short_score
        
        # Select best signal based on news and scores
        best_item = None
        side = None
        confidence = 70
        
        if news_sentiment == "BULLISH" and best_long and best_long_score >= 40:
            best_item = best_long
            side = "long"
            confidence = min(70 + best_long_score // 3, 85)
        elif news_sentiment == "BEARISH" and best_short and best_short_score >= 40:
            best_item = best_short
            side = "short"
            confidence = min(70 + best_short_score // 3, 85)
        elif news_sentiment == "NEUTRAL":
            if best_long_score >= best_short_score and best_long_score >= 40:
                best_item = best_long
                side = "long"
                confidence = min(70 + best_long_score // 3, 85)
            elif best_short_score >= 40:
                best_item = best_short
                side = "short"
                confidence = min(70 + best_short_score // 3, 85)
        
        # If still no signal, pick the best available
        if not best_item:
            if best_long_score >= best_short_score and best_long:
                best_item = best_long
                side = "long"
                confidence = 70
            elif best_short:
                best_item = best_short
                side = "short"
                confidence = 70
        
        if not best_item:
            logger.info("No fallback signal found (all blocked by RSI filter or low scores)")
            return []
        
        entry_price = best_item.futures_price
        atr_value = entry_price * (best_item.atr_percent / 100)
        
        # Используем разные множители ATR для свинга и скальпа
        if is_swing:
            tp_mult = trading_config.swing_tp_atr_multiplier  # 6.0
            sl_mult = trading_config.swing_sl_atr_multiplier  # 3.0
        else:
            tp_mult = 2.5
            sl_mult = 1.2
        
        if side == "long":
            tp = entry_price + (atr_value * tp_mult)
            sl = entry_price - (atr_value * sl_mult)
        else:
            tp = entry_price - (atr_value * tp_mult)
            sl = entry_price + (atr_value * sl_mult)
        
        # Динамический выбор плеча на основе объема для fallback
        leverage = trading_config.default_leverage
        if best_item.volume_24h < 20_000_000 and leverage > 10:
            logger.info(f"Fallback: Reducing leverage for {best_item.symbol} from {leverage}x to 10x (volume={best_item.volume_24h/1_000_000:.1f}M)")
            leverage = 10
        leverage = min(leverage, trading_config.max_leverage)
        
        strategy_name = "FALLBACK_SWING" if is_swing else "FALLBACK_RELAXED"
        
        signal = TradingSignal(
            symbol=best_item.symbol,
            side=side,
            leverage=leverage,
            entry=entry_price,
            tp=round(tp, 6),
            sl=round(sl, 6),
            confidence_score=float(confidence),
            reasoning=f"FALLBACK: RSI 1h={best_item.rsi_1h:.1f}, RSI 4h={best_item.rsi_4h:.1f}, Spot Imb={best_item.spot_imbalance:.2f}, 1h Change={best_item.price_change_1h:+.1f}%",
            current_price=entry_price,
            strategy=strategy_name,
            error_prevention="Relaxed fallback signal"
        )
        
        logger.info(f"Fallback signal ({position_type}): {best_item.symbol} {side} (score={best_long_score if side=='long' else best_short_score})")
        return [signal]


# Singleton instance
ai_analyzer = AIAnalyzer()


# ==================== Single Coin Analysis ====================

async def analyze_single_coin_signal(symbol: str) -> Optional[TradingSignal]:
    """
    Analyze a single coin and return a trading signal.
    
    Args:
        symbol: Trading symbol (e.g., 'BTCUSDT')
        
    Returns:
        TradingSignal or None if no signal available
    """
    from ..exchange import market_data
    
    try:
        # Get market data for this symbol
        dual_data = await market_data.get_dual_market_data(symbol)
        
        if not dual_data:
            return None
        
        # Set market data client for the analyzer
        if market_data._client:
            ai_analyzer.set_market_data_client(market_data._client)
        
        # Analyze the single coin
        signals = await ai_analyzer.analyze_market([dual_data])
        
        if signals:
            return signals[0]
        
        return None
    
    except Exception as e:
        logger.error(f"Error analyzing {symbol}: {e}")
        return None
