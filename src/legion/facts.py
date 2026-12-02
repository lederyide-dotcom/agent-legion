"""雙時間事實帳（第一步試驗，D21）：只從 git 歷史重建 03_docs/inbox.md 的事實，不碰資料庫。

每一列表格是一個主體（key＝第一欄，例如 D20、A22）。主體每次出現、內容改變、換位置、消失，
都記成一筆只追加的事實，帶兩個時間：
- recorded_at：我們何時得知（＝寫進 inbox 的那次 commit 時間，來源可查）
- valid_from：事情何時成立。git 只知道寫入時間，不知道成立時間，所以一律留空並標 valid_known=False，
  不拿 commit 時間冒充（時間脈絡規範：資訊不足就標未知）。

asof(facts, t) 把 t 當時可知的事實投影回 inbox 的表格；verify_roundtrip 逐個 commit 比對投影與
`git show <commit>:03_docs/inbox.md` 解析出的表格，必須完全相同。
第一欄空白或重複、或以「§」開頭（和節的 key 撞名）一律報錯，不自行編 key（避免不同列共用主體）。
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import zlib
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from .config import PROJECT_ROOT
from .inbox import parse_inbox

if TYPE_CHECKING:
    from .db import Store

INBOX_REL = "03_docs/inbox.md"
UNSECTIONED = "（未分節）"
Kind = Literal["assert", "revise", "move", "retract", "section"]
_HEADING = re.compile(r"^#{2,6}\s")  # 與 parse_inbox 接受的節標題一致


class Version(BaseModel):
    """inbox.md 在某次 commit 的內容。"""
    commit: str
    at: datetime
    text: str


class Table(BaseModel):
    title: str
    headers: list[str]
    rows: list[dict[str, str]]


class SectionBody(BaseModel):
    model_config = ConfigDict(frozen=True)
    title: str
    headers: tuple[str, ...]


class RowBody(BaseModel):
    model_config = ConfigDict(frozen=True)
    table: int
    pos: int
    cells: tuple[str, ...]


class Fact(BaseModel):
    model_config = ConfigDict(frozen=True)  # 只追加：建立後不能改
    seq: int
    kind: Kind
    key: str  # 列：第一欄的值；節：「§<序號>」
    body: SectionBody | RowBody | None  # retract 為 None
    recorded_at: datetime
    source_ref: str  # commit hash
    valid_from: datetime | None = None
    valid_known: bool = False
    supersedes: int | None = None  # 同一主體的前一筆事實 seq（含 retract，重新出現時也接得回去）


class ParseFailure(BaseModel):
    commit: str
    error: str


def _normalize(text: str) -> str:
    """早期 inbox（2026-11-13～14 前 4 版）只有一張表、整份沒有任何節標題，現行解析器會拒收。
    只有「整份都沒有 2～6 級標題」時才在第一張表前補「## （未分節）」；有任何節標題的版本原樣交給
    parse_inbox，格式壞掉照樣報錯。只加標題，不改任何列的內容。"""
    lines = text.split("\n")
    if any(_HEADING.match(line) for line in lines):
        return text
    for i, line in enumerate(lines):
        if line.lstrip().startswith("|"):
            return "\n".join(lines[:i] + [f"## {UNSECTIONED}", ""] + lines[i:])
    return text


def _tables(text: str) -> list[Table]:
    data = parse_inbox(_normalize(text))
    return [Table(title=s.title, headers=s.headers, rows=s.rows) for s in data.sections]


def _row_key(headers: list[str], row: dict[str, str], seen: set[str]) -> str:
    key = row[headers[0]]
    if not key:
        raise ValueError(f"第一欄空白的列無法當主體：{row}")
    if key.startswith("§"):
        raise ValueError(f"第一欄「{key}」以 § 開頭，會和節的 key 撞名")
    if key in seen:
        raise ValueError(f"第一欄「{key}」重複，無法分辨是哪個主體")
    seen.add(key)
    return key


def build_facts(versions: list[Version]) -> tuple[list[Fact], list[ParseFailure]]:
    """依 commit 先後比較相鄰版本，只追加差異。解析失敗的版本記下來並略過（不猜內容）。"""
    facts: list[Fact] = []
    latest: dict[str, Fact] = {}  # key → 目前有效的最後一筆（retract 後移除）
    last_any: dict[str, int] = {}  # key → 最後一筆的 seq（含 retract）
    failures: list[ParseFailure] = []

    def add(kind: Kind, key: str, body: SectionBody | RowBody | None, v: Version) -> None:
        f = Fact(seq=len(facts), kind=kind, key=key, body=body, recorded_at=v.at,
                 source_ref=v.commit, supersedes=last_any.get(key))
        facts.append(f)
        last_any[key] = f.seq
        if kind == "retract":
            latest.pop(key, None)
        else:
            latest[key] = f

    for v in versions:
        try:
            tables = _tables(v.text)
            seen: set[str] = set()
            keyed = [[(_row_key(t.headers, row, seen), row) for row in t.rows] for t in tables]
        except ValueError as exc:
            failures.append(ParseFailure(commit=v.commit, error=str(exc)))
            continue
        present: set[str] = set()
        for ti, t in enumerate(tables):
            skey = f"§{ti}"
            present.add(skey)
            sbody = SectionBody(title=t.title, headers=tuple(t.headers))
            prev = latest.get(skey)
            if prev is None or prev.body != sbody:
                add("section", skey, sbody, v)
            for ri, (key, row) in enumerate(keyed[ti]):
                present.add(key)
                body = RowBody(table=ti, pos=ri, cells=tuple(row[h] for h in t.headers))
                prev = latest.get(key)
                if prev is None:
                    add("assert", key, body, v)
                elif not isinstance(prev.body, RowBody) or prev.body.cells != body.cells:
                    add("revise", key, body, v)
                elif prev.body != body:
                    add("move", key, body, v)
        for key in [k for k in latest if k not in present]:
            add("retract", key, None, v)
    return facts, failures


def asof(facts: list[Fact], t: datetime, upto_seq: int | None = None) -> list[Table]:
    """投影：只用 recorded_at ≤ t 的事實（同一秒多個 commit 時可用 upto_seq 再截斷）。
    前提是 facts 依 recorded_at 遞增（_main 會檢查 commit 時間單調）。"""
    state: dict[str, Fact] = {}
    for f in facts:
        if f.recorded_at > t or (upto_seq is not None and f.seq > upto_seq):
            break
        if f.kind == "retract":
            state.pop(f.key, None)
        else:
            state[f.key] = f
    sections: list[SectionBody] = [f.body for _, f in sorted(
        ((int(k[1:]), f) for k, f in state.items() if isinstance(f.body, SectionBody)), key=lambda x: x[0])]
    rows: list[RowBody] = sorted((f.body for f in state.values() if isinstance(f.body, RowBody)),
                                 key=lambda b: (b.table, b.pos))
    out: list[Table] = []
    for i, s in enumerate(sections):
        headers = list(s.headers)
        out.append(Table(title=s.title, headers=headers,
                         rows=[dict(zip(headers, b.cells, strict=True)) for b in rows if b.table == i]))
    return out


class RoundTrip(BaseModel):
    commit: str
    at: datetime
    equal: bool


def verify_roundtrip(versions: list[Version], facts: list[Fact], failures: list[ParseFailure]) -> list[RoundTrip]:
    bad = {f.commit for f in failures}
    last_seq: dict[str, int] = {}
    for f in facts:
        last_seq[f.source_ref] = f.seq
    results: list[RoundTrip] = []
    upto = -1
    for v in versions:
        if v.commit in bad:
            continue
        upto = last_seq.get(v.commit, upto)  # 該 commit 沒有任何差異時沿用前一個截斷點
        try:
            equal = asof(facts, v.at, upto) == _tables(v.text)
        except ValueError:  # 投影出的表欄數對不上等：記成不符，不讓整份報告中斷
            equal = False
        results.append(RoundTrip(commit=v.commit, at=v.at, equal=equal))
    return results


class ReviseInfo(BaseModel):
    """一筆 revise 的前後對照：retable＝換到欄位不同的表（表格結構改了，不是改原句）。"""
    model_config = ConfigDict(frozen=True)
    old: RowBody
    old_headers: tuple[str, ...]
    new_headers: tuple[str, ...]

    @property
    def retable(self) -> bool:
        return self.old_headers != self.new_headers


def revise_info(facts: list[Fact]) -> dict[int, ReviseInfo]:
    """每筆 revise（seq → 對照）。舊表頭取「舊表在上一版結束時」的表頭，新表頭取這一版的：
    - 不能直接查目前的 headers[§舊表序號]：同一版裡節的事實先記，會拿到這一版已更新的表頭（第一步因此把換表多算成 18）
    - 不能用「這一列上一筆寫下時」的表頭：某版只改欄名、列內容沒變時那一列沒有新事實，會停在更舊的表頭，
      之後真的改原句會被誤判成換表（第二步複查發現）"""
    headers: dict[str, tuple[str, ...]] = {}
    at_prev_end: dict[str, tuple[str, ...]] = {}  # 上一版結束時的表頭
    rows: dict[str, RowBody] = {}
    current_ref: str | None = None
    out: dict[int, ReviseInfo] = {}
    for f in facts:
        if f.source_ref != current_ref:
            at_prev_end, current_ref = dict(headers), f.source_ref
        if isinstance(f.body, SectionBody):
            headers[f.key] = f.body.headers
        elif isinstance(f.body, RowBody):
            if f.kind == "revise" and f.key in rows:
                old = rows[f.key]
                out[f.seq] = ReviseInfo(old=old, old_headers=at_prev_end.get(f"§{old.table}", ()),
                                        new_headers=headers.get(f"§{f.body.table}", ()))
            rows[f.key] = f.body
    return out


def revise_stats(facts: list[Fact]) -> dict[str, int]:
    """revise 事實改到哪一欄（依欄名對照前一筆）。分類：
    append＝新文字以舊文字開頭；overwrite＝其他；restructure＝該列換到欄位不同的表（不是改原句）。"""
    info = revise_info(facts)
    out: Counter[str] = Counter()
    for f in facts:
        r = info.get(f.seq)
        if r is None or not isinstance(f.body, RowBody):
            continue
        if r.retable:
            out["restructure"] += 1
            continue
        for h, a, b in zip(r.new_headers, r.old.cells, f.body.cells, strict=True):
            if a != b:
                out[f"{h}:{'append' if b.startswith(a) else 'overwrite'}"] += 1
    return dict(out.most_common())


def _git_sync(*args: str, cwd: Path) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失敗：{proc.stderr.decode('utf-8', 'replace')[-300:]}")
    return proc.stdout.decode("utf-8")


async def _git(*args: str, cwd: Path) -> str:
    # 用 to_thread＋subprocess.run（同 agents.py）：legion CLI 與測試在 Windows 用 Selector 迴圈，它不能開子行程
    return await asyncio.to_thread(_git_sync, *args, cwd=cwd)


DEFAULT_REF = "main"  # 只讀受保護的主線：分支上的 commit 會被 amend／squash／丟棄，寫進只追加的帳後就收不回來


def load_versions_sync(repo: Path = PROJECT_ROOT, rel: str = INBOX_REL, ref: str = DEFAULT_REF) -> list[Version]:
    """依 commit 先後（--reverse --topo-order）讀出 ref 上的每個版本；時間用 committer date（寫進 repo 的時間）。
    只讀已 commit 的版本：工作目錄或其他分支的修改不算「已記下」。"""
    if ref.startswith("-"):
        raise ValueError(f"ref 不能以 - 開頭：{ref}")
    log = _git_sync("log", "--reverse", "--topo-order", "--format=%H %cI", ref, "--", rel, cwd=repo)
    versions: list[Version] = []
    for line in log.splitlines():
        commit, at = line.split(" ", 1)
        text = _git_sync("show", f"{commit}:{rel}", cwd=repo)
        versions.append(Version(commit=commit, at=datetime.fromisoformat(at), text=text.replace("\r\n", "\n")))
    return versions


async def load_versions(repo: Path = PROJECT_ROOT, rel: str = INBOX_REL, ref: str = DEFAULT_REF) -> list[Version]:
    return await asyncio.to_thread(load_versions_sync, repo, rel, ref)


# ---- 寫進 Postgres（facts 表只追加，見 db.py 的 trigger） ----
SOURCE = "inbox"


_RESCUE = ("既有事實不改；確認原因後可用 `legion facts --sync --source <新名稱>` 另開一份重新累積"
           "（舊的 source 原樣保留，可對照）")


class FactsDiverged(RuntimeError):
    """資料庫已有的事實和這次從 git 推導的不一致（git 歷史被改寫，或推導規則改了）。不修改既有事實，交給人決定。"""


class SyncResult(BaseModel):
    source: str
    existing: int
    inserted: int
    total: int


def _row(f: Fact) -> dict[str, object]:
    return {"kind": f.kind, "key": f.key, "body": f.body.model_dump(mode="json") if f.body else None,
            "recorded_at": f.recorded_at, "source_ref": f.source_ref, "valid_from": f.valid_from,
            "valid_known": f.valid_known, "supersedes": f.supersedes}


async def stored_facts(store: Store, source: str = SOURCE) -> list[dict[str, object]]:
    cur = await store.conn.execute(
        "SELECT seq, kind, key, body, recorded_at, source_ref, valid_from, valid_known, supersedes, ingested_at "
        "FROM facts WHERE source = %s ORDER BY seq", (source,))
    return list(await cur.fetchall())


async def sync_facts(store: Store, facts: list[Fact], source: str = SOURCE) -> SyncResult:
    """只追加：既有的每一筆都必須和推導結果逐欄相同，才把後面新的寫進去；不同就丟 FactsDiverged，什麼都不寫。
    同一 schema＋source 的 sync 以 advisory lock 依序執行（晨報和手動 --sync 撞在一起時，後到的讀到已寫好的就只追加 0 筆）。"""
    async with store.conn.transaction():
        key = 74_2026_13 * 1000 + zlib.crc32(f"{store.schema}\0{source}".encode()) % 1000
        await store.conn.execute("SELECT pg_advisory_xact_lock(%s)", (key,))
        return await _sync_locked(store, facts, source)


async def _sync_locked(store: Store, facts: list[Fact], source: str) -> SyncResult:
    existing = await stored_facts(store, source)
    if len(existing) > len(facts):
        raise FactsDiverged(f"資料庫（source {source}）有 {len(existing)} 筆，git 只推導出 {len(facts)} 筆"
                            f"（歷史變短或讀錯 ref？）。{_RESCUE}")
    for row, f in zip(existing, facts):
        got = {k: row[k] for k in _row(f)}
        if row["seq"] != f.seq or got != _row(f):
            raise FactsDiverged(f"第 {f.seq} 筆和資料庫（source {source}）不同（key {f.key}）：git 歷史被改寫或推導規則改了。"
                                f"{_RESCUE}")
    new = facts[len(existing):]
    for f in new:  # 呼叫端已開交易：全部寫入或全部不寫
        r = _row(f)
        await store.conn.execute(
            "INSERT INTO facts (source, seq, kind, key, body, recorded_at, source_ref, valid_from, valid_known, "
            "supersedes) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (source, f.seq, r["kind"], r["key"], Jsonb(r["body"]) if r["body"] is not None else None,
             r["recorded_at"], r["source_ref"], r["valid_from"], r["valid_known"], r["supersedes"]))
    return SyncResult(source=source, existing=len(existing), inserted=len(new), total=len(existing) + len(new))


def facts_from_rows(rows: list[dict[str, object]]) -> list[Fact]:
    """資料庫的列轉回 Fact（給 asof 用）。"""
    return [Fact.model_validate(r) for r in rows]  # 多出的 ingested_at 等欄位忽略；body 依欄位判成節或列


# ---- 給手機文件庫「時光回放」的精簡格式 ----
class TimelineVersion(BaseModel):
    c: str   # commit 前 7 碼
    at: str  # commit 時間（ISO，含時區）
    failed: bool = False  # 這一版解析失敗：頁面不能把前一版的內容當成這一版


class TimelineFact(BaseModel):
    v: int                      # 第幾個版本記下的（versions 的索引）
    k: str                      # 主體 key
    o: Kind                     # 事實種類
    t: int | None = None        # 列：在第幾張表
    p: int | None = None        # 列：位置
    c: list[str] | None = None  # 列：各欄內容
    title: str | None = None    # 節：標題
    h: list[str] | None = None  # 節：表頭
    x: bool = False             # revise 且換到欄位不同的表（表格結構改了，不是改原句）


class Timeline(BaseModel):
    source: str
    note: str
    versions: list[TimelineVersion]
    facts: list[TimelineFact]


TIMELINE_NOTE = ("時間是寫進 repo 主線（git commit）的時間＝當時何時記下；事情何時成立未知。只含已 commit 的版本。"
                 "列以第一欄（例如 D20）認身分，節以順序認身分：前面插入新節時，後面的列會顯示為「搬移」。")


def timeline(versions: list[Version], facts: list[Fact], redact_text: Callable[[str], str] = lambda s: s,
             failures: list[ParseFailure] | None = None) -> Timeline:
    index = {v.commit: i for i, v in enumerate(versions)}
    bad = {f.commit for f in failures or []}
    info = revise_info(facts)  # 換表判斷和 revise_stats 共用同一個函式
    out: list[TimelineFact] = []
    for f in facts:
        tf = TimelineFact(v=index[f.source_ref], k=redact_text(f.key), o=f.kind)
        if isinstance(f.body, RowBody):
            tf.t, tf.p, tf.c = f.body.table, f.body.pos, [redact_text(x) for x in f.body.cells]
            r = info.get(f.seq)
            tf.x = r is not None and r.retable
        elif isinstance(f.body, SectionBody):
            tf.title, tf.h = redact_text(f.body.title), [redact_text(h) for h in f.body.headers]
        out.append(tf)
    return Timeline(source=INBOX_REL, note=TIMELINE_NOTE,
                    versions=[TimelineVersion(c=v.commit[:7], at=v.at.isoformat(), failed=v.commit in bad)
                              for v in versions], facts=out)


async def recorded_at_matches_git(facts: list[Fact], repo: Path = PROJECT_ROOT) -> bool:
    """獨立核對：對每個來源 commit 另外用 `git show -s` 取時間，和事實的 recorded_at 比。"""
    truth: dict[str, datetime] = {}
    for ref in {f.source_ref for f in facts}:
        truth[ref] = datetime.fromisoformat((await _git("show", "-s", "--format=%cI", ref, cwd=repo)).strip())
    return all(f.recorded_at == truth[f.source_ref] for f in facts)


async def report(repo: Path = PROJECT_ROOT, ref: str = DEFAULT_REF) -> dict[str, object]:
    """只讀 git：推導事實並逐版還原比對。ok＝沒有解析失敗、時間單調、時間獨立核對相符、逐版全部相同。"""
    versions = await load_versions(repo, ref=ref)
    facts, failures = build_facts(versions)
    rep = await _report(versions, facts, failures, repo)
    rep["ref"] = ref
    return rep


async def sync_and_verify(store: Store, repo: Path = PROJECT_ROOT, ref: str = DEFAULT_REF,
                          source: str = SOURCE) -> dict[str, object]:
    """推導 → 追加進 DB → 從 DB 讀回整份 → 用 DB 那份逐版還原比對（證明 DB 的副本本身就能重建歷史）。"""
    versions = await load_versions(repo, ref=ref)
    facts, failures = build_facts(versions)
    if failures:
        raise ValueError(f"有 {len(failures)} 個版本解析失敗，不寫 DB：{failures[0].error}")
    res = await sync_facts(store, facts, source)
    from_db = facts_from_rows(await stored_facts(store, source))
    rep = await _report(versions, from_db, failures, repo)
    rep["ref"] = ref
    rep["sync"] = res.model_dump()
    rep["db_equals_git"] = from_db == facts
    rep["ok"] = bool(rep["ok"]) and rep["db_equals_git"]
    return rep


async def _report(versions: list[Version], facts: list[Fact], failures: list[ParseFailure],
                  repo: Path) -> dict[str, object]:
    rt = verify_roundtrip(versions, facts, failures)
    times = [v.at for v in versions]
    rep: dict[str, object] = {
        "source": INBOX_REL,
        "commits": len(versions),
        "commit_times_monotonic": all(a <= b for a, b in zip(times, times[1:])),
        "parse_failures": [f.model_dump() for f in failures],
        "facts": len(facts),
        "by_kind": dict(Counter(f.kind for f in facts)),
        "recorded_at_matches_git": await recorded_at_matches_git(facts, repo),
        "valid_known": sum(f.valid_known for f in facts),
        "keys_revised": len({f.key for f in facts if f.kind == "revise"}),
        "revise_stats": revise_stats(facts),
        "roundtrip_checked": len(rt),
        "roundtrip_equal": sum(r.equal for r in rt),
        "roundtrip_mismatch": [r.commit[:7] for r in rt if not r.equal],
    }
    rep["ok"] = bool(not failures and rep["commit_times_monotonic"] and rep["recorded_at_matches_git"]
                     and rep["roundtrip_equal"] == rep["roundtrip_checked"])
    return rep


async def _main(out: Path | None) -> int:
    rep = await report()
    text = json.dumps(rep, ensure_ascii=False, indent=2)
    print(text)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes((text + "\n").encode("utf-8"))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":  # 第一步的用法（只讀 git）；正式入口是 `legion facts [--sync]`
    sys.exit(asyncio.run(_main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)))
