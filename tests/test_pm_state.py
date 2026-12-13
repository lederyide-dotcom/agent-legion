"""PM 快照、排序、資源、共用鎖、防寫錯 repo（spec_pm_agent.md 第 3～7 項）。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import Env

from legion import pm
from legion.cli import main

SRC = str(Path(__file__).resolve().parents[1] / "src")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def make_repo(path: Path, branch: str = "main", files: dict[str, str] | None = None) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", branch)
    _git(path, "config", "user.email", "t@example.invalid")
    _git(path, "config", "user.name", "t")
    for rel, text in ({"README.md": "x\n"} | (files or {})).items():
        f = path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text.encode("utf-8"))
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "init")
    return path


def portfolio_text(a: Path, b: Path, air_updated: str = "2026-12-10", extra_air_rows: str = "") -> str:
    """與 03_docs/portfolio.md 的格式約定相同：## 代號、- 欄位：值、固定欄位待辦表。"""
    return f"""# 專案總表（portfolio）

### 格式約定
- 這節不是專案（標題不是 ## 代號）

| 編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據 |
|---|---|---|---|---|---|---|---|
| X1 | 說明節裡的表格不算待辦 | ⏳ | — | AI | S | H | — |

## legion
- 名稱：Legion
- repo：{a}
- 預設分支：main
- 公開：否
- 不可碰：無
- 最後更新：2026-12-10

| 編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據 |
|---|---|---|---|---|---|---|---|
| A1 | 有期限的事 | ⏳ | 2026-12-20 | AI | L | L | x |
| A3 | 已完成 | ✅ | — | AI | — | — | x |
| A4 | 進行中 | 🔄 | — | AI | M | H | x |

## air
- 名稱：空品
- repo：{b}
- 公開：是
- 不可碰：gh-pages, claude/optimize-*
- 最後更新：{air_updated}

| 編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據 |
|---|---|---|---|---|---|---|---|
| A2 | 等 David 決定 | ⏳ | — | David | S | H | x |
{extra_air_rows}"""


@pytest.fixture()
def repos(tmp_path: Path) -> tuple[Path, Path]:
    a = make_repo(tmp_path / "legion", "main", {"03_docs/spec.md": "- [ ] a\n- [x] b\n- [ ] c\n",
                                                "02_data/verify_20261211.md": "v\n", "02_data/verify_20261212.md": "v\n",
                                                "03_docs/progress.md": "p\n"})
    b = make_repo(tmp_path / "air", "master")
    _git(a, "switch", "-q", "-c", "feat")
    (a / "new.txt").write_bytes(b"n\n")
    _git(a, "add", "-A")
    _git(a, "commit", "-q", "-m", "feat")
    return a, b


# ───────── 解析與快照 ─────────

def test_parse_portfolio_sections_items_and_defaults(repos: tuple[Path, Path]) -> None:
    a, b = repos
    pf = pm.parse_portfolio(portfolio_text(a, b, extra_air_rows="| B1 | 缺欄位的事 | ⏳ | — |  |  |  | x |\n"))
    assert [p.code for p in pf.projects] == ["legion", "air"]
    leg, air = pf.projects
    assert leg.public is False and leg.protected == [] and leg.default_branch == "main"
    assert air.protected == ["gh-pages", "claude/optimize-*"] and air.default_branch is None
    assert "預設分支" in air.missing
    assert [i.id for i in pf.items] == ["legion/A1", "legion/A3", "legion/A4", "air/A2", "air/B1"]
    assert [i.phase for i in pf.items] == ["todo", "done", "in_progress", "todo", "todo"]
    a3 = pf.items[1]
    assert a3.missing == []  # ✅ 列的投入／效益可以是「—」
    b1 = pf.items[-1]
    assert set(b1.missing) >= {"waiting", "effort", "value"}
    assert (b1.effort, b1.value, b1.waiting, b1.deadline) == ("M", "M", "AI", None)
    assert pf.items[0].deadline == date(2026, 12, 20) and pf.items[0].updated == date(2026, 12, 10)


def test_parse_real_portfolio_if_present() -> None:
    """主 checkout 的 portfolio.md 要能被解析（格式由主控 session 維護；不存在就略過）。"""
    env = os.environ.get("LEGION_PORTFOLIO")
    real = Path(env) if env else None
    if real is None or not real.is_file():
        pytest.skip("未設定 LEGION_PORTFOLIO 或檔案不存在")
    pf = pm.parse_portfolio(real.read_text(encoding="utf-8"))
    assert {"legion", "owui", "airq"} <= {p.code for p in pf.projects}
    assert all(i.id.split("/")[0] in {p.code for p in pf.projects} for i in pf.items)


