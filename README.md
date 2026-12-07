# Wanba Business OS (WBO)

A local-first, skill-based workspace for retaining and improving work knowledge, reusable agent Skills, and repeatable Workflows.

WBO is intentionally small: no hosted service, server, database service, multi-user permission system, or separate agent runtime. Existing AI clients provide interaction and orchestration. WBO provides a durable workspace, a small Python CLI, Skills, workflow definitions, and deterministic file utilities.

## Safety boundary

This repository is public. It must contain generic code, documentation, templates, tests, and non-sensitive examples only. Keep company source files, credentials, personal data, raw business data, and confidential conclusions in a separate local workspace.

## Quick start

Python 3.10+ and Git:

```bash
git clone --recurse-submodules https://github.com/siskosun/WBO.git
cd WBO
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -e .
wbo init ~/Wanba-Workspace
wbo status --workspace ~/Wanba-Workspace
```

## Commands

```bash
wbo init <path>
wbo status -w <path>
wbo scan -w <path>
wbo search "retention" -w <path>
wbo validate -w <path> [--check-secrets]
wbo skills -w <path>
wbo workflows -w <path> [--validate]
```

## Included Skills

- workspace-manager
- material-ingest
- knowledge-query
- work-distill
- asset-maintenance
- workflow-runner

`wbo init` copies built-in Skills into the local workspace. Add new department- or role-specific Skills there. Skills describe reusable expertise; Workflows describe ordered steps, approvals, and outputs.

## Operating loop

1. Put new files in inbox/ or materials/.
2. Run wbo scan to record file identity and detect changes.
3. Use material-ingest to extract and review material.
4. Store durable source-backed knowledge under knowledge/.
5. Use knowledge-query before related work.
6. Use work-distill after substantial work to identify reusable learning.
7. Update Skills and Workflows only when methods are stable and reusable.
8. Run wbo validate and review diffs before committing.

## Scope and limits

Built-in search is lightweight BM25 with Chinese character bigrams. It is a discovery aid, not semantic proof. Workflow definitions are validated but interpreted by the workflow-runner Skill; WBO does not execute arbitrary YAML commands. Secret scanning is basic, not complete DLP. No department-specific connectors are bundled. Local materials and outputs must not be committed to this public repository.

## Knowledge Compiler

`vendor/knowledge-compiler` is declared as a submodule to GoogleCloudPlatform/knowledge-compiler. Initialize it with `git submodule update --init --recursive`. The upstream project retains its own license and notices. The first release focuses on a local WBO CLI and Skill framework; upstream extraction integration is a follow-on implementation item.
