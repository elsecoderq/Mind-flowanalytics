# 🤖 AI-Trading System for Bybit

Professional autonomous AI-Trading System with comprehensive Telegram Bot interface.

## 🌟 Features

### AI Trading Engine
- **GPT-4o Market Analysis**: Advanced market sentiment analysis using OpenAI's GPT-4o
- **Automated Market Scanner**: Scans top 100 Bybit pairs every 10 minutes
- **High-Confidence Signals**: Executes trades only when confidence score > 90%
- **Risk Management**: Configurable leverage, position limits, and daily loss limits

### Telegram Bot Interface
- **📊 Statistics Dashboard**: Real-time PnL, balance, and performance metrics
- **🚀 Auto-Trading Menu**: Configure leverage and toggle trading on/off
- **🧠 AI Recommendations**: Get instant market sentiment analysis
- **🛑 Panic Close**: Instant close all positions and cancel orders

### Database & Tracking
- **Trade History**: Complete record of all trades with entry/exit prices
- **PnL Calculation**: Realized and unrealized profit/loss tracking
- **Performance Metrics**: Win rate, average trade duration, best/worst trades
- **Balance History**: Historical balance snapshots

## 📁 Project Structure

```
ai-trading-system/
├── config.py           # Configuration and environment variables
├── database.py         # SQLite database management
├── bybit_handler.py    # Bybit API integration
├── ai_trader.py        # AI market analysis engine
├── bot_main.py         # Telegram bot interface
├── requirements.txt    # Python dependencies
├── .env.example        # Environment configuration template
└── README.md           # This file
```

## 🚀 Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
```

Edit `.env` and add your API keys:

```env
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_ADMIN_ID=your_user_id
BYBIT_API_KEY=your_bybit_api_key
BYBIT_API_SECRET=your_bybit_api_secret
OPENAI_API_KEY=your_openai_api_key
```

### 3. Run the Bot

```bash
python bot_main.py
```

## 📱 Telegram Bot Commands

| Button | Description |
|--------|-------------|
| 📊 Статистика | Show trading statistics and PnL |
| 🚀 Авто-трейдинг | Open auto-trading submenu |
| 🧠 Рекомендация ИИ | Get AI market analysis |
| 🛑 PANIC CLOSE | Close all positions immediately |
| ⚙️ Настройки | View system settings |
| 9 | Return to main menu |

## ⚙️ Configuration Options

### Trading Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `DEFAULT_LEVERAGE` | 5 | Default trading leverage |
| `MAX_LEVERAGE` | 20 | Maximum allowed leverage |
| `MIN_CONFIDENCE_SCORE` | 90.0 | Minimum AI confidence for trade execution |
| `TRADE_AMOUNT_USDT` | 100 | Trade amount in USDT |
| `MAX_OPEN_POSITIONS` | 3 | Maximum concurrent positions |
| `DAILY_LOSS_LIMIT` | 500 | Daily loss limit in USDT |

### Scanner Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `SCAN_INTERVAL_MINUTES` | 10 | Market scan interval |
| `TOP_PAIRS_COUNT` | 100 | Number of pairs to analyze |

## 🧠 AI Prompt Strategy

The AI acts as a risk-averse quant trader, analyzing:

1. **Price Anomalies**: Unusual price movements and patterns
2. **RSI Extremes**: Overbought (>70) and oversold (<30) conditions
3. **Funding Rate Divergences**: Positive/negative funding rate signals
4. **Volume Spikes**: Unusual trading volume
5. **Liquidation Zones**: Areas where positions may be liquidated

### Expected AI Response Format

```json
{
    "signals": [
        {
            "symbol": "BTCUSDT",
            "side": "long",
            "leverage": 5,
            "entry": 50000.00,
            "tp": 50500.00,
            "sl": 49500.00,
            "confidence_score": 95.5,
            "reasoning": "RSI oversold at 28, funding rate positive..."
        }
    ],
    "market_sentiment": "bullish",
    "risk_level": "low",
    "summary": "Market overview..."
}
```

## ⚠️ Risk Disclaimer

**TRADING CRYPTOCURRENCIES INVOLVES HIGH RISK!**

- Never trade with money you can't afford to lose
- Always test on testnet first
- The AI is a tool, not a financial advisor
- Monitor the bot regularly
- Set appropriate stop losses

## 🔒 Security

- All API keys are stored in `.env` file (not in code)
- Never share your API keys or tokens
- Use testnet for development and testing
- Set up IP restrictions on Bybit API keys

## 🛠️ Development

### Adding New Features

1. **New Indicators**: Extend `ai_trader.py` with additional technical indicators
2. **New Exchanges**: Create a new handler similar to `bybit_handler.py`
3. **Database Tables**: Add new tables in `database.py` `_init_db()` method

### Testing

```bash
# Run tests
pytest tests/

# Run with coverage
pytest --cov=ai_trading tests/
```

## 📊 Database Schema

### trades table
- `id`, `symbol`, `side`, `leverage`, `entry_price`, `exit_price`
- `quantity`, `pnl`, `pnl_percentage`, `status`
- `open_time`, `close_time`, `confidence_score`, `ai_reasoning`

### balance_history table
- `id`, `balance`, `timestamp`, `source`

### settings table
- `key`, `value`, `updated_at`

### performance_stats table
- `id`, `date`, `trades_count`, `total_pnl`, `win_rate`
- `best_symbol`, `worst_symbol`

## 📝 License

MIT License - Use at your own risk!

## 🤝 Contributing

Pull requests are welcome. For major changes, please open an issue first.

## 📧 Support

For issues and questions, please open a GitHub issue.

---

**Happy Trading! 🚀**
