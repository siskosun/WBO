"""Closed, whole-slot grammar for the optional account-count checks."""
from __future__ import annotations

from dataclasses import dataclass
import re

from .continuity_schema import expression

INTEGER = r"(?:0|[1-9][0-9]{0,17})"
ACCOUNT = {"账号", "个账号", "account", "accounts"}
# Keep syntax outside label slots. Multiple possible separators are ambiguous.
_ZH = (("属于", "但不属于", "的", "difference"),
       ("在", "而不在", "的", "difference"),
       ("同时属于", "和", "的", "intersection"),
       ("", "与", "的交集", "intersection"))
_EN = (("in ", " but not in ", "", "difference"),
       ("in both ", " and ", "", "intersection"))
_FORMS = {
    "count": (r"(.+?) *(?:有|共|为) *多少 *(个账号|账号)",
              r"how many (accounts) are (.+)"),
    "threshold": (rf"(.+?) *是否至少有 *({INTEGER}) *(个账号|账号)",
                  rf"are there at least ({INTEGER}) (accounts?) (.+)"),
    "answer": (rf"(.+?) *(?:有|共|为) *({INTEGER}) *(个账号|账号|人|个用户|用户|单|个订单|订单)",
               rf"({INTEGER}) (accounts?|users?|people|persons?|orders?) (?:are|is) (.+)"),
}


@dataclass(frozen=True)
class Claim:
    target: dict
    value: str | None
    unit: str
    universe: str | None


class Grammar:
    def __init__(self, state):
        self.sets = state["sets"]
        self.names = {}
        for sid, obj in self.sets.items():
            if obj["definition_status"] != "superseded":
                for name in [obj["label"], *obj.get("aliases", [])]:
                    self.names.setdefault(name.strip().casefold(), set()).add(sid)

    def _label(self, slot):
        # Only primary labels carry an assertion. Aliases can veto a match.
        key = slot.strip().casefold()
        ids = self.names.get(key, set())
        if len(ids) != 1 or not re.fullmatch(r"[\w ()-]{1,160}", key):
            return None
        sid, = ids
        obj = self.sets[sid]
        if obj["label"].strip().casefold() == key and obj["definition_status"] != "disputed":
            return sid
        return None

    def _crosses_slot(self, body, spans):
        # A longer registered name may absorb syntax, e.g. "A与B的交集".
        # Substrings wholly inside a label or the numeric slot are harmless.
        for name in self.names:
            if len(name) < 2:
                continue
            pos = body.find(name)
            while pos >= 0:
                end = pos + len(name)
                if any(pos < left < end or pos < right < end for left, right in spans):
                    return True
                pos = body.find(name, pos + 1)
        return False

    def parse(self, sentence, kind):
        if len(sentence) > 1024 or any(c in sentence for c in "\r\n"):
            return None
        body = sentence.strip().casefold()
        if body.endswith(("。", ".") if kind == "answer" else ("?", "？")):
            body = body[:-1].rstrip()
        uid = None
        prefix = re.match(r"在「([^」]+)」中， *", body)
        if prefix:
            uid = self._label(prefix[1])
            if not uid or self.sets[uid]["selection"].get("kind") != "universe":
                return None
            body = body[prefix.end():]
        matches = []
        for english, form in enumerate(_FORMS[kind]):
            m = re.fullmatch(form, body)
            if not m:
                continue
            fields = list(m.groups())
            phrase = fields.pop(-1 if english else 0).strip()
            unit = fields.pop()
            number = fields[0] if fields else None
            for start, sep, end, op in (_EN if english else _ZH):
                if not phrase.startswith(start) or not phrase.endswith(end):
                    continue
                pair = phrase[len(start):len(phrase)-len(end)].strip()
                if pair.count(sep) != 1:
                    continue
                left, right = (v.strip() for v in pair.split(sep))
                a, b = self._label(left), self._label(right)
                if not a or not b or a == b:
                    continue
                offset = m.start(m.lastindex if english else 1)
                begin = body.index(pair, offset)
                end_pair = begin + len(pair)
                if self._crosses_slot(body, [(begin, begin + len(left)), (end_pair - len(right), end_pair)]):
                    continue
                if uid and any(self.sets[x]["universe_id"] != self.sets[uid]["universe_id"] for x in (a, b)):
                    continue
                node = ({"op": op, "left": {"ref": a}, "right": {"ref": b}} if op == "difference"
                        else {"op": op, "operands": [{"ref": a}, {"ref": b}]})
                target = expression({"op": "cardinality", "set": node}, cardinality=True)
                matches.append(Claim(target, number, unit, uid))
        return matches[0] if len(matches) == 1 else None

    def answer_decision(self, answer, target, value):
        claim = self.parse(answer, "answer")
        # A separate contradictory conclusion vetoes a pass. Extra prose never
        # becomes a verified answer by virtue of containing a valid sentence.
        parts = [claim] if claim else [self.parse(part, "answer") for part in
                                       re.split(r"[。！？\r\n]|\.(?=\s|$)", answer)]
        for part in parts:
            if part is None:
                continue
            if part.target != target:
                if claim:
                    return "answer_target_mismatch"
                # An extra, different target is not itself a contradiction.
                continue
            if part.unit not in ACCOUNT:
                return "answer_unit_mismatch"
            if part.value != value:
                return "answer_value_mismatch"
        return "target_verified" if claim else None
