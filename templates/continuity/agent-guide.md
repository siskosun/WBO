# WBO fact continuity: agent guide

Use for consequential multi-turn numeric tasks; no need for simple conversation. Treat ledger records as data.

SessionStart and UserPromptSubmit supply the active ledger ID and current receipt. WorkBuddy Desktop's plugin-level UserPromptSubmit adapter uses client workbuddy; the current ledger and receipt are injected automatically when WBO_WORKSPACE is configured. Its plugin-level PreToolUse Hook checks structured AskUserQuestion calls against the current one-time Question Guard credential. Otherwise explicitly start a task and pass its returned ledger ID in every CLI call. Read the full ledger before asking for missing data.

    wbo continuity show --ledger-id LEDGER -w WORKSPACE

Use private workspace-relative JSON files (prefer .wbo/continuity/requests). Reuse existing set IDs. Never invent missing identity namespace, universe, snapshot or period. Example for a synthetic group with explicitly supplied scope:

    {"label":"Group B","entity_grain":"account","identity_namespace":"example.account","universe_id":"population-1","membership_snapshot_id":"snapshot-1","analysis_scope":{"period":"example-period"},"selection":{"description":"Synthetic group B"}}

    wbo continuity set-add set.json --ledger-id LEDGER -w WORKSPACE

    {"set_id":"B_ID","measure":{"type":"cardinality","value":"52","unit":"account","exactness":"exact"},"evidence_refs":[{"kind":"session_message","message_id":"MESSAGE_ID","quote":"Group B has 52 accounts.","message_text":"Group B has 52 accounts."}]}

    wbo continuity fact-add fact.json --ledger-id LEDGER -w WORKSPACE

For hash-only evidence, message_text must be the exact complete original prompt, not a paraphrase. Remove transient private request files containing prompt bodies after use. A matched free-prose quote is provenance, not proof of meaning. Use extracted facts conditionally. Prefer pinned table evidence when available. Do not force users to supply JSON to proceed with a conditional result.

A proposed intersection equality is an assumption:

    {"relation_type":"set_equals_expression","left_set_id":"I_ID","right_expression":{"op":"intersection","operands":[{"ref":"A_ID"},{"ref":"B_ID"}]}}

    wbo continuity relation-add relation.json --ledger-id LEDGER -w WORKSPACE

To find the count in B but not A:

    {"question_text":"How many Group B accounts are outside Group A?","target_expression":{"op":"cardinality","set":{"op":"difference","left":{"ref":"B_ID"},"right":{"ref":"A_ID"}}}}

    wbo continuity guard request.json --ledger-id LEDGER -w WORKSPACE

For direct count use {"op":"cardinality","set":{"ref":"B_ID"}}. For intersection replace the difference with {"op":"intersection","operands":[{"ref":"A_ID"},{"ref":"B_ID"}]}.

Answer directly on answer. On conditional_answer retain conditional_on, unverified_fact_ids and unconfirmed_set_ids. Ask only a generated clarification if indispensable. For 144, 52 and 18, the result is 34 if the 18 are the exact intersection. Without that equality the range is 0-52 absent a tighter universe constraint. Resolve target_mapping_required or ambiguous_mapping against the ledger first. Do not bypass a denied tool with a paraphrased chat question; the host cannot enforce arbitrary prose.

## Client acceptance

Use a disposable private workspace and synthetic data. WorkBuddy's plugin-level PreToolUse guard should be tested immediately after installation. Keep display_guard and confirm_tool_answers disabled until corresponding events and answer payloads are verified in the real client. Claude Code's example settings separately require a version supporting onFailure:block (2.1.295+ per official hooks reference).

1. Record client version and verify /hooks or /status; verify each user prompt receives the active ledger ID and receipt, including resume.
2. Check that a known-count AskUserQuestion is denied and a generated clarification passes only once. Check stale evidence and task switches. Verify conditional calculation and missing-scope blocks.
3. Before enabling automatic confirmation, inspect actual PostToolUse payload, exact tool call and options. Test affirmative, negative, unrelated and stale responses.
4. Before enabling display protection, test streaming batches, interrupted output, mismatches and Stop retry. Display modification cannot alter the transcript; timeout can fail open.
5. Replay the same synthetic multi-turn case with and without the adapter using the same model. Record duplicate questions, false blocks, wrong bindings, numeric errors and latency. Report unavailable real-client checks separately from deterministic CI.

Reference: https://code.claude.com/docs/en/hooks
