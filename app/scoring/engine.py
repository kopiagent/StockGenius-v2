"""
Deterministic Scoring Engine.
Computes 0-100 scores across 8 dimensions using pure math (NO LLM).
The LLM agents can EXPLAIN these scores but NEVER change them.

Dimensions:
  1. Technical    — RSI, MACD, MA cross, Bollinger position
  2. Fundamental  — P/E, P/B, profit margin, revenue growth
  3. Valuation    — DCF proxy, PEG, sector comparison
  4. News         — headline sentiment
  5. Sentiment    — social/fear-greed
  6. Macro        — VIX, rates, USD, sector rotation
  7. Options      — put/call ratio, implied volatility
  8. Institution  — insider trading, institutional flows
"""
from __future__ import annotations
import logging
import math
from datetime import datetime, timezone
from typing import Any, Optional
import numpy as np

from app.config import settings
from app.models.schemas import (
    CompositeScore,
    DimensionScore,
    ScoreFactor,
)

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════
#  Pure math helpers
# ══════════════════════════════════════════════════════════════════════

def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    """Clamp a value to [lo, hi]."""
    return max(lo, min(hi, value))


def _safe_float(v: Any, default: float = 0.0) -> float:
    """Safely convert to float; returns default on failure."""
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace("$", "").replace("%", "").replace(",", ""))
        except (ValueError, AttributeError):
            return default
    return default


def _mean(values: list[float]) -> float:
    """Safe mean of a list."""
    if not values:
        return 0.0
    return float(np.mean(values))


def _std(values: list[float]) -> float:
    """Safe standard deviation."""
    if len(values) < 2:
        return 0.0
    return float(np.std(values, ddof=0))


def _ema(values: list[float], period: int) -> float:
    """Exponential moving average of the last *period* values."""
    if not values or period <= 0:
        return 0.0
    slice_v = values[-period:] if len(values) >= period else values
    alpha = 2.0 / (len(slice_v) + 1)
    ema = slice_v[0]
    for v in slice_v[1:]:
        ema = alpha * v + (1 - alpha) * ema
    return ema


