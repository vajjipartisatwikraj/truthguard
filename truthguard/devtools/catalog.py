"""Plain-language description of every pipeline, for the Dev Mode "How it works" page and the step inspector.

Keep in step with the code: each step `key` is the key the pipeline records in its trace, and each `where` names the function
that does the work. A pipeline with `agents` groups its steps into stages; each stage says what question it answers (`asks`),
what it is given (`takes`) and what it hands on (`gives`). `by` says what does the work in a step:
  code    plain Python, deterministic
  llm     a language model call (Gemini by default)
  model   a small local model (cross-encoder, NLI, embeddings, OCR)
  search  a search index (BM25 keywords or Qdrant vectors)
"""
from __future__ import annotations

PIPELINES = {
    "ask": dict(
        title="Answering a question",
        summary="A question goes through six stages. Language models read the question, match it to the person and write a draft; "
                "local models search and check the draft; the value itself is always decided in code, by the trust rules. "
                "When the check or the decision disagrees with the draft, the draft goes back to be rewritten.",
        agents=[
            dict(key="analyzer", title="Read the question", icon="help",
                 asks="What is being asked, and what does the person say about themselves?",
                 takes="The question as typed.",
                 gives="A short policy question to search with, the facts about the person, the as-of date, and how many parts the question has."),
            dict(key="retriever", title="Find the rule", icon="search", row=True,
                 asks="Which rule in the library answers this, and which version of it is written for this person?",
                 takes="The policy question, without the personal details, and the facts about the person.",
                 gives="Every clause, from every document, that states the rule for this person. Not covered if no rule is about the topic; "
                       "a question back if a deciding fact is missing."),
            dict(key="synthesizer", title="Write a draft", icon="edit",
                 asks="What do the sources say, in a short answer with citations?",
                 takes="The clauses, with document, date and authority. On a rewrite, also what to fix.",
                 gives="A draft answer and its claims: one fact per claim, each citing a source, plus which source the draft thinks wins."),
            dict(key="critic", title="Check the draft", icon="shield", row=True,
                 asks="Is every claim backed by the passage it cites, and is that passage still in force?",
                 takes="The draft and every passage it could be checked against.",
                 gives="Pass, with what was found for the Resolver. Or back to the writer with the problems."),
            dict(key="resolver", title="Decide", icon="scale", row=True,
                 asks="When the sources disagree, which one wins?",
                 takes="The checked claims and every version of the rule.",
                 gives="The status and the value. If the draft's ruling disagrees, the draft goes back with the decision."),
            dict(key="output", title="Deliver", icon="fingerprint", row=True,
                 asks="Is the answer safe to show, and is it on record?",
                 takes="The decision and the verified draft.",
                 gives="The answer with its sources and status, and an evidence passport linked to the one before it."),
        ],
        steps=[
            dict(key="analyze", agent="analyzer", by="llm", title="Read the question", where="answering.analyze.analyze_question, answering.understand.Understander",
                 does="Code reads the as-of date, the region and what kind of answer is wanted, and turns away what it cannot answer (a list, a person, a reason). "
                      "A language model then separates the policy question from what the person says about themselves (distance, grade, office, dates) and "
                      "splits a question with several parts; each part is answered on its own. A fact is kept only if its words appear in the question."),
            dict(key="search_keywords", agent="retriever", by="search", title="Keyword search", where="retrieval.search.Retriever._route (BM25)",
                 does="Looks for the question's words in every rule card."),
            dict(key="search_meaning", agent="retriever", by="search", title="Meaning search", where="retrieval.search.Retriever._route (Qdrant vectors)",
                 does="Finds the rule cards closest in meaning to the question, even when the words differ."),
            dict(key="search_merge", agent="retriever", by="model", title="Merge and rerank", where="retrieval.search.Retriever._route (fusion, cross-encoder)",
                 does="Combines the two lists, then a cross-encoder reads the question next to each rule card and scores how well the rule answers it."),
            dict(key="relevance", agent="retriever", by="model", title="Relevance check", where="retrieval.relevance.RelevanceGate.check",
                 does="Is the best rule about the same topic as the question? If not, the answer is Not covered and nothing else runs."),
            dict(key="applies", agent="retriever", by="llm", title="Who the rule applies to", where="answering.applicability.decide",
                 does="A topic often has several rules: one for everyone, one for a grade, one within a distance, a carve-out for a role. "
                      "A language model sets the person's facts against each rule's group and conditions; numbers and dates are compared in code. "
                      "If a fact that decides it is missing, the person is asked for it."),
            dict(key="scope", agent="retriever", by="code", title="Scope check", where="resolver.Resolver.scope",
                 does="Does the rule fit the region and the staff group or product in the question? If it cannot tell, the person is asked."),
            dict(key="fetch_versions", agent="retriever", by="code", title="Fetch every version", where="resolver.Resolver.scope",
                 does="Collects every clause that states the rule, from every document. Drafts and expired ones are kept for now; the Resolver sets them aside later."),
            dict(key="synthesize", agent="synthesizer", by="llm", title="Write the draft", where="synthesizer.gemma.GemmaSynthesizer, synthesizer.draft",
                 does="A language model (Gemini Flash by default) writes a short answer and its claims from the passages, before any trust rule has decided: "
                      "one fact per claim with a citation, plus a proposed ruling. Without a model, a rule-based drafter does it."),
            dict(key="critic_citation_check", agent="critic", by="code", title="Citation check", where="critic.nli_critic.NLICritic.review (C1)",
                 does="Do the cited labels exist, and does every value in a claim appear in the passage it cites?"),
            dict(key="critic_cross_check", agent="critic", by="model", title="Compare the passages", where="critic.nli_critic.NLICritic.review (C2)",
                 does="An NLI model compares passages about the same rule. Contradictions between passages that are both in force go to the Resolver."),
            dict(key="critic_split_claims", agent="critic", by="code", title="One fact per claim", where="critic.nli_critic.NLICritic.review (C3)",
                 does="A claim with two values is rejected."),
            dict(key="critic_argue_claims", agent="critic", by="model", title="Test each claim", where="critic.nli_critic.NLICritic.review (C4)",
                 does="For each claim, the NLI model reads it against the cited passage, the other versions and a fresh search: which passages support it, which contradict it. "
                      "A claim that is a sentence of its passage word for word counts as supported without the model."),
            dict(key="critic_date_scope", agent="critic", by="code", title="Date and scope", where="critic.nli_critic.NLICritic.review (C5)",
                 does="Is a cited passage out of date (draft, not yet effective, expired, replaced)? Does an exception for a group named in the question apply?"),
            dict(key="critic_judge", agent="critic", by="code", title="Verdict", where="critic.nli_critic.NLICritic.review",
                 does="A verdict per claim. Pass sends the draft on to the Resolver; revise sends it back to the writer with the problems."),
            dict(key="resolve", agent="resolver", by="code", title="Apply the trust rules", where="resolver.Resolver.resolve",
                 does="Drops drafts and expired versions, follows replaces / amends / withdraws links, then authority, then effective date, and decides the value. "
                      "Current passages of equal authority that contradict make the answer Unresolved, and a person is asked."),
            dict(key="route", agent="resolver", by="code", title="Compare with the draft", where="answering.workflow.AnswerWorkflow.run",
                 does="Sends the draft on or back. After the Critic: back to the writer with the problems. "
                      "After the Resolver: a draft whose ruling disagrees with the decision goes back with the decision."),
            dict(key="finalize", agent="output", by="code", title="Final checks", where="answering.workflow, answering.guard, answering.calc",
                 does="Fixes the status, value and sources. Every number in the answer must appear in a source; if one does not, the answer is rebuilt from the "
                      "verified claims. If the person gave a number (18 days against a 30-day cap), the comparison is computed in code and added."),
            dict(key="passport", agent="output", by="code", title="Write the passport", where="audit.AuditLog.append",
                 does="Writes the question, sources, claim verdicts and decision, linked to the previous record by SHA-256."),
        ]),
    "ingest": dict(
        title="Adding a document",
        summary="A file is read, split into clauses, and its rules are read out and named the same way as the rules already in the library. "
                "Personal data is masked before anything is stored. Then the search indexes are rebuilt and the engine reloads.",
        agents=[
            dict(key="receive", title="Receive the file", icon="upload", row=True,
                 asks="Is this a new file?", takes="The uploaded file.", gives="The file, if it was not uploaded before."),
            dict(key="read", title="Read the text", icon="file-text",
                 asks="What does the file say?", takes="PDF, DOCX or TXT.", gives="Pages of text, with headings, paragraphs and tables told apart."),
            dict(key="extract", title="Find the rules", icon="list", row=True,
                 asks="Which rules does it state, for whom, and with what value?",
                 takes="The text.", gives="Clauses, each with its rule, group, value and conditions, and the document's type, dates and authority."),
            dict(key="protect", title="Protect", icon="lock", row=True,
                 asks="Is there personal data, or the same content twice?", takes="The clauses.", gives="Masked clauses, linked to any earlier copy."),
            dict(key="save", title="Save and index", icon="layers", row=True,
                 asks="Can questions find it now?", takes="The clauses and rules.", gives="Searchable clauses, rule cards, links to other documents, a reloaded engine."),
        ],
        steps=[
            dict(key="file", agent="receive", by="code", title="Pick up the file", where="ingestion.pipeline.ingest_paths", does="Finds the supported files in the upload."),
            dict(key="intake", agent="receive", by="code", title="Check for exact duplicates", where="ingestion.pipeline.ingest_one", does="Hashes the file; an identical file is skipped."),
            dict(key="parse", agent="read", by="code", title="Read the text", where="ingestion.parse.parse_file",
                 does="Reads PDF, DOCX or TXT into headings, paragraphs and tables. Scanned pages go through OCR and are re-read when lines look wrong."),
            dict(key="chunk", agent="extract", by="code", title="Split into clauses", where="ingestion.chunk.chunk_document",
                 does="One chunk per numbered clause, table row or paragraph, kept whole: no fixed size and no overlap. Summary tables are kept for search but state no rule of their own."),
            dict(key="llm_extract", agent="extract", by="llm", title="Read the rules", where="ingestion.extract_llm.enrich_rules",
                 does="Clauses that state a value but fit no sentence pattern go to a language model in batches. Each fact comes back with a topic, a group, a value and its conditions, "
                      "and is kept only if the value appears in the clause."),
            dict(key="canonical", agent="extract", by="llm", title="Match rule names", where="ingestion.canonical.canonicalize",
                 does="Two documents rarely word a rule the same way. New topic and group names are matched to the ones already in the library, so the versions of a rule meet in the Resolver."),
            dict(key="metadata", agent="extract", by="llm", title="Type, dates and authority", where="ingestion.metadata.extract_metadata, ingestion.classify.refine",
                 does="Reads the document id, issue, effective and expiry dates and approval status. A language model reads what kind of document it is; authority follows from the type."),
            dict(key="mask", agent="protect", by="code", title="Mask personal data", where="ingestion.mask.mask_text", does="Replaces names, emails and phone numbers before anything is stored or indexed."),
            dict(key="dedup", agent="protect", by="code", title="Check for near duplicates", where="ingestion.pipeline.ingest_one", does="The same content in another format is linked to the first copy."),
            dict(key="store", agent="save", by="code", title="Save", where="ingestion.store.Store", does="Writes the document, its clauses, the keyword index and the review queue."),
            dict(key="links", agent="save", by="code", title="Link to other documents", where="ingestion.links.resolve_links", does="Matches 'replaces / amends / withdraws' references to real documents."),
            dict(key="index", agent="save", by="model", title="Build the indexes", where="retrieval.rules_index.build_rule_index", does="Embeds the clauses, builds the rule cards and rewrites the document graph."),
            dict(key="reload", agent="save", by="code", title="Reload the engine", where="api.services.engine.EngineService", does="The answering engine restarts on the new data."),
        ]),
    "delete": dict(
        title="Deleting a document",
        summary="One click removes a document and everything made from it. Answers already given keep their signed passport, which records what was true then.",
        steps=[
            dict(key="request", by="code", title="Delete requested", where="api.services.documents.DocumentService.delete", does="An admin deletes a document. Its format copies go with it."),
            dict(key="remove_vectors", by="code", title="Remove from the meaning search", where="ingestion.delete.delete_document", does="Deletes the clause vectors from Qdrant."),
            dict(key="remove_records", by="code", title="Remove clauses, links and records", where="ingestion.delete.delete_document",
                 does="Deletes the clauses and their keyword index, links to and from it, review items, masked personal data, the ingest log and the file hashes."),
            dict(key="remove_files", by="code", title="Remove the stored files", where="ingestion.delete.delete_document", does="Deletes the stored original and the copy kept for a retry."),
            dict(key="rebuild", by="model", title="Rebuild the rule index and graph", where="retrieval.rules_index.build_rule_index", does="Rule cards are rebuilt, so no rule that only this document stated stays behind."),
            dict(key="reload", by="code", title="Reload the engine", where="api.services.engine.EngineService.delete_document", does="The answering engine restarts without the document."),
        ]),
    "escalation": dict(
        title="Escalating to a person",
        summary="When the trust rules cannot decide, or a user doubts an answer, a knowledge admin decides.",
        steps=[
            dict(key="created", by="code", title="Escalation raised", where="api.services.questions.EscalationService.create", does="Created automatically for unresolved answers, or by an end user."),
            dict(key="queued", by="code", title="Waiting for a knowledge admin", where="api.services.questions.EscalationService", does="Open escalations appear in the admin queue."),
            dict(key="take", by="code", title="Taken for review", where="api.services.questions.EscalationService.update", does="An admin takes it."),
            dict(key="resolve", by="code", title="Resolved", where="api.services.questions.EscalationService.update", does="The admin records the value that applies, or a note."),
        ]),
    "config": dict(
        title="Changing the trust rules",
        summary="Authority order, tie-break policy and thresholds are versioned, and every change is written to the audit chain.",
        steps=[
            dict(key="request", by="code", title="Change requested", where="api.routers.work.update_trust", does="An admin submits new values with a reason."),
            dict(key="validate", by="code", title="Check the new values", where="api.schemas.models.TrustConfigBody", does="Types, ranges and the document types are checked."),
            dict(key="diff", by="code", title="Compare with the current version", where="api.services.trust.describe_changes", does="Lists exactly what changed."),
            dict(key="audit", by="code", title="Write to the audit chain", where="audit.AuditLog.append", does="The new version is appended to a hash-chained file."),
            dict(key="apply", by="code", title="Reload the Resolver and Critic", where="api.services.engine.EngineService.apply_trust", does="Takes effect on the next question."),
        ]),
}

