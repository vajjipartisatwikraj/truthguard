"""Fast unit tests for pure logic: no models, database or corpus needed."""
import json
from pathlib import Path

from truthguard.audit import AuditLog, verify_chain
from truthguard.core.values import NONE, normalize, same
from truthguard.ingestion.mask import find_names, mask_text
from truthguard.ingestion.metadata import parse_date
from truthguard.ingestion.rules import extract_rule, make_rule_key


def test_values_compare_like_a_person():
    assert same(normalize("14 days"), normalize("14 calendar days"))
    assert same(normalize("$75"), normalize("USD 75"))
    assert not same(normalize("30 business days"), normalize("30 calendar days"))   # the unit trap
    assert normalize("this rule was withdrawn") == NONE
    assert normalize("no number here") is None


def test_rule_extraction_and_key():
    r = extract_rule("For Economy Saver fares on domestic routes, the applicable refund request window is set at 14 calendar days.")
    assert (r.topic, r.subject, r.value_text) == ("refund request window", "Economy Saver fares on domestic routes", "14 calendar days")
    assert r.rule_key == make_rule_key("Refund request window", "economy saver fares on domestic routes", None)


def test_rule_extraction_region_exception_and_amendment():
    r = extract_rule("The change fee for Group bookings in EU is USD 75, except for loyalty Gold members, for whom it is USD 50.")
    assert r.region == "EU" and r.value_text == "USD 75" and r.exception["group"] == "loyalty Gold members"
    a = extract_rule("Clause 4.2 of NW-POL-1234 is amended to read: The change fee for Group bookings is USD 90.")
    assert a.amends_doc == "NW-POL-1234" and a.amends_clause == "4.2" and a.value_text == "USD 90"


def test_unmatched_clause_has_no_rule_key():
    assert extract_rule("This sentence states nothing structured.").rule_key is None


def test_masking_hides_people_but_keeps_values_and_dates():
    text = "Fee is USD 10,000 from 2024-03-01. For questions contact Lena Ibrahim, lena.ibrahim@acme.example, +1 555 0151."
    masked, _ = mask_text(text, find_names([text]))
    assert "Lena Ibrahim" not in masked and "@acme.example" not in masked and "555" not in masked
    assert "USD 10,000" in masked and "2024-03-01" in masked


def test_date_formats():
    assert str(parse_date("2024-03-01")) == str(parse_date("1 March 2024")) == str(parse_date("March 1, 2024")) == "2024-03-01"
    assert parse_date("sometime soon") is None


def test_audit_chain_detects_tampering(tmp_path: Path):
    log = AuditLog(tmp_path / "chain.jsonl")
    for i in range(5):
        log.append({"question": f"q{i}", "answer": i})
    assert verify_chain(log.path)["ok"]
    lines = log.path.read_text(encoding="utf-8").splitlines()
    e = json.loads(lines[2])
    e["answer"] = "TAMPERED"
    lines[2] = json.dumps(e)
    log.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = verify_chain(log.path)
    assert not result["ok"] and result["first_bad_line"] == 3
