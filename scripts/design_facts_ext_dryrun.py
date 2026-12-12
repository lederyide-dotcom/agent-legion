"""【設計用，不是正式功能】事實帳延伸的試跑（03_docs/design_facts_ext_20261212.md）。

只在暫存資料庫上跑：--dsn 解析後 host 必須是本機迴路位址、port 必須是 55499（臨時容器），其他一律拒絕；
連上後 facts 表必須是空的才寫（正向確認不是正式庫）。
1. task_events 回填：方案 A（任務狀態投影）、方案 B（事件原樣 1:1）在記憶體推導，算筆數、雜湊、示例；
   核對 A 能從 B 推導；再寫進暫存 DB 的 facts 表（source 加 -dryrun 後綴），確認 CHECK／trigger，讀回比對雜湊。
2. detail 機密掃描（字樣、Windows 路徑、大小）與人類來源事件盤點。
3. 決策「當時預期」欄：只讀 git 歷史（不改 inbox.md），在記憶體模擬加欄／加節各會產生幾筆事實，
   並查舊決策在「待掌舵」時期有沒有留下「建議」欄（可當事後補記的來源）。

用法：.venv\\Scripts\\python.exe scripts\\design_facts_ext_dryrun.py --dsn postgresql://...@127.0.0.1:55499/legion --out 02_data\\x.json
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from legion.db import Store
from legion.facts import RowBody, Version, build_facts, load_versions_sync, revise_stats

ALLOWED_PORT = 55499  # 只允許臨時容器
ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
HUMAN_KINDS = frozenset({"human_touch", "steer_decision", "clarify_answered", "advisor_decision"})
SECRET_RE = re.compile(r"token|password|passwd|secret|api[_-]?key|bearer|sk-[A-Za-z0-9]{8,}|ghp_[A-Za-z0-9]{8,}",
                       re.IGNORECASE)
WINPATH_RE = re.compile(r"[A-Za-z]:[\\/]{1,2}[^\s\"']+")


class UnsafeTarget(ValueError):
    """DSN 不是臨時容器。"""


def check_target(dsn: str, env: Mapping[str, str] | None = None) -> tuple[str, int]:
    """只解析、不連線。回傳 (host, port)；不是本機 55499 就丟 UnsafeTarget。
    DSN 沒寫的 host／port 依 libpq 規則看 PGHOST／PGPORT，port 再沒有就是 5432。"""
    env = os.environ if env is None else env
    try:
        d = conninfo_to_dict(dsn)
    except psycopg.ProgrammingError as exc:
        raise UnsafeTarget(f"DSN 無法解析：{exc}") from exc
    if "service" in d or env.get("PGSERVICE") or env.get("PGSERVICEFILE"):
        raise UnsafeTarget("不接受 service／PGSERVICE（目標不明）")
    # 參數有寫（即使是空字串）就用它、不讀環境變數，和 psycopg／libpq 一致；空值一律拒絕
    for k in ("host", "hostaddr", "port"):
        if k in d and not str(d[k]).strip():
            raise UnsafeTarget(f"{k} 不可為空值")
    host = str(d["host"] if "host" in d else env.get("PGHOST", ""))
    hostaddr = str(d["hostaddr"] if "hostaddr" in d else env.get("PGHOSTADDR", ""))
    port_s = str(d["port"] if "port" in d else env.get("PGPORT") or "5432")
    if "," in host or "," in hostaddr or "," in port_s:
        raise UnsafeTarget("不接受多主機 DSN")
    if host not in ALLOWED_HOSTS or (hostaddr and hostaddr not in ALLOWED_HOSTS):
        raise UnsafeTarget(f"host 必須是本機迴路位址（{host or '未指定＝Unix socket'}）")
    if not port_s.isdigit() or int(port_s) != ALLOWED_PORT:
        raise UnsafeTarget(f"port 必須是 {ALLOWED_PORT}（臨時容器），拿到 {port_s}")
    return host, int(port_s)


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
    """事件原樣 1:1：每筆事件一個主體（key＝任務編號#事件編號），只有 assert。"""
    return [EvFact(seq=i, kind="assert", key=f"{e['task_id']}#{e['id']}",
                   body={"task_id": e["task_id"], "event_id": e["id"], "kind": e["kind"],
                         "from_state": e["from_state"], "to_state": e["to_state"], "detail": e["detail"]},
                   recorded_at=e["ts"], source_ref=f"task_events:{e['id']}", valid_from=e["ts"], valid_known=True,
                   supersedes=None)
            for i, e in enumerate(events)]


def a_from_b(b: list[EvFact]) -> list[EvFact]:
    """只用 B 的事實（不看 task_events）推導 A：證明投影不必入帳。"""
    events = [{"id": f.body["event_id"], "task_id": f.body["task_id"], "kind": f.body["kind"],
               "from_state": f.body["from_state"], "to_state": f.body["to_state"], "ts": f.recorded_at}
              for f in b if f.body is not None]
    return plan_a(events)


