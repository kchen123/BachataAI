"""LLM configuration. Everything is overridable by environment variables.

Default provider is "offline": PASO's grounded, rule-based engine (no network, no cost).
The Anthropic provider is used only when PASO_LLM_PROVIDER=anthropic, ANTHROPIC_API_KEY is set
and the official `anthropic` package is installed. Enabling it is a new paid service: it needs
founder approval (see docs/FOUNDER_FEATURES.md).
"""

from __future__ import annotations

import os

# Tiers map to models (docs/AI_STRATEGY.md): fast = short/high-volume, standard = coach,
# deep = judge-style reviews and curriculum design.
DEFAULT_MODELS = {
    "fast": "claude-haiku-5-5",
    "standard": "claude-sonnet-5-5",
    "deep": "claude-opus-5-5",
}

# USD per million tokens (Anthropic first-party list prices, cached 2026-11-03).
# Verify against the live pricing page before enabling the provider.
PRICES_PER_MTOK = {
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_read": 0.10, "cache_write": 2.50},
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00},
}

# Effort per tier (Opus 5.5 and Haiku 5.5 default to medium; set explicitly).
EFFORT = {"fast": "low", "standard": "medium", "deep": "high"}


def provider_name() -> str:
    return (os.environ.get("PASO_LLM_PROVIDER") or "offline").strip().lower()


def model_for(tier: str) -> str:
    env = os.environ.get(f"PASO_LLM_MODEL_{tier.upper()}")
    return env or DEFAULT_MODELS.get(tier, DEFAULT_MODELS["standard"])


def cost_usd(model: str, tokens_in: int, tokens_out: int, cache_read: int = 0, cache_write: int = 0) -> float:
    p = PRICES_PER_MTOK.get(model)
    if not p:
        return 0.0
    return round((tokens_in * p["input"] + tokens_out * p["output"] + cache_read * p["cache_read"]
                  + cache_write * p["cache_write"]) / 1_000_000, 6)
