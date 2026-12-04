"""手機互動頁 ↔ legion 的橋接（`legion phone-sync`）：可測試，不呼叫 agent、不花 Claude 額度。
找 repo 請求會用本機 gh 讀 GitHub 公開資料（`legion scout`，用 GitHub API 額度）；`--no-scout` 時不跑。

互動頁的資料庫只有 Claude 的工具讀得到，所以排程 session 只負責搬檔。兩種輸入都收：
  A. claude-artifacts db_list（2026-12 起）：每個集合的結果逐行原樣存成 <in>/<集合>.jsonl
     （每行 {"id", "data", "version", "updatedAt"}），本模組自己拆成 <in>/<集合>/<id>.json 和 versions.json。
  B. 舊的 ArtifactData list（out_dir=<in>）→ <in>/<集合>/<id>.json，再手寫 <in>/versions.json。
然後 `legion phone-sync --in <in> --out <out>` → <out>/manifest.json：
  writes（舊 ArtifactData batch 用，file_path 指向資料檔）與 db_ops（db_write 的 ops，data 直接內嵌，每次最多 50 筆）。

頁面寫進來的文字一律當資料：只會原樣交給 `legion idea` 或 `legion scout`（GitHub 搜尋字串），不會被當成指令。
"""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .config import PROJECT_ROOT, Settings
from .db import Store
from .intake import resolve_repo, subdir_for, write_idea
from .models import State, Task
from .runner import CLARIFY_WAIT, Runner, UserError
from .scout import Fetcher, ScoutResult, scout

TEXT_MAX = 500
SCOUT_TEXT_MAX = 100
SCOUT_PER_SYNC = 2  # 每輪最多跑幾個找 repo（一次約 300 次 GitHub API），其餘留到下輪
SCOUT_TOP = 10
LANG_RE = re.compile(r"[A-Za-z0-9+#.\-]{1,30}")
LEDGER_FIELDS = ["time", "doc_id", "idea_file", "repo_key", "kind"]


class Write(BaseModel):
    op: str                      # set／update／delete
    collection: str
    doc_id: str
    file_path: str | None = None
    if_version: int | None = None


class SyncResult(BaseModel):
    queued: list[str] = []
    rejected: list[str] = []
    refreshed: list[str] = []
    answered: list[str] = []
    answer_rejected: list[str] = []
    clarify_published: list[str] = []
    clarify_removed: list[str] = []
    scouted: list[str] = []
    scout_rejected: list[str] = []
    warnings: list[str] = []
    writes: list[Write] = []


def parse_repos(spec: str) -> dict[str, Path]:
    """`sandbox=sandbox_repo;legion=.` → {key: 絕對路徑}；相對路徑以 legion 專案根目錄為準。"""
    out: dict[str, Path] = {}
    for part in spec.split(";"):
        key, sep, path = part.partition("=")
        if not sep or not key.strip() or not path.strip():
            continue
        p = Path(path.strip())
        out[key.strip()] = (p if p.is_absolute() else Path(PROJECT_ROOT) / p).resolve()
    return out


COLLECTIONS = ("ideas", "answers", "clarify", "scouts")
DOC_ID_RE = re.compile(r"[A-Za-z0-9_\-][A-Za-z0-9_.\-]{0,127}")
WIN_RESERVED_RE = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?")
DB_OPS_MAX = 50  # db_write 一次最多 50 個 op
JSONL_MARK = ".versions_from_jsonl"  # 有這個檔＝versions.json 是 import_db_list 寫的，可以重跑覆蓋


