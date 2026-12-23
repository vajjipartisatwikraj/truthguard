"""Understand step and the per-question limit on language-model calls. No network: the client is a stub."""
from datetime import date
from types import SimpleNamespace

import truthguard.core.llm as llm
from truthguard.answering.understand import Understander, validate

Q = "I live 55 km from the office and I am a Band 3 engineer. How many days per week must I be in the office?"
CFG = SimpleNamespace(max_parts=3, synth_model="m", synth_fallback_model="m", gemma_timeout=5)


class Stub:
    def __init__(self, parsed):
        self.parsed, self.n = parsed, 0

    def generate_json(self, prompt, max_tokens=0):
        self.n += 1
        return self.parsed, "raw", dict(model="stub")


def test_facts_must_be_quoted_from_the_question():
    parsed = dict(parts=[dict(question="How many days per week must employees be in the office?", answer="value")],
                  facts=[dict(name="distance", value="55 km", quote="55 km"), dict(name="division", value="Research", quote="Research division")])
    u = validate(parsed, Q, 3)
    assert [f["name"] for f in u["facts"]] == ["distance"]          # the invented one is dropped
    assert u["parts"][0]["answer"] == "value"


def test_unknown_answer_type_becomes_value_and_parts_are_capped():
    parsed = dict(parts=[dict(question=f"What is rule number {i} here?", answer="nonsense") for i in range(5)], facts=[], date="2026-12-31")
    u = validate(parsed, Q, 3)
    assert len(u["parts"]) == 3 and u["n_parts"] == 5 and u["date"] == "2026-12-31"
    assert all(p["answer"] == "value" for p in u["parts"])


def test_reply_without_a_part_is_not_used():
    assert validate(dict(parts=[], facts=[]), Q, 3) is None
    assert validate("text", Q, 3) is None


def test_same_question_is_read_once():
    stub = Stub(dict(parts=[dict(question="How many days per week must employees be in the office?", answer="value")], facts=[], date=None))
    u = Understander(CFG, client=stub)
    first = u.understand(Q, date(2026, 12, 22))
    again = u.understand(Q, date(2026, 12, 22))
    assert stub.n == 1 and first["source"] == "language model" and again["cached"]


def test_unreadable_reply_passes_the_question_on_unchanged():
    u = Understander(CFG, client=Stub(None)).understand(Q, date(2026, 12, 22))
    assert u["source"] == "not read" and u["parts"][0]["question"] == Q and "as written" in u["note"]


def test_call_budget_refuses_calls_past_the_limit(monkeypatch):
    sent = []
    c = llm.LLMClient.__new__(llm.LLMClient)
    c._key, c.models, c.timeout, c.retries, c.calls = "k", ("m",), 1, 1, []
    c._lock = __import__("threading").Lock()
    c._gap, c._next, c._rl = 0.0, 0.0, __import__("threading").Lock()
    monkeypatch.setattr(c, "_once", lambda model, prompt, mt: (sent.append(1), ("ok", {}, "v"))[1])
    with llm.call_budget(2) as b:
        results = [c.generate("p")[0] for _ in range(4)]
    assert results == ["ok", "ok", None, None] and len(sent) == 2 and b.used == 2 and b.refused == 2


def test_daily_quota_stops_further_calls(monkeypatch):
    monkeypatch.setattr(llm, "_QUOTA_OFF_UNTIL", 10 ** 12)
    c = llm.LLMClient.__new__(llm.LLMClient)
    c._key, c.models, c.timeout, c.retries, c.calls = "k", ("m",), 1, 1, []
    c._lock = __import__("threading").Lock()
    text, meta = c.generate("p")
    assert text is None and meta["error"] == "daily quota exhausted"
