---
name: easyeda-impedance
description: >-
  PCB 叠层与受控阻抗规划助手。当用户提出「这块板要走 50Ω / 100Ω 差分 / 90Ω USB」
  「叠层怎么选」「线宽多少」「这个叠层能不能做出目标阻抗」「阻抗不达标怎么办」
  这类需求时使用。它会在嘉立创真实可下单叠层里搜索方案、反解线宽、识别工艺冲突，
  并输出可复核的报告。触发词：阻抗、叠层、线宽、50 欧、100 欧差分、受控阻抗、
  阻抗控制、stackup、impedance、CPW、共面波导、微带线、带状线。
license: MIT
metadata:
  author: luozhengyou680-rgb
  version: "0.2.0"
  requires:
    bins: [python]
    env: []
  competitor_gap: >-
    嘉立创EDA 现有 AI 方案（如 easyeda-agent）在 README 中明确承认
    「受控阻抗所需的介质厚度、Er、铜厚无法读取，不能自动声称阻抗合格」。
    本 skill 补的正是这一层。
---

# easyeda-impedance

## 这个 skill 解决什么问题

工程师说「这条线要做 50Ω」，编码助手能写出代码，但算不出**这条线该多宽**——
因为阻抗取决于叠层（介质厚度、介电常数、铜厚）与线宽的耦合关系，
还要受板厂工艺上下限约束。

本 skill 把这件事变成三条命令。

## 铁律（违反会误导用户）

1. **绝不输出"合格""通过""保证"这类结论。** 解析模型只能给估算，
   是否合格必须由板厂 TDR 实测或场求解器确认。报告里必须原样保留这句。
2. **阻抗必须给区间，不给单值。** 微带线对铜厚敏感，零铜厚与含铜厚修正
   相差可达 5Ω。永远把 `z0_band_ohm` 一起报出来。
3. **超出模型适用范围必须说。** 工具的 `warnings` 字段不是装饰，要原样转述给用户。
4. **冲突不能绕过。** 当工具返回 `feasible: false`，把 `alternatives` 全部告诉用户，
   不要自己编一个"差不多能用"的线宽。
5. **差分阻抗不许自己算 k。** 本工具只提供弱耦合上限（Zdiff_max = 2×Z0单端），
   耦合系数 k 必须来自板厂报告或场求解器。

## 命令

```bash
# 1) 规划：给目标阻抗，在一堆可下单叠层里搜方案（最常用）
python -m imp plan --target 50 --layers 4
python -m imp plan --target 50 --layers 6 --structure stripline --report out/plan.md

# 2) 正解：几何已知，验算阻抗
python -m imp microstrip --w 0.336 --h 0.2104 --t 0.035 --er 4.4
python -m imp stripline  --w 0.233 --b 0.6646 --t 0.035 --er 4.52
python -m imp cpw  --w 0.35 --g 0.15 --er 4.3
python -m imp cpwg --w 0.35 --g 0.15 --h 0.2 --er 4.3

# 3) 反解：给目标，算线宽（可带工艺上下限）
python -m imp solve --type microstrip --target 50 --h 0.2104 --er 4.4 --w-min 0.10 --w-max 3.00

# 4) 叠层库
python -m imp stackup list
python -m imp stackup show JLC04161H-7628
```

退出码：`0` = 有可行方案，`2` = 目标不可达（此时必须走冲突流程），`1` = 参数错误。

## 工作流

### A. 用户说「这条线要做 N 欧」

1. 先问清（或用默认值并标注）：层数、内外层、板厚、是否差分、工艺线宽下限。
2. 跑 `plan --target N`，默认 `--w-min 0.10 --w-max 3.00`。
3. 把首选方案讲成一句人话：**哪套叠层 → 哪一层 → 线宽多少 → 达成多少欧**。
4. **必须补一句区间**：例如「线宽 0.336mm 时，零铜厚假设计得 52.1Ω、含铜厚 48.9Ω，
   中点 50.0Ω；实际以板厂 TDR 为准」。
