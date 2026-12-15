#!/usr/bin/env python3
"""Optional Claude Code adapter. Convenience guardrail, not an OS security boundary."""
from __future__ import annotations
import hashlib, json, os, re, sys
from pathlib import Path

def emit(value):
    sys.stdout.write(json.dumps(value, ensure_ascii=False) + "\n")

def context(store, ledger, receipt=None):
    guide = (
        "WBO fact continuity is enabled. For consequential multi-turn numeric/cohort tasks, "
        "read wbo continuity show --ledger-id " + ledger + " in this workspace before asking for data. "
        "Record relevant sets, facts and candidate relations; reuse existing IDs. "
        "Never invent identity namespace, common universe, time window or membership snapshot. "
        "A matched quote proves provenance, not the extracted meaning. Unknown scope is not equality. "
        "Run continuity guard with the target expression before asking about known counts. "
        "Answer directly on answer; on conditional_answer preserve every listed assumption. "
        "Ask only the generated clarification if indispensable. Resolve target_mapping_required or "
        "ambiguous_mapping against the ledger first. Do not ask for known or computable counts. "
        "Use --ledger-id for each CLI call; see templates/continuity/agent-guide.md for JSON examples."
    )
    if receipt:
        guide += ("\nCurrent user message receipt: " + json.dumps(receipt, ensure_ascii=True) +
                  ". For hash-only evidence, supply the exact original message_text and quote; "
                  "do not reconstruct missing text or treat it as confirmed.")
    return guide + "\n\n" + store.brief(ledger)


def main():
    payload = {}
    try:
        payload=json.load(sys.stdin)
        if not isinstance(payload,dict): return 0
        from wbo.workspace import resolve_workspace
        from wbo.continuity_store import LedgerStore
        workspace=resolve_workspace(os.environ.get("WBO_WORKSPACE") or Path(payload.get("cwd") or os.getcwd()))
        store=LedgerStore(workspace)
        config=store.config()
        if not config["enabled"]: return 0
        event=payload.get("hook_event_name")
        session=payload.get("session_id")
        if not isinstance(session,str) or not session: return 0
        client="claude-code"
        if event=="SessionStart":
            state=store.start("Claude Code session",client,session)
            emit({"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":context(store,state["ledger_id"])}})
            return 0
        if event=="UserPromptSubmit":
            state=store.start("Claude Code session",client,session)
            ledger=state["ledger_id"]
            prompt=payload.get("prompt")
            receipt=None
            if isinstance(prompt,str) and prompt:
                receipt=store.capture(ledger,prompt,source_channel="host_prompt",
                                      full=config["capture_mode"]=="full")["object"]
            emit({"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":context(store,ledger,receipt)}})
            return 0
        ledger=store.active(client,session)
        if event=="PreToolUse" and payload.get("tool_name")=="AskUserQuestion":
            tool_input=payload.get("tool_input") or {}
            questions=tool_input.get("questions")
            if not isinstance(questions,list) or not questions or any(not isinstance(q,dict) or not isinstance(q.get("question"),str) or not q["question"].strip() for q in questions):
                raise ValueError("AskUserQuestion has no valid questions")
            state=store.show(ledger)
            from wbo.continuity_schema import decimal_value
            aliases=[a for s in state["sets"].values() if s["definition_status"]!="superseded" for a in [s["label"],*s.get("aliases",[])] if isinstance(a,str) and len(a)>1]
            counts={decimal_value(f["measure"]["value"]) for f in state["facts"].values() if f["measure"]["type"]=="cardinality" and f["state"] in ("active","disputed")}
            def has_anchor(question):
                numbers=re.findall(r"(?<![\d.])[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?![\d.])",question)
                return any(a.casefold() in question.casefold() for a in aliases) or any(decimal_value(n) in counts for n in numbers if len(n)<=100)
            anchored=[q for q in questions if has_anchor(q["question"])]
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
        if event=="MessageDisplay" and config["display_guard"]:
            mid=payload.get("message_id"); idx=payload.get("index"); delta=payload.get("delta",""); final=payload.get("final")
            if not isinstance(mid,str) or not re.fullmatch(r"[0-9a-fA-F-]{16,64}",mid) or type(idx) is not int or not isinstance(delta,str) or type(final) is not bool: return 0
            root=store.root/"display-buffer";root.mkdir(parents=True,exist_ok=True)
            path=root/(hashlib.sha256((session+mid).encode()).hexdigest()+".json")
            if idx==0: record={"next_index":0,"text":""}
            else:
                record=json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
                if record is None or record["next_index"]!=idx:
                    path.unlink(missing_ok=True);return 0
            record["text"]+=delta;record["next_index"]=idx+1
            if not final:
                from wbo.util import atomic_write_text
                atomic_write_text(path, json.dumps(record,ensure_ascii=False))
                emit({"hookSpecificOutput":{"hookEventName":"MessageDisplay","displayContent":""}})
                return 0
            path.unlink(missing_ok=True)
            check=store.answer_check(ledger,record["text"])
            display=("[WBO: numeric claim did not match the current fact ledger; display suppressed. Recheck the value and its conditions.]"
                     if check["decision"]=="mismatch" else record["text"])
            emit({"hookSpecificOutput":{"hookEventName":"MessageDisplay","displayContent":display}})
            return 0
        if event=="Stop" and not payload.get("stop_hook_active"):
            answer=payload.get("last_assistant_message")
            if isinstance(answer,str) and answer:
                check=store.answer_check(ledger,answer)
                if check["decision"]=="mismatch":
                    emit({"decision":"block","reason":"WBO numeric check found an unmatched value near a registered set label. Recheck the listed claims and preserve conditional assumptions: "+json.dumps(check.get("claims",[]),ensure_ascii=False)[:2500]})
            return 0
        return 0
    except Exception as exc:
        # AskUserQuestion is the only hard gate. Display and Stop remain fail-open.
        if isinstance(payload, dict) and payload.get("hook_event_name") == "PreToolUse" and payload.get("tool_name") == "AskUserQuestion":
            emit({"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny",
                  "permissionDecisionReason":"WBO could not validate this question: "+str(exc)[:1000]}})
            return 0
        sys.stderr.write("WBO continuity hook: "+str(exc)+"\n")
        return 0

if __name__=="__main__":
    raise SystemExit(main())
