# Development

## Install

Requirements: Python 3.10+ and Git with submodule support.

Clone the repository and its pinned Knowledge Compiler submodule:

    git clone --recurse-submodules https://github.com/siskosun/WBO.git
    cd WBO
    python -m venv .venv
    python -m pip install -e ".[dev,extract]"

If the submodule was not initialized:

    git submodule update --init --recursive

The supported developer installation is editable from the cloned repository. The upstream Knowledge Compiler scripts are invoked from the pinned submodule.

## Local checks

    pytest tests
    pytest vendor/knowledge-compiler/tests
    wbo --version
    wbo init /path/to/test-workspace
    wbo validate -w /path/to/test-workspace
    wbo workflows validate -w /path/to/test-workspace
    wbo lint -w /path/to/test-workspace --strict

## Main development areas

- Ingestion and extraction: wbo/ingest.py and the pinned upstream extractor.
- Knowledge-note scaffolding: wbo/notes.py.
- Deterministic workspace utilities: wbo/manifest.py, wbo/search.py, wbo/validate.py.
- Skill comparison and safe replacement: wbo/assets.py.
- Workflow validation and run records: wbo/workflow.py and wbo/runs.py.
- Agent behavior: skills/*/SKILL.md.

## Updating upstream

The Knowledge Compiler submodule is pinned to a reviewed commit. Update it deliberately, review upstream changes and license notices, then run both test suites and the workspace smoke checks. Do not float the submodule to main automatically.
