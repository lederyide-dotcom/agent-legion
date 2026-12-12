"""【設計用，不是正式功能】事實帳延伸的試跑（03_docs/design_facts_ext_20261212.md）。

只在暫存資料庫上跑：--dsn 必須指向臨時容器，連到正式 legion-db 的埠（55432）一律拒絕。
1. task_events 回填：方案 A（任務狀態投影）、方案 B（事件原樣 1:1）在記憶體推導，算筆數、雜湊、示例；
   再寫進暫存 DB 的 facts 表（source 加 -dryrun 後綴），確認 CHECK／trigger 都接受或擋下，讀回比對雜湊。
2. 決策「當時預期」欄：只讀 git 歷史（不改 inbox.md），在記憶體模擬加欄／加節各會產生幾筆事實，
   並查舊決策在「待掌舵」時期有沒有留下「建議」欄（可當事後補記的來源）。

用法：.venv\\Scripts\\python.exe scripts\\design_facts_ext_dryrun.py --dsn postgresql://...:55499/legion --out 02_data\\x.json
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from legion.db import Store
from legion.facts import RowBody, Version, build_facts, load_versions_sync, revise_stats

PROD_PORT = ":55432/"


class EvFact(BaseModel):
    """facts 表一列（不含 source、ingested_at）。"""
    model_config = ConfigDict(frozen=True)
    seq: int
    kind: str
    key: str
    body: dict[str, Any] | None
    recorded_at: datetime
    source_ref: str
    valid_from: datetime | None
    valid_known: bool
    supersedes: int | None


def plan_a(events: list[dict[str, Any]]) -> list[EvFact]:
    """任務狀態投影：key＝任務編號；created→assert、transition→revise；其他事件不入帳。"""
    out: list[EvFact] = []
    last: dict[str, int] = {}
    for e in events:
        if e["kind"] not in ("created", "transition"):
            continue
        kind = "assert" if e["kind"] == "created" else "revise"
        f = EvFact(seq=len(out), kind=kind, key=e["task_id"],
                   body={"state": e["to_state"], "from": e["from_state"], "event_id": e["id"]},
                   recorded_at=e["ts"], source_ref=f"task_events:{e['id']}", valid_from=e["ts"], valid_known=True,
                   supersedes=last.get(e["task_id"]))
        out.append(f)
        last[e["task_id"]] = f.seq
    return out


def plan_b(events: list[dict[str, Any]]) -> list[EvFact]:
    """事件原樣 1:1：每筆事件一個主體（key＝任務編號#事件編號），只有 assert，內容不做任何取捨。"""
    return [EvFact(seq=i, kind="assert", key=f"{e['task_id']}#{e['id']}",
                   body={"task_id": e["task_id"], "event_id": e["id"], "kind": e["kind"],
                         "from_state": e["from_state"], "to_state": e["to_state"], "detail": e["detail"]},
                   recorded_at=e["ts"], source_ref=f"task_events:{e['id']}", valid_from=e["ts"], valid_known=True,
                   supersedes=None)
            for i, e in enumerate(events)]


def digest(facts: list[EvFact]) -> str:
    text = json.dumps([f.model_dump(mode="json") for f in facts], ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sample(f: EvFact) -> dict[str, Any]:
    d = f.model_dump(mode="json")
    if d["body"] and "detail" in d["body"]:
        s = json.dumps(d["body"]["detail"], ensure_ascii=False)
        d["body"]["detail"] = s if len(s) <= 80 else s[:80] + "…（截斷）"
    return d


async def write_and_readback(store: Store, source: str, facts: list[EvFact]) -> dict[str, Any]:
    async with store.conn.transaction():
        for f in facts:
            await store.conn.execute(
                "INSERT INTO facts (source, seq, kind, key, body, recorded_at, source_ref, valid_from, valid_known, "
                "supersedes) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (source, f.seq, f.kind, f.key, Jsonb(f.body) if f.body is not None else None, f.recorded_at,
                 f.source_ref, f.valid_from, f.valid_known, f.supersedes))
    cur = await store.conn.execute(
        "SELECT seq, kind, key, body, recorded_at, source_ref, valid_from, valid_known, supersedes "
        "FROM facts WHERE source = %s ORDER BY seq", (source,))
    back = [EvFact.model_validate(r) for r in await cur.fetchall()]
    blocked = ""
    try:
        await store.conn.execute("UPDATE facts SET key = 'x' WHERE source = %s AND seq = 0", (source,))
    except psycopg.errors.RaiseException as exc:
        blocked = str(exc).splitlines()[0]
    return {"inserted": len(facts), "read_back": len(back), "hash_equal": digest(back) == digest(facts),
            "update_blocked": blocked}


