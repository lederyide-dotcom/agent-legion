"""設計用試跑腳本（scripts/design_facts_ext_dryrun.py）的目標防護：只解析 DSN、不連線。"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "design_facts_ext_dryrun.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("design_facts_ext_dryrun", _PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


dr = _load()
OK = "postgresql://legion:x@127.0.0.1:55499/legion"


def test_temp_container_is_allowed() -> None:
    assert dr.check_target(OK, env={}) == ("127.0.0.1", 55499)
    assert dr.check_target("host=localhost port=55499 dbname=legion", env={}) == ("localhost", 55499)
    assert dr.check_target("postgresql://legion@127.0.0.1/legion", env={"PGPORT": "55499"})[1] == 55499


@pytest.mark.parametrize("dsn,env", [
    ("postgresql://legion:x@127.0.0.1:55432/legion", {}),
    ("postgresql://legion:x@127.0.0.1:55432", {}),                    # 沒有 /dbname
    ("postgresql://legion:x@127.0.0.1:55432?dbname=legion", {}),
    ("postgresql://legion:x@127.0.0.1/legion?port=55432", {}),
    ("postgresql:///legion?host=127.0.0.1&port=55432", {}),
    ("postgresql://legion:x@127.0.0.1:055432/legion", {}),            # 前導 0
    ("postgresql://legion:x@127.0.0.1/legion", {"PGPORT": "55432"}),  # 環境變數
    ("postgresql://legion:x@127.0.0.1/legion", {}),                    # 預設 5432
    ("postgresql://legion:x@10.0.0.5:55499/legion", {}),              # 非本機
    ("postgresql://legion:x@127.0.0.1:55499,127.0.0.1:55432/legion", {}),  # 多主機
    ("postgresql:///legion?port=55499", {}),                           # 沒 host＝Unix socket
    ("service=legion", {}),
    (OK, {"PGSERVICE": "legion"}),
    ("postgresql://legion:x@127.0.0.1:55499/legion?hostaddr=10.0.0.5", {}),
    ("not a dsn ===", {}),
    ("host=127.0.0.1 port='' dbname=legion", {"PGPORT": "55499"}),  # 空 port：libpq 會用 5432，不讀 PGPORT
    ("host='' port=55499 dbname=legion", {"PGHOST": "127.0.0.1"}),
])
def test_other_targets_are_rejected(dsn: str, env: dict[str, str]) -> None:
    with pytest.raises(dr.UnsafeTarget):
        dr.check_target(dsn, env=env)
