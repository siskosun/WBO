"""Read-only onboarding and asset discovery for a WBO workspace."""

import re

import yaml

from .filesystem import is_platform_metadata
from .metrics import load_metrics_catalog
from .plugins import (
    load_workspace_policy,
    parse_plugin_manifest,
    plugin_snapshot_dir,
    resolve_workflow_file,
    validate_active_plugin_set,
)
from .util import safe_path
from .workflow import list_workflows, load_workflow


def _code(value):
    text = str(value).replace("\r", r"\r").replace("\n", r"\n")
    runs = re.findall(r"`+", text)
    if not runs:
        return f"`{text}`"
    fence = "`" * (max(map(len, runs)) + 1)
    return f"{fence} {text} {fence}"


def _workspace_files(workspace, paths):
    for relative in paths:
        try:
            if safe_path(workspace, relative).is_file():
                yield relative
        except ValueError:
            continue


def _template_paths(workspace, directory):
    try:
        root = safe_path(workspace, directory)
    except ValueError:
        return []
    return list(_workspace_files(
        workspace,
        (
            path.relative_to(workspace).as_posix()
            for path in sorted(root.rglob("*"))
            if not is_platform_metadata(path)
        ),
    ))


def _plugin_templates(workspace, active_plugins):
    templates = []
    for plugin in active_plugins:
        plugin_id, version = plugin["id"], plugin["version"]
        snapshot = plugin_snapshot_dir(workspace, plugin_id, version)
        exports = parse_plugin_manifest(snapshot)["exports"]
        template_root = safe_path(snapshot, exports["templates_dir"])
        templates.extend(
            f"- {_code(path)} · {_code(f'{plugin_id}@{version}')}"
            for path in _template_paths(workspace, template_root)
        )
    return templates


def _workflow_sections(workspace, plugin_status, metrics):
    missing_tools = {item["plugin_id"] for item in plugin_status["missing_tools"]}
    usable = []
    blocked = []
    for item in list_workflows(workspace):
        ref = item["path"].removeprefix("workflows/")
        plugin = item["plugin"]
        label = _code(ref)
        if plugin:
            label += f" · {_code(plugin)}"
        if not item["ok"]:
            blocked.append(f"- {label} · 配置需复核")
        elif not plugin_status["ok"]:
            blocked.append(f"- {label} · 工作区预检受阻")
        elif plugin and plugin.partition("@")[0] in missing_tools:
            blocked.append(f"- {label} · 缺少声明的工具")
        else:
            try:
                path, _, _ = resolve_workflow_file(workspace, ref)
                workflow = load_workflow(path)
            except (OSError, ValueError, yaml.YAMLError):
                blocked.append(f"- {label} · 流程引用无法解析")
                continue
            required = {
                metric_id
                for step in workflow["steps"]
                if step["type"] == "output"
                for metric_id in step.get("required_metric_ids", [])
            }
            missing = sorted(required.difference(metrics))
            if missing:
                blocked.append(f"- {label} · 缺少必验指标 {'、'.join(map(_code, missing))}")
            else:
                usable.append(f"- {label}")

    lines = [
        "## 可用工作流",
        "",
        "用下列引用作为 `wbo run start` 的流程参数。按流程定义填写输入并完成审批。",
        "",
        *(usable or ["- 当前没有通过预检的工作流。"]),
    ]
    if blocked:
        lines.extend(["", "### 待复核工作流", "", *blocked])
        lines.extend(["", "用 `wbo workflows validate` 和 `wbo plugin check` 查看详情。"])
    return lines


def _policy_lines(policy):
    if policy is None:
        return ["- 工作区策略读取失败。用 `wbo plugin check` 查看详情。"]
    lines = []
    if policy["required_plugins"]:
        required = "、".join(_code(item["id"]) for item in policy["required_plugins"])
        lines.append(f"- 必须启用 {required}。")
    if policy["allowed_plugins"] is not None:
        allowed = "、".join(_code(item) for item in sorted(policy["allowed_plugins"])) or "空"
        lines.append(f"- 策略允许启用的插件为 {allowed}。")
    if policy["require_numeric_checks_for_outputs"] or policy["require_authoritative_metrics_for_outputs"]:
        lines.append("- 报告输出必须通过数值验收。")
    if policy["require_authoritative_metrics_for_outputs"]:
        lines.append("- 报告验收必须绑定权威指标。")
    if policy["require_tools_present"]:
        lines.append("- 插件声明的工具必须能在 PATH 中找到。")
    return lines


