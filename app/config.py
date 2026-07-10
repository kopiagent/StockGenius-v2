"""
StockGenius — Configuration
Single source of truth using pydantic-settings.
"""
import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ─── Server ───────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8798
    DEBUG: bool = False

    # ─── Database ────────────────────────
    database_url: str = "postgresql://eve:eve2026secure@localhost/eve_finance"
    redis_url: str = "redis://localhost:6379/0"

    # ─── LLM Providers ───────────────────
    kopi_key: str = "kopi-698d9cf3731cca753891580458e84dae33442c6735267369"
    kopi_base: str = "https://kopiaiagent.com/v1"
    KOPI_API_KEY: str = "kopi-698d9cf3731cca753891580458e84dae33442c6735267369"
    KOPI_BASE_URL: str = "https://kopiaiagent.com/v1"
    KOPI_MODEL: str = "kopi-o"
    openai_api_key: str = ""
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"
    anthropic_api_key: str = ""
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-4-20250514"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-1.5-pro"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3"

    llm_chain: list = [
        {"provider": "kopi", "model": "deepseek-v4-pro"},
        {"provider": "openai", "model": "gpt-4o"},
        {"provider": "anthropic", "model": "claude-sonnet-4-20250514"},
        {"provider": "kopi", "model": "glm-4-plus"},
    ]

    # ─── Data Sources ─────────────────────
    alpaca_key_id: str = "PKNIZEG473HN2TKETLMTNOTHBY"
    alpaca_secret: str = "BgBkVXWqrtRJ4bP9EVxeDUBHLZrca7HRjqXKBBo5S2XP"
    ALPACA_KEY_ID: str = "PKNIZEG473HN2TKETLMTNOTHBY"
    ALPHA_VANTAGE_API_KEY: str = ""
    FINNHUB_KEY: str = ""
    FINNHUB_API_KEY: str = ""
    YAHOO_BASE_URL: str = "https://query1.finance.yahoo.com"

    # ─── Scoring Weights ─────────────────
    score_weights: dict = {
        "technical": 0.20, "fundamental": 0.15, "valuation": 0.15,
        "news": 0.10, "sentiment": 0.10, "macro": 0.10,
        "options": 0.10, "institution": 0.10,
    }
    WEIGHT_TECHNICAL: float = 0.20
    WEIGHT_FUNDAMENTAL: float = 0.15
    WEIGHT_VALUATION: float = 0.15
    WEIGHT_NEWS: float = 0.10
    WEIGHT_SENTIMENT: float = 0.10
    WEIGHT_MACRO: float = 0.10
    WEIGHT_OPTIONS: float = 0.10
    WEIGHT_INSTITUTION: float = 0.10

    # ─── Cache TTLs ──────────────────────
    CACHE_TTL_QUOTE: int = 120
    CACHE_TTL_CHART: int = 300
    CACHE_TTL_FUNDAMENTALS: int = 600
    CACHE_TTL_ANALYSIS: int = 300

    # ─── Defaults ─────────────────────────
    DEFAULT_WATCHLIST: list = ["AAPL", "MSFT", "NVDA", "AMZN", "TSLA", "META", "GOOGL"]
    default_watchlist: list = ["AAPL", "MSFT", "NVDA", "AMZN", "TSLA", "META", "GOOGL"]
    INDICES: dict = {
        "^GSPC": "S&P 500", "^IXIC": "NASDAQ", "^DJI": "Dow Jones",
        "^VIX": "VIX", "^RUT": "Russell 2000",
    }
    indices: dict = {
        "^GSPC": "S&P 500", "^IXIC": "NASDAQ", "^DJI": "Dow Jones",
        "^VIX": "VIX", "^RUT": "Russell 2000",
    }

    class Config:
        env_file = ".env"


settings = Settings()

# Also export constants for backward compat
DATABASE_URL = settings.database_url
REDIS_URL = settings.redis_url
KOPI_KEY = settings.kopi_key
KOPI_BASE = settings.kopi_base
OPENAI_API_KEY = settings.openai_api_key
ANTHROPIC_API_KEY = settings.anthropic_api_key
LLM_CHAIN = settings.llm_chain
ALPACA_KEY_ID = settings.alpaca_key_id
ALPACA_SECRET = settings.alpaca_secret
FINNHUB_KEY = settings.FINNHUB_KEY
SCORE_WEIGHTS = settings.score_weights
DEFAULT_WATCHLIST = settings.DEFAULT_WATCHLIST
INDICES = settings.INDICES
PORT = settings.PORT
