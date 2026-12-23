"""Request bodies. Every field has a type and a size limit; extra fields are rejected."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

DOC_TYPES = ("DIRECTIVE", "POLICY", "AMENDMENT", "CIRCULAR", "NOTICE", "FAQ")
LINK_TYPES = ("replaces", "amends", "withdraws", "temporarily_overrides")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DemoLogin(Strict):
    role: Literal["end_user", "admin", "auditor"]


class AskRequest(Strict):
    question: str = Field(min_length=3, max_length=500)
    region: Optional[str] = Field(default=None, max_length=20, pattern=r"^[A-Za-z0-9 _-]+$")
    # the subject is one of the groups the documents themselves name ("Band 5+ (Principal / Director)", "AI/ML & Data staff"), so any
    # printable text is fine; control characters, angle brackets, braces, backslashes, backticks and double quotes are not
    subject: Optional[str] = Field(default=None, max_length=160, pattern=r"^[^\x00-\x1f\x7f<>{}\\`\"]+$")
    # what the person adds when asked for a missing fact ("I was hired in March 2025"): added to the question as one more sentence
    facts: Optional[str] = Field(default=None, max_length=200, pattern=r"^[^\x00-\x1f\x7f<>{}\\`\"]+$")


class EscalateRequest(Strict):
    reason: str = Field(min_length=3, max_length=500)


class EscalationUpdate(Strict):
    action: Literal["take", "resolve", "dismiss", "reopen"]
    resolution_value: Optional[str] = Field(default=None, max_length=200)
    note: Optional[str] = Field(default=None, max_length=1000)


class ReviewAction(Strict):
    note: Optional[str] = Field(default=None, max_length=500)


class TrustConfigBody(Strict):
    policy: Literal["authority_gate", "date_first"]
    authority: dict[str, int]
    link_types: list[Literal["replaces", "amends", "withdraws", "temporarily_overrides"]] = Field(min_length=1)
    min_score: Optional[float] = Field(default=None, ge=-30, le=30)
    insufficient_threshold: Optional[float] = Field(default=None, ge=-30, le=30)
    critic_enabled: bool = True
    relevance_gate: bool = True
    synthesizer: Literal["gemma", "rules"] = "rules"
    nli_threshold: float = Field(default=0.8, ge=0.5, le=0.99)
    max_revisions: int = Field(default=2, ge=0, le=3)

    @field_validator("authority")
    @classmethod
    def _authority(cls, v: dict) -> dict:
        if set(v) != set(DOC_TYPES):
            raise ValueError(f"must give a level for exactly: {', '.join(DOC_TYPES)}")
        if any(not 0 <= n <= 9 for n in v.values()):
            raise ValueError("levels run from 0 (highest, for directives) to 9")
        return v


class TrustConfigUpdate(Strict):
    config: TrustConfigBody
    note: str = Field(min_length=3, max_length=300)
