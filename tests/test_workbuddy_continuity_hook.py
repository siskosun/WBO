from __future__ import annotations

import json
import pytest
import os
import shutil
import subprocess
import sys
from pathlib import Path

from wbo.continuity_schema import raw_digest
from wbo.continuity_store import LedgerStore
from wbo.continuity_workbuddy import handle_payload, _has_ledger_anchor
from wbo.workspace import init_workspace


def _workspace(tmp_path, *, confirm=False):
    root = tmp_path / "workspace"
    init_workspace(root)
    store = LedgerStore(root)
    store.root.mkdir(parents=True, exist_ok=True)
    (store.root / "config.json").write_text(
        json.dumps({"enabled": True, "capture_mode": "hash_only", "display_guard": False,
                    "confirm_tool_answers": confirm}), encoding="utf-8")
    return root, store


def _set(store, ledger_id, label, count, unit="account"):
    set_id = store.add_set(ledger_id, {
        "label": label, "entity_grain": "account", "identity_namespace": "synthetic.account",
        "universe_id": "U", "membership_snapshot_id": "snapshot",
        "analysis_scope": {"period": "test"}, "selection": {"name": label},
    })["object"]["set_id"]
    store.add_fact(ledger_id, {
        "set_id": set_id,
        "measure": {"type": "cardinality", "value": str(count), "unit": unit, "exactness": "exact"},
    })
    return set_id


def _conditional_question(store, ledger_id, labels=("Group A", "Group B", "Group I")):
    a = _set(store, ledger_id, labels[0], 144)
    b = _set(store, ledger_id, labels[1], 52)
    i = _set(store, ledger_id, labels[2], 18)
    relation = store.add_relation(ledger_id, {
        "relation_type": "set_equals_expression",
        "left_set_id": i,
        "right_expression": {"op": "intersection", "operands": [{"ref": a}, {"ref": b}]},
    })["object"]["relation_id"]
    guard = store.guard(ledger_id, {
        "question_text": f"How many {labels[1]} accounts are outside {labels[0]}?",
        "target_expression": {"op": "cardinality", "set": {
            "op": "difference", "left": {"ref": b}, "right": {"ref": a}}},
    })
    assert guard["decision"] == "conditional_answer"
    assert guard["conditional_on"] == [relation]
    return guard


def test_user_prompt_submit_captures_only_latest_workbuddy_query(tmp_path):
    workspace, store = _workspace(tmp_path)
    prompt = (
        "<system-reminder>older injected context</system-reminder>\n"
        "<user_query>Earlier user question</user_query>\n"
        "<system-reminder>another injected context</system-reminder>\n"
        "<user_query>Current user question</user_query>"
    )
    output = handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-1",
                             "cwd": str(workspace), "prompt": prompt})
    assert output["continue"] is True
    context = output["hookSpecificOutput"]["additionalContext"]
    ledger_id = store.active("workbuddy", "wb-session-1")
    state = store.show(ledger_id)
    assert ledger_id in context
    assert len(state["messages"]) == 1
    message = next(iter(state["messages"].values()))
    assert message["content_sha256"] == raw_digest("Current user question")
    assert message["capture_mode"] == "hash_only"
    assert "Current user question" not in context
    assert "Earlier user question" not in context


def test_plain_workbuddy_prompt_is_captured_without_host_wrappers(tmp_path):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-plain",
                    "cwd": str(workspace), "prompt": "Please compare these two exact counts."})
    ledger_id = store.active("workbuddy", "wb-session-plain")
    message = next(iter(store.show(ledger_id)["messages"].values()))
    assert message["content_sha256"] == raw_digest("Please compare these two exact counts.")


def test_joined_prompt_without_recognized_current_query_is_not_captured(tmp_path):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-joined",
                    "cwd": str(workspace), "prompt": "<system-reminder>injected context</system-reminder>\nolder joined text"})
    ledger_id = store.active("workbuddy", "wb-session-joined")
    assert store.show(ledger_id)["messages"] == {}


