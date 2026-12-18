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

Manual capture is never a verified host input. Enable full storage explicitly in the private workspace continuity config, or prove a hash-only capture by supplying the complete original input transiently together with a quote. Only a hash/locator receipt is persisted for a session quote. Removing a stored message body invalidates dependent current evidence. Model-recounted facts may support explicitly conditional calculations, never an unqualified answer. A universe is identified by the common universe_id and selection.kind set to universe. The legacy evaluator can use a provisional universe in a calculation or clarification. Strict checks below require both a confirmed definition and a reported exact count. All examples are synthetic.


## Cohort plugin contract

The optional `exports.cohorts_dir` is included in the immutable plugin tree hash and version lock. Each YAML file contains only `schema_version: 1` and a `cohorts` list. Cohorts define labels, aliases, entity grain, required scope fields, allowed measure types and a human-readable definition. Runtime identity namespaces, universe IDs, snapshot IDs and relation assertions are never supplied by a plugin. Unknown fields (including hooks, scripts, validators and executable expressions) are rejected.


## Chat answer checking

`answer-check` checks only numeric tokens in sentences anchored to an explicit registered set label or alias against active exact cardinality facts and current exact derived results. It does not parse general natural language, infer units or establish semantic entailment. Unanchored numbers return `not_assessed`; mismatches are advisory only. Client replay tests are required before treating the hook as effective.


## Claude Code adapter

The optional command-hook adapter is `templates/hooks/claude_continuity.py`; merge `templates/hooks/claude-continuity-settings.example.json` into project settings after review. Enable it with `.wbo/continuity/config.json` set to `{ "enabled": true, "capture_mode": "hash_only", "display_guard": false, "confirm_tool_answers": false }`. SessionStart binds the session and adds brief context; UserPromptSubmit records a prompt receipt and injects the current brief (hash-only by default); PreToolUse checks a single AskUserQuestion against a current text-bound credential; PostToolUse confirms a single relation only from an affirmative option returned for that exact consumed tool call. The template omits MessageDisplay. Older installations that still invoke this event return immediately. Opting into display_guard records a non-blocking Stop audit where the host supplies a final answer. Verify host events in the client before relying on the adapter.


## Registered table evidence

A `table_cardinality` evidence reference must name a registered immutable `source_id` and `version`, the identity column, and filters exactly equal to the EntitySet selection. WBO reopens the registered table through the existing tabular loader, rejects missing identities, computes `count_distinct`, and records the exact source version, table view, filter set and count. This proves the reproducible table calculation and source pin, not the semantic correctness of the cohort definition or the source's completeness. Revalidation recomputes the lineage and disputes the fact if the registered evidence no longer verifies.

Answer-check receipts are stored in a separate audit sidecar keyed to the ledger revision. They do not advance the fact ledger revision, so a display check cannot invalidate an outstanding question credential.


## Explicit dispute resolution

`fact-resolve` and `relation-resolve` require a selected object, all conflicting IDs, a reason, and new evidence matching the selected assertion. Resolution never uses newest-wins. The original events remain in the ledger; the selected object becomes current and the alternatives are superseded in the rebuilt projection.

The answer checker requires an explicit conditional marker in a sentence that states a value available only through an assumption (for example, “if”, “assuming”, “如果” or “假设”). It remains an anchor-and-number consistency check, not a full semantic verifier.

Question Guard checks explicit labels and aliases. ASCII names match at word boundaries. An unbound reference such as ‘the 18-person group’ requires a name. Bare numbers, prices, dates and thresholds never select sets by matching a stored count. The host checks structured group questions against one-use credentials. Use ordinary prose for the answer and preserve qualifications.

Automatic relation confirmation from PostToolUse is off by default. Set confirm_tool_answers to true only after a real Claude Code client run confirms that tool_response.answers is the user's selected option for the exact guarded question. If the response does not match that shape, the relation remains an assumption and must be confirmed through a separate evidence-backed action.

