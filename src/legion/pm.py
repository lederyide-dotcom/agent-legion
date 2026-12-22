"""產品開發經理（PM）agent 第一階段：`legion pm`（03_docs/spec_pm_agent.md）。

判斷交給 PM 技能（Claude Code 主 session），這裡只做程式該管的邊界與帳：
跨專案快照、優先排序、資源檢查、共用鎖、防寫錯 repo、只追加帳本（pm_events）、五項指標、輪次報告。
全部不呼叫模型（0 額度）。對其他專案只做 `git --no-optional-locks` 唯讀查詢。

時間：台北時區固定 +08:00（台灣無日光節約；主機 venv 沒有 tzdata，不用 zoneinfo）。
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any

from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import ATTRIBUTION
from .config import PROJECT_ROOT, Settings
from .db import Store
from .models import State

TPE = timezone(timedelta(hours=8))
KINDS = ("round_start", "round_end", "snapshot", "rank", "resources", "lock_acquire", "lock_release", "lock_steal",
         "dispatch", "verify", "review", "close", "ask", "answer", "guard")
LOCK_KINDS = ("lock_acquire", "lock_release", "lock_steal")
AUTO_KINDS = ("snapshot", "rank", "resources", "guard")  # 由各子命令 --round 自動寫入
USAGE_FIELDS = ("tokens", "duration_s", "cost_usd")
ROUND_RE = re.compile(r"\A[A-Za-z0-9_-]+\Z")  # \Z：不接受尾端換行（DB 的 ~ 也不接受）
ITEM_RE = re.compile(r"\A([A-Za-z0-9_-]+)/([^\r\n]+)\Z")
DEFAULT_TTL_MIN = 90
RESERVED_CODE = "pm"  # 跨專案或 PM 自己的請示（例：pm/P-1）

# 資源門檻（設計稿 6.3；12/12 實測 RAM 可用約 7.7／32.5 GB，門檻不能設太高）
MIN_RAM_GB = 4.0
MAX_CPU_PCT = 80.0
MIN_C_FREE_GB = 20.0
MIN_GPU_FREE_GB = 3.0
MAX_GPU_UTIL = 50.0


class PMError(Exception):
    """使用者可修正的錯誤（格式、缺欄位、設定）：CLI 印出並 exit 2，不寫入任何東西。"""


def now_tpe() -> datetime:
    return datetime.now(TPE)


# ───────────────────────────── 帳本 ─────────────────────────────

def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0


def _parse_iso(v: Any) -> datetime | None:
    if not isinstance(v, str):
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=TPE)


def validate_event(kind: str, round_id: str | None, item_id: str | None, detail: dict[str, Any]) -> list[str]:
    """回傳錯誤清單（空＝可以寫入）。欄位規則見 spec「事件欄位與指標公式」。"""
    errs: list[str] = []
    if kind not in KINDS:
        return [f"kind 必須是 {', '.join(KINDS)} 之一：{kind}"]
    if not isinstance(detail, dict):
        return ["detail 必須是 JSON 物件"]
    if round_id is None and kind not in LOCK_KINDS:
        errs.append(f"{kind} 必須有 --round")
    if round_id is not None and not ROUND_RE.match(round_id):
        errs.append(f"round_id 只能用英數、底線、連字號：{round_id}")
    if item_id is not None and not ITEM_RE.match(item_id):
        errs.append(f"item_id 必須是「專案代號/編號」（代號只用英數、底線、連字號）：{item_id}")
    needs_item = kind in ("dispatch", "verify", "review", "close", "ask", "answer")
    if needs_item and item_id is None:
        errs.append(f"{kind} 必須有 --item")

    def need(key: str, ok: Callable[[Any], bool], what: str) -> None:
        if key not in detail:
            errs.append(f"{kind} 缺 detail.{key}")
        elif not ok(detail[key]):
            errs.append(f"{kind} 的 detail.{key} 必須是{what}")

    def nonempty_str(v: Any) -> bool:
        return isinstance(v, str) and v.strip() != ""

    if kind == "dispatch":
        need("model", nonempty_str, "非空字串")
        need("repo", lambda v: isinstance(v, str) and Path(v).is_absolute() and not v.startswith("/"), "絕對路徑")
    elif kind == "verify":
        need("claimed_pass", lambda v: isinstance(v, bool), "布林")
        need("result", lambda v: v in ("pass", "fail"), " pass 或 fail")
        need("overturned", lambda v: isinstance(v, bool), "布林")
        need("rerun_cmd", nonempty_str, "非空字串")
        cp, res, ov = detail.get("claimed_pass"), detail.get("result"), detail.get("overturned")
        if cp is False and ov is True:
            errs.append("verify：子代理沒宣稱通過（claimed_pass=false）時 overturned 不能為真")
        if cp is True and res == "fail" and ov is False:
            errs.append("verify：宣稱通過但重跑失敗（claimed_pass=true、result=fail）時 overturned 必須為真")
    elif kind == "review":
        need("must_fix", lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0, "≥0 的整數")
        need("reviewer_session", nonempty_str, "非空字串")
    elif kind == "close":
        need("outcome", lambda v: v in ("done", "dropped"), " done 或 dropped")
    elif kind == "ask":
        need("options", lambda v: isinstance(v, list) and len(v) > 0, "非空陣列")
        need("recommend", lambda v: v is not None and v != "", "非空值")
        if "legion_task_ids" in detail and not (isinstance(detail["legion_task_ids"], list)
                                                and all(isinstance(x, str) for x in detail["legion_task_ids"])):
            errs.append("ask 的 detail.legion_task_ids 必須是字串陣列")
    elif kind == "answer":
        need("choice", lambda v: v is not None and v != "", "非空值")
        need("answered_at", lambda v: _parse_iso(v) is not None, " ISO 時間")
    elif kind in LOCK_KINDS:
        need("owner", nonempty_str, "非空字串")
        need("path", nonempty_str, "非空字串")
        if kind == "lock_steal":
            need("previous", lambda v: v is not None, "原鎖檔內容")
    elif kind in AUTO_KINDS and not detail:
        errs.append(f"{kind} 的 detail 不能是空的（應為該指令的 JSON 輸出）")
    if kind in ("dispatch", "verify", "review"):
        for f in USAGE_FIELDS:
            if f in detail and not _is_num(detail[f]):
                errs.append(f"{kind} 的 detail.{f} 必須是 ≥0 的數字")
    return errs


def item_project(item_id: str | None) -> str | None:
    if item_id is None:
        return None
    m = ITEM_RE.match(item_id)
    return m.group(1) if m else None


async def log_event(store: Store, kind: str, round_id: str | None = None, item_id: str | None = None,
                    detail: dict[str, Any] | None = None) -> int:
    """驗證後寫入一筆；不合規 → PMError（不寫入）。回傳事件 id。"""
    detail = {} if detail is None else detail
    errs = validate_event(kind, round_id, item_id, detail)
    if not errs and kind == "answer":
        asks = await fetch_events(store, kinds=["ask"], item_id=item_id)
        if not asks:
            errs.append(f"answer：找不到 {item_id} 的 ask")
        else:
            answered = _parse_iso(detail["answered_at"])
            first = min(a["ts"] for a in asks)
            if answered is not None and answered < first:
                errs.append(f"answer：answered_at {detail['answered_at']} 早於該請示最早的 ask（{first.isoformat()}）")
    if errs:
        raise PMError("；".join(errs))
    cur = await store.conn.execute(
        "INSERT INTO pm_events (round_id, kind, project, item_id, detail) VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (round_id, kind, item_project(item_id), item_id, Jsonb(detail)))
    row = await cur.fetchone()
    assert row is not None
    return int(row["id"])


async def fetch_events(store: Store, round_id: str | None = None, kinds: Iterable[str] | None = None,
                       item_id: str | None = None) -> list[dict[str, Any]]:
    sql, params = "SELECT * FROM pm_events WHERE true", []
    if round_id is not None:
        sql += " AND round_id = %s"
        params.append(round_id)
    if kinds is not None:
        sql += " AND kind = ANY(%s)"
        params.append(list(kinds))
    if item_id is not None:
        sql += " AND item_id = %s"
        params.append(item_id)
    cur = await store.conn.execute(sql + " ORDER BY ts, id", params)
    return [dict(r) for r in await cur.fetchall()]


# ───────────────────────────── 總表 ─────────────────────────────
# 格式以 03_docs/portfolio.md 開頭的「格式約定」為準（主控 session 維護）：
#   `## <代號>` 為專案節（代號符合 ^[a-z0-9-]+$）；節內「- 欄位：值」（全形冒號）；每節一張待辦表，
#   欄位固定「編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據」。

PROJECT_HEAD = re.compile(r"^## ([a-z0-9-]+)\s*$")
ITEM_COLS = ["編號", "內容", "狀態", "期限", "等誰", "投入", "效益", "依據"]
EFFORT_W = {"S": 1, "M": 2, "L": 3}
VALUE_W = {"H": 3, "M": 2, "L": 1}


class Project(BaseModel):
    code: str
    name: str
    repo: Path
    default_branch: str | None = None
    public: bool = True
    protected: list[str] = Field(default_factory=list)
    goal: str = ""
    updated: date | None = None
    missing: list[str] = Field(default_factory=list)


class Item(BaseModel):
    id: str
    project: str
    title: str
    status: str = ""
    deadline: date | None = None
    waiting: str = "AI"
    effort: str = "M"
    value: str = "M"
    updated: date | None = None
    basis: str = ""
    missing: list[str] = Field(default_factory=list)

    @property
    def done(self) -> bool:
        return "✅" in self.status

    @property
    def phase(self) -> str:
        """done／in_progress（🔄）／blocked（⛔）／todo"""
        if self.done:
            return "done"
        if "🔄" in self.status:
            return "in_progress"
        if "⛔" in self.status:
            return "blocked"
        return "todo"


class Portfolio(BaseModel):
    projects: list[Project]
    items: list[Item]
    gaps: list[str] = Field(default_factory=list)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _date(v: str | None) -> date | None:
    if not v:
        return None
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", v)
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def _abs_windows_or_posix(p: str) -> bool:
    return bool(re.match(r"^[A-Za-z]:[\\/]", p)) or (sys.platform != "win32" and p.startswith("/"))


def parse_portfolio(text: str) -> Portfolio:
    """缺 repo 絕對路徑 → PMError；其他欄位缺 → 預設值並記在 missing／gaps，不猜值。"""
    sections: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        m = PROJECT_HEAD.match(line)
        if m:
            sections.append((m.group(1), []))
        elif re.match(r"^#+\s", line):
            sections.append(("", [line.strip()]))  # 其他標題（說明節）：結束前一個專案節；第一行留標題供報錯
        elif sections:
            sections[-1][1].append(line)
    projects: list[Project] = []
    items: list[Item] = []
    gaps: list[str] = []
    for code, lines in sections:
        if not code:
            if any(re.match(r"^- repo：", ln.strip()) for ln in lines):
                raise PMError(f"portfolio.md 有「- repo：」但所在標題不是「## <小寫英數代號>」：{lines[0]}（整個專案會被略過）")
            continue
        fields: dict[str, str] = {}
        table: list[list[str]] = []
        head: list[str] | None = None
        for ln in lines:
            fm = re.match(r"^- ([^：]+)：(.*)$", ln.strip())
            if fm and head is None:
                fields[fm.group(1).strip()] = fm.group(2).strip()
            elif ln.lstrip().startswith("|"):
                cells = _cells(ln)
                if head is None:
                    head = cells
                elif not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    table.append(cells)
        repo = fields.get("repo", "").strip("` ")
        if not repo or not _abs_windows_or_posix(repo):
            raise PMError(f"portfolio.md 專案 {code} 缺 repo 絕對路徑（讀到：{repo or '空白'}）")
        missing = [k for k in ("名稱", "預設分支", "公開", "不可碰", "最後更新") if not fields.get(k)]
        pub = fields.get("公開", "")
        if pub and pub not in ("是", "否"):
            gaps.append(f"{code} 的「公開」應為是／否，讀到「{pub}」，視為公開")
        prot_raw = fields.get("不可碰", "")
        protected = [] if prot_raw in ("", "無") else [x.strip(" `") for x in prot_raw.split(",") if x.strip(" `")]
        updated = _date(fields.get("最後更新"))
        projects.append(Project(code=code, name=fields.get("名稱", code), repo=Path(repo),
                                default_branch=fields.get("預設分支") or None, public=(pub != "否"),
                                protected=protected, goal=fields.get("目前目標", ""), updated=updated,
                                missing=missing))
        if head is None:
            gaps.append(f"{code} 沒有待辦表")
            continue
        if head != ITEM_COLS:
            raise PMError(f"portfolio.md 專案 {code} 的待辦表欄位應為「{' | '.join(ITEM_COLS)}」，讀到「{' | '.join(head)}」")
        seen: set[str] = set()
        for row in table:
            r = dict(zip(ITEM_COLS, row + [""] * (len(ITEM_COLS) - len(row))))
            num = r["編號"]
            if not num or not r["內容"]:
                continue
            if num in seen:
                raise PMError(f"portfolio.md 專案 {code} 的待辦編號重複：{num}")
            seen.add(num)
            it_missing: list[str] = []
            eff, val = r["投入"].upper()[:1], r["效益"].upper()[:1]
            if eff not in EFFORT_W:
                if "✅" not in r["狀態"]:
                    it_missing.append("effort")
                eff = "M"
            if val not in VALUE_W:
                if "✅" not in r["狀態"]:
                    it_missing.append("value")
                val = "M"
            wait = r["等誰"] or "AI"
            if not r["等誰"]:
                it_missing.append("waiting")
            if updated is None:
                it_missing.append("updated")
            items.append(Item(id=f"{code}/{num}", project=code, title=r["內容"], status=r["狀態"],
                              deadline=_date(r["期限"]), waiting=wait, effort=eff, value=val, updated=updated,
                              basis=r["依據"], missing=it_missing))
    if not projects:
        raise PMError("portfolio.md 找不到專案節（需要符合「## <代號>」且有「- repo：<絕對路徑>」）")
    return Portfolio(projects=projects, items=items, gaps=gaps)


def portfolio_path() -> Path:
    v = os.environ.get("LEGION_PORTFOLIO")
    return Path(v) if v else PROJECT_ROOT / "03_docs" / "portfolio.md"


def load_portfolio(path: Path | None = None) -> Portfolio:
    p = path or portfolio_path()
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise PMError(f"找不到 portfolio.md：{p}（主控 session 建立中；可用 LEGION_PORTFOLIO 指定）") from e
    return parse_portfolio(text)


# ───────────────────────────── git（唯讀） ─────────────────────────────

def git(repo: Path, *args: str) -> str:
    """`git --no-optional-locks -C <repo>`：連 status 都不去改 .git/index。失敗回空字串由呼叫端判斷。"""
    r = subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or f"git {' '.join(args)} exit {r.returncode}")
    return r.stdout


def repo_state(repo: Path) -> dict[str, Any]:
    if not (repo / ".git").exists():
        return {"exists": False, "error": "不是 git repo 或不存在"}
    try:
        porcelain = git(repo, "status", "--porcelain", "--untracked-files=all")
        return {"exists": True, "head": git(repo, "rev-parse", "HEAD").strip(),
                "branch": git(repo, "branch", "--show-current").strip(),
                "porcelain_sha": hashlib.sha256(porcelain.encode("utf-8")).hexdigest(),
                "dirty": porcelain.strip() != ""}
    except RuntimeError as e:
        return {"exists": True, "error": str(e)}


def _default_branch(repo: Path) -> str | None:
    for b in ("main", "master"):
        try:
            git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{b}")
            return b
        except RuntimeError:
            continue
    return None


def project_signals(repo: Path, default_branch: str | None = None) -> dict[str, Any]:
    st = repo_state(repo)
    if not st.get("exists") or "error" in st:
        return st
    out = dict(st)
    base = default_branch or _default_branch(repo)
    out["default_branch"] = base
    try:
        out["ahead_default"] = int(git(repo, "rev-list", "--count", f"{base}..HEAD").strip()) if base else None
        out["last_commit"] = git(repo, "log", "-1", "--format=%cI").strip() or None
        out["progress_last_commit"] = git(repo, "log", "-1", "--format=%cI", "--", "03_docs/progress.md").strip() or None
    except RuntimeError as e:
        out["error"] = str(e)
    spec = repo / "03_docs" / "spec.md"
    out["spec_unchecked"] = (len(re.findall(r"^\s*- \[ \]", spec.read_text(encoding="utf-8"), re.M))
                             if spec.is_file() else None)
    dates = [m.group(1) for f in (repo / "02_data").glob("verify_*.md")
             if (m := re.match(r"verify_(\d{8})", f.name))] if (repo / "02_data").is_dir() else []
    out["latest_verify"] = (f"{max(dates)[:4]}-{max(dates)[4:6]}-{max(dates)[6:]}" if dates else None)
    return out


# ───────────────────────────── 總表狀態對帳（唯讀） ─────────────────────────────

BRANCH_RE = re.compile(r"(?<![\w/])((?:claude|feat|fix|legion)/[A-Za-z0-9._-]+)")


def _is_ancestor(repo: Path, rev: str, base: str) -> bool:
    """rev 已在本機 base 或 origin/base（PR 在 GitHub 合併、本機 main 還沒更新時看後者）。"""
    for b in (base, f"refs/remotes/origin/{base}"):
        try:
            git(repo, "merge-base", "--is-ancestor", rev, b)
            return True
        except RuntimeError:
            continue
    return False


def _first_parent(repo: Path, base: str) -> set[str]:
    """預設分支（本機與 origin）的第一親代鏈。分支末端在這條鏈上 = 從沒分岔出去或快轉，不算「合併過的工作」。"""
    out: set[str] = set()
    for b in (base, f"refs/remotes/origin/{base}"):
        try:
            out.update(git(repo, "rev-list", "--first-parent", b).split())
        except RuntimeError:
            continue
    return out


def reconcile(pf: Portfolio) -> dict[str, Any]:
    """找出總表上未完成、但 git 已有完成跡象的待辦，只列證據不改檔。

    跡象兩種：(1) commit 標題以待辦編號開頭（例：「O3：…」；本文行不算），(2) 依據欄提到的分支以合併 commit
    併進預設分支（分支末端不在預設分支的第一親代鏈上；剛開還沒 commit 的分支、快轉合併都不算）。
    有跡象不代表完成（例：Q4 仍被資料源擋），由 PM 核對後才改狀態。
    """
    by_code = {p.code: p for p in pf.projects}
    candidates: list[dict[str, Any]] = []
    errors: list[str] = []
    fp_cache: dict[str, set[str]] = {}
    for it in pf.items:
        if it.done:
            continue
        proj = by_code[it.project]
        repo = proj.repo
        if not (repo / ".git").exists():
            errors.append(f"{it.id}：repo 不存在 {repo}")
            continue
        base = proj.default_branch or _default_branch(repo)
        num = it.id.split("/", 1)[1]
        evidence: list[dict[str, Any]] = []
        # git 的 grep 只粗篩（^ 會比對本文每一行，[] 又是逐位元組比對全形字），標題由 Python 精確判斷
        head_re = re.compile(rf"{re.escape(num)}[：:（( ]")
        try:
            log = git(repo, "log", "--all", "--fixed-strings", f"--grep={num}", "--format=%h%x09%cI%x09%s")
        except RuntimeError as e:
            errors.append(f"{it.id}：git log 失敗 {e}")
            log = ""
        for line in log.splitlines():
            h, when, subj = (line.split("\t", 2) + ["", ""])[:3]
            if not head_re.match(subj):
                continue
            evidence.append({"kind": "commit", "ref": h, "at": when, "subject": subj[:120],
                             "on_default": bool(base) and _is_ancestor(repo, h, base)})
        for br in sorted(set(BRANCH_RE.findall(it.basis))):
            try:
                tip = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{br}").strip()
            except RuntimeError:
                continue  # 分支不在這個 repo（可能已刪或在別處），不當證據
            if not base or not _is_ancestor(repo, tip, base):
                continue
            key = f"{repo}|{base}"
            if key not in fp_cache:
                fp_cache[key] = _first_parent(repo, base)
            fp = fp_cache[key]
            if tip not in fp:
                evidence.append({"kind": "branch_merged", "ref": br, "into": base})
        if evidence:
            candidates.append({"item": it.id, "status": it.status, "title": it.title[:80], "evidence": evidence})
    return {"generated_at": now_tpe().isoformat(timespec="seconds"),
            "checked": sum(1 for it in pf.items if not it.done), "candidates": candidates, "errors": errors}


# ───────────────────────────── 快照與排序 ─────────────────────────────

def _waiting_kind(w: str) -> str:
    wl = w.lower()
    if "david" in wl or w.strip() in ("人", "使用者"):
        return "david"
    if "外部" in w or "external" in wl:
        return "external"
    return "ai"


async def pm_status(store: Store, exclude_round: str | None = None) -> dict[str, Any]:
    """上一輪（排除進行中的這一輪）、未關閉派工、未回覆請示（晨報與快照共用）。"""
    now = now_tpe()
    starts = [e for e in await fetch_events(store, kinds=["round_start"]) if e["round_id"] != exclude_round]
    last = starts[-1]["ts"] if starts else None
    disp = await fetch_events(store, kinds=["dispatch", "close"])
    closed = {e["item_id"] for e in disp if e["kind"] == "close"}
    open_disp = sorted({e["item_id"] for e in disp if e["kind"] == "dispatch" and e["item_id"] not in closed})
    qa = await fetch_events(store, kinds=["ask", "answer"])
    answered = {e["item_id"] for e in qa if e["kind"] == "answer"}
    first_ask: dict[str, datetime] = {}
    for e in qa:
        if e["kind"] == "ask":
            first_ask.setdefault(e["item_id"], e["ts"])
    open_asks = {k: v for k, v in first_ask.items() if k not in answered}
    oldest = max(((now - v).total_seconds() / 86400 for v in open_asks.values()), default=None)
    return {"last_round": last.astimezone(TPE).isoformat(timespec="seconds") if last else None,
            "last_round_gap_h": round((now - last).total_seconds() / 3600, 1) if last else None,
            "open_dispatches": open_disp, "open_asks": len(open_asks),
            "oldest_ask_days": round(oldest, 1) if oldest is not None else None}


async def snapshot(store: Store | None, pf: Portfolio, today: date | None = None,
                   round_id: str | None = None) -> dict[str, Any]:
    today = today or now_tpe().date()
    projects = []
    for p in pf.projects:
        sig = await asyncio.to_thread(project_signals, p.repo, p.default_branch)
        items = []
        for it in pf.items:
            if it.project != p.code:
                continue
            if it.updated is not None:
                stale, src = (today - it.updated).days, "portfolio"
            else:
                lc = _parse_iso(sig.get("last_commit"))
                stale, src = ((today - lc.astimezone(TPE).date()).days if lc else None), "repo"
            items.append({**it.model_dump(mode="json"), "done": it.done, "phase": it.phase, "stale_days": stale,
                          "stale_source": src})
        projects.append({"code": p.code, "name": p.name, "repo": str(p.repo), "public": p.public,
                         "protected": p.protected, "goal": p.goal, "missing": p.missing, "signals": sig,
                         "items": items})
    out: dict[str, Any] = {"at": now_tpe().isoformat(timespec="seconds"), "today": today.isoformat(),
                           "portfolio_gaps": pf.gaps, "projects": projects}
    if store is not None:
        tasks = await store.list_tasks()
        cutoff = datetime.now(timezone.utc) - timedelta(hours=36)
        out["legion"] = {
            "waiting": [{"id": t.id, "title": t.title, "reason": t.wait_reason or ""}
                        for t in tasks if t.state == State.WAIT_HUMAN],
            "recent_halts": [{"id": t.id, "title": t.title, "reason": (t.halt_reason or "")[:120]} for t in tasks
                             if t.state == State.HALT and t.updated_at is not None and t.updated_at >= cutoff
                             and not (t.halt_reason or "").startswith("operator_cancel")]}
        out["pm"] = await pm_status(store, exclude_round=round_id)
    return out


def _natural(s: str) -> list[Any]:
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]


def rank(snap: dict[str, Any]) -> dict[str, Any]:
    """①有期限者在前、近者先 → ②等 David 的進 asks → ③投入少效益大 → 停滯久者先 → 編號小者先。

    🔄 進行中的另列 in_progress（已派出，不重複派）；⛔ 被擋或等外部的列 blocked；✅ 不排。
    """
    today = date.fromisoformat(snap["today"])
    lists: dict[str, list[dict[str, Any]]] = {"ai_next": [], "asks": [], "in_progress": [], "blocked": []}
    for p in snap["projects"]:
        for it in p["items"]:
            phase = it.get("phase") or ("done" if it["done"] else "todo")
            if phase == "done":
                continue
            kind = _waiting_kind(it["waiting"])
            dl = date.fromisoformat(it["deadline"]) if it["deadline"] else None
            score = VALUE_W[it["value"]] / EFFORT_W[it["effort"]]
            stale = it["stale_days"] if it["stale_days"] is not None else -1
            key = (dl is None, dl or date.max, -score, -stale, _natural(it["id"]))
            why = [f"期限 {dl.isoformat()}（剩 {(dl - today).days} 天）" if dl else "無期限",
                   f"投入 {it['effort']}／效益 {it['value']}（分數 {score:.2f}）",
                   f"停滯 {it['stale_days']} 天（來源 {it['stale_source']}）" if it["stale_days"] is not None
                   else "停滯天數未知"]
            if kind == "david":
                target, why = "asks", ["等 David 處理，彙整進本輪請示", *why]
            elif phase == "in_progress":
                target, why = "in_progress", ["進行中（已派出，不重複派）", *why]
            elif phase == "blocked" or kind == "external":
                target, why = "blocked", ["被擋或等外部", *why]
            else:
                target = "ai_next"
            lists[target].append({"id": it["id"], "title": it["title"], "project": p["code"],
                                  "waiting": it["waiting"], "reason": "；".join(why), "_key": key})
    out = {}
    for name, rows in lists.items():
        rows.sort(key=lambda r: r["_key"])
        out[name] = [{k: v for k, v in r.items() if k != "_key"} | {"order": i + 1} for i, r in enumerate(rows)]
    return out


# ───────────────────────────── 資源 ─────────────────────────────

class Probe:
    """實機讀數；測試用替身覆寫各方法。讀不到回 None，不報錯。"""

    nvidia_smi = "nvidia-smi"  # Windows 會從 System32 找到它（不靠 PATH），測試改這個屬性模擬沒有 GPU

    def gpu(self) -> dict[str, float] | None:
        try:
            r = subprocess.run([self.nvidia_smi, "--query-gpu=memory.used,memory.total,utilization.gpu",
                                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20)
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return None
        if r.returncode != 0 or not r.stdout.strip():
            return None
        used, total, util = (float(x) for x in r.stdout.strip().splitlines()[0].split(","))
        return {"used_mib": used, "total_mib": total, "util_pct": util, "free_gb": round((total - used) / 1024, 2)}

    def ram(self) -> dict[str, float] | None:
        if sys.platform == "win32":
            import ctypes

            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            m = MEMSTAT()
            m.dwLength = ctypes.sizeof(MEMSTAT)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):  # type: ignore[attr-defined]
                return None
            return {"total_gb": round(m.ullTotalPhys / 2**30, 2), "avail_gb": round(m.ullAvailPhys / 2**30, 2)}
        try:
            info = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines() if ":" in line)
            kb = lambda k: float(info[k].strip().split()[0])  # noqa: E731
            return {"total_gb": round(kb("MemTotal") / 2**20, 2), "avail_gb": round(kb("MemAvailable") / 2**20, 2)}
        except (OSError, KeyError, ValueError):
            return None

    def cpu(self) -> float | None:
        if sys.platform != "win32":
            return None
        import ctypes

        def times() -> tuple[int, int, int]:
            ft = [ctypes.c_ulonglong() for _ in range(3)]
            ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(x) for x in ft))  # type: ignore[attr-defined]
            return ft[0].value, ft[1].value, ft[2].value

        i1, k1, u1 = times()
        time.sleep(1)
        i2, k2, u2 = times()
        total = (k2 - k1) + (u2 - u1)  # kernel 時間已含 idle
        return round(100.0 * (1 - (i2 - i1) / total), 1) if total > 0 else None

    def disks(self) -> dict[str, float]:
        out: dict[str, float] = {}
        roots = [f"{c}:\\" for c in "CDEFGH"] if sys.platform == "win32" else ["/"]
        for r in roots:
            try:
                out[r[0] if sys.platform == "win32" else r] = round(shutil.disk_usage(r).free / 2**30, 1)
            except OSError:
                continue
        return out


def resources(probe: Probe | None = None) -> dict[str, Any]:
    pr = probe or Probe()
    gpu, ram, cpu, disks = pr.gpu(), pr.ram(), pr.cpu(), pr.disks()
    heavy: list[str] = []
    if ram is not None and ram["avail_gb"] < MIN_RAM_GB:
        heavy.append(f"RAM 可用 {ram['avail_gb']} GB < {MIN_RAM_GB} GB")
    if cpu is not None and cpu > MAX_CPU_PCT:
        heavy.append(f"CPU {cpu}% > {MAX_CPU_PCT}%")
    if "C" in disks and disks["C"] < MIN_C_FREE_GB:
        heavy.append(f"C 槽剩 {disks['C']} GB < {MIN_C_FREE_GB} GB（不在 C 寫大檔）")
    gpu_why = list(heavy)
    if gpu is None:
        gpu_why.append("讀不到 GPU（沒有 nvidia-smi 或執行失敗）")
    else:
        if gpu["free_gb"] < MIN_GPU_FREE_GB:
            gpu_why.append(f"GPU 可用 {gpu['free_gb']} GB < {MIN_GPU_FREE_GB} GB")
        if gpu["util_pct"] > MAX_GPU_UTIL:
            gpu_why.append(f"GPU 使用率 {gpu['util_pct']}% > {MAX_GPU_UTIL}%")
    return {"at": now_tpe().isoformat(timespec="seconds"), "gpu": gpu, "ram": ram, "cpu_pct": cpu, "disks_free_gb": disks,
            "heavy_ok": not heavy, "heavy_reasons": heavy, "gpu_ok": not gpu_why, "gpu_reasons": gpu_why}


# ───────────────────────────── 共用鎖 ─────────────────────────────

def lock_path() -> Path:
    v = os.environ.get("LEGION_HEAVY_LOCK")
    if not v:
        raise PMError("未設定 LEGION_HEAVY_LOCK（共用鎖檔的絕對路徑；PM 技能與派工說明會提供）")
    return Path(v)


def _decode_lock(data: bytes) -> str:
    """別的代理可能用 PowerShell 5.1 寫（UTF-16 或帶 BOM 的 UTF-8）。"""
    text = data.decode("utf-16", errors="replace") if data.startswith((b"\xff\xfe", b"\xfe\xff")) \
        else data.decode("utf-8-sig", errors="replace")
    return text.replace("\r\n", "\n")  # 與 read_text 的換行處理一致


def lock_status(path: Path) -> dict[str, Any]:
    try:
        data = path.read_bytes()
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        return {"held": False, "path": str(path)}
    raw = _decode_lock(data)
    try:
        content: Any = json.loads(raw)
        if not isinstance(content, dict):
            raise ValueError
    except ValueError:
        content = raw  # 別的代理手寫的內容：一樣視為有人持鎖
    ttl_raw = content.get("ttl_min", DEFAULT_TTL_MIN) if isinstance(content, dict) else DEFAULT_TTL_MIN
    ttl = ttl_raw if isinstance(ttl_raw, (int, float)) and not isinstance(ttl_raw, bool) and math.isfinite(ttl_raw) \
        and ttl_raw > 0 \
        else DEFAULT_TTL_MIN  # 別人手寫的 null／字串／負數：用預設，不讓晨報或 status 失敗
    acquired = _parse_iso(content.get("acquired_at")) if isinstance(content, dict) else None
    age = ((now_tpe() - acquired).total_seconds() if acquired else time.time() - mtime) / 60
    return {"held": True, "path": str(path), "content": content, "age_min": round(age, 1),
            "ttl_min": ttl, "stale": age > float(ttl)}


def lock_acquire(path: Path, owner: str, project: str = "", task: str = "", ttl_min: int = DEFAULT_TTL_MIN) -> bool:
    """原子建立（O_CREAT|O_EXCL）：同時很多人搶，只有一個會成功。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"owner": owner, "project": project, "task": task, "pid": os.getpid(),
                       "acquired_at": now_tpe().isoformat(timespec="seconds"), "ttl_min": ttl_min},
                      ensure_ascii=False)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(body + "\n")
    return True


