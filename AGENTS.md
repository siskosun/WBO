# WBO repository instructions

This is the public WBO code and reusable asset repository. Keep the user's private business workspace outside this checkout.

When a user shares the WBO link and asks to use or install it, follow README.md's **For AI Agents** procedure. Clone with the pinned submodule, install WBO, create or reuse a separate private workspace, bind WBO_WORKSPACE, inspect Skill targets, and read the generated workspace AGENTS.md. Do not claim local installation without local access. Do not silently overwrite existing client Skills. Never invoke wbo run approve or wbo review resolve through Agent tools; a human must run them in a separate trusted terminal, with client-level deny rules configured.

## Install and verify WBO

Source installation requires **Python 3.10 or newer** and Git. Reuse an existing installation that passes the verification below. To install from source, use the selected WBO checkout or clone it with `git clone --recurse-submodules https://github.com/siskosun/WBO.git`. Run the platform commands from the checkout root. The `extract` extra adds Office and PDF extraction support.

Set the workspace path to a private directory outside the source checkout. Run the `init` line when creating a new workspace.

### Windows PowerShell

Check the Python version before creating the virtual environment. If your Python installation provides `python` on PATH, you can use it in place of `py -3`.

```powershell
py -3 --version
git --version
git submodule update --init --recursive
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[extract]"

$workspace = "<absolute-private-workspace-path>"
$wbo = (Resolve-Path ".\.venv\Scripts\wbo.exe").Path
& $wbo --version
& $wbo init $workspace
& $wbo guide -w $workspace
& $wbo workflows validate -w $workspace
& $wbo validate -w $workspace
```

### macOS Terminal

Select a `python3` that reports Python 3.10 or newer before creating the virtual environment.

```bash
python3 --version
git --version
git submodule update --init --recursive
python3 -m venv .venv
./.venv/bin/python -m pip install -e '.[extract]'

workspace="<absolute-private-workspace-path>"
wbo_bin="./.venv/bin/wbo"
"$wbo_bin" --version
"$wbo_bin" init "$workspace"
"$wbo_bin" guide -w "$workspace"
"$wbo_bin" workflows validate -w "$workspace"
"$wbo_bin" validate -w "$workspace"
```

Verify that the WBO version is printed, the guide names the intended workspace and lists its assets, and both validation commands exit successfully with `"ok": true`. Report the installed CLI path and any failed check.

For development, preserve the pinned submodule and run the WBO and upstream test suites. Use a feature branch and review changes before release.