def test_pre_tool_use_denies_known_cohort_question_without_current_credential(tmp_path):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-guard",
                    "cwd": str(workspace), "prompt": "Review Group A."})
    ledger_id = store.active("workbuddy", "wb-session-guard")
    _set(store, ledger_id, "Group A", 144)
    output = handle_payload({"hook_event_name": "PreToolUse", "session_id": "wb-session-guard",
                             "cwd": str(workspace), "tool_name": "AskUserQuestion",
                             "tool_input": {"questions": [{"question": "How many Group A accounts?",
                                                           "options": [{"label": "10"}, {"label": "20"}]}]}})
    assert output["continue"] is True
    assert output["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert output["hookSpecificOutput"]["permissionDecisionReason"].startswith("WBO fact-continuity guard:")


def test_pre_tool_use_ignores_unrelated_date_matching_known_count(tmp_path):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-date",
                    "cwd": str(workspace), "prompt": "Review historical context."})
    ledger_id = store.active("workbuddy", "wb-session-date")
    _set(store, ledger_id, "Group A", 144)
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": "wb-session-date",
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "Was 144 BCE the year this treaty was signed?",
                                     "options": [{"label": "Yes"}, {"label": "No"}]}]},
    })
    assert output == {"continue": True}


def test_pre_tool_use_ignores_how_many_years_question_with_known_count(tmp_path):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-years",
                    "cwd": str(workspace), "prompt": "Review historical context."})
    ledger_id = store.active("workbuddy", "wb-session-years")
    _set(store, ledger_id, "Group A", 144)
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": "wb-session-years",
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "How many years have passed since 144 BCE?",
                                     "options": [{"label": "2000"}, {"label": "2100"}]}]},
    })
    assert output == {"continue": True}


def test_pre_tool_use_blocks_numeric_cohort_question_without_set_label(tmp_path):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-numeric",
                    "cwd": str(workspace), "prompt": "Review the cohorts."})
    ledger_id = store.active("workbuddy", "wb-session-numeric")
    _set(store, ledger_id, "Group A", 144)
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": "wb-session-numeric",
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "How many accounts are in the 144-user group?",
                                     "options": [{"label": "Yes"}, {"label": "No"}]}]},
    })
    assert output["continue"] is True
    assert output["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_pre_tool_use_checks_option_labels_for_known_cohorts(tmp_path):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-option-anchor",
                    "cwd": str(workspace), "prompt": "Review the cohorts."})
    ledger_id = store.active("workbuddy", "wb-session-option-anchor")
    _set(store, ledger_id, "Group A", 144)
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": "wb-session-option-anchor",
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "Which cohort should I use?",
                                     "options": [{"label": "Group A"}, {"label": "Other"}]}]},
    })
    assert output["continue"] is True
    assert output["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_pre_tool_use_allows_unanchored_question(tmp_path):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-unrelated",
                    "cwd": str(workspace), "prompt": "Review the cohorts."})
    ledger_id = store.active("workbuddy", "wb-session-unrelated")
    _set(store, ledger_id, "Group A", 144)
    output = handle_payload({"hook_event_name": "PreToolUse", "session_id": "wb-session-unrelated",
                             "cwd": str(workspace), "tool_name": "AskUserQuestion",
                             "tool_input": {"questions": [{"question": "Which chart style do you prefer?",
                                                           "options": [{"label": "Bar"}, {"label": "Line"}]}]}})
    assert output == {"continue": True}