def expectation_analysis() -> dict[str, Any]:
    versions = load_versions_sync()
    facts, failures = build_facts(versions)
    cur = versions[-1]
    # 現在的「已決定」表：D 開頭的列
    latest: dict[str, Any] = {}
    sec_headers: dict[int, tuple[str, ...]] = {}
    suggest: dict[str, tuple[str, str]] = {}  # D key → (最後一次在含「建議」欄的表裡記下的建議, commit 時間)
    first_result: dict[str, str] = {}  # D key → 第一次出現在含「執行結果」欄的表的時間
    for f in facts:
        if f.kind == "section" and f.body is not None:
            sec_headers[int(f.key[1:])] = f.body.headers  # type: ignore[union-attr]
        if not isinstance(f.body, RowBody) or not f.key.startswith("D"):
            continue
        h = sec_headers.get(f.body.table, ())
        if "建議" in h:
            suggest[f.key] = (f.body.cells[h.index("建議")], f.recorded_at.isoformat())
        if "執行結果" in h and f.key not in first_result:
            first_result[f.key] = f.recorded_at.isoformat()
        latest[f.key] = f
    decided = sorted(k for k in first_result if k in latest)
    with_suggest = [k for k in decided if k in suggest and suggest[k][1] <= first_result[k]]

    # 模擬方案 1：在「已決定」表的「決定」後加「當時預期」欄（舊列填「（當時未記）」）
    def add_column(text: str) -> str:
        out, in_tbl = [], False
        for line in text.split("\n"):
            if line.startswith("| # | 決定 | 執行結果 |"):
                in_tbl = True
                line = line.replace("| 決定 | 執行結果 |", "| 決定 | 當時預期 | 執行結果 |", 1)
            elif in_tbl and line.startswith("|---"):
                line = line + "---|"
            elif in_tbl and line.startswith("|"):
                cells = line.split("|")
                cells.insert(3, " （當時未記） ")
                line = "|".join(cells)
            elif in_tbl:
                in_tbl = False
            out.append(line)
        return "\n".join(out)

    def add_section(text: str) -> str:
        rows = "\n".join(f"| E-{k} | {k} | （當時未記） | 2026-12-12 |" for k in decided)
        block = f"\n## 決策預期對照\n\n| # | 決策 | 當時預期 | 記下日期 |\n|---|---|---|---|\n{rows}\n"
        return text.rstrip("\n") + "\n" + block

    sims: dict[str, Any] = {}
    for name, fn in (("column", add_column), ("section", add_section)):
        fake = Version(commit="SIMULATED", at=cur.at + timedelta(seconds=1), text=fn(cur.text))
        f2, fail2 = build_facts([*versions, fake])
        new = f2[len(facts):]
        sims[name] = {"parse_failures": len(fail2) - len(failures), "new_facts": len(new),
                      "by_kind": dict(Counter(f.kind for f in new)),
                      "restructure_delta": revise_stats(f2).get("restructure", 0)
                      - revise_stats(facts).get("restructure", 0)}
    return {"inbox_commits": len(versions), "inbox_facts_now": len(facts), "decided_D": len(decided),
            "decided_with_prior_suggestion": len(with_suggest),
            "decided_without_prior_suggestion": sorted(set(decided) - set(with_suggest)),
            "suggestion_examples": {k: {"建議": suggest[k][0][:60], "建議記下": suggest[k][1],
                                        "首次有執行結果": first_result[k]} for k in with_suggest[:3]},
            "simulate": sims}


async def main(dsn: str, out: Path) -> int:
    if PROD_PORT in dsn:
        print("拒絕：這是正式 legion-db 的埠，試跑只能用暫存容器", file=sys.stderr)
        return 2
    store = await Store.connect(dsn, "legion")
    try:
        cur = await store.conn.execute("SELECT * FROM task_events ORDER BY id")
        events = list(await cur.fetchall())
        cur = await store.conn.execute("SELECT id, state, step FROM tasks ORDER BY id")
        tasks = {r["id"]: r for r in await cur.fetchall()}
        a, b = plan_a(events), plan_b(events)
        # 方案 A 的獨立核對：投影出的最後狀態＝tasks.state；每個任務的 revise 數＝tasks.step
        final: dict[str, str] = {}
        rev = Counter[str]()
        for f in a:
            final[f.key] = f.body["state"] if f.body else ""
            rev[f.key] += f.kind == "revise"
        a_check = {"final_state_mismatch": sorted(k for k, t in tasks.items() if final.get(k) != t["state"]),
                   "step_mismatch": sorted(k for k, t in tasks.items() if rev[k] != t["step"])}
        ts_monotonic = all(x["ts"] <= y["ts"] for x, y in zip(events, events[1:]))
        res: dict[str, Any] = {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "dsn_port": dsn.rsplit(":", 1)[1].split("/")[0],
            "task_events": len(events), "tasks": len(tasks),
            "event_kinds": dict(Counter(e["kind"] for e in events).most_common()),
            "ts_monotonic_by_id": ts_monotonic,
            "plan_a": {"facts": len(a), "by_kind": dict(Counter(f.kind for f in a)), "sha256": digest(a),
                       "sha256_rerun_equal": digest(plan_a(events)) == digest(a), "check": a_check,
                       "skipped_events": len(events) - len(a), "samples": [sample(f) for f in a[:5]]},
            "plan_b": {"facts": len(b), "by_kind": dict(Counter(f.kind for f in b)), "sha256": digest(b),
                       "sha256_rerun_equal": digest(plan_b(events)) == digest(b),
                       "samples": [sample(f) for f in b[:5]]},
        }
        res["plan_a"]["temp_db"] = await write_and_readback(store, "taskstate-v1-dryrun", a)
        res["plan_b"]["temp_db"] = await write_and_readback(store, "taskev-v1-dryrun", b)
        res["expectation"] = expectation_analysis()
    finally:
        await store.close()
    text = json.dumps(res, ensure_ascii=False, indent=2)
    print(text)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes((text + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined]
    ap = argparse.ArgumentParser()
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ns = ap.parse_args()
    sys.exit(asyncio.run(main(ns.dsn, ns.out)))
