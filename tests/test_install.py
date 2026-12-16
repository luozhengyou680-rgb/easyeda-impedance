"""一键安装器测试（纯临时目录，不碰真实用户配置）。"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import install as inst  # noqa: E402

PASS, FAIL = "  PASS", "  FAIL"
failures: list[str] = []
count = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global count
    count += 1
    print(f"{PASS if ok else FAIL}  {name}  {detail}")
    if not ok:
        failures.append(name)


def main() -> int:
    entry = inst.build_entry("/usr/bin/python3")

    check("entry 用 -m imp.mcp_server 启动", entry["args"] == ["-m", "imp.mcp_server"])
    check("entry 带 PYTHONPATH 指向仓库根", entry["env"]["PYTHONPATH"] == str(inst.REPO_ROOT))
    check("entry 不依赖 cwd（无 cwd 字段）", "cwd" not in entry)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cfg = tmp / "mcp.json"

        # 新建
        st = inst.merge_config(cfg, entry)
        data = json.loads(cfg.read_text(encoding="utf-8"))
        check("新文件 -> created", st == "created", st)
        check("写入内容正确", data["mcpServers"][inst.NAME] == entry)

        # 幂等
        check("重复安装 -> unchanged", inst.merge_config(cfg, entry) == "unchanged")

        # 合并进已有配置，不破坏其它条目
        cfg2 = tmp / "existing.json"
        cfg2.write_text(
            json.dumps(
                {
                    "mcpServers": {"other": {"command": "x"}},
                    "preferences": {"theme": "dark"},
                }
            ),
            encoding="utf-8",
        )
        st2 = inst.merge_config(cfg2, entry)
        d2 = json.loads(cfg2.read_text(encoding="utf-8"))
        check("已有配置 -> added", st2 == "added", st2)
        check("保留其它 MCP 条目", d2["mcpServers"]["other"] == {"command": "x"})
        check("保留顶层 preferences", d2["preferences"] == {"theme": "dark"})
        check(
            "修改前生成备份",
            any(p.name.startswith("existing.json.bak-") for p in tmp.iterdir()),
        )

        # dry-run 不写
        before = cfg2.read_text(encoding="utf-8")
        cfg3 = tmp / "dry.json"
        check("dry-run 对不存在文件返回 created", inst.merge_config(cfg3, entry, dry_run=True) == "created")
        check("dry-run 不落盘", not cfg3.exists())

        # 损坏 JSON 不覆盖
        bad = tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        try:
            inst.merge_config(bad, entry)
            raised = False
        except inst.ConfigError:
            raised = True
        check("损坏 JSON 抛 ConfigError", raised)
        check("损坏文件原样保留", bad.read_text(encoding="utf-8") == "{not json")

        # 卸载只删本工具
        r = inst.remove_from_config(cfg2)
        d3 = json.loads(cfg2.read_text(encoding="utf-8"))
        check("卸载返回 removed", r == "removed", r)
        check("卸载后 other 仍在", "other" in d3["mcpServers"])
        check("卸载后本工具消失", inst.NAME not in d3["mcpServers"])

        # skill 安装
        skill_dir = tmp / "skills"
        s1 = inst.install_skill(skill_dir)
        check("skill 首次安装 -> created", s1 == "created", s1)
        sk = skill_dir / inst.NAME / "SKILL.md"
        check("SKILL.md 已写入", sk.exists())
        check("SKILL.md 注入仓库绝对路径", str(inst.REPO_ROOT) in sk.read_text(encoding="utf-8"))
        check("SKILL.md 保留 frontmatter", sk.read_text(encoding="utf-8").startswith("---"))
        check("skill 重复安装 -> unchanged", inst.install_skill(skill_dir) == "unchanged")
        check("skill_installed 判定为真", inst.skill_installed(skill_dir) is True)

    # eda-agent 条目
    eda = inst.build_eda_agent_entry()
    check("eda-agent entry 选 easyeda 后端", eda["env"]["EDA_AGENT_BACKEND"] == "easyeda")
    check("eda-agent entry PYTHONPATH 指向 vendor src",
          eda["env"]["PYTHONPATH"] == str(inst.EDA_AGENT_SRC) and inst.EDA_AGENT_SRC.exists())
    check("eda-agent entry 带 --no-dashboard", "--no-dashboard" in eda["args"])
    with tempfile.TemporaryDirectory() as td:
        cfg = Path(td) / "m.json"
        inst.merge_config(cfg, eda, name=inst.EDA_AGENT_NAME)
        inst.merge_config(cfg, entry, name=inst.NAME)
        d = json.loads(cfg.read_text(encoding="utf-8"))
        check("两个条目可共存于同一配置",
              set(d["mcpServers"]) == {inst.NAME, inst.EDA_AGENT_NAME})
        check("config_has_entry 按名字区分",
              inst.config_has_entry(cfg, inst.NAME) and inst.config_has_entry(cfg, inst.EDA_AGENT_NAME))
        inst.remove_from_config(cfg, name=inst.EDA_AGENT_NAME)
        d2 = json.loads(cfg.read_text(encoding="utf-8"))
        check("按名字卸载只删指定条目", list(d2["mcpServers"]) == [inst.NAME])

    # 真实握手
    ok, detail = inst.probe_server(inst.build_entry(sys.executable))
    check("MCP 子进程 initialize + tools/list 通过", ok, detail)

    missing = inst.eda_agent_missing_deps()
    if missing:
        print(f"  SKIP  eda-agent 握手：缺少依赖 {missing}")
    else:
        ok2, detail2 = inst.probe_server(inst.build_eda_agent_entry(), timeout=90.0)
        check("eda-agent MCP 子进程握手通过且工具 > 250", ok2 and "310" in detail2, detail2)

    print()
    if failures:
        print(f"失败 {len(failures)}/{count}: {failures}")
        return 1
    print(f"全部通过 {count}/{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
