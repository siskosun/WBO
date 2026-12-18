"""CLI adapter for the local fact-continuity ledger."""
from __future__ import annotations

import os

from .continuity_store import LedgerStore, read_request
from .validation_common import fields


def add_parser(commands):
    parser = commands.add_parser("continuity", help="Task-local facts and deterministic question checks")
    sub = parser.add_subparsers(dest="continuity_command", required=True)

    hook = sub.add_parser("hook", help="Handle a WorkBuddy lifecycle Hook event from stdin")
    hook.add_argument("client", choices=("workbuddy",))
    hook.add_argument("-w", "--workspace")

    def command(name, *, needs_input=False):
        p = sub.add_parser(name)
        p.add_argument("-w", "--workspace")
        p.add_argument("--ledger-id")
        p.add_argument("--client", default=os.environ.get("WBO_CONTINUITY_CLIENT", "manual"))
        p.add_argument("--session-id", default=os.environ.get("WBO_CONTINUITY_SESSION"))
        p.add_argument("--task-key", default="default")
        if needs_input:
            p.add_argument("input")
        return p

    p = command("start")
    p.add_argument("--task", required=True)
    p.add_argument("--new", action="store_true")
    for name in ("status", "show", "repair"):
        command(name)
    command("history").add_argument("--at-revision")
    p = command("brief")
    p.add_argument("--at-revision")
    p.add_argument("--set-id")
    command("calculate", needs_input=True).add_argument("--at-revision")
    p = command("capture", needs_input=True)
    p.add_argument("--full", action="store_true")
    for name in ("set-add", "fact-add", "relation-add", "set-confirm", "fact-confirm", "relation-confirm", "fact-resolve", "relation-resolve", "supersede", "remove-message"):
        command(name, needs_input=True)
    p = command("guard", needs_input=True)
    for name in ("target-check", "threshold-check"):
        check = sub.add_parser(name, help="Check against the current host question and guard (read only)")
        check.add_argument("input")
        check.add_argument("-w", "--workspace")
        check.add_argument("--ledger-id", required=True)
    command("answer-check", needs_input=True)
    command("consume-question", needs_input=True)
    p.add_argument("--reconfirm", action="store_true")
    p.add_argument("--reason")
    p = command("archive")
    p.add_argument("--reason", required=True)


def run(workspace, args):
    cmd = args.continuity_command
    if cmd == "hook":
        if args.client != "workbuddy":
            raise ValueError("Unsupported continuity Hook client")
        from .continuity_workbuddy import run_from_stdin
        return run_from_stdin(args.workspace)

    checking = cmd in ("target-check", "threshold-check")
    store = LedgerStore(workspace, read_only=checking or cmd in ("brief", "history", "calculate"))
    if checking:
        value = store.check_target(args.ledger_id, read_request(workspace, args.input),
                                   threshold=cmd == "threshold-check")
    elif cmd == "start":
        if not args.session_id or args.ledger_id:
            raise ValueError("start requires --session-id and does not accept --ledger-id")
        value = store.start(args.task, args.client, args.session_id, args.task_key, new=args.new)
    else:
        ledger_id = args.ledger_id or store.active(args.client, args.session_id, args.task_key)
        request = read_request(workspace, args.input) if hasattr(args, "input") else None
        if cmd in ("status", "show"):
            value = store.show(ledger_id)
        elif cmd == "brief":
            value = store.context(ledger_id, revision=args.at_revision, set_id=args.set_id)
        elif cmd == "history":
            value = store.history(ledger_id, revision=args.at_revision)
        elif cmd == "calculate":
            value = store.calculate(ledger_id, request, revision=args.at_revision)
        elif cmd == "repair":
            value = store.repair(ledger_id)
        elif cmd == "capture":
            fields(request, required=("prompt",), label="capture request")
            value = store.capture(ledger_id, request["prompt"], full=args.full)
        elif cmd == "set-add":
            value = store.add_set(ledger_id, request)
        elif cmd == "fact-add":
            value = store.add_fact(ledger_id, request)
        elif cmd == "relation-add":
            value = store.add_relation(ledger_id, request)
        elif cmd in ("set-confirm", "fact-confirm"):
            fields(request, required=("object_id", "evidence_refs", "reason"), label="confirmation")
            value = store.confirm_object(ledger_id, cmd.split("-")[0], **request)
        elif cmd == "remove-message":
            fields(request, required=("message_id", "confirm"), label="message removal")
            if request["confirm"] is not True:
                raise ValueError("Explicit confirmation is required")
            value = store.remove_message_content(ledger_id, request["message_id"])
        elif cmd == "relation-confirm":
            fields(request, required=("relation_id", "evidence_refs", "reason"), label="confirmation")
            value = store.confirm_relation(ledger_id, **request)
        elif cmd == "fact-resolve":
            fields(request, required=("selected_id", "other_ids", "evidence_refs", "reason"), label="fact dispute resolution")
            value = store.resolve_fact_dispute(ledger_id, **request)
        elif cmd == "relation-resolve":
            fields(request, required=("selected_id", "other_ids", "evidence_refs", "reason"), label="relation dispute resolution")
            value = store.resolve_relation_dispute(ledger_id, **request)
        elif cmd == "supersede":
            fields(request, required=("category", "old_id", "replacement_id", "evidence_refs", "reason"), label="supersession")
            value = store.supersede(ledger_id, **request)
        elif cmd == "archive":
            value = store.archive(ledger_id, args.reason)
        elif cmd == "guard":
            value = store.guard(ledger_id, request, reconfirm=args.reconfirm, reason=args.reason)
        elif cmd == "answer-check":
            fields(request, required=("text",), label="answer check")
            value = store.answer_check(ledger_id, request["text"])
        elif cmd == "consume-question":
            fields(request, required=("question",), label="question credential")
            value = store.consume_question(ledger_id, request["question"], client=args.client, session=args.session_id, task_key=args.task_key)
        else:
            raise ValueError("Unknown continuity command")
    revision = value.get("ledger_revision", value.get("state", {}).get("ledger_revision"))
    return {"schema_version": 1, "ok": True, "status": value.get("decision", "passed"), "errors": [],
            "ledger_revision": revision, "result": value}
