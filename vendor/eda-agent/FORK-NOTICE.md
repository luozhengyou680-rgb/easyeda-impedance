# Fork notice（本仓库对 eda-agent 的引用与改动说明）

本目录不是本仓库原创代码，是第三方开源项目 **salitronic/eda-agent** 的源码快照，
按 Apache License 2.0 原样收录（`LICENSE`、`NOTICE` 原样保留）。

- 上游：https://github.com/salitronic/eda-agent
- 上游提交：`579e3013c91df9eeccc2edf638c3ba6d4d296da2`（cloned 2026-12-16）
- 许可证：Apache-2.0
- 原作者：George Saliba（见 `NOTICE`）

## 为什么收进来

eda-agent 自带一套面向 EasyEDA Pro 的 MCP 后端（`EDA_AGENT_BACKEND=easyeda`），
注册 **310 个工具**（249 个 `easyeda_*` + 61 个通用设计/审查工具），覆盖原理图/PCB 读取、放置、布线、DRC/ERC、
库器件创建、导出 Gerber/BOM/坐标文件等完整设计链路。
本仓库自己的 634 个工具（34 个工具组 + 300 个计算器）专做**受控阻抗与叠层**，两者互补：

| MCP 服务器 | 工具数 | 职责 |
|---|---|---|
| `easyeda-impedance`（本仓库原创） | 634 | 叠层/阻抗/材料/损耗/SI/DFM 计算与规划 |
| `eda-agent-easyeda`（本目录，第三方） | 310 | 操作运行中的 EasyEDA Pro：读工程、改原理图/PCB、跑 DRC、导出 |

## 本仓库做的改动（除此之外源码未改）

1. 新增本说明 `FORK-NOTICE.md`。
2. 只收录运行所需目录：`src/eda_agent`、`extensions/easyeda`、`docs`、`skills`、
   `LICENSE`、`NOTICE`、`README.md`、`pyproject.toml`；
   未收录上游的 `tests/`、`assets/`、`render-core/`、`route-core/`、`scripts/`。
3. 未改任何 Python/JS 源码；接入方式由根目录 `install.py` 完成：
   - 注册 MCP 条目 `eda-agent-easyeda`，环境变量 `EDA_AGENT_BACKEND=easyeda`、
     `PYTHONPATH=<本目录>/src`，启动参数 `-m eda_agent --no-dashboard`；
   - 依赖清单见根目录 `requirements-edaagent.txt`；
   - `install.py` 调用 `extensions/easyeda/build.py` 生成 `.eext` 供导入 EasyEDA。

## 上游已知状态（照抄上游说明，不是本仓库的保证）

- EasyEDA 后端上游标注为 optional/experimental；每条 `easyeda_*` 回复里的
  `verified_live` 表示该命令是否在真实编辑器里验证过，未验证前不要当成保证。
- 需要先在 EasyEDA Pro 里导入 `extensions/easyeda/eda-agent-bridge.eext`
  并允许扩展外部交互，扩展才会连上本机 MCP 进程。
- 上游版权与免责归原作者；发现上游问题请同时对照上游仓库。
