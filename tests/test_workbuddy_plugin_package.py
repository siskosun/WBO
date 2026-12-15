from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "integrations" / "workbuddy" / "fact-continuity"


def test_workbuddy_marketplace_and_plugin_manifests_are_wired():
    marketplace = json.loads((ROOT / ".codebuddy-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    entry = next(item for item in marketplace["plugins"] if item["name"] == "wbo-fact-continuity")
    assert "version" not in entry
    source = (ROOT / entry["source"].removeprefix("./")).resolve()
    assert source == PLUGIN.resolve()

    manifest = json.loads((PLUGIN / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == entry["name"]
    assert manifest["version"] == "0.1.0"
    assert "hooks" not in manifest

    hook_config = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    assert set(hook_config["hooks"]) == {"UserPromptSubmit", "PreToolUse", "PostToolUse"}
    for event in ("UserPromptSubmit", "PreToolUse", "PostToolUse"):
        assert len(hook_config["hooks"][event]) == 1
        entry = hook_config["hooks"][event][0]
        if event == "UserPromptSubmit":
            assert "matcher" not in entry
        else:
            assert entry["matcher"] == "^AskUserQuestion$"
        assert len(entry["hooks"]) == 1
        command = entry["hooks"][0]["command"]
        assert "CODEBUDDY_PLUGIN_ROOT" in command
        assert "workbuddy-hook.mjs" in command
    assert not (PLUGIN / "examples" / "settings.extensions.example.json").exists()
    assert (PLUGIN / "skills" / "wbo-fact-continuity" / "SKILL.md").is_file()
    assert (PLUGIN / "README.md").is_file()


def test_workbuddy_node_wrapper_has_valid_syntax_when_node_is_available():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed in this test environment")
    script = PLUGIN / "scripts" / "workbuddy-hook.mjs"
    subprocess.run([node, "--check", str(script)], check=True, capture_output=True, text=True, timeout=10)