def lock_release(path: Path, owner: str) -> tuple[bool, str]:
    st = lock_status(path)
    if not st["held"]:
        return False, "沒有人持鎖"
    c = st["content"]
    if not isinstance(c, dict) or c.get("owner") != owner:
        return False, f"持有者不是 {owner}（目前：{c.get('owner') if isinstance(c, dict) else '非 JSON 內容'}）"
    path.unlink()
    return True, "已釋放"


def lock_steal(path: Path, owner: str, project: str = "", task: str = "",
               ttl_min: int = DEFAULT_TTL_MIN) -> tuple[bool, Any]:
    """只搶過期的鎖：先把舊檔改名（原子，只有一人成功），再照常取鎖。回傳 (成功, 原內容)。"""
    st = lock_status(path)
    if not st["held"]:
        return lock_acquire(path, owner, project, task, ttl_min), None
    if not st["stale"]:
        return False, st["content"]
    moved = path.with_name(f"{path.name}.stale-{os.getpid()}-{time.time_ns()}")
    try:
        os.rename(path, moved)
    except FileNotFoundError:
        return False, st["content"]
    if lock_status(moved).get("content") != st["content"]:
        # 讀完到改名之間別人已經搶走並建了新鎖：搬錯了，放回去（rename 不覆寫；放不回就留著 .stale 檔供人工查）
        try:
            os.rename(moved, path)
        except OSError:
            pass
        return False, st["content"]
    ok = lock_acquire(path, owner, project, task, ttl_min)
    try:
        moved.unlink()
    except OSError:
        pass
    return ok, st["content"]


