"""The final-text guard, answers built from verified claims, several parts in one question, and the writer's one retry. No network."""
from types import SimpleNamespace

from truthguard.answering.guard import assemble, overall_status, shift_labels, unsupported_values
from truthguard.answering.workflow import AnswerWorkflow
from truthguard.synthesizer.gemma import GemmaSynthesizer

PASSAGE = "The reimbursement limit is 4 days per week for staff within 60 km, paid after 120 calendar days."


def test_a_number_that_no_source_states_is_caught_and_spelling_does_not_matter():
    ok = "The limit is 4 days/week within 60 km and it is paid after 120 days."
    assert unsupported_values(ok, [PASSAGE]) == []
    bad = "The limit is 5 days per week."
    assert unsupported_values(bad, [PASSAGE]) == [(5.0, "days")]
    assert unsupported_values(bad, [PASSAGE, "I work 5 days"]) == []                 # a number the person gave is theirs to use


def test_the_answer_is_built_only_from_claims_the_critic_supported():
    claims = [dict(id="C1", kind="fact", role="applies", verdict="SUPPORTED", text="The limit for staff is 4 days.", cites=["S1"]),
              dict(id="C2", kind="fact", role="applies", verdict="UNSUPPORTED", text="The limit for staff is 9 days.", cites=["S1"]),
              dict(id="C3", kind="fact", role="not_used", verdict="SUPPORTED", text="An older limit was 2 days.", cites=["S2"]),
              dict(id="C4", kind="ruling", verdict="SUPPORTED", text="S1 prevails.", cites=[]),
              dict(id="C5", kind="fact", role="condition", verdict="SUPPORTED", text="With approval the limit is 2 days.", cites=["S2", "S3"])]
    assert assemble(claims, "Your 5 days are within the limit.") == "The limit for staff is 4 days. [S1]. With approval the limit is 2 days. [S2, S3]. Your 5 days are within the limit.".replace("days. [", "days [")


def test_labels_of_a_later_part_are_renumbered():
    assert shift_labels("Four days [S1]. Also [S1, S2], and [S2].", 3) == "Four days [S4]. Also [S4, S5], and [S5]."
    assert shift_labels("no labels here", 3) == "no labels here" and shift_labels("[S1]", 0) == "[S1]"


def test_the_status_that_most_needs_attention_wins():
    assert overall_status(["CONSISTENT", "CONSISTENT"]) == "CONSISTENT"
    assert overall_status(["CONSISTENT", "CONFLICT_RESOLVED"]) == "CONFLICT_RESOLVED"
    assert overall_status(["CONSISTENT", "NOT_COVERED"]) == "NOT_COVERED"
    assert overall_status(["NOT_COVERED", "UNRESOLVED", "CONSISTENT"]) == "UNRESOLVED"
    assert overall_status(["UNRESOLVED", "NEEDS_CLARIFICATION"]) == "NEEDS_CLARIFICATION"


def part(status, value, text, label_chunk, question):
    res = dict(status=status, final_value=value, reason=f"reason {question}", winners=[dict(chunk_id=label_chunk)], others=[], steps=["s"], rule_applied="r", policy="p")
    lab = dict(chunk_id=label_chunk, doc_uid="D", doc_id="DOC", clause_no="1", role="applies")
    return dict(resolution=res, labels={"S1": lab}, part_question=question, trace=[dict(title="Retrieve", key="k")], rounds=[], clarification=None, error=None,
                outcome="verified", answer=dict(status=status, final_value=value, text=text, rule_applied="r", reason="x", cited_sources=[], escalated=False, outcome="verified",
                                                writer="w", claims=[dict(id="C1", kind="fact", cites=["S1"], text="t")]), prep={}, review=None, passport_hash="h")


