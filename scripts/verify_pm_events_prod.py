"""正式庫套用 pm_events 並驗證只追加（spec_pm_agent.md 驗收「帳本只追加（正式庫）」）。

做法：記下 task_events／facts／pm_events 筆數 → init_schema（冪等套用 DDL）→ 查 pg_trigger 三個 trigger 存在且啟用
→ 單一交易內 INSERT 一筆 pm_events，再用 SAVEPOINT 逐一試 UPDATE／DELETE／TRUNCATE（都應被 trigger 擋下）→ ROLLBACK
→ 再記筆數，前後必須相同。正式庫不留下任何測試資料。
用法：.venv\\Scripts\\python.exe scripts\\verify_pm_events_prod.py [--schema legion] [--out 02_data\\pm_prod_check.json]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from legion.config import Settings  # noqa: E402
from legion.db import Store  # noqa: E402


async def _counts(st: Store) -> dict[str, int | None]:
    out: dict[str, int | None] = {}
    for t in ("task_events", "facts", "pm_events"):
        cur = await st.conn.execute("SELECT to_regclass(%s) AS r", (f'"{st.schema}".{t}',))
        row = await cur.fetchone()
        if not row or row["r"] is None:
            out[t] = None
            continue
        cur = await st.conn.execute(f"SELECT count(*) AS n FROM {t}")
        r2 = await cur.fetchone()
        out[t] = int(r2["n"]) if r2 else None
    return out


async def main(schema: str) -> dict[str, Any]:
    s = Settings(schema_name=schema)
    st = await Store.connect(s.dsn, schema)
    try:
        before = await _counts(st)
        await st.init_schema()
        cur = await st.conn.execute(
            "SELECT tgname, tgenabled FROM pg_trigger WHERE tgrelid = %s::regclass AND NOT tgisinternal ORDER BY tgname",
            (f'"{schema}".pm_events',))
        triggers = {r["tgname"]: r["tgenabled"] for r in await cur.fetchall()}
        blocked: dict[str, bool] = {}
        inserted = False
        try:
            async with st.conn.transaction():
                await st.conn.execute("INSERT INTO pm_events (round_id, kind) VALUES ('prodcheck', 'round_start')")
                inserted = True
                for name, sql in (("update", "UPDATE pm_events SET kind = 'round_end'"),
                                  ("delete", "DELETE FROM pm_events"), ("truncate", "TRUNCATE pm_events")):
                    try:
                        async with st.conn.transaction():  # SAVEPOINT
                            await st.conn.execute(sql)
                        blocked[name] = False
                    except psycopg.errors.RaiseException as e:
                        blocked[name] = "pm_events 只追加" in str(e)
                raise _Rollback
        except _Rollback:
            pass
        after = await _counts(st)
    finally:
        await st.close()
    ok = (inserted and all(blocked.values()) and len(blocked) == 3
          and set(triggers) == {"pm_events_no_update_delete", "pm_events_no_truncate"}
          and all(v == "O" for v in triggers.values())
          and before["task_events"] == after["task_events"] and before["facts"] == after["facts"]
          and (before["pm_events"] in (None, after["pm_events"])))
    return {"schema": schema, "before": before, "after": after, "triggers": triggers, "inserted_in_tx": inserted,
            "blocked": blocked, "ok": ok}


class _Rollback(Exception):
    pass


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined]
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema", default="legion")
    ap.add_argument("--out")
    a = ap.parse_args()
    r = asyncio.run(main(a.schema))
    text = json.dumps(r, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_bytes((text + "\n").encode("utf-8"))
    print(text)
    raise SystemExit(0 if r["ok"] else 1)
