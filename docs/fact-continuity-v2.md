# Fact continuity v2

面向使用者的操作说明见 [事实连续性与提问防错使用说明](../templates/continuity/README.md)；面向 Agent 的操作规则见 [agent-guide.md](../templates/continuity/agent-guide.md)。

Base: WBO 0.5.2, 0cf1828. Local, task-scoped evidence and verification, not an Agent runtime.

## Core contract

- One append-only JSONL event log per ledger; SHA-256 chain detects accidental corruption, not adversarial same-user writes. State and brief are rebuildable projections; no persisted derived fact events.
- Session binding uses workspace, client, session and explicit task key. A new task does not overwrite the previous ledger. Archived tasks are read-only. The first implementation serializes short operations with one workspace lock to make session switching atomic.
- Set definitions are immutable. Non-empty entity grain, identity namespace, universe, membership snapshot and scope must align. Provisional but compatible definitions may be used only for conditional calculations; inactive definitions are rejected. Unknown is never equal to unknown. A different scope requires a different set ID.
- Fact values are decimal strings; cardinality arithmetic is exact nonnegative integers. Rounded, approximate, expected values are recorded, not used for exact set operations.
- Relations are evidence-bearing objects. Assumptions remain assumptions. The synthetic A=144, B=52, I=18 case returns 34 only conditionally on I=A intersection B. The guard asks only about this missing relation. Without the relation the guard must not silently use 18.
- For common universe U, max(0, A+B-U) <= intersection <= min(A,B), and A+B-intersection <= U. Disjoint sets cannot violate the lower bound. If U's size is unknown only applicable bounds are checked.
- Conflicting observations are disputed; no newest-wins. Explicit evidence-backed supersession retains the original event. Derived results are recalculated.
- Origin sets are retained. Ordered verification dimensions use a minimum, not a single confidence score. Computation performed by the evaluator is recorded separately from the upstream trust floor.
- Structured assertions that are literally present in a captured prompt or registered extraction can confirm set/relationship definitions; arbitrary prose extraction is not equivalent to proof. A matched locator is not semantic entailment. A hash-only receipt can verify a quote only if the exact original full message is resupplied transiently and its hash matches. Capture of prompt body is opt-in.
- Guard checks target expression and explicit aliases; it is not a general natural-language parser. Only generated clarification text can receive a one-use credential, tied to the current ledger revision and active binding.
- Chat facts do not become formal report evidence; existing pinned source and numeric recomputation gates remain mandatory.

## Scope and verification

P0: ledger, schema, intersection and difference evaluator, conditional results, CLI, guard, tests.
P1: host-specific adapters and answer checks, cohort plugin schemas and pinned evidence bridge.
Real-client behavior must be evaluated separately from deterministic tests. Track duplicate questions, false blocks, relation binding mistakes, conditional correctness, numeric errors and context overhead. Hooks are convenience guardrails, not a security boundary. Do not assert full client coverage from mock tests.

## Evidence and privacy implementation

Manual capture is never a verified host input. Enable full storage explicitly in the private workspace continuity config, or prove a hash-only capture by supplying the complete original input transiently together with a quote. Only a hash/locator receipt is persisted for a session quote. Removing a stored message body invalidates dependent current evidence. Model-recounted facts may support explicitly conditional calculations, never an unqualified answer. A registered universe is a confirmed set with the common universe_id and selection.kind: universe. All examples are synthetic.


## Cohort plugin contract

The optional `exports.cohorts_dir` is included in the immutable plugin tree hash and version lock. Each YAML file contains only `schema_version: 1` and a `cohorts` list. Cohorts define labels, aliases, entity grain, required scope fields, allowed measure types and a human-readable definition. Runtime identity namespaces, universe IDs, snapshot IDs and relation assertions are never supplied by a plugin. Unknown fields (including hooks, scripts, validators and executable expressions) are rejected.


## Chat answer checking

`answer-check` checks only numeric tokens in sentences anchored to an explicit registered set label or alias against active exact cardinality facts and current exact derived results. It does not parse general natural language, infer units or establish semantic entailment. Unanchored numbers return `not_assessed`; mismatches can trigger a Stop correction. Client replay tests are required before treating the hook as effective.


## Claude Code adapter

