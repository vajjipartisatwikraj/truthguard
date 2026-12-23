"""Which rule applies to this person, and the arithmetic that is done in code. A building-access policy, no HR wording. No network."""
from truthguard.answering.applicability import decide, numeric_verdict
from truthguard.answering.calc import calculate

FACTS = [dict(name="distance", value="55 km", quote="55 km"), dict(name="role", value="contractor", quote="contractor")]


def item(key, subject, conditions=(), value="3 visits", region=None):
    return dict(rule_key=key, chunk_id=key, subject=subject, region=region, value=value, kind="number", conditions=list(conditions), evidence="text", doc_id="D")


class Model:
    def __init__(self, rules):
        self.rules, self.prompts = rules, []

    def generate_json(self, prompt, max_tokens=0):
        self.prompts.append(prompt)
        return {"rules": self.rules}, "", {}


GENERAL = item("general", "all staff", [dict(attribute="distance from site", relation="within", value="60 km")])
CARVE = item("carve", "security officers", [dict(attribute="approval", relation="equals", value="written approval from the head of security")], value="1 visit")


def test_numbers_in_a_condition_are_compared_in_code():
    cond = dict(attribute="distance from site", relation="within", value="60 km")
    assert numeric_verdict(cond, FACTS) == "yes"
    assert numeric_verdict(cond, [dict(name="distance", value="75 km", quote="")]) == "no"
    assert numeric_verdict(cond, [dict(name="a", value="5 km", quote=""), dict(name="b", value="9 km", quote="")]) is None    # two could be meant
    assert numeric_verdict(cond, [dict(name="role", value="contractor", quote="")]) is None


def test_dates_in_a_condition_are_compared_in_code():
    cond = dict(attribute="hire date", relation="after", value="1 February 2025")
    assert numeric_verdict(cond, [dict(name="hired", value="3 March 2025", quote="")]) == "yes"
    assert numeric_verdict(cond, [dict(name="hired", value="3 March 2024", quote="")]) == "no"


def test_the_general_rule_applies_and_an_exception_that_needs_a_step_is_a_caveat():
    model = Model([dict(id=0, group="yes", conditions=["yes"], missing=None), dict(id=1, group="no", conditions=["procedural"], missing=None)])
    out = decide("q", FACTS, [GENERAL, CARVE], "value", model)
    assert out["status"] == "pick" and out["pick"] == "general" and out["caveats"] == [] and out["calls"] == 1
    assert "[already checked: yes]" in model.prompts[0]                       # the model is told the distance was checked in code


def test_a_group_the_person_belongs_to_with_a_step_gives_the_general_answer_plus_the_exception():
    model = Model([dict(id=0, group="yes", conditions=["yes"], missing=None), dict(id=1, group="yes", conditions=["procedural"], missing=None)])
    out = decide("q", FACTS, [GENERAL, CARVE], "value", model)
    assert out["pick"] == "general" and out["caveats"] == ["carve"]


def test_a_fact_that_could_change_the_answer_is_noted_and_the_general_answer_given():
    spec = item("spec", "staff hired before a date", [dict(attribute="hire date", relation="before", value="1 January 2025")])
    out = decide("q", FACTS, [GENERAL, spec], "value", Model([dict(id=0, group="yes", conditions=["yes"], missing=None),
                                                           dict(id=1, group="yes", conditions=["unknown"], exception_of=0, missing="hire date")]))
    assert out["status"] == "pick" and out["pick"] == "general" and out["caveats"] == ["spec"]


def test_a_missing_fact_that_could_change_the_answer_is_asked_for():
    model = Model([dict(id=0, group="yes", conditions=["yes"], missing=None), dict(id=1, group="unknown", conditions=["unknown"], missing="hire date")])
    spec = item("spec", "staff hired before a date", [dict(attribute="hire date", relation="before", value="1 January 2025")])
    out = decide("q", FACTS, [spec], "value", Model([dict(id=0, group="yes", conditions=["unknown"], missing="hire date")]))
    assert out["status"] == "ask" and out["ask"]["attribute"] == "hire date" and out["ask"]["prompt"] == "What is your hire date?"


def test_a_less_specific_unknown_does_not_block_a_specific_yes():
    broad = item("broad", "all staff", [dict(attribute="hire date", relation="before", value="1 January 2025")])
    narrow = item("narrow", "security officers")
    out = decide("q", FACTS, [broad, narrow], "value", Model([dict(id=0, group="yes", conditions=["unknown"], missing="hire date"),
                                                           dict(id=1, group="yes", conditions=[], missing=None)]))
    assert out["status"] == "pick" and out["pick"] == "narrow"