# ───────────────────────────── 防寫錯 repo ─────────────────────────────

def guard_state(pf: Portfolio) -> dict[str, Any]:
    return {p.code: repo_state(p.repo) for p in pf.projects}


def guard_compare(before: dict[str, Any], after: dict[str, Any], expect: dict[str, str]) -> dict[str, Any]:
    changed, unexpected, expected = [], [], []
    for code in sorted(set(before) | set(after)):
        b, a = before.get(code, {}), after.get(code, {})
        diff = [k for k in ("head", "branch", "porcelain_sha") if b.get(k) != a.get(k)]
        if not diff:
            continue
        row = {"project": code, "changed": diff, "before": b, "after": a}
        changed.append(row)
        ok = code in expect and a.get("branch") == expect[code]
        (expected if ok else unexpected).append(code)
    return {"changed": changed, "expected": expected, "unexpected": unexpected}


# ───────────────────────────── 指標 ─────────────────────────────

def week_bounds(week: str) -> tuple[datetime, datetime]:
    m = re.fullmatch(r"(\d{4})-W(\d{2})", week)
    if not m:
        raise PMError(f"--week 格式是 YYYY-Www（例：2026-W50）：{week}")
    mon = date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)
    start = datetime(mon.year, mon.month, mon.day, tzinfo=TPE)
    return start, start + timedelta(days=7)