## Natural-language task entry and credential integrity

UserPromptSubmit injects the current ledger brief and message receipt. Matched prose proves provenance, not semantics; literal structured assertions or pinned deterministic counts can promote a fact. Complete, aligned but provisional definitions support conditional calculations with unconfirmed sets listed; unknown or incompatible metadata still blocks. Credentials bind to revalidated evidence and ledger revision. The example uses onFailure:block for PreToolUse (Claude Code 2.1.295+). See [agent guide](../templates/continuity/agent-guide.md) for usage and real-client acceptance.


## WorkBuddy Desktop adapter

The WorkBuddy marketplace package lives under `integrations/workbuddy/fact-continuity` and is registered by the repository-root `.codebuddy-plugin/marketplace.json`. Its plugin-level `hooks/hooks.json` registers `UserPromptSubmit`, `PreToolUse`, and `PostToolUse`; the latter two use an exact `AskUserQuestion` matcher. Each event launches the same Node wrapper through WorkBuddy's documented `CODEBUDDY_PLUGIN_ROOT` substitution. The wrapper invokes `wbo continuity hook workbuddy` and emits `{"continue":true}` on missing CLI, timeout or invalid output so an optional integration failure does not block ordinary prompts.

The WBO CLI adapter resolves the workspace from `WBO_WORKSPACE` or the Hook payload's `cwd`, binds the ledger to client `workbuddy` and `session_id`, extracts only the last recognized `<user_query>` wrapper from a joined prompt, records a hash-only receipt by default, and injects the current brief as JSON task data. It does not treat quoted ledger content as instructions.

The plugin package registers `UserPromptSubmit`, `PreToolUse`, and `PostToolUse` at plugin level; the latter two match exactly the `AskUserQuestion` tool name. The PreToolUse guard denies an unguarded or stale structured question while allowing the Agent to continue. PostToolUse relation confirmation is opt-in, reads only `tool_response.answers`, and binds a fallback correlation ID to the current ledger revision and WorkBuddy session. It deliberately ignores `tool_input.answers`, which may be model-supplied. Keep confirmation disabled until a real WorkBuddy run verifies the answer source and call correlation. WorkBuddy's documented Stop payload does not contain `last_assistant_message`, so this adapter does not claim final-answer numeric validation. Write-through brief snapshots make PreCompact unnecessary. Ordinary natural-language questions and `AskUserForStructuredInput` can still bypass structured AskUserQuestion interception.

## Optional host-bound checks

These commands are for one precise account count or a single inclusive threshold on a difference or intersection of two **distinct** base sets. A reference alone, self-operation, nested expression or other unit is outside this contract. Both checks are optional.

### Request and revision

The host must have recorded the latest user question as a `host_prompt`. Use its `message_id` as `source_message_id`. Copy the original text byte for byte, including whitespace. Manual CLI capture is insufficient. In hash-only mode the ledger checks SHA-256 over the supplied UTF-8 text. Full mode also checks the stored bytes. This binds to the recorded message and protects against a caller silently rewriting both fields. The local ledger trusts the host adapter and does not authenticate the operating-system user or detect an invented host event created by a trusted local writer.

Example `guard.json` for a difference, with placeholders for real IDs

```json
{
  "source_message_id": "HOST_MESSAGE_ID",
  "question_text": "How many accounts are in Group B but not in Group A?",
  "target_expression": {
    "op": "cardinality",
    "set": {"op":"difference","left":{"ref":"B_ID"},"right":{"ref":"A_ID"}}
  }
}
```

Run `wbo continuity guard guard.json --ledger-id LEDGER -w WORKSPACE`. Include the optional source field for strict slot matching. A full parse binds the two primary labels and optional universe, so a number inside a name or a threshold equal to another set's size cannot add a dependency. A single-letter name like C cannot match the middle of “accounts”. A missing or ambiguous slot, wrong prompt or different target produces a mapping refusal. Omitting the field preserves the default name-based check. Neither new command upgrades an old guard's mapping refusal into a verified result.

