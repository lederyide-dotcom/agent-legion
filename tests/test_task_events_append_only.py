"""task_events 只追加（D-1 B，2026-12-12）：UPDATE／DELETE／TRUNCATE 被 trigger 擋下，INSERT 與狀態轉移照常。"""
from __future__ import annotations

import asyncio

import psycopg
from conftest import Env

from legion.db import Store
from legion.models import State, Task


async def _blocked(st: Store, sql: str) -> bool:
    try:
        async with st.conn.transaction():
            await st.conn.execute(sql)
    except psycopg.errors.RaiseException as exc:
        return "task_events 只追加" in str(exc)
    return False


def test_task_events_is_append_only(env: Env) -> None:
    async def go() -> dict[str, object]:
        st = await env.store()
        try:
            t = await st.insert_task(Task(id="T-9001", title="只追加測試", state=State.INBOX, doc_status="x"))
            t = await st.transition(t, State.PLAN, {"why": "test"})  # INSERT 照常
            await st.add_event(t.id, "note", {"k": 1})
            before = [e.model_dump() for e in await st.events(t.id)]
            blocked = [
                await _blocked(st, "UPDATE task_events SET kind = 'x'"),
                await _blocked(st, "DELETE FROM task_events"),
                await _blocked(st, "TRUNCATE task_events"),
            ]
            after = [e.model_dump() for e in await st.events(t.id)]
            await st.init_schema()  # 冪等：再跑一次不出錯、不改資料
            again = [e.model_dump() for e in await st.events(t.id)]
            return {"kinds": [e["kind"] for e in before], "blocked": blocked, "same": before == after == again,
                    "state": (await st.get_task(t.id)).state}
        finally:
            await st.close()

    r = asyncio.run(go())
    assert r["kinds"] == ["created", "transition", "note"]
    assert r["blocked"] == [True, True, True]
    assert r["same"] is True and r["state"] == State.PLAN


def test_drop_schema_still_works_with_trigger(env: Env) -> None:
    """測試、demo、bench 用 DROP SCHEMA 清理：trigger 不能擋住它。"""
    async def go() -> bool:
        st = await Store.connect(env.settings.dsn, env.schema + "_drop")
        try:
            await st.init_schema()
            t = await st.insert_task(Task(id="T-9002", title="drop", state=State.INBOX, doc_status="x"))
            await st.transition(t, State.PLAN)
            await st.drop_schema()
            cur = await st.conn.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", (env.schema + "_drop",))
            return await cur.fetchone() is None
        finally:
            try:
                await st.drop_schema()  # 中途失敗也不留下 schema（IF EXISTS，已刪則無動作）
            finally:
                await st.close()

    assert asyncio.run(go()) is True
