"""時光回放頁的瀏覽器驗證素材：產生預覽資料夾（包上 artifact 外殼的頁面、vault.json、逐版預期表格）。

用法（PowerShell）：
    .venv\\Scripts\\python.exe scripts\\verify_timeline_page.py <預覽資料夾>
然後用 http.server 開那個資料夾，在瀏覽器頁面執行 scripts/verify_timeline_page.js 的內容
（例如開發者工具 Console），它逐版比對頁面 DOM 和 git show 解析結果，印出 {versions, bad, maxDocW}。
bad 應為 0；手機寬度（375px）下 maxDocW 應等於視窗寬度（沒有橫向捲動）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from legion.config import PROJECT_ROOT
from legion.facts import _tables, load_versions_sync
from legion.mobile import copy_phone_images, export_vault, redact

SKELETON = ('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width,initial-scale=1,viewport-fit=cover"><style>body{margin:0}</style></head><body>')


def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    page = (PROJECT_ROOT / "03_docs" / "vault_page.html").read_bytes().decode("utf-8")
    (out / "index.html").write_bytes((SKELETON + page + "</body></html>").encode("utf-8"))
    data = export_vault(PROJECT_ROOT / "vault", PROJECT_ROOT)
    (out / "vault.json").write_bytes((data.model_dump_json() + "\n").encode("utf-8"))
    copy_phone_images(PROJECT_ROOT / "vault", out / "img")
    expected = []
    for v in load_versions_sync():
        try:
            tables = _tables(v.text)
        except ValueError:
            expected.append(None)  # 解析失敗的版本：頁面應顯示「無法還原」
            continue
        expected.append([{"title": redact(t.title)[0], "h": [redact(h)[0] for h in t.headers],
                          "rows": [[redact(r[h])[0] for h in t.headers] for r in t.rows]} for t in tables])
    (out / "expected.json").write_bytes(json.dumps(expected, ensure_ascii=False).encode("utf-8"))
    n = len(data.timeline.versions) if data.timeline else 0
    print(f"已產生 {out}：{n} 個版本、vault.json sha {data.sha256}")
    return 0 if n == len(expected) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1])))
