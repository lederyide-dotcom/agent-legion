"""PM 指標、輪次報告、晨報 pm 區塊（spec_pm_agent.md 第 8～10 項）。"""
from __future__ import annotations

import asyncio
import csv
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from conftest import Env

from legion import pm
from legion.brief import headline, render
from legion.mobile import export_vault

TPE = pm.TPE
UTC = timezone.utc


def T(s: str) -> datetime:
    """'12-08 10:00' → 2026-12-08 10:00 台北時間。"""
    return datetime.strptime(f"2026-{s}", "%Y-%m-%d %H:%M").replace(tzinfo=TPE)


def _events() -> list[dict[str, Any]]:
    raw: list[tuple[datetime, str, str | None, str | None, dict[str, Any]]] = [
        # 請示
        (T("12-05 10:00"), "ask", "r0", "owui/Q-1", {"options": ["A"], "recommend": "A"}),  # 上週，一直沒回
        (T("12-08 10:00"), "ask", "r1", "pm/P-1", {"options": ["A", "B"], "recommend": "A", "legion_task_ids": ["T-1"]}),
        (T("12-08 10:00"), "ask", "r1", "pm/P-2", {"options": ["A"], "recommend": "A"}),
        (T("12-10 09:00"), "ask", "r2", "legion/D-9", {"options": ["A"], "recommend": "A"}),
        (datetime(2026, 12, 13, 15, 30, tzinfo=UTC), "ask", "r3", "legion/Z", {"options": ["A"], "recommend": "A"}),
        (T("12-08 16:05"), "answer", "r1", "pm/P-1", {"choice": "A", "answered_at": "2026-12-08T16:00:00+08:00"}),
        (T("12-09 12:00"), "answer", "r1", "pm/P-1", {"choice": "B", "answered_at": "2026-12-09T12:00:00+08:00"}),
        (T("12-15 09:00"), "answer", "r2", "legion/D-9", {"choice": "A", "answered_at": "2026-12-15T08:00:00+08:00"}),
        # legion/A1：一次通過
        (T("12-08 11:00"), "dispatch", "r1", "legion/A1", {"model": "sonnet", "repo": "D:\\a", "tokens": 100,
                                                           "duration_s": 10, "cost_usd": 0.5}),
        (T("12-08 12:00"), "verify", "r1", "legion/A1", {"claimed_pass": True, "result": "pass", "overturned": False,
                                                         "rerun_cmd": "x", "tokens": 50}),
        (T("12-08 13:00"), "review", "r1", "legion/A1", {"must_fix": 0, "reviewer_session": "s"}),
        (T("12-09 10:00"), "close", "r1", "legion/A1", {"outcome": "done"}),
        # owui/A1（和 legion/A1 同編號、不同專案）：第一次被推翻
        (T("12-08 11:00"), "dispatch", "r1", "owui/A1", {"model": "sonnet", "repo": "D:\\b", "tokens": 300,
                                                         "duration_s": 30}),
        (T("12-08 12:30"), "verify", "r1", "owui/A1", {"claimed_pass": True, "result": "fail", "overturned": True,
                                                       "rerun_cmd": "x"}),
        (T("12-09 12:30"), "verify", "r1", "owui/A1", {"claimed_pass": True, "result": "pass", "overturned": False,
                                                       "rerun_cmd": "x"}),
        (T("12-09 13:00"), "review", "r1", "owui/A1", {"must_fix": 0, "reviewer_session": "s"}),
        (T("12-10 10:00"), "close", "r1", "owui/A1", {"outcome": "done"}),
        # air/X：沒有審查 → 不算一次通過；沒有任何用量欄位
        (T("12-10 11:00"), "verify", "r2", "air/X", {"claimed_pass": False, "result": "pass", "overturned": False,
                                                     "rerun_cmd": "x"}),
        (T("12-11 10:00"), "close", "r2", "air/X", {"outcome": "done"}),
        # legion/A2：放棄
        (T("12-09 11:00"), "dispatch", "r1", "legion/A2", {"model": "haiku", "repo": "D:\\a", "tokens": 1000}),
        (T("12-11 11:00"), "close", "r2", "legion/A2", {"outcome": "dropped"}),
        # legion/A3：派出未結
        (T("12-12 11:00"), "dispatch", "r2", "legion/A3", {"model": "sonnet", "repo": "D:\\a"}),
        # legion/A4：上週被推翻，不算本週
        (T("12-05 11:00"), "verify", "r0", "legion/A4", {"claimed_pass": True, "result": "fail", "overturned": True,
                                                         "rerun_cmd": "x"}),
    ]
    return [{"id": i, "ts": ts, "kind": k, "round_id": r, "item_id": it, "detail": d}
            for i, (ts, k, r, it, d) in enumerate(raw, 1)]


