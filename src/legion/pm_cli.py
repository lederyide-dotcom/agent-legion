"""`legion pm` 子命令：解析參數與輸出（邏輯在 pm.py）。錯誤分兩種：PMError → exit 2；guard 發現非預期變更 → exit 1。"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import psycopg

from . import pm
from .config import PROJECT_ROOT, Settings
from .db import Store


def add_parser(sub: Any) -> None:
    p = sub.add_parser("pm", help="產品開發經理：跨專案快照、排序、資源、共用鎖、防寫錯 repo、只追加帳本、指標、輪次報告"
                                   "（不呼叫模型、不花額度）")
    ps = p.add_subparsers(dest="pm_cmd", required=True)
    lg = ps.add_parser("log", help="入帳一筆事件（欄位規則見 03_docs/spec_pm_agent.md）")
    lg.add_argument("kind", choices=pm.KINDS)
    lg.add_argument("--round", dest="round_id", help="輪次編號（英數、底線、連字號；lock_* 以外必填）")
    lg.add_argument("--item", help="專案代號/編號，例如 legion/A27")
    g = lg.add_mutually_exclusive_group()
    g.add_argument("--detail", help="JSON 物件")
    g.add_argument("--detail-file", help="JSON 檔路徑（大的 JSON 用這個；Windows 命令列有長度上限）")
    for name, hlp in (("snapshot", "跨專案快照（portfolio.md＋各 repo 唯讀 git＋Legion DB＋PM 帳）"),
                      ("rank", "依規則排出 ai_next／asks／blocked"),
                      ("resources", "GPU／RAM／CPU／磁碟與能否開重工作")):
        sp = ps.add_parser(name, help=hlp)
        sp.add_argument("--round", dest="round_id", help="給了就把輸出寫進 pm_events")
        if name in ("snapshot", "rank", "resources"):
            sp.add_argument("--out", help="輸出另存到這個檔案（UTF-8）")
        if name == "rank":
            sp.add_argument("--snapshot", help="讀這個快照檔；沒給就用同一輪最近一筆 snapshot 事件")
    lk = ps.add_parser("lock", help="共用重工作鎖（路徑由 LEGION_HEAVY_LOCK 提供）")
    lk.add_argument("action", choices=("acquire", "release", "status"))
    lk.add_argument("--owner", help="持有者代號（acquire／release 必填）")
    lk.add_argument("--project", default="")
    lk.add_argument("--task", default="")
    lk.add_argument("--ttl", type=int, default=pm.DEFAULT_TTL_MIN, help="分鐘，預設 90")
    lk.add_argument("--steal-stale", action="store_true", help="鎖已過期時才搶，並入帳 lock_steal")
    lk.add_argument("--round", dest="round_id")
    gd = ps.add_parser("guard", help="記錄／比對所有 portfolio repo 的 HEAD、分支、porcelain 雜湊")
    m = gd.add_mutually_exclusive_group(required=True)
    m.add_argument("--record", action="store_true")
    m.add_argument("--check", action="store_true")
    gd.add_argument("--round", dest="round_id", required=True)
    gd.add_argument("--expect", action="append", default=[], help="<代號>:<分支>，本輪預期會變的 repo（可重複）")
    mt = ps.add_parser("metrics", help="五項指標（台北時區、ISO 週）")
    mt.add_argument("--week", required=True, help="YYYY-Www，例如 2026-W50")
    mt.add_argument("--append-metrics", action="store_true", help="追加到 02_data/metrics.csv")
    rp = ps.add_parser("report", help="把該輪事件整理成 vault/AI/reports/pm-*.md")
    rp.add_argument("--round", dest="round_id", required=True)
    rc = ps.add_parser("reconcile", help="總表對帳：列出未完成但 git 已有完成跡象的待辦（唯讀，不改總表、不連 DB）")
    rc.add_argument("--out", help="輸出另存到這個檔案（UTF-8）")


def _print(obj: Any, out: str | None = None) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2, default=str)
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes((text + "\n").encode("utf-8"))
    print(text)


async def _store(s: Settings) -> Store:
    st = await Store.connect(s.dsn, s.schema_name)
    await st.init_schema()
    return st


async def _with(s: Settings, fn: Callable[[Store], Awaitable[int]]) -> int:
    st = await _store(s)
    try:
        return await fn(st)
    finally:
        await st.close()


def _commit() -> str:
    r = subprocess.run(["git", "-C", str(PROJECT_ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() or "unknown"


def run(args: argparse.Namespace, s: Settings) -> int:
    try:
        return _run(args, s)
    except pm.PMError as e:
        print(f"pm：{e}", file=sys.stderr)
        return 2


def _run(args: argparse.Namespace, s: Settings) -> int:
    c = args.pm_cmd
    if c == "log":
        if args.detail_file:
            raw = Path(args.detail_file).read_text(encoding="utf-8-sig")
        else:
            raw = args.detail or "{}"
        try:
            detail = json.loads(raw)
        except json.JSONDecodeError as e:
            raise pm.PMError(f"detail 不是合法 JSON：{e}") from e

        async def do_log(st: Store) -> int:
            i = await pm.log_event(st, args.kind, args.round_id, args.item, detail)
            _print({"id": i, "kind": args.kind, "round_id": args.round_id, "item_id": args.item})
            return 0

        return asyncio.run(_with(s, do_log))

    if c == "reconcile":
        _print(pm.reconcile(pm.load_portfolio()), args.out)
        return 0

    if c == "snapshot":
        pf = pm.load_portfolio()

        async def do_snap(st: Store) -> int:
            snap = await pm.snapshot(st, pf, round_id=args.round_id)
            if args.round_id:
                await pm.log_event(st, "snapshot", args.round_id, None, json.loads(json.dumps(snap, default=str)))
            _print(snap, args.out)
            return 0

        return asyncio.run(_with(s, do_snap))

    if c == "rank":
        async def do_rank(st: Store) -> int:
            if args.snapshot:
                snap = json.loads(Path(args.snapshot).read_text(encoding="utf-8-sig"))
            else:
                if not args.round_id:
                    raise pm.PMError("沒給 --snapshot 時要給 --round（用同一輪最近一筆 snapshot 事件）")
                evs = await pm.fetch_events(st, round_id=args.round_id, kinds=["snapshot"])
                if not evs:
                    raise pm.PMError(f"輪次 {args.round_id} 沒有 snapshot 事件（先執行 legion pm snapshot --round）")
                snap = evs[-1]["detail"]
            r = pm.rank(snap)
            if args.round_id:
                await pm.log_event(st, "rank", args.round_id, None, r)
            _print(r, args.out)
            return 0

        return asyncio.run(_with(s, do_rank))

    if c == "resources":
        r = pm.resources()
        if args.round_id:
            async def do_res(st: Store) -> int:
                await pm.log_event(st, "resources", args.round_id, None, r)
                return 0

            asyncio.run(_with(s, do_res))
        _print(r, args.out)
        return 0

    if c == "lock":
        return _lock(args, s)

    if c == "guard":
        pf = pm.load_portfolio()
        expect: dict[str, str] = {}
        for e in args.expect:
            if ":" not in e:
                raise pm.PMError(f"--expect 格式是 <代號>:<分支>：{e}")
            code, br = e.split(":", 1)
            expect[code] = br

        async def do_guard(st: Store) -> int:
            state = await asyncio.to_thread(pm.guard_state, pf)
            if args.record:
                d: dict[str, Any] = {"mode": "record", "state": state}
                await pm.log_event(st, "guard", args.round_id, None, d)
                _print(d)
                return 0
            recs = [e for e in await pm.fetch_events(st, round_id=args.round_id, kinds=["guard"])
                    if e["detail"].get("mode") == "record"]
            if not recs:
                raise pm.PMError(f"輪次 {args.round_id} 沒有 guard --record（開輪時先記錄）")
            d = {"mode": "check", **pm.guard_compare(recs[-1]["detail"]["state"], state, expect), "expect": expect}
            await pm.log_event(st, "guard", args.round_id, None, d)
            _print(d)
            return 1 if d["unexpected"] else 0

        return asyncio.run(_with(s, do_guard))

    if c == "metrics":
        pm.week_bounds(args.week)  # 先驗格式

        async def do_metrics(st: Store) -> int:
            evs = await pm.fetch_events(st)
            cur = await st.conn.execute("SELECT task_id, ts FROM task_events WHERE kind = 'human_touch'")
            touches = [dict(r) for r in await cur.fetchall()]
            m = pm.compute_metrics(evs, touches, args.week)
            if args.append_metrics:
                n = pm.append_metrics(s.data_dir / "metrics.csv", m, _commit(),
                                      f"legion pm metrics --week {args.week} --append-metrics")
                m["appended_rows"] = n
            _print(m)
            return 0

        return asyncio.run(_with(s, do_metrics))

    if c == "report":
        async def do_report(st: Store) -> int:
            path = await pm.write_report(st, s, args.round_id)
            _print({"report": str(path)})
            return 0

        return asyncio.run(_with(s, do_report))
    raise pm.PMError(f"未知子命令：{c}")


def _lock(args: argparse.Namespace, s: Settings) -> int:
    path = pm.lock_path()
    if args.action == "status":
        _print(pm.lock_status(path))
        return 0
    if not args.owner:
        raise pm.PMError(f"lock {args.action} 要給 --owner")
    detail = {"owner": args.owner, "path": str(path), "project": args.project, "task": args.task}

    async def log(kind: str, d: dict[str, Any]) -> None:
        st = await _store(s)
        try:
            await pm.log_event(st, kind, args.round_id, None, d)
        finally:
            await st.close()

    if args.action == "acquire":
        errs = pm.validate_event("lock_acquire", args.round_id, None, detail)  # 先檢查欄位，避免「先建鎖再刪」
        if errs:
            raise pm.PMError("；".join(errs))
        if args.steal_stale:
            ok, prev = pm.lock_steal(path, args.owner, args.project, args.task, args.ttl)
            kind, d = "lock_steal", {**detail, "previous": prev}
        else:
            ok, prev = pm.lock_acquire(path, args.owner, args.project, args.task, args.ttl), None
            kind, d = "lock_acquire", detail
        if not ok:
            _print({"acquired": False, "status": pm.lock_status(path)})
            return 1
        if prev is None and kind == "lock_steal":
            kind, d = "lock_acquire", detail  # 本來就沒人持鎖：當一般取鎖記
        try:
            asyncio.run(log(kind, d))
        except BaseException as e:
            # 入帳失敗（含欄位檢查 PMError、schema 名稱 ValueError、中斷）就不持鎖：先刪掉剛建立的鎖檔
            removed, msg = pm.lock_release(path, args.owner)
            state = "已刪除鎖檔" if removed else f"鎖檔刪除失敗（{msg}），請手動確認 {path}"
            print(f"pm：鎖已建立但入帳失敗，{state}：{type(e).__name__}：{e}", file=sys.stderr)
            if isinstance(e, (psycopg.Error, OSError)):
                return 1
            raise
        _print({"acquired": True, "kind": kind, "status": pm.lock_status(path)})
        return 0
    ok, msg = pm.lock_release(path, args.owner)
    if not ok:
        print(f"pm：無法釋放：{msg}", file=sys.stderr)
        return 1
    try:
        asyncio.run(log("lock_release", detail))
    except (psycopg.Error, OSError) as e:
        print(f"pm：鎖已釋放，但入帳失敗（只警告）：{type(e).__name__}：{e}", file=sys.stderr)
    _print({"released": True})
    return 0
