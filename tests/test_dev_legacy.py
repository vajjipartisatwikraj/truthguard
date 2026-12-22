from truthguard.devtools.legacy import upgrade_steps


def _step(idx, key, detail=None, status="ok"):
    return dict(idx=idx, key=key, title=key, status=status, duration_ms=5.0, detail=detail or {}, at="")


OLD = _step(1, "retrieve", dict(
    routed_rules=[dict(rule_key="a", card="notice period for Data staff", score=2.5)],
    rankers=dict(bm25=[dict(rule_key="a", card="notice period for Data staff")], vector=[dict(rule_key="a", card="notice period for Data staff")]),
    relevance=dict(enabled=True, ok=True, probability=0.94, topic="notice period")))


def test_old_retrieve_step_becomes_the_retriever_steps():
    out = upgrade_steps([_step(0, "analyze"), OLD, _step(2, "synthesize")])
    assert [s["key"] for s in out] == ["analyze", "search_keywords", "search_meaning", "search_merge", "relevance", "synthesize"]
    assert [s["idx"] for s in out] == list(range(6))
    assert "Both searches ranked it first" in out[3]["detail"]["happened"]
    assert out[4]["detail"]["passed"] is True and out[4]["status"] == "ok"


def test_a_rejected_old_question_keeps_its_warning_and_new_runs_are_left_alone():
    bad = dict(OLD, detail=dict(OLD["detail"], relevance=dict(enabled=True, ok=False, probability=0.2, topic="x")))
    assert upgrade_steps([bad])[3]["status"] == "warn"
    new = [_step(0, "analyze"), _step(1, "search_keywords")]
    assert [s['key'] for s in upgrade_steps(new)] == ['analyze', 'search_keywords']
