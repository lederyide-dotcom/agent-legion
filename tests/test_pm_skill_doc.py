"""PM 技能草稿完整（spec_pm_agent.md 第 11 項）：章節、權限邊界六類、以節名引用 dev-orchestrator-tw。"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

SKILL = (Path(__file__).resolve().parents[1] / "03_docs" / "skills" / "pm-manager-tw" / "SKILL.md").read_text(
    encoding="utf-8")
SECTIONS = ["定位", "每輪流程", "派工說明範本", "核對規則", "權限邊界", "模型分工", "資源規則", "請示格式", "交接"]


@pytest.mark.parametrize("name", SECTIONS)
def test_has_section(name: str) -> None:
    assert re.search(rf"^## {name}\s*$", SKILL, re.M), f"缺少章節：{name}"


def test_section_order() -> None:
    pos = [SKILL.index(f"## {n}") for n in SECTIONS]
    assert pos == sorted(pos)


@pytest.mark.parametrize("word", ["花錢", "刪除", "對外發布", "系統管理員", "密碼與 key", "專業領域判斷"])
def test_permission_categories(word: str) -> None:
    perm = SKILL[SKILL.index("## 權限邊界"):SKILL.index("## 模型分工")]
    assert word in perm


def test_refers_dev_orchestrator_by_section_name() -> None:
    for name in ("派工單", "隔離測試環境", "必須停下來問 David"):
        assert re.search(rf"dev-orchestrator-tw[^\n]*「{name}」", SKILL), name
    assert not re.search(r"dev-orchestrator-tw[^\n]*第 ?\d+ ?節", SKILL)  # 不依節號


def test_frontmatter_name() -> None:
    assert SKILL.startswith("---\nname: pm-manager-tw\n")
    assert "DavidY-tw" in SKILL