BY = {
    "code": "Plain Python. Same input, same result.",
    "llm": "A language model call (Gemini by default). Its output is checked before it is used.",
    "model": "A small model that runs on this machine: cross-encoder, NLI, embeddings or OCR.",
    "search": "A search index: BM25 for keywords, Qdrant for meaning.",
}

COMPONENTS = [
    dict(name="Ingestion", where="truthguard/ingestion", does="Files to clauses, rules, links and indexes. Also deletes a document and what was made from it."),
    dict(name="Understanding", where="truthguard/answering/understand.py", does="Splits a question into what is asked and what the person says about themselves."),
    dict(name="Retrieval", where="truthguard/retrieval", does="Question to matching rules: keyword and meaning search, rerank, relevance gate."),
    dict(name="Applicability", where="truthguard/answering/applicability.py", does="Which version of a rule is written for this person; numbers and dates compared in code."),
    dict(name="Synthesizer", where="truthguard/synthesizer", does="Writes the draft answer and its claims from the passages."),
    dict(name="Critic", where="truthguard/critic", does="Checks every claim against its source with NLI, and sends the draft back when it fails."),
    dict(name="NLI", where="truthguard/nli", does="Local cross-encoder: does a passage entail, contradict or say nothing about a statement?"),
    dict(name="Resolver", where="truthguard/resolver", does="The trust rules. Decides which source wins. Deterministic."),
    dict(name="Guard and calculation", where="truthguard/answering/guard.py, calc.py", does="Every number in the answer must be in a source; the person's own numbers are compared in code."),
    dict(name="Audit", where="truthguard/audit", does="Hash-chained evidence passports."),
]
