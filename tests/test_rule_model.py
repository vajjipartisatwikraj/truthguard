"""Rule model v2 and ingestion that does not depend on one organisation: an IT security policy and a lab safety notice, no HR wording.
No network: the language model and the embedding model are stubs."""
import json
import sqlite3
from types import SimpleNamespace

from truthguard.config import Config
from truthguard.ingestion.canonical import canonicalize
from truthguard.ingestion.chunk import chunk_document
from truthguard.ingestion.classify import refine
from truthguard.ingestion.extract_llm import enrich_rules, validate
from truthguard.ingestion.metadata import extract_metadata
from truthguard.ingestion.models import Block, ChunkRec, ParsedDoc, RuleInfo
from truthguard.ingestion.rules import make_rule_key
from truthguard.ingestion.store import SCHEMA

TEXT = ("Remote access to the production network requires written approval from the security officer before a laptop is connected. "
        "Administrators must change their password every 60 days when connecting from outside the head office.")


class Model:
    def __init__(self, facts=None, matches=None):
        self.facts, self.matches, self.prompts = facts or [], matches or [], []

    def generate_json(self, prompt, max_tokens=0):
        self.prompts.append(prompt)
        if "NEW" in prompt and "CANDIDATE" in prompt:
            return {"matches": self.matches}, "", {}
        return {"facts": self.facts}, "", {"model": "stub"}


def fact(**kw):
    base = dict(id="c0", topic="remote access approval", subject="laptop users", region=None, kind="text", value="written approval from the security officer",
                conditions=[], evidence="Remote access to the production network requires written approval from the security officer before a laptop is connected.",
                exception=None, withdrawn=False)
    return dict(base, **kw)


def test_a_requirement_without_a_number_is_a_candidate_and_becomes_a_text_rule(tmp_path):
    parsed = ParsedDoc(blocks=[Block("title", "Remote Access Standard"), Block("para", "1.1 " + TEXT.split(". ")[0] + ".")], n_pages=1, method="txt", conf=1.0)
    title, _h, chunks = chunk_document("D", parsed)
    assert any("needs_statement" in c.flags for c in chunks)
    cfg = Config(data_dir=tmp_path)
    enrich_rules(chunks, title, cfg, client=Model([fact()]))
    r = next(c.rule for c in chunks if c.rule)
    assert (r.value_kind, r.value_text, r.value_num) == ("text", "written approval from the security officer", None)


def test_conditions_must_be_in_the_clause_and_boolean_needs_its_sentence():
    ok = validate(fact(kind="number", value="60 days", topic="password change interval", subject="administrators",
                       conditions=[dict(attribute="location", relation="equals", value="outside the head office"),
                                   dict(attribute="device", relation="equals", value="a tablet")],
                       evidence="Administrators must change their password every 60 days when connecting from outside the head office."), TEXT)
    assert [c["value"] for c in ok["conditions"]] == ["outside the head office"]        # the invented condition is dropped
    assert validate(fact(kind="boolean", value="required"), TEXT)["value"] == "required"
    assert validate(fact(kind="boolean", value="required", evidence="Everyone must wear a badge."), TEXT) is None   # no real sentence behind it
    assert validate(fact(kind="boolean", value="sometimes"), TEXT) is None
    assert validate(fact(kind="number", value="45 days", topic="password change interval"), TEXT) is None         # the value is not in the clause


def test_a_delay_must_be_a_length_of_time():
    assert validate(fact(kind="number", value="$500", topic="refund payment delay", evidence=""), "The refund of $500 is paid after 30 days.") is None


# ---- names across documents
def vec(text):                     # a stub embedding: words decide the direction
    words = {"remote": 0, "access": 1, "offsite": 0, "login": 1, "password": 2, "badge": 3, "staff": 4, "users": 4}
    v = [0.0] * 6
    for w in text.lower().split():
        v[words.get(w, 5)] += 1.0
    return v


def embed(texts):
    return [vec(t) for t in texts]


def library(tmp_path, rows):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    for i, (topic, subject, kind, value) in enumerate(rows):
        db.execute("INSERT INTO chunks(chunk_id, doc_uid, kind, rule_key, topic, subject, value_kind, value_text) VALUES (?,?,?,?,?,?,?,?)",
                   (f"x{i}", "OLD", "clause", make_rule_key(topic, subject, None), topic, subject, kind, value))
    return db


def new_chunk(topic, subject, value="30 days", kind="number"):
    r = RuleInfo(topic=topic, subject=subject, rule_key=make_rule_key(topic, subject, None), value_text=value, value_kind=kind)
    return ChunkRec("n", "NEW", "clause", "text", rule=r)