def test_two_parts_become_one_result_with_their_own_sources():
    a = part("CONSISTENT", "$3,500 USD", "The bonus is $3,500 [S1].", "c1", "How much is the bonus?")
    b = part("CONSISTENT", "120 calendar days", "It is paid after 120 days [S1].", "c2", "When is it paid?")
    out = AnswerWorkflow._compose(None, [a, b])
    assert out["resolution"]["status"] == "CONSISTENT" and out["resolution"]["final_value"] == "$3,500 USD · 120 calendar days"
    assert set(out["labels"]) == {"S1", "S2"} and out["labels"]["S2"]["chunk_id"] == "c2"
    text = out["answer"]["text"]
    assert "(1) How much is the bonus? The bonus is $3,500 [S1]." in text and "(2) When is it paid? It is paid after 120 days [S2]." in text
    assert [c["id"] for c in out["answer"]["claims"]] == ["C1.1", "C1.2"] and out["answer"]["claims"][1]["cites"] == ["S2"]
    assert [p["status"] for p in out["parts"]] == ["CONSISTENT", "CONSISTENT"] and out["trace"][1]["title"] == "Part 2: Retrieve"


def test_a_part_that_could_not_be_answered_decides_the_status_and_keeps_the_answered_one():
    a = part("CONSISTENT", "4 days", "Four days [S1].", "c1", "How many days?")
    b = part("NEEDS_CLARIFICATION", None, "Which group?", "c2", "What is the allowance?")
    b["clarification"] = dict(field="subject", options=["x"])
    out = AnswerWorkflow._compose(None, [a, b])
    assert out["resolution"]["status"] == "NEEDS_CLARIFICATION" and out["resolution"]["final_value"] is None
    assert out["clarification"]["field"] == "subject" and "Four days [S1]." in out["answer"]["text"]


# ---- the writer's second try
class Stub:
    def __init__(self, replies):
        self.replies, self.n = list(replies), 0

    def generate_json(self, prompt, max_tokens=0):
        self.n += 1
        parsed = self.replies.pop(0)
        return parsed, "raw", ({} if parsed is not None else {})


LAB = {"S1": dict(role="applies", doc_type="POLICY", doc_id="D1", title="T", clause_no="1", effective_date="2026-01-01", authority=1, text="x", why="", chunk_id="c")}
RES = dict(status="CONSISTENT", final_value="4 days", rule_applied="no_conflict", reason="same")
GOOD = dict(answer="Four days [S1].", claims=[dict(kind="fact", role="applies", text="The limit is 4 days.", cites=["S1"])])


def writer(replies):
    cfg = SimpleNamespace(synth_model="m", synth_fallback_model="m", gemma_fallback=False, gemma_timeout=5, gemma_retries=1)
    stub = Stub(replies)
    return GemmaSynthesizer(cfg, client=stub), stub


def test_an_unreadable_reply_is_asked_for_once_more_and_no_more():
    g, stub = writer([None, GOOD])
    assert g.generate("q", RES, LAB, "2026-12-22")["answer"] == "Four days [S1]." and stub.n == 2
    g, stub = writer([None, None, GOOD])
    try:
        g.generate("q", RES, LAB, "2026-12-22")
        raised = False
    except Exception:
        raised = True
    assert raised and stub.n == 2


def test_a_rejected_claim_is_sent_back_with_the_sources_own_sentence():
    from truthguard.critic.nli_critic import closest_sentence
    passage = 'Effective 1 September, the old rule ends. All staff living within 60 km of an office hub must work 4 days per week (Monday to Thursday).'
    near = closest_sentence('Staff within 60 km must work on-site 4 days per week', [passage])
    assert near.startswith('All staff living within 60 km') and closest_sentence('something unrelated entirely here', [passage]) is None


def test_a_summary_table_states_no_rule_of_its_own_and_an_exact_quote_needs_no_model():
    from truthguard.critic.nli_critic import _flatten
    from truthguard.ingestion.chunk import chunk_document
    from truthguard.ingestion.models import Block, ParsedDoc
    parsed = ParsedDoc(blocks=[Block('title', 'Travel Directive'), Block('heading', 'Summary Override Matrix (Quick Reference)'), Block('table', rows=[['Topic', 'Old', 'New'], ['Flight limit', '6 hours', '10 hours']])], n_pages=1, method='txt', conf=1.0)
    _t, _h, chunks = chunk_document('D', parsed)
    rows = [c for c in chunks if c.kind == 'table_row']
    assert rows and all('summary_table' in c.flags and not c.rule.topic for c in rows)
    assert _flatten('All staff  must work 4 days per week (Mon-Thu).') in _flatten('Effective 1 May. All staff must work 4 days per week (Mon - Thu). Fridays are remote.')
