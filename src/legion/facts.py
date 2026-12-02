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
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .config import PROJECT_ROOT
from .inbox import parse_inbox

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


def revise_stats(facts: list[Fact]) -> dict[str, int]:
    """revise 事實改到哪一欄（依欄名對照前一筆）。分類：
    append＝新文字以舊文字開頭；overwrite＝其他；restructure＝該列換到欄位不同的表（不是改原句）。"""
    headers: dict[str, tuple[str, ...]] = {}
    prev: dict[str, Fact] = {}
    out: Counter[str] = Counter()
    for f in facts:
        if isinstance(f.body, SectionBody):
            headers[f.key] = f.body.headers
            continue
        if f.kind == "revise" and isinstance(f.body, RowBody):
            old = prev[f.key].body
            assert isinstance(old, RowBody)
            new_h, old_h = headers[f"§{f.body.table}"], headers[f"§{old.table}"]
            if new_h != old_h:
                out["restructure"] += 1
            else:
                for h, a, b in zip(new_h, old.cells, f.body.cells, strict=True):
                    if a != b:
                        out[f"{h}:{'append' if b.startswith(a) else 'overwrite'}"] += 1
        if f.kind != "retract":
            prev[f.key] = f
    return dict(out.most_common())


async def _git(*args: str, cwd: Path) -> str:
    # 用 to_thread＋subprocess.run（同 agents.py）：legion CLI 與測試在 Windows 用 Selector 迴圈，它不能開子行程
    proc = await asyncio.to_thread(subprocess.run, ["git", *args], cwd=cwd, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失敗：{proc.stderr.decode('utf-8', 'replace')[-300:]}")
    return proc.stdout.decode("utf-8")


async def load_versions(repo: Path = PROJECT_ROOT, rel: str = INBOX_REL) -> list[Version]:
    """依 commit 先後（--reverse --topo-order）讀出每個版本；時間用 committer date（寫進 repo 的時間）。"""
    log = await _git("log", "--reverse", "--topo-order", "--format=%H %cI", "--", rel, cwd=repo)
    versions: list[Version] = []
    for line in log.splitlines():
        commit, at = line.split(" ", 1)
        text = await _git("show", f"{commit}:{rel}", cwd=repo)
        versions.append(Version(commit=commit, at=datetime.fromisoformat(at), text=text.replace("\r\n", "\n")))
    return versions


async def recorded_at_matches_git(facts: list[Fact], repo: Path = PROJECT_ROOT) -> bool:
    """獨立核對：對每個來源 commit 另外用 `git show -s` 取時間，和事實的 recorded_at 比。"""
    truth: dict[str, datetime] = {}
    for ref in {f.source_ref for f in facts}:
        truth[ref] = datetime.fromisoformat((await _git("show", "-s", "--format=%cI", ref, cwd=repo)).strip())
    return all(f.recorded_at == truth[f.source_ref] for f in facts)


async def _main(out: Path | None) -> int:
    versions = await load_versions()
    facts, failures = build_facts(versions)
    rt = verify_roundtrip(versions, facts, failures)
    times = [v.at for v in versions]
    report = {
        "source": INBOX_REL,
        "commits": len(versions),
        "commit_times_monotonic": all(a <= b for a, b in zip(times, times[1:])),
        "parse_failures": [f.model_dump() for f in failures],
        "facts": len(facts),
        "by_kind": dict(Counter(f.kind for f in facts)),
        "recorded_at_matches_git": await recorded_at_matches_git(facts),
        "valid_known": sum(f.valid_known for f in facts),
        "keys_revised": len({f.key for f in facts if f.kind == "revise"}),
        "revise_stats": revise_stats(facts),
        "roundtrip_checked": len(rt),
        "roundtrip_equal": sum(r.equal for r in rt),
        "roundtrip_mismatch": [r.commit[:7] for r in rt if not r.equal],
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes((text + "\n").encode("utf-8"))
    ok = (not failures and report["commit_times_monotonic"] and report["recorded_at_matches_git"]
          and report["roundtrip_equal"] == report["roundtrip_checked"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)))