def test_same_policy_in_other_words_gets_the_library_name(tmp_path):
    db = library(tmp_path, [("remote access approval", "staff users", "text", "written approval")])
    chunks = [new_chunk("offsite login approval", "staff users", "manager sign-off", "text")]
    model = Model(matches=[dict(id=0, library="remote access approval")])
    stats = canonicalize(chunks, db, Config(data_dir=tmp_path), embed, client=model)
    assert chunks[0].rule.topic == "remote access approval" and chunks[0].rule.rule_key == make_rule_key("remote access approval", "staff users", None)
    assert stats["topics_merged"] == 1 and stats["calls"] == 1


def test_a_name_that_was_not_offered_is_refused(tmp_path):
    db = library(tmp_path, [("remote access approval", "staff users", "text", "written approval"), ("password change interval", "staff users", "number", "60 days")])
    chunks = [new_chunk("offsite login approval", "staff users", "manager sign-off", "text")]
    stats = canonicalize(chunks, db, Config(data_dir=tmp_path), embed, client=Model(matches=[dict(id=0, library="password change interval")]))
    assert chunks[0].rule.topic == "offsite login approval" and stats["topics_merged"] == 0


def test_names_already_in_the_library_cost_nothing(tmp_path):
    db = library(tmp_path, [("remote access approval", "staff users", "text", "written approval")])
    model = Model()
    stats = canonicalize([new_chunk("Remote Access Approval", "Staff Users", "x", "text")], db, Config(data_dir=tmp_path), embed, client=model)
    assert model.prompts == [] and stats["calls"] == 0


def test_the_first_document_defines_the_names(tmp_path):
    db = library(tmp_path, [])
    model = Model()
    canonicalize([new_chunk("remote access approval", "staff users", "x", "text")], db, Config(data_dir=tmp_path), embed, client=model)
    assert model.prompts == []


def test_without_a_key_nothing_is_merged(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    db = library(tmp_path, [("remote access approval", "staff users", "text", "written approval")])
    chunks = [new_chunk("offsite login approval", "staff users", "x", "text")]
    stats = canonicalize(chunks, db, Config(data_dir=tmp_path), embed)
    assert chunks[0].rule.topic == "offsite login approval" and "GEMINI_API_KEY" in stats["note"]


# ---- what kind of document
def meta_for(title, header=None):
    return extract_metadata(title, header or {}, [], "doc.pdf", Config())


def test_a_document_that_says_it_overrides_others_is_ranked_by_what_it_says(tmp_path):
    m = meta_for("Notice of Change to Laboratory Rules")
    cfg = Config(data_dir=tmp_path)
    class M:
        def generate_json(self, prompt, max_tokens=0):
            return {"doc_type": "DIRECTIVE", "draft": False, "reason": "'takes precedence over all earlier lab rules'"}, "", {}
    out = refine(m, "Notice of Change to Laboratory Rules", {}, ["This notice takes precedence over all earlier lab rules."], cfg, client=M())
    assert out["used"] and m["doc_type"]["value"] == "DIRECTIVE" and m["authority"]["value"] == cfg.authority_map["DIRECTIVE"] == 0
    assert "precedence" in m["authority"]["source"]


def test_an_explicit_header_type_is_kept_and_no_call_is_made(tmp_path):
    m = meta_for("Lab Safety Standard", {"type": "policy"})
    class M:
        def generate_json(self, *a, **k):
            raise AssertionError("must not be called")
    out = refine(m, "Lab Safety Standard", {"type": "policy"}, [], Config(data_dir=tmp_path), client=M())
    assert not out["used"] and m["doc_type"]["value"] == "POLICY"


def test_a_proposal_is_marked_draft(tmp_path):
    m = meta_for("Proposed Lab Rules for 2027")
    class M:
        def generate_json(self, *a, **k):
            return {"doc_type": "POLICY", "draft": True, "reason": "'proposed, pending approval'"}, "", {}
    refine(m, "Proposed Lab Rules for 2027", {}, ["Proposed, pending approval."], Config(data_dir=tmp_path), client=M())
    assert m["status"]["value"] == "DRAFT"


def test_one_rule_worded_two_ways_in_one_document_gets_one_name(tmp_path):
    db = library(tmp_path, [])
    chunks = [new_chunk('remote access approval', 'staff users', 'written approval', 'text'), new_chunk('offsite login approval', 'staff users', 'manager sign-off', 'text')]
    stats = canonicalize(chunks, db, Config(data_dir=tmp_path), embed, client=Model(matches=[dict(id=0, library='remote access approval')]))
    assert {c.rule.topic for c in chunks} == {'remote access approval'} and stats['topics_merged'] == 1


def test_one_amount_in_two_currencies_is_one_rule():
    from truthguard.ingestion.extract_llm import one_per_currency
    base = dict(topic='premium', subject='specialists', kind='number', conditions=[])
    usd, inr, days = dict(base, value='+$2,500'), dict(base, value='+₹75,000'), dict(base, topic='delay', value='120 days')
    assert one_per_currency([usd, inr, days]) == [usd, days]
    other = dict(base, subject='managers', value='+₹75,000')
    assert one_per_currency([usd, other]) == [usd, other]