def import_db_list(in_dir: Path) -> list[str]:
    """把 <in>/<集合>.jsonl（db_list 逐行原樣）拆成 <in>/<集合>/<id>.json，版本寫成 versions.json。

    回傳警告。四個集合的 .jsonl 要齊（空集合寫空檔），整行不是 JSON 就丟 ValueError：
    那是抄寫出錯，寧可這輪停下，也不要用抄錯的資料寫回手機頁。
    單筆 id／data／version 不合法只略過那筆並警告（頁面資料不可信，不能讓一筆卡住整個橋接）。
    沒有任何 .jsonl 時什麼都不做（舊 ArtifactData 流程）。
    """
    found = [c for c in COLLECTIONS if (in_dir / f"{c}.jsonl").exists()]
    if not found:
        return []
    missing = [c for c in COLLECTIONS if c not in found]
    if missing:
        raise ValueError(f"缺 {'、'.join(f'{c}.jsonl' for c in missing)}：四個集合都要有（沒有文件就寫空檔）")
    vf, mark = in_dir / "versions.json", in_dir / JSONL_MARK
    if vf.exists() and not mark.exists():
        raise ValueError("資料夾裡已有手寫的 versions.json：版本只能有一個來源，請換一個新資料夾")
    versions: dict[str, int] = {}
    seen: dict[str, str] = {}
    warnings: list[str] = []
    for c in COLLECTIONS:
        (in_dir / c).mkdir(parents=True, exist_ok=True)
        # 只用 \n 切行：splitlines() 也會切 U+2028／U+0085，而它們可以原樣出現在 JSON 字串裡
        lines = (in_dir / f"{c}.jsonl").read_bytes().decode("utf-8-sig").split("\n")
        for i, line in enumerate(lines, 1):
            line = line.removesuffix("\r")
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"{c}.jsonl 第 {i} 行不是 JSON：{e.msg}") from e
            if not isinstance(row, dict):
                raise ValueError(f"{c}.jsonl 第 {i} 行不是物件")
            doc_id, data, ver = row.get("id"), row.get("data"), row.get("version")
            if (not isinstance(doc_id, str) or not DOC_ID_RE.fullmatch(doc_id)
                    or WIN_RESERVED_RE.fullmatch(doc_id)):
                warnings.append(f"{c}.jsonl 第 {i} 行的 id 不合法：略過")
                continue
            if not isinstance(data, dict) or not isinstance(ver, int) or isinstance(ver, bool) or ver < 1:
                warnings.append(f"{c}/{doc_id} 缺 data 或 version：略過")
                continue
            folded = f"{c}/{doc_id.casefold()}"  # Windows 檔名不分大小寫：A1 和 a1 會寫到同一個檔
            if folded in seen:
                raise ValueError(f"{c}.jsonl 有重複的 id（只差大小寫也算）：第 {i} 行")
            seen[folded] = doc_id
            versions[f"{c}/{doc_id}"] = ver
            (in_dir / c / f"{doc_id}.json").write_bytes(
                (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    mark.write_bytes(b"")
    vf.write_bytes((json.dumps(versions, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return warnings


def db_ops(writes: list[Write]) -> list[dict[str, Any]]:
    """manifest 的 writes 轉成 claude-artifacts db_write 的 ops（data 內嵌）。"""
    ops: list[dict[str, Any]] = []
    for w in writes:
        op: dict[str, Any] = {"op": w.op, "path": f"{w.collection}/{w.doc_id}"}
        if w.file_path:
            op["data"] = json.loads(Path(w.file_path).read_bytes().decode("utf-8"))
        if w.if_version is not None:
            op["ifVersion"] = w.if_version
        ops.append(op)
    return ops


def _docs(in_dir: Path, collection: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for f in sorted((in_dir / collection).glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            out[f.stem] = data
    return out


def _ledger(settings: Settings) -> Path:
    return settings.data_dir / "phone_sync.csv"


def _seen(settings: Settings) -> dict[str, str]:
    p = _ledger(settings)
    if not p.exists():
        return {}
    with p.open(encoding="utf-8", newline="") as f:
        return {r["doc_id"]: r["idea_file"] for r in csv.DictReader(f)}


def _record(settings: Settings, doc_id: str, idea_file: str, repo_key: str, kind: str) -> None:
    p = _ledger(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with p.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow({"time": datetime.now().astimezone().isoformat(timespec="seconds"), "doc_id": doc_id,
                    "idea_file": idea_file, "repo_key": repo_key, "kind": kind})


def _check_idea(v: dict[str, Any], repos: dict[str, Path]) -> tuple[str, str, str]:
    text, key, kind = v.get("text"), v.get("repo_key"), v.get("kind", "write")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("想法是空的")
    if len(text) > TEXT_MAX:
        raise ValueError(f"想法超過 {TEXT_MAX} 字")
    if not isinstance(key, str) or key not in repos:
        raise ValueError(f"目標專案不在白名單：{key!r}（可用：{'、'.join(repos) or '無，請設定 LEGION_PHONE_REPOS'}）")
    if kind not in ("write", "readonly"):
        raise ValueError(f"類型必須是 write 或 readonly：{kind!r}")
    return text.strip(), key, kind


def _check_scout(v: dict[str, Any]) -> tuple[str, str | None]:
    text, lang = v.get("text"), v.get("lang") or None
    if not isinstance(text, str) or not text.strip():
        raise ValueError("關鍵字是空的")
    if len(text) > SCOUT_TEXT_MAX:
        raise ValueError(f"關鍵字超過 {SCOUT_TEXT_MAX} 字")
    if lang is not None and (not isinstance(lang, str) or not LANG_RE.fullmatch(lang)):
        raise ValueError(f"語言格式不對：{lang!r}（例：python、typescript）")
    return " ".join(text.split()), lang


def _scout_doc(res: Any, now: str) -> dict[str, Any]:
    top = [{"rank": x.rank, "name": x.metrics.full_name, "url": x.metrics.url, "total": x.total,
            "stars": x.metrics.stars, "archived": x.metrics.archived, "description": x.metrics.description[:140]}
           for x in res.ranked[:SCOUT_TOP]]
    report = Path(res.md_path).name
    return {"status": "done", "report": f"AI/scout/{report}", "candidates": res.candidates, "top": top,
            "note": f"候選 {res.candidates} 個" + ("" if res.stars_available else "；動能量不到，權重已分給其他類"),
            "synced_at": now}


def _redo_doc(settings: Settings, report: str, now: str) -> dict[str, Any]:
    """寫回失敗後補寫：從 02_data/scout/<同名>.json 重建前 10 名；讀不到就只給報告路徑。"""
    jp = settings.data_dir / "scout" / Path(report).with_suffix(".json").name
    try:
        return _scout_doc(ScoutResult.model_validate_json(jp.read_text(encoding="utf-8")), now)
    except (OSError, ValueError):
        return {"status": "done", "report": f"AI/scout/{report}", "note": "已完成（結果見報告）", "synced_at": now}


def _task_for(tasks: list[Task], idea_file: str) -> Task | None:
    for t in tasks:
        if t.source_path and Path(t.source_path).name in (idea_file, f"{t.id}__{idea_file}"):
            return t
    return None


def _task_fields(t: Task) -> dict[str, Any]:
    state = t.state.value + (f"（{t.wait_reason}）" if t.state == State.WAIT_HUMAN and t.wait_reason else "")
    return {"task_id": t.id, "task_state": state}


class _Out:
    def __init__(self, out_dir: Path, versions: dict[str, int], existing: set[str]) -> None:
        self.dir, self.versions, self.existing = out_dir, versions, existing
        self.writes: list[Write] = []
        self.warnings: list[str] = []
        (out_dir / "data").mkdir(parents=True, exist_ok=True)

    def put(self, op: str, collection: str, doc_id: str, data: dict[str, Any] | None = None) -> None:
        key = f"{collection}/{doc_id}"
        if key in self.existing and key not in self.versions:
            # 沒有版本就寫，可能蓋掉手機剛改的內容：寧可這輪不寫，下輪再補
            self.warnings.append(f"versions.json 缺 {key}：這筆不寫回")
            return
        fp = None
        if data is not None:
            f = self.dir / "data" / f"{collection}__{doc_id}.json"
            f.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            fp = str(f.resolve())  # 絕對路徑：排程 session 的工作目錄不一定相同
        self.writes.append(Write(op=op, collection=collection, doc_id=doc_id, file_path=fp,
                                 if_version=self.versions.get(f"{collection}/{doc_id}")))


async def sync(settings: Settings, store: Store, in_dir: Path, out_dir: Path, by: str = "phone",
               repos_spec: str | None = None, fetcher: Fetcher | None = None) -> SyncResult:
    repos = parse_repos(settings.phone_repos if repos_spec is None else repos_spec)
    import_warnings = import_db_list(in_dir)
    versions_file = in_dir / "versions.json"
    versions: dict[str, int] = {}
    if versions_file.exists():
        raw = json.loads(versions_file.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("versions.json 必須是物件")
        versions = {str(k): int(v) for k, v in raw.items() if isinstance(v, int) and not isinstance(v, bool)}
    docs = {c: _docs(in_dir, c) for c in COLLECTIONS}
    existing = {f"{c}/{d}" for c, ds in docs.items() for d in ds}
    out, res = _Out(out_dir, versions, existing), SyncResult(warnings=import_warnings)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    seen = _seen(settings)
    tasks = await store.list_tasks()
    if not repos:  # 白名單沒設（例如環境變數漏設）：想法留在 new，下輪再處理，不要永久拒收
        res.warnings.append("白名單是空的（LEGION_PHONE_REPOS 或 --repos）：這輪不處理新想法")

    # 1. 新想法 → INBOX；已排入的 → 回填任務編號與狀態
    for doc_id, v in docs["ideas"].items():
        status = v.get("status")
        if status == "new" and not repos and doc_id not in seen:
            continue
        if status == "new":
            if doc_id in seen:  # 上次寫回失敗：不重複建想法，只補狀態
                out.put("update", "ideas", doc_id, {"status": "queued", "idea_file": seen[doc_id],
                                                    "note": "已排入", "synced_at": now})
                res.queued.append(doc_id)
                continue
            try:
                text, key, kind = _check_idea(v, repos)
                repo = resolve_repo(str(repos[key]), settings, Path(PROJECT_ROOT))
                if repo is None:
                    raise ValueError(f"{key} 找不到 git repo")
                sub = subdir_for(str(repos[key]), settings, repo, kind)
                path = write_idea(settings, text, repo, kind, subdir=sub)
            except (ValueError, OSError) as exc:
                out.put("update", "ideas", doc_id, {"status": "rejected", "note": str(exc)[:200], "synced_at": now})
                res.rejected.append(doc_id)
                continue
            _record(settings, doc_id, path.name, key, kind)
            out.put("update", "ideas", doc_id, {"status": "queued", "idea_file": path.name, "note": "已排入",
                                                "synced_at": now})
            res.queued.append(doc_id)
        elif status == "queued" and isinstance(v.get("idea_file"), str):
            t = _task_for(tasks, v["idea_file"])
            if t is not None:
                fields = _task_fields(t)
                if any(v.get(k) != val for k, val in fields.items()):
                    out.put("update", "ideas", doc_id, {**fields, "synced_at": now})
                    res.refreshed.append(doc_id)

    # 2. 手機的答案 → legion clarify（題目已換過或任務不在等答案，就拒收並說明）
    runner = Runner(settings, store, _NoAgent())
    for task_id, v in docs["answers"].items():
        if v.get("status") != "new":
            continue
        answer_key = f"answers/{task_id}@{v.get('asked_at', '')}"
        if answer_key in seen:  # 上次已套用但寫回失敗：不要誤報成拒收
            out.put("update", "answers", task_id, {"status": "done", "note": "已套用", "synced_at": now})
            res.answered.append(task_id)
            continue
        try:
            task = await store.get_task(task_id)
        except (KeyError, LookupError, ValueError):
            task = None
        try:
            if task is None:
                raise UserError(f"找不到任務 {task_id}")
            c = Runner._clarify_pending(task)
            if c is None:
                raise UserError(f"{task_id} 已不在等需求釐清（{task.state.value}）")
            if v.get("asked_at") and str(v["asked_at"]) != str(c.get("asked_at")):
                raise UserError("題目已更新，請重新回答")
            picks = v.get("picks") if isinstance(v.get("picks"), dict) else {}
            answers = None if v.get("mode") == "defaults" or not picks else {str(k): str(x) for k, x in picks.items()}
            t = await runner.clarify(task_id, answers, by)
            _record(settings, answer_key, "", "", "answer")
            out.put("update", "answers", task_id, {"status": "done", "note": f"已套用 → {t.state.value}",
                                                   "synced_at": now})
            res.answered.append(task_id)
        except (UserError, ValueError) as exc:
            out.put("update", "answers", task_id, {"status": "rejected", "note": str(exc)[:200], "synced_at": now})
            res.answer_rejected.append(task_id)

    # 3. 找 repo → legion scout（不用 AI；用本機 gh），前 10 名寫回頁面，完整報告在 vault/AI/scout
    ran = 0
    for doc_id, v in sorted(docs["scouts"].items(), key=lambda kv: str(kv[1].get("created_at", ""))):
        if v.get("status") != "new":
            continue
        key = f"scouts/{doc_id}"
        if key in seen:  # 上次已跑但寫回失敗：不重跑，從當時的 JSON 重建前 10 名
            out.put("update", "scouts", doc_id, _redo_doc(settings, seen[key], now))
            res.scouted.append(doc_id)
            continue
        if key in out.existing and key not in out.versions:  # 跑完也寫不回：先不跑，免得白花 API
            res.warnings.append(f"versions.json 缺 {key}：這輪不找")
            continue
        try:
            text, lang = _check_scout(v)
        except ValueError as exc:
            out.put("update", "scouts", doc_id, {"status": "rejected", "note": str(exc)[:200], "synced_at": now})
            res.scout_rejected.append(doc_id)
            continue
        if fetcher is None:  # --no-scout（排程第二次同步）：留在 new，下一輪第一次同步再跑；不算警告
            continue
        if ran >= SCOUT_PER_SYNC:
            res.warnings.append(f"找 repo 每輪最多 {SCOUT_PER_SYNC} 個：{doc_id} 留到下輪")
            continue
        ran += 1
        try:
            r = await scout(settings, fetcher, text, lang=lang, top=SCOUT_TOP)
        except Exception as exc:  # noqa: BLE001 —— 單一請求出錯只拒收這一筆並回報，不能卡住整輪寫回
            out.put("update", "scouts", doc_id, {"status": "rejected",
                                                 "note": f"執行失敗：{type(exc).__name__}: {exc}"[:200],
                                                 "synced_at": now})
            res.scout_rejected.append(doc_id)
            continue
        if r.candidates == 0:  # 關鍵字太窄，或 gh 未登入／額度用完：不記帳本，下次可重送
            out.put("update", "scouts", doc_id, {"status": "rejected", "synced_at": now,
                                                 "note": "沒有候選：關鍵字太窄，或電腦端 gh 未登入／GitHub API 額度用完"})
            res.scout_rejected.append(doc_id)
            res.warnings.append(f"找 repo {doc_id} 沒有候選（若持續發生，檢查 gh auth status）")
            continue
        _record(settings, key, Path(r.md_path).name, "", "scout")
        out.put("update", "scouts", doc_id, _scout_doc(r, now))
        res.scouted.append(doc_id)

    # 4. 待答題目 → 互動頁（答完或不再等待的就移除）
    tasks = await store.list_tasks([State.WAIT_HUMAN])
    pending = {t.id: (t, c) for t in tasks if (c := Runner._clarify_pending(t)) is not None
               and t.wait_reason == CLARIFY_WAIT}
    existing = docs["clarify"]
    for task_id, (t, c) in pending.items():
        doc = {"title": t.title, "asked_at": str(c.get("asked_at", "")),
               "questions": [{k: q.get(k) for k in ("id", "question", "options", "default", "why")}
                             for q in c.get("questions", [])]}
        if existing.get(task_id) != doc:
            out.put("set", "clarify", task_id, doc)
            res.clarify_published.append(task_id)
    for task_id in existing:
        if task_id not in pending:
            out.put("delete", "clarify", task_id)
            res.clarify_removed.append(task_id)

    res.writes = out.writes
    res.warnings += out.warnings
    ops = db_ops(out.writes)
    manifest = {"writes": [w.model_dump(exclude_none=True) for w in out.writes],
                "db_ops": [ops[i:i + DB_OPS_MAX] for i in range(0, len(ops), DB_OPS_MAX)],
                "summary": res.model_dump(exclude={"writes"})}
    (out_dir / "manifest.json").write_bytes((json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return res


class _NoAgent:
    """phone-sync 不呼叫 agent；clarify 只改狀態。被呼叫就是程式錯誤。"""

    name = "none"

    async def run(self, call: Any) -> Any:  # pragma: no cover
        raise RuntimeError("phone-sync 不應呼叫 agent")