TOUCHES = [
    {"task_id": "T-1", "ts": T("12-08 12:00")},  # 已被 PM 請示 r1 涵蓋 → 不重複算
    {"task_id": "T-2", "ts": T("12-09 12:00")},
    {"task_id": "T-4", "ts": datetime(2026, 12, 6, 16, 30, tzinfo=UTC)},  # ＝12-07 00:30 台北，本週
    {"task_id": "T-3", "ts": T("12-15 12:00")},  # 下週
]


def test_metrics_match_hand_calculation() -> None:
    m = pm.compute_metrics(_events(), TOUCHES, "2026-W50")  # 2026-12-07 00:00 ～ 12-14 00:00（台北）
    # 打擾：本週有 ask 的輪次 r1、r2、r3（r3 是 UTC 15:30＝台北 23:30，仍在本週）＝3；
    #       human_touch 本週 T-1（被涵蓋，排除）、T-2、T-4（UTC 前一天、台北本週）＝2 → 5
    assert m["interruptions"] == 5 and m["ask_items"] == 4 and m["legion_touches_counted"] == 2
    # 一次通過：本週 done＝legion/A1、owui/A1、air/X；只有 legion/A1 首次 verify pass 且首次 review 必修 0 → 1/3
    assert m["first_pass_done_items"] == 3 and m["first_pass_rate"] == round(1 / 3, 4) and m["dropped_items"] == 1
    # 推翻：本週 claimed_pass=true 的 verify：legion/A1、owui/A1 兩次＝3；推翻 1（legion/A4 在上週不算）
    assert m["verify_claimed_pass"] == 3 and m["overturned"] == 1 and m["overturn_rate"] == round(1 / 3, 4)
    # 等人：本週有回覆＝pm/P-1（最早 answered_at 16:00 − ask 10:00＝6 小時；第二筆回覆不算）
    #       legion/D-9 的回覆在下週 → 截至週末未回；未回＝pm/P-2、legion/D-9、owui/Q-1、legion/Z＝4
    #       最久＝owui/Q-1：12-14 00:00 − 12-05 10:00＝8 天 14 小時＝8.58 天
    assert m["wait_avg_h"] == 6.0 and m["answered"] == 1
    assert m["unanswered_at_end"] == 4 and m["oldest_unanswered_days"] == 8.58
    # 花費：本週 close 的 4 項（含放棄的 legion/A2）
    #   tokens：legion/A1 100+50＝150、owui/A1 300、legion/A2 1000；air/X 全缺 → 中位數 300、最大 1000、缺 1
    #   duration_s：legion/A1 10、owui/A1 30 → 中位數 20、最大 30、缺 2；cost_usd：只有 legion/A1 0.5、缺 3
    c = m["cost_per_item"]
    assert c["tokens"] == {"median": 300.0, "max": 1000.0, "missing_items": 1}
    assert c["duration_s"] == {"median": 20.0, "max": 30.0, "missing_items": 2}
    assert c["cost_usd"] == {"median": 0.5, "max": 0.5, "missing_items": 3}
    assert m["closed_items"] == 4 and m["in_progress_items"] == 1  # legion/A3


def test_metrics_empty_denominators_are_none() -> None:
    m = pm.compute_metrics([], [], "2026-W50")
    assert m["first_pass_rate"] is None and m["overturn_rate"] is None and m["wait_avg_h"] is None
    assert m["interruptions"] == 0 and m["cost_per_item"]["tokens"]["median"] is None


@pytest.mark.parametrize("bad", ["2026-50", "2026W50", "26-W50"])
def test_week_format(bad: str) -> None:
    with pytest.raises(pm.PMError):
        pm.week_bounds(bad)


def test_append_metrics_matches_header(tmp_path: Path) -> None:
    f = tmp_path / "metrics.csv"
    f.write_bytes(b"date,commit,metric,value,command\n2026-11-11,abc,x,1,cmd\n")
    n = pm.append_metrics(f, pm.compute_metrics(_events(), TOUCHES, "2026-W50"), "deadbee", "legion pm metrics")
    raw = f.read_bytes()
    assert b"\r\n" not in raw
    rows = list(csv.reader(raw.decode("utf-8").splitlines()))
    assert rows[0] == ["date", "commit", "metric", "value", "command"] and len(rows) == 2 + n
    assert all(len(r) == 5 for r in rows)
    assert ["2026-W50.pm.interruptions", "5"] == rows[2][2:4]
    bad = tmp_path / "bad.csv"
    bad.write_bytes(b"a,b\n")
    with pytest.raises(pm.PMError):
        pm.append_metrics(bad, pm.compute_metrics([], [], "2026-W50"), "x", "y")


# ───────── 輪次報告 ─────────