The two checks require private workspace-relative JSON input files and an explicit ledger ID. Copy the three guard request fields above into each check. Add `guard_id` and `expected_ledger_revision` from **that guard's response**, then exactly one further field.

| Command | Additional field | Eligible guard |
| --- | --- | --- |
| `wbo continuity target-check final.json --ledger-id LEDGER -w WORKSPACE` | `"text":"34 accounts are in Group B but not in Group A."` | `answer` for strict comparison, `conditional_answer` for a numeric hint only |
| `wbo continuity threshold-check threshold.json --ledger-id LEDGER -w WORKSPACE` | `"at_least":"30"` for an original question such as “Are there at least 30 accounts in Group B but not in Group A?” | `answer`, or `clarify` only for `missing_relation` or a confirmed intersection with `missing_intersection_cardinality` |

Use a fresh guard for **each** new question. The Python entry point is `LedgerStore(workspace, read_only=True).check_target(ledger_id, request, threshold=False)`. Set `threshold=True` for a threshold request. It returns the CLI's inner result. Under the existing workspace lock both checks replay the event chain, revalidate evidence and the latest session binding, and compare the guard's issue revision, normalized target hash, raw request hash and evidence snapshot. They write no events, checks, index, message, state or brief, and neither issue nor consume a question credential. The preceding guard still records its own event.

A completed evaluation exits 0, including semantic refusals. Inspect `result.decision` or the identical `status`, never just `ok`. The outer shape is `{schema_version:1,ok:true,status,errors:[],ledger_revision,result}`. The inner shape always includes `decision,code,ledger_id,ledger_revision,guard_id`. The revision is the actual revision read, including on stale requests. Unknown ledger, broken chain, bad JSON, missing or extra fields, invalid expression structure or malformed `at_least` is a CLI input/storage error (exit 2). Unknown, consumed, stale or reconfirmed guards, archived or inactive ledgers, host mismatches, missing content, changed evidence and unsupported inputs yield `not_assessed` with a reason code. No retry may discard a condition or remove a guard refusal.

### Exact language boundary

One single-line sentence of at most 1,024 characters, optional terminal question mark for a question or period for a conclusion, case-insensitive. Use literal primary labels of up to 160 word characters, spaces, parentheses or hyphens. Use the spaces shown in English. Chinese permits spacing around label and number slots. Full slots disambiguate short substrings. Duplicate names, disputed names, another label or alias spanning a slot boundary, or multiple separators prevent verification. The prefix `在「U」中，` may name a unique confirmed universe of the operands. Time and snapshot come from aligned ledger definitions. Extra scope or time modifiers outside the slots are unsupported.

| Form | Chinese | English |
| --- | --- | --- |
| Difference D, left minus right | 属于X但不属于Y的 / 在X而不在Y的 | in X but not in Y |
| Intersection I, either order | 同时属于X和Y的 / X与Y的交集 | in both X and Y |
| Count question, P = D or I | P有多少个账号？ | How many accounts are P? |
| Threshold question | P是否至少有K个账号？ | Are there at least K accounts P? |
| Count conclusion | P有N个账号。 | N accounts are P. |

Chinese count questions and conclusions also allow 共 or 为 in place of 有. Account units are 账号, 个账号, account and accounts. English count questions use the plural. The ledger requires both `entity_grain` and cardinality `measure.unit` to be `account`. 人, 用户, user(s), people, person(s) and order units conflict with accounts. Other unknown units are unsupported. K and N match `0|[1-9][0-9]{0,17}` in full. No sign, leading zero, decimal, grouping, percent, exponent, 万, approximation, negation, inequalities, “以上”, frequency, days, mixed conditions or compound requests. A threshold is always an explicit integer in the original question. Do not infer it from a rate or invent a comparison.