5. 有其他可行方案时列出前 2–3 个的差异（层数/成本/是微带还是带状线）。

### B. 用户说「我这个叠层能不能做 N 欧」

用 `stackup show <code>` 拿层结构，用 `signal_path` 推导出的参数跑 `microstrip`/`stripline`。
若 `warnings` 里出现 `W/(b-t) >= 0.35`，要明确告诉用户：**这个叠层做不出来，
不是线宽的问题**，并给替代叠层。

### C. 工具返回 `feasible: false`

不要重试凑数。按这个顺序回话：

1. 先报可达区间（`achievable_range_ohm`），让用户知道差多远。
2. 再逐条念 `alternatives`（改叠层 / 放宽工艺 / 换结构）。
3. 若用户坚持原目标，建议改用带状线或 CPW，并说明代价。

### D. 差分阻抗

1. 用 `imp.diff.suggest_single_ended_target(zdiff, k)` 换算单端目标。
2. `k` 默认给 0（弱耦合上限），**必须声明这是上限**：真实差分阻抗会更低。
3. 跑单端规划，然后输出 `diff_sensitivity` 表，让用户看到 k 从 0 到 0.3 时
   差分阻抗的漂移范围。
4. 收尾必须写：**投板前用场求解器或板厂阻抗报告确认 k**。

## 输出模板

```markdown
## 叠层方案

| 项 | 结论 |
|---|---|
| 推荐叠层 | JLC04161H-7628（4 层，成品 1.59mm） |
| 信号层 | L1（外层微带，参考 L2） |
| 线宽 | 0.336 mm |
| 达成阻抗 | 50.00 Ω（区间 48.9–52.1 Ω） |
| 未建模项 | 阻焊层、铜箔粗糙度（通常使实际值低 1–4%） |

> 本结果为解析模型估算，非场求解器结果。受控阻抗的最终确认请以板厂 TDR 实测为准。
```

## 依赖

- Python 3.10+
- 零第三方依赖（椭圆积分自实现，AGM 收敛）
- 自检：`python tests/test_reference.py`（27 项断言，应全过）

## 不做什么

- 不画线、不改工程拓扑（那是 EDA 自动化方案的事）
- 不做自动布线
- 不替代板厂阻抗测试报告

## MCP 扩展工具速查（634 个工具）

另含 **300 个原创确定性计算器**（注册前缀可直接查）：
`conv_` 电平/单位（41）、`rf_` 射频匹配/滤波（40）、`pass_` 无源/RC/RL（42）、
`pwr_` 电源/电池（35）、`th_` 热（16）、`dig_` 数字/接口（21）、`sig_` 噪声/波形（14）、
`comp_` 编码/线规/封装/接口目标（25）、`dfm_` 拼板/钢网/环宽（20）、
`tl_` 传输线派生/灵敏度/工艺角（30）、`stack_` 叠层统计（10）、`mech_`/`mat_`（4）。

除了 `impedance_*` 基础 6 个工具外，下面这些可以直接回答工程师的追问：

- 叠层：`stackup_search`（按层数/板厚/关键字筛）、`stackup_signal_map`（每层信号参数+可达阻抗范围）、
  `stackup_plan`（单套叠层逐层解）、`stackup_compare`（多套对照）、`stackup_audit`（对称性/厚度/铜厚审计）
- 材料：`material_list` / `material_show` / `material_advice`（按频率判定够不够用）/ `material_compare`
- 损耗与 SI：`loss_estimate`、`bandwidth_risetime`、`reflection_vswr`、`termination_advice`、
  `length_matching`、`layer_delay_table`
- DFM：`current_capacity`（IPC-2221 载流）、`etch_profile`（蚀刻梯形）、`aspect_ratio`、
  `unit_convert`、`copper_thickness`
- 报告：`report_markdown`（可复核 Markdown）
