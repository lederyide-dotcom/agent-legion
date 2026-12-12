"""inbox「決策預期對照」節（D-5 A、D-6 A，2026-12-12）：不干擾計畫圖與事實帳，事後補記的內容可由 git 歷史重現。"""
from __future__ import annotations

import re
from datetime import timedelta

from legion.facts import RowBody, Version, build_facts, load_versions_sync, revise_stats
from legion.inbox import load_inbox, parse_inbox
from legion.plan_motion import plan_data

TITLE = "決策預期對照"
_BACKFILL = re.compile(r"^事後補記（來源 ([0-9a-f]{7}) 當時「建議」欄）：(.*)$")


def _section() -> tuple[list[str], list[dict[str, str]], list[str]]:
    data = load_inbox()
    sec = next(s for s in data.sections if s.title == TITLE)
    decided = next(s for s in data.sections if "已決定" in s.title)
    return sec.headers, sec.rows, [r[decided.headers[0]] for r in decided.rows]


def test_section_shape_and_keys() -> None:
    headers, rows, decided = _section()
    assert headers == ["#", "決策", "當時預期", "記下日期"]
    assert [r["#"] for r in rows] == [f"E-{r['決策']}" for r in rows]
    assert {r["決策"] for r in rows} <= set(decided)  # 只對照已決定的 D
    assert len({r["#"] for r in rows}) == len(rows)


def test_plan_ignores_expectation_section() -> None:
    plan = plan_data(load_inbox())
    assert not [i for i in plan.items if i.id.startswith("E-")]


def test_backfill_matches_git_history() -> None:
    """事後補記的原文＝git 歷史中該 D 在「待掌舵」表最後一次的「建議」欄，且來源 commit 相同、早於結果首次出現；
    「當時未記」的 D 在結果出現前確實沒有建議欄可取。"""
    facts, failures = build_facts(load_versions_sync())
    assert not failures
    heads: dict[int, tuple[str, ...]] = {}
    sug: dict[str, tuple[str, str, object]] = {}
    first: dict[str, object] = {}
    for f in facts:
        if f.kind == "section" and f.body is not None:
            heads[int(f.key[1:])] = f.body.headers  # type: ignore[union-attr]
        if not isinstance(f.body, RowBody) or not re.fullmatch(r"D\d+", f.key):
            continue
        h = heads.get(f.body.table, ())
        if "建議" in h and f.key not in first:
            sug[f.key] = (f.body.cells[h.index("建議")], f.source_ref[:7], f.recorded_at)
        if "執行結果" in h and f.body.cells[h.index("執行結果")].strip() and f.key not in first:
            first[f.key] = f.recorded_at
    _, rows, _ = _section()
    kinds = {"backfill": 0, "none": 0, "live": 0}
    for r in rows:
        d, cell = r["決策"], r["當時預期"]
        m = _BACKFILL.match(cell)
        if m:
            kinds["backfill"] += 1
            assert d in sug and (m.group(2), m.group(1)) == sug[d][:2], d
            assert sug[d][2] <= first[d], d  # type: ignore[operator]
        elif cell == "當時未記":
            kinds["none"] += 1
            assert d not in sug, d
        else:
            kinds["live"] += 1  # 決定當下寫的預期（D22 起）
    assert kinds["backfill"] == 12 and kinds["none"] == 8


def test_appending_section_adds_no_restructure() -> None:
    """在既有版本後面追加這一節：只多 section＋assert，不會讓既有列被判成換表或改寫。"""
    versions = load_versions_sync()
    base = [v for v in versions if TITLE not in v.text] or versions
    last = base[-1]
    block = (f"\n## {TITLE}\n\n| # | 決策 | 當時預期 | 記下日期 |\n|---|---|---|---|\n"
             "| E-D2 | D2 | 當時未記 | 2026-12-12 |\n")
    nv = Version(commit="SIM", at=last.at + timedelta(seconds=1), text=last.text.rstrip("\n") + "\n" + block)
    parse_inbox(nv.text)  # 能解析
    f1, _ = build_facts(base)
    f2, fail = build_facts([*base, nv])
    new = f2[len(f1):]
    assert not fail
    assert sorted(f.kind for f in new) == ["assert", "section"]
    assert revise_stats(f2).get("restructure", 0) == revise_stats(f1).get("restructure", 0)
