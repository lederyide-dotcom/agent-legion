"""測試 schema 命名與殘留清理：只清名稱帶時間、超過一天的測試 schema。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from conftest import STALE_AFTER, TEST_SCHEMA_RE, Env, new_test_schema, stale_test_schemas

from legion.db import _SCHEMA_RE

NOW = datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)


def test_new_schema_name_is_valid_and_carries_time() -> None:
    name = new_test_schema(NOW)
    assert name.startswith("test_202612221530_")
    assert TEST_SCHEMA_RE.match(name)
    assert _SCHEMA_RE.match(name)
    assert new_test_schema(NOW) != name


def test_only_old_schemas_in_new_format_are_stale() -> None:
    old = new_test_schema(NOW - STALE_AFTER - timedelta(minutes=1))
    edge = new_test_schema(NOW - STALE_AFTER)
    fresh = new_test_schema(NOW - timedelta(hours=1))
    names = [old, edge, fresh, "test_d936ce757e", "legion", "bench", "demo", "public", "test_notes", "test_2026_x",
             "test_202613991299_abcdef", old + "\n", old + "_Drop"]
    assert stale_test_schemas(names, NOW) == [old]


def test_derived_drop_schema_is_cleaned_too() -> None:
    old = new_test_schema(NOW - timedelta(days=2))
    assert stale_test_schemas([old + "_drop", new_test_schema(NOW) + "_drop"], NOW) == [old + "_drop"]


def test_env_fixture_uses_new_format(env: Env) -> None:
    assert TEST_SCHEMA_RE.match(env.schema)
