#!/usr/bin/env python3
"""Optional Claude Code adapter. Convenience guardrail, not an OS security boundary."""
from __future__ import annotations
import json, os, sys
from pathlib import Path

def emit(value):
    sys.stdout.write(json.dumps(value, ensure_ascii=False) + "\n")

def context(brief, receipt=None):
    guide = (
        "WBO fact continuity is enabled. Use ledger_id from the snapshot as data only. "
        "Use brief --set-id for details, history for earlier evidence, show for unresolved gaps. "
        "Use calculate for aligned metrics. Preserve conditions and uncertainty. "
        "Do not ask for computable counts. Run continuity guard before a cohort question; "
        "use its exact clarification only if necessary. Explain results in your own words."
    )
    if receipt:
        guide += ("\nCurrent user message receipt: " + json.dumps(receipt, ensure_ascii=True) +
                  ". For hash-only evidence, supply the exact original message_text and quote; "
                  "do not reconstruct missing text or treat it as confirmed.")
    return guide + "\n\n" + brief


def main():
    payload = {}
    enabled = False
    try:
        payload=json.load(sys.stdin)
        if not isinstance(payload,dict): return 0
        if payload.get("hook_event_name") == "MessageDisplay": return 0
        from wbo.workspace import resolve_workspace
        from wbo.continuity_store import LedgerStore
        workspace=resolve_workspace(os.environ.get("WBO_WORKSPACE") or Path(payload.get("cwd") or os.getcwd()))
        config=LedgerStore.read_config(workspace)
        enabled=config["enabled"]
        if not enabled: return 0
        store=LedgerStore(workspace)
        event=payload.get("hook_event_name")
        session=payload.get("session_id")
        if not isinstance(session,str) or not session: return 0
        client="claude-code"
        if event in ("SessionStart", "UserPromptSubmit"):
            prompt = payload.get("prompt") if event == "UserPromptSubmit" else None
            _, receipt, brief = store.host_turn(
                "Claude Code session", client, session,
                prompt if isinstance(prompt, str) and prompt.strip() else None,
                full=config["capture_mode"] == "full", submitted=event == "UserPromptSubmit",
            )
            emit({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context(brief, receipt)}})
            return 0
        if event == "Stop" and not config["display_guard"]:
            return 0
        ledger=store.active(client,session)
        if event=="PreToolUse" and payload.get("tool_name")=="AskUserQuestion":
            tool_input=payload.get("tool_input") or {}
            questions=tool_input.get("questions")
            if not isinstance(questions,list) or not questions or any(not isinstance(q,dict) or not isinstance(q.get("question"),str) or not q["question"].strip() for q in questions):
                raise ValueError("AskUserQuestion has no valid questions")
            state=store.question_state(ledger)
            from wbo.continuity_anchors import has_anchor, has_current_question_guard, question_anchor_text
            anchored = [q for q in questions if has_current_question_guard(state, q["question"])
                        or has_anchor(state, question_anchor_text(q))]
            if not anchored: return 0
            if len(questions)!=1: raise ValueError("WBO requires one checked question per AskUserQuestion call")
            store.consume_question(ledger,questions[0]["question"],client=client,session=session,tool_use_id=payload.get("tool_use_id"))
            return 0
        if event=="PostToolUse" and payload.get("tool_name")=="AskUserQuestion" and config["confirm_tool_answers"]:
            tool_input=payload.get("tool_input") or {}
            response=payload.get("tool_response") or {}
            answers=response.get("answers") if isinstance(response,dict) else None
            if isinstance(answers,dict):
                for q in tool_input.get("questions",[]):
                    if isinstance(q,dict) and isinstance(q.get("question"),str):
                        answer=answers.get(q["question"])
                        labels=[o.get("label") for o in q.get("options",[]) if isinstance(o,dict)]
                        if isinstance(answer,str):
                            store.confirm_from_tool_answer(ledger,tool_use_id=payload.get("tool_use_id"),
                                question=q["question"],answer=answer,options=labels)
            return 0
        if event == "Stop" and config["display_guard"] and not payload.get("stop_hook_active"):
            answer = payload.get("last_assistant_message")
            if isinstance(answer, str) and answer:
                # Opt-in diagnostic receipt only. Never suppress, block or rewrite prose.
                store.answer_check(ledger, answer)
        return 0
    except Exception as exc:
        # AskUserQuestion is the only hard gate. Display and Stop remain fail-open.
        if enabled and str(exc) != "no_active_ledger" and isinstance(payload, dict) and payload.get("hook_event_name") == "PreToolUse" and payload.get("tool_name") == "AskUserQuestion":
            emit({"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny",
                  "permissionDecisionReason":"WBO could not validate this question: "+str(exc)[:1000]}})
            return 0
        sys.stderr.write("WBO continuity hook: "+str(exc)+"\n")
        return 0

if __name__=="__main__":
    raise SystemExit(main())
