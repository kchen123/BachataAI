"""LLM gateway: one interface for every feature.

    gw = get_gateway()
    if gw.available:
        res = gw.complete(system=..., messages=[...], tier="standard", feature="coach", user_id=1)

Callers always keep a deterministic fallback (the offline engine) for when no provider is
configured or a call fails, so features work for founder testing without any paid service.
Every call is recorded through `usage_sink` (tokens, cost, latency) for cost tracking.
"""

from __future__ import annotations

import os
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

from core.llm import config


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str | None
    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    stop_reason: str | None = None
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class LLMUnavailable(RuntimeError):
    pass


class OfflineProvider:
    """No language model. `available` is False so callers use their grounded rule-based path."""
    name = "offline"
    available = False

    def complete(self, **_):
        raise LLMUnavailable("no LLM provider configured")


class AnthropicProvider:
    """Claude via the official `anthropic` SDK (imported lazily; not a default dependency)."""
    name = "anthropic"

    def __init__(self):
        self._client = None
        self.reason = None
        if not os.environ.get("ANTHROPIC_API_KEY"):
            self.reason = "ANTHROPIC_API_KEY not set"
            return
        try:
            import anthropic  # noqa: F401
        except ImportError:
            self.reason = "the 'anthropic' package is not installed"
            return
        self._client = anthropic.Anthropic(timeout=60.0, max_retries=2)

    @property
    def available(self) -> bool:
        return self._client is not None

    def complete(self, system: str, messages: list[dict], model: str, max_tokens: int, effort: str) -> LLMResult:
        if not self._client:
            raise LLMUnavailable(self.reason or "anthropic provider unavailable")
        kwargs = dict(
            model=model, max_tokens=max_tokens,
            # stable prefix first, cached (knowledge excerpts + rules)
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
            output_config={"effort": effort},
        )
        t0 = time.perf_counter()
        if model in ("claude-sonnet-5-5", "claude-opus-5-5"):
            resp = self._client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        else:
            resp = self._client.messages.create(**kwargs)
        latency = int((time.perf_counter() - t0) * 1000)
        if resp.stop_reason == "refusal":
            raise LLMUnavailable("the model declined this request")
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()
        u = resp.usage
        tin, tout = int(u.input_tokens or 0), int(u.output_tokens or 0)
        cr = int(getattr(u, "cache_read_input_tokens", 0) or 0)
        cw = int(getattr(u, "cache_creation_input_tokens", 0) or 0)
        served = getattr(resp, "model", model) or model
        return LLMResult(text=text, provider=self.name, model=served, tokens_in=tin, tokens_out=tout,
                         cached_tokens=cr, cache_write_tokens=cw,
                         cost_usd=config.cost_usd(served, tin, tout, cr, cw), latency_ms=latency,
                         stop_reason=resp.stop_reason)


class Gateway:
    def __init__(self, provider, usage_sink: Callable[[dict], None] | None = None):
        self.provider = provider
        self.usage_sink = usage_sink

    @property
    def available(self) -> bool:
        return bool(getattr(self.provider, "available", False))

    @property
    def name(self) -> str:
        return self.provider.name

    def status(self) -> dict:
        return {"provider": self.provider.name, "available": self.available,
                "reason": getattr(self.provider, "reason", None),
                "models": {t: config.model_for(t) for t in config.DEFAULT_MODELS}}

    def complete(self, system: str, messages: list[dict], tier: str = "standard", max_tokens: int = 2000,
                 feature: str = "general", user_id: int | None = None) -> LLMResult:
        model = config.model_for(tier)
        res = self.provider.complete(system=system, messages=messages, model=model, max_tokens=max_tokens,
                                     effort=config.EFFORT.get(tier, "medium"))
        self.record(res, feature, user_id)
        return res

    def record(self, res: LLMResult, feature: str, user_id: int | None):
        line = (f"llm feature={feature} provider={res.provider} model={res.model} in={res.tokens_in} "
                f"out={res.tokens_out} cached={res.cached_tokens} cost_usd={res.cost_usd:.6f} ms={res.latency_ms}")
        print(line)
        if self.usage_sink:
            try:
                self.usage_sink({"user_id": user_id, "feature": feature, "provider": res.provider, "model": res.model,
                                 "tokens_in": res.tokens_in, "tokens_out": res.tokens_out,
                                 "cached_tokens": res.cached_tokens, "cost_usd": res.cost_usd,
                                 "latency_ms": res.latency_ms})
            except Exception as e:  # cost logging must never break a feature
                print(f"llm usage log failed: {type(e).__name__}")


def get_gateway(usage_sink: Callable[[dict], None] | None = None) -> Gateway:
    provider = AnthropicProvider() if config.provider_name() == "anthropic" else OfflineProvider()
    return Gateway(provider, usage_sink)


def db_usage_sink(repo) -> Callable[[dict], None]:
    """Write usage rows to bachata.llm_usage."""
    def sink(row: dict):
        repo.add("bachata.llm_usage", row)
    return sink