SNAP = {"at": "2026-12-13T10:00:00+08:00", "today": "2026-12-13", "portfolio_gaps": ["專案代號「空品」改用 air"],
        "pm": {"last_round": None, "open_dispatches": [], "open_asks": 0, "oldest_ask_days": None},
        "projects": [{"code": "legion", "name": "legion", "repo": "D:\\a", "public": False, "protected": [],
                      "missing": [], "items": [{"id": "legion/A1", "done": False}],
                      "signals": {"exists": True, "branch": "main", "head": "abcdef0123", "dirty": False,
                                  "default_branch": "main", "ahead_default": 0, "spec_unchecked": 3,
                                  "latest_verify": "2026-12-12", "progress_last_commit": "2026-12-12T10:00:00+08:00"}},
                     {"code": "air", "name": "空品", "repo": "F:\\x", "public": True, "protected": [], "missing": [],
                      "items": [], "signals": {"exists": False, "error": "不存在"}}]}
RANK = {"ai_next": [{"order": 1, "id": "legion/A1", "title": "做 A1", "reason": "無期限"}],
        "asks": [{"order": 1, "id": "air/A2", "title": "等決定", "reason": "等 David 處理"}], "blocked": []}


def test_report_written_to_vault_and_exported(env: Env) -> None:
    async def go() -> Path:
        st = await env.store()
        try:
            await pm.log_event(st, "round_start", "rpt1")
            await pm.log_event(st, "snapshot", "rpt1", None, SNAP)
            await pm.log_event(st, "rank", "rpt1", None, RANK)
            await pm.log_event(st, "ask", "rpt1", "pm/P-1", {"options": ["A", "B"], "recommend": "A"})
            with pytest.raises(pm.PMError, match="rank"):
                await pm.log_event(st, "snapshot", "rpt2", None, SNAP)
                await pm.write_report(st, env.settings, "rpt2")
            return await pm.write_report(st, env.settings, "rpt1")
        finally:
            await st.close()

    path = asyncio.run(go())
    assert path.parent == env.settings.ai_dir / "reports"
    assert re.fullmatch(r"pm-\d{4}-\d{2}-\d{2}-\d{6}-rpt1\.md", path.name)
    text = path.read_text(encoding="utf-8")
    for s in ("### legion（legion）", "### air（空品）", "## 本輪排序", "`legion/A1`", "## 等 David", "`air/A2`",
              "## 本輪請示", "`pm/P-1`", "## portfolio 欄位落差"):
        assert s in text, s
    docs = export_vault(env.settings.vault).docs
    assert any(d.path.endswith(path.name) for d in docs)


# ───────── 晨報 ─────────

BASE = {"date": "2026-12-13", "waiting": [], "recent_halts": [], "pending_merge": [], "missions": [], "cleanable": [],
        "cost_today": 0.0, "cost_yesterday": 0.12, "daily_budget": 2.0}


def test_headline_unchanged_without_schedule(monkeypatch: pytest.MonkeyPatch) -> None:
    before = headline(dict(BASE))
    pm_block = {"last_round": "2026-12-11T08:30:00+08:00", "last_round_gap_h": 50.0, "open_dispatches": [],
                "open_asks": 1, "oldest_ask_days": 2.0, "lock": {"held": False}, "expected_interval_h": None}
    assert headline(BASE | {"pm": pm_block}) == before  # 試跑後 50 小時沒跑、但沒排程 → 一字不差
    assert headline(BASE | {"pm": pm_block | {"expected_interval_h": 26.0}}).startswith("legion 晨報：PM 已 50 小時沒跑")
    assert "PM 請示最久 4 天未回" in headline(BASE | {"pm": pm_block | {"oldest_ask_days": 4.2}})
    assert "## 產品開發經理（PM）" in render(BASE | {"pm": pm_block})


def test_brief_block_reads_ledger(env: Env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LEGION_HEAVY_LOCK", str(tmp_path / "heavy.lock"))
    monkeypatch.setenv("LEGION_PM_EXPECTED_INTERVAL_H", "26")

    async def go() -> dict[str, Any]:
        st = await env.store()
        try:
            await pm.log_event(st, "round_start", "b1")
            await pm.log_event(st, "ask", "b1", "pm/P-1", {"options": ["A"], "recommend": "A"})
            await pm.log_event(st, "dispatch", "b1", "legion/A1", {"model": "s", "repo": "D:\\a"})
            return await pm.brief_block(st)
        finally:
            await st.close()

    b = asyncio.run(go())
    assert b["open_asks"] == 1 and b["open_dispatches"] == ["legion/A1"] and b["last_round_gap_h"] is not None
    assert b["lock"]["held"] is False and b["expected_interval_h"] == 26.0
    assert b["last_round_gap_h"] < 1 and pm.headline_parts(b) == []

    async def excl() -> dict[str, Any]:
        st = await env.store()
        try:
            return await pm.pm_status(st, exclude_round="b1")
        finally:
            await st.close()

    assert asyncio.run(excl())["last_round"] is None  # 進行中的這一輪不算「上一輪」
    assert (datetime.now(TPE) - datetime.fromisoformat(b["last_round"])) < timedelta(minutes=5)
