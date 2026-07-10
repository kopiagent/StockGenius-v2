# StockGenius v2

Production-grade AI stock research platform.

## Features
- **Deterministic 0-100 Scoring** across 8 dimensions (Technical, Fundamental, Valuation, News, Sentiment, Macro, Options, Institution)
- **Multi-Agent Pipeline**: Data → Bull → Bear → Risk → Compliance → Judge
- **Multi-Model LLM Router**: KOPI → OpenAI → Anthropic → GLM with automatic fallback
- **Persistent Memory**: PostgreSQL + Redis
- **Paper Portfolio & Backtesting**
- **Price/News/Score Alerts**
- **Versioned REST API** at `/api/v1/`

## Quick Start
```bash
pip install -r requirements.txt
python run.py
# API at http://localhost:8798
# Docs at http://localhost:8798/docs
```

## API Endpoints
| Group | Endpoints |
|-------|-----------|
| Market | quote, chart, fundamentals, market-overview, screener, signals |
| Analysis | ai-analysis/{symbol}, scoring/{symbol}, llm-status |
| Portfolio | positions, add, remove, summary |
| Backtest | run |
| Alerts | rules, triggers |
| Reports | generate, list, get |
