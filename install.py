"""一键接入脚本：让别人把仓库下载下来，一条命令就能接进 AI。

为什么要有这个脚本
------------------
之前接入需要四步：clone、装 Python、手改 mcp.json 里的 cwd、
再手动把 skill 拷到 ~/.workbuddy/skills。对不懂代码的人这四步就已经劝退了。

现在一条命令：

    python install.py

它会做三件事：
1. 把 easyeda-impedance 这个 MCP server 注册进本机**已存在**的 AI 客户端
   （WorkBuddy / Cursor / Claude Desktop 自动识别），带绝对路径，不依赖 cwd；
2. 把 skill 拷到 ~/.workbuddy/skills/easyeda-impedance（WorkBuddy 自动加载）；
3. 真起一个子进程做 initialize + tools/list 握手，确认装完就能用。

安全约束
--------
- 不改动其他 MCP 条目，只合并 `mcpServers["easyeda-impedance"]`。
- 修改前先备份（`mcp.json.bak-<时间戳>`）。
- 原文件 JSON 损坏时**不覆盖**，直接报错让用户处理。
- 不联网、不装包、不写系统目录。

用法
----
    python install.py              # 安装到自动检测到的所有客户端
    python install.py --dry-run    # 只看会写什么，不落盘
    python install.py --check      # 检查当前安装状态
    python install.py --uninstall  # 只移除本工具，不碰其他条目
    python install.py --no-skill   # 不装 skill，只配 MCP
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

NAME = "easyeda-impedance"
REPO_ROOT = Path(__file__).resolve().parent
SKILL_SRC = REPO_ROOT / "skills" / NAME
SKILL_DEST_NAME = NAME


# ---------------------------------------------------------------------------
# 客户端配置位置检测
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Client:
    key: str
    label: str
    path: Path


def candidate_clients() -> list[Client]:
    """列出标准位置的客户端配置。只返回**文件已存在**的。"""
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
    candidates = [
        Client("workbuddy", "WorkBuddy", home / ".workbuddy" / "mcp.json"),
        Client("cursor", "Cursor", home / ".cursor" / "mcp.json"),
        Client(
            "claude",
            "Claude Desktop",
            appdata / "Claude" / "claude_desktop_config.json",
        ),
        Client(
            "claude-mac",
            "Claude Desktop (macOS)",
            home / "Library" / "Application Support" / "Claude"
            / "claude_desktop_config.json",
        ),
    ]
    seen: set[Path] = set()
    out: list[Client] = []
    for c in candidates:
        if c.path.exists() and c.path not in seen:
            seen.add(c.path)
            out.append(c)
    return out


def default_skill_dir() -> Path:
    return Path.home() / ".workbuddy" / "skills"


# ---------------------------------------------------------------------------
# 配置项构造
# ---------------------------------------------------------------------------


def build_entry(python_exe: str | None = None) -> dict:
    """构造 mcpServers 条目。

    不依赖 cwd：用 PYTHONPATH 指向仓库根，任何客户端从哪个目录拉起都能
    `import imp`。这是比写 `cwd` 更通用的做法——很多客户端会忽略 cwd 字段。
    """
    exe = python_exe or sys.executable
    return {
        "type": "stdio",
        "command": exe,
        "args": ["-m", "imp.mcp_server"],
        "env": {
            "PYTHONPATH": str(REPO_ROOT),
            "PYTHONIOENCODING": "utf-8",
        },
    }


class ConfigError(Exception):
    """配置文件无法安全修改。"""


def _backup(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = path.with_name(f"{path.name}.bak-{stamp}")
    shutil.copy2(path, bak)
    return bak


def merge_config(path: Path, entry: dict, *, dry_run: bool = False) -> str:
    """把 name -> entry 合并进 path 的 mcpServers。

    返回 "created" | "updated" | "unchanged"。
    原文件存在但 JSON 解析失败时抛 ConfigError，绝不覆盖。
    """
    if not path.exists():
        data: dict = {"mcpServers": {}}
        status = "created"
        existed_key = False
    else:
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{path} 不是合法 JSON，未改动：{exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError(f"{path} 顶层不是对象，未改动")
        servers = data.setdefault("mcpServers", {})
        if not isinstance(servers, dict):
            raise ConfigError(f"{path} 的 mcpServers 不是对象，未改动")
        if servers.get(NAME) == entry:
            return "unchanged"
        existed_key = NAME in servers
        status = "updated" if existed_key else "added"

    if dry_run:
        return status

    data.setdefault("mcpServers", {})[NAME] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        _backup(path)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return status


def remove_from_config(path: Path, *, dry_run: bool = False) -> str:
    """只移除本工具的条目，其他条目原样保留。返回 removed / absent。"""
    if not path.exists():
        return "absent"
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} 不是合法 JSON，未改动：{exc}") from exc
    servers = data.get("mcpServers")
    if not isinstance(servers, dict) or NAME not in servers:
        return "absent"
    if not dry_run:
        _backup(path)
        del servers[NAME]
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return "removed"


def config_has_entry(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (OSError, json.JSONDecodeError):
        return False
    return NAME in (data.get("mcpServers") or {})


# ---------------------------------------------------------------------------
# Skill 安装
# ---------------------------------------------------------------------------


def skill_text(repo_root: Path | None = None) -> str:
    """给 SKILL.md 正文注入仓库位置提示。

    SKILL.md 原文里的命令都假设 cwd 在仓库根；拷到用户级 skills 目录后
    cwd 不再是仓库，所以必须把绝对路径写进去，否则 AI 会执行失败。
    """
    root = repo_root or REPO_ROOT
    text = (SKILL_SRC / "SKILL.md").read_text(encoding="utf-8")
    note = (
        f"\n> **安装位置**：本 skill 的仓库在 `{root}`。"
        f"下面所有 `python -m imp ...` 命令请先 `cd \"{root}\"` 再执行。\n"
    )
    sep = "\n---\n"
    idx = text.find(sep, 4)  # 跳过开头 frontmatter 的起始 ---
    if idx == -1:
        return note + text
    insert_at = idx + len(sep)
    return text[:insert_at] + note + text[insert_at:]


def install_skill(skill_dir: Path | None = None, *, dry_run: bool = False) -> str:
    """把仓库内的 skill 拷贝到用户级 skill 目录。返回 created/updated/unchanged。"""
    dest_root = skill_dir or default_skill_dir()
    dest = dest_root / SKILL_DEST_NAME
    src_skill = SKILL_SRC / "SKILL.md"
    if not src_skill.exists():
        raise FileNotFoundError(f"仓库里找不到 {src_skill}")

    new_skill = skill_text()
    if dest.exists():
        try:
            old = (dest / "SKILL.md").read_text(encoding="utf-8")
        except OSError:
            old = ""
        if old == new_skill and (dest / "SKILL.md").stat().st_size > 0:
            return "unchanged"
        status = "updated"
    else:
        status = "created"

    if dry_run:
        return status

    # 安全约束：dest 必须严格位于 dest_root 之下
    if dest.parent.resolve() != dest_root.resolve():
        raise ConfigError(f"拒绝写入非技能目录：{dest}")

    dest_root.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        backup = dest.with_name(dest.name + ".bak")
        if backup.exists():
            shutil.rmtree(backup)
        shutil.copytree(dest, backup)
        shutil.rmtree(dest)
    shutil.copytree(SKILL_SRC, dest)
    (dest / "SKILL.md").write_text(new_skill, encoding="utf-8")
    return status


def skill_installed(skill_dir: Path | None = None) -> bool:
    dest = (skill_dir or default_skill_dir()) / SKILL_DEST_NAME / "SKILL.md"
    if not dest.exists():
        return False
    try:
        return str(REPO_ROOT) in dest.read_text(encoding="utf-8")
    except OSError:
        return False


# ---------------------------------------------------------------------------
# 真握手验证
# ---------------------------------------------------------------------------


def probe_server(entry: dict, timeout: float = 30.0) -> tuple[bool, str]:
    """起一个真实子进程，跑 initialize + tools/list。

    如果这里通过，说明"AI 客户端按同一份配置拉起来"能成功——不是 paperwork。
    """
    msgs = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "imp-installer", "version": "1.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    payload = "\n".join(json.dumps(m, ensure_ascii=False) for m in msgs) + "\n"

    env = dict(os.environ)
    env.update(entry.get("env", {}))
    env["PYTHONIOENCODING"] = "utf-8"
    cmd = [entry["command"], *entry.get("args", [])]

    try:
        proc = subprocess.run(
            cmd,
            input=payload.encode("utf-8"),
            capture_output=True,
            timeout=timeout,
            env=env,
            cwd=str(REPO_ROOT),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"无法启动 MCP 进程：{exc}"

    lines = [ln for ln in proc.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    init_ok = False
    tool_count = 0
    for ln in lines:
        try:
            msg = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if msg.get("id") == 1 and "result" in msg:
            init_ok = "protocolVersion" in msg["result"]
        if msg.get("id") == 2 and "result" in msg:
            tool_count = len(msg["result"].get("tools", []))
    if not init_ok:
        err = proc.stderr.decode("utf-8", "replace").strip()[:300]
        return False, f"initialize 握手失败：{err or '无响应'}"
    if tool_count == 0:
        return False, "initialize 成功但 tools/list 为空"
    return True, f"initialize 通过，tools/list 返回 {tool_count} 个工具"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def run_install(
    *,
    dry_run: bool = False,
    do_skill: bool = True,
    skill_dir: Path | None = None,
    clients: list[Client] | None = None,
    python_exe: str | None = None,
) -> int:
    entry = build_entry(python_exe)
    targets = clients if clients is not None else candidate_clients()

    print(f"仓库位置：{REPO_ROOT}")
    print(f"Python 解释器：{entry['command']}")
    print()

    # 1) MCP 客户端配置
    if not targets:
        print("未发现已安装的 AI 客户端配置（WorkBuddy / Cursor / Claude Desktop）。")
        print("说明：配置文件不存在时不新建，避免造出一份客户端不会读取的假配置。")
        print()
    for c in targets:
        try:
            status = merge_config(c.path, entry, dry_run=dry_run)
        except ConfigError as exc:
            print(f"  ✗ {c.label}: {exc}")
            continue
        icon = {"created": "＋", "added": "＋", "updated": "↻", "unchanged": "＝"}[status]
        tag = {"created": "新建文件并写入", "added": "已添加", "updated": "已更新", "unchanged": "已是最新"}[status]
        print(f"  {icon} {c.label}: {c.path}  [{tag}]")

    print()

    # 2) Skill
    if do_skill:
        try:
            status = install_skill(skill_dir, dry_run=dry_run)
        except (ConfigError, OSError) as exc:
            print(f"  ✗ skill 安装失败：{exc}")
        else:
            sicon = {"created": "＋", "updated": "↻", "unchanged": "＝"}[status]
            tag = {"created": "已安装", "updated": "已更新", "unchanged": "已是最新"}[status]
            print(f"  {sicon} skill: {(skill_dir or default_skill_dir()) / NAME}  [{tag}]")
        print()

    if dry_run:
        print("（dry-run，未写入任何文件）")
        return 0

    # 3) 真实握手
    ok, detail = probe_server(entry)
    print(f"  {'✓' if ok else '✗'} MCP 自检：{detail}")
    if not ok:
        print("\n安装未完成：MCP 进程起不来，请把上面的报错贴给维护者。")
        return 1

    print()
    print("下一步：重启 AI 客户端（WorkBuddy / Cursor / Claude Desktop），")
    print("然后直接对 AI 说：帮我规划 4 层板 50Ω 微带线。")
    return 0


def run_check(*, skill_dir: Path | None = None) -> int:
    entry = build_entry()
    ok_all = True
    clients = candidate_clients()
    print("检查已安装的 MCP 客户端：")
    for c in clients:
        if not c.path.exists():
            continue
        has = config_has_entry(c.path)
        print(f"  {'✓' if has else '·'} {c.label}: {'已配置' if has else '未配置'}")
        if not has:
            ok_all = False
    if not clients:
        print("  （未发现任何客户端配置）")
        ok_all = False
    installed = skill_installed(skill_dir)
    print(f"  {'✓' if installed else '·'} skill: {'已安装' if installed else '未安装'}")
    if not installed:
        ok_all = False
    ok, detail = probe_server(entry)
    print(f"  {'✓' if ok else '✗'} MCP 进程：{detail}")
    return 0 if (ok and ok_all) else 1


def run_uninstall(*, skill_dir: Path | None = None) -> int:
    for c in candidate_clients():
        try:
            r = remove_from_config(c.path)
        except ConfigError as exc:
            print(f"  ✗ {c.label}: {exc}")
            continue
        print(f"  {c.label}: {'已移除' if r == 'removed' else '本来就没有'}")
    dest = (skill_dir or default_skill_dir()) / SKILL_DEST_NAME
    if dest.exists() and dest.parent.resolve() == (skill_dir or default_skill_dir()).resolve():
        shutil.rmtree(dest)
        print(f"  skill: 已移除 {dest}")
    else:
        print("  skill: 本来就没有")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="一键把 easyeda-impedance 接入 AI 客户端（WorkBuddy / Cursor / Claude Desktop）"
    )
    ap.add_argument("--dry-run", action="store_true", help="只显示将写入什么，不落盘")
    ap.add_argument("--check", action="store_true", help="检查安装状态并做 MCP 握手")
    ap.add_argument("--uninstall", action="store_true", help="只移除本工具")
    ap.add_argument("--no-skill", action="store_true", help="不安装 skill")
    ap.add_argument("--skill-dir", help="skill 安装目录（默认 ~/.workbuddy/skills）")
    args = ap.parse_args(argv)

    skill_dir = Path(args.skill_dir) if args.skill_dir else None

    if args.check:
        return run_check(skill_dir=skill_dir)
    if args.uninstall:
        return run_uninstall(skill_dir=skill_dir)
    return run_install(
        dry_run=args.dry_run,
        do_skill=not args.no_skill,
        skill_dir=skill_dir,
    )


if __name__ == "__main__":
    raise SystemExit(main())