def test_pre_tool_use_passes_exact_question_to_guard_credential(tmp_path, monkeypatch):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-valid",
                    "cwd": str(workspace), "prompt": "Review Group A."})
    ledger_id = store.active("workbuddy", "wb-session-valid")
    _set(store, ledger_id, "Group A", 144)
    observed = {}

    def consume(self, current_ledger, question, **kwargs):
        observed.update({"ledger_id": current_ledger, "question": question, **kwargs})
        return {"decision": "consumed"}

    monkeypatch.setattr(LedgerStore, "consume_question", consume)
    question = "Is Group A the same cohort as the one in the source?"
    output = handle_payload({"hook_event_name": "PreToolUse", "session_id": "wb-session-valid",
                             "cwd": str(workspace), "tool_name": "AskUserQuestion", "tool_use_id": "wb-call-1",
                             "tool_input": {"questions": [{"question": question,
                                                           "options": [{"label": "Yes"}, {"label": "No"}]}]}})
    assert output == {"continue": True}
    assert observed == {"ledger_id": ledger_id, "question": question, "client": "workbuddy",
                        "session": "wb-session-valid", "tool_use_id": "wb-call-1"}


def test_post_tool_use_confirmation_is_opt_in_and_bound_to_tool_call(tmp_path, monkeypatch):
    workspace, store = _workspace(tmp_path, confirm=True)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-confirm",
                    "cwd": str(workspace), "prompt": "Review the activity cohorts."})
    ledger_id = store.active("workbuddy", "wb-session-confirm")
    observed = {}

    def confirm(self, current_ledger, **kwargs):
        observed.update({"ledger_id": current_ledger, **kwargs})
        return {"decision": "confirmed"}

    monkeypatch.setattr(LedgerStore, "confirm_from_tool_answer", confirm)
    question = "Are these two groups the same cohort?"
    tool_input = {"questions": [{"question": question, "options": [{"label": "Yes"}, {"label": "No"}]}]}
    output = handle_payload({"hook_event_name": "PostToolUse", "session_id": "wb-session-confirm",
                             "cwd": str(workspace), "tool_name": "AskUserQuestion", "tool_use_id": "wb-call-2",
                             "tool_input": tool_input, "tool_response": {"answers": {question: "Yes"}}})
    assert output == {"continue": True}
    assert observed == {"ledger_id": ledger_id, "tool_use_id": "wb-call-2", "question": question,
                        "answer": "Yes", "options": ["Yes", "No"]}


def test_post_tool_use_uses_consumed_guard_when_tool_use_id_is_not_exposed(tmp_path):
    workspace, store = _workspace(tmp_path, confirm=True)
    session = "wb-session-no-call-id"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the activity cohorts."})
    ledger_id = store.active("workbuddy", session)
    guard = _conditional_question(store, ledger_id)
    question = guard["clarification_question"]
    tool_input = {
        "questions": [{"question": question, "options": [{"label": "Yes"}, {"label": "No"}]}],
    }
    pre = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": tool_input,
    })
    assert pre == {"continue": True}

    post = handle_payload({
        "hook_event_name": "PostToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": tool_input,
        "tool_response": {"answers": {question: "Yes"}},
    })
    assert post == {"continue": True}
    relation = next(iter(store.show(ledger_id)["relations"].values()))
    assert relation["status"] == "confirmed"


def test_post_tool_use_does_not_trust_model_supplied_tool_input_answers(tmp_path):
    workspace, store = _workspace(tmp_path, confirm=True)
    session = "wb-session-model-answer"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the activity cohorts."})
    ledger_id = store.active("workbuddy", session)
    guard = _conditional_question(store, ledger_id)
    question = guard["clarification_question"]
    tool_input = {
        "questions": [{"question": question, "options": [{"label": "Yes"}, {"label": "No"}]}],
        "answers": {question: "Yes"},
    }
    handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": tool_input["questions"]},
    })
    handle_payload({
        "hook_event_name": "PostToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": tool_input,
        "tool_response": {},
    })
    relation = next(iter(store.show(ledger_id)["relations"].values()))
    assert relation["status"] == "assumption"

