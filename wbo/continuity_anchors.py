"""Question anchors identify names, never a set inferred from a number."""
import re
from collections.abc import Mapping
from typing import Any

from .continuity_schema import decimal_value, raw_digest
from .continuity_sets import _name


def _short_name(alias, question):
    # Single characters require a real label context. A/I double as English
    # words, and a Han character inside another word is not a label.
    token = re.escape(alias)
    if re.search(r'["「“‘\x27]' + token + r'["」”’\x27]', question):
        return True
    if alias.isascii() and alias.casefold() not in {"a", "i"}:
        return bool(re.search(r"(?<![a-zA-Z0-9_])" + token + r"(?![a-zA-Z0-9_])", question))
    return bool(re.search(
        r"(?:(?i:\b(?:group|cohort|set)\s+)|(?:属于|集合|群体|人群|分组))" + token + r"(?![A-Za-z0-9_])"
        r"|(?<![A-Za-z0-9_])" + token + r"(?:组|集合|人群|[∩∪\\]|(?i:\s+(?:cohort|group|set)\b))", question))



def named_sets(state, question):
    matched = set()
    for sid, item in state["sets"].items():
        if item["definition_status"] == "superseded":
            continue
        for alias in (item["label"], *item.get("aliases", []), _name(state, sid)):
            alias = alias.strip()
            if not alias or not any(c.isalpha() for c in alias):
                continue
            if len(alias) == 1:
                found = _short_name(alias, question)
            elif alias.isascii():
                pattern = r"(?<![a-zA-Z0-9_])" + re.escape(alias) + r"(?![a-zA-Z0-9_])"
                found = re.search(pattern, question, re.IGNORECASE)
            else:
                found = alias.casefold() in question.casefold()
            if found:
                matched.add(sid)
                break
    return matched


# Only explicit references to a group or requests to confirm its count.
# Dates, bare numbers, prices and thresholds are not entity identifiers.
_COHORT = re.compile(
    r"\b\d[\d,]*[- ](?:user|person|account|member)s?\s+(?:cohort|group|set)\b"
    r"|\bconfirm (?:that )?there (?:are|were) \d[\d,]* (?:orders|accounts|members|users)(?= *[?.!]? *(?:\n|$))"
    r"|(?:这|那|上述|其中的)\s*\d[\d,]*\s*(?:个账号|人|名用户|个用户)(?:中|里|当中|之中)"
    r"|\d[\d,]*\s*(?:人|名用户|个账号)的(?:群体|人群|集合)",
    re.IGNORECASE,
)


def explicit_count_reference(question):
    return _COHORT.search(question) is not None


def has_anchor(state, question):
    if named_sets(state, question):
        return True
    for match in _COHORT.finditer(question):
        token = re.search(r"[0-9][0-9,]*", match.group())
        if not token or not re.fullmatch(r"[0-9]{1,18}|[0-9]{1,3}(?:,[0-9]{3}){1,5}", token.group()):
            continue
        count = int(token.group().replace(",", ""))
        order = "order" in match.group().casefold()
        units = {"order", "orders", "订单", "单"} if order else {
            "account", "accounts", "user", "users", "people", "person", "member", "members", "人", "账号", "用户"}
        for fact in state["facts"].values():
            m = fact["measure"]
            if (fact["state"] in ("active", "disputed") and m["type"] == "cardinality"
                    and m["unit"].casefold() in units and m["exactness"] == "exact"
                    and state["sets"][fact["set_id"]]["definition_status"] != "superseded"
                    and decimal_value(m["value"]) == count):
                # A repeated count can trigger a check. It never selects a set.
                return True
    return False


def has_current_question_guard(state: dict[str, Any], question: str) -> bool:
    question_hash = raw_digest(question)
    consumed = set(state["consumed"])
    return any(
        guard.get("question_hash") == question_hash
        and guard.get("issued_revision") == state["ledger_revision"]
        and guard.get("decision") in ("clarify", "conditional_answer", "reconfirm")
        and guard_id not in consumed
        for guard_id, guard in state["guards"].items()
    )


def question_anchor_text(question: Mapping[str, Any]) -> str:
    parts = [question.get("question", ""), question.get("header", "")]
    options = question.get("options")
    if isinstance(options, list):
        for option in options:
            if isinstance(option, dict):
                parts.extend((option.get("label", ""), option.get("description", "")))
    return "\n".join(part for part in parts if isinstance(part, str))
