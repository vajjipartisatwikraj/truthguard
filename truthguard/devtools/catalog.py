"""Plain-language description of every pipeline step, for the Dev Mode overview and the step inspector.

Keep in step with the code: each `where` names the function that does the work.
"""
from __future__ import annotations

PIPELINES = {
    "ask": dict(
        title="Answering a question",
        summary="Retrieve, then the Synthesizer drafts from the passages, the NLI Critic checks every claim, and only then do the trust rules (the Resolver) decide. If the draft and the decision disagree, the draft is rewritten with the decision.",
        agents=[
            dict(key="analyzer", title="Analyzer", note="reads the question: what is asked, what the person says about themselves, date, region", icon="help"),
            dict(key="retriever", title="Retriever", note="hybrid search, every version of the rule", icon="search", row=True),
            dict(key="synthesizer", title="Synthesizer", note="drafts a cited answer from the passages", icon="edit"),
            dict(key="critic", title="Critic", note="NLI: contradiction, staleness, unsupported claims", icon="shield", row=True),
            dict(key="resolver", title="Resolver", note="decides status: supersession, in force, scope, authority, date", icon="scale", row=True),
            dict(key="output", title="Output", note="trusted answer, or unresolved for a person; evidence passport", icon="fingerprint", row=True),
        ],
        steps=[
            dict(key="analyze", agent="analyzer", title="Analyze the question", where="answering.analyze.analyze_question",
                 does="Reads the as-of date and region, and what kind of answer is wanted. A question for a list, a person or a reason is turned away here."),
            dict(key="search_keywords", agent="retriever", title="Keyword search", where="retrieval.search.Retriever._route (BM25)",
                 does="Looks for the question's words in every rule card."),
            dict(key="search_meaning", agent="retriever", title="Meaning search", where="retrieval.search.Retriever._route (vectors)",
                 does="Finds the rule cards closest in meaning to the question, even when the words differ."),
            dict(key="search_merge", agent="retriever", title="Merge and rerank", where="retrieval.search.Retriever._route (fusion, cross-encoder)",
                 does="Combines the two lists, then a cross-encoder scores how well each rule answers the question."),
            dict(key="relevance", agent="retriever", title="Relevance check", where="retrieval.relevance.RelevanceGate.check",
                 does="Is the best rule about the same topic as the question? If not, the answer is Not covered."),
            dict(key="scope", agent="retriever", title="Scope check", where="resolver.Resolver.scope",
                 does="Does the rule fit the region and the staff group or product in the question? If it cannot tell, the user is asked."),
            dict(key="fetch_versions", agent="retriever", title="Fetch every version", where="resolver.Resolver.scope",
                 does="Collects every clause that states the rule, from every document, drafts and expired ones included."),
            dict(key="synthesize", agent="synthesizer", title="Synthesize the draft", where="synthesizer.gemma / synthesizer.draft",
                 does="A language model (Gemini Flash by default, or Gemma) or the rule-based drafter writes the answer and its claims from the passages, before any trust rule has decided: one fact per claim with a citation, plus a proposed ruling."),
            dict(key="critic_citation_check", agent="critic", title="Citation check", where="critic.nli_critic.NLICritic.review (C1)",
                 does="Do the cited labels exist, and does every value in a claim appear in the passage it cites?"),
            dict(key="critic_cross_check", agent="critic", title="Cross-check passages (NLI)", where="critic.nli_critic.NLICritic.review (C2)",
                 does="NLI between passages about the same rule. Contradictions between passages that are both still current go to the Resolver."),
            dict(key="critic_split_claims", agent="critic", title="Split into claims", where="critic.nli_critic.NLICritic.review (C3)",
                 does="One fact per claim. A claim with two values is rejected."),
            dict(key="critic_argue_claims", agent="critic", title="Argue each claim (pro and con)", where="critic.nli_critic.NLICritic.review (C4)",
                 does="For each claim, NLI (premise = passage, hypothesis = claim) over the cited passages, the other versions, and a fresh search of the corpus: who entails it, who contradicts it."),
            dict(key="critic_date_scope", agent="critic", title="Date and scope", where="critic.nli_critic.NLICritic.review (C5)",
                 does="Is a cited passage out of date (draft, not yet effective, expired, replaced by a later document)? Does an exception for a group named in the question apply?"),
            dict(key="critic_judge", agent="critic", title="Judge", where="critic.nli_critic.NLICritic.review",
                 does="A verdict per claim. Pass sends the draft on to the Resolver with what was found; revise sends it back to the Synthesizer with the problems."),
            dict(key="resolve", agent="resolver", title="Resolver: apply the trust rules", where="resolver.Resolver.resolve",
                 does="Applies the trust rules (authority, which date wins, links, ties) to what the Critic found and decides the value. Contradicting current passages of equal or higher authority make the answer unresolved."),
            dict(key="route", agent="resolver", title="Route", where="answering.workflow.AnswerWorkflow.run",
                 does="Compares the draft's ruling with the Resolver's decision. A match goes on to Finalize; a mismatch sends the draft back to the Synthesizer together with the decision."),
            dict(key="finalize", agent="output", title="Finalize: cite and set the status", where="answering.workflow.AnswerWorkflow.run",
                 does="Fixes the status, value and sources. A draft that never passed is not shown as an answer."),
            dict(key="passport", agent="output", title="Passport: write the hash-chained record", where="audit.AuditLog.append",
                 does="Writes the question, sources, claim verdicts and decision, linked to the previous record by SHA-256."),
        ]),
    "ingest": dict(
        title="Adding a document",
        summary="A file becomes clauses, facts and links, then enters the search indexes. Scanned pages are read with OCR.",
        steps=[
            dict(key="file", title="Pick up the file", where="ingestion.pipeline.ingest_paths", does="Finds the supported files in the upload."),
            dict(key="intake", title="Check for exact duplicates", where="ingestion.pipeline.ingest_one", does="Hashes the file; an identical file is skipped."),
            dict(key="parse", title="Read the text (OCR if scanned)", where="ingestion.parse.parse_file", does="Reads PDF, DOCX or TXT. Scanned pages go through OCR and are re-read when lines look wrong."),
            dict(key="chunk", title="Split into clauses", where="ingestion.chunk.chunk_document", does="Finds numbered clauses, paragraphs and table rows, and the rule each clause states."),
            dict(key="metadata", title="Extract type, dates and status", where="ingestion.metadata.extract_metadata", does="Reads document id, type, authority, issue, effective and expiry dates and approval status."),
            dict(key="mask", title="Mask personal data", where="ingestion.mask.mask_text", does="Replaces names, emails and phone numbers before anything is stored or indexed."),
            dict(key="dedup", title="Check for near duplicates", where="ingestion.pipeline.ingest_one", does="Same content in another format is linked to the first copy."),
            dict(key="store", title="Save the document and clauses", where="ingestion.store.Store", does="Writes documents, clauses, search text and the review queue."),
            dict(key="links", title="Resolve links between documents", where="ingestion.links.resolve_links", does="Matches 'replaces / amends / withdraws' references to real documents."),
            dict(key="index", title="Build the search and rule indexes", where="retrieval.rules_index.build_rule_index", does="Embeds clauses, builds rule cards and rewrites the graph."),
            dict(key="reload", title="Engine reloads the index", where="api.services.engine.EngineService", does="The answering engine restarts on the new data."),
        ]),
    "escalation": dict(
        title="Escalating to a person",
        summary="When the rules cannot decide, or a user doubts an answer, a knowledge admin decides.",
        steps=[
            dict(key="created", title="Escalation raised", where="api.services.questions.EscalationService.create", does="Created automatically for unresolved answers, or by an end user."),
            dict(key="queued", title="Waiting for a knowledge admin", where="api.services.questions.EscalationService", does="Open escalations appear in the admin queue."),
            dict(key="take", title="Taken for review", where="api.services.questions.EscalationService.update", does="An admin takes it."),
            dict(key="resolve", title="Resolved", where="api.services.questions.EscalationService.update", does="The admin records the value that applies, or a note."),
        ]),
    "config": dict(
        title="Changing the trust rules",
        summary="Authority order, tie-break policy and thresholds are versioned and every change is written to the audit chain.",
        steps=[
            dict(key="request", title="Change requested", where="api.routers.work.update_trust", does="An admin submits new values with a reason."),
            dict(key="validate", title="Checked the new values", where="api.schemas.models.TrustConfigBody", does="Types, ranges and the five document types are checked."),
            dict(key="diff", title="Compared with the current version", where="api.services.trust.describe_changes", does="Lists exactly what changed."),
            dict(key="audit", title="Written to the audit chain", where="audit.AuditLog.append", does="The new version is appended to a hash-chained file."),
            dict(key="apply", title="Engine reloads the Resolver and Critic", where="api.services.engine.EngineService.apply_trust", does="Takes effect on the next question."),
        ]),
}

COMPONENTS = [
    dict(name="Ingestion", where="truthguard/ingestion", does="Documents to clauses, facts, links and indexes."),
    dict(name="Retrieval", where="truthguard/retrieval", does="Question to matching rules and every version of them."),
    dict(name="Resolver", where="truthguard/resolver", does="Decides which source wins. Deterministic."),
    dict(name="Critic", where="truthguard/critic", does="Checks every claim with NLI (entailment and contradiction) and routes the answer."),
    dict(name="NLI", where="truthguard/nli", does="Local cross-encoder that says whether a passage entails, contradicts or is neutral to a statement."),
    dict(name="Synthesizer", where="truthguard/synthesizer", does="Writes and verifies the final sentence."),
    dict(name="Audit", where="truthguard/audit", does="Hash-chained evidence passports."),
]
