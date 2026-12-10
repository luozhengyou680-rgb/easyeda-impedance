"""设计规则写入通道（C2）。

现状与风险
----------
- 叠层写回 `overwriteCurrentPhysicalStackingConfiguration` 标注「ADD since EDA v4.2」，
  本机 V4.1.126 **调不到**，因此叠层只能规划、不能自动落库。
- 设计规则写回 `overwriteNetRules` 在 v4.1 可用，但返回格式是
  `Record<string, any>`，官方标注 beta，字段含义未文档化。

因此本模块的三条守则：
1. **先快照**：任何写入前，把当前规则完整存成 JSON，出错可人工还原。
2. **默认幂等演练**：`verify_write_channel()` 把读到的规则原样写回再读回比对，
   证明通道可用，同时**不改变任何实际数值**。
3. **真改动必须显式声明**：将来做真正的规则变更，必须传入 expected_diff 并复验。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .eda import EdaBridge


@dataclass
class WriteCheck:
    snapshot_path: str
    rule_count: int
    write_ok: bool
    roundtrip_identical: bool
    diffs: list[str]

    def as_dict(self) -> dict:
        return {
            "snapshot_path": self.snapshot_path,
            "rule_count": self.rule_count,
            "write_ok": self.write_ok,
            "roundtrip_identical": self.roundtrip_identical,
            "diffs": self.diffs,
        }


def snapshot_net_rules(bridge: EdaBridge, out_dir: Path | str = "out") -> tuple[Path, list[dict]]:
    """把当前网络规则完整存盘，返回 (文件路径, 规则列表)。"""
    rules = bridge.execute("return await eda.pcb_Drc.getNetRules();") or []
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    proj = (bridge.current_project() or {}).get("friendlyName", "unknown")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = out / f"netrules_{stamp}.json"
    path.write_text(
        json.dumps({"project": proj, "rules": rules}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path, rules


def verify_write_channel(bridge: EdaBridge, out_dir: Path | str = "out") -> WriteCheck:
    """幂等演练：读规则 → 原样写回 → 再读 → 比对。

    只验证通道，不改数值。任何一处执行不下去都会被明确报出来，
    不静默吞掉——因为"写成功了"和"什么都没写"必须能区分。
    """
    path, before = snapshot_net_rules(bridge, out_dir)
    if not before:
        return WriteCheck(
            snapshot_path=str(path),
            rule_count=0,
            write_ok=False,
            roundtrip_identical=False,
            diffs=["当前工程没有网络规则，无法验证写通道（工程里可能没有 PCB 网络）。"],
        )

    payload = json.dumps(before, ensure_ascii=False)
    code = (
        "const rules = " + payload + ";"
        " const ok = await eda.pcb_Drc.overwriteNetRules(rules);"
        " return { ok };"
    )
    try:
        res = bridge.execute(code) or {}
        write_ok = bool(res.get("ok"))
    except Exception as exc:  # noqa: BLE001 - 需要把任何失败原样报给用户
        return WriteCheck(
            snapshot_path=str(path),
            rule_count=len(before),
            write_ok=False,
            roundtrip_identical=False,
            diffs=[f"写入调用抛错: {exc}"],
        )

    after = bridge.execute("return await eda.pcb_Drc.getNetRules();") or []

    diffs: list[str] = []
    if len(after) != len(before):
        diffs.append(f"规则条数变化: {len(before)} -> {len(after)}")
    else:
        for i, (a, b) in enumerate(zip(before, after)):
            if a != b:
                keys = set(a) | set(b)
                changed = [k for k in keys if a.get(k) != b.get(k)]
                diffs.append(f"第 {i} 条 ({a.get('name')}) 字段变化: {sorted(changed)}")

    return WriteCheck(
        snapshot_path=str(path),
        rule_count=len(before),
        write_ok=write_ok,
        roundtrip_identical=(write_ok and not diffs),
        diffs=diffs,
    )
