"""Local task ledger. An integrity/audit mechanism, not an OS security boundary."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import json
import os
import re
from .util import atomic_write_text, file_lock, safe_path, write_json
from .validation_common import fields, ident, text, source_locator
from .continuity_schema import (canonical, digest, raw_digest, decimal_value, validate_set,
                                validate_fact, validate_relation, expression, refs, fact_key, require_list)
from . import continuity_targets, continuity_views
from .source_registry import load_registry
from .continuity_anchors import named_sets, explicit_count_reference
from .continuity_sets import evaluate, derived_projection, check_answer
from .continuity_evidence import verify_table_cardinality

ZERO = "0" * 64
ID = re.compile(r"[0-9a-f]{32}")
MAX_INPUT = 2 * 1024 * 1024

def _id():
    return uuid4().hex

def _now():
    return datetime.now(timezone.utc).isoformat()

def _json(path):
    if path.stat().st_size > MAX_INPUT:
        raise ValueError("Input exceeds size limit")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Invalid JSON constant")))

def read_request(workspace, path):
    return _json(safe_path(workspace, path))

def _base_verification():
    return {"source_integrity": "not_checked", "locator": "not_checked",
            "calculation": "not_applicable", "execution": "not_applicable", "semantic": "not_assessed"}

def _replay(events):
    s = {"schema_version": 1, "ledger_id": events[0]["ledger_id"], "task": events[0]["payload"]["task"],
         "ledger_revision": events[-1]["event_sha256"], "archived": False, "sets": {}, "facts": {},
         "relations": {}, "messages": {}, "bindings": [], "guards": {}, "consumed": [], "tool_answers": {}, "answer_checks": []}
    for e in events[1:]:
        p, k = e["payload"], e["event_type"]
        if k == "session_bound":
            s["bindings"].append(p)
        elif k == "ledger_archived":
            s["archived"] = True
        elif k == "message_captured":
            s["messages"][p["message_id"]] = p
        elif k == "entity_set_declared":
            s["sets"][p["set_id"]] = p.copy()
        elif k == "fact_recorded":
            s["facts"][p["fact_id"]] = p.copy()
        elif k == "relation_asserted":
            s["relations"][p["relation_id"]] = p.copy()
        elif k in ("relation_confirmed", "entity_set_confirmed", "fact_confirmed"):
            collection, id_key, state_key, confirmed_state = {
                "relation_confirmed": ("relations", "relation_id", "status", "confirmed"),
                "entity_set_confirmed": ("sets", "set_id", "definition_status", "confirmed"),
                "fact_confirmed": ("facts", "fact_id", "assertion_status", "reported"),
            }[k]
            obj = s[collection][p[id_key]]
            origins = sorted(set(obj["origins"]) | set(p["evidence"]["origins"]))
            lineage = sorted(set(obj["provenance_refs"]) | set(p["evidence"]["provenance_refs"]))
            obj.update(p["evidence"])
            obj.update(origins=origins, provenance_refs=lineage)
            obj[state_key] = confirmed_state
        elif k == "entity_set_superseded":
            s["sets"][p["old_id"]]["definition_status"] = "superseded"
        elif k == "fact_superseded":
            s["facts"][p["old_id"]]["state"] = "superseded"
        elif k == "relation_superseded":
            s["relations"][p["old_id"]]["status"] = "superseded"
        elif k == "fact_dispute_resolved":
            for fid in p["other_ids"]:
                s["facts"][fid]["state"] = "superseded"
            obj = s["facts"][p["selected_id"]]
            origins = sorted(set(obj["origins"]) | set(p["evidence"]["origins"]))
            lineage = sorted(set(obj["provenance_refs"]) | set(p["evidence"]["provenance_refs"]))
            obj.update(p["evidence"])
            obj.update(origins=origins, provenance_refs=lineage, state="active", assertion_status="reported")
        elif k == "relation_disputed":
            s["relations"][p["relation_id"]]["status"] = "disputed"
        elif k == "relation_dispute_resolved":
            for rid in p["other_ids"]:
                s["relations"][rid]["status"] = "superseded"
            obj = s["relations"][p["selected_id"]]
            origins = sorted(set(obj["origins"]) | set(p["evidence"]["origins"]))
            lineage = sorted(set(obj["provenance_refs"]) | set(p["evidence"]["provenance_refs"]))
            obj.update(p["evidence"])
            obj.update(origins=origins, provenance_refs=lineage, status="confirmed")
        elif k == "guard_checked":
            s["guards"][p["guard_id"]] = {**p, "issued_revision": e["event_sha256"]}
        elif k == "credential_consumed":
            s["consumed"].append(p["guard_id"])
            s["guards"][p["guard_id"]]["consumption"] = {**p, "consumed_revision": e["event_sha256"]}
        elif k == "tool_answer_observed":
            s["tool_answers"][p["tool_use_id"]] = p
        elif k == "message_content_removed":
            for mid in p["message_ids"]:
                s["messages"][mid]["capture_mode"] = "unavailable"
        elif k == "answer_checked":
            s["answer_checks"].append(p)
        elif k == "reconfirm_authorized":
            pass
        else:
            raise ValueError("Unknown ledger event: " + k)
    groups = {}
    for f in s["facts"].values():
        if f["state"] == "active":
            groups.setdefault(fact_key(f), []).append(f)
    for group in groups.values():
        if len({decimal_value(f["measure"]["value"]) for f in group if f["measure"]["exactness"] == "exact"}) > 1:
            for f in group:
                f["state"] = "disputed"
                f["verification"] = {**f["verification"], "semantic": "disputed"}
    return s

class LedgerStore:
    def __init__(self, workspace, *, read_only=False):
        self.workspace = Path(workspace).resolve()
        self.root = safe_path(self.workspace, ".wbo/continuity")
        self.lock = safe_path(self.root, "index")
        self.read_only = read_only
        if not read_only:
            self.root.mkdir(parents=True, exist_ok=True)
        with self.locked():
            identity = safe_path(self.root, "workspace.json")
            if not read_only and not identity.exists():
                write_json(identity, {"schema_version": 1, "workspace_id": _id()})
            self.workspace_id = _json(identity).get("workspace_id")
            if not isinstance(self.workspace_id, str) or not ID.fullmatch(self.workspace_id):
                raise ValueError("Invalid continuity workspace identity")

    @staticmethod
    def read_config(workspace):
        root = safe_path(Path(workspace).resolve(), ".wbo/continuity")
        path = safe_path(root, "config.json")
        config = {"enabled": False, "capture_mode": "hash_only", "display_guard": False,
                  "confirm_tool_answers": False}
        if path.exists():
            settings = _json(path)
            fields(settings, optional=tuple(config), label="continuity configuration")
            config.update(settings)
        if config["capture_mode"] not in ("hash_only", "full") or any(
            type(config[k]) is not bool for k in ("enabled", "display_guard", "confirm_tool_answers")
        ):
            raise ValueError("Invalid continuity configuration")
        return config

    def config(self):
        return self.read_config(self.workspace)

    def locked(self, *, write=False):
        if write and self.read_only:
            raise ValueError("Read-only ledger store")
        return file_lock(self.lock, read_only=self.read_only)

    def _directory(self, ledger_id):
        if not isinstance(ledger_id, str) or not ID.fullmatch(ledger_id):
            raise ValueError("Invalid ledger_id")
        return safe_path(self.root, ledger_id)

    def _events(self, ledger_id, *, header=False):
        path = safe_path(self._directory(ledger_id), "events.jsonl")
        if not path.is_file():
            raise ValueError("Unknown ledger")
        previous = ZERO
        events = []
        with path.open("rb") as handle:
            for seq, raw in enumerate(handle, 1):
                line = raw.decode("utf-8")
                if not line.endswith("\n"):
                    raise ValueError("Incomplete event record; recover from a verified backup")
                e = json.loads(line)
                h = e.pop("event_sha256")
                if (e.get("schema_version") != 1 or e.get("workspace_id") != self.workspace_id or e.get("ledger_id") != ledger_id or e.get("seq") != seq
                    or e.get("prev_sha256") != previous or digest(e) != h):
                    raise ValueError("Event chain integrity check failed")
                e["event_sha256"] = h
                events.append(e)
                previous = h
                if header and seq == 2:
                    break
        if not events or events[0]["event_type"] != "ledger_created":
            raise ValueError("Invalid ledger creation event")
        return events

    def _append(self, ledger_id, events, kind, payload):
        event = {"schema_version": 1, "event_id": _id(), "ledger_id": ledger_id,
                 "seq": len(events)+1, "at": _now(), "event_type": kind, "payload": payload,
                 "workspace_id": self.workspace_id, "actor": "local_wbo",
                 "prev_sha256": events[-1]["event_sha256"] if events else ZERO}
        event["event_sha256"] = digest(event)
        path = safe_path(self._directory(ledger_id), "events.jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(canonical(event) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        events.append(event)
        return event

    @staticmethod
    def _binding(client, session, task_key):
        return [text(client, "client"), text(session, "session"), text(task_key, "task_key")]

    @staticmethod
    def _latest(states):
        latest = {}
        for state in states:
            for b in state["bindings"]:
                key = tuple(b["key"])
                if key not in latest or latest[key]["order"] < b["order"]:
                    latest[key] = {"key": list(key), "order": b["order"], "ledger_id": state["ledger_id"], "archived": state["archived"]}
        return latest

    def _inventory(self):
        return sorted(p.name for p in self.root.iterdir() if ID.fullmatch(p.name))

    def _save_bindings(self, latest):
        # The index is a disposable projection. Only creation changes binding
        # order. An archive must never reactivate a previous session.
        data = {"schema_version": 1, "workspace_id": self.workspace_id,
                "ledger_ids": self._inventory(),
                "bindings": sorted(latest.values(), key=lambda row: row["order"])}
        write_json(safe_path(self.root, "index.json"), dict(data, checksum=digest(data)))

    def _bindings(self, *, refresh=False):
        ids = self._inventory()
        path = safe_path(self.root, "index.json")
        reserved = {}
        try:
            data = _json(path)
            checksum = data.pop("checksum", None) if isinstance(data, dict) else None
            if (checksum and checksum == digest(data) and data["workspace_id"] == self.workspace_id
                    and data["schema_version"] == 1):
                cached = {tuple(row["key"]): row for row in data["bindings"]}
                if data["ledger_ids"] == ids:
                    return cached
                # A removed ledger reserves only its own key. Do not fall back
                # to an older session or disable unrelated sessions.
                present = set(ids)
                reserved = {key: row for key, row in cached.items() if row["ledger_id"] not in present}
                if present.issubset(data["ledger_ids"]):
                    return cached
        except (OSError, ValueError, KeyError, TypeError):
            pass
        # Old, missing or incomplete projection. Session bindings are immutable
        # and always event #2. Validate the prefix independently of later damage.
        states = []
        for lid in ids:
            events = self._events(lid, header=True)
            if len(events) != 2 or events[1]["event_type"] != "session_bound":
                raise ValueError("Invalid session binding")
            states.append(_replay(events))
        latest = self._latest(states)
        for key, row in reserved.items():
            if key not in latest or latest[key]["order"] < row["order"]:
                latest[key] = row
        if not refresh:
            # Read-only lookups only need the binding. The caller checks the
            # selected chain for archive and integrity before returning it.
            return latest
        for row in latest.values():
            try:
                events = self._events(row["ledger_id"])
                row["archived"] = any(e["event_type"] == "ledger_archived" for e in events)
            except (ValueError, KeyError, OSError, TypeError):
                # Keep this key reserved. Access still has to verify its full chain.
                row["archived"] = False
        if not self.read_only:
            self._save_bindings(latest)
        return latest

    def _active_id(self, key, state=None):
        row = self._bindings().get(tuple(key))
        if not row:
            return None
        if state is None:
            state = _replay(self._events(row["ledger_id"]))
        if state["ledger_id"] != row["ledger_id"] or state["archived"]:
            return None
        if not any(b["key"] == list(key) and b["order"] == row["order"] for b in state["bindings"]):
            raise ValueError("Session binding mismatch")
        return row["ledger_id"]

    def _session_events(self, task, key, new=False):
        """Resolve the index hint against the selected event chain under lock."""
        latest = self._bindings(refresh=True)
        active = latest.get(tuple(key))
        if active and not new:
            events = self._events(active["ledger_id"])
            if (len(events) < 2 or events[1]["event_type"] != "session_bound"
                    or events[1]["payload"]["key"] != key
                    or events[1]["payload"]["order"] != active["order"]):
                raise ValueError("Session binding mismatch")
            if not any(e["event_type"] == "ledger_archived" for e in events):
                return events
        order = max((row["order"] for row in latest.values()), default=0) + 1
        ledger_id = _id()
        events = []
        self._append(ledger_id, events, "ledger_created", {"task": task, "workspace_id": self.workspace_id})
        self._append(ledger_id, events, "session_bound", {"key": key, "order": order})
        latest[tuple(key)] = dict(key=key, order=order, ledger_id=ledger_id, archived=False)
        self._save_bindings(latest)
        return events

    def start(self, task, client, session, task_key="default", *, new=False):
        key = self._binding(client, session, task_key)
        text(task, "task")
        with self.locked(write=True):
            return self._project(self._session_events(task, key, new))

    def host_turn(self, task, client, session, prompt=None, *, full=False, submitted=False):
        """Capture and render one coherent revision, with one evidence validation."""
        key = self._binding(client, session, "default")
        text(task, "task")
        with self.locked(write=True):
            events = self._session_events(task, key)
            lid = events[0]["ledger_id"]
            receipt = None
            if prompt is not None and (not submitted or len(prompt.encode("utf-8")) <= MAX_INPUT):
                receipt = self._message(lid, prompt, full, "host_prompt")
                self._append(lid, events, "message_captured", receipt)
            elif submitted and len(events) > 2:
                # A new turn with no extractable text must retire the old
                # receipt and credentials. No wrapper text or digest is stored.
                self._append(lid, events, "message_captured", {
                    "message_id": _id(), "source_channel": "host_prompt",
                    "capture_mode": "unavailable", "content_sha256": ZERO})
            return lid, receipt, self._project(events, brief_only=True)

    def active(self, client, session, task_key="default"):
        key = self._binding(client, session, task_key)
        with self.locked():
            active = self._active_id(key)
            if not active:
                raise ValueError("no_active_ledger")
            return active

    def _evidence(self, s, items, *, expected=None):
        # A captured quote establishes provenance, not semantic entailment.
        refs_out, origins, levels, verified, stored = [], [], [], [], []
        for item in require_list(items, "evidence_refs"):
            if not isinstance(item, dict):
                raise ValueError("Invalid evidence reference")
            k = item.get("kind")
            verification = _base_verification()
            entry = dict(item)
            if k == "session_message":
                fields(item, required=("kind", "message_id", "quote"), optional=("message_text",), label="message evidence")
                m = s["messages"].get(item["message_id"])
                if m is None:
                    raise ValueError("Unknown captured message")
                quote = text(item["quote"], "quote")
                raw = None
                if m["capture_mode"] == "full":
                    raw = safe_path(self._directory(s["ledger_id"]), "messages/" + m["content_sha256"] + ".txt").read_bytes().decode("utf-8")
                elif m["capture_mode"] == "hash_only" and "message_text" in item:
                    raw = text(item["message_text"], "message_text")
                if raw is not None and (raw_digest(raw) != m["content_sha256"] or quote not in raw):
                    raise ValueError("Message quote/hash mismatch")
                entry = {"kind": k, "message_id": item["message_id"], "quote_sha256": raw_digest(quote)}
                if raw is not None and m.get("source_channel") == "host_prompt":
                    verification.update(source_integrity="hash_verified", locator="locator_verified")
                    origin = "session_prompt"
                    entry.update(proof=m["capture_mode"], quote_start=raw.index(quote), quote_length=len(quote))
                    if self._supports_assertion(s, expected, quote):
                        verified.append(True)
                else:
                    origin = "model_recounted"
                refs_out.append(item["message_id"])
            elif k == "registered_source":
                fields(item, required=("kind", "source_id", "version", "locator"), label="source evidence")
                checked = source_locator(self.workspace, item["source_id"], item["version"], item["locator"])
                verification.update(source_integrity="source_pinned", locator="locator_verified")
                origin = "registered_source"
                if self._supports_assertion(s, expected, item["locator"].get("quote", "")):
                    verified.append(True)
                entry = dict(item, version=item["version"].lower())
                refs_out.append(checked["source_id"]+"@"+checked["version"])
            elif k == "table_cardinality":
                if expected is None or expected.get("assert") != "fact":
                    raise ValueError("table_cardinality evidence can only support a fact")
                checked = verify_table_cardinality(self.workspace, item, expected, s["sets"][expected["set_id"]])
                verification.update(source_integrity="source_pinned", locator="not_applicable",
                                    calculation="deterministic_recomputed")
                origin = "registered_source"
                verified.append(True)
                refs_out.extend(checked["provenance_refs"])
                entry = {"kind":"table_cardinality", **item, "source": dict(item["source"], version=item["source"]["version"].lower()),
                         "verified_lineage":checked["lineage"]}
            elif k in ("model_inference", "model_recounted", "tool_result"):
                fields(item, required=("kind",), optional=("description",), label="unverified evidence")
                origin = k
                refs_out.append(digest(item))
            else:
                raise ValueError("Unsupported evidence kind")
            stored.append(entry)
            origins.append(origin)
            levels.append(verification)
        from .continuity_schema import trust_floor
        if not origins:
            origins = ["model_inference"]
        verification = trust_floor([{"verification": v} for v in levels]) if levels else _base_verification()
        return {"origin": origins[0], "origins": sorted(set(origins)), "provenance_refs": sorted(set(refs_out)),
                "verification": verification, "evidence_refs": stored}, bool(verified)

    @staticmethod
    def _supports_assertion(state, expected, quote):
        # A matching quote proves provenance, not the meaning of free prose.
        return expected is not None and isinstance(quote, str) and quote == canonical(expected)

    @staticmethod
    def _assertion(value, category):
        omitted = {"evidence_refs", "aliases", "cohort_ref", "origin", "origins", "provenance_refs", "verification",
                   "set_id", "fact_id", "relation_id", "state", "status", "definition_status", "assertion_status"}
        if category == "fact":
            omitted.remove("set_id")
        return {"assert": category, **{k: v for k, v in value.items() if k not in omitted}}

    def _revalidate(self, state, *, historical=False):
        latest = None
        for collection, status in (("sets", "definition_status"), ("facts", "state"), ("relations", "status")):
            for obj in state[collection].values():
                if obj[status] in ("superseded", "disputed"):
                    continue
                for e in obj.get("evidence_refs", []):
                    try:
                        # Pin integrity and current eligibility are distinct.
                        # Historical reads still check bytes, quotes and lineage.
                        if not historical and e["kind"] in ("registered_source", "table_cardinality"):
                            if latest is None:
                                latest = {r["source_id"]: r["latest_version"].lower()
                                          for r in load_registry(self.workspace)["sources"]}
                            source = e.get("source", e)
                            if latest.get(source["source_id"]) != source["version"].lower():
                                raise ValueError("Source version no longer current")
                        if e["kind"] == "registered_source":
                            source_locator(self.workspace, e["source_id"], e["version"], e["locator"])
                        elif e["kind"] == "table_cardinality":
                            current = verify_table_cardinality(self.workspace, {k:v for k,v in e.items() if k != "verified_lineage"}, self._assertion(obj, "fact"), state["sets"][obj["set_id"]])
                            if current["lineage"] != e["verified_lineage"]:
                                raise ValueError("Registered numeric evidence lineage changed")
                        elif e["kind"] == "session_message" and e.get("proof"):
                            m = state["messages"][e["message_id"]]
                            if m["capture_mode"] == "unavailable":
                                raise ValueError("Message unavailable")
                            if e["proof"] == "full":
                                raw = safe_path(self._directory(state["ledger_id"]), "messages/"+m["content_sha256"]+".txt").read_bytes().decode("utf-8")
                                part = raw[e["quote_start"]:e["quote_start"]+e["quote_length"]]
                                if raw_digest(raw) != m["content_sha256"] or raw_digest(part) != e["quote_sha256"]:
                                    raise ValueError("Message integrity mismatch")
                    except (OSError, ValueError, KeyError):
                        obj[status] = "disputed"
                        obj["verification"] = {**obj["verification"], "semantic": "disputed"}
                        break
                # Retain historical events but downgrade legacy token-only
                # promotions if they lack qualifying assertion evidence.
                if collection == "facts" and obj["state"] == "active" and obj.get("assertion_status") == "reported":
                    expected = canonical(self._assertion(obj, "fact"))
                    if not any(
                        e["kind"] == "table_cardinality"
                        or (e["kind"] == "registered_source" and e.get("locator", {}).get("quote") == expected)
                        or (e["kind"] == "session_message" and e.get("proof")
                            and e.get("quote_sha256") == raw_digest(expected))
                        for e in obj.get("evidence_refs", [])
                    ):
                        obj["assertion_status"] = "unverified"
        return state

    def _project(self, events, *, brief_only=False):
        s = self._revalidate(_replay(events))
        s["derived"] = derived_projection(s)
        directory = self._directory(s["ledger_id"])
        brief = continuity_views.render(self, s)
        write_json(safe_path(directory, "state.json"), s)
        atomic_write_text(safe_path(directory, "brief.md"), brief)
        return brief if brief_only else s

    def question_state(self, ledger_id):
        """Read just the validated inputs used to recognize a tool question."""
        with self.locked():
            return self._snapshot(ledger_id, None)

    def show(self, ledger_id):
        with self.locked():
            if self.read_only:
                state = self._snapshot(ledger_id, None)
                state["derived"] = derived_projection(state)
                return state
            return self._project(self._events(ledger_id))

    def history(self, ledger_id, *, revision=None):
        with self.locked():
            if revision is not None:
                state = self._snapshot(ledger_id, revision)
                return continuity_views.audit(self, state)
            events = self._events(ledger_id)
            revisions = []
            for event in events:
                row = {k: event[k] for k in ("seq", "at", "event_type", "event_sha256")}
                # Link the change to the objects, without returning prompts, reasons or credentials.
                for key in ("set_id", "fact_id", "relation_id", "old_id", "replacement_id",
                            "selected_id", "other_ids", "metric_id"):
                    if key in event["payload"]:
                        row[key] = event["payload"][key]
                revisions.append(row)
            return {"ledger_id": ledger_id, "ledger_revision": events[-1]["event_sha256"],
                    "revisions": revisions}

    def _snapshot(self, ledger_id, revision):
        # Verify the entire chain even when reading a prefix. Erasure applies retroactively.
        events = self._events(ledger_id)
        end = len(events)
        if revision is not None:
            end = next((e["seq"] for e in events if e["event_sha256"] == revision), None)
            if end is None:
                raise ValueError("Unknown ledger revision")
        state = _replay(events[:end])
        for event in events[end:]:
            if event["event_type"] == "message_content_removed":
                for mid in event["payload"]["message_ids"]:
                    if mid in state["messages"]:
                        state["messages"][mid]["capture_mode"] = "unavailable"
        return self._revalidate(state, historical=revision is not None)

    def context(self, ledger_id, *, revision=None, set_id=None):
        with self.locked():
            state = self._snapshot(ledger_id, revision)
            state["derived"] = derived_projection(state)
            return {"ledger_id": ledger_id, "ledger_revision": state["ledger_revision"],
                    "brief": continuity_views.render(self, state, revision is not None, set_id)}

    def brief(self, ledger_id, *, revision=None, set_id=None):
        return self.context(ledger_id, revision=revision, set_id=set_id)["brief"]

    def calculate(self, ledger_id, request, *, revision=None):
        with self.locked():
            state = self._snapshot(ledger_id, revision)
            return continuity_views.calculate(self, state, revision is not None, request)

    def repair(self, ledger_id):
        with self.locked(write=True):
            state = self._project(self._events(ledger_id))
            self._bindings(refresh=True)
            return state

    def _write(self, ledger_id, action, payload):
        with self.locked(write=True):
            events = self._events(ledger_id)
            s = self._revalidate(_replay(events))
            if s["archived"]:
                raise ValueError("Ledger is archived")
            k, p = action(s, payload)
            self._append(ledger_id, events, k, p)
            state = self._project(events)
            if k == "ledger_archived":
                latest = self._bindings(refresh=True)
                for row in latest.values():
                    if row["ledger_id"] == ledger_id:
                        row["archived"] = True
                self._save_bindings(latest)
            return {"object": p, "state": state}

    def _message(self, ledger_id, prompt, full, source_channel):
        text(prompt, "prompt")
        if source_channel not in ("manual", "host_prompt"):
            raise ValueError("Unknown capture channel")
        if full and self.config()["capture_mode"] != "full":
            raise ValueError("Full prompt storage requires explicit workspace opt-in")
        if len(prompt.encode("utf-8")) > MAX_INPUT:
            raise ValueError("Message too large")
        h = raw_digest(prompt)
        mode = "full" if full else "hash_only"
        if full:
            path = safe_path(self._directory(ledger_id), "messages/"+h+".txt")
            path.parent.mkdir(parents=True, exist_ok=True)
            # Preserve the exact original bytes, including CRLF.
            if path.exists() and raw_digest(path.read_bytes().decode("utf-8")) != h:
                raise ValueError("Message storage integrity mismatch")
            if not path.exists():
                atomic_write_text(path, prompt)
        return {"message_id": _id(), "content_sha256": h, "capture_mode": mode, "source_channel": source_channel}

    def capture(self, ledger_id, prompt, *, full=False, source_channel="manual"):
        def action(s, _):
            return "message_captured", self._message(ledger_id, prompt, full, source_channel)
        return self._write(ledger_id, action, None)

    def add_set(self, ledger_id, value):
        value = validate_set(value)
        def action(s, v):
            evidence, confirmed = self._evidence(s, v.get("evidence_refs", []), expected=self._assertion(v, "set"))
            return "entity_set_declared", {**v, **evidence, "set_id": _id(), "definition_status": "confirmed" if confirmed else "assumption"}
        return self._write(ledger_id, action, value)

    def add_fact(self, ledger_id, value):
        value = validate_fact(value)
        def action(s, v):
            if v["set_id"] not in s["sets"] or s["sets"][v["set_id"]]["definition_status"] == "superseded":
                raise ValueError("Unknown or superseded set")
            evidence, verified = self._evidence(s, v.get("evidence_refs", []), expected=self._assertion(v, "fact"))
            return "fact_recorded", {**v, **evidence, "fact_id": _id(), "state": "active",
                                     "assertion_status": "reported" if verified else "unverified"}
        return self._write(ledger_id, action, value)

    def add_relation(self, ledger_id, value):
        value = validate_relation(value)
        def action(s, v):
            ids = {v["left_set_id"]} | (refs(v["right_expression"]) if "right_expression" in v else {v["right_set_id"]})
            if not ids <= set(s["sets"]):
                raise ValueError("Unknown relation set")
            evidence, confirmed = self._evidence(s, v.get("evidence_refs", []), expected=self._assertion(v, "relation"))
            return "relation_asserted", {**v, **evidence, "relation_id": _id(), "status": "confirmed" if confirmed else "assumption"}
        return self._write(ledger_id, action, value)

    def confirm_object(self, ledger_id, category, object_id, evidence_refs, reason):
        text(reason, "reason")
        collection, id_key, status_key, event_type = {
            "set": ("sets", "set_id", "definition_status", "entity_set_confirmed"),
            "fact": ("facts", "fact_id", "state", "fact_confirmed"),
        }[category]
        def action(s, _):
            obj = s[collection].get(object_id)
            if not obj or obj[status_key] in ("superseded", "disputed"):
                raise ValueError("Unknown or inactive object")
            evidence, verified = self._evidence(s, evidence_refs, expected=self._assertion(obj, category))
            if not verified:
                raise ValueError("Confirmation requires evidence matching the assertion")
            return event_type, {id_key: object_id, "evidence": evidence, "reason": reason}
        return self._write(ledger_id, action, None)

    def confirm_relation(self, ledger_id, relation_id, evidence_refs, reason):
        text(reason, "reason")
        def action(s, _):
            r = s["relations"].get(relation_id)
            if not r or r["status"] != "assumption":
                raise ValueError("Only an assumption can be confirmed")
            evidence, confirmed = self._evidence(s, evidence_refs, expected=self._assertion(r, "relation"))
            if not confirmed:
                raise ValueError("Confirmation requires a matched explicit structured assertion")
            return "relation_confirmed", {"relation_id": relation_id, "evidence": evidence, "reason": reason}
        return self._write(ledger_id, action, None)

    def supersede(self, ledger_id, category, old_id, replacement_id, evidence_refs, reason):
        text(reason, "reason")
        collection, status = {"set": ("sets", "definition_status"), "fact": ("facts", "state"), "relation": ("relations", "status")}[category]
        def action(s, _):
            a, b = s[collection].get(old_id), s[collection].get(replacement_id)
            if not a or not b or old_id == replacement_id or a[status] == "superseded" or b[status] == "superseded":
                raise ValueError("Invalid supersession")
            if category == "fact" and (fact_key(a) != fact_key(b) or b.get("assertion_status") != "reported"):
                raise ValueError("Replacement must have the same observation key and verified assertion evidence")
            if category == "set" and b["definition_status"] != "confirmed":
                raise ValueError("Replacement set definition must be confirmed")
            if category == "relation" and b["status"] != "confirmed":
                raise ValueError("Replacement relation must be confirmed")
            expected = {"assert": "supersede", "category": category, "old_id": old_id, "replacement_id": replacement_id}
            evidence, confirmed = self._evidence(s, evidence_refs, expected=expected)
            if not confirmed:
                raise ValueError("Supersession requires new matched explicit evidence")
            if not set(evidence["provenance_refs"]) - set(a["provenance_refs"]):
                raise ValueError("Supersession requires new evidence")
            event = {"set": "entity_set_superseded", "fact": "fact_superseded", "relation": "relation_superseded"}[category]
            return event, {"old_id": old_id, "replacement_id": replacement_id, "evidence": evidence, "reason": reason}
        return self._write(ledger_id, action, None)

    def remove_message_content(self, ledger_id, message_id):
        with self.locked(write=True):
            events = self._events(ledger_id)
            s = _replay(events)
            if s["archived"]:
                raise ValueError("Ledger is archived")
            m = s["messages"].get(message_id)
            if not m or m["capture_mode"] != "full":
                raise ValueError("Message has no stored body")
            h = m["content_sha256"]
            mids = sorted(mid for mid, record in s["messages"].items() if record["content_sha256"] == h and record["capture_mode"] == "full")
            self._append(ledger_id, events, "message_content_removed", {"message_ids": mids, "content_sha256": h})
            safe_path(self._directory(ledger_id), "messages/"+h+".txt").unlink(missing_ok=True)
            return self._project(events)

    def resolve_fact_dispute(self, ledger_id, selected_id, other_ids, evidence_refs, reason):
        text(reason, "reason")
        if not isinstance(other_ids, list) or not other_ids or selected_id in other_ids:
            raise ValueError("Resolution requires other conflicting fact IDs")
        def action(s, _):
            selected = s["facts"].get(selected_id)
            others = [s["facts"].get(x) for x in other_ids]
            if not selected or not all(others) or any(fact_key(x) != fact_key(selected) for x in others):
                raise ValueError("All facts must share the same observation key")
            evidence, verified = self._evidence(s, evidence_refs, expected=self._assertion(selected, "fact"))
            if not verified:
                raise ValueError("Resolution requires new evidence matching the selected fact")
            if not set(evidence["provenance_refs"]) - set(selected["provenance_refs"]):
                raise ValueError("Resolution requires new provenance")
            return "fact_dispute_resolved", {"selected_id":selected_id,"other_ids":other_ids,"evidence":evidence,"reason":reason}
        return self._write(ledger_id, action, None)

    def resolve_relation_dispute(self, ledger_id, selected_id, other_ids, evidence_refs, reason):
        text(reason, "reason")
        if not isinstance(other_ids, list) or not other_ids or selected_id in other_ids:
            raise ValueError("Resolution requires other conflicting relation IDs")
        def action(s, _):
            selected = s["relations"].get(selected_id)
            others = [s["relations"].get(x) for x in other_ids]
            if not selected or not all(others):
                raise ValueError("Unknown relation")
            evidence, verified = self._evidence(s, evidence_refs, expected=self._assertion(selected, "relation"))
            if not verified:
                raise ValueError("Resolution requires new evidence matching the selected relation")
            if not set(evidence["provenance_refs"]) - set(selected["provenance_refs"]):
                raise ValueError("Resolution requires new provenance")
            return "relation_dispute_resolved", {"selected_id":selected_id,"other_ids":other_ids,"evidence":evidence,"reason":reason}
        return self._write(ledger_id, action, None)

    def archive(self, ledger_id, reason):
        return self._write(ledger_id, lambda s, p: ("ledger_archived", {"reason": text(reason, "reason")}), None)

    @staticmethod
    def _evidence_snapshot(state):
        return digest({k: state[k] for k in ("sets", "facts", "relations")})

    @staticmethod
    def _named_mapping(s, question, involved, result):
        mentioned = named_sets(s, question)
        unmapped = mentioned - involved
        if unmapped:
            return {"decision": "ambiguous_mapping" if len(unmapped) > 1 else "target_mapping_required",
                    "candidate_set_ids": sorted(unmapped), "code": "unmapped_named_set"}
        # An unnamed cohort cannot be identified by matching its size to a stored value.
        if not mentioned and explicit_count_reference(question):
            return {"decision": "target_mapping_required", "candidate_set_ids": [],
                    "code": "name_the_cohort"}
        return result

    def _host_problem(self, state, mid, question):
        messages = state["messages"]
        latest = next((key for key in reversed(messages)
                       if messages[key].get("source_channel") == "host_prompt"), None)
        if latest != mid:
            return "host_message_required"
        m = messages[mid]
        if m["content_sha256"] != raw_digest(question):
            return "host_question_mismatch"
        if m["capture_mode"] == "full":
            path = safe_path(self._directory(state["ledger_id"]), "messages/" + m["content_sha256"] + ".txt")
            try:
                if path.read_bytes() != question.encode("utf-8"):
                    return "host_message_unavailable"
            except OSError:
                return "host_message_unavailable"
        elif m["capture_mode"] != "hash_only":
            return "host_message_unavailable"
        return None

    def check_target(self, ledger_id, request, *, threshold=False):
        """Read the event log under its lock without updating indexes, projections or receipts."""
        target = continuity_targets.validate_request(request, threshold)
        with self.locked():
            events = self._events(ledger_id)
            state = self._revalidate(_replay(events))
            revision = state["ledger_revision"]
            guard = state["guards"].get(request["guard_id"])
            problem = None
            if state["archived"]:
                problem = "archived"
            elif not guard:
                problem = "unknown_guard"
            elif guard["guard_id"] in state["consumed"]:
                problem = "consumed_guard"
            elif revision != request["expected_ledger_revision"] or revision != guard["issued_revision"]:
                problem = "stale_guard"
            elif events[-2]["event_type"] == "reconfirm_authorized":
                problem = "reconfirmation"
            elif guard["request_hash"] != raw_digest(request["question_text"]):
                problem = "question_hash_mismatch"
            elif guard["target_hash"] != digest(target):
                problem = "target_hash_mismatch"
            elif guard["evidence_snapshot"] != self._evidence_snapshot(state):
                problem = "evidence_changed"
            elif not state["bindings"] or self._active_id(state["bindings"][-1]["key"], state) != ledger_id:
                problem = "inactive_binding"
            else:
                problem = self._host_problem(state, request["source_message_id"], request["question_text"])
            if problem:
                result = {"decision": "not_assessed", "code": problem}
            else:
                result = continuity_targets.check(state, guard, target, request, threshold, self._assertion)
            return {**result, "ledger_id": ledger_id, "ledger_revision": revision, "guard_id": request["guard_id"]}

    def guard(self, ledger_id, request, *, reconfirm=False, reason=None):
        fields(request, required=("question_text", "target_expression"), optional=("source_message_id",), label="guard request")
        question = text(request["question_text"], "question_text")
        target = expression(request["target_expression"], cardinality=True)
        with self.locked(write=True):
            events = self._events(ledger_id)
            s = self._revalidate(_replay(events))
            if s["archived"]:
                raise ValueError("Ledger is archived")
            result = evaluate(s, target)
            involved = refs(target) | set(result.get("used_set_ids", []))
            if "source_message_id" in request:
                mid = text(request["source_message_id"], "source_message_id")
                problem = self._host_problem(s, mid, question)
                if not problem:
                    problem = continuity_targets.bind_slots(s, question, target, involved)
                if problem:
                    result = {"decision": "target_mapping_required", "code": problem}
            else:
                result = self._named_mapping(s, question, involved, result)
            if reconfirm:
                if not reason or result["decision"] not in ("answer", "conditional_answer", "clarify"):
                    raise ValueError("Reconfirmation requires a reason and a valid target")
                self._append(ledger_id, events, "reconfirm_authorized", {"question_hash": raw_digest(question), "reason": text(reason, "reason")})
                if result["decision"] == "answer":
                    result = {**result, "decision": "reconfirm", "clarification_question": question}
            generated = result.get("clarification_question")
            # Only generated question text can be displayed with this credential.
            guard_id = _id()
            payload = {"guard_id": guard_id, "checked_revision": s["ledger_revision"],
                       "target_hash": digest(target), "request_hash": raw_digest(question),
                       "question_hash": raw_digest(generated) if generated else None,
                       "decision": result["decision"], "dependency_ids": sorted(involved),
                       "evidence_snapshot": self._evidence_snapshot(s),
                       "relation_ids": result.get("unconfirmed_relations", [])}
            event = self._append(ledger_id, events, "guard_checked", payload)
            self._project(events)
            return {**result, "guard_id": guard_id, "ledger_id": ledger_id, "ledger_revision": event["event_sha256"]}

    def answer_check(self, ledger_id, answer):
        text(answer, "answer")
        with self.locked(write=True):
            events = self._events(ledger_id)
            state = self._revalidate(_replay(events))
            state["derived"] = derived_projection(state)
            result = check_answer(state, answer)
            receipt = {"at": _now(), "ledger_revision": state["ledger_revision"], "answer_hash": raw_digest(answer),
                       "decision": result["decision"], "claim_codes": [x["code"] for x in result.get("claims", [])]}
            path = safe_path(self._directory(ledger_id), "checks.jsonl")
            with file_lock(safe_path(self._directory(ledger_id), "checks")):
                with path.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(canonical(receipt)+"\n"); handle.flush(); os.fsync(handle.fileno())
            return result

    def consume_question(self, ledger_id, question, *, client, session, task_key="default", tool_use_id=None):
        key = self._binding(client, session, task_key)
        with self.locked(write=True):
            active = self._active_id(key)
            if active != ledger_id:
                raise ValueError("Wrong active ledger binding")
            state = _replay(self._events(ledger_id))
            candidates = [g for g in state["guards"].values()
                          if g.get("question_hash") == raw_digest(question)
                          and g.get("decision") in ("clarify", "conditional_answer", "reconfirm")
                          and g.get("issued_revision") == state["ledger_revision"]
                          and g["guard_id"] not in state["consumed"]]
            if len(candidates) != 1:
                raise ValueError("Question does not match exactly one current unconsumed credential")
            guard_id = candidates[0]["guard_id"]
        return self.consume(ledger_id, guard_id, question, client=client, session=session,
                            task_key=task_key, tool_use_id=tool_use_id)

    def confirm_from_tool_answer(self, ledger_id, *, tool_use_id, question, answer, options):
        text(tool_use_id, "tool_use_id")
        text(question, "question")
        text(answer, "answer")
        if not isinstance(options, list) or answer not in options:
            raise ValueError("Answer must be one of the displayed options")
        affirmative = {"yes", "yes, confirm", "confirm", "true", "是", "对", "确认", "正确"}
        if answer.strip().casefold() not in affirmative:
            return {"confirmed": False, "reason": "answer_not_affirmative"}
        with self.locked(write=True):
            events = self._events(ledger_id)
            state = self._revalidate(_replay(events))
            if state["archived"]:
                raise ValueError("Ledger is archived")
            matches = [g for g in state["guards"].values()
                       if g.get("question_hash") == raw_digest(question)
                       and g.get("decision") == "conditional_answer"
                       and g.get("relation_ids")
                       and g.get("consumption", {}).get("tool_use_id") == tool_use_id
                       and g["guard_id"] in state["consumed"]]
            if len(matches) != 1 or len(matches[0]["relation_ids"]) != 1:
                raise ValueError("Tool answer is not bound to exactly one consumed relation question")
            guard = matches[0]
            consumption = guard["consumption"]
            active = self._active_id(consumption["binding"], state)
            if (active != ledger_id
                or consumption["consumed_revision"] != state["ledger_revision"]
                or guard.get("evidence_snapshot") != self._evidence_snapshot(state)):
                raise ValueError("Tool answer references a stale ledger or evidence snapshot")
            relation_id = guard["relation_ids"][0]
            relation = state["relations"].get(relation_id)
            if not relation or relation["status"] != "assumption":
                raise ValueError("Relation is no longer an assumption")
            evidence = {"origin":"tool_result", "origins":["tool_result"], "provenance_refs":[tool_use_id],
                        "evidence_refs":[{"kind":"ask_user_question","tool_use_id":tool_use_id,
                                          "question_hash":raw_digest(question),"answer":answer}],
                        "verification":{"source_integrity":"not_checked","locator":"not_applicable",
                        "calculation":"not_applicable","execution":"not_applicable","semantic":"reviewed"}}
            self._append(ledger_id, events, "tool_answer_observed", {"tool_use_id":tool_use_id,
                         "question_hash":raw_digest(question), "answer":answer, "relation_id":relation_id})
            self._append(ledger_id, events, "relation_confirmed", {"relation_id":relation_id,
                         "evidence":evidence, "reason":"affirmative AskUserQuestion response"})
            return {"confirmed":True,"relation_id":relation_id,"state":self._project(events)}

    def consume(self, ledger_id, guard_id, question, *, client, session, task_key="default", tool_name="AskUserQuestion", tool_use_id=None):
        key = self._binding(client, session, task_key)
        if tool_name != "AskUserQuestion":
            raise ValueError("Unsupported question tool")
        with self.locked(write=True):
            active = self._active_id(key)
            if active != ledger_id:
                raise ValueError("Wrong active ledger binding")
            events = self._events(ledger_id)
            s = self._revalidate(_replay(events))
            g = s["guards"].get(guard_id)
            if (not g or guard_id in s["consumed"] or g["issued_revision"] != s["ledger_revision"]
                or g["decision"] not in ("clarify", "conditional_answer", "reconfirm")
                or g["question_hash"] != raw_digest(question)
                or g.get("evidence_snapshot") != self._evidence_snapshot(s)):
                raise ValueError("Missing, stale, mismatched or consumed question credential")
            self._append(ledger_id, events, "credential_consumed", {"guard_id": guard_id, "question_hash": g["question_hash"], "binding": key, "tool_use_id": tool_use_id})
            self._project(events)
            return {"guard_id": guard_id, "relation_ids": g["relation_ids"], "ok": True}