def test_no_rule_for_this_person():
    out = decide("q", FACTS, [item("a", "visitors"), item("b", "tenants")], "value", Model([dict(id=0, group="no", conditions=[], missing=None),
                                                                                             dict(id=1, group="no", conditions=[], missing=None)]))
    assert out["status"] == "none"


def test_one_rule_without_conditions_costs_no_call():
    model = Model([])
    out = decide("q", FACTS, [item("only", "all staff")], "value", model)
    assert out["status"] == "skip" and model.prompts == []


def test_a_comparison_question_asks_how_the_value_is_meant():
    model = Model([dict(id=0, group="yes", conditions=[], missing=None, relation="at_least")])
    out = decide("q", [dict(name="flight length", value="7 hours", quote="")], [item("only", "all staff", value="8 hours")], "compare", model)
    assert out["status"] == "pick" and out["relations"] == {"only": "at_least"}


# ---- the arithmetic
def test_minimum_maximum_and_cap():
    f = [dict(name="flight_length", value="7 hours", quote="")]
    assert calculate("at_least", f, "8 hours")["holds"] is False and "does not reach the minimum of 8 hours" in calculate("at_least", f, "8 hours")["sentence"]
    assert calculate("at_least", f, "6 hours")["holds"] is True
    assert calculate("at_most", f, "6 hours")["holds"] is False
    cap = calculate("cap", [dict(name="unused days", value="18 days", quote="")], "10 days")
    assert cap["result"] == 10 and "at most 10 days count" in cap["sentence"]
    assert calculate("cap", [dict(name="unused days", value="4 days", quote="")], "10 days")["result"] == 4


def test_nothing_is_computed_when_units_differ_or_the_number_is_ambiguous():
    assert calculate("at_least", [dict(name="x", value="7 days", quote="")], "8 hours") is None
    assert calculate("at_least", [dict(name="a", value="7 hours", quote=""), dict(name="b", value="9 hours", quote="")], "8 hours") is None
    assert calculate("at_least", [dict(name="x", value="7 hours", quote="")], "written approval") is None


def test_a_number_in_the_rules_unit_is_checked_even_if_the_question_is_not_typed_as_a_comparison():
    model = Model([dict(id=0, group='yes', conditions=[], missing=None, relation='cap')])
    out = decide('q', [dict(name='unused days', value='18 days', quote='')], [item('only', 'all staff', value='10 days')], 'value', model)
    assert out['status'] == 'pick' and out['relations'] == {'only': 'cap'}


def test_a_similar_but_not_listed_role_makes_the_exception_possible_not_a_question():
    model = Model([dict(id=0, group='yes', conditions=['yes'], missing=None), dict(id=1, group='unknown', conditions=['procedural'], missing=None)])
    out = decide('q', FACTS, [GENERAL, CARVE], 'value', model)
    assert out['status'] == 'pick' and out['pick'] == 'general' and out['caveats'] == ['carve']


def test_an_exception_replaces_the_general_rule_and_all_its_versions_but_a_newer_version_does_not():
    newer_general = item('g1', 'all staff', value='5 days')
    older_general = dict(item('g2', 'all staff', value='10 days'), rule_key='g1')          # same rule, an older version
    exception = item('s', 'staff of one office', value='30 days')
    out = decide('q', FACTS, [newer_general, older_general, exception], 'value', Model([
        dict(id=0, group='yes', conditions=[], exception_of=None, missing=None), dict(id=1, group='yes', conditions=[], exception_of=None, missing=None),
        dict(id=2, group='yes', conditions=[], exception_of=0, missing=None)]))
    assert out['status'] == 'pick' and out['applicable'] == ['s'] and out['pick_key'] == 's'
    versions = decide('q', FACTS, [newer_general, older_general], 'value', Model([
        dict(id=0, group='yes', conditions=[], exception_of=None, missing=None), dict(id=1, group='yes', conditions=[], exception_of=None, missing=None)]))
    assert versions['applicable'] == ['g1', 'g2']                                          # both versions compete; the Resolver orders them


def test_every_clause_that_applies_competes_and_the_special_ones_are_marked():
    main = item('m', 'all staff', value='5 days')
    other_name = item('o', 'all staff', value='10 days')                    # the same rule under another name, another document
    special = item('s', 'staff of one office', value='30 days')
    out = decide('q', FACTS, [special, other_name, main], 'value', Model([
        dict(id=0, group='yes', conditions=[], special=True, missing=None), dict(id=1, group='yes', conditions=[], special=False, missing=None),
        dict(id=2, group='yes', conditions=[], special=False, missing=None)]), preferred_key='m')
    assert out['applicable'] == ['s', 'o', 'm'] and out['special'] == ['s'] and out['pick'] == 'm' and out['pick_key'] == 'm'