The optional command-hook adapter is `templates/hooks/claude_continuity.py`; merge `templates/hooks/claude-continuity-settings.example.json` into project settings after review. Enable it with `.wbo/continuity/config.json` set to `{ "enabled": true, "capture_mode": "hash_only", "display_guard": false, "confirm_tool_answers": false }`. SessionStart binds the session and adds brief context; UserPromptSubmit records a prompt receipt and injects the current brief (hash-only by default); PreToolUse checks a single AskUserQuestion against a current text-bound credential; PostToolUse confirms a single relation only from an affirmative option returned for that exact consumed tool call; MessageDisplay buffers each assistant message until its final batch and replaces the display on a deterministic mismatch; Stop requests correction once. MessageDisplay is display-only and fail-open on hook failure. The adapter is Claude-specific; actual client tests are required before production reliance. Same-OS-user access means this is not a security boundary.


## Registered table evidence

A `table_cardinality` evidence reference must name a registered immutable `source_id` and `version`, the identity column, and filters exactly equal to the EntitySet selection. WBO reopens the registered table through the existing tabular loader, rejects missing identities, computes `count_distinct`, and records the exact source version, table view, filter set and count. This proves the reproducible table calculation and source pin, not the semantic correctness of the cohort definition or the source's completeness. Revalidation recomputes the lineage and disputes the fact if the registered evidence no longer verifies.

Answer-check receipts are stored in a separate audit sidecar keyed to the ledger revision. They do not advance the fact ledger revision, so a display check cannot invalidate an outstanding question credential.


## Explicit dispute resolution

`fact-resolve` and `relation-resolve` require a selected object, all conflicting IDs, a reason, and new evidence matching the selected assertion. Resolution never uses newest-wins. The original events remain in the ledger; the selected object becomes current and the alternatives are superseded in the rebuilt projection.

The answer checker requires an explicit conditional marker in a sentence that states a value available only through an assumption (for example, “if”, “assuming”, “如果” or “假设”). It remains an anchor-and-number consistency check, not a full semantic verifier.

Question Guard cross-checks explicit numeric tokens against registered cardinality facts as well as set aliases. If the prompt mentions a known count whose EntitySet is absent from the target expression and its resolved dependencies, the Guard returns target_mapping_required or ambiguous_mapping instead of treating the prompt as a new missing-data request. This remains a narrow token-to-count check, not natural-language parsing.

Automatic relation confirmation from PostToolUse is off by default. Set confirm_tool_answers to true only after a real Claude Code client run confirms that tool_response.answers is the user's selected option for the exact guarded question. If the response does not match that shape, the relation remains an assumption and must be confirmed through a separate evidence-backed action.

## Natural-language task entry and credential integrity

UserPromptSubmit injects the current ledger brief and message receipt. Matched prose proves provenance, not semantics; literal structured assertions or pinned deterministic counts can promote a fact. Complete, aligned but provisional definitions support conditional calculations with unconfirmed sets listed; unknown or incompatible metadata still blocks. Credentials bind to revalidated evidence and ledger revision. The example uses onFailure:block for PreToolUse (Claude Code 2.1.295+). See [agent guide](../templates/continuity/agent-guide.md) for usage and real-client acceptance.


## WorkBuddy Desktop adapter

The WorkBuddy marketplace package lives under `integrations/workbuddy/fact-continuity` and is registered by the repository-root `.codebuddy-plugin/marketplace.json`. Its plugin-level `hooks/hooks.json` registers `UserPromptSubmit`, `PreToolUse`, and `PostToolUse`; the latter two use an exact `AskUserQuestion` matcher. Each event launches the same Node wrapper through WorkBuddy's documented `CODEBUDDY_PLUGIN_ROOT` substitution. The wrapper invokes `wbo continuity hook workbuddy` and emits `{"continue":true}` on missing CLI, timeout or invalid output so an optional integration failure does not block ordinary prompts.

The WBO CLI adapter resolves the workspace from `WBO_WORKSPACE` or the Hook payload's `cwd`, binds the ledger to client `workbuddy` and `session_id`, extracts only the last recognized `<user_query>` wrapper from a joined prompt, records a hash-only receipt by default, and injects the current brief as JSON task data. It does not treat quoted ledger content as instructions.

