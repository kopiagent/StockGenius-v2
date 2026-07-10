# StockGenius v2

**Production-grade AI stock research platform** with deterministic multi-dimensional scoring, multi-agent analysis pipeline, and multi-model LLM routing.

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-green)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-blue)
![Redis](https://img.shields.io/badge/Redis-7-red)
![License](https://img.shields.io/badge/License-MIT-yellow)

---

## Overview

StockGenius v2 transforms stock research by combining **deterministic quantitative scoring** with **LLM-powered narrative analysis**. The scoring engine computes objective 0–100 scores across 8 dimensions using pure math — the LLM explains but never alters them.

### Architecture

```
                    ┌──────────────────────────────────────────────┐
                    │              FastAPI Application              │
                    │              (port 8798)                      │
                    └──────────────┬───────────────────────────────┘
                                   │
                    ┌──────────────▼───────────────────────────────┐
                    │           REST API (/api/v1/)                │
                    │  Market · Analysis · Portfolio · Backtest    │
                    │  Alerts · Reports · Screener                 │
                    └──────┬───────┬───────┬───────┬───────────────┘
                           │       │       │       │
              ┌────────────▼──┐ ┌──▼───┐ ┌─▼─────┐ ┌▼──────────────┐
              │ Scoring Engine│ │Agents│ │  LLM  │ │ Data Services │
              │  (8 dims)     │ │(6)   │ │Router │ │ Yahoo/Finnhub │
              │  Deterministic│ │      │ │Multi  │ │ Alpaca/AV     │
              └───────────────┘ └──────┘ │Provider└───────────────┘
                                         └──────┘
                    ┌──────────────────────────────────────────────┐
                    │     PostgreSQL (7 tables) + Redis (cache)    │
                    └──────────────────────────────────────────────┘
```

---

## Key Features

### 1. Deterministic 0–100 Scoring Engine

Scores are computed via pure mathematical formulas — **no LLM involved**. The LLM can only explain scores, never change them.

| Dimension | Weight | Key Factors |
|-----------|--------|-------------|
| **Technical** | 20% | RSI(14), MACD crossover, MA20/MA50 golden cross, Bollinger %B |
| **Fundamental** | 15% | P/E ratio, profit margin, revenue growth, EPS trend |
| **Valuation** | 15% | DCF proxy, PEG ratio, sector comparison |
| **News** | 10% | Headline sentiment scoring, news velocity |
| **Sentiment** | 10% | Fear & Greed index, social sentiment |
| **Macro** | 10% | VIX, interest rates, USD strength, sector rotation |
| **Options** | 10% | Put/Call ratio, implied volatility skew |
| **Institution** | 10% | Insider trading patterns, institutional flow |

Each dimension returns `{score: 0-100, confidence: 0-1, factors: [...]}`.

### 2. Multi-Agent Pipeline

Six specialized agents run sequentially, each receiving the deterministic scores plus market data:

```
Data Agent �� Bull Agent → Bear Agent → Risk Agent → Compliance Agent → Judge Agent
```

| Agent | Role |
|-------|------|
| **Data** | Aggregates price, fundamentals, news, macro indicators |
| **Bull** | Builds the strongest bullish case from positive factors |
| **Bear** | Builds the strongest bearish case from negative factors |
| **Risk** | Quantifies downside risk, position sizing, stop-loss levels |
| **Compliance** | Flags volatility warnings, data quality, disclaimers |
| **Judge** | Synthesizes all agents into final verdict + executive summary |

### 3. Multi-Model LLM Router

Routes across providers with automatic health checking and fallback:

```
KOPI (kopi-o) → OpenAI (GPT-4o) → Anthropic (Claude) → GLM → Local (Ollama)
```

- Automatic failover on errors, timeouts, or rate limits
- Health tracking with circuit-breaker pattern
- Per-provider latency monitoring
- JSON mode support for structured agent output

### 4. Persistent Memory

**PostgreSQL** (7 tables):
- `sg_reports` — Full analysis reports with scores + agent outputs
- `sg_watchlists` — User stock watchlists
- `sg_portfolios` — Paper trading portfolios
- `sg_holdings` — Portfolio positions
- `sg_trades` — Trade history
- `sg_alerts` — Alert rules (price, news, score changes)
- `sg_backtests` — Backtest results

**Redis** (layered caching):
- Quotes: 2 min TTL
- Charts: 5 min TTL
- Fundamentals: 10 min TTL
- Analysis: 5 min TTL

### 5. Paper Portfolio & Backtesting

- Virtual cash account with multi-currency support
- Buy/sell with commission modeling
- Historical backtesting with configurable strategies
- Performance analytics: Sharpe ratio, max drawdown, win rate

### 6. Automation & Alerts

- **Price alerts**: Above/below threshold
- **News alerts**: Keyword matching
- **Score alerts**: Composite or dimension score crosses threshold
- **Scheduled reports**: Daily market summary via cron

---

## Quick Start

### Prerequisites

- Python 3.10+
- PostgreSQL 14+
- Redis 6+

### Installation

```bash
git clone https://github.com/LINYIQ66/StockGenius-v2.git
cd StockGenius-v2
pip install -r requirements.txt
```

### Configuration

Set environment variables (or create `.env`):

```bash
# Database
export DATABASE_URL="postgresql://user:pass@localhost/eve_finance"
export REDIS_URL="redis://localhost:6379/0"

# LLM API Keys
export KOPI_API_KEY="your-kopi-key"
export OPENAI_API_KEY="your-openai-key"
export ANTHROPIC_API_KEY="your-anthropic-key"

# Data Sources
export ALPHA_VANTAGE_API_KEY="your-av-key"
export FINNHUB_KEY="your-finnhub-key"
```

### Run

```bash
python run.py
# Server starts at http://localhost:8798
# Interactive docs at http://localhost:8798/docs
```

### Production (systemd)

```bash
cat > /etc/systemd/system/stockgenius-v2.service << 'EOF'
[Unit]
Description=StockGenius v2
After=network.target postgresql.service redis-server.service

[Service]
Type=simple
ExecStart=/usr/bin/python3 /root/StockGenius/run.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl enable stockgenius-v2
systemctl start stockgenius-v2
```

---

## API Reference

Base URL: `http://localhost:8798/api/v1/`

### Health
```http
GET /api/v1/health
→ { "status": "ok", "version": "2.0.0" }
```

### Market Data
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/quote/{symbol}` | Real-time quote |
| GET | `/chart/{symbol}` | Price chart (1d/1w/1mo/3mo/1y) |
| GET | `/fundamentals/{symbol}` | P/E, EPS, margins, growth |
| GET | `/market-overview` | S&P 500, NASDAQ, Dow, VIX + watchlist |
| GET | `/screener` | Stock screener with filters |
| GET | `/signals` | Technical signals across watchlist |

### Analysis
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/ai-analysis/{symbol}` | **Full pipeline** — 8-dim scoring + 6 agents |
| GET | `/scoring/{symbol}` | Deterministic scores only (fast, no LLM) |
| GET | `/llm-status` | LLM router health + provider status |

**AI Analysis Response Structure:**
```json
{
  "symbol": "AAPL",
  "scores": {
    "overall": 54.7,
    "technical": { "score": 55.5, "confidence": 0.6, "factors": [...] },
    "fundamental": { "score": 48.2, "confidence": 0.5, "factors": [...] },
    "valuation": { "score": 35.0, "confidence": 0.4, "factors": [...] },
    ...
  },
  "agents": {
    "bull": { "thesis": "...", "strength": 8, "key_drivers": [...] },
    "bear": { "thesis": "...", "weaknesses": [...] },
    "risk": { "overall_risk": "MODERATE", "stop_loss": 290, ... },
    "compliance": { "flags": [...], "data_quality": "high" },
    "judge": { "executive_summary": "...", "verdict": "HOLD" }
  }
}
```

### Portfolio
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/portfolio/positions` | List all positions |
| POST | `/portfolio/add` | Add a position |
| DELETE | `/portfolio/remove` | Remove a position |
| GET | `/portfolio/summary` | Portfolio summary (NAV, P&L) |

### Backtesting
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/backtest/run` | Run historical backtest |

### Alerts
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/alerts/rules` | List alert rules |
| POST | `/alerts/rules` | Create alert rule |
| GET | `/alerts/triggers` | List triggered alerts |

### Reports
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/reports/generate` | Generate full report |
| GET | `/reports/list` | List saved reports |
| GET | `/reports/{id}` | Get report by ID |

---

## Project Structure

```
StockGenius/
├── app/
│   ├── main.py              # FastAPI app + router registration
│   ├── config.py            # Pydantic settings (env-driven)
│   ├── database.py          # PostgreSQL + Redis connection pools
│   ├── scoring/
│   │   └── engine.py        # 8-dimension deterministic scoring
│   ├── agents/
│   │   ├── pipeline.py      # Agent orchestration (6 agents)
│   │   ├── base.py          # Base agent class
│   │   ├── data_agent.py    # Market data aggregation
│   │   ├── bull_agent.py    # Bullish analysis
│   │   ├── bear_agent.py    # Bearish analysis
│   │   ├── risk_agent.py    # Risk assessment
│   │   ├── compliance.py    # Compliance + disclaimers
│   │   └── judge_agent.py   # Final verdict synthesis
│   ├── llm/
│   │   └── router.py        # Multi-provider LLM router
│   ├── routers/
│   │   ├── market.py        # Market data endpoints
│   │   ├── analysis.py      # Analysis endpoints
│   │   ├── portfolio.py     # Portfolio endpoints
│   │   ├── backtest.py      # Backtest endpoints
│   │   ├── alerts.py        # Alert endpoints
│   │   └── reports.py       # Report endpoints
│   ├── services/
│   │   ├── data_service.py  # Yahoo Finance + multi-source data
│   │   └── backtest_service.py
│   └── models/
│       ├── schemas.py       # Pydantic request/response models
│       └── db_models.py     # SQLAlchemy ORM models
├── frontend/                # Web UI (served at /stock/)
│   ├── index.html           # Main dashboard
│   ├── app.js               # Frontend logic
│   └── nginx-stock.conf     # Nginx config reference
├── requirements.txt
├── run.py                   # Entry point
└── README.md
```

---

## Design Principles

1. **Scores are deterministic** — The same inputs always produce the same scores. LLMs explain but never modify scores.
2. **Graceful degradation** — If an LLM provider is down, agents return fallback responses. If a data source fails, the system uses cached or alternative sources.
3. **Separation of concerns** — Scoring, agents, LLM, data fetching, and API routing are all independent modules.
4. **Production-ready** — systemd service, structured logging, health checks, circuit breakers, Redis caching.

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | FastAPI, Python 3.10 |
| Database | PostgreSQL 15 |
| Cache | Redis 7 |
| LLM | KOPI (kopi-o), OpenAI, Anthropic, Ollama |
| Data | Yahoo Finance, Alpaca, Alpha Vantage, Finnhub |
| Frontend | Vanilla JS + Chart.js + Lightweight Charts |
| Deployment | systemd + Nginx reverse proxy |

---

## Live Demo

- **API**: `http://45.32.109.144:8798/docs`
- **Frontend**: `http://45.32.109.144/stock/`

---

## License

MIT