def compute_metrics(events: list[dict[str, Any]], human_touches: list[dict[str, Any]], week: str) -> dict[str, Any]:
    """五項指標（公式見 spec「事件欄位與指標公式」）。events：pm_events 列（含 ts、kind、round_id、item_id、detail）；
    human_touches：Legion task_events 中 kind='human_touch' 的列（task_id、ts）。空分母輸出 None，不是 0。"""
    start, end = week_bounds(week)

    def inw(t: datetime) -> bool:
        return start <= t < end

    ev = sorted(events, key=lambda e: (e["ts"], e.get("id", 0)))
    by = {k: [e for e in ev if e["kind"] == k] for k in KINDS}

    # 1 打擾次數
    asks_w = [e for e in by["ask"] if inw(e["ts"])]
    covered = {t for e in asks_w for t in e["detail"].get("legion_task_ids", [])}
    touches = [h for h in human_touches if inw(h["ts"]) and h["task_id"] not in covered]
    interruptions = len({e["round_id"] for e in asks_w}) + len(touches)

    # 2 一次通過比例
    closes_w = [e for e in by["close"] if inw(e["ts"])]
    done_items = sorted({e["item_id"] for e in closes_w if e["detail"]["outcome"] == "done"})
    dropped = len({e["item_id"] for e in closes_w if e["detail"]["outcome"] == "dropped"})

    def first(kind: str, item: str) -> dict[str, Any] | None:
        return next((e for e in by[kind] if e["item_id"] == item), None)

    passed = 0
    for it in done_items:
        v, r = first("verify", it), first("review", it)
        if v and r and v["detail"]["result"] == "pass" and r["detail"]["must_fix"] == 0:
            passed += 1
    first_pass = round(passed / len(done_items), 4) if done_items else None

    # 3 推翻比例
    claimed = [e for e in by["verify"] if inw(e["ts"]) and e["detail"]["claimed_pass"] is True]
    overturned = sum(1 for e in claimed if e["detail"]["overturned"] is True)
    overturn_rate = round(overturned / len(claimed), 4) if claimed else None

    # 4 等人時間
    first_ask: dict[str, datetime] = {}
    for e in by["ask"]:
        first_ask.setdefault(e["item_id"], e["ts"])
    first_ans: dict[str, datetime] = {}
    for e in by["answer"]:
        t = _parse_iso(e["detail"]["answered_at"])
        if t is not None and (e["item_id"] not in first_ans or t < first_ans[e["item_id"]]):
            first_ans[e["item_id"]] = t
    waits = [(first_ans[k] - first_ask[k]).total_seconds() / 3600 for k in first_ans
             if k in first_ask and inw(first_ans[k])]
    open_at_end = [k for k, t in first_ask.items() if t < end and not (k in first_ans and first_ans[k] < end)]
    oldest = max(((end - first_ask[k]).total_seconds() / 86400 for k in open_at_end), default=None)

    # 5 每個驗收項花費（歸到 close 所在週；加總 dispatch／verify／review）
    closed_items = sorted({e["item_id"] for e in closes_w})
    cost: dict[str, Any] = {}
    for f in USAGE_FIELDS:
        vals, missing = [], 0
        for it in closed_items:
            xs = [e["detail"][f] for k in ("dispatch", "verify", "review") for e in by[k]
                  if e["item_id"] == it and f in e["detail"]]
            if xs:
                vals.append(float(sum(xs)))
            else:
                missing += 1
        cost[f] = {"median": round(median(vals), 4) if vals else None, "max": round(max(vals), 4) if vals else None,
                   "missing_items": missing}
    dispatched_w = {e["item_id"] for e in by["dispatch"] if inw(e["ts"])}
    closed_by_end = {e["item_id"] for e in by["close"] if e["ts"] < end}
    return {
        "week": week, "from": start.isoformat(), "to": end.isoformat(),
        "interruptions": interruptions, "ask_items": len(asks_w), "legion_touches_counted": len(touches),
        "first_pass_rate": first_pass, "first_pass_done_items": len(done_items), "dropped_items": dropped,
        "overturn_rate": overturn_rate, "verify_claimed_pass": len(claimed), "overturned": overturned,
        "wait_avg_h": round(sum(waits) / len(waits), 2) if waits else None, "answered": len(waits),
        "unanswered_at_end": len(open_at_end), "oldest_unanswered_days": round(oldest, 2) if oldest is not None else None,
        "cost_per_item": cost, "closed_items": len(closed_items),
        "in_progress_items": len(dispatched_w - closed_by_end),
    }