def test_post_tool_use_skips_confirmation_when_no_correlation_id_is_available(tmp_path, monkeypatch):
    workspace, store = _workspace(tmp_path, confirm=True)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-no-call-id",
                    "cwd": str(workspace), "prompt": "Review the activity cohorts."})
    called = []
    monkeypatch.setattr(LedgerStore, "confirm_from_tool_answer", lambda *args, **kwargs: called.append(True))
    question = "Are these two groups the same cohort?"
    output = handle_payload({"hook_event_name": "PostToolUse", "session_id": "wb-session-no-call-id",
                             "cwd": str(workspace), "tool_name": "AskUserQuestion",
                             "tool_input": {"questions": [{"question": question, "options": [{"label": "Yes"}]}],
                                            "answers": {question: "Yes"}},
                             "tool_response": {"answers": {question: "Yes"}}})
    assert output == {"continue": True}
    assert called == []


def test_stop_is_noop_when_workbuddy_does_not_supply_final_answer(tmp_path):
    workspace, store = _workspace(tmp_path)
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-stop",
                    "cwd": str(workspace), "prompt": "Review Group A."})
    output = handle_payload({"hook_event_name": "Stop", "session_id": "wb-session-stop",
                             "cwd": str(workspace), "stop_hook_active": False})
    assert output == {"continue": True}


def test_hook_fails_open_without_workspace_or_when_disabled(tmp_path):
    output = handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-unconfigured",
                             "cwd": str(tmp_path), "prompt": "Do not create a ledger here."})
    assert output == {"continue": True}
    workspace = tmp_path / "disabled"
    init_workspace(workspace)
    disabled = handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-disabled",
                               "cwd": str(workspace), "prompt": "No ledger should be created."})
    assert disabled == {"continue": True}
    assert not (workspace / ".wbo" / "continuity").exists()


def test_cli_hook_entrypoint_reads_stdin_and_uses_workbuddy_client(tmp_path):
    workspace, store = _workspace(tmp_path)
    env = os.environ.copy()
    env["WBO_WORKSPACE"] = str(workspace)
    completed = subprocess.run(
        [sys.executable, "-m", "wbo", "continuity", "hook", "workbuddy"],
        cwd=Path(__file__).resolve().parents[1], env=env,
        input=json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "wb-session-cli",
                          "cwd": str(workspace), "prompt": "CLI hook test"}),
        capture_output=True, text=True, check=False, timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    output = json.loads(completed.stdout)
    assert output["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert store.active("workbuddy", "wb-session-cli")



def test_pre_tool_use_does_not_block_when_session_has_no_active_ledger(tmp_path):
    workspace, store = _workspace(tmp_path)
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": "wb-session-no-ledger",
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "How many users?", "options": [{"label": "10"}, {"label": "20"}]}]},
    })
    assert output == {"continue": True}


def test_malformed_or_empty_structured_questions_are_denied(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-malformed"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the cohorts."})
    malformed = [
        ["raw string"],
        [{"question": None, "options": [{"label": "Group A"}]}],
        [{"question": "   "}],
    ]
    for questions in malformed:
        output = handle_payload({
            "hook_event_name": "PreToolUse",
            "session_id": session,
            "cwd": str(workspace),
            "tool_name": "AskUserQuestion",
            "tool_input": {"questions": questions},
        })
        assert output["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_null_options_do_not_crash_or_false_block_unrelated_question(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-null-options"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the cohorts."})
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "Which chart style do you prefer?", "options": None}]},
    })
    assert output == {"continue": True}


def test_generated_guard_question_is_consumed_for_sanitized_unicode_labels(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-sanitized-labels"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the activity cohorts."})
    ledger_id = store.active("workbuddy", session)
    guard = _conditional_question(store, ledger_id, ("iOS/付费", "Android/付费", "双端/重合"))
    question = guard["clarification_question"]
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": question, "options": [{"label": "Yes"}, {"label": "No"}]}]},
    })
    assert output == {"continue": True}
    assert guard["guard_id"] in store.show(ledger_id)["consumed"]


