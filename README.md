# StockGenius v2

**AI-powered stock research platform** with deterministic multi-dimensional scoring and multi-agent LLM analysis.

> **Status: Early-stage prototype (~35-40% complete). Not production-ready. Do not use for real trading decisions.**

---

## What This Is

StockGenius v2 is a **research and analysis prototype** that combines quantitative scoring with LLM-driven narrative analysis. It is designed to become the research engine module within the [KOPI AI](https://github.com/kopiagent) ecosystem, integrated with EVE Finance for account management.

### What It Is NOT

- ❌ Not a brokerage or trading platform
- ❌ Not a white-label financial system
- ❌ Not production-ready (no auth, no multi-tenant, no real-time data guarantees)
- ❌ Not suitable for real investment decisions

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                 FastAPI Application                  │
│                   (port 8798)                        │
├─────────────────────────────────────────────────────┤
│  REST API (/api/v1/)                                │
│  Market · Analysis · Portfolio · Backtest · Alerts  │
├──────────┬──────────┬──────────┬────────────────────┤
│ Scoring  │  Agents  │   LLM    │  Data Services     │
│ Engine   │  (6)     │  Router  │  Yahoo Finance     │
│ 8 dims   │          │ Multi-   │  (reference only)  │
│ Pure math│          │ provider │                    │
├──────────┴──────────┴──────────┴────────────────────┤
│  PostgreSQL (7 tables) + Redis (async cache)        │
└─────────────────────────────────────────────────────┘
```

---

## Key Features

### 1. Deterministic 0–100 Scoring Engine

Scores are computed via pure mathematical formulas. The LLM can explain scores but never change them.

| Dimension | Weight | Status |
|-----------|--------|--------|
| Technical | 20% | ✅ RSI, MACD, MA cross, Bollinger |
| Fundamental | 15% | ⚠️ Partial — needs real data API |
| Valuation | 15% | ⚠️ Partial — DCF proxy only |
| News | 10% | ⚠️ Keyword-based sentiment (not FinBERT) |
| Sentiment | 10% | 🔴 Stub — no social data source |
| Macro | 10% | 🔴 Stub — no macro data feed |
| Options | 10% | 🔴 Stub — no options data |
| Institution | 10% | 🔴 Stub — no insider/flow data |

**Data coverage tracking:** Missing dimensions get `confidence: 0` and are excluded from the weighted average. The API returns `data_coverage` percentage so consumers know how complete the score is.

> ⚠️ **Known issue:** Technical indicators (RSI, MACD) use simplified algorithms that may not match TradingView or Bloomberg. See P2 roadmap.

### 2. Multi-Agent Pipeline

```
Data → Bull → Bear → Risk → Compliance → Judge
```

Each agent receives the deterministic scores and produces structured arguments via LLM. The Judge agent synthesizes everything into a final verdict.

### 3. Multi-Model LLM Router

```
KOPI (kopi-o) → OpenAI → Anthropic → Ollama (local)
```

Automatic failover with health tracking.

### 4. Data Layer

- **PostgreSQL** via asyncpg (7 tables for reports, portfolio, alerts, backtests)
- **Redis** async caching with TTL-based invalidation
- **Health checks** that actually verify connectivity

---

## Quick Start

### Prerequisites

- Python 3.10+
- PostgreSQL 14+
- Redis 6+

### Installation

```bash
git clone https://github.com/kopiagent/StockGenius-v2.git
cd StockGenius-v2
pip install -r requirements.txt
```

### Configuration

Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
# Edit .env with your API keys
```

All configuration is read from environment variables. **No credentials are hardcoded.**

### Run

```bash
python run.py
# API at http://localhost:8798
# Docs at http://localhost:8798/docs
```

---

## API Reference

Base URL: `/api/v1/`

### Health
```http
GET /api/v1/health
→ {
    "status": "ok" | "degraded",
    "services": { "postgres": "up", "redis": "up", "llm": "configured" }
  }
```

### Market Data
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/quote/{symbol}` | Reference price (Yahoo Finance) |
| GET | `/chart/{symbol}` | Price chart |
| GET | `/fundamentals/{symbol}` | Fundamentals (limited — see known issues) |
| GET | `/market-overview` | Index summary + watchlist |
| GET | `/screener` | Stock screener |
| GET | `/signals` | Technical signals |

### Analysis
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/ai-analysis/{symbol}` | Full pipeline: scoring + 6 agents |
| GET | `/scoring/{symbol}` | Deterministic scores only (fast) |
| GET | `/llm-status` | LLM provider status |

### Portfolio
| Method | Endpoint | Status | Description |
|--------|----------|--------|-------------|
| GET | `/portfolio` | ✅ Active | Returns empty portfolio (read-only) |
| POST | `/portfolio/add` | 🔴 503 | Disabled — requires auth |
| DELETE | `/portfolio/remove` | 🔴 503 | Disabled — requires auth |

---

## Known Issues & Limitations

### Critical (P0)
- [ ] **No authentication** — all endpoints are public
- [ ] **No user isolation** — no multi-user support
- [ ] **CORS restricted** but no API key required

### Architecture (P1)
- [ ] No Alembic migrations
- [ ] No automated tests
- [ ] No CI/CD pipeline
- [ ] No rate limiting
- [ ] No audit logging

### Data Quality (P1-P2)
- [ ] **Fundamentals are partially static** — only 7 US stocks have data
- [ ] **No real-time data** — Yahoo Finance reference prices only
- [ ] **News sentiment is keyword-based** — not FinBERT or financial NLP
- [ ] **4 of 8 scoring dimensions lack data sources** (sentiment, macro, options, institution)
- [ ] **Technical indicators use simplified algorithms** — may not match standard platforms

### Not Implemented
- [ ] User authentication / authorization
- [ ] Multi-tenant (white-label) support
- [ ] Paper trading with cash accounts
- [ ] Real broker integration
- [ ] Mobile app
- [ ] WebSocket streaming

---

## Project Structure

```
StockGenius/
├── app/
│   ├── main.py              # FastAPI app + lifecycle hooks
│   ├── config.py            # Pydantic settings (env-only, no secrets)
│   ├── database.py          # Async PostgreSQL + Redis
│   ├── scoring/
│   │   └���─ engine.py        # 8-dimension scoring with data coverage
│   ├── agents/
│   │   ├── pipeline.py      # Agent orchestration
│   │   ├── base.py          # Base agent class
│   │   └── *.py             # Individual agents
│   ├── llm/
│   │   └── router.py        # Multi-provider LLM router
│   ├── routers/
│   │   ├── market.py        # Market data endpoints
│   │   ├── analysis.py      # Analysis endpoints
│   │   ├── portfolio.py     # Portfolio (read-only)
│   │   └── *.py             # Other endpoints
│   ├── services/
│   │   └── data_service.py  # Yahoo Finance data fetching
│   └── models/
│       ├── schemas.py       # Pydantic models
│       └── db_models.py     # SQLAlchemy ORM
├── frontend/                # Web UI
├── .env.example             # Template for environment config
├── requirements.txt
└── run.py
```

---

## Roadmap

### P0 — Security & Stability
- [ ] Add authentication (JWT or API key)
- [ ] Add user model with `user_id` on all tables
- [ ] Implement Alembic migrations
- [ ] Add rate limiting
- [ ] Add structured error responses

### P1 — Data Quality
- [ ] Integrate real fundamentals API (SEC EDGAR / Financial Modeling Prep)
- [ ] Replace keyword sentiment with FinBERT
- [ ] Add macro data source (FRED / Alpha Vantage)
- [ ] Add options data source
- [ ] Validate technical indicators against TradingView
- [ ] Add automated tests

### P2 — Product Evolution
- [ ] Integrate with EVE Finance auth system
- [ ] Microservice architecture for research engine
- [ ] Multi-currency portfolio analysis
- [ ] Hong Kong stock support
- [ ] WebSocket real-time updates
- [ ] Mobile-responsive UI

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | FastAPI, Python 3.10 |
| Database | PostgreSQL (asyncpg) |
| Cache | Redis (async) |
| LLM | KOPI (kopi-o), OpenAI, Anthropic |
| Data | Yahoo Finance (reference only) |
| Frontend | Vanilla JS + Chart.js |

---

## License

MIT

---

## Disclaimer

This software is for **educational and research purposes only**. It does not constitute investment advice. The scoring engine and AI analysis may contain errors. Always verify data from multiple sources before making any financial decisions.
