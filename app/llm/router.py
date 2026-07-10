"""
Multi-model LLM Router with automatic fallback.

Provider priority (configurable):
  1. KOPI (DeepSeek v4 Pro) — primary
  2. OpenAI (GPT-4o)
  3. Anthropic (Claude Sonnet)
  4. Gemini (1.5 Pro)
  5. Local Ollama (Llama 3)

The router tries each provider in order until one succeeds.
Latency and cost are tracked for future optimization.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class ProviderStatus(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    DOWN = "down"


@dataclass
class ProviderState:
    """Runtime state of a single LLM provider."""
    name: str
    status: ProviderStatus = ProviderStatus.HEALTHY
    last_success: float = 0.0
    last_failure: float = 0.0
    consecutive_failures: int = 0
    total_calls: int = 0
    total_failures: int = 0
    avg_latency_ms: float = 0.0


@dataclass
class LLMResponse:
    """Standardized response from any LLM provider."""
    content: str
    provider: str
    model: str
    latency_ms: float
    tokens_used: Optional[int] = None
    success: bool = True
    error: Optional[str] = None


@dataclass
class LLMRouter:
    """
    Multi-provider LLM router with automatic fallback.

    Usage:
        router = LLMRouter()
        response = await router.complete(
            messages=[{"role": "user", "content": "Hello"}],
            system="You are a stock analyst.",
        )
    """

    # Provider order (first available wins)
    provider_order: list[str] = field(default_factory=lambda: [
        "kopi", "openai", "anthropic", "gemini", "ollama"
    ])

    states: dict[str, ProviderState] = field(default_factory=dict)

    # Circuit breaker thresholds
    max_consecutive_failures: int = 3
    cooldown_seconds: float = 60.0

    # Request defaults
    default_timeout: float = 45.0
    default_temperature: float = 0.3
    default_max_tokens: int = 2000

    def __post_init__(self) -> None:
        for name in self.provider_order:
            self.states[name] = ProviderState(name=name)

    # ── Public API ──────────────────────────────────────────────────────

    async def complete(
        self,
        messages: list[dict[str, str]],
        system: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        prefer_provider: Optional[str] = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        """
        Send a chat completion request with automatic fallback.

        Args:
            messages: Chat messages in OpenAI format.
            system: Optional system prompt (prepended to messages).
            temperature: Sampling temperature (default 0.3).
            max_tokens: Max response tokens (default 2000).
            prefer_provider: Try this provider first before the normal order.
            json_mode: If True, instruct the model to return JSON.

        Returns:
            LLMResponse from the first successful provider.
        """
        temp = temperature if temperature is not None else self.default_temperature
        max_tok = max_tokens or self.default_max_tokens

        if system:
            messages = [{"role": "system", "content": system}] + messages

        # Build provider attempt order
        order = list(self.provider_order)
        if prefer_provider and prefer_provider in order:
            order.remove(prefer_provider)
            order.insert(0, prefer_provider)

        last_error: Optional[str] = None
        for provider_name in order:
            state = self.states.get(provider_name)
            if state and not self._is_available(provider_name):
                logger.debug("Provider %s skipped (cooling down)", provider_name)
                continue

            try:
                response = await self._call_provider(
                    provider_name, messages, temp, max_tok, json_mode
                )
                if response.success:
                    self._record_success(provider_name, response.latency_ms)
                    return response
                else:
                    last_error = response.error
                    self._record_failure(provider_name)
                    logger.warning(
                        "Provider %s returned error: %s", provider_name, response.error
                    )
            except Exception as e:
                last_error = str(e)
                self._record_failure(provider_name)
                logger.warning("Provider %s raised exception: %s", provider_name, e)

        return LLMResponse(
            content="",
            provider="none",
            model="none",
            latency_ms=0,
            success=False,
            error=f"All providers failed. Last error: {last_error}",
        )

    async def complete_json(
        self,
        messages: list[dict[str, str]],
        system: Optional[str] = None,
        temperature: Optional[float] = None,
        **kwargs,
    ) -> dict[str, Any] | None:
        """
        Convenience method: complete with json_mode and parse response.

        Returns:
            Parsed JSON dict, or None if parsing fails.
        """
        import json

        response = await self.complete(
            messages=messages,
            system=system,
            temperature=temperature or 0.1,
            json_mode=True,
        )
        if not response.success:
            return None

        content = response.content.strip()
        # Strip markdown code fences
        if content.startswith("```"):
            content = content.split("```")[1] if "```" in content[3:] else content[3:]
            if content.startswith("json"):
                content = content[4:]
        content = content.strip()

        try:
            return json.loads(content)
        except json.JSONDecodeError as e:
            logger.error("JSON parse failed: %s — content: %s", e, content[:200])
            return None

    # ── Provider call dispatchers ───────────────────────────────────────

    async def _call_provider(
        self,
        provider: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        json_mode: bool,
    ) -> LLMResponse:
        """Dispatch to the correct provider API."""
        if provider == "kopi":
            return await self._call_openai_compatible(
                provider="kopi",
                base_url=settings.KOPI_BASE_URL,
                api_key=settings.KOPI_API_KEY,
                model=settings.KOPI_MODEL,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )
        elif provider == "openai" and settings.OPENAI_API_KEY:
            return await self._call_openai_compatible(
                provider="openai",
                base_url="https://api.openai.com/v1",
                api_key=settings.OPENAI_API_KEY,
                model=settings.OPENAI_MODEL,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )
        elif provider == "anthropic" and settings.ANTHROPIC_API_KEY:
            return await self._call_anthropic(
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        elif provider == "gemini" and settings.GEMINI_API_KEY:
            return await self._call_gemini(
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
        elif provider == "ollama":
            return await self._call_openai_compatible(
                provider="ollama",
                base_url=settings.OLLAMA_BASE_URL,
                api_key="ollama",  # ollama doesn't need a key
                model=settings.OLLAMA_MODEL,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
            )
        else:
            return LLMResponse(
                content="", provider=provider, model="",
                latency_ms=0, success=False,
                error=f"Provider {provider} not configured",
            )

    async def _call_openai_compatible(
        self,
        provider: str,
        base_url: str,
        api_key: str,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        json_mode: bool,
    ) -> LLMResponse:
        """Call an OpenAI-compatible API (KOPI, OpenAI, Ollama)."""
        start = time.monotonic()
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept-Encoding": "identity",
        }
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        async with httpx.AsyncClient(timeout=self.default_timeout) as client:
            r = await client.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            latency = (time.monotonic() - start) * 1000
            if r.status_code == 200:
                data = r.json()
                msg = data["choices"][0]["message"]
                content = msg.get("content") or ""
                # Handle reasoning models (kopi-o) where content may be empty
                if not content and msg.get("reasoning_content"):
                    content = msg["reasoning_content"]
                tokens = data.get("usage", {}).get("total_tokens")
                return LLMResponse(
                    content=content,
                    provider=provider,
                    model=model,
                    latency_ms=round(latency, 1),
                    tokens_used=tokens,
                )
            else:
                return LLMResponse(
                    content="", provider=provider, model=model,
                    latency_ms=round(latency, 1), success=False,
                    error=f"HTTP {r.status_code}: {r.text[:200]}",
                )

    async def _call_anthropic(
        self,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        """Call Anthropic Claude API."""
        start = time.monotonic()
        headers = {
            "x-api-key": settings.ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        # Extract system message
        system_text = ""
        chat_messages = []
        for m in messages:
            if m["role"] == "system":
                system_text += m["content"] + "\n"
            else:
                chat_messages.append(m)

        payload = {
            "model": settings.ANTHROPIC_MODEL,
            "messages": chat_messages,
            "system": system_text.strip(),
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        async with httpx.AsyncClient(timeout=self.default_timeout) as client:
            r = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=payload,
            )
            latency = (time.monotonic() - start) * 1000
            if r.status_code == 200:
                data = r.json()
                content = data["content"][0]["text"] if data.get("content") else ""
                return LLMResponse(
                    content=content,
                    provider="anthropic",
                    model=settings.ANTHROPIC_MODEL,
                    latency_ms=round(latency, 1),
                    tokens_used=data.get("usage", {}).get("output_tokens"),
                )
            else:
                return LLMResponse(
                    content="", provider="anthropic", model=settings.ANTHROPIC_MODEL,
                    latency_ms=round(latency, 1), success=False,
                    error=f"HTTP {r.status_code}: {r.text[:200]}",
                )

    async def _call_gemini(
        self,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        """Call Google Gemini API."""
        start = time.monotonic()
        model = settings.GEMINI_MODEL
        base = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

        # Convert messages to Gemini format
        system_text = ""
        contents = []
        for m in messages:
            if m["role"] == "system":
                system_text += m["content"] + "\n"
            else:
                role = "USER" if m["role"] == "user" else "MODEL"
                contents.append({"role": role, "parts": [{"text": m["content"]}]})

        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_text.strip():
            payload["systemInstruction"] = {"parts": [{"text": system_text.strip()}]}

        async with httpx.AsyncClient(timeout=self.default_timeout) as client:
            r = await client.post(
                f"{base}?key={settings.GEMINI_API_KEY}",
                json=payload,
            )
            latency = (time.monotonic() - start) * 1000
            if r.status_code == 200:
                data = r.json()
                candidates = data.get("candidates", [])
                content = candidates[0]["content"]["parts"][0]["text"] if candidates else ""
                return LLMResponse(
                    content=content,
                    provider="gemini",
                    model=model,
                    latency_ms=round(latency, 1),
                )
            else:
                return LLMResponse(
                    content="", provider="gemini", model=model,
                    latency_ms=round(latency, 1), success=False,
                    error=f"HTTP {r.status_code}: {r.text[:200]}",
                )

    # ── Circuit breaker logic ───────────────────────────────────────────

    def _is_available(self, provider: str) -> bool:
        """Check if a provider is available (not in cooldown)."""
        state = self.states.get(provider)
        if not state:
            return False
        if state.consecutive_failures >= self.max_consecutive_failures:
            import time as _time
            elapsed = _time.time() - state.last_failure
            if elapsed < self.cooldown_seconds:
                return False
            # Reset after cooldown
            state.consecutive_failures = 0
            state.status = ProviderStatus.HEALTHY
        return True

    def _record_success(self, provider: str, latency_ms: float) -> None:
        """Record a successful call."""
        import time as _time
        state = self.states.get(provider)
        if state:
            state.last_success = _time.time()
            state.consecutive_failures = 0
            state.total_calls += 1
            state.status = ProviderStatus.HEALTHY
            # Rolling average latency
            if state.avg_latency_ms == 0:
                state.avg_latency_ms = latency_ms
            else:
                state.avg_latency_ms = 0.7 * state.avg_latency_ms + 0.3 * latency_ms

    def _record_failure(self, provider: str) -> None:
        """Record a failed call."""
        import time as _time
        state = self.states.get(provider)
        if state:
            state.last_failure = _time.time()
            state.consecutive_failures += 1
            state.total_calls += 1
            state.total_failures += 1
            if state.consecutive_failures >= self.max_consecutive_failures:
                state.status = ProviderStatus.DOWN
            else:
                state.status = ProviderStatus.DEGRADED

    def get_status(self) -> dict[str, Any]:
        """Get health status of all providers."""
        return {
            name: {
                "status": s.status.value,
                "consecutive_failures": s.consecutive_failures,
                "total_calls": s.total_calls,
                "failure_rate": round(s.total_failures / max(s.total_calls, 1), 2),
                "avg_latency_ms": round(s.avg_latency_ms, 1),
            }
            for name, s in self.states.items()
        }


# ══════════════════════════════════════════════════════════════════════
#  Module-level singleton
# ══════════════════════════════════════════════════════════════════════

router = LLMRouter()


# ─── Module-level compatibility API ──────
_default_router = None

def _get_router() -> "LLMRouter":
    global _default_router
    if _default_router is None:
        _default_router = LLMRouter()
    return _default_router

async def llm_complete(messages: list, **kwargs) -> str:
    """Compatibility wrapper."""
    r = _get_router()
    resp = await r.complete(messages=messages, **kwargs)
    return resp.content if resp else ""

async def llm_json(messages: list, **kwargs) -> dict:
    """Compatibility wrapper for JSON responses."""
    r = _get_router()
    # Pop kwargs that complete_json doesn't accept
    kwargs.pop('max_tokens', None)
    resp = await r.complete_json(messages=messages, **kwargs)
    return resp if resp else {}
