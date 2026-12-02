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


# ---- 第二步：facts 表（只追加）----
async def _db_case(env) -> dict[str, object]:  # type: ignore[no-untyped-def]
    import psycopg

    from legion.facts import FactsDiverged, facts_from_rows, stored_facts, sync_facts

    st = await env.store()
    out: dict[str, object] = {}
    try:
        facts3, _ = build_facts(V[:3])
        out["first"] = (await sync_facts(st, facts3)).model_dump()
        out["again"] = (await sync_facts(st, facts3)).model_dump()
        facts4, _ = build_facts(V)
        out["grow"] = (await sync_facts(st, facts4)).model_dump()
        out["db_equals"] = facts_from_rows(await stored_facts(st)) == facts4
        blocked = []
        for sql in ("UPDATE facts SET key = 'x' WHERE seq = 0", "DELETE FROM facts WHERE seq = 0", "TRUNCATE facts"):
            try:
                await st.conn.execute(sql)
                blocked.append(False)
            except psycopg.errors.RaiseException as e:
                blocked.append("只追加" in str(e))
        out["blocked"] = blocked
        tampered = list(facts4)
        tampered[1] = tampered[1].model_copy(update={"key": "改過"})
        try:
            await sync_facts(st, tampered + [tampered[-1].model_copy(update={"seq": len(tampered)})])
            out["diverged"] = False
        except FactsDiverged:
            out["diverged"] = True
        out["count_after"] = len(await stored_facts(st))
    finally:
        await st.close()
    return out


def test_facts_table_is_append_only_and_sync_is_incremental(env) -> None:  # type: ignore[no-untyped-def]
    r = asyncio.run(_db_case(env))
    n3, n4 = len(build_facts(V[:3])[0]), len(build_facts(V)[0])
    assert r["first"] == {"source": "inbox", "existing": 0, "inserted": n3, "total": n3}
    assert r["again"]["inserted"] == 0  # 重跑不重複寫
    assert r["grow"] == {"source": "inbox", "existing": n3, "inserted": n4 - n3, "total": n4}
    assert r["db_equals"] is True  # DB 讀回的事實和推導逐欄相同
    assert r["blocked"] == [True, True, True]  # UPDATE／DELETE／TRUNCATE 都被 trigger 擋下
    assert r["diverged"] is True and r["count_after"] == n4  # 既有事實不同就停下，什麼都不寫


