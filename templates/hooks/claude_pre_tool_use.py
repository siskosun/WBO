#!/usr/bin/env python3
"""Claude Code PreToolUse guard for WBO approval and protected source files."""
import json
import re
import sys

APPROVAL_COMMANDS = (
    re.compile(r"\bwbo\s+run\s+approve\b", re.IGNORECASE),
    re.compile(r"\bwbo\s+review\s+resolve\b", re.IGNORECASE),
)
PYTHON_BYPASS = re.compile(
    r"\b(?:python|python3|py)(?:\.exe)?\b[^\r\n]*?\s-c\s+[^\r\n]*\b(?:from\s+wbo\.(?:runs|review)|import\s+wbo\.(?:runs|review))\b",
    re.IGNORECASE,
)

def _blocked(reason):
    print(reason, file=sys.stderr)
    return 2

def _paths(tool_input):
    values = []
    for key in ("file_path", "path", "target_file"):
        value = tool_input.get(key)
        if isinstance(value, str):
            values.append(value)
    for key in ("file_paths", "paths"):
        value = tool_input.get(key)
        if isinstance(value, list):
            values.extend(item for item in value if isinstance(item, str))
    return values

def _protected_path(value):
    parts = [part.casefold() for part in value.replace("\\", "/").split("/") if part not in ("", ".")]
    for index, part in enumerate(parts):
        pair = tuple(parts[index:index + 2])
        if pair in (
            (".wbo", "runs.jsonl"),
            (".wbo", "plugins"),
            ("manifests", "source-registry.json"),
            ("manifests", "plugins-lock.json"),
            ("manifests", "workspace-policy.yaml"),
        ):
            return True
        if part in ("materials", "raw"):
            return True
    return False

def main():
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        return _blocked("WBO guard could not parse PreToolUse input: " + str(exc))
    if not isinstance(payload, dict) or not isinstance(payload.get("tool_input"), dict):
        return _blocked("WBO guard received an invalid PreToolUse payload.")
    tool_name = payload.get("tool_name", "")
    tool_input = payload["tool_input"]
    if tool_name in ("Bash", "PowerShell"):
        command = tool_input.get("command", tool_input.get("script", ""))
        if not isinstance(command, str):
            return _blocked("WBO guard cannot inspect a non-text shell command.")
        for pattern in APPROVAL_COMMANDS:
            if pattern.search(command):
                return _blocked("Blocked: run approval/review resolution must be performed by a human in a separate trusted terminal.")
        if PYTHON_BYPASS.search(command):
            return _blocked("Blocked: direct Python imports of wbo.runs or wbo.review can bypass the human approval boundary.")
    elif tool_name in ("Edit", "Write", "MultiEdit"):
        for value in _paths(tool_input):
            if _protected_path(value):
                return _blocked("Blocked: this path is protected WBO state/source data. Use the WBO command or an approved human workflow.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
