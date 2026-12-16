# easyeda-impedance · AI 叠层与受控阻抗规划助手

> 给定目标阻抗和工艺约束，在嘉立创**真实可下单叠层**里搜索方案，反解线宽，判断这块板**到底能不能做出来**，并把结论落回嘉立创EDA 工程。

参赛话题：`#嘉立创EDA AI生态热身赛`

---

## 0. 30 秒接入 AI（不需要懂代码）

> 不用懂 Python，不用手改 JSON，不用手动拷 skill。

```bash
git clone https://github.com/luozhengyou680-rgb/easyeda-impedance
cd easyeda-impedance
python install.py
```

脚本会自动做完下面这些事，并且**自己验证能不能用**：

1. 找到本机已装的 AI 客户端（WorkBuddy / Cursor / Claude Desktop），写入两个 MCP 服务器：
   - `easyeda-impedance`：本仓库原创，**634 个**工具 = 34 个阻抗/叠层/材料/SI/DFM 工具组 + **300 个确定性计算器**（电平/射频/无源/电源/热/数字/噪声/元件编码/DFM/传输线/叠层/机械）；
   - `eda-agent-easyeda`：随仓库收录的 [eda-agent](https://github.com/salitronic/eda-agent)（Apache-2.0）的 EasyEDA 后端，**310 个**工具，能直接读原理图/PCB、放置器件、走线、跑 DRC/ERC、导出 Gerber/BOM/坐标文件。
   - 两个都按**绝对路径 + PYTHONPATH** 写入，不依赖工作目录；
2. 缺依赖时执行 `pip install -r requirements-edaagent.txt`（约 1–3 分钟，仅首次）；
3. 把 skill 装到 `~/.workbuddy/skills/easyeda-impedance`，并在里面写明仓库位置；
4. 构建 eda-agent 的 EasyEDA 桥接扩展 `vendor/eda-agent/extensions/easyeda/eda-agent-bridge.eext`；
5. 修改任何配置前先备份成 `mcp.json.bak-<时间戳>`，不碰其他 MCP 条目；原 JSON 损坏时直接报错、不覆盖；
6. 起真实 MCP 子进程跑 `initialize` + `tools/list`，**634 + 310 = 944 个工具**都返回才算成功。

装完重启 AI 客户端：

- 只说「帮我规划 4 层板 50Ω 微带线」→ 走 `easyeda-impedance` 的 634 个原创工具；
- 要 AI **全程操作 EasyEDA**（读工程、改原理图/PCB、DRC、导出）→ 还需一次性做两件事：
  1. EasyEDA Pro → 设置 → 扩展 → 导入 `vendor/eda-agent/extensions/easyeda/eda-agent-bridge.eext`（由 `install.py` 自动构建）；
  2. 设置 → 扩展 → 允许扩展外部交互，然后切到 PCB 或原理图标签页，扩展会自动连上 `eda-agent-easyeda`。

```bash
python install.py --dry-run      # 只看会改什么
python install.py --check        # 查安装状态 + 两个 MCP 真实握手
python install.py --uninstall    # 一键干净卸载（两个 MCP 条目 + skill）
```

可选项：`--no-skill`、`--no-deps`（不自动装 eda-agent 依赖）、`--no-extension`（不构建 .eext）。

> **第三方声明**：`vendor/eda-agent/` 为 salitronic/eda-agent 的源码快照（Apache-2.0，
> 上游提交 `579e301`），版权归原作者 George Saliba，`LICENSE`/`NOTICE` 原样保留，
> 改动与收录范围见 [`vendor/eda-agent/FORK-NOTICE.md`](vendor/eda-agent/FORK-NOTICE.md)。
> 本仓库原创部分是 `imp/` 下的 634 个工具（34 个工具组 + 300 个确定性计算器）。

---

## 1. 为什么做这个

嘉立创EDA 的 AI 生成能力已经很强了（从需求到原理图、布局、布线、DRC 都有成熟开源方案），但有一件事**目前所有方案都明确做不到**：

> 「受控阻抗所需的介质厚度、Er 和铜厚无法从当前 `eda.*` API 完整读取，不能自动声称阻抗合格。」
> —— 摘自 `zhoushoujianwork/easyeda-agent` 的「能力边界」

这背后是个真实且高频的工程问题：**板子画得出来，不代表阻抗做得出来。**
USB、以太网、DDR、RF 对阻抗有硬要求，而阻抗由叠层与线宽共同决定。工程师现在只能手算，或者去厂商网页逐个参数试。

**AI 在这里该做的不是"画"，而是"算清楚 + 说清楚为什么"。**

## 2. 现在能做什么（v0.2）

| 能力 | 命令 | 状态 |
|---|---|---|
| 微带线正解（含铜厚修正 + 阻抗区间） | `imp microstrip` | ✅ |
| 带状线正解 | `imp stripline` | ✅ |
| 纯 CPW 正解 | `imp cpw` | ✅ |
| CPWG（带背面地）正解 | `imp cpwg` | ✅ |
| 反解线宽（二分法） | `imp solve` | ✅ |
| 嘉立创叠层库（**23 套**，逐条有出处） | `imp stackup list / show` | ✅ |
| **叠层规划：搜索所有叠层×信号层组合** | `imp plan` | ✅ |
| 工艺冲突识别 + 备选方案 | `imp solve` / `imp plan` | ✅ |
| Markdown 规划报告 | `imp plan --report` | ✅ |
| **板材库（9 种，含 Dk/Df 与选材判定）** | `imp materials` | ✅ |
| **损耗估算（导体+介质+粗糙度）** | `imp loss` | ✅ |
| **阻抗公差预算（蚀刻 ↔ 阻抗双向换算）** | `imp tolerance` | ✅ |
| **延迟 / 四分之一波长 / 趋肤深度** | `imp si` | ✅ |
| **二维场解器（独立于公式的交叉验证）** | `imp field` | ✅ |
| **差分阻抗（奇偶模场解，无经验系数）** | `imp field --type microstrip_diff` | ✅ |
| **直接读运行中的 EDA 工程** | `imp eda profile / plan` | ✅ |
| **设计规则写通道（幂等验证）** | `imp eda verify-write` | ✅ 通道可用 |
| 差分对（弱耦合上限 + 参数化灵敏度） | `imp.diff` | ⚠️ 待场求解器验证 |
| 叠层写回工程 | — | ⛔ 需 EDA v4.2（当前 4.1.126 不支持） |
| **MCP 服务器（stdio，634 个工具：34 工具组 + 300 计算器）** | `python -m imp.mcp_server` | ✅ |
| **300 个原创确定性计算器（13 类，全部带断言测试）** | `imp/calc_*.py` | ✅ |
| **300 个原创 EDA 实际操作（act_*，创建/修改/布局/DRC/流程）** | `imp/ops_*.py` | ✅ |
| **叠层深查（筛选/逐层信号图/单层规划/对比/对称审计）** | `imp.stackup` 工具组 | ✅ |
| **材料对比（同目标下线宽/损耗/延迟）** | `material_compare` | ✅ |
| **SI/DFM 换算（载流/端接/VSWR/等长/蚀刻/纵横比）** | `current_capacity` 等 | ✅ |
| **MCP 生成 Markdown 规划报告** | `report_markdown` | ✅ |
| **一键接入 AI 客户端（安装 + 自检 + 卸载）** | `python install.py` | ✅ |
| **随仓库收录 eda-agent EasyEDA 后端（第三方，310 个操作工具）** | `vendor/eda-agent/`，MCP 名 `eda-agent-easyeda` | ✅ 已握手 |

## 3. 安装与运行

只需 Python 3.10+ 与 numpy（解析路线与 CLI 不依赖 numpy，仅场解器需要）：

```bash
git clone https://github.com/luozhengyou680-rgb/easyeda-impedance
cd easyeda-impedance
python scripts/check.py             # 一键跑全部三套测试（推荐）
python tests/test_reference.py      # 29 项离线对照测试
python tests/test_mcp.py            # 10 项 MCP 协议测试
python tests/test_eda_live.py       # 联调测试（EDA 不可用时自动 SKIP）
```

### 回答工程师真正会问的下一个问题

"线宽 0.336mm 达成 50Ω"只回答了半句。板厂蚀刻公差 ±0.02mm 会漂多少？

```bash
python -m imp tolerance --structure microstrip --w 0.3362 --dim 0.2104 --er 4.4 --etch 0.02 --z-tol 10
```

```
灵敏度 -74.63 Ω/mm  ->  蚀刻 ±0.02mm 引起阻抗 ±2.99%（±1.49Ω）
若只要 50Ω±10%，允许线宽公差 ±0.067mm
结论：板厂蚀刻公差可满足阻抗要求
```

再往下还有传播特性：

```bash
python -m imp si --structure microstrip --w 0.3362 --dim 0.2104 --er 4.4 --freq 5
```

```
延迟 6.088 ps/mm  5GHz 四分之一波长 8.21mm  趋肤深度 0.923μm（已小于 1oz 铜厚 35μm）
```

这三个量都由标准公式给出，不依赖拟合参数，第三方拿计算器就能复核。

### 两套方法互相验证

解析公式给日常规划，场解器做交叉验证与差分：

```bash
python -m imp microstrip --w 0.3 --h 0.2 --t 0.035 --er 4.3     # 解析
python -m imp field --type microstrip --w 0.3 --h 0.2 --er 4.3   # 有限差分
python -m imp field --type microstrip_diff --w 0.2 --s 0.15 --dim 0.2 --er 4.3
```

场解器解 `∇·(ε∇φ)=0`，用能量法求电容再反推阻抗，与解析公式**没有任何共用代码**。
两条独立路径给出相近结果，才叫验证过。

差分阻抗直接用奇模/偶模两次求解得到，**不依赖任何经验耦合系数**——
这是解析路线做不到的。

精度定位：默认网格下与解析结果差 5–17%（单向偏高，加密可收窄），
用于交叉验证，不用于定标。详见 [`docs/场解器.md`](docs/场解器.md)。

### 作为 MCP 服务器接入任意 Agent

```bash
python -m imp.mcp_server     # stdio 上的 JSON-RPC
```

客户端配置（Claude Desktop / Claude Code / Cursor 等）：

```json
{
  "mcpServers": {
    "easyeda-impedance": {
      "command": "python",
      "args": ["-m", "imp.mcp_server"],
      "cwd": "<仓库根目录>"
    }
  }
}
```

暴露 **634 个工具**：34 个工具组（6 组）+ 300 个原创确定性计算器。

- **阻抗计算（6）**：`impedance_plan`、`impedance_solve_width`、`impedance_forward`、
  `impedance_field_solve`、`impedance_diff_pair`、`impedance_tolerance`
- **阻抗进阶（2）**：`impedance_sweep`（线宽扫描）、`impedance_structure_compare`（四结构对照）
- **叠层（7）**：`stackup_list`、`stackup_show`、`stackup_search`、`stackup_signal_map`、
  `stackup_plan`、`stackup_compare`、`stackup_audit`
- **材料（4）**：`material_list`、`material_show`、`material_advice`、`material_compare`
- **SI / DFM（12）**：`si_profile`、`loss_estimate`、`bandwidth_risetime`、
  `termination_advice`、`reflection_vswr`、`length_matching`、`layer_delay_table`、
  `current_capacity`、`unit_convert`、`copper_thickness`、`etch_profile`、`aspect_ratio`
- **报告与 EDA（3）**：`report_markdown`、`eda_profile`、`eda_list_projects`

每个返回都带免责声明——工具替模型守住"不许声称合格"这条线。

### 300 个 EDA 实操工具（`act_*`，直接让 AI 动手）

通过 easyeda-api 桥接把工具调用变成编辑器内真实执行的 JS（`async function(eda){...}`），
**不再只是算与检**：能创建/改属性/批量布局/改规则/导数据。

| 分组 | 数量 | 能力举例 |
|---|---|---|
| `act_pcb_*` | 156 | 画线/圆弧/过孔/文本/折线/填充/铺铜/区域/放器件；9 类图元逐属性 modify（走线、圆弧、过孔、器件、文字、铺铜、填充、区域、折线）；按类查询/删；选择/框选/交叉探测；保存/导入变更/自动布线/自动布局；图层显隐锁定、网络高亮/长度、DRC、差分对管理 |
| `act_sch_*` | 93 | 导线/折线/总线/文本/矩形/圆/弧/器件/引脚/网络标志/网络端口/短接标志；原理图图元 modify；器件异步 `toAsync→setState_*→done`；查询/删除/选择 |
| `act_doc_*` / `act_proj_*` / `act_editor_*` | 12 | 开关/切换文档、工程列表/打开、Board 列表/新建/改名/删除、原理图页增删改名、视图缩放 |
| `act_lib_*` | 9 | 库列表、器件搜索/分页/按 LCSC 取、符号/封装查询与打开 |
| `act_sys_*` | 4 | toast、确认框、信息框、鼠标跟随提示 |
| `act_flow_*` | 21 | 选中器件整体平移/旋转/锁定/解锁/删除/6 向对齐/水平垂直均布；批量过孔直线/圆环；器件网格阵列；按位号查找/移动/旋转/删除；列出全部器件（位号/坐标/角度） |

用法示例（AI 直接说）：

> 「把选中的几个电阻顶部对齐」→ `act_flow_align_selected_top`
> 「在板子四边按 20 个一串打 GND 缝合过孔」→ `act_flow_via_row` / `act_flow_via_ring`
> 「读出所有器件位号和坐标」→ `act_flow_list_components`
> 「PCB 上 R1 挪到 (5000, 4000)」→ `act_flow_move_component`
> 「创建 USB 差分对并设 90Ω 目标」→ `act_pcb_drc_create_diff_pair` + 阻抗规划工具

前提：`easyeda-api` 桥接在跑且 EDA 已连上（`/health` 的 `edaConnected:true`）。桥未启动/EDA
未连接时工具返回 isError 与修复提示，不假装成功。生成的所有 JS 经过方法名快照校验：
`docs/eda_api_method_names.txt` 来自 easyeda-api 的 729 个真实方法，测试保证 300 个操作不引用不存在的 API。
测试：`tests/test_ops_suite.py` 26 项（计数/方法名校验/JS 语义抽查/**模拟桥接端到端**）。

### 300 个原创计算器（按前缀查）

| 前缀 | 数量 | 内容 |
|---|---|---|
| `conv_` | 41 | dBm/mW/W、dBμV/dBmV、dB/VSWR/比值、奈培、正弦波幅度、温度、长度/面积/ppm |
| `rf_` | 40 | VSWR/Γ/回波损耗互换、L/Pi/T 匹配与衰减器、1/4 波长变换器、谐振、Butterworth/Chebyshev 阶数、RLC 阻抗、ESR/SRF |
| `pass_` | 42 | 阻容感串并联、分压、RC/RL 暂态（τ、10–90%、相位、储能）、LED/稳压管限流、电阻温漂 |
| `pwr_` | 35 | LDO/Buck/Boost 功耗与占空比、电感纹波、MOSFET 损耗/栅极功耗/Rds 温漂、反馈分压、电池续航/串并联、LED 串、能量 |
| `th_` | 16 | 结温/允许功耗/散热器热阻、导热/铜平面/过孔热阻、对流、串并联热阻、热时间常数 |
| `dig_` | 21 | UART 分频误差、I2C 上拉上下限、时序余量、PWM、ADC LSB/SNR/ENOB/采样时间、CAN 位时间、时钟漂移 |
| `sig_` | 14 | 热噪声电压/密度/底、SNR/NF、波形有效值、噪声 RSS 叠加、上升时间合成、相位↔延迟 |
| `comp_` | 25 | E6/E12/E24/E48/E96 及最近值、色环/SMD/电容/电感码解码、AWG 直径/面积/电阻、贴片封装、晶体负载电容、NTC、接口阻抗目标 |
| `dfm_` | 20 | 拼板排布/利用率、环宽、孔距、阻焊桥、钢网面积比/开孔/锡膏量、纵横比、过孔数、板长宽比 |
| `tl_` | 30 | 单位长度 L/C、εeff↔延迟↔速度、波长、Zdiff↔Zse、阶跃反射、微带/带状线灵敏度与 16 工艺角、平面电容、CPW |
| `stack_` | 10 | 叠层铜/介质总厚与占比、oz 列表、对称性、最薄/最厚介质、按层数计数、极值、分组清单 |
| `mech_` / `mat_` | 4 | 板重、螺钉过孔参考、材料 Dk@f 与选材建议 |

设计取舍：
- **每个计算器一行注册**（`imp/calclib.py` 自动生成 schema），304 行注册代码 = 300 个工具，不做模板复制。
- **不塞假公式**：参数越界/除零直接抛 `ValueError`，MCP 返回 `isError`，不静默给一个编出来的数。
- 测试 `tests/test_calc_suite.py` **54 项**：300/300 自动样例全调用 + 每个大类的代表公式对已知值（如 30dBm=1000mW、AWG24≈0.51mm、1µH+1nF=5.03MHz、热噪声 4.07µV 等）。



### 接上嘉立创EDA（可选）

```bash
# 1. 启动桥接（后台常驻）
cd ~/.workbuddy/skills/easyeda-api && node scripts/bridge-server.mjs
# 2. EDA 菜单栏 → API Gateway → 重新连接
# 3. 验证
python -m imp eda health
python -m imp eda profile          # 读当前工程的层数与层拓扑
python -m imp eda plan --target 50 # 用工程真实层数直接出方案
```

**实测记录（2026-12-10，六层板演示-STM32最小系统）**：

```
读到铜层：6 层（Top / Bottom / Inner1 / Inner2 / Inner3 / Inner4）
工程内物理叠层：无
→ 规划落到 JLC06161H-7628，L1 微带 0.336mm 达成 50.00Ω
```

这个"无"是整条链路最关键的证据：**EDA 工程只记录拓扑，不记录介质厚度与介电常数**。
所以叠层库不是重复造轮子，而是唯一的信息来源。

## 4. 三个测试案例

### T1 · 四层板 50Ω 单端微带

```bash
python -m imp plan --target 50 --layers 4 --structure microstrip
```

预期：推荐 `JLC04161H-7628` 的 L1，线宽 ≈0.336mm，达成 50.00Ω。
（真实工程案例同一叠层用的是 0.37mm，见 `docs/参考值.md` 锚点 5。）

### T2 · 六层板 100Ω 差分 → 单端换算 + 带状线规划

```bash
python -c "from imp.diff import suggest_single_ended_target as s; print(s(100,0).single_ended_target)"   # -> 50.0
python -m imp plan --target 50 --layers 6 --structure stripline
```

预期：100Ω 差分在弱耦合极限下等价于单端 50Ω；规划给出六层带状线方案。
**注意**：真实差分阻抗会因耦合低于 100Ω，必须用场求解器或板厂报告复核 k 值。

### T3 · 约束冲突：目标超出工艺可达范围

```bash
python -m imp solve --type microstrip --target 120 --h 0.2 --er 4.3 --w-min 0.10 --w-max 3.00
```

预期：`feasible: false`，打印可达区间 `[10.3, 78.6]Ω`，并给出 4 条备选方案
（改叠层 / 放宽工艺 / 换结构）。**不会硬返回一个不可制造的线宽。**

## 5. 底层模型与可信度

| 结构 | 模型 | 精度依据 |
|---|---|---|
| 微带线 | Hammerstad-Jensen 1980 + 铜厚修正 | 对精确准静态解 W/H≤1 时 <0.01%，≤10 时 <0.03% |
| 带状线 | IPC-2141A | 适用 W/(B−T)<0.35、T/B<0.25，超范围自动警告 |
| CPW / CPWG | 保形映射 + 完全椭圆积分（AGM 实现） | 椭圆积分经外部校核点验证 |

**外部锚点全部记录在 [`docs/参考值.md`](docs/参考值.md)**，包括：

- 两个独立在线计算器（微带 53.52Ω / 带状线 45.82Ω），偏差 0.001–0.002Ω
- 椭圆积分校核点 k=0.5 → K(k')/K(k)=1.2793
- **与嘉立创官方推荐线宽对照**：7628 叠层 50Ω 外层官方给 0.3493mm，本实现 0.3362mm，
  差 3.76% 且方向正确（本实现未建模阻焊层，故偏窄）——缺项已如实声明
- 椭圆积分校核点 k=0.5 → K(k')/K(k)=1.2793
- **一个真实工程案例**：7628 叠层 0.37mm，该工程闭式算 50.19Ω、场解 49.95Ω，
  本实现给出的区间中点 50.09Ω，偏差 0.20%

叠层数据逐层出处见 [`docs/叠层数据出处.md`](docs/叠层数据出处.md)。

## 6. 一个刻意的设计：给区间，不给单值

微带线阻抗对铜厚敏感。零铜厚会算高，全厚度修正会算低，真实值在中间。
本项目**同时输出两个端点与中点**，而不是挑一个数字假装精确：

```
零铜厚 52.57Ω / 含铜厚 47.60Ω / 中点 50.09Ω
```

同一几何下，Hammerstad-Jensen 与 IPC-2141A 也会差 3–10%。
**把差异摆出来**，比给一个"看起来很准"的数字更有用。

## 7. 它明确不做什么

- 不做自动布线、不做全流程生成（该方向已有成熟开源方案，不重复造轮子）
- **不声称"阻抗合格"**：解析模型是估算，报告里必须列明模型、适用区间与已知偏差
- 不发明差分阻抗的经验系数：k 必须由使用者提供
- 不替代板厂 TDR 实测

## 8. 目标验收表

完整版见 [`docs/目标验收表.md`](docs/目标验收表.md)（12 项，每项含判定标准与复核命令）。
当前状态：A/B/C 组共 9 项已通过自动化测试覆盖，C 组（工程联动）与 D 组（多模型验证、演示视频）待 M4–M6。

## 9. 路线图

| 阶段 | 时间 | 内容 |
|---|---|---|
| M1 立项调研 | 12/10–12/14 | ✅ 仓库、验收表、空白分析、工艺取证 |
| M2 求解引擎 | 12/15–12/25 | ✅ 四类结构 + 反解 + 参考值对照（差分待验证） |
| M3 叠层库 + 规划器 | 12/26–1/5 | ✅ 提前完成：23 套真实叠层 + 搜索规划 + 报告 |
| M4 工程联动 | 1/6–1/20 | ✅ 提前完成：读工程层数、规则写通道验证；叠层写回需 EDA v4.2 |
| M5 多模型验证 | 1/21–2/1 | Agent Skill 已就绪；待补 MCP 封装与多家模型实测记录 |
| M6 文档收口 + 演示视频 | 2/2–2/10 | 提交 |

## 10. 许可证

MIT
