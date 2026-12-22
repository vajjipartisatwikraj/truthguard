"""Synthesizer: phrases the resolver's decision as a short cited answer; code verifies it."""
from .synthesizer import PROMPT, build, finish, template, verify

__all__ = ["PROMPT", "build", "finish", "template", "verify"]