METRIC_ROWS = (("interruptions", "pm.interruptions"), ("first_pass_rate", "pm.first_pass_rate"),
               ("overturn_rate", "pm.overturn_rate"), ("wait_avg_h", "pm.wait_avg_h"),
               ("unanswered_at_end", "pm.unanswered_at_end"))


def append_metrics(path: Path, m: dict[str, Any], commit: str, command: str) -> int:
    """追加到 02_data/metrics.csv（date、commit、metric、value、command），沿用既有表頭與 LF。"""
    with path.open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    if header != ["date", "commit", "metric", "value", "command"]:
        raise PMError(f"{path} 表頭不是 date,commit,metric,value,command：{header}")
    rows = [(f"{m['week']}.{name}", m[key]) for key, name in METRIC_ROWS]
    for f in USAGE_FIELDS:
        rows.append((f"{m['week']}.pm.cost_per_item.{f}.median", m["cost_per_item"][f]["median"]))
    now = now_tpe().isoformat(timespec="seconds")
    with path.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        for name, value in rows:
            w.writerow([now, commit, name, "" if value is None else value, command])
    return len(rows)


# ───────────────────────────── 輪次報告 ─────────────────────────────

def render_report(round_id: str, events: list[dict[str, Any]]) -> str:
    def last(kind: str) -> dict[str, Any] | None:
        xs = [e for e in events if e["kind"] == kind]
        return xs[-1]["detail"] if xs else None

    snap, rk = last("snapshot"), last("rank")
    if snap is None or rk is None:
        raise PMError(f"輪次 {round_id} 缺 {'snapshot' if snap is None else 'rank'} 事件，無法產生報告"
                      "（先以同一個 --round 執行 legion pm snapshot 與 legion pm rank）")
    res = last("resources")
    guards = [e["detail"] for e in events if e["kind"] == "guard"]
    asks = [e for e in events if e["kind"] == "ask"]
    lines = [f"# PM 輪次報告 {round_id}", "",
             f"產生時間 {now_tpe().isoformat(timespec='seconds')}｜快照時間 {snap.get('at', '')}", ""]
    pm = snap.get("pm") or {}
    if pm:
        lines += [f"上一輪：{pm.get('last_round') or '（無）'}；未關閉派工 {len(pm.get('open_dispatches', []))}；"
                  f"未回覆請示 {pm.get('open_asks', 0)}（最久 {pm.get('oldest_ask_days') or 0} 天）", ""]
    lines += ["## 各專案", ""]
    for p in snap["projects"]:
        s = p["signals"]
        lines.append(f"### {p['code']}（{p['name']}）")
        if s.get("error") or not s.get("exists"):
            lines += [f"- ⚠ 讀不到 repo：{s.get('error', '不存在')}", ""]
            continue
        lines += [f"- repo：`{p['repo']}`；分支 `{s.get('branch')}`；HEAD `{(s.get('head') or '')[:7]}`；"
                  f"{'有未提交變更' if s.get('dirty') else '乾淨'}；領先 {s.get('default_branch')} {s.get('ahead_default')}",
                  f"- spec 未勾 {s['spec_unchecked'] if s.get('spec_unchecked') is not None else '（無 spec）'}；最新 verify {s.get('latest_verify') or '（無）'}；"
                  f"progress 最後更新 {s.get('progress_last_commit') or '（無）'}",
                  f"- 待辦 {sum(1 for i in p['items'] if not i['done'])} 項（完成 {sum(1 for i in p['items'] if i['done'])}）",
                  ""]
    lines += ["## 本輪排序（AI 可做）", ""]
    lines += [f"{r['order']}. `{r['id']}` {r['title']}：{r['reason']}" for r in rk["ai_next"][:15]] or ["（無）"]
    lines += ["", "## 等 David", ""]
    lines += [f"- `{r['id']}` {r['title']}：{r['reason']}" for r in rk["asks"]] or ["- （無）"]
    if rk.get("in_progress"):
        lines += ["", "## 進行中（已派出）", "", *[f"- `{r['id']}` {r['title']}" for r in rk["in_progress"]]]
    if rk.get("blocked"):
        lines += ["", "## 被擋或等外部", "", *[f"- `{r['id']}` {r['title']}" for r in rk["blocked"]]]
    if asks:
        lines += ["", "## 本輪請示（一次彙整）", ""]
        for e in asks:
            d = e["detail"]
            lines.append(f"- `{e['item_id']}`：選項 {'／'.join(map(str, d['options']))}；推薦 {d['recommend']}")
    if res:
        lines += ["", "## 資源", "",
                  f"- 重工作 {'可' if res['heavy_ok'] else '不可'}（{'；'.join(res['heavy_reasons']) or '門檻內'}）；"
                  f"GPU 工作 {'可' if res['gpu_ok'] else '不可'}（{'；'.join(res['gpu_reasons']) or '門檻內'}）",
                  f"- RAM {res.get('ram')}；CPU {res.get('cpu_pct')}%；GPU {res.get('gpu')}；磁碟剩餘 {res.get('disks_free_gb')}"]
    checks = [g for g in guards if g.get("mode") == "check"]
    if checks:
        g = checks[-1]
        lines += ["", "## 防寫錯 repo", "",
                  f"- 有變更：{', '.join(c['project'] for c in g['changed']) or '無'}；"
                  f"預期內：{', '.join(g['expected']) or '無'}；**非預期：{', '.join(g['unexpected']) or '無'}**"]
    work = [e for e in events if e["kind"] in ("dispatch", "verify", "review", "close")]
    if work:
        lines += ["", "## 派工與核對", ""]
        for e in work:
            d = e["detail"]
            extra = {"dispatch": f"模型 {d.get('model')}", "verify": f"重跑 {d.get('result')}"
                     + ("，**推翻子代理自述**" if d.get("overturned") else ""),
                     "review": f"必修 {d.get('must_fix')}", "close": f"結果 {d.get('outcome')}"}[e["kind"]]
            lines.append(f"- {e['ts'].astimezone(TPE).strftime('%H:%M')} {e['kind']} `{e['item_id']}`：{extra}")
    if snap.get("portfolio_gaps"):
        lines += ["", "## portfolio 欄位落差", "", *[f"- {g}" for g in snap["portfolio_gaps"]]]
    lines += ["", f"_由 {ATTRIBUTION} 產生；資料來源：pm_events（只追加）_"]
    return "\n".join(lines) + "\n"