def render_guide(workspace):
    lines = [
        "# WBO 使用指南",
        "",
        "WBO 是 Agent 的本地工作区。它把来源、可复用的知识、工作流和核验结果留在同一工作区。",
        "",
        "- 先用 `wbo search` 查找已有知识。本地资料用 `wbo ingest <本地文件> -w <工作区>` 登记，结论可用 `wbo note new` 关联来源。",
        "- 飞书 Docx 或指向云文档的 Wiki 链接用 `python \"<工作区>/skills/material-ingest/scripts/register_feishu.py\" --doc \"<飞书链接>\" -w \"<工作区>\"` 登记。它使用用户已授权的 `lark-cli`。",
        "- 单独核验时，先运行 `wbo data receipt <回执清单> --require-pin`，再运行 `wbo data validate <质量清单>`、`wbo report validate <数值清单> --require-pinned` 和 `wbo report evidence-validate <证据清单>`。",
        "- 用 `wbo run start` 启动流程，`wbo run next` 查询步骤，`wbo run finish` 核对交付。",
    ]
    if workspace is None:
        lines.extend([
            "",
            "当前目录尚未选中 WBO 工作区。用 `wbo init <工作区>` 初始化，再运行 `wbo guide -w <工作区>`。",
            "已有工作区时，直接传 `-w <工作区>`。",
        ])
        return "\n".join(lines) + "\n"

    policy = None
    plugin_status = {"ok": False, "missing_tools": []}
    plugin_templates = []
    metrics = {}
    try:
        policy = load_workspace_policy(workspace)
        plugin_status = validate_active_plugin_set(workspace, workspace_policy=policy)
        if plugin_status["ok"]:
            plugin_templates = _plugin_templates(workspace, plugin_status["active_plugins"])
            catalog = load_metrics_catalog(workspace)
            plugin_status["ok"] = catalog["ok"]
            metrics = catalog["metrics"] if catalog["ok"] else {}
    except (OSError, ValueError, yaml.YAMLError):
        plugin_status["ok"] = False

    lines.extend(["", f"当前工作区 {_code(workspace.as_posix())}", ""])
    context = list(_workspace_files(workspace, ("AGENTS.md", "purpose.md", "index.md", "wiki/index.md")))
    if context:
        lines.extend([f"开始任务前请阅读 {'、'.join(map(_code, context))}。", ""])
    if not plugin_status["ok"]:
        lines.extend(["工作区预检未通过。用 `wbo plugin check` 和 `wbo metrics validate` 查看规则、插件或指标问题。", ""])
    for missing in plugin_status["missing_tools"]:
        lines.append(f"- 插件 {_code(missing['plugin_id'])} 缺少工具 {_code(missing['tool'])}。")
    if plugin_status["missing_tools"]:
        lines.append("")

    lines.extend(_workflow_sections(workspace, plugin_status, metrics))
    lines.extend(["", "## 可用模板", ""])
    templates = [f"- {_code(path)}" for path in _template_paths(workspace, "templates")]
    templates.extend(plugin_templates)
    lines.extend(templates or ["- 当前工作区没有模板。"])

    lines.extend(["", "## 适用规则", ""])
    lines.extend(f"- {_code(path)}" for path in _workspace_files(
        workspace, ("AGENTS.md", "templates/agent-permissions.md", "manifests/workspace-policy.yaml")
    ))
    lines.extend(_policy_lines(policy))
    lines.append("- 审批和知识复核由人在独立受信终端确认。")
    reference_rules = _template_paths(workspace, "rules")
    if reference_rules:
        lines.extend(["", "### 补充规则文件", ""])
        lines.extend(f"- {_code(path)}" for path in reference_rules)
    if metrics:
        lines.extend(["", "### 权威指标", ""])
        lines.extend(
            f"- {_code(metric_id)} · {_code(entry['origin'])}"
            for metric_id, entry in sorted(metrics.items())
        )
    return "\n".join(lines) + "\n"
