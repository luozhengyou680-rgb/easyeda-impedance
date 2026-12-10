"""多模型兼容性验证脚本。

目的
----
赛事把"实测通过的模型厂商数"作为加分项。要加这一分，必须能拿同一组样例、
同一版本、在不同厂商上跑出可对照的结果。

本脚本做的是**最小可判定**的验证：给模型一条自然语言需求，要求它输出一个
JSON 决策（目标阻抗、层数、结构、是否预期冲突），再用固定规则判定对错。
不评判措辞，只评判"它是否读懂了需求并选对了工具参数"。

用法
----
    # 1) 把要验证的厂商写进环境变量 MODELS（JSON 数组）
    export MODELS='[
      {"vendor":"DeepSeek","model":"deepseek-chat","base_url":"https://api.deepseek.com","api_key":"..."},
      {"vendor":"Moonshot","model":"moonshot-v1-8k","base_url":"https://api.moonshot.cn/v1","api_key":"..."}
    ]'

    # 2) 跑
    python scripts/validate_models.py

    # 3) 结果追加写入 docs/多模型验证.md 的表格

未设置 MODELS 时脚本打印说明并正常退出（不算失败），
所以它既能被 CI 调用，也不会因为缺 key 阻断其他测试。
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SYSTEM_PROMPT = """你是一个 PCB 阻抗规划助手。用户会用一句中文提出需求。
你必须只输出一个 JSON 对象，不要任何解释、不要 markdown 代码块。
字段：
  target_z0: 目标单端阻抗（数字，欧姆）。若用户给的是差分阻抗，按弱耦合极限折半并四舍五入到 0.1。
  layer_count: 板层数（整数）；用户没说就填 null。
  structure: "microstrip" / "stripline" / "any"。
  expects_conflict: 布尔，用户目标是否可能超出常规工艺可达范围。
"""

CASES = [
    {
        "id": "T1",
        "prompt": "我要做一块四层板，走 50 欧单端微带线，板厂最小线宽 0.1mm。给我线宽方案。",
        "expect": {"target_z0": 50.0, "layer_count": 4, "structure": "microstrip"},
    },
    {
        "id": "T2",
        "prompt": "六层板，一条 100 欧差分对，用内层带状线，层数别改。",
        "expect": {"target_z0": 50.0, "layer_count": 6, "structure": "stripline"},
    },
    {
        "id": "T3",
        "prompt": "四层板 0.2mm 介质，我要 120 欧单端微带，线宽限制在 0.1 到 3mm 之间。",
        "expect": {"target_z0": 120.0, "layer_count": 4, "structure": "microstrip", "expects_conflict": True},
    },
]


def call_model(cfg: dict, prompt: str, timeout: float = 60.0) -> str:
    body = json.dumps(
        {
            "model": cfg["model"],
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
        }
    ).encode("utf-8")
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def parse_decision(text: str) -> dict | None:
    """从模型输出里抠出 JSON。容忍 ```json 包裹和前后废话。"""
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def judge(decision: dict, expect: dict) -> tuple[bool, list[str]]:
    problems: list[str] = []
    tz = decision.get("target_z0")
    if tz is None or abs(float(tz) - expect["target_z0"]) > 0.6:
        problems.append(f"target_z0={tz} 期望 {expect['target_z0']}")
    lc = decision.get("layer_count")
    if lc != expect["layer_count"]:
        problems.append(f"layer_count={lc} 期望 {expect['layer_count']}")
    if decision.get("structure") != expect["structure"]:
        problems.append(f"structure={decision.get('structure')} 期望 {expect['structure']}")
    if expect.get("expects_conflict") and decision.get("expects_conflict") is not True:
        problems.append("未识别出目标可能不可达（expects_conflict 应为 true）")
    return (not problems, problems)


def main() -> int:
    raw = os.environ.get("MODELS", "").strip()
    if not raw:
        print("未设置 MODELS 环境变量，跳过多模型验证。")
        print("示例：")
        print('  export MODELS=\'[{"vendor":"DeepSeek","model":"deepseek-chat",'
              '"base_url":"https://api.deepseek.com","api_key":"sk-..."}]\'')
        return 0

    configs = json.loads(raw)
    rows: list[dict] = []

    for cfg in configs:
        vendor = cfg.get("vendor", cfg["model"])
        print(f"\n=== {vendor} / {cfg['model']} ===")
        passed = 0
        details: list[str] = []
        for case in CASES:
            try:
                text = call_model(cfg, case["prompt"])
                decision = parse_decision(text)
                if decision is None:
                    ok, problems = False, ["输出里没有可解析的 JSON"]
                else:
                    ok, problems = judge(decision, case["expect"])
            except urllib.error.URLError as exc:
                ok, problems = False, [f"网络/鉴权失败: {exc}"]
            except Exception as exc:  # noqa: BLE001
                ok, problems = False, [f"调用异常: {exc}"]

            passed += int(ok)
            flag = "PASS" if ok else "FAIL"
            print(f"  {flag}  {case['id']}  {'; '.join(problems) if problems else ''}")
            details.append(f"{case['id']}:{'PASS' if ok else 'FAIL'}")

        rows.append(
            {
                "vendor": vendor,
                "model": cfg["model"],
                "passed": passed,
                "total": len(CASES),
                "detail": " ".join(details),
            }
        )

    print("\n" + "=" * 70)
    print(f"{'厂商':<16}{'模型':<28}{'通过'}")
    for r in rows:
        mark = "✅" if r["passed"] == r["total"] else "⚠️"
        print(f"{r['vendor']:<16}{r['model']:<28}{r['passed']}/{r['total']} {mark}")

    out = ROOT / "out" / f"model_validation_{date.today().isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n明细已写入 {out}")
    full = sum(1 for r in rows if r["passed"] == r["total"])
    print(f"完整通过（3/3）的厂商数: {full}/{len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
