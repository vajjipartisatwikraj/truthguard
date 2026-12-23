import pytest
from pydantic import ValidationError

from truthguard.api.schemas.models import AskRequest


@pytest.mark.parametrize("subject", [
    "Band 5+ (Principal / Director)", "AI/ML, RAG & Data Specialist", "Engineers' referral", "Band 1–2 (Junior / Associate)",
    "full-time employees", "India GCC employees", "Basic fares on domestic routes", "₹ salaried staff",
])
def test_every_group_the_documents_name_can_be_chosen_as_the_answer_to_a_clarification(subject):
    assert AskRequest(question="What is the referral bonus?", subject=subject).subject == subject


@pytest.mark.parametrize("subject", ["a<script>", "x\ny", "back`tick", 'say "hi"', "{braces}", "back\\slash", "x" * 161])
def test_markup_control_characters_and_overlong_text_are_still_refused(subject):
    with pytest.raises(ValidationError):
        AskRequest(question="What is the referral bonus?", subject=subject)
