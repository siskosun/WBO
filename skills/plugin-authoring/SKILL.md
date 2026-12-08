---
name: plugin-authoring
description: Scaffold, author, validate and install declarative department or baseline WBO plugins with locked metric formulas, Skills and gated Workflows.
metadata:
  version: "1.0.0"
  min_wbo_version: "0.5.1"
---
# Plugin Authoring

Use this Skill whenever a department or governance team wants to create or update an independent WBO plugin repository without writing Python code or modifying WBO Core.

## Procedure

1. **Scaffold an independent plugin directory.** Create the plugin outside both the public WBO checkout and any WBO workspace root:
   - Run `wbo plugin init "<PLUGIN_DIR>" --id "<DEPT_ID>" --name "<DISPLAY_NAME>" --department "<DEPT_NAME>"` (use `--layer baseline` only for the company-wide mandatory baseline plugin).
   - Never commit raw company data tables, credentials or confidential reports into the plugin repository; keep raw data in private workspaces.
2. **Author authoritative metric contracts (`metrics/*.yaml`).** Follow `templates/plugins/metrics.yaml`:
   - Prefix department metrics with `<DEPT_ID>.` (only `baseline` plugins may define `canonical.*`).
   - Lock `unit` and `approved_formula` (only input role names, numeric literals, parentheses and `+ - * /` operators).
   - Declare `required_filters` for mandatory business qualifiers (such as period, platform, game, cohort or gross/net basis) and `align_filters` across inputs on every ratio metric so numerator and denominator cannot use mismatched scopes.
   - Constrain each input role in `inputs` with `allowed_aggregations` and `required_filter_values` (for long tables) or `allowed_columns` (for wide tables) so roles cannot be swapped silently.
3. **Author department Skills and gated Workflows.**
   - Keep external authorized CLIs (such as `odps-agent` or `wanba-ads-query`) external: list bare executable names in `requires_tools` inside `plugin.yaml` without arguments. Declarative plugins must not define `validators`, `connectors`, `commands` or `scripts`.
   - In `skills/<slug>/SKILL.md`, keep `name: <slug>` matching its folder name; WBO automatically namespaces client exports as `wbo-<DEPT_ID>-<slug>`.
   - In `workflows/*.yaml`, reference plugin Skills as `<DEPT_ID>:<slug>` and set `require_numeric_check: true` on report-producing `output` steps.
4. **Install and run the automated validation loop.**
   - If updating an already-installed plugin, bump `version` in `plugin.yaml` first because installed `id@version` snapshots are immutable.
   - Run `wbo plugin install "<PLUGIN_DIR>" -w "<WORKSPACE>"`.
   - Run `wbo plugin check -w "<WORKSPACE>"`, `wbo metrics validate -w "<WORKSPACE>"`, `wbo workflows validate -w "<WORKSPACE>"` and `wbo validate -w "<WORKSPACE>"`. Resolve every reported schema, formula or dependency error until all commands succeed.
   - Optionally preview client Skill export with `wbo skills export --auto --sync --include-plugins -w "<WORKSPACE>"`. Do not apply `--force-takeover` on cross-workspace or user-modified conflicts without explicit user confirmation.
5. **Present a human governance sign-off table.**
   - Before treating the plugin as final, present a concise table of every defined `metric_id`, `approved_formula`, `unit`, `required_filters`, `align_filters` and input role constraint to the department owner for business sign-off. WBO enforces deterministic adherence to the declared formula, while humans approve business meaning.
