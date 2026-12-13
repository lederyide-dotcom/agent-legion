"""PM 帳本 pm_events（spec_pm_agent.md 第 1、2 項）：只追加、CHECK 約束、入帳欄位檢查、--detail-file。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import psycopg
import pytest
from conftest import Env

from legion import pm
from legion.cli import main
from legion.db import Store

OK: dict[str, tuple[str | None, dict[str, Any]]] = {
    # kind: (item_id, 完整 detail)
    "round_start": (None, {}),
    "round_end": (None, {}),
    "dispatch": ("legion/A27", {"model": "sonnet", "repo": "D:\\202611_agent-legion", "tokens": 1200}),
    "verify": ("legion/A27", {"claimed_pass": True, "result": "pass", "overturned": False, "rerun_cmd": "pytest -q"}),
    "review": ("legion/A27", {"must_fix": 0, "reviewer_session": "rev-1"}),
    "close": ("legion/A27", {"outcome": "done"}),
    "ask": ("pm/P-1", {"options": ["A", "B"], "recommend": "A"}),
    "snapshot": (None, {"projects": []}),
    "rank": (None, {"ai_next": []}),
    "resources": (None, {"heavy_ok": True}),
    "guard": (None, {"mode": "record", "state": {}}),
}
REQUIRED = {
    "dispatch": ["model", "repo"], "verify": ["claimed_pass", "result", "overturned", "rerun_cmd"],
    "review": ["must_fix", "reviewer_session"], "close": ["outcome"], "ask": ["options", "recommend"],
}


async def _count(st: Store) -> int:
    cur = await st.conn.execute("SELECT count(*) AS n FROM pm_events")
    row = await cur.fetchone()
    return int(row["n"]) if row else -1


async def _raises(st: Store, sql: str, params: tuple[Any, ...] = (), exc: type[Exception] = psycopg.Error) -> bool:
    try:
        async with st.conn.transaction():
            await st.conn.execute(sql, params)
    except exc:
        return True
    return False


def test_pm_events_append_only_and_checks(env: Env) -> None:
    async def go() -> dict[str, Any]:
        st = await env.store()
        try:
            await pm.log_event(st, "round_start", "r1")
            blocked = [await _raises(st, q, exc=psycopg.errors.RaiseException) for q in
                       ("UPDATE pm_events SET kind = 'round_end'", "DELETE FROM pm_events", "TRUNCATE pm_events")]
            ins = "INSERT INTO pm_events (round_id, kind, project, item_id) VALUES (%s, %s, %s, %s)"
            checks = [
                await _raises(st, ins, ("r1", "nope", None, None), psycopg.errors.CheckViolation),   # kind 不在清單
                await _raises(st, ins, (None, "dispatch", "legion", "legion/A1"), psycopg.errors.CheckViolation),
                await _raises(st, ins, ("2026-12-13T10:00", "round_start", None, None), psycopg.errors.CheckViolation),
                await _raises(st, ins, ("r/1", "round_start", None, None), psycopg.errors.CheckViolation),
                await _raises(st, ins, ("r1", "close", None, "A1"), psycopg.errors.CheckViolation),  # 無斜線
                await _raises(st, ins, ("r1", "close", "owui", "legion/A1"), psycopg.errors.CheckViolation),
                await _raises(st, ins, ("r1", "close", None, "legion/A1"), psycopg.errors.CheckViolation),  # 缺 project
                await _raises(st, ins, ("r1\n", "round_start", None, None), psycopg.errors.CheckViolation),
            ]
            lock_ok = not await _raises(st, ins, (None, "lock_acquire", None, None))
            await st.init_schema()  # 冪等
            return {"blocked": blocked, "checks": checks, "lock_ok": lock_ok, "n": await _count(st)}
        finally:
            await st.close()

    r = asyncio.run(go())
    assert r["blocked"] == [True, True, True]
    assert r["checks"] == [True] * 8
    assert r["lock_ok"] is True and r["n"] == 2


@pytest.mark.parametrize("kind", sorted(OK))
def test_complete_event_roundtrips(env: Env, kind: str) -> None:
    item, detail = OK[kind]

    async def go() -> dict[str, Any]:
        st = await env.store()
        try:
            await pm.log_event(st, kind, "r1", item, detail)
            ev = (await pm.fetch_events(st, round_id="r1"))[-1]
            return ev
        finally:
            await st.close()

    ev = asyncio.run(go())
    assert ev["kind"] == kind and ev["detail"] == detail and ev["item_id"] == item
    assert ev["project"] == (item.split("/")[0] if item else None)


CASES: list[tuple[str, str, str | None, str | None, dict[str, Any]]] = []
for k, keys in REQUIRED.items():
    for key in keys:
        d = dict(OK[k][1])
        d.pop(key)
        CASES.append((f"{k}-missing-{key}", k, "r1", OK[k][0], d))
CASES += [
    ("dispatch-no-item", "dispatch", "r1", None, OK["dispatch"][1]),
    ("item-no-slash", "close", "r1", "A27", {"outcome": "done"}),
    ("no-round", "close", None, "legion/A27", {"outcome": "done"}),
    ("round-with-colon", "round_start", "2026-12-13T10:00", None, {}),
    ("dispatch-relative-repo", "dispatch", "r1", "legion/A27", {"model": "sonnet", "repo": "repo"}),
    ("verify-overturn-without-claim", "verify", "r1", "legion/A27",
     {"claimed_pass": False, "result": "fail", "overturned": True, "rerun_cmd": "x"}),
    ("verify-claim-fail-not-overturned", "verify", "r1", "legion/A27",
     {"claimed_pass": True, "result": "fail", "overturned": False, "rerun_cmd": "x"}),
    ("review-negative", "review", "r1", "legion/A27", {"must_fix": -1, "reviewer_session": "x"}),
    ("close-bad-outcome", "close", "r1", "legion/A27", {"outcome": "ok"}),
    ("ask-empty-options", "ask", "r1", "pm/P-1", {"options": [], "recommend": "A"}),
    ("dispatch-bad-tokens", "dispatch", "r1", "legion/A27", {"model": "s", "repo": "D:\\x", "tokens": "many"}),
    ("lock-steal-no-previous", "lock_steal", None, None, {"owner": "a", "path": "p"}),
    ("snapshot-empty", "snapshot", "r1", None, {}),
    ("item-trailing-newline", "close", "r1", "legion/A27\n", {"outcome": "done"}),
    ("round-trailing-newline", "round_start", "r1\n", None, {}),
]


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_invalid_event_is_rejected_and_not_written(env: Env, case: tuple[Any, ...]) -> None:
    _, kind, rnd, item, detail = case

    async def go() -> tuple[bool, int]:
        st = await env.store()
        try:
            try:
                await pm.log_event(st, kind, rnd, item, detail)
                return False, await _count(st)
            except pm.PMError:
                return True, await _count(st)
        finally:
            await st.close()

    rejected, n = asyncio.run(go())
    assert rejected and n == 0


def test_overturned_allowed_when_claimed_and_numbers_differ(env: Env) -> None:
    """claimed_pass=true、result=pass 時 overturned 可真（數值與回報差超過 5%）。"""
    async def go() -> int:
        st = await env.store()
        try:
            return await pm.log_event(st, "verify", "r1", "legion/A27",
                                      {"claimed_pass": True, "result": "pass", "overturned": True, "rerun_cmd": "x"})
        finally:
            await st.close()

    assert asyncio.run(go()) > 0


def test_answer_needs_matching_ask_and_not_earlier(env: Env) -> None:
    async def go() -> list[bool]:
        st = await env.store()
        out = []
        try:
            for item, at in (("pm/P-9", "2026-12-13T10:00:00+08:00"),):  # 沒有 ask
                try:
                    await pm.log_event(st, "answer", "r1", item, {"choice": "A", "answered_at": at})
                    out.append(False)
                except pm.PMError:
                    out.append(True)
            await pm.log_event(st, "ask", "r1", "pm/P-1", {"options": ["A"], "recommend": "A"})
            try:
                await pm.log_event(st, "answer", "r1", "pm/P-1", {"choice": "A", "answered_at": "2000-01-01T00:00:00+08:00"})
                out.append(False)
            except pm.PMError:
                out.append(True)
            await pm.log_event(st, "answer", "r1", "pm/P-1", {"choice": "A", "answered_at": pm.now_tpe().isoformat()})
            out.append(await _count(st) == 2)
            return out
        finally:
            await st.close()

    assert asyncio.run(go()) == [True, True, True]


def test_cli_log_detail_file_equals_detail(env: Env, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    d = {"model": "sonnet", "repo": "D:\\202611_agent-legion", "note": "大 JSON 用檔案"}
    f = tmp_path / "d.json"
    f.write_bytes(json.dumps(d, ensure_ascii=False).encode("utf-8"))
    base = ["--schema", env.schema, "pm", "log", "dispatch", "--round", "r1", "--item", "legion/A27"]
    assert main([*base, "--detail-file", str(f)]) == 0
    assert main([*base, "--detail", json.dumps(d, ensure_ascii=False)]) == 0
    assert main([*base, "--detail", "{not json"]) == 2
    assert main(["--schema", env.schema, "pm", "log", "close", "--round", "r1", "--item", "legion/A27",
                 "--detail", "{}"]) == 2
    capsys.readouterr()

    async def go() -> list[dict[str, Any]]:
        st = await env.store()
        try:
            return await pm.fetch_events(st)
        finally:
            await st.close()

    evs = asyncio.run(go())
    assert [e["detail"] for e in evs] == [d, d]