def test_cli_facts_sync_roundtrips_from_db(env, capsys) -> None:  # type: ignore[no-untyped-def]
    import json

    from legion.cli import main

    assert main(["--schema", env.schema, "facts", "--sync"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["ok"] and rep["db_equals_git"] and rep["roundtrip_equal"] == rep["roundtrip_checked"] == rep["commits"]
    assert main(["--schema", env.schema, "facts", "--sync"]) == 0
    assert json.loads(capsys.readouterr().out)["sync"]["inserted"] == 0


# ---- 第二步：文件庫時光回放與晨報 ----
def _replay(tl, n: int) -> list[list[object]]:  # type: ignore[no-untyped-def]
    """照 vault_page.html 的 project() 用 timeline 精簡格式重建第 n 版（驗資料格式；頁面 JS 另在瀏覽器逐版比對）。"""
    state: dict[str, object] = {}
    for f in tl.facts:
        if f.v > n:
            continue
        if f.o == "retract":
            state.pop(f.k, None)
        else:
            state[f.k] = f
    secs = sorted((f for f in state.values() if f.o == "section"), key=lambda f: int(f.k[1:]))
    rows = sorted((f for f in state.values() if f.o != "section"), key=lambda f: (f.t, f.p))
    return [[s.title, s.h, [r.c for r in rows if r.t == i]] for i, s in enumerate(secs)]


def test_vault_export_timeline_replays_every_version() -> None:
    from legion.config import PROJECT_ROOT
    from legion.mobile import export_vault

    data = export_vault(PROJECT_ROOT / "vault", PROJECT_ROOT)
    tl = data.timeline
    assert tl is not None and len(tl.versions) >= 30
    versions = asyncio.run(load_versions())
    assert [v.c for v in tl.versions] == [v.commit[:7] for v in versions]
    for n, v in enumerate(versions):
        want = [[t.title, t.headers, [[r[h] for h in t.headers] for r in t.rows]] for t in _tables(v.text)]
        assert _replay(tl, n) == want, f"第 {n} 版（{v.commit[:7]}）"
    assert "成立" in tl.note and "未知" in tl.note


def test_vault_export_without_git_has_no_timeline(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from legion.mobile import export_vault

    (tmp_path / "vault" / "AI").mkdir(parents=True)
    data = export_vault(tmp_path / "vault", tmp_path)
    assert data.timeline is None and not any("時光回放" in w for w in data.warnings)


def test_timeline_cells_are_redacted() -> None:
    from legion.facts import timeline

    v = _v(0, TABLE + "| D1 | token=abc123 | ⏳ |")
    facts, _ = build_facts([v])
    tl = timeline([v], facts, lambda s: s.replace("abc123", "＊＊＊"))
    assert ["D1", "token=＊＊＊", "⏳"] in [f.c for f in tl.facts]


def test_vault_page_has_time_machine() -> None:
    from legion.config import PROJECT_ROOT

    page = (PROJECT_ROOT / "03_docs" / "vault_page.html").read_text(encoding="utf-8")
    for needle in ('id="tl-open"', "asof", 'type="range"', "改寫前", "data-h", "@media (max-width:640px)"):
        assert needle in page


def test_brief_appends_facts(env) -> None:  # type: ignore[no-untyped-def]
    from legion.brief import build

    async def go() -> dict[str, object]:
        st = await env.store()
        try:
            b, _ = await build(env.settings, st)
            b2, _ = await build(env.settings, st)
            return {"first": b.get("facts_sync"), "second": b2.get("facts_sync"), "err": b.get("facts_error")}
        finally:
            await st.close()

    r = asyncio.run(go())
    assert r["err"] is None and r["first"]["inserted"] > 0 and r["second"]["inserted"] == 0


# ---- 審查必修與建議的回歸測試 ----
def test_concurrent_init_schema_does_not_collide(env) -> None:  # type: ignore[no-untyped-def]
    """多條連線同時 init（tick、phone-bridge、brief 同時啟動）不能撞上 tuple concurrently updated。"""
    from legion.db import Store

    async def one() -> None:
        st = await Store.connect(env.settings.dsn, env.schema)
        try:
            await st.init_schema()
        finally:
            await st.close()

    async def go() -> None:
        for _ in range(5):
            await asyncio.gather(*(one() for _ in range(6)))

    asyncio.run(go())


def test_shorter_history_diverges_without_writing(env) -> None:  # type: ignore[no-untyped-def]
    from legion.facts import FactsDiverged, stored_facts, sync_facts

    async def go() -> tuple[bool, int, int]:
        st = await env.store()
        try:
            full, _ = build_facts(V)
            await sync_facts(st, full)
            short, _ = build_facts(V[:2])  # 例如讀到比較舊的分支
            try:
                await sync_facts(st, short)
                raised = False
            except FactsDiverged as e:
                raised = "--source" in str(e)  # 錯誤訊息要給出不違反只追加的救法
            other = await sync_facts(st, short, source="inbox-b")  # 另開一份，舊的原樣保留
            return raised, len(await stored_facts(st)), other.inserted
        finally:
            await st.close()

    raised, kept, other = asyncio.run(go())
    assert raised and kept == len(build_facts(V)[0]) and other == len(build_facts(V[:2])[0])


def test_ref_selects_history() -> None:
    from legion.facts import load_versions_sync

    main = load_versions_sync()
    first = load_versions_sync(ref=main[0].commit)
    assert [v.commit for v in first] == [main[0].commit]
    with pytest.raises(ValueError):
        load_versions_sync(ref="--all")
    with pytest.raises(RuntimeError):
        load_versions_sync(ref="no-such-ref-xyz")


def test_cli_rejects_bad_source(env) -> None:  # type: ignore[no-untyped-def]
    from legion.cli import main

    assert main(["--schema", env.schema, "facts", "--sync", "--source", "Bad Name"]) == 2


def test_brief_survives_facts_failure_and_shows_it(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import legion.facts as facts_mod
    from legion.brief import build

    async def boom(*a: object, **k: object) -> list[Version]:
        raise RuntimeError("git 壞了")

    monkeypatch.setattr(facts_mod, "load_versions", boom)

    async def go() -> tuple[dict[str, object], str]:
        st = await env.store()
        try:
            b, path = await build(env.settings, st)
            return b, path.read_text(encoding="utf-8")
        finally:
            await st.close()

    b, md = asyncio.run(go())
    assert "git 壞了" in str(b["facts_error"]) and "facts_sync" not in b
    assert "事實帳同步停住" in md and "事實帳同步停住" in str(b["headline"])


def test_timeline_flags_failed_versions_and_retable() -> None:
    from legion.facts import timeline

    other = "## 已決定\n\n| # | 決定 | 執行結果 | 證據 |\n|---|---|---|---|\n| D1 | 用 sonnet | ✅ | x |"
    vs = [V[0], _v(1, "## 壞掉\n\n| a |\n|---|\n| 1 | 2 |"), _v(2, other)]
    facts, failures = build_facts(vs)
    tl = timeline(vs, facts, failures=failures)
    assert [v.failed for v in tl.versions] == [False, True, False]
    d1 = [f for f in tl.facts if f.k == "D1"]
    assert d1[-1].o == "revise" and d1[-1].x  # 換到欄位不同的表：標成換表，不算改原句
    plain, _ = build_facts(V[:2])
    assert not any(f.x for f in timeline(V[:2], plain).facts)  # 同一張表裡改字：x 為 False


def test_revise_stats_restructure_matches_timeline_retable() -> None:
    """統計的 restructure 和頁面的「換表」必須是同一件事（第一步的統計曾因表頭查錯版本多算）。"""
    from legion.facts import revise_stats, timeline

    versions = asyncio.run(load_versions())
    facts, failures = build_facts(versions)
    retable = sum(f.x for f in timeline(versions, facts, failures=failures).facts)
    assert revise_stats(facts).get("restructure", 0) == retable


def test_header_rename_then_real_edit_is_overwrite_not_retable() -> None:
    """複查發現：某版只改欄名、下一版才真的改原句，不能被藏成「換表」。"""
    from legion.facts import revise_stats, timeline

    h0 = "## 已決定\n\n| # | 決定 | 結果 |\n|---|---|---|\n"
    h1 = "## 已決定\n\n| # | 決定 | 執行結果 |\n|---|---|---|\n"
    vs = [_v(0, h0 + "| D1 | 用 sonnet | ⏳ |"), _v(1, h1 + "| D1 | 用 sonnet | ⏳ |"), _v(2, h1 + "| D1 | 改用 opus | ⏳ |")]
    facts, failures = build_facts(vs)
    assert revise_stats(facts) == {"決定:overwrite": 1}
    assert not any(f.x for f in timeline(vs, facts, failures=failures).facts)
    # 對照：同一版裡整列搬到欄位不同的表，才算換表
    other = "## 已決定\n\n| # | 決定 | 執行結果 | 證據 |\n|---|---|---|---|\n| D1 | 用 sonnet | ⏳ | x |"
    facts2, _ = build_facts([vs[0], _v(1, other)])
    assert revise_stats(facts2) == {"restructure": 1}


def test_concurrent_sync_does_not_collide(env) -> None:  # type: ignore[no-untyped-def]
    from legion.facts import stored_facts, sync_facts

    async def go() -> tuple[list[int], int]:
        facts, _ = build_facts(V)
        stores = [await env.store() for _ in range(3)]
        try:
            res = await asyncio.gather(*(sync_facts(st, facts) for st in stores))
            return [r.inserted for r in res], len(await stored_facts(stores[0]))
        finally:
            for st in stores:
                await st.close()

    inserted, total = asyncio.run(go())
    assert sorted(inserted) == [0, 0, len(build_facts(V)[0])] and total == len(build_facts(V)[0])


def test_cli_sync_from_non_main_ref_requires_source(env) -> None:  # type: ignore[no-untyped-def]
    from legion.cli import main
    from legion.facts import load_versions_sync

    first = load_versions_sync()[0].commit
    assert main(["--schema", env.schema, "facts", "--sync", "--ref", first]) == 2