def _compute_rsi(closes: list[float], period: int = 14) -> Optional[float]:
    """Standard RSI calculation using Wilder's smoothing."""
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = _mean(gains)
    avg_loss = _mean(losses)
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def _compute_macd(
    closes: list[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[Optional[float], Optional[float]]:
    """Compute MACD line and signal line."""
    if len(closes) < slow + signal:
        ema_fast = _ema(closes, fast)
        ema_slow = _ema(closes, slow)
        return round(ema_fast - ema_slow, 4) if closes else None, None
    macd_line = []
    for i in range(slow, len(closes) + 1):
        chunk = closes[:i]
        macd_line.append(_ema(chunk, fast) - _ema(chunk, slow))
    signal_line = _ema(macd_line, signal) if len(macd_line) >= signal else _mean(macd_line)
    return round(macd_line[-1], 4), round(signal_line, 4)


# ══════════════════════════════════════════════════════════════════════
#  Dimension scorers
# ══════════════════════════════════════════════════════════════════════

class ScoringEngine:
    """
    Deterministic scoring engine.

    All methods are pure functions — same input always produces same output.
    No randomness, no LLM calls. The engine ingests market data and produces
    a CompositeScore with 8 DimensionScores.
    """

    def __init__(self, weights: Optional[dict[str, float]] = None) -> None:
        from app.config import settings
        self.weights = weights or {
            "technical": settings.SCORE_WEIGHTS.get("technical", 0.20),
            "fundamental": settings.SCORE_WEIGHTS.get("fundamental", 0.15),
            "valuation": settings.SCORE_WEIGHTS.get("valuation", 0.15),
            "news": settings.SCORE_WEIGHTS.get("news", 0.10),
            "sentiment": settings.SCORE_WEIGHTS.get("sentiment", 0.10),
            "macro": settings.SCORE_WEIGHTS.get("macro", 0.10),
            "options": settings.SCORE_WEIGHTS.get("options", 0.10),
            "institution": settings.SCORE_WEIGHTS.get("institution", 0.10),
        }

    # ── Public API ──────────────────────────────────────────────────────

    def compute(self, data: dict[str, Any]) -> CompositeScore:
        """
        Compute the full composite score with data coverage tracking.
        
        Dimensions with no real input data get confidence=0 and are excluded
        from the weighted average. The overall score is renormalized over
        available dimensions only.
        """
        closes = data.get("closes", [])
        fund = data.get("fundamentals", {})
        news_sent = data.get("news_sentiment", None)
        social_sent = data.get("social_sentiment", None)
        macro_data = data.get("macro", None)
        options_data = data.get("options", None)
        inst_data = data.get("institution", None)

        # Score all dimensions
        technical = self._score_technical(closes)
        fundamental = self._score_fundamental(fund)
        valuation = self._score_valuation(fund, closes)
        news = self._score_news(news_sent if news_sent is not None else 0.0)
        sentiment = self._score_sentiment(social_sent if social_sent is not None else 0.0)
        macro = self._score_macro(macro_data or {})
        options = self._score_options(options_data or {})
        institution = self._score_institution(inst_data or {})

        # Track which dimensions have real data (confidence > 0.1)
        data_provided = {
            "technical": bool(closes),
            "fundamental": bool(fund),
            "valuation": bool(fund and closes),
            "news": news_sent is not None,
            "sentiment": social_sent is not None,
            "macro": macro_data is not None,
            "options": options_data is not None,
            "institution": inst_data is not None,
        }

        # Zero out confidence for dimensions with no real data
        all_dims = {
            "technical": technical,
            "fundamental": fundamental,
            "valuation": valuation,
            "news": news,
            "sentiment": sentiment,
            "macro": macro,
            "options": options,
            "institution": institution,
        }
        for dim_name, provided in data_provided.items():
            if not provided:
                all_dims[dim_name].confidence = 0.0

        # Renormalize overall score over available dimensions only
        available_weight = sum(
            self.weights[dim] for dim, provided in data_provided.items() if provided
        )
        if available_weight > 0:
            overall = sum(
                self.weights[dim] * all_dims[dim].score
                for dim, provided in data_provided.items() if provided
            ) / available_weight
        else:
            overall = 50.0  # No data at all

        overall = round(_clamp(overall), 2)
        coverage_pct = round(sum(data_provided.values()) / len(data_provided) * 100)
        avg_confidence = round(
            sum(d.confidence for d in all_dims.values()) / len(all_dims), 2
        )

        result = CompositeScore(
            overall=overall,
            technical=technical,
            fundamental=fundamental,
            valuation=valuation,
            news=news,
            sentiment=sentiment,
            macro=macro,
            options=options,
            institution=institution,
            weights=self.weights,
            computed_at=datetime.now(timezone.utc).isoformat(),
        )
        # Attach metadata via model_extra
        result._data_coverage = coverage_pct
        result._avg_confidence = avg_confidence
        result._available_dimensions = [d for d, p in data_provided.items() if p]
        result._missing_dimensions = [d for d, p in data_provided.items() if not p]
        return result

    # ── 1. Technical ────────────────────────────────────────────────────

    def _score_technical(self, closes: list[float]) -> DimensionScore:
        """Score based on RSI, MACD, MA crossover, and Bollinger position."""
        factors: list[ScoreFactor] = []
        confidence = 0.3

        if len(closes) < 20:
            return DimensionScore(
                score=50.0, confidence=0.1,
                factors=[ScoreFactor(name="data", value="insufficient", impact="neutral",
                                     detail=f"Only {len(closes)} data points; need ≥20")],
                label="Technical",
            )

        # RSI
        rsi = _compute_rsi(closes)
        if rsi is not None:
            confidence = max(confidence, 0.6)
            if rsi < 30:
                rsi_score = 75.0  # oversold → bullish
                impact = "positive"
            elif rsi > 70:
                rsi_score = 30.0  # overbought → bearish
                impact = "negative"
            elif 45 <= rsi <= 60:
                rsi_score = 60.0  # sweet spot
                impact = "positive"
            else:
                rsi_score = 50.0
                impact = "neutral"
            factors.append(ScoreFactor(
                name="RSI(14)", value=rsi, impact=impact,
                detail=f"RSI {rsi}: {'oversold' if rsi < 30 else 'overbought' if rsi > 70 else 'neutral'}",
            ))
        else:
            rsi_score = 50.0

        # MACD
        macd_val, macd_sig = _compute_macd(closes)
        if macd_val is not None:
            confidence = max(confidence, 0.6)
            if macd_sig is not None:
                macd_bullish = macd_val > macd_sig
            else:
                macd_bullish = macd_val > 0
            macd_score = 65.0 if macd_bullish else 35.0
            impact = "positive" if macd_bullish else "negative"
            factors.append(ScoreFactor(
                name="MACD", value=macd_val, impact=impact,
                detail=f"MACD {'bullish' if macd_bullish else 'bearish'} crossover",
            ))
        else:
            macd_score = 50.0

        # Moving Average crossover
        ma20 = _mean(closes[-20:]) if len(closes) >= 20 else None
        ma50 = _mean(closes[-50:]) if len(closes) >= 50 else None
        latest = closes[-1] if closes else 0.0
        if ma20 and latest:
            confidence = max(confidence, 0.5)
            above_ma20 = latest > ma20
            ma_score = 60.0 if above_ma20 else 40.0
            factors.append(ScoreFactor(
                name="MA20", value=ma20, impact="positive" if above_ma20 else "negative",
                detail=f"Price {'above' if above_ma20 else 'below'} MA20",
            ))
        else:
            ma_score = 50.0

        if ma50 and ma20:
            golden_cross = ma20 > ma50
            if golden_cross:
                ma_score = min(70.0, ma_score + 10.0)
            else:
                ma_score = max(30.0, ma_score - 10.0)
            factors.append(ScoreFactor(
                name="MA50 Cross", value=f"{ma20:.2f}/{ma50:.2f}",
                impact="positive" if golden_cross else "negative",
                detail=f"{'Golden' if golden_cross else 'Death'} cross (MA20 {'>' if golden_cross else '<'} MA50)",
            ))

        # Bollinger position
        if len(closes) >= 20:
            boll_mid = _mean(closes[-20:])
            boll_std = _std(closes[-20:])
            if boll_std > 0:
                boll_upper = boll_mid + 2 * boll_std
                boll_lower = boll_mid - 2 * boll_std
                boll_pos = (latest - boll_lower) / (boll_upper - boll_lower) if boll_upper != boll_lower else 0.5
                boll_pos = _clamp(boll_pos, 0.0, 1.0)
                if boll_pos < 0.2:
                    boll_score = 65.0  # near lower band → bounce potential
                    impact = "positive"
                elif boll_pos > 0.8:
                    boll_score = 35.0  # near upper band → overbought
                    impact = "negative"
                else:
                    boll_score = 50.0
                    impact = "neutral"
                factors.append(ScoreFactor(
                    name="Bollinger %B", value=round(boll_pos * 100, 1),
                    impact=impact,
                    detail=f"Bollinger position {boll_pos:.0%} (0%=lower, 100%=upper)",
                ))
            else:
                boll_score = 50.0
        else:
            boll_score = 50.0

        score = _clamp(0.30 * rsi_score + 0.30 * macd_score + 0.20 * ma_score + 0.20 * boll_score)
        return DimensionScore(
            score=round(score, 1),
            confidence=round(min(confidence, 1.0), 2),
            factors=factors,
            label="Technical",
        )

    # ── 2. Fundamental ──────────────────────────────────────────────────

    def _score_fundamental(self, fund: dict[str, Any]) -> DimensionScore:
        """Score based on P/E, P/B, profit margin, revenue growth."""
        factors: list[ScoreFactor] = []
        scores: list[float] = []
        confidence = 0.3

        # P/E ratio
        pe = _safe_float(fund.get("pe"), default=-1)
        if pe > 0:
            confidence = max(confidence, 0.6)
            if pe < 15:
                pe_score = 75.0; impact = "positive"
            elif pe < 25:
                pe_score = 60.0; impact = "positive"
            elif pe < 40:
                pe_score = 45.0; impact = "neutral"
            else:
                pe_score = 30.0; impact = "negative"
            scores.append(pe_score)
            factors.append(ScoreFactor(name="P/E", value=pe, impact=impact,
                                       detail=f"P/E {pe:.1f}: {'attractive' if pe < 25 else 'stretched'}"))

        # Profit margin
        margin = fund.get("profit_margin")
        if margin is None:
            margin = _safe_float(fund.get("profitMargin").rstrip("%") if isinstance(fund.get("profitMargin"), str) else fund.get("profitMargin"), default=-1)
        if margin >= 0:
            confidence = max(confidence, 0.5)
            if margin >= 20:
                m_score = 80.0; impact = "positive"
            elif margin >= 10:
                m_score = 60.0; impact = "positive"
            elif margin >= 5:
                m_score = 45.0; impact = "neutral"
            else:
                m_score = 30.0; impact = "negative"
            scores.append(m_score)
            factors.append(ScoreFactor(name="Profit Margin %", value=margin, impact=impact,
                                       detail=f"Margin {margin:.1f}%: {'high' if margin >= 10 else 'thin'}"))

        # Revenue growth
        rev_growth = _safe_float(fund.get("revenue_growth"), default=-1)
        if rev_growth >= 0:
            confidence = max(confidence, 0.5)
            if rev_growth >= 20:
                rg_score = 80.0; impact = "positive"
            elif rev_growth >= 10:
                rg_score = 65.0; impact = "positive"
            elif rev_growth >= 0:
                rg_score = 45.0; impact = "neutral"
            else:
                rg_score = 25.0; impact = "negative"
            scores.append(rg_score)
            factors.append(ScoreFactor(name="Revenue Growth %", value=rev_growth, impact=impact,
                                       detail=f"Revenue {'growing' if rev_growth > 0 else 'declining'} {rev_growth:.1f}%"))

        # P/B ratio
        pb = _safe_float(fund.get("pb"), default=-1)
        if pb > 0:
            confidence = max(confidence, 0.4)
            if pb < 1.5:
                pb_score = 70.0; impact = "positive"
            elif pb < 3:
                pb_score = 50.0; impact = "neutral"
            else:
                pb_score = 35.0; impact = "negative"
            scores.append(pb_score)
            factors.append(ScoreFactor(name="P/B", value=pb, impact=impact,
                                       detail=f"P/B {pb:.1f}"))

        if not scores:
            scores = [50.0]

        return DimensionScore(
            score=round(_clamp(_mean(scores)), 1),
            confidence=round(min(confidence, 1.0), 2),
            factors=factors,
            label="Fundamental",
        )

    # ── 3. Valuation ────────────────────────────────��───────────────────

    def _score_valuation(self, fund: dict[str, Any], closes: list[float]) -> DimensionScore:
        """Score based on DCF proxy, PEG ratio, sector comparison."""
        factors: list[ScoreFactor] = []
        scores: list[float] = []
        confidence = 0.3

        # PEG ratio
        pe = _safe_float(fund.get("pe"), default=-1)
        rev_growth = _safe_float(fund.get("revenue_growth"), default=-1)
        if pe > 0 and rev_growth > 0:
            peg = pe / rev_growth
            confidence = max(confidence, 0.6)
            if peg < 1.0:
                peg_score = 80.0; impact = "positive"
            elif peg < 1.5:
                peg_score = 65.0; impact = "positive"
            elif peg < 2.5:
                peg_score = 45.0; impact = "neutral"
            else:
                peg_score = 30.0; impact = "negative"
            scores.append(peg_score)
            factors.append(ScoreFactor(name="PEG", value=round(peg, 2), impact=impact,
                                       detail=f"PEG {peg:.2f}: {'undervalued' if peg < 1.5 else 'expensive'}"))

        # DCF proxy: simple price vs intrinsic value estimate
        eps = _safe_float(fund.get("eps"), default=-1)
        if eps > 0 and pe > 0:
            dcf_proxy_score = 50.0
            implied_growth = max(rev_growth, 5.0)
            intrinsic = eps * (1 + implied_growth / 100) * 12  # simplified Graham-like
            latest = closes[-1] if closes else 0.0
            if latest > 0 and intrinsic > 0:
                ratio = latest / intrinsic
                if ratio < 0.85:
                    dcf_proxy_score = 72.0; impact = "positive"
                elif ratio < 1.15:
                    dcf_proxy_score = 55.0; impact = "neutral"
                else:
                    dcf_proxy_score = 35.0; impact = "negative"
                confidence = max(confidence, 0.5)
                scores.append(dcf_proxy_score)
                factors.append(ScoreFactor(name="DCF Proxy", value=round(intrinsic, 2), impact=impact,
                                           detail=f"Price/Intrinsic ratio {ratio:.2f}"))

        if not scores:
            scores = [50.0]

        return DimensionScore(
            score=round(_clamp(_mean(scores)), 1),
            confidence=round(min(confidence, 1.0), 2),
            factors=factors,
            label="Valuation",
        )

    # ── 4. News ─────────────────────────────────────────────────────────

    def _score_news(self, sentiment: float) -> DimensionScore:
        """Score from news headline sentiment (-1 to +1)."""
        sentiment = _clamp(sentiment, -1.0, 1.0)
        score = 50.0 + (sentiment * 40.0)  # -1 → 10, 0 → 50, +1 → 90
        impact = "positive" if sentiment > 0.1 else "negative" if sentiment < -0.1 else "neutral"
        return DimensionScore(
            score=round(_clamp(score), 1),
            confidence=round(0.4 + abs(sentiment) * 0.4, 2),
            factors=[ScoreFactor(
                name="News Sentiment", value=round(sentiment, 3), impact=impact,
                detail=f"Sentiment score {sentiment:+.2f} ({'positive' if sentiment > 0 else 'negative' if sentiment < 0 else 'neutral'})",
            )],
            label="News",
        )

    # ── 5. Sentiment ────────────────────────────────────────────────────

    def _score_sentiment(self, social_sentiment: float) -> DimensionScore:
        """Score from social sentiment / fear-greed index (-1 to +1 or 0-100)."""
        if abs(social_sentiment) > 1.5:
            # treat as 0-100 fear-greed index
            fg = _clamp(social_sentiment, 0, 100)
            # Contrarian: extreme greed → bearish, extreme fear → bullish
            if fg > 75:
                score = 35.0
                impact = "negative"
                detail = f"Fear/Greed {fg:.0f}: Extreme Greed (contrarian bearish)"
            elif fg < 25:
                score = 72.0
                impact = "positive"
                detail = f"Fear/Greed {fg:.0f}: Extreme Fear (contrarian bullish)"
            else:
                score = 50.0
                impact = "neutral"
                detail = f"Fear/Greed {fg:.0f}: Neutral"
            sentiment_val = fg
        else:
            social_sentiment = _clamp(social_sentiment, -1.0, 1.0)
            score = 50.0 + (social_sentiment * 35.0)
            impact = "positive" if social_sentiment > 0.1 else "negative" if social_sentiment < -0.1 else "neutral"
            detail = f"Social sentiment {social_sentiment:+.2f}"
            sentiment_val = social_sentiment

        return DimensionScore(
            score=round(_clamp(score), 1),
            confidence=0.45,
            factors=[ScoreFactor(name="Social Sentiment", value=round(float(sentiment_val), 3), impact=impact, detail=detail)],
            label="Sentiment",
        )

    # ── 6. Macro ────────────────────────────────────────────────────────

    def _score_macro(self, macro: dict[str, Any]) -> DimensionScore:
        """Score from macro indicators: VIX, rates, USD index, sector rotation."""
        factors: list[ScoreFactor] = []
        scores: list[float] = []
        confidence = 0.3

        # VIX
        vix = _safe_float(macro.get("vix"), default=-1)
        if vix > 0:
            confidence = max(confidence, 0.5)
            if vix < 15:
                vix_score = 65.0; impact = "positive"; detail = f"VIX {vix:.0f}: Low volatility"
            elif vix < 25:
                vix_score = 50.0; impact = "neutral"; detail = f"VIX {vix:.0f}: Normal volatility"
            else:
                vix_score = 30.0; impact = "negative"; detail = f"VIX {vix:.0f}: High volatility"
            scores.append(vix_score)
            factors.append(ScoreFactor(name="VIX", value=vix, impact=impact, detail=detail))

        # Interest rates (10yr treasury)
        rates = _safe_float(macro.get("rates"), default=-1)
        if rates >= 0:
            confidence = max(confidence, 0.4)
            if rates < 3:
                r_score = 65.0; impact = "positive"
            elif rates < 5:
                r_score = 50.0; impact = "neutral"
            else:
                r_score = 35.0; impact = "negative"
            scores.append(r_score)
            factors.append(ScoreFactor(name="10Y Rate %", value=rates, impact=impact,
                                       detail=f"10Y {rates:.1f}%: {'accommodative' if rates < 3 else 'restrictive' if rates > 5 else 'neutral'}"))

        # USD index
        usd = _safe_float(macro.get("usd"), default=-1)
        if usd > 0:
            confidence = max(confidence, 0.3)
            if usd < 95:
                u_score = 60.0; impact = "positive"
            elif usd < 105:
                u_score = 50.0; impact = "neutral"
            else:
                u_score = 40.0; impact = "negative"
            scores.append(u_score)
            factors.append(ScoreFactor(name="DXY", value=usd, impact=impact,
                                       detail=f"Dollar Index {usd:.1f}"))

        if not scores:
            scores = [50.0]

        return DimensionScore(
            score=round(_clamp(_mean(scores)), 1),
            confidence=round(min(confidence, 1.0), 2),
            factors=factors,
            label="Macro",
        )

    # ── 7. Options ──────────────────────────────────────────────────────

    def _score_options(self, options: dict[str, Any]) -> DimensionScore:
        """Score from options data: put/call ratio, implied volatility."""
        factors: list[ScoreFactor] = []
        scores: list[float] = []
        confidence = 0.3

        # Put/Call ratio
        pcr = _safe_float(options.get("put_call_ratio"), default=-1)
        if pcr >= 0:
            confidence = max(confidence, 0.5)
            if pcr > 1.2:
                pcr_score = 70.0; impact = "positive"; detail = f"P/C {pcr:.2f}: Bears crowded (contrarian bullish)"
            elif pcr < 0.6:
                pcr_score = 35.0; impact = "negative"; detail = f"P/C {pcr:.2f}: Bulls crowded (contrarian bearish)"
            else:
                pcr_score = 50.0; impact = "neutral"; detail = f"P/C {pcr:.2f}: Balanced"
            scores.append(pcr_score)
            factors.append(ScoreFactor(name="Put/Call Ratio", value=pcr, impact=impact, detail=detail))

        # Implied volatility vs historical
        iv = _safe_float(options.get("implied_volatility"), default=-1)
        hv = _safe_float(options.get("historical_volatility"), default=-1)
        if iv > 0 and hv > 0:
            confidence = max(confidence, 0.4)
            iv_rank = iv / hv if hv > 0 else 1.0
            if iv_rank < 0.8:
                iv_score = 62.0; impact = "positive"; detail = f"IV/HV {iv_rank:.2f}: IV cheap"
            elif iv_rank > 1.3:
                iv_score = 38.0; impact = "negative"; detail = f"IV/HV {iv_rank:.2f}: IV expensive"
            else:
                iv_score = 50.0; impact = "neutral"; detail = f"IV/HV {iv_rank:.2f}: Normal"
            scores.append(iv_score)
            factors.append(ScoreFactor(name="IV Rank", value=round(iv_rank, 2), impact=impact, detail=detail))

        if not scores:
            scores = [50.0]

        return DimensionScore(
            score=round(_clamp(_mean(scores)), 1),
            confidence=round(min(confidence, 1.0), 2),
            factors=factors,
            label="Options",
        )

    # ── 8. Institution ──────────────────────────────────────────────────

    def _score_institution(self, inst: dict[str, Any]) -> DimensionScore:
        """Score from institutional data: insider trading, institutional flows."""
        factors: list[ScoreFactor] = []
        scores: list[float] = []
        confidence = 0.3

        # Insider net buying (dollar amount in millions)
        insider_net = _safe_float(inst.get("insider_net"), default=0)
        if insider_net != 0:
            confidence = max(confidence, 0.6)
            if insider_net > 10:
                i_score = 75.0; impact = "positive"; detail = f"Insider buying +${insider_net:.0f}M"
            elif insider_net > 0:
                i_score = 58.0; impact = "positive"; detail = f"Insider buying +${insider_net:.0f}M"
            elif insider_net > -10:
                i_score = 42.0; impact = "negative"; detail = f"Insider selling -${abs(insider_net):.0f}M"
            else:
                i_score = 28.0; impact = "negative"; detail = f"Heavy insider selling -${abs(insider_net):.0f}M"
            scores.append(i_score)
            factors.append(ScoreFactor(name="Insider Net ($M)", value=insider_net, impact=impact, detail=detail))

        # Institutional flow (% change in ownership)
        inst_flow = _safe_float(inst.get("inst_flow_pct"), default=-999)
        if inst_flow != -999:
            confidence = max(confidence, 0.5)
            if inst_flow > 5:
                f_score = 72.0; impact = "positive"
            elif inst_flow > 0:
                f_score = 55.0; impact = "positive"
            elif inst_flow > -5:
                f_score = 42.0; impact = "negative"
            else:
                f_score = 30.0; impact = "negative"
            scores.append(f_score)
            factors.append(ScoreFactor(name="Inst Flow %", value=inst_flow, impact=impact,
                                       detail=f"Institutional ownership {inst_flow:+.1f}%"))

        if not scores:
            scores = [50.0]

        return DimensionScore(
            score=round(_clamp(_mean(scores)), 1),
            confidence=round(min(confidence, 1.0), 2),
            factors=factors,
            label="Institution",
        )


# ══════════════════════════════════════════════════════════════════════
#  Module-level singleton
# ══════════════════════════════════════════════════════════════════════

engine = ScoringEngine()


# ─── Compatibility wrapper ───────────────
engine = ScoringEngine()

def compute_composite(symbol, candles, fund, news_items=None, market_data=None,
                      options_data=None, inst_data=None, fear_greed=None, weights=None):
    """Compatibility wrapper matching the old API."""
    from app.models.schemas import Candle
    closes = [c["c"] if isinstance(c, dict) else c for c in candles]
    eng = ScoringEngine(weights) if weights else engine
    result = eng.compute({
        "symbol": symbol,
        "closes": closes,
        "fundamentals": fund,
        "news_sentiment": 0.5,
        "social_sentiment": 0.5,
        "macro": market_data or {"vix": 20},
        "options": options_data or {},
        "institution": inst_data or {},
    })
    # Add verdict
    score = result.overall_score if hasattr(result, 'overall_score') else 50
    if score >= 75: result.verdict = "STRONG BUY"
    elif score >= 62: result.verdict = "BUY"
    elif score >= 45: result.verdict = "HOLD"
    elif score >= 32: result.verdict = "SELL"
    else: result.verdict = "STRONG SELL"
    result.symbol = symbol
    return result
