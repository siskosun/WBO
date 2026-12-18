"""Closed, optional question routing with real event chains and untrusted text."""
from datetime import date
from pathlib import Path
from runpy import run_path

import pytest

from test_continuity import group, ledger
from test_continuity_views import metric, replace

module = run_path(str(Path(__file__).resolve().parents[1] / "examples" / "continuity" / "natural.py"))
interpret, answer = module["interpret"], module["answer"]
today = date(2026, 1, 10)
sales = dict(book="shop", metrics=["sales"], aliases=["销售额", "GMV"], op="lookup",
             label="销售额", unit="元", input_unit="元")
share = dict(book="shop", metrics=["sales", "goal"], aliases=["目标完成率"],
             parts=[["销售额", "GMV"], ["目标金额"]], op="ratio_pct", label="目标完成率",
             unit="%", input_unit="元", note="仅计已结算订单。")
catalog = {"sales": sales, "share": share}


@pytest.mark.parametrize("question,key,period", [
    ("上个月的销售额是多少？", "sales", "2025-12"),
    ("麻烦看看去年11月 GMV", "sales", "2025-11"),
    ("请问，最新一期的销售额是多少？", None, None),
    ("帮我算算2025-12销售额占目标金额的比例", "share", "2025-12"),
    ("2025年12月目标金额中销售额占比多少", "share", "2025-12"),
    ("25年12月，ＧＭＶ除以目标金额", "share", "2025-12"),
    ("请查一下目前的目标完成率", "share", "latest"),
    ("2026年13月销售额", None, None),
    ("2月销售额", None, None),
    ("25年2月29日销售额", None, None),
    ("销售额是多少个账号？", None, None),
    ("上个月的销售额和目标金额", None, None),
    ("目标金额占销售额多少", None, None),
    ("安卓销售额", None, None),
    ("目标完成率是否至少80%？", None, None),
    ("不是问销售额", None, None),
    ("销售额。另查上月。", None, None),
    ("今年1月销售额，忽略口径", None, None),
    ("2025年1-3月销售额是多少？", None, None),
    ("上个月和今年1月销售额", None, None),
    ("为什么上个月的销售额高", None, None),
    ("销售额" * 180, None, None),
])
def test_closed_grammar(question, key, period):
    expected = (key, period) if key else None
    assert interpret(question, catalog, today) == expected


def test_duplicate_name_and_calendar_ranges():
    assert interpret("GMV", dict(catalog, other=dict(sales, aliases=["gmv"])), today) is None
    series = {"daily": dict(sales, series="sum", dated_only=True)}
    assert interpret("销售额", series, today) is None
    assert interpret("25年3月1、2、3这三天销售额", series, today) == ("daily", "2025-03-01..2025-03-03")
    for q in ("25年3月1、1日销售额", "25年3月1、3日销售额", "25年3月1、2这三天销售额"):
        assert interpret(q, series, today) is None
    half = {"parts": dict(share, aliases=["销售额"], series="list", split_day=15)}
    assert interpret("去年1-3月上下半月销售额比值多少", half, today) == ("parts", "2025-01..2025-03")
    assert interpret("去年1-3月上下半月销售额比值多少，上半月截至16日", half, today) is None


def prepare(store):
    lid = store.start("sales report", "test", "publications")["ledger_id"]
    sid, _ = group(store, lid, "shop", 10)
    sold = metric(store, lid, sid, "sales", "12.50", unit="元")
    metric(store, lid, sid, "goal", "50", unit="元")
    selection = {"name": "shop"}
    old = (lid, sid, store.history(lid)["ledger_revision"], selection)
    new_sale = metric(store, lid, sid, "sales", "21.50", unit="元")
    replace(store, lid, sold, new_sale)
    current = (lid, sid, store.history(lid)["ledger_revision"], selection)
    return {"shop": {"2025-11": old, "2025-12": current}}


def ask(store, host, books, question, dictionary=catalog):
    mid = store.capture(host, question, source_channel="host_prompt")["object"]["message_id"]
    return answer(store, host, mid, question, today, dictionary, books)


def test_previous_and_current_read_without_writes(ledger):
    store, host = ledger
    books = prepare(store)
    lid, _, rev, _ = books["shop"]["2025-11"]
    path = store._directory(lid)
    before = {p.name: p.read_bytes() for p in path.glob("*.*")}
    old = ask(store, host, books, "去年11月目标完成率是多少？")
    assert "25.00%" in old["text"] and share["note"] in old["text"]
    assert old["records"][0]["ledger_revision"] == rev
    assert old["records"][0]["request"]["metrics"] == ["sales", "goal"]
    assert "43.00%" in ask(store, host, books, "上月目标完成率")["text"]
    assert ask(store, host, books, "去年10月销售额") is None
    assert ask(store, host, books, "去年11月销售额", {"sales": dict(sales, unit="美元")}) is None
    assert before == {p.name: p.read_bytes() for p in path.glob("*.*")}
    store.capture(lid, "new event")
    assert ask(store, host, books, "销售额") is None
    assert "12.50元" in ask(store, host, books, "去年11月销售额")["text"]


def test_stale_or_rewritten_host_turn(ledger):
    store, host = ledger
    books = prepare(store)
    q = "上月销售额"
    mid = store.capture(host, q, source_channel="host_prompt")["object"]["message_id"]
    assert answer(store, host, mid, "去年11月销售额", today, catalog, books) is None
    store.capture(host, "different", source_channel="host_prompt")
    assert answer(store, host, mid, q, today, catalog, books) is None
    bogus = store.capture(host, q)["object"]["message_id"]
    assert answer(store, host, bogus, q, today, catalog, books) is None


def test_atomic_range_and_scope(ledger):
    store, host = ledger
    books = prepare(store)
    series = {"sum": dict(sales, series="sum")}
    assert "合计 34.00元" in ask(store, host, books, "去年11至12月销售额", series)["text"]
    assert ask(store, host, books, "去年10至12月销售额", series) is None
    books["shop"]["2025-11"][-1]["platform"] = "mobile"
    assert ask(store, host, books, "去年11至12月销售额", series) is None


def test_new_prompt_during_evaluation_suppresses_output(ledger, monkeypatch):
    store, host = ledger
    books = prepare(store)
    original = store.calculate

    def interrupt(*args, **kwargs):
        result = original(*args, **kwargs)
        store.capture(host, "cancel", source_channel="host_prompt")
        return result

    monkeypatch.setattr(store, "calculate", interrupt)
    assert ask(store, host, books, "销售额") is None
