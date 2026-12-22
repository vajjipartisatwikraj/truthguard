from truthguard.devtools.explain import add_explanations


def step(key, detail, status="ok"):
    return dict(idx=0, key=key, title=key, status=status, duration_ms=1.0, detail=detail, at="")


RESOLVE = step("resolve", dict(status="CONFLICT_RESOLVED", final_value="USD 60", rule_applied="effective_date", reason="Among sources of equal authority the version effective latest applies.",
                               steps=["drop drafts"]))
ROUTE = step("route", dict(route="revise", goes_to="Synthesizer", note="x",
                           issues=["C3: the trust rules decided that ['S1', 'S2'] prevails, not ['S1'].",
                                   "C3: the reason given is 'effective_date'; the trust rules' reason is ['other']."]), "warn")


def test_a_mismatch_route_says_why_the_draft_goes_back():
    out = add_explanations([RESOLVE, ROUTE])[1]["detail"]
    assert "decided USD 60" in out["happened"] and "rewritten" in out["happened"]
    assert "together with the decision" in out["passes"]
    assert out["items"][0]["label"] == "C3: the trust rules decided that S1, S2 prevails, not S1."     # brackets and quotes removed


def test_a_critic_route_is_told_apart_from_the_resolvers():
    sent_back = step("route", dict(route="revise", goes_to="Synthesizer", issues=["C1: The claim cites no source."]), "warn")
    assert "Critic found problems" in add_explanations([sent_back])[0]["detail"]["did"]


def test_steps_that_already_explain_themselves_are_left_alone():
    done = step("search_keywords", dict(did="a", happened="b", passes="c"))
    assert add_explanations([done])[0]["detail"] == dict(did="a", happened="b", passes="c")


def test_every_step_the_workflow_records_gets_the_three_parts():
    keys = ["analyze", "synthesize", "critic_citation_check", "critic_cross_check", "critic_split_claims", "critic_argue_claims", "critic_date_scope",
            "critic_judge", "resolve", "finalize", "passport"]
    details = dict(analyze=dict(as_of="2025-06-30", asks_for="a value", supported=True), synthesize=dict(writer="W", answer="x", claims=[]),
                   critic_citation_check=dict(claims_checked=1, problems=[]), critic_cross_check=dict(passages=3, related_pairs=1, contradictions=[], nli_threshold=0.8),
                   critic_split_claims=dict(claims=[]), critic_argue_claims=dict(claims=[]), critic_date_scope=dict(notes=[], out_of_date={}),
                   critic_judge=dict(route="pass", verdicts={"SUPPORTED": 1}, passed_on={}), resolve=dict(status="CONSISTENT", final_value="1", rule_applied="no_conflict", reason="r"),
                   finalize=dict(status="CONSISTENT", outcome="verified", cited=1), passport=dict(hash="abc", trust_config_version=1))
    for s in add_explanations([step(k, details[k]) for k in keys]):
        assert s["detail"].get("did") and s["detail"].get("happened") and s["detail"].get("passes"), s["key"]