HEAD = "| 編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據 |\n|---|---|---|---|---|---|---|---|\n"


@pytest.mark.parametrize("text,msg", [
    ("## legion\n- 名稱：x\n", "repo 絕對路徑"),
    ("## legion\n- repo：relative/path\n", "repo 絕對路徑"),
    ("# 沒有專案節\n### 說明\n", "找不到專案節"),
    ("## Legion\n- repo：D:\\x\n", "不是「## <小寫英數代號>」"),
    ("## legion\n- repo：D:\\x\n\n| 編號 | 內容 |\n|---|---|\n| A1 | x |\n", "待辦表欄位"),
    ("## legion\n- repo：D:\\x\n\n" + HEAD + "| A1 | x | ⏳ | — | AI | S | H | x |\n| A1 | y | ⏳ | — | AI | S | H | x |\n",
     "重複"),
])
def test_parse_portfolio_errors(text: str, msg: str) -> None:
    with pytest.raises(pm.PMError, match=msg):
        pm.parse_portfolio(text)


def test_snapshot_signals_and_stale_source(repos: tuple[Path, Path]) -> None:
    a, b = repos
    pf = pm.parse_portfolio(portfolio_text(a, b, air_updated=""))
    snap = asyncio.run(pm.snapshot(None, pf, today=date(2026, 12, 13)))
    leg, air = snap["projects"]
    s = leg["signals"]
    assert s["branch"] == "feat" and s["default_branch"] == "main" and s["ahead_default"] == 1
    assert s["dirty"] is False and s["spec_unchecked"] == 2 and s["latest_verify"] == "2026-12-12"
    assert s["head"] == _git(a, "rev-parse", "HEAD").strip() and s["progress_last_commit"]
    assert air["signals"]["default_branch"] == "master" and air["signals"]["ahead_default"] == 0
    a1 = next(i for i in leg["items"] if i["id"] == "legion/A1")
    assert a1["stale_days"] == 3 and a1["stale_source"] == "portfolio"
    a2 = next(i for i in air["items"] if i["id"] == "air/A2")
    assert a2["stale_source"] == "repo" and a2["stale_days"] is not None  # 專案沒寫最後更新
    (a / "untracked.txt").write_bytes(b"u\n")
    snap2 = asyncio.run(pm.snapshot(None, pf, today=date(2026, 12, 13)))
    assert snap2["projects"][0]["signals"]["dirty"] is True


def test_snapshot_does_not_touch_git_index(repos: tuple[Path, Path]) -> None:
    a, b = repos
    (a / "README.md").write_bytes(b"changed\n")  # 未暫存的修改：一般 git status 會去刷新 index
    idx = a / ".git" / "index"
    before = (hashlib.sha256(idx.read_bytes()).hexdigest(), idx.stat().st_mtime_ns,
              _git(a, "--no-optional-locks", "status", "--porcelain"))
    time.sleep(1.1)
    pf = pm.parse_portfolio(portfolio_text(a, b))
    asyncio.run(pm.snapshot(None, pf))
    after = (hashlib.sha256(idx.read_bytes()).hexdigest(), idx.stat().st_mtime_ns,
             _git(a, "--no-optional-locks", "status", "--porcelain"))
    assert before == after


def test_cli_snapshot_missing_repo_exits_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, env: Env,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    f = tmp_path / "portfolio.md"
    f.write_bytes("## legion\n- 名稱：x\n".encode("utf-8"))
    monkeypatch.setenv("LEGION_PORTFOLIO", str(f))
    assert main(["--schema", env.schema, "pm", "snapshot"]) == 2
    monkeypatch.setenv("LEGION_PORTFOLIO", str(tmp_path / "nope.md"))
    assert main(["--schema", env.schema, "pm", "snapshot"]) == 2
    assert "portfolio" in capsys.readouterr().err


# ───────── 排序 ─────────

def _item(i: str, **kw: Any) -> dict[str, Any]:
    base = {"id": i, "title": i, "status": "⏳", "deadline": None, "waiting": "AI", "effort": "M", "value": "M",
            "done": False, "stale_days": 0, "stale_source": "portfolio"}
    return base | kw


