"""StockScope OMEGA backend package.

Deterministic, evidence-first research/paper-trading engine layered on the
existing Daily Intelligence backend. No broker access, no live orders, no
CORS proxies, no paid providers. Honest data states are first-class:
``ok`` / ``stale`` / ``unavailable`` / ``neutral`` / ``negative`` are distinct
and are never collapsed into one another.
"""
from .core import DataState, ProviderError, validate_ticker  # noqa: F401

__all__ = ["DataState", "ProviderError", "validate_ticker"]
__version__ = "omega-1.0.0"
