"""Resolver: decides which source wins, or says it cannot be resolved. Deterministic, no LLM."""
from .resolver import NONE_IN_FORCE, Resolver

__all__ = ["Resolver", "NONE_IN_FORCE"]
