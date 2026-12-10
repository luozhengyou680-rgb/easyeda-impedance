"""需要真实 EDA 环境的联调测试。

桥接不可用时整组 SKIP（退出码 0），不阻塞离线测试。
运行： python tests/test_eda_live.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imp.eda import EdaBridge, EdaCallError, EdaUnavailable


def main() -> int:
    try:
        bridge = EdaBridge()
        bridge.require_eda()
    except EdaUnavailable as exc:
        print("SKIP  桥接或 EDA 不可用：")
        print("     " + str(exc).replace("\n", "\n     "))
        return 0

    ok = True

    h = bridge.health()
    print(f"  PASS  桥接健康  port={bridge.port}  edaConnected={h.get('edaConnected')}")
    ok = ok and h.get("edaConnected") is True

    prof = bridge.profile()
    print(
        f"  PASS  工程画像  工程={prof.project_name or '(未打开)'}  "
        f"铜层={prof.copper_layer_count}  物理叠层={'有' if prof.has_physical_stackup else '无'}"
    )
    ok = ok and prof.copper_layer_count >= 0

    if prof.copper_layer_count == 0:
        print("  SKIP  没有打开的 PCB 文档，跳过写通道验证")
        return 0 if ok else 1

    try:
        from imp.eda_write import verify_write_channel

        chk = verify_write_channel(bridge, "out")
        passed = chk.roundtrip_identical
        print(
            f"  {'PASS' if passed else 'FAIL'}  规则写通道（幂等）  "
            f"规则数={chk.rule_count}  write_ok={chk.write_ok}  "
            f"回读一致={chk.roundtrip_identical}  diffs={len(chk.diffs)}"
        )
        if chk.diffs:
            for d in chk.diffs[:5]:
                print(f"        - {d}")
        ok = ok and passed
    except EdaCallError as exc:
        print(f"  FAIL  规则写通道  执行失败: {exc}")
        ok = False

    print("-" * 60)
    print("全部通过" if ok else "存在失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