| Target decision | Meaning |
| --- | --- |
| `verified` | One whole sentence matches the bound count, ordered target and unit. Code `target_verified`. |
| `mismatch` | A parsed conflict. Codes `question_target_mismatch`, `answer_target_mismatch`, `answer_unit_mismatch`, `answer_value_mismatch`. |
| `numeric_only` | Conditional or unsupported answer with an old-style numeric signal. Even `legacy_decision=mismatch` is only a hint. |
| `not_assessed` | No usable signal, unsupported question, ineligible evidence, mapping or freshness failure. |

A recognized contradictory value or unit for the same target in another sentence vetoes the answer. Extra sentences, including a different true result, cannot verify. Free prose, dates, qualifications and approximate claims are never certified. For a conditional guard preserve every unresolved assumption and limitation, even if the legacy check passes.

### Threshold evidence and client limits

The strict path checks the complete dependency set and recomputes bounds independently. It requires confirmed aligned account definitions, one active exact reported account count per required set, and no disputed semantic status. A registered universe must itself qualify and have a count. Without a registered universe the lower intersection bound is zero. Otherwise it is max(0, a+b−u). The upper bound is min(a,b). For X minus Y the bounds are a−upper and a−lower. A certified disjointness or exact intersection collapses the interval. A confirmed intersection definition alone may leave its size unknown. Any unsuperseded provisional, disputed, duplicate, unaligned or tool-only relation on this pair vetoes a direct answer, even when the older evaluator skipped it. The normal structured assertion and pinned count rules still apply. Ordinary prose by itself cannot qualify.

Threshold results include `at_least`, `unit` and a two-element `bounds` array of decimal strings when eligible. A lower bound at least K yields `yes`. An upper bound below K yields `no`. Otherwise `needs_evidence` carries the original guard's hash-checked `clarification_question`. Seek evidence first. If asking is necessary, use exactly that question and its original credential. A threshold result never certifies an exact answer or a displayed sentence. Do not send threshold prose to `answer-check`. The optional Claude Stop audit can flag a valid threshold or endpoint without blocking delivery. WorkBuddy has no automatic final-answer check. Neither client automatically invokes the new commands.

## Current evidence and historical replay

The model-facing brief is a bounded view (1,600 characters plus 480 per eligible set or relation and 320 per eligible fact, capped at 12,000 including headers. A focused --set-id query uses the full cap). It visits recent facts first, includes their set scope and metric IDs, and shows derived counts only with visible eligible dependencies. Confirmed sets, exact reported base observations and confirmed relations require matching evidence. Disputes, assumptions, missing evidence and non-base measures are summarized without their numbers. A newer version in the source registry disqualifies an old pin in the current view. Use the live CLI to recheck evidence after registry changes. Files on disk reflect the last projection.

`continuity show` remains the full current audit projection, including obsolete and disputed entries. Never use a suppressed entry to fill a gap in the current brief. Look up the scope and version before asking the user.

```sh
wbo continuity brief --ledger-id LEDGER --set-id SET -w WORKSPACE
wbo continuity history --ledger-id LEDGER -w WORKSPACE
wbo continuity history --ledger-id LEDGER --at-revision HASH -w WORKSPACE
wbo continuity brief --ledger-id LEDGER --at-revision HASH -w WORKSPACE
wbo continuity calculate request.json --ledger-id LEDGER --at-revision HASH -w WORKSPACE
```

History lists event timestamps, types, affected IDs and revision hashes. Choose the exact event SHA-256 after the requested change. A ledger revision identifies recorded state, not a business date. Use the scope and underlying source to establish the reporting period. With a hash, history returns uncapped, revalidated objects and provenance references active at that point. Previously reported rates carry `reported_only` in this audit. An ineligible object has status and ID only. Brief and calculate accept the same hash. Omit it for current use. A hash from another ledger, a prefix, a corrupt chain or an invalid request fails without switching to current state.