async def write_report(store: Store, settings: Settings, round_id: str) -> Path:
    if not ROUND_RE.match(round_id):
        raise PMError(f"round_id 只能用英數、底線、連字號：{round_id}")
    events = await fetch_events(store, round_id=round_id)
    text = render_report(round_id, events)
    path = settings.ai_dir / "reports" / f"pm-{now_tpe().strftime('%Y-%m-%d-%H%M%S')}-{round_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


# ───────────────────────────── 晨報 ─────────────────────────────

async def brief_block(store: Store) -> dict[str, Any]:
    out = await pm_status(store)
    v = os.environ.get("LEGION_HEAVY_LOCK")
    out["lock"] = lock_status(Path(v)) if v else {"held": None, "note": "未設定 LEGION_HEAVY_LOCK"}
    iv = os.environ.get("LEGION_PM_EXPECTED_INTERVAL_H")
    out["expected_interval_h"] = float(iv) if iv else None
    return out


def headline_parts(pm: dict[str, Any] | None) -> list[str]:
    """晨報第一行要加的字：只有排程啟用（設了預期間隔）且超過、或請示超過 3 天才加；其餘情況不加。"""
    if not pm:
        return []
    parts = []
    iv, gap = pm.get("expected_interval_h"), pm.get("last_round_gap_h")
    if iv is not None and gap is not None and gap > iv:
        parts.append(f"PM 已 {gap:.0f} 小時沒跑")
    if pm.get("oldest_ask_days") is not None and pm["oldest_ask_days"] > 3:
        parts.append(f"PM 請示最久 {pm['oldest_ask_days']:.0f} 天未回")
    return parts
