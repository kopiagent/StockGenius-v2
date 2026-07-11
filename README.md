# StockGenius v2

AI-powered stock research platform combining deterministic multi-dimensional scoring with multi-agent LLM analysis.

## Features

**8-Dimension Scoring Engine** — Pure mathematical scoring (0–100) across technical, fundamental, valuation, news, sentiment, macro, options, and institutional dimensions. LLM agents explain scores but never alter them. Dimensions lacking data sources are excluded from the weighted composite and flagged with `confidence: 0`.

**Multi-Agent Analysis Pipeline** — Five specialized LLM agents process scoring data in sequence:

```
Data Agent → Bull Agent → Bear Agent → Risk Agent → Compliance Agent → Judge Agent
```

The Judge synthesizes all perspectives into a structured verdict with price targets and confidence levels.

**Backtesting** — Run historical strategy tests (mean reversion, momentum, buy-and-hold) against real price data with configurable parameters.

**Alerts** — Create price-based alert rules (e.g. `price_above`, `price_below`) with automatic trigger detection against live market data.

**Portfolio Tracking** — Track positions with live P&L calculations.

**Market Data** — Real-time quotes, candlestick charts, fundamentals, stock screener, and market-wide technical signals via yfinance.

**Multi-Provider LLM Routing** — Automatic failover across KOPI, OpenAI, Anthropic, and Ollama with health tracking.

## Architecture

```
┌──────────────────────────────────────────────────────┐
│                  FastAPI Application                   │
│                    (port 8798)                         │
├──────────────────────────────────────────────────────┤
│  REST API (/api/v1/)                                  │
│  Market · Analysis · Portfolio · Backtest · Alerts    │
├───────────┬───────────┬───────────┬──────────────────┤
│  Scoring  │  Agents   │    LLM    │  Data Services   │
│  Engine   │  (6)      │  Router   │  Yahoo Finance   │
│  8 dims   │  Bull/    │  Multi-   │  (reference      │
│  Pure math│  Bear/    │  provider │   quotes)        │
│           │  Risk/    │  Failover │                   │
│           │  Judge    │           │                   │
├───────────┴───────────┴───────────┴──────────────────┤
│    PostgreSQL (asyncpg) + Redis (async cache)         │
└──────────────────────────────────────────────────────┘
```

## Quick Start

### Prerequisites

- Python 3.10+
- PostgreSQL 14+
- Redis 6+

### Install

```bash
git clone https://github.com/kopiagent/StockGenius-v2.git
cd StockGenius-v2
pip install -r requirements.txt
```

### Configure

```bash
cp .env.example .env
```

Edit `.env` with your credentials:

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `REDIS_URL` | Yes | Redis connection string |
| `KOPI_API_KEY` | One LLM key | KOPI AI API key |
| `OPENAI_API_KEY` | at minimum | OpenAI API key |
| `ANTHROPIC_API_KEY` | | Anthropic API key |

All configuration is read from environment variables. No credentials are hardcoded.

### Run

```bash
python run.py
```

- **API** — `http://localhost:8798`
- **Swagger docs** — `http://localhost:8798/docs`
- **Health check** — `http://localhost:8798/api/v1/health`

## API Endpoints

Base URL: `/api/v1/`

### Health

- `GET /api/v1/health` — Service status (PostgreSQL, Redis, LLM connectivity)

### Market Data

- `GET /api/v1/market-overview` — Indices + watchlist summary
- `GET /api/v1/quote/{symbol}` — Real-time quote for a single symbol
- `GET /api/v1/chart/{symbol}` — Candlestick data (configurable period & interval)
- `GET /api/v1/fundamentals/{symbol}` — Fundamentals and technical indicators
- `GET /api/v1/screener` — Stock screener with price filters
- `GET /api/v1/signals` — Market-wide technical signals and sentiment

### Analysis

- `GET /api/v1/ai-analysis/{symbol}` — Full pipeline: deterministic scoring + multi-agent LLM analysis
- `GET /api/v1/scoring/{symbol}` — Deterministic scores only (no LLM, fast)
- `GET /api/v1/llm-status` — LLM provider health status

### Backtest

- `POST /api/v1/backtest` — Run a historical strategy backtest
- `GET /api/v1/backtest/strategies` — List available strategies (mean_reversion, momentum, buy_hold)

### Alerts

- `GET /api/v1/alerts` — List all alert rules
- `POST /api/v1/alerts` — Create a new alert rule
- `DELETE /api/v1/alerts/{symbol}/{condition}` — Delete an alert rule
- `POST /api/v1/alerts/check` — Check all active alerts against current market data

### Reports

- `POST /api/v1/reports` — Generate formatted report (JSON or Markdown)
- `GET /api/v1/reports/{symbol}/markdown` — Quick markdown report for a symbol

### Portfolio

- `GET /api/v1/portfolio` — Current portfolio with live P&L

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.10+, FastAPI, Uvicorn |
| Database | PostgreSQL (asyncpg, SQLAlchemy 2.0) |
| Cache | Redis (async, hiredis) |
| LLM Providers | KOPI AI, OpenAI, Anthropic, Ollama |
| Market Data | yfinance (Yahoo Finance) |
| Frontend | Vanilla JavaScript, Chart.js, Lightweight Charts |
| Config | Pydantic Settings (env-only) |

## Project Structure

```
StockGenius-v2/
├── app/
│   ├── main.py              # FastAPI app + lifecycle hooks
│   ├── config.py            # Pydantic settings (env-only)
│   ├── database.py          # Async PostgreSQL + Redis
│   ├── scoring/
│   │   └── engine.py        # 8-dimension scoring engine
│   ├── agents/
│   │   ├── pipeline.py      # Agent orchestration
│   │   ├── base.py          # Base agent class
│   │   ├── bull_agent.py    # Bull case analysis
│   │   ├── bear_agent.py    # Bear case analysis
│   │   ├── risk_agent.py    # Risk assessment
│   │   ├── compliance.py    # Compliance check
│   │   ├── judge_agent.py   # Final verdict synthesis
│   │   └── data_agent.py    # Data aggregation
│   ├── llm/
│   │   └── router.py        # Multi-provider LLM router with failover
│   ├── routers/
│   │   ├── market.py        # Market data endpoints
│   │   ├── analysis.py      # Analysis endpoints
│   │   ├── portfolio.py     # Portfolio endpoints
│   │   ├── backtest.py      # Backtest endpoints
│   │   ├── alerts.py        # Alert endpoints
│   │   └── reports.py       # Report generation
│   ├── services/
│   │   ├── data_service.py  # Yahoo Finance data fetching
│   │   └── backtest_service.py
│   └── models/
│       ├── schemas.py       # Pydantic request/response models
│       └── db_models.py     # SQLAlchemy ORM models
├── frontend/                # Web UI (vanilla JS)
├── .env.example             # Environment variable template
├── requirements.txt
└── run.py                   # Entry point
```

## Disclaimer

This software is for educational and research purposes only. It does not constitute investment advice. Always verify data from multiple sources before making financial decisions.

## License

MIT
