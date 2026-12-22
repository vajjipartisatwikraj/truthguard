"""Ingestion that adapts to the document: bracketed clause numbers, wrapped lines, tables, header details on one line,
and rules read from free prose by a language model (replaced here by a fake that answers from the clause text)."""
import re

import pytest

from truthguard.config import Config
from truthguard.ingestion.chunk import chunk_document
from truthguard.ingestion.extract_llm import enrich_rules, validate
from truthguard.ingestion.metadata import extract_metadata, flat, parse_date
from truthguard.ingestion.models import Block, ParsedDoc
from truthguard.ingestion.rules import parse_value
from truthguard.ingestion.structure import merge_wrapped, parse_marker, split_header_pairs

P = lambda t, page=1: Block("para", t, page)


def doc(*blocks):
    return ParsedDoc(list(blocks), 2, "pdf_text", 1.0)


HANDBOOK = doc(
    Block("title", "DOCUMENT ID: HR-POL-2024-001 ò STATUS: ACTIVE (BASELINE) ò AUTHORITY: BOARD APPROVED"),
    Block("heading", "Acme Corp: Human Resources Policy Handbook"),
    P("EFFECTIVE DATE: JANUARY 15, 2024 ò VERSION: 2.1 ò SCOPE: ALL GLOBAL OFFICES"),
    Block("heading", "Section 2: Recruitment"),
    P("2.1 Standard Hiring Process"),
    P("[2.1.2] Candidates who fail the Bar Raiser stage are subject to a 6-month cooling-off period before"),
    P("they may re-apply for any role."),
    P("Handbook (v2.1) Page 1 of 3", 1),
    P("[2.1.3] The interview has four stages."),
    P("2.3 Probation Period"),
    P("[2.3.1] All new full-time employees are subject to a probation period of 6 months. Either party may end"),
    P("employment with 14 calendar days' written notice."),
    Block("table", "", 2, rows=[["Band", "Bonus"], ["Band 1", "$1,500"], ["Band 2", "$3,000"]]),
    P("Employees completing 5 years of tenure are eligible for a 4-week paid sabbatical.", 2),
)


@pytest.mark.parametrize("line,no", [("3.1 Text here", "3.1"), ("[3.1] Text here", "3.1"), ("(3.1) Text here", "3.1"), ("3.1. Text here", "3.1"),
                                     ("Section 3.1 Text here", "3.1"), ("Clause 2.1.4: Text here", "2.1.4"), ("[2.1.1.1] Text here", "2.1.1.1")])
def test_clause_numbers_in_any_common_style(line, no):
    assert parse_marker(line)[0] == no and parse_marker(line)[1].startswith("Text")


def test_things_that_are_not_clause_numbers():
    assert parse_marker("Section 3: Remote work") is None and parse_marker("(1) Recruiter screening") is None
    assert parse_marker("12.05.2024 was the date") is None


def test_header_details_on_one_line_or_under_other_names():
    h = split_header_pairs("DOCUMENT ID: HR-POL-2024-001 ò STATUS: ACTIVE (BASELINE) ò AUTHORITY: BOARD APPROVED")
    assert h == {"document id": "HR-POL-2024-001", "status": "ACTIVE (BASELINE)", "authority": "BOARD APPROVED"}
    assert split_header_pairs("Policy No: P-12 | Effective from: 1 March 2023")["effective date"] == "1 March 2023"
    assert split_header_pairs("Status quo is maintained: yes") == {}


def test_wrapped_lines_become_one_paragraph_and_page_furniture_goes():
    blocks = [P("First sentence ends here."), P("A second line that"), P("carries on."), P("Report (v1) Page 1 of 3"), P("[1.2] Next clause")]
    out = [b.text for b in merge_wrapped([b for b in blocks if "Page 1 of" not in b.text])]
    assert out == ["First sentence ends here.", "A second line that carries on.", "[1.2] Next clause"]


def test_the_handbook_is_cut_into_numbered_clauses_under_their_headings():
    title, header, chunks = chunk_document("D-1", HANDBOOK)
    assert title == "Acme Corp: Human Resources Policy Handbook"
    assert header["document id"] == "HR-POL-2024-001" and header["effective date"] == "JANUARY 15, 2024" and header["version"] == "2.1"
    clauses = {c.clause_no: c for c in chunks if c.kind == "clause"}
    assert list(clauses) == ["2.1.2", "2.1.3", "2.3.1"]
    assert clauses["2.1.2"].text.endswith("they may re-apply for any role.")           # the wrapped line was joined
    assert clauses["2.1.2"].section == "Section 2: Recruitment › 2.1 Standard Hiring Process"
    assert "needs_rule" in clauses["2.1.2"].flags and "needs_rule" not in clauses["2.1.3"].flags   # "four stages" is no rule value
    assert not any("Page 1 of 3" in c.text for c in chunks)