def _snap(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {"today": "2026-12-13", "projects": [{"code": "p", "items": items}]}


RANK_CASES = [
    ("有期限勝過無期限", [_item("p/1"), _item("p/2", deadline="2027-03-01")], ["p/2", "p/1"], []),
    ("期限近者先", [_item("p/1", deadline="2026-12-30"), _item("p/2", deadline="2026-12-15")], ["p/2", "p/1"], []),
    ("等 David 進 asks", [_item("p/1", waiting="David"), _item("p/2")], ["p/2"], ["p/1"]),
    ("S/H 勝過 L/L", [_item("p/1", effort="L", value="L"), _item("p/2", effort="S", value="H")], ["p/2", "p/1"], []),
    ("期限仍優先於投入效益", [_item("p/1", effort="S", value="H"), _item("p/2", deadline="2027-01-01", effort="L",
                                                                        value="L")], ["p/2", "p/1"], []),
    ("同分比停滯天數", [_item("p/1", stale_days=2), _item("p/2", stale_days=9)], ["p/2", "p/1"], []),
    ("同分同停滯比編號（自然排序）", [_item("p/A10"), _item("p/A2")], ["p/A2", "p/A10"], []),
    ("已完成不排", [_item("p/1", done=True), _item("p/2")], ["p/2"], []),
    ("asks 內也依期限排", [_item("p/1", waiting="David"), _item("p/2", waiting="david", deadline="2026-12-20")],
     [], ["p/2", "p/1"]),
    ("停滯未知排在已知之後", [_item("p/1", stale_days=None), _item("p/2", stale_days=0)], ["p/2", "p/1"], []),
    ("進行中不排進下一步", [_item("p/1", phase="in_progress", effort="S", value="H"), _item("p/2")], ["p/2"], []),
    ("被擋不排進下一步", [_item("p/1", phase="blocked"), _item("p/2")], ["p/2"], []),
]


@pytest.mark.parametrize("case", RANK_CASES, ids=[c[0] for c in RANK_CASES])
def test_rank_rules(case: tuple[str, list[dict[str, Any]], list[str], list[str]]) -> None:
    _, items, ai, asks = case
    r = pm.rank(_snap(items))
    assert [x["id"] for x in r["ai_next"]] == ai
    assert [x["id"] for x in r["asks"]] == asks
    assert all(x["reason"].strip() for x in r["ai_next"] + r["asks"])
    assert [x["order"] for x in r["ai_next"]] == list(range(1, len(ai) + 1))


def test_external_blocked_and_in_progress_lists() -> None:
    r = pm.rank(_snap([_item("p/1", waiting="外部"), _item("p/2", phase="blocked"), _item("p/3", phase="in_progress")]))
    assert [x["id"] for x in r["blocked"]] == ["p/1", "p/2"] and [x["id"] for x in r["in_progress"]] == ["p/3"]
    assert not r["ai_next"] and not r["asks"]


# ───────── 資源 ─────────

class FakeProbe(pm.Probe):
    def __init__(self, gpu: dict[str, float] | None, ram: dict[str, float] | None, cpu: float | None,
                 disks: dict[str, float]) -> None:
        self._g, self._r, self._c, self._d = gpu, ram, cpu, disks

    def gpu(self) -> dict[str, float] | None:
        return self._g

    def ram(self) -> dict[str, float] | None:
        return self._r

    def cpu(self) -> float | None:
        return self._c

    def disks(self) -> dict[str, float]:
        return self._d


def test_resources_without_gpu_is_not_an_error() -> None:
    r = pm.resources(FakeProbe(None, {"total_gb": 32, "avail_gb": 8}, 10.0, {"C": 100.0}))
    assert r["gpu"] is None and r["heavy_ok"] is True and r["gpu_ok"] is False
    assert any("GPU" in x for x in r["gpu_reasons"])


def test_resources_low_ram_blocks_heavy_work() -> None:
    r = pm.resources(FakeProbe({"used_mib": 1000, "total_mib": 8188, "util_pct": 0, "free_gb": 7.0},
                               {"total_gb": 32, "avail_gb": 2.5}, 10.0, {"C": 15.0}))
    assert r["heavy_ok"] is False and r["gpu_ok"] is False
    assert any("RAM" in x for x in r["heavy_reasons"]) and any("C 槽" in x for x in r["heavy_reasons"])


def test_real_nvidia_smi_missing_returns_none() -> None:
    probe = pm.Probe()
    probe.nvidia_smi = "nvidia-smi-does-not-exist-zz"
    assert probe.gpu() is None


# ───────── 共用鎖 ─────────

_RACE = """
import sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from legion import pm
t0 = float(sys.argv[3])
while time.time() < t0:
    pass
print("OK" if pm.lock_acquire(Path(sys.argv[2]), "w" + sys.argv[4]) else "NO")
"""


def test_lock_only_one_of_20_processes_wins(tmp_path: Path) -> None:
    lock = tmp_path / "heavy.lock"
    t0 = time.time() + 4
    procs = [subprocess.Popen([sys.executable, "-c", _RACE, SRC, str(lock), str(t0), str(i)],
                              stdout=subprocess.PIPE, text=True) for i in range(20)]
    outs = [p.communicate(timeout=60)[0].strip() for p in procs]
    assert outs.count("OK") == 1 and outs.count("NO") == 19
    assert json.loads(lock.read_text(encoding="utf-8"))["owner"].startswith("w")


def test_lock_rules(tmp_path: Path) -> None:
    lock = tmp_path / "heavy.lock"
    lock.write_text("某代理手寫的鎖\n", encoding="utf-8")
    st = pm.lock_status(lock)
    assert st["held"] is True and st["content"] == "某代理手寫的鎖\n" and st["stale"] is False
    assert pm.lock_acquire(lock, "me") is False
    assert pm.lock_release(lock, "me")[0] is False and lock.exists()
    ok, prev = pm.lock_steal(lock, "me")
    assert ok is False and lock.exists()  # 沒過期不搶
    old = time.time() - 120 * 60
    os.utime(lock, (old, old))
    ok, prev = pm.lock_steal(lock, "me")
    assert ok is True and prev == "某代理手寫的鎖\n"
    assert pm.lock_release(lock, "other")[0] is False and lock.exists()
    assert pm.lock_release(lock, "me")[0] is True and not lock.exists()


def test_cli_lock_requires_env_and_logs(env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("LEGION_HEAVY_LOCK", raising=False)
    assert main(["--schema", env.schema, "pm", "lock", "status"]) == 2
    lock = tmp_path / "l" / "heavy.lock"
    monkeypatch.setenv("LEGION_HEAVY_LOCK", str(lock))
    base = ["--schema", env.schema, "pm", "lock"]
    assert main([*base, "acquire", "--owner", "a", "--round", "r1"]) == 0
    assert main([*base, "acquire", "--owner", "b"]) == 1
    assert main([*base, "release", "--owner", "b"]) == 1 and lock.exists()
    assert main([*base, "release", "--owner", "a"]) == 0 and not lock.exists()
    lock.write_text(json.dumps({"owner": "x", "acquired_at": "2026-01-01T00:00:00+08:00", "ttl_min": 90}),
                    encoding="utf-8")
    assert main([*base, "acquire", "--owner", "c", "--steal-stale"]) == 0
    assert main([*base, "release", "--owner", "c"]) == 0
    capsys.readouterr()

    async def go() -> list[tuple[str, str | None]]:
        st = await env.store()
        try:
            return [(e["kind"], e["round_id"]) for e in await pm.fetch_events(st)]
        finally:
            await st.close()

    assert asyncio.run(go()) == [("lock_acquire", "r1"), ("lock_release", None), ("lock_steal", None),
                                 ("lock_release", None)]


def test_cli_lock_db_down_leaves_no_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    lock = tmp_path / "heavy.lock"
    monkeypatch.setenv("LEGION_HEAVY_LOCK", str(lock))
    monkeypatch.setenv("LEGION_DB_PORT", "1")  # 連不上
    assert main(["pm", "lock", "acquire", "--owner", "a"]) == 1
    assert not lock.exists()
    lock.write_text(json.dumps({"owner": "a"}), encoding="utf-8")
    assert main(["pm", "lock", "release", "--owner", "a"]) == 0
    assert not lock.exists()
    assert "入帳失敗" in capsys.readouterr().err


def test_cli_lock_invalid_round_leaves_no_lock(env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """取鎖後入帳前的欄位檢查失敗（審查必修 1）：exit 2 且鎖檔不留下。"""
    lock = tmp_path / "heavy.lock"
    monkeypatch.setenv("LEGION_HEAVY_LOCK", str(lock))
    assert main(["--schema", env.schema, "pm", "lock", "acquire", "--owner", "a", "--round", "bad:round"]) == 2
    assert not lock.exists()


@pytest.mark.parametrize("data", [
    json.dumps({"owner": "x", "ttl_min": None}).encode("utf-8"),
    json.dumps({"owner": "x", "ttl_min": "60"}).encode("utf-8"),
    b"\xef\xbb\xbf" + json.dumps({"owner": "x", "ttl_min": 5}).encode("utf-8"),  # PowerShell 5.1 帶 BOM
    b"\xff\xfe" + json.dumps({"owner": "x", "ttl_min": 5}).encode("utf-16-le"),     # Out-File 預設 UTF-16
    b"[1, 2]",
])
def test_lock_status_tolerates_foreign_lock_files(tmp_path: Path, data: bytes) -> None:
    lock = tmp_path / "heavy.lock"
    lock.write_bytes(data)
    st = pm.lock_status(lock)
    assert st["held"] is True and isinstance(st["ttl_min"], (int, float)) and isinstance(st["stale"], bool)
    if isinstance(st["content"], dict):
        assert st["content"]["owner"] == "x"


# ───────── 防寫錯 repo ─────────

def test_guard_branch_switch_to_expected_is_expected(repos: tuple[Path, Path]) -> None:
    """開輪時在 main、派工後切到派工分支：算預期（只能在派工分支上變）；切到別的分支：非預期。"""
    a, b = repos
    pf = pm.parse_portfolio(portfolio_text(a, b))
    _git(a, "switch", "-q", "main")
    before = pm.guard_state(pf)
    _git(a, "switch", "-q", "-c", "claude/x")
    _git(b, "switch", "-q", "-c", "other")
    (b / "o.txt").write_bytes(b"o\n")
    r = pm.guard_compare(before, pm.guard_state(pf), {"legion": "claude/x", "air": "claude/y"})
    assert r["expected"] == ["legion"] and r["unexpected"] == ["air"]

def test_guard_flags_only_unexpected(repos: tuple[Path, Path]) -> None:
    a, b = repos
    pf = pm.parse_portfolio(portfolio_text(a, b))
    before = pm.guard_state(pf)
    (a / "work.txt").write_bytes(b"w\n")
    _git(a, "add", "-A")
    _git(a, "commit", "-q", "-m", "預期的 commit")
    (b / "stray.txt").write_bytes(b"s\n")  # 非預期：別的 repo 多了未追蹤檔
    r = pm.guard_compare(before, pm.guard_state(pf), {"legion": "feat"})
    assert r["expected"] == ["legion"] and r["unexpected"] == ["air"]
    r2 = pm.guard_compare(before, pm.guard_state(pf), {})
    assert r2["unexpected"] == ["air", "legion"]


def test_cli_guard_record_and_check(env: Env, repos: tuple[Path, Path], tmp_path: Path,
                                    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    a, b = repos
    f = tmp_path / "portfolio.md"
    f.write_bytes(portfolio_text(a, b).encode("utf-8"))
    monkeypatch.setenv("LEGION_PORTFOLIO", str(f))
    base = ["--schema", env.schema, "pm", "guard", "--round", "g1"]
    assert main([*base, "--check"]) == 2  # 沒 record
    assert main([*base, "--record"]) == 0
    assert main([*base, "--check"]) == 0
    (b / "stray.txt").write_bytes(b"s\n")
    assert main([*base, "--check", "--expect", "legion:feat"]) == 1
    capsys.readouterr()


def test_cli_auto_log_with_round(env: Env, repos: tuple[Path, Path], tmp_path: Path,
                                 monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    a, b = repos
    f = tmp_path / "portfolio.md"
    f.write_bytes(portfolio_text(a, b).encode("utf-8"))
    monkeypatch.setenv("LEGION_PORTFOLIO", str(f))
    outs = {}
    for cmd in ("snapshot", "rank", "resources"):
        out = tmp_path / f"{cmd}.json"
        assert main(["--schema", env.schema, "pm", cmd, "--round", "r9", "--out", str(out)]) == 0
        outs[cmd] = json.loads(out.read_text(encoding="utf-8"))
    capsys.readouterr()

    async def go() -> dict[str, Any]:
        st = await env.store()
        try:
            return {e["kind"]: e["detail"] for e in await pm.fetch_events(st, round_id="r9")}
        finally:
            await st.close()

    ev = asyncio.run(go())
    for cmd in ("snapshot", "rank", "resources"):
        assert ev[cmd] == outs[cmd]
    assert [x["id"] for x in outs["rank"]["asks"]] == ["air/A2"]
    assert "pm" in outs["snapshot"] and "legion" in outs["snapshot"]