def test_normalized_set_name_anchors_an_unguarded_question(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-normalized-anchor"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the activity cohorts."})
    ledger_id = store.active("workbuddy", session)
    _set(store, ledger_id, "Android/付费", 52)
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "How many Android 付费 accounts?", "options": None}]},
    })
    assert output["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_superseded_set_counts_do_not_anchor_questions(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-superseded"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the activity cohorts."})
    ledger_id = store.active("workbuddy", session)
    old_set = _set(store, ledger_id, "Old group", 999)
    state = store.show(ledger_id)
    assert _has_ledger_anchor(state, "How many users are in the 999-person cohort?")
    state["sets"][old_set]["definition_status"] = "superseded"
    assert not _has_ledger_anchor(state, "How many users are in the 999-person cohort?")


def test_unicode_digits_do_not_raise_or_false_block_unrelated_question(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-unicode-digits"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the cohorts."})
    ledger_id = store.active("workbuddy", session)
    _set(store, ledger_id, "Group A", 144)
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "请问这是第１个用户选项吗？", "options": [{"label": "Yes"}, {"label": "No"}]}]},
    })
    assert output == {"continue": True}


def test_count_anchor_supports_chinese_people_and_thousands_separators(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-count-formats"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the cohorts."})
    ledger_id = store.active("workbuddy", session)
    _set(store, ledger_id, "Group A", 52)
    _set(store, ledger_id, "Order cohort", 1440, unit="order")

    chinese = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "这52人里有多少来自其他渠道？", "options": [{"label": "10"}, {"label": "20"}]}]},
    })
    assert chinese["hookSpecificOutput"]["permissionDecision"] == "deny"

    orders = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": session,
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "Can you confirm there are 1,440 orders?", "options": [{"label": "Yes"}, {"label": "No"}]}]},
    })
    assert orders["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_post_tool_use_uses_only_the_current_consumption_revision(tmp_path):
    workspace, store = _workspace(tmp_path, confirm=True)
    session = "wb-session-repeat-question"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": "Review the activity cohorts."})
    ledger_id = store.active("workbuddy", session)
    first_guard = _conditional_question(store, ledger_id)
    question = first_guard["clarification_question"]

    def call(event, answer=None):
        payload = {
            "hook_event_name": event,
            "session_id": session,
            "cwd": str(workspace),
            "tool_name": "AskUserQuestion",
            "tool_input": {"questions": [{"question": question, "options": [{"label": "Yes"}, {"label": "No"}]}]},
        }
        if event == "PostToolUse":
            payload["tool_response"] = {"answers": {question: answer}}
        return handle_payload(payload)

    assert call("PreToolUse") == {"continue": True}
    assert call("PostToolUse", "No") == {"continue": True}
    relation_id = first_guard["conditional_on"][0]
    assert store.show(ledger_id)["relations"][relation_id]["status"] == "assumption"

    state = store.show(ledger_id)
    ids = {item["label"]: set_id for set_id, item in state["sets"].items()}
    second_guard = store.guard(ledger_id, {
        "question_text": "How many Group B accounts are outside Group A?",
        "target_expression": {"op": "cardinality", "set": {
            "op": "difference", "left": {"ref": ids["Group B"]}, "right": {"ref": ids["Group A"]}}},
    })
    assert second_guard["decision"] == "conditional_answer"
    assert second_guard["clarification_question"] == question
    assert call("PreToolUse") == {"continue": True}
    assert call("PostToolUse", "Yes") == {"continue": True}
    assert store.show(ledger_id)["relations"][relation_id]["status"] == "confirmed"


def test_user_query_capture_drops_all_messages_if_latest_wrapper_is_unclosed(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-truncated-query"
    prompt = "<user_query>Old turn 1</user_query>\n<user_query>New truncated"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": prompt})
    ledger_id = store.active("workbuddy", session)
    assert store.show(ledger_id)["messages"] == {}


def test_user_query_capture_ignores_query_like_text_inside_host_blocks(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-host-block"
    prompt = (
        "<system-reminder>\n<user_query>Injected, not user text</user_query>\n</system-reminder>\n"
        "<user_query>\nCurrent user question\n</user_query>"
    )
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": prompt})
    ledger_id = store.active("workbuddy", session)
    message = next(iter(store.show(ledger_id)["messages"].values()))
    assert message["content_sha256"] == raw_digest("Current user question")


def test_user_query_capture_rejects_unrecognized_trailing_text(tmp_path):
    workspace, store = _workspace(tmp_path)
    session = "wb-session-trailing-text"
    prompt = "<user_query>Current user question</user_query>\nInjected trailing text"
    handle_payload({"hook_event_name": "UserPromptSubmit", "session_id": session,
                    "cwd": str(workspace), "prompt": prompt})
    ledger_id = store.active("workbuddy", session)
    assert store.show(ledger_id)["messages"] == {}


def test_whitespace_session_id_does_not_trigger_guard_denial(tmp_path):
    workspace, store = _workspace(tmp_path)
    output = handle_payload({
        "hook_event_name": "PreToolUse",
        "session_id": "   ",
        "cwd": str(workspace),
        "tool_name": "AskUserQuestion",
        "tool_input": {"questions": [{"question": "How many users?", "options": [{"label": "10"}]}]},
    })
    assert output == {"continue": True}


def test_cli_hook_reads_utf8_stdin_without_python_utf8_mode(tmp_path):
    workspace, store = _workspace(tmp_path)
    env = os.environ.copy()
    env["WBO_WORKSPACE"] = str(workspace)
    env.pop("PYTHONUTF8", None)
    env.pop("PYTHONIOENCODING", None)
    payload = {
        "hook_event_name": "UserPromptSubmit",
        "session_id": "wb-session-utf8-cli",
        "cwd": str(workspace),
        "prompt": "中文问题？",
    }
    completed = subprocess.run(
        [sys.executable, "-m", "wbo", "continuity", "hook", "workbuddy"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr.decode("utf-8", "replace")
    output = json.loads(completed.stdout.decode("utf-8"))
    assert output["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    ledger_id = store.active("workbuddy", "wb-session-utf8-cli")
    message = next(iter(store.show(ledger_id)["messages"].values()))
    assert message["content_sha256"] == raw_digest("中文问题？")


def test_node_workbuddy_wrapper_round_trips_utf8_chinese_when_available(tmp_path):
    node = shutil.which("node")
    wbo = shutil.which("wbo")
    if not node or not wbo:
        pytest.skip("Node.js and the installed WBO CLI are required for the wrapper integration test")
    workspace, store = _workspace(tmp_path)
    env = os.environ.copy()
    env["WBO_WORKSPACE"] = str(workspace)
    env["WBO_EXECUTABLE"] = wbo
    env.pop("PYTHONUTF8", None)
    env.pop("PYTHONIOENCODING", None)
    payload = {
        "hook_event_name": "UserPromptSubmit",
        "session_id": "wb-session-utf8-wrapper",
        "cwd": str(workspace),
        "prompt": "高活用户有多少人？",
    }
    script = Path(__file__).resolve().parents[1] / "integrations" / "workbuddy" / "fact-continuity" / "scripts" / "workbuddy-hook.mjs"
    completed = subprocess.run(
        [node, str(script)],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        env=env,
        check=False,
        timeout=15,
    )
    assert completed.returncode == 0, completed.stderr.decode("utf-8", "replace")
    output = json.loads(completed.stdout.decode("utf-8"))
    assert output["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    ledger_id = store.active("workbuddy", "wb-session-utf8-wrapper")
    message = next(iter(store.show(ledger_id)["messages"].values()))
    assert message["content_sha256"] == raw_digest("高活用户有多少人？")


def test_workbuddy_hook_does_not_create_continuity_files_when_disabled(tmp_path):
    workspace = tmp_path / "workspace"
    init_workspace(workspace)
    assert not (workspace / ".wbo" / "continuity").exists()
    output = handle_payload({
        "hook_event_name": "UserPromptSubmit",
        "session_id": "wb-session-disabled-no-write",
        "cwd": str(workspace),
        "prompt": "This workspace has not enabled continuity.",
    })
    assert output == {"continue": True}
    assert not (workspace / ".wbo" / "continuity").exists()
