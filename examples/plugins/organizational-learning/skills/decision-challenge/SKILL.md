---
name: decision-challenge
description: Challenge material conclusions and causal claims before delivery using evidence, alternatives, assumptions, and invalidation conditions.
metadata:
  version: "0.1.0"
  min_wbo_version: "0.5.1"
---
# Decision Challenge

## When to use

Use after a substantive draft exists and after applicable data, numeric, and source checks have been run, but before the final conclusion or recommendation is delivered.

Prioritize strategic analysis, revenue or retention attribution, product experiments, major operational decisions, budget allocation, and conclusions likely to be reused as organizational knowledge.

Do not use for routine copy editing, translation, formatting, simple calculations, or purely descriptive tasks with no material judgment.

## Inputs

Use the current draft, the task brief, the context brief, available source files, metric definitions, and any existing WBO validation receipts.

If the draft or relevant evidence is unavailable, state the limitation. Do not pretend to have inspected it.

## Review procedure

1. Identify the few conclusions that could materially change the decision. Rewrite each as a precise claim with its population, period, scope, metric basis, and comparison.
2. Trace each material claim to the evidence that supports it. Check whether the source is registered, version-pinned, in scope, and current enough for the claim.
3. Check numeric and data-quality controls where applicable:
   - use the existing numeric manifest and wbo report validate <manifest> --require-pinned -w "<WORKSPACE>";
   - use existing wbo data validate checks where declared;
   - use wbo report evidence-validate <manifest> -w "<WORKSPACE>" where an evidence manifest exists.
   Do not invent metric IDs, checks, or successful receipts. These commands validate declared checks and evidence linkage; they do not establish semantic correctness or business truth.
4. Separate descriptive findings, associations, causal claims, and recommendations. Do not call a change a cause merely because it preceded an outcome or moved with it.
5. For causal or attribution claims, examine the strongest plausible alternative explanation. Depending on the task, inspect:
   - denominator and population changes;
   - selection, survivorship, or eligibility bias;
   - channel, platform, product, cohort, and time-window composition;
   - seasonality, concurrent releases, pricing, incentives, and external shocks;
   - reverse causality, regression to the mean, and unmeasured confounding;
   - changes in definitions, tracking, extraction, or source coverage.
6. Check whether historical knowledge is still applicable. Identify changed business mechanisms, metric definitions, user composition, product versions, or environmental conditions that could invalidate the prior conclusion.
7. State the strongest counter-evidence or alternative interpretation. Do not generate a long list of generic objections; focus on the one or two explanations most capable of changing the conclusion.
8. Specify what evidence would change or falsify the conclusion. Distinguish:
   - not found after search;
   - inaccessible with current permissions or tools;
   - not collected or not present in the supplied data;
   - observed evidence that contradicts the claim.
   Never infer deliberate concealment from missing information.
9. Classify each issue:
   - Blocker: key evidence is invalid, a required check fails, or the main conclusion does not follow.
   - Material: an unresolved alternative or assumption could change the decision.
   - Qualification: the conclusion is supportable only within a narrower scope.
   - Minor: does not change the conclusion.
10. Revise the draft when a blocker or material issue is established. If a concern is rejected, record the evidence and reasoning for rejecting it. Do not preserve a disproven claim merely by adding a caveat.
11. For L2 tasks, present the revised conclusion, unresolved material issues, and consequences to the human reviewer before release. For L1 tasks, report the issues without forcing an approval ceremony.

## Output

Use templates/decision-review.md as the record structure. Return:

- the material conclusions reviewed;
- findings by severity, with evidence and consequence;
- the strongest alternative explanation;
- changes made to the draft;
- unresolved issues and what evidence would resolve them;
- the conclusion that can safely be delivered.

If no material issue is found, say that no material issue was identified in the checks performed. Do not say that the conclusion is proven or guaranteed correct.

## Prohibitions

- Do not assign arbitrary confidence percentages or an employee cognitive-debt score.
- Do not challenge every sentence or manufacture objections to appear rigorous.
- Do not treat a numeric pass, source link, or evidence-linkage pass as proof of causal validity.
- Do not silently modify authoritative metrics, Skills, Workflows, or historical conclusions.
- Do not approve a workflow or external business action on behalf of a human.
