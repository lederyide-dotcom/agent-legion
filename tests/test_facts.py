"""雙時間事實帳第一步（D21）：git 歷史 → 只追加事實 → asof 投影，必須逐版本還原。"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from legion.facts import (
    UNSECTIONED,
    RowBody,
    Version,
    _tables,
    asof,
    build_facts,
    load_versions,
    recorded_at_matches_git,
    verify_roundtrip,
)

T0 = datetime(2026, 11, 14, 9, 0, tzinfo=timezone(timedelta(hours=8)))


def _v(i: int, body: str) -> Version:
    return Version(commit=f"c{i}", at=T0 + timedelta(hours=i), text=f"# 收件匣\n\n{body}\n")


TABLE = "## 已決定\n\n| # | 決定 | 結果 |\n|---|---|---|\n"
V = [
    _v(0, TABLE + "| D1 | 用 sonnet | ⏳ |"),
    _v(1, TABLE + "| D1 | 用 sonnet | ✅ |\n| D2 | 刪分支 | ⏳ |"),  # D1 改寫、D2 新增
    _v(2, TABLE + "| D2 | 刪分支 | ⏳ |\n| D1 | 用 sonnet | ✅ |"),  # 只換位置
    _v(3, TABLE + "| D2 | 刪分支 | ✅ |"),  # D1 消失
]


def test_kinds_and_supersedes() -> None:
    facts, failures = build_facts(V)
    assert not failures
    assert [(f.kind, f.key) for f in facts if f.kind != "section"] == [
        ("assert", "D1"), ("revise", "D1"), ("assert", "D2"),
        ("move", "D2"), ("move", "D1"), ("revise", "D2"), ("retract", "D1")]
    revise = next(f for f in facts if f.kind == "revise" and f.key == "D1")
    old = facts[revise.supersedes].body
    assert isinstance(old, RowBody) and old.cells == ("D1", "用 sonnet", "⏳")  # 原句仍在，沒被覆寫


def test_times_come_from_source_and_validity_is_unknown() -> None:
    facts, _ = build_facts(V)
    at = {v.commit: v.at for v in V}
    assert all(f.recorded_at == at[f.source_ref] for f in facts)
    assert all(f.valid_from is None and not f.valid_known for f in facts)  # 不拿 commit 時間冒充成立時間


def test_asof_reproduces_every_version_and_between() -> None:
    facts, failures = build_facts(V)
    assert all(r.equal for r in verify_roundtrip(V, facts, failures))
    assert asof(facts, V[1].at + timedelta(minutes=30)) == _tables(V[1].text)  # 兩版之間＝前一版
    assert asof(facts, T0 - timedelta(seconds=1)) == []


def test_early_unsectioned_table_is_kept() -> None:
    early = _v(0, "| # | 任務 |\n|---|---|\n| 1 | 查排程 |")
    tables = _tables(early.text)
    assert tables[0].title == UNSECTIONED and tables[0].rows == [{"#": "1", "任務": "查排程"}]
    facts, failures = build_facts([early, V[0]])
    assert not failures and any(f.kind == "retract" and f.key == "1" for f in facts)


def test_duplicate_blank_or_section_like_first_cell_is_rejected() -> None:
    """不自行編 key：重複、空白或以 § 開頭的第一欄記成解析失敗，不產生任何事實。"""
    other = "\n\n## 待做\n\n| # | 任務 |\n|---|---|\n| D1 | 丙 |"
    for body in (TABLE + "| D1 | 甲 | ⏳ |\n| D1 | 乙 | ⏳ |",
                 TABLE + "| D1 | 甲 | ⏳ |" + other,  # 跨節重複
                 TABLE + "|  | 甲 | ⏳ |",
                 TABLE + "| §0 | 甲 | ⏳ |"):
        facts, failures = build_facts([_v(0, body)])
        assert facts == [] and len(failures) == 1


def test_normalize_only_when_no_heading_at_all() -> None:
    broken = "# x\n\n| a |\n|---|\n| 1 |\n\n## S\n\n| b |\n|---|\n| 2 |\n"
    _, failures = build_facts([Version(commit="c", at=T0, text=broken)])
    assert len(failures) == 1  # 有節標題但表格在節外：照樣報錯，不被吞掉
    sub = "# x\n\n### 子節\n\n| a |\n|---|\n| 1 |\n"
    assert _tables(sub)[0].title == "子節"  # 3 級標題也算節標題，不補「未分節」


def test_same_second_commits_and_section_changes() -> None:
    two = TABLE + "| D1 | 用 sonnet | ⏳ |\n\n## 待做\n\n| # | 任務 |\n|---|---|\n| A1 | 查排程 |"
    swapped = "## 待做\n\n| # | 任務 |\n|---|---|\n| A1 | 查排程 |\n\n" + TABLE + "| D1 | 用 sonnet | ⏳ |"
    vs = [Version(commit="a", at=T0, text=TABLE + "| D1 | 用 sonnet | ⏳ |"),
          Version(commit="b", at=T0, text=two),  # 同一秒：只能靠 upto_seq 分開
          Version(commit="c", at=T0, text=two),  # 同一秒且沒有差異
          Version(commit="d", at=T0 + timedelta(hours=1), text=swapped),  # 節順序對調
          Version(commit="e", at=T0 + timedelta(hours=2), text=V[0].text)]  # 節數減少
    facts, failures = build_facts(vs)
    results = verify_roundtrip(vs, facts, failures)
    assert len(results) == 5 and all(r.equal for r in results)


def test_reappear_after_retract_links_back() -> None:
    facts, _ = build_facts([V[0], V[3], V[0]])
    d1 = [f for f in facts if f.key == "D1"]
    assert [f.kind for f in d1] == ["assert", "retract", "assert"]
    assert d1[1].supersedes == d1[0].seq and d1[2].supersedes == d1[1].seq


def test_tampered_fact_is_detected() -> None:
    """反向測試：改掉一筆事實的一格，比對必須失敗（防止比對恆真）。"""
    facts, failures = build_facts(V)
    i = next(i for i, f in enumerate(facts) if f.kind == "revise")
    body = facts[i].body
    assert isinstance(body, RowBody)
    facts[i] = facts[i].model_copy(update={"body": body.model_copy(update={"cells": (*body.cells[:-1], "改過")})})
    assert not all(r.equal for r in verify_roundtrip(V, facts, failures))


def test_facts_are_frozen() -> None:
    facts, _ = build_facts(V)
    with pytest.raises(ValidationError):
        facts[0].kind = "retract"  # type: ignore[misc]


def test_real_inbox_history_roundtrips() -> None:
    versions = asyncio.run(load_versions())
    assert len(versions) >= 29
    facts, failures = build_facts(versions)
    assert not failures
    results = verify_roundtrip(versions, facts, failures)
    assert len(results) == len(versions) and all(r.equal for r in results)
    assert asyncio.run(recorded_at_matches_git(facts))  # 時間另用 git show -s 獨立核對