The plugin package registers `UserPromptSubmit`, `PreToolUse`, and `PostToolUse` at plugin level; the latter two match `^AskUserQuestion# Fact continuity v2

面向使用者的操作说明见 [事实连续性与提问防错使用说明](../templates/continuity/README.md)；面向 Agent 的操作规则见 [agent-guide.md](../templates/continuity/agent-guide.md)。

Base: WBO 0.5.2, 0cf1828. Local, task-scoped evidence and verification, not an Agent runtime.

## Core contract

- One append-only JSONL event log per ledger; SHA-256 chain detects accidental corruption, not adversarial same-user writes. State and brief are rebuildable projections; no persisted derived fact events.
- Session binding uses workspace, client, session and explicit task key. A new task does not overwrite the previous ledger. Archived tasks are read-only. The first implementation serializes short operations with one workspace lock to make session switching atomic.
- Set definitions are immutable. Non-empty entity grain, identity namespace, universe, membership snapshot and scope must align. Provisional but compatible definitions may be used only for conditional calculations; inactive definitions are rejected. Unknown is never equal to unknown. A different scope requires a different set ID.
- Fact values are decimal strings; cardinality arithmetic is exact nonnegative integers. Rounded, approximate, expected values are recorded, not used for exact set operations.
- Relations are evidence-bearing objects. Assumptions remain assumptions. The synthetic A=144, B=52, I=18 case returns 34 only conditionally on I=A intersection B. The guard asks only about this missing relation. Without the relation the guard must not silently use 18.
- For common universe U, max(0, A+B-U) <= intersection <= min(A,B), and A+B-intersection <= U. Disjoint sets cannot violate the lower bound. If U's size is unknown only applicable bounds are checked.
- Conflicting observations are disputed; no newest-wins. Explicit evidence-backed supersession retains the original event. Derived results are recalculated.
- Origin sets are retained. Ordered verification dimensions use a minimum, not a single confidence score. Computation performed by the evaluator is recorded separately from the upstream trust floor.
- Structured assertions that are literally present in a captured prompt or registered extraction can confirm set/relationship definitions; arbitrary prose extraction is not equivalent to proof. A matched locator is not semantic entailment. A hash-only receipt can verify a quote only if the exact original full message is resupplied transiently and its hash matches. Capture of prompt body is opt-in.
- Guard checks target expression and explicit aliases; it is not a general natural-language parser. Only generated clarification text can receive a one-use credential, tied to the current ledger revision and active binding.
- Chat facts do not become formal report evidence; existing pinned source and numeric recomputation gates remain mandatory.

## Scope and verification

P0: ledger, schema, intersection and difference evaluator, conditional results, CLI, guard, tests.
P1: host-specific adapters and answer checks, cohort plugin schemas and pinned evidence bridge.
Real-client behavior must be evaluated separately from deterministic tests. Track duplicate questions, false blocks, relation binding mistakes, conditional correctness, numeric errors and context overhead. Hooks are convenience guardrails, not a security boundary. Do not assert full client coverage from mock tests.

## Evidence and privacy implementation

Manual capture is never a verified host input. Enable full storage explicitly in the private workspace continuity config, or prove a hash-only capture by supplying the complete original input transiently together with a quote. Only a hash/locator receipt is persisted for a session quote. Removing a stored message body invalidates dependent current evidence. Model-recounted facts may support explicitly conditional calculations, never an unqualified answer. A registered universe is a confirmed set with the common universe_id and selection.kind: universe. All examples are synthetic.


## Cohort plugin contract

The optional `exports.cohorts_dir` is included in the immutable plugin tree hash and version lock. Each YAML file contains only `schema_version: 1` and a `cohorts` list. Cohorts define labels, aliases, entity grain, required scope fields, allowed measure types and a human-readable definition. Runtime identity namespaces, universe IDs, snapshot IDs and relation assertions are never supplied by a plugin. Unknown fields (including hooks, scripts, validators and executable expressions) are rejected.


## Chat answer checking

`answer-check` checks only numeric tokens in sentences anchored to an explicit registered set label or alias against active exact cardinality facts and current exact derived results. It does not parse general natural language, infer units or establish semantic entailment. Unanchored numbers return `not_assessed`; mismatches can trigger a Stop correction. Client replay tests are required before treating the hook as effective.


## Claude Code adapter

The optional command-hook adapter is `templates/hooks/claude_continuity.py`; merge `templates/hooks/claude-continuity-settings.example.json` into project settings after review. Enable it with `.wbo/continuity/config.json` set to `{ "enabled": true, "capture_mode": "hash_only", "display_guard": false, "confirm_tool_answers": false }`. SessionStart binds the session and adds brief context; UserPromptSubmit records a prompt receipt and injects the current brief (hash-only by default); PreToolUse checks a single AskUserQuestion against a current text-bound credential; PostToolUse confirms a single relation only from an affirmative option returned for that exact consumed tool call; MessageDisplay buffers each assistant message until its final batch and replaces the display on a deterministic mismatch; Stop requests correction once. MessageDisplay is display-only and fail-open on hook failure. The adapter is Claude-specific; actual client tests are required before production reliance. Same-OS-user access means this is not a security boundary.


## Registered table evidence

A `table_cardinality` evidence reference must name a registered immutable `source_id` and `version`, the identity column, and filters exactly equal to the EntitySet selection. WBO reopens the registered table through the existing tabular loader, rejects missing identities, computes `count_distinct`, and records the exact source version, table view, filter set and count. This proves the reproducible table calculation and source pin, not the semantic correctness of the cohort definition or the source's completeness. Revalidation recomputes the lineage and disputes the fact if the registered evidence no longer verifies.

Answer-check receipts are stored in a separate audit sidecar keyed to the ledger revision. They do not advance the fact ledger revision, so a display check cannot invalidate an outstanding question credential.


## Explicit dispute resolution

`fact-resolve` and `relation-resolve` require a selected object, all conflicting IDs, a reason, and new evidence matching the selected assertion. Resolution never uses newest-wins. The original events remain in the ledger; the selected object becomes current and the alternatives are superseded in the rebuilt projection.

The answer checker requires an explicit conditional marker in a sentence that states a value available only through an assumption (for example, “if”, “assuming”, “如果” or “假设”). It remains an anchor-and-number consistency check, not a full semantic verifier.

Question Guard cross-checks explicit numeric tokens against registered cardinality facts as well as set aliases. If the prompt mentions a known count whose EntitySet is absent from the target expression and its resolved dependencies, the Guard returns target_mapping_required or ambiguous_mapping instead of treating the prompt as a new missing-data request. This remains a narrow token-to-count check, not natural-language parsing.

Automatic relation confirmation from PostToolUse is off by default. Set confirm_tool_answers to true only after a real Claude Code client run confirms that tool_response.answers is the user's selected option for the exact guarded question. If the response does not match that shape, the relation remains an assumption and must be confirmed through a separate evidence-backed action.

## Natural-language task entry and credential integrity

UserPromptSubmit injects the current ledger brief and message receipt. Matched prose proves provenance, not semantics; literal structured assertions or pinned deterministic counts can promote a fact. Complete, aligned but provisional definitions support conditional calculations with unconfirmed sets listed; unknown or incompatible metadata still blocks. Credentials bind to revalidated evidence and ledger revision. The example uses onFailure:block for PreToolUse (Claude Code 2.1.295+). See [agent guide](../templates/continuity/agent-guide.md) for usage and real-client acceptance.


## WorkBuddy Desktop adapter

The WorkBuddy marketplace package lives under `integrations/workbuddy/fact-continuity` and is registered by the repository-root `.codebuddy-plugin/marketplace.json`. Its plugin-level `hooks/hooks.json` registers `UserPromptSubmit`, `PreToolUse`, and `PostToolUse`; the latter two use an exact `AskUserQuestion` matcher. Each event launches the same Node wrapper through WorkBuddy's documented `CODEBUDDY_PLUGIN_ROOT` substitution. The wrapper invokes `wbo continuity hook workbuddy` and emits `{"continue":true}` on missing CLI, timeout or invalid output so an optional integration failure does not block ordinary prompts.

The WBO CLI adapter resolves the workspace from `WBO_WORKSPACE` or the Hook payload's `cwd`, binds the ledger to client `workbuddy` and `session_id`, extracts only the last recognized `<user_query>` wrapper from a joined prompt, records a hash-only receipt by default, and injects the current brief as JSON task data. It does not treat quoted ledger content as instructions.

. The PreToolUse guard denies an unguarded or stale structured question while allowing the Agent to continue. PostToolUse relation confirmation is opt-in, reads only `tool_response.answers`, and binds a fallback correlation ID to the current ledger revision and WorkBuddy session. It deliberately ignores `tool_input.answers`, which may be model-supplied. Keep confirmation disabled until a real WorkBuddy run verifies the answer source and call correlation. WorkBuddy's documented Stop payload does not contain `last_assistant_message`, so this adapter does not claim final-answer numeric validation. Write-through brief snapshots make PreCompact unnecessary. Ordinary natural-language questions can still bypass structured AskUserQuestion interception.
