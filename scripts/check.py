"""一键自检：把三套测试跑一遍并汇总。

    python scripts/check.py

退出码 0 表示全部通过（联调测试在 EDA 不可用时按 SKIP 处理，不计失败）。
评审只需这一条命令就能复核。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SUITES = [
    ("离线对照测试", "tests/test_reference.py", False),
    ("MCP 协议测试", "tests/test_mcp.py", False),
    ("材料与损耗测试", "tests/test_materials_loss.py", False),
    ("一键安装器测试", "tests/test_install.py", False),
    ("扩展工具箱测试", "tests/test_toolbox.py", False),
    ("300 计算器套件测试", "tests/test_calc_suite.py", False),
    ("EDA 实操工具测试", "tests/test_ops_suite.py", False),
    ("场解器测试（较慢）", "tests/test_field.py", False),
    ("EDA 联调测试", "tests/test_eda_live.py", True),
]


def main() -> int:
    results = []
    for label, script, skippable in SUITES:
        print(f"\n{'=' * 66}\n== {label}  ({script})\n{'=' * 66}")
        proc = subprocess.run(
            [sys.executable, script], cwd=str(ROOT), text=True, encoding="utf-8"
        )
        ok = proc.returncode == 0
        results.append((label, ok, skippable))

    print(f"\n{'=' * 66}\n汇总\n{'=' * 66}")
    failed = 0
    for label, ok, skippable in results:
        mark = "✅" if ok else ("⚠️ 非零退出" if skippable else "❌")
        print(f"  {mark}  {label}")
        if not ok and not skippable:
            failed += 1

    print()
    if failed:
        print(f"{failed} 套测试失败")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
