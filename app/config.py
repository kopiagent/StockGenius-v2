"""
StockGenius — Configuration
All secrets are read from environment variables. No hardcoded credentials.
"""
import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ─── Server ───────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8798
    DEBUG: bool = False

    # ─── Database (NO default credentials) ─
    DATABASE_URL: str = ""        # postgresql://user:pass@host/db
    REDIS_URL: str = ""           # redis://host:6379/0

    # ─── LLM Providers (env-only) ─────────
    KOPI_API_KEY: str = ""
    KOPI_BASE_URL: str = "https://kopiaiagent.com/v1"
    KOPI_MODEL: str = "kopi-o"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-4-20250514"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-1.5-pro"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3"

    # ─── Data Sources (env-only) ──────────
    ALPACA_KEY_ID: str = ""
    ALPACA_SECRET: str = ""
    ALPHA_VANTAGE_API_KEY: str = ""
    FINNHUB_KEY: str = ""
    YAHOO_BASE_URL: str = "https://query1.finance.yahoo.com"

    # ─── Scoring Weights ──────────────────
    SCORE_WEIGHTS: dict = {
        "technical": 0.20, "fundamental": 0.15, "valuation": 0.15,
        "news": 0.10, "sentiment": 0.10, "macro": 0.10,
        "options": 0.10, "institution": 0.10,
    }

    # ─── Cache TTLs (seconds) ─────────────
    CACHE_TTL_QUOTE: int = 120
    CACHE_TTL_CHART: int = 300
    CACHE_TTL_FUNDAMENTALS: int = 600
    CACHE_TTL_ANALYSIS: int = 300

    # ─── Defaults ─────────────────────────
    DEFAULT_WATCHLIST: list = ["AAPL", "MSFT", "NVDA", "AMZN", "TSLA", "META", "GOOGL"]
    INDICES: dict = {
        "^GSPC": "S&P 500", "^IXIC": "NASDAQ", "^DJI": "Dow Jones",
        "^VIX": "VIX", "^RUT": "Russell 2000",
    }

    class Config:
        env_file = ".env"
        # Map env var names to fields (case-insensitive)
        env_nested_delimiter = "__"

    @property
    def llm_chain(self) -> list:
        """Build LLM chain from available keys."""
        chain = []
        if self.KOPI_API_KEY:
            chain.append({"provider": "kopi", "model": self.KOPI_MODEL})
        if self.OPENAI_API_KEY:
            chain.append({"provider": "openai", "model": self.OPENAI_MODEL})
        if self.ANTHROPIC_API_KEY:
            chain.append({"provider": "anthropic", "model": self.ANTHROPIC_MODEL})
        if not chain:
            chain.append({"provider": "ollama", "model": self.OLLAMA_MODEL})
        return chain

    @property
    def is_configured(self) -> bool:
        """Check if minimum required settings are present."""
        return bool(self.DATABASE_URL and (self.KOPI_API_KEY or self.OPENAI_API_KEY))


settings = Settings()

# Backward-compat aliases (read-only, from settings)
DATABASE_URL = settings.DATABASE_URL
REDIS_URL = settings.REDIS_URL
KOPI_KEY = settings.KOPI_API_KEY
KOPI_BASE = settings.KOPI_BASE_URL
ALPACA_KEY_ID = settings.ALPACA_KEY_ID
ALPACA_SECRET = settings.ALPACA_SECRET
FINNHUB_KEY = settings.FINNHUB_KEY
SCORE_WEIGHTS = settings.SCORE_WEIGHTS
DEFAULT_WATCHLIST = settings.DEFAULT_WATCHLIST
INDICES = settings.INDICES
PORT = settings.PORT
LLM_CHAIN = settings.llm_chain
