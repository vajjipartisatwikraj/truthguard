"""The new workflow's pure parts: Analyze, the Gemma reply check, the drafter's claims. No models, no data."""
import pytest

from truthguard.answering.analyze import _named, _tok, analyze_question
from truthguard.synthesizer.draft import basis_of, draft_with_rules, label_sources, render_fact
from truthguard.synthesizer.gemma import GemmaSynthesizer, SynthesizerError, build_prompt, validate
from truthguard.synthesizer.propose import check_rulings, heuristic_resolution, label_candidates, same_decision


class FakeResolver:
    def detect_region(self, q):
        return "EU" if " EU" in q else None


@pytest.mark.parametrize("q,asks", [
    ("What regions are allowed for paid sick leaves?", "a list"),
    ("Who approves job transfers for Engineering staff?", "a person"),
    ("Why is the notice period 30 days?", "a reason"),
    ("How do I report a security incident?", "a procedure"),
])
def test_questions_for_something_other_than_a_value_are_turned_away(q, asks):
    a = analyze_question(q, FakeResolver())
    assert not a["supported"] and a["asks_for"] == asks and "cannot give" in a["unsupported_reason"]


@pytest.mark.parametrize("q", [
    "How much notice do Data staff at Headquarters have to give before they quit?",
    "How are suppliers paid for Product staff at regional offices who are part-time?",
    "What deposit is needed for group bookings on Economy Saver fares on international routes in EU?",
    "On 8 June 2020, how much annual time off were Finance staff at regional offices allowed?",
])
def test_ordinary_value_questions_pass_analyze(q):
    assert analyze_question(q, FakeResolver())["supported"]


def test_analyze_reads_date_and_region():
    a = analyze_question("What was the fee on 8 June 2020 in EU?", FakeResolver())
    assert a["date_in_question"] and str(a["as_of"]) == "2020-06-08" and a["region"] == "EU"


def test_subject_match_tolerates_plural_and_tense():
    q = {_tok(w) for w in "Infant booking on international routes in US".lower().split()}
    assert _named("Infant bookings on international routes", q)
    assert not _named("Child fares on domestic routes", q)


RULE = dict(topic="resignation notice period", subject="Data staff at Headquarters", region=None)


def _src(doc, value, why="older version (effective 2019-07-02)", role="other", date="2019-07-02"):
    return dict(chunk_id=f"c-{doc}", doc_uid=doc, doc_id=doc, title="t", doc_type="POLICY", text="x", authority=1, clause_no="1.1", value=value,
                effective_date=date, expiry_date=None, status="APPROVED", why=why, exception=None, rule_key="r")


def _res(status="CONFLICT_RESOLVED"):
    return dict(status=status, final_value="30 calendar days", rule_applied="effective_date", reason="r", steps=[], policy="authority_gate",
                winners=[_src("A", "30 calendar days", "applies", date="2020-08-01")], others=[_src("B", "60 calendar days")], top_rule="r")


def test_drafter_writes_one_fact_per_source_and_a_ruling_for_each_source_set_aside():
    res = _res()
    labels = label_sources(res)
    d = draft_with_rules(res, labels, RULE)
    assert [c["kind"] for c in d["claims"]] == ["fact", "fact", "ruling"]
    assert d["claims"][0]["text"] == "The resignation notice period for Data staff at Headquarters is 30 calendar days."
    assert d["claims"][1]["cites"] == ["S2"] and d["claims"][2]["superseded"] == ["S2"] and d["claims"][2]["basis"] == "effective_date"
    assert "[S1]" in d["answer"] and "[S2]" in d["answer"] and "older version" in d["answer"]


def test_nothing_is_drafted_when_there_is_nothing_to_verify():
    assert draft_with_rules(dict(_res(), status="NOT_COVERED"), label_sources(_res()), RULE) is None


def test_withdrawn_rule_is_worded_so_that_nli_can_entail_it():
    assert render_fact(RULE, None) == "The rule on resignation notice period for Data staff at Headquarters is withdrawn with no replacement."


def test_resolver_reasons_map_to_short_bases():
    assert basis_of("older version (effective 2019-07-02)") == "effective_date"
    assert basis_of("lower authority than another source in force") == "authority_gate"
    assert basis_of("superseded by an explicit link (replaces)") == "explicit_supersession"
    assert basis_of("draft, not approved") == "not_in_force"


def test_gemma_reply_must_have_an_answer_and_claims():
    labels = label_sources(_res())
    ok = validate({"answer": "30 days [S1].", "claims": [{"kind": "fact", "role": "applies", "text": "The notice is 30 days.", "cites": ["S1"]}]}, labels)
    assert ok["claims"][0]["id"] == "C1" and ok["claims"][0]["cites"] == ["S1"]
    for bad in (None, {"answer": ""}, {"answer": "x", "claims": []}, {"claims": [{"kind": "fact", "text": "x"}]}):
        with pytest.raises(SynthesizerError):
            validate(bad, labels)


class FakeClient:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def generate_json(self, prompt, max_tokens):
        self.prompts.append(prompt)
        return self.reply, "raw", dict(ok=True, model="gemma-test", seconds=0.1)


class Cfg:
    synth_model, synth_fallback_model, gemma_fallback = "gemma-test", "gemma-test-2", True
    gemma_timeout, gemma_retries = 5, 1


def test_gemma_gets_the_decision_the_sources_and_the_critics_complaints():
    res = _res()
    labels = label_sources(res)
    client = FakeClient({"answer": "30 days [S1].", "claims": [{"kind": "fact", "role": "applies", "text": "The notice is 30 days.", "cites": ["S1"]}]})
    d = GemmaSynthesizer(Cfg(), client).generate("How much notice?", res, labels, "2025-06-30", issues=["C1: No cited passage entails the claim."])
    p = client.prompts[0]
    assert "30 calendar days" in p and "[S1] APPLIES" in p and "[S2] SET ASIDE" in p and "was rejected" in p and "No cited passage entails" in p
    assert d["writer"] == "Gemma (gemma-test)"


def test_no_reply_from_gemma_is_an_error_not_a_substitute_answer():
    with pytest.raises(SynthesizerError):
        GemmaSynthesizer(Cfg(), FakeClient(None)).generate("q", _res(), label_sources(_res()), "2025-06-30")


def test_first_draft_is_written_before_any_decision_exists():
    p = build_prompt("q", None, label_candidates([_src("A", "30 calendar days", "applies")], {}), "2025-06-30")
    assert "No decision has been made yet" in p and "may overrule your proposal" in p and "Decision made by the rules engine" not in p


def test_a_decision_once_made_is_given_to_gemma_and_marked_final():
    assert "Decision made by the rules engine (do not change it)" in build_prompt("q", _res(), label_sources(_res()), "2025-06-30")