These reads check the full event chain under the ledger lock and replay only the requested prefix. They honor later message removals and recheck pinned evidence against bytes available today. A lost or changed source can therefore prevent reconstruction. No historical query writes a projection, changes the active binding, issues a credential or restores a removed message. The ledger and stored source versions are retained. Archived ledgers support inspection and explicit historical calculations only.

### Metric arithmetic

Supply a workspace-relative JSON request. When present, `expected_ledger_revision` must equal the revision being read and `selection` must match the complete set selection exactly. For a direct lookup both are required. Specify the selection the question requires, including any platform or segment filter. If the requested population is unknown, do not issue a lookup. A blocked request provides no numeric answer.

```json
{"op":"lookup","set_id":"SET","metrics":["actual"],"selection":{"name":"all"},"expected_ledger_revision":"HASH"}
```

For arithmetic, include the same selection and revision whenever the question depends on a particular segment or snapshot.

```json
{"op":"ratio_pct","set_id":"SET","metrics":["actual","goal"]}
```

Each named metric must identify one active, exact reported observation under the same confirmed set, with the same unit and measure type (sum, mean, median or cardinality). Use distinct metric IDs. A missing, disputed, stale, rounded or ambiguous input blocks the operation. A block is a structured business result without a number. New observations automatically replace inputs only after explicit supersession or dispute resolution. There is no persistent formula cache.

| Operation | Metric order | Output |
| --- | --- | --- |
| `lookup` | one named metric | recorded decimal and unit, unchanged |
| `ratio_pct` | numerator, denominator | 100 × numerator / denominator |
| `change_pct` | current, reference | 100 × (current − reference) / reference |
| `delta` | left, right | left − right |
| `rank` | 2–50 comparable metrics | IDs descending by value, input order for ties |

Percentages require a positive denominator and round half up to two decimal places. Results include the selected revision, operand measures, fact IDs and provenance references. For a target gap put goal first and actual second. For completion reverse that order and use `ratio_pct`. Use change only with explicit baseline and comparison metrics in a single aligned report. Arithmetic does not establish period comparability, cohort inclusion, funnel order or causal contribution. Never join unrelated sets on matching units alone.

### Search views

Default cross-plane `wbo search QUERY` filters pending, historical, invalid and legacy review records before ranking. Documents without tracked version references still require independent verification. Explicit plane searches retain the prior broad behavior unless a view is selected. Use `--view current` for current-only retrieval, `--view history` for comparison across versions without a recency penalty, or `--view all` for legacy ranking. Raw material still requires `--scope raw`. Use `--scope raw --view history --source-id ID --version SHA256` for a pinned extraction. Current and history raw views check extraction hashes. The raw text remains untrusted and a search hit does not establish claim validity.

### Evidence and recovery

Current guard, threshold, answer, brief and metric reads use the latest registered version. A newer pin makes a prior assertion ineligible for current answers. Explicit historical reads validate the original bytes and lineage at the requested revision. SHA-256 input is case-insensitive. A missing, linked or modified registered extraction fails a pinned raw search even if the query would match nothing.

Brief set definitions include selection. A focused view also shows direct relations and the definitions of their endpoints within budget. It omits the other groups' counts. Look up each group separately for additional facts. A repeated cohort count can require a checked clarification but never identifies a group by itself. Quote ambiguous single-character labels or use an explicit group prefix. A new submission with unreadable text retires previous credentials without retaining the unreadable text.

Read-only stores reject mutations and compute show in memory. Existing lock files can be opened read-only, including empty POSIX locks. A restored snapshot without a lock can be read if no writer creates the lock during the read. If a lock appears, retry. The session index is a rebuildable projection with a workspace checksum and ledger inventory. The selected ledger always requires full chain verification. A damaged unrelated tail cannot supply facts or prevent a healthy ledger from being opened. Restore an unreadable binding header from a verified backup if rebuilding a missing index.