def _utc(v: datetime | None) -> str | None:
    return None if v is None else v.astimezone(timezone.utc).isoformat()


def digest(facts: list[EvFact]) -> str:
    """canonical JSON（時間一律轉 UTC、鍵排序）的 sha256：不受連線時區影響。"""
    rows = []
    for f in facts:
        d = f.model_dump(mode="json")
        d["recorded_at"], d["valid_from"] = _utc(f.recorded_at), _utc(f.valid_from)
        rows.append(d)
    text = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sample(f: EvFact) -> dict[str, Any]:
    d = f.model_dump(mode="json")
    d["recorded_at"], d["valid_from"] = _utc(f.recorded_at), _utc(f.valid_from)
    if d["body"] and "detail" in d["body"]:
        s = json.dumps(d["body"]["detail"], ensure_ascii=False)
        d["body"]["detail"] = s if len(s) <= 80 else s[:80] + "…（截斷）"
    return d


def scan_details(events: list[dict[str, Any]]) -> dict[str, Any]:
    """入帳前機密掃描的試做：只回報命中數與事件 id，不輸出命中內容。"""
    secret, winpath, size = [], [], 0
    for e in events:
        s = json.dumps(e["detail"], ensure_ascii=False)
        size += len(s.encode("utf-8"))
        if SECRET_RE.search(s):
            secret.append(e["id"])
        if WINPATH_RE.search(s):
            winpath.append(e["id"])
    human = [e for e in events if e["kind"] in HUMAN_KINDS]
    return {"detail_bytes_utf8": size, "secret_pattern_hits": secret, "windows_path_hits": winpath,
            "human_origin": len(human),
            "human_origin_by": dict(Counter(str(e["detail"].get("by", "（無 by）") if isinstance(e["detail"], dict) else "（非物件）") for e in human))}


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
    latest: dict[str, Any] = {}
    sec_headers: dict[int, tuple[str, ...]] = {}
    suggest: dict[str, tuple[str, str]] = {}  # D key → (最後一次在含「建議」欄的表裡記下的建議, commit 時間)
    # 「結果首次出現」＝該 D 列第一次位在含「執行結果」欄的表、且該欄非空白的那筆事實的 recorded_at
    first_result: dict[str, str] = {}
    for f in facts:
        if f.kind == "section" and f.body is not None:
            sec_headers[int(f.key[1:])] = f.body.headers  # type: ignore[union-attr]
        if not isinstance(f.body, RowBody) or not f.key.startswith("D"):
            continue
        h = sec_headers.get(f.body.table, ())
        if "建議" in h:
            suggest[f.key] = (f.body.cells[h.index("建議")], f.recorded_at.isoformat())
        if "執行結果" in h and f.body.cells[h.index("執行結果")].strip() and f.key not in first_result:
            first_result[f.key] = f.recorded_at.isoformat()
        latest[f.key] = f
    decided = sorted(k for k in first_result if k in latest)
    with_suggest = [k for k in decided if k in suggest  # 比 datetime，不比字串（時區不同也正確）
                    and datetime.fromisoformat(suggest[k][1]) <= datetime.fromisoformat(first_result[k])]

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
    try:
        host, port = check_target(dsn)
    except UnsafeTarget as exc:
        print(f"拒絕：{exc}", file=sys.stderr)
        return 2
    store = await Store.connect(dsn, "legion")
    try:
        cur = await store.conn.execute("SELECT count(*) AS n FROM facts")
        row = await cur.fetchone()
        if row is None or row["n"] != 0:
            print(f"拒絕：目標的 facts 表不是空的（{row}），不像臨時容器", file=sys.stderr)
            return 2
        cur = await store.conn.execute("SELECT * FROM task_events ORDER BY id")
        events = list(await cur.fetchall())
        cur = await store.conn.execute("SELECT id, state, step FROM tasks ORDER BY id")
        tasks = {r["id"]: r for r in await cur.fetchall()}
        a, b = plan_a(events), plan_b(events)
        final: dict[str, str] = {}
        rev = Counter[str]()
        for f in a:
            final[f.key] = f.body["state"] if f.body else ""
            rev[f.key] += f.kind == "revise"
        a_check = {"final_state_mismatch": sorted(k for k, t in tasks.items() if final.get(k) != t["state"]),
                   "step_mismatch": sorted(k for k, t in tasks.items() if rev[k] != t["step"]),
                   "a_from_b_equal": digest(a_from_b(b)) == digest(a)}
        res: dict[str, Any] = {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "target": {"host": host, "port": port},
            "task_events": len(events), "tasks": len(tasks),
            "event_kinds": dict(Counter(e["kind"] for e in events).most_common()),
            "ts_monotonic_by_id": all(x["ts"] <= y["ts"] for x, y in zip(events, events[1:])),
            "detail_scan": scan_details(events),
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
