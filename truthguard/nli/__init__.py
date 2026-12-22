"""NLI (entailment / contradiction) model used by the Critic."""
from .model import LABELS, NLIModel, get_nli

__all__ = ["NLIModel", "get_nli", "LABELS"]
