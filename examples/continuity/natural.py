"""Optional, local question adapter for pre-registered, dated WBO reports.

The host owns the dictionary and publication index. Questions cannot supply IDs,
formulas or evidence. A non-match means hand off, never substitute a nearby value.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, localcontext
import re
import unicodedata

from wbo.continuity_store import _replay
from wbo.continuity_views import eligible


def _norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def _period(text, today):
    """Consume one leading period. Relative dates refer to the original turn."""
    for word in ("目前为止", "截至目前", "现在", "目前", "最新一期", "最新"):
        if text.startswith(word):
            return "latest", text[len(word):]
    if text.startswith("上个月") or text.startswith("上月"):
        previous = today.replace(day=1) - timedelta(days=1)
        return previous.isoformat()[:7], text[3:] if text.startswith("上个月") else text[2:]
    iso = re.match(r"(\d{4}-\d{2}(?:-\d{2})?)(?![\d-])", text)
    if iso:
        date.fromisoformat(iso[1] if len(iso[1]) == 10 else iso[1] + "-01")
        return iso[1], text[iso.end():]
    match = re.match(r"(?:(今年|去年|(?:20)?\d{2}年))?(\d{1,2})(?:[-至到](\d{1,2}))?月", text)
    if not match:
        return "latest", text
    y, m, last = match.groups()
    year = today.year if y in (None, "今年") else today.year - 1 if y == "去年" else 2000 + int(y[:-1]) % 100
    month = date(year, int(m), 1)
    if not y and month > today:
        raise ValueError("Ambiguous future month")
    rest = text[match.end():]
    stamp = month.isoformat()[:7]
    if last:
        if int(last) < month.month or int(last) > 12:
            raise ValueError("Invalid month range")
        return stamp + ".." + f"{year:04}-{int(last):02}", rest
    days = re.match(r"(\d{1,2}(?:[、,]\d{1,2})*)(?:日|号|这([一二两三四五六七八九十\d]+)天)", rest)
    if not days:
        return stamp, rest
    dates = [date(year, month.month, int(d)) for d in re.split("[、,]", days[1])]
    if any(b - a != timedelta(days=1) for a, b in zip(dates, dates[1:])):
        raise ValueError("Expected consecutive dates")
    if days[2]:
        word = days[2].replace("两", "二")
        count = int(word) if word.isdecimal() else "一二三四五六七八九十".index(word) + 1
        if count != len(dates) or (not word.isdecimal() and len(word) != 1):
            raise ValueError("Day count mismatch")
    period = dates[0].isoformat()
    if len(dates) > 1:
        period += ".." + dates[-1].isoformat()
    return period, rest[days.end():]


def _forms(aliases):
    for alias in aliases:
        name = _norm(alias)
        if name:
            yield name


def interpret(question, catalog, today):
    """Return (report key, publication period), or None on ambiguity."""
    if not isinstance(question, str) or not 0 < len(question) <= 256:
        return None
    text = _norm(question)
    text = re.sub(r"^(?:请问|麻烦|请|帮我)?(?:查一下|看一下|查下|看看|算一下|算算|查查)?", "", text)
    text = re.sub(r"[。?]$", "", text)
    try:
        period, body = _period(text, today)
    except ValueError:
        return None
    body = re.sub(r"^(?:,|的)", "", body)
    matches = set()
    for key, spec in catalog.items():
        for name in _forms(spec["aliases"]):
            patterns = {name}
            if "parts" in spec:
                left, right = spec["parts"]
                for a in _forms(left):
                    for b in _forms(right):
                        patterns.update((a + "占" + b, a + "占" + b + "的比例", b + "中" + a + "占比",
                                         a + "除以" + b, a + "在" + b + "中的占比"))
            for term in patterns:
                if spec.get("split_day"):
                    continue
                if body in {term + tail for tail in ("", "是多少", "有多少", "多少", "是多少元", "是多少个账号")}:
                    if body.endswith("元") and spec["unit"] != "元":
                        continue
                    if body.endswith("个账号") and spec["unit"] != "账号":
                        continue
                    matches.add(key)
            if spec.get("population") and spec["unit"] == "账号":
                for pop in _forms(spec["population"]):
                    if body in (pop + "有多少是" + name + "的", pop + "里有多少" + name):
                        matches.add(key)
            if spec.get("split_day") == 15:
                split = re.fullmatch(
                    r"(?:上下半月|下半月(?:与|比|对)上半月)的?" + re.escape(name)
                    + r"(?:比值|比率|比例)(?:是多少|多少)?"
                      r"(?:,(?:每月天数不同,)?上半月(?:统一)?(?:算到|截至|截止到)15[日号])?", body)
                if split:
                    matches.add(key)
    if len(matches) != 1:
        return None
    key = matches.pop()
    if period == "latest" and catalog[key].get("dated_only"):
        return None
    if ".." in period and not catalog[key].get("series"):
        return None
    return key, period


def _periods(period, publications, today):
    last = max(publications)
    if period == "latest":
        period = last
    result = []
    ends = period.split("..")
    if len(ends) > 2 or not all(re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", e) for e in ends):
        return []
    if len(ends[0]) != len(ends[-1]) or ends[-1] < ends[0]:
        return []
    daily = len(ends[0]) == 10
    cursor = date.fromisoformat(ends[0] if daily else ends[0] + "-01")
    while len(result) < 36:
        stamp = cursor.isoformat() if daily else cursor.isoformat()[:7]
        if stamp not in publications or cursor > today:
            return []
        result.append(stamp)
        if stamp == ends[-1]:
            return result
        cursor = cursor + timedelta(days=1) if daily else (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
    return []


def _bound(store, ledger_id, mid, question):
    with store.locked():
        state = _replay(store._events(ledger_id))
        if (not mid or state["archived"] or not state["bindings"]
                or store._host_problem(state, mid, question)):
            return None
        key = tuple(state["bindings"][-1]["key"])
        if store._active_id(key, state) != ledger_id:
            return None
        return state["ledger_revision"]


def _read(store, spec, stamps, publications):
    rows = []
    for stamp in stamps:
        ledger, sid, revision, selection = publications[stamp]
        request = dict(set_id=sid, metrics=spec["metrics"], op=spec["op"],
                       expected_ledger_revision=revision, selection=selection)
        if not selection or request["op"] not in ("lookup", "ratio_pct", "change_pct", "delta"):
            return None
        # Only the newest eligible period in the book needs a live head.
        head = max(publications)
        result = store.calculate(ledger, request, revision=revision if stamp != head else None)
        if result["decision"] != "answer" or result["result"]["unit"] != spec["unit"]:
            return None
        if any(m["unit"] != spec["input_unit"] for m in result["operands"]):
            return None
        rows.append(dict(period=stamp, value=result["result"]["value"], unit=spec["unit"],
                         ledger_id=ledger, ledger_revision=revision, request=request,
                         used_fact_ids=result["used_fact_ids"]))
    return rows


def _fresh(store, rows, publications):
    # Check immutable record IDs and external evidence, without repeating arithmetic.
    with store.locked():
        for row in rows:
            lid, rev = row["ledger_id"], row["ledger_revision"]
            latest = max(publications)
            historical = row["period"] != latest
            state = store._snapshot(lid, rev if historical else None)
            if state["ledger_revision"] != rev or (state["archived"] and not historical):
                return False
            valid, _ = eligible(store, state, historical)
            if not set(row["used_fact_ids"]) <= valid["facts"]:
                return False
        return True


def answer(store, ledger_id, message_id, question, today, catalog, books):
    return _run(store, ledger_id, message_id, question, today, catalog, books, interpret)


def _run(store, ledger_id, message_id, question, today, catalog, books, planner):
    """Pass the latest host prompt verbatim. Keep the evidence ledgers separate."""
    before = _bound(store, ledger_id, message_id, question)
    if not before:
        return None
    plan = planner(question, catalog, today)
    if not plan:
        return None
    key, period = plan
    if key not in catalog:
        return None
    spec = catalog[key]
    if spec.get("dated_only") and period == "latest":
        return None
    # Avoid choosing a future publication or mixing day and month series.
    publications = {}
    try:
        for stamp, row in books[spec["book"]].items():
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?", stamp):
                return None
            when = date.fromisoformat(stamp if len(stamp) == 10 else stamp + "-01")
            if when <= today and (period == "latest" or len(stamp) == len(period.split("..")[0])):
                publications[stamp] = row
        if not publications or len({len(d) for d in publications}) != 1:
            return None
        stamps = _periods(period, publications, today)
    except (ValueError, OverflowError):
        return None
    if not stamps or (len(stamps) > 1 and not spec.get("series")):
        return None
    rows = _read(store, spec, stamps, publications)
    if not rows or not _fresh(store, rows, publications):
        return None
    if before != _bound(store, ledger_id, message_id, question):
        return None
    parts = [f"{row['period']} {row['value']}{row['unit']}" for row in rows]
    if len(rows) > 1 and spec.get("series") == "sum" and spec["op"] == "lookup":
        with localcontext() as ctx:
            ctx.prec = 220
            total = sum(Decimal(row["value"]) for row in rows)
        parts.append(f"合计 {total:f}{spec['unit']}")
    return {"key": key, "records": rows, "text": spec["label"] + "，" + "；".join(parts)
            + "。" + spec.get("note", "")}
