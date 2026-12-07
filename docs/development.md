# Development

## Install
- Python 3.10+
- Git, including submodule support

Clone with submodules:
    git clone --recurse-submodules https://github.com/siskosun/WBO.git
    cd WBO
    python -m venv .venv
    python -m pip install -e ".[dev,extract]"

If the submodule was not initialized:
    git submodule update --init --recursive

## Local checks
    pytest
    wbo --version
    wbo init /path/to/test-workspace
    wbo validate -w /path/to/test-workspace
    wbo workflows validate -w /path/to/test-workspace

The Knowledge Compiler upstream test suite is included in pytest when the submodule is initialized. WBO-specific tests live in tests/.

## Updating upstream
The Knowledge Compiler submodule is pinned to a reviewed commit. Update it deliberately, review upstream changes and license notices, then run the full test suite. Do not float the submodule to main automatically.