def test_metadata_in_the_handbooks_own_words():
    title, header, chunks = chunk_document("D-1", HANDBOOK)
    m = flat(extract_metadata(title, header, [], "x.pdf", Config()))
    assert (m["doc_id"], m["doc_type"], m["authority"], m["status"], m["version"], m["effective_date"]) == \
           ("HR-POL-2024-001", "POLICY", 1, "APPROVED", "2.1", "2024-01-15")
    assert flat(extract_metadata("t", {"status": "Proposed - under review"}, [], "x.txt", Config()))["status"] == "DRAFT"


def test_dates_in_any_case_and_abbreviation():
    assert parse_date("JANUARY 15, 2024").isoformat() == "2024-01-15"
    assert parse_date("15th Jan 2024").isoformat() == "2024-01-15"
    assert parse_date("1 sept. 2023").isoformat() == "2023-09-01"


def test_values_written_many_ways():
    assert parse_value("6-month (180 calendar days)") == (6.0, "months")
    assert parse_value("$1,000 USD") == (1000.0, "usd") and parse_value("1,000 USD") == (1000.0, "usd")
    assert parse_value("up to 5 days per week") == (5.0, "days") and parse_value("15%") == (15.0, "percent")


# ---------------------------------------------------------------- the language-model pass, with a fake model
class FakeModel:
    """Answers from the clause text, like a careful reader would; one wrong answer is added to prove it gets thrown out."""

    def __init__(self):
        self.calls = 0

    def generate_json(self, prompt, max_tokens=0):
        self.calls += 1
        facts = []
        for m in re.finditer(r"^\[(c\d+)\] under \"[^\"]*\":(?: \[table columns: [^\]]*\] row:)? (.*)$", prompt, re.M):
            cid, text = m.groups()
            if "cooling-off" in text:
                facts.append(dict(id=cid, topic="cooling-off period", subject="candidates who fail the bar raiser", value="6-month",
                                  evidence="Candidates who fail the Bar Raiser stage are subject to a 6-month cooling-off period before they may re-apply for any role."))
                facts.append(dict(id=cid, topic="notice period", subject="candidates", value="99 days"))          # not in the clause
            elif "probation" in text:
                facts.append(dict(id=cid, topic="probation period", subject="new full-time employees", value="6 months", evidence="All new full-time employees are subject to a probation period of 6 months."))
                facts.append(dict(id=cid, topic="probation notice", subject="new full-time employees", value="14 calendar days", evidence="Either party may end employment with 14 calendar days' written notice."))
            elif "Band 1" in text or "Band 2" in text:
                v = "$1,500" if "Band 1" in text else "$3,000"
                facts.append(dict(id=cid, topic="referral bonus", subject=("band 1" if "Band 1" in text else "band 2") + " employees", value=v))
            elif "sabbatical" in text:
                facts.append(dict(id=cid, topic="sabbatical duration", subject="employees with 5 years of tenure", value="4-week"))
        return dict(facts=facts), "", dict(model="fake")


def test_free_prose_becomes_rules_and_only_values_found_in_the_clause_survive(tmp_path):
    cfg = Config(data_dir=tmp_path)
    title, _, chunks = chunk_document("D-1", HANDBOOK)
    model = FakeModel()
    stats = enrich_rules(chunks, title, cfg, client=model)
    by_no = {c.clause_no: c for c in chunks if c.kind == "clause"}
    assert by_no["2.1.2"].rule.rule_key == "cooling-off period|candidates who fail the bar raiser|"
    assert by_no["2.1.2"].rule.value_text == "6-month" and stats["rejected"] == 1                  # "99 days" was thrown out
    # two values in one clause: two clauses, the whole text kept as a paragraph
    assert by_no["2.3.1"].rule.value_text == "6 months" and by_no["2.3.1(2)"].rule.value_text == "14 calendar days"
    assert by_no["2.3.1(2)"].text.startswith("Either party")
    assert any(c.kind == "paragraph" and c.text.startswith("[2.3.1]".strip("[]")) or c.text.startswith("All new") for c in chunks)
    # table rows are read with their column headings; a rule in plain prose gets a paragraph label
    assert by_no["T1.1"].rule.value_text == "$1,500" and by_no["T1.2"].rule.value_text == "$3,000"
    assert by_no["P1"].rule.topic == "sabbatical duration"
    assert not any(f.startswith("needs_rule") for c in chunks for f in c.flags)
    # the same document again calls nothing: answers are cached by clause text
    _, _, again = chunk_document("D-1", HANDBOOK)
    second = FakeModel()
    enrich_rules(again, title, cfg, client=second)
    assert second.calls == 0


def test_without_a_key_nothing_is_guessed_and_the_miss_is_counted(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    title, _, chunks = chunk_document("D-1", HANDBOOK)
    stats = enrich_rules(chunks, title, Config(data_dir=tmp_path))
    assert stats["unextracted"] >= 2 and "GEMINI_API_KEY" in stats["note"]
    assert not any(c.rule and c.rule.topic for c in chunks)


def test_an_invented_value_is_rejected():
    clause = "Employees receive 10 paid sick days per year."
    assert validate(dict(topic="sick leave", subject="employees", value="10 paid sick days"), clause)
    assert validate(dict(topic="sick leave", subject="employees", value="12 days"), clause) is None
    assert validate(dict(topic="sick leave", subject="", value="10 paid sick days"), clause) is None
