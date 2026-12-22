"""`legion pm reconcile`：總表未完成項的 git 完成跡象（唯讀，不需 DB）。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_pm_state import _git, make_repo

from legion import pm
from legion.cli import main


def _commit(repo: Path, name: str, msg: str) -> str:
    (repo / name).write_bytes(b"x\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", msg)
    return _git(repo, "rev-parse", "--short", "HEAD").strip()


def _portfolio(repo: Path) -> str:
    return f"""# 專案總表

## p
- 名稱：P
- repo：{repo}
- 預設分支：main
- 公開：否
- 不可碰：無
- 最後更新：2026-12-20

| 編號 | 內容 | 狀態 | 期限 | 等誰 | 投入 | 效益 | 依據 |
|---|---|---|---|---|---|---|---|
| X1 | 有 commit 以編號開頭 | 🔄 | — | AI | S | M | x |
| X2 | 只在訊息中間被提到 | ⏳ | — | AI | S | M | x |
| X3 | 依據提到已合併分支 | 🔄 | — | AI | S | M | 在 claude/done-x 實作 |
| X4 | 依據提到未合併分支 | 🔄 | — | AI | S | M | 在 claude/wip-y 實作 |
| X5 | 已完成的不檢查 | ✅ | — | AI | — | — | 在 claude/done-x |
| X6 | 依據提到不存在的分支 | ⏳ | — | AI | S | M | claude/gone-z |
| X10 | 編號前綴相同但不同項 | ⏳ | — | AI | S | M | x |
| X7 | 編號只出現在 commit 本文行 | ⏳ | — | AI | S | M | x |
| X8 | 編號後接全形逗號 | ⏳ | — | AI | S | M | x |
| X9 | 依據提到剛開還沒 commit 的分支 | 🔄 | — | AI | S | M | 在 claude/fresh-q 實作中 |
"""


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    r = make_repo(tmp_path / "p", "main")
    x1 = _commit(r, "a.txt", "X1：做完了")
    _commit(r, "b.txt", "依審查修正 X2 的一部分")
    _commit(r, "e.txt", "X5：已完成項的 commit")
    _commit(r, "f.txt", "無關標題\n\nX7：本文行")
    _commit(r, "g.txt", "X8，全形逗號不算編號開頭")
    _git(r, "branch", "claude/fresh-q")
    _git(r, "switch", "-q", "-c", "claude/done-x")
    _commit(r, "c.txt", "分支工作")
    _git(r, "switch", "-q", "main")
    _git(r, "merge", "-q", "--no-ff", "claude/done-x", "-m", "merge")
    _git(r, "switch", "-q", "-c", "claude/wip-y")
    _commit(r, "d.txt", "X4（未合併）進行中")
    _git(r, "switch", "-q", "main")
    assert x1
    return r


def test_reconcile_finds_evidence_and_skips_noise(repo: Path) -> None:
    pf = pm.parse_portfolio(_portfolio(repo))
    out = pm.reconcile(pf)
    got = {c["item"]: c["evidence"] for c in out["candidates"]}
    assert out["checked"] == 9 and out["errors"] == []
    assert set(got) == {"p/X1", "p/X3", "p/X4"}
    assert got["p/X1"][0]["kind"] == "commit" and got["p/X1"][0]["on_default"] is True
    assert got["p/X3"] == [{"kind": "branch_merged", "ref": "claude/done-x", "into": "main"}]
    # X4：commit 以編號開頭但只在未合併分支上 → 列出但標 on_default False；未合併分支本身不算證據
    assert [e["kind"] for e in got["p/X4"]] == ["commit"] and got["p/X4"][0]["on_default"] is False


def test_reconcile_missing_repo_is_error_not_crash(tmp_path: Path) -> None:
    pf = pm.parse_portfolio(_portfolio(tmp_path / "nope"))
    out = pm.reconcile(pf)
    assert out["candidates"] == [] and len(out["errors"]) == 9


def test_cli_reconcile_writes_out(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                  capsys: pytest.CaptureFixture[str]) -> None:
    pfile = tmp_path / "portfolio.md"
    pfile.write_bytes(_portfolio(repo).encode("utf-8"))
    monkeypatch.setenv("LEGION_PORTFOLIO", str(pfile))
    out = tmp_path / "o" / "rec.json"
    assert main(["pm", "reconcile", "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert {c["item"] for c in data["candidates"]} == {"p/X1", "p/X3", "p/X4"}
    assert "p/X1" in capsys.readouterr().out
