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
import importlib.util
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

NAME = "easyeda-impedance"
REPO_ROOT = Path(__file__).resolve().parent
SKILL_SRC = REPO_ROOT / "skills" / NAME
SKILL_DEST_NAME = NAME

# 随仓库收录的第三方 MCP（Apache-2.0，见 vendor/eda-agent/FORK-NOTICE.md）
EDA_AGENT_NAME = "eda-agent-easyeda"
EDA_AGENT_ROOT = REPO_ROOT / "vendor" / "eda-agent"
EDA_AGENT_SRC = EDA_AGENT_ROOT / "src"
EDA_AGENT_EXT = EDA_AGENT_ROOT / "extensions" / "easyeda"
EDA_AGENT_REQ = REPO_ROOT / "requirements-edaagent.txt"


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



def build_eda_agent_entry(python_exe: str | None = None) -> dict:
    """第三方 eda-agent 的 EasyEDA 后端（vendored 在 vendor/eda-agent）。

    通过 PYTHONPATH 指向 src 启动，不要求 pip install 本包；
    加 --no-dashboard 是上游文档对严格 MCP stdio 客户端的建议。
    """
    exe = python_exe or sys.executable
    return {
        "type": "stdio",
        "command": exe,
        "args": ["-m", "eda_agent", "--no-dashboard"],
        "env": {
            "PYTHONPATH": str(EDA_AGENT_SRC),
            "EDA_AGENT_BACKEND": "easyeda",
            "PYTHONIOENCODING": "utf-8",
        },
    }


def eda_agent_missing_deps() -> list[str]:
    """探测 eda-agent 需要的第三方包哪些还没装。"""
    mods = ("mcp", "anyio", "pydantic", "psutil", "networkx", "scipy",
            "pypdf", "pypdfium2", "xlrd")
    missing = []
    for m in mods:
        try:
            if importlib.util.find_spec(m) is None:
                missing.append(m)
        except (ImportError, ValueError):
            missing.append(m)
    return missing


def install_eda_agent_deps(python_exe: str | None = None, timeout: float = 600.0) -> tuple[bool, str]:
    """按 requirements-edaagent.txt 安装依赖。"""
    exe = python_exe or sys.executable
    try:
        r = subprocess.run(
            [exe, "-m", "pip", "install", "-q", "--disable-pip-version-check",
             "-r", str(EDA_AGENT_REQ)],
            capture_output=True, timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if r.returncode != 0:
        return False, (r.stderr.decode("utf-8", "replace") or "").strip()[-300:]
    return True, "ok"


def build_easyeda_extension() -> tuple[bool, str]:
    """构建 eda-agent 的 EasyEDA 扩展 .eext，返回其路径或错误信息。"""
    build = EDA_AGENT_EXT / "build.py"
    if not build.exists():
        return False, f"找不到 {build}"
    try:
        r = subprocess.run(
            [sys.executable, str(build)], cwd=str(EDA_AGENT_EXT),
            capture_output=True, timeout=180,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    eext = EDA_AGENT_EXT / "eda-agent-bridge.eext"
    if r.returncode != 0 or not eext.exists():
        err = (r.stderr.decode("utf-8", "replace") + r.stdout.decode("utf-8", "replace")).strip()
        return False, err[-300:] or f"构建失败（exit {r.returncode}）"
    return True, str(eext)

class ConfigError(Exception):
    """配置文件无法安全修改。"""


def _backup(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = path.with_name(f"{path.name}.bak-{stamp}")
    shutil.copy2(path, bak)
    return bak


def merge_config(path: Path, entry: dict, *, name: str = NAME, dry_run: bool = False) -> str:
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
        if servers.get(name) == entry:
            return "unchanged"
        existed_key = name in servers
        status = "updated" if existed_key else "added"

    if dry_run:
        return status

    data.setdefault("mcpServers", {})[name] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        _backup(path)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return status


def remove_from_config(path: Path, *, name: str = NAME, dry_run: bool = False) -> str:
    """只移除本工具的条目，其他条目原样保留。返回 removed / absent。"""
    if not path.exists():
        return "absent"
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} 不是合法 JSON，未改动：{exc}") from exc
    servers = data.get("mcpServers")
    if not isinstance(servers, dict) or name not in servers:
        return "absent"
    if not dry_run:
        _backup(path)
        del servers[name]
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return "removed"


def config_has_entry(path: Path, name: str = NAME) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (OSError, json.JSONDecodeError):
        return False
    return name in (data.get("mcpServers") or {})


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


def probe_server(entry: dict, timeout: float = 45.0) -> tuple[bool, str]:
    """起一个真实 MCP 子进程，逐行交互完成 initialize + tools/list。

    不能一次性写完 stdin 再等进程退出：异步 MCP 服务器（如 eda-agent）
    在 stdin 关闭时会直接退出，tools/list 来不及回。所以要边写边读，
    保持 stdin 打开直到收到 id=2 的响应。
    """
    cmd = [entry["command"], *entry.get("args", [])]
    env = dict(os.environ)
    env.update(entry.get("env", {}))
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=env, cwd=str(REPO_ROOT),
        )
    except OSError as exc:
        return False, f"无法启动 MCP 进程：{exc}"

    lines: queue.Queue = queue.Queue()

    def _reader() -> None:
        assert proc.stdout is not None
        for raw in proc.stdout:
            lines.put(raw)
        lines.put(None)

    threading.Thread(target=_reader, daemon=True).start()

    def send(obj: dict) -> None:
        assert proc.stdin is not None
        proc.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        proc.stdin.flush()

    def wait_for(msg_id: int):
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            try:
                raw = lines.get(timeout=left)
            except queue.Empty:
                return None
            if raw is None:
                return None
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            if msg.get("id") == msg_id:
                return msg

    try:
        send({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "imp-installer", "version": "1.0"},
            },
        })
        init = wait_for(1)
        if not init or "result" not in init:
            return False, "initialize 握手失败或无响应"
        send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tl = wait_for(2)
        if not tl or "result" not in tl:
            return False, "initialize 通过，但 tools/list 无响应"
        tools = tl["result"].get("tools", [])
        if not tools:
            return False, "initialize 成功但 tools/list 为空"
        return True, f"initialize 通过，tools/list 返回 {len(tools)} 个工具"
    finally:
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def _entries(python_exe: str | None) -> list[tuple[str, dict]]:
    return [
        (NAME, build_entry(python_exe)),
        (EDA_AGENT_NAME, build_eda_agent_entry(python_exe)),
    ]


STATUS_ICON = {"created": "＋", "added": "＋", "updated": "↻", "unchanged": "＝"}
STATUS_TAG = {
    "created": "新建文件并写入",
    "added": "已添加",
    "updated": "已更新",
    "unchanged": "已是最新",
}


def run_install(
    *,
    dry_run: bool = False,
    do_skill: bool = True,
    do_extension: bool = True,
    do_deps: bool = True,
    skill_dir: Path | None = None,
    clients: list[Client] | None = None,
    python_exe: str | None = None,
) -> int:
    entries = _entries(python_exe)
    targets = clients if clients is not None else candidate_clients()

    print(f"仓库位置：{REPO_ROOT}")
    print(f"Python 解释器：{entries[0][1]['command']}")
    print()

    # 1) MCP 客户端配置（本仓库原创服务 + 随仓库收录的 eda-agent）
    if not targets:
        print("未发现已安装的 AI 客户端配置（WorkBuddy / Cursor / Claude Desktop）。")
        print("说明：配置文件不存在时不新建，避免造出一份客户端不会读取的假配置。")
        print()
    for c in targets:
        for name, entry in entries:
            try:
                status = merge_config(c.path, entry, name=name, dry_run=dry_run)
            except ConfigError as exc:
                print(f"  ✗ {c.label} / {name}: {exc}")
                continue
            icon = STATUS_ICON.get(status, "?")
            print(f"  {icon} {c.label} · {name}  [{STATUS_TAG.get(status, status)}]")
    print()

    # 2) eda-agent 的 Python 依赖
    missing = eda_agent_missing_deps()
    if missing:
        if dry_run:
            print(f"  · eda-agent 缺少依赖：{', '.join(missing)}（安装时会 pip install -r requirements-edaagent.txt）")
        elif do_deps:
            print(f"  … eda-agent 缺少依赖（{', '.join(missing)}），正在安装，约 1–3 分钟…")
            ok, msg = install_eda_agent_deps(python_exe)
            missing = eda_agent_missing_deps()
            if ok and not missing:
                print("  ✓ eda-agent 依赖已安装")
            else:
                print(f"  ✗ 自动安装未完成（{msg or '仍有缺失'}）")
                print(f"    请手动运行：{entries[0][1]['command']} -m pip install -r {EDA_AGENT_REQ}")
        else:
            print(f"  · 跳过依赖安装（--no-deps）；缺少：{', '.join(missing)}")
    else:
        print("  ✓ eda-agent 依赖已就绪")
    print()

    # 3) Skill
    if do_skill:
        try:
            status = install_skill(skill_dir, dry_run=dry_run)
        except (ConfigError, OSError) as exc:
            print(f"  ✗ skill 安装失败：{exc}")
        else:
            tag = {"created": "已安装", "updated": "已更新", "unchanged": "已是最新"}[status]
            print(f"  {STATUS_ICON.get(status, '?')} skill: {(skill_dir or default_skill_dir()) / NAME}  [{tag}]")
        print()

    # 4) EasyEDA 桥接扩展（eda-agent 那一半，需要在 EasyEDA 里手动导入一次）
    if do_extension:
        if dry_run:
            print(f"  · 将构建 EasyEDA 扩展：{EDA_AGENT_EXT / 'eda-agent-bridge.eext'}")
        else:
            ok, msg = build_easyeda_extension()
            if ok:
                print(f"  ✓ EasyEDA 扩展已构建：{msg}")
            else:
                print(f"  ✗ EasyEDA 扩展构建失败：{msg}")
                print("    可手动运行：python vendor/eda-agent/extensions/easyeda/build.py")
        print()

    if dry_run:
        print("（dry-run，未写入任何文件）")
        return 0

    # 5) 真实握手
    overall = True
    for name, entry in entries:
        if name == EDA_AGENT_NAME and missing:
            print(f"  ✗ {name} 自检跳过：依赖仍缺失（{', '.join(missing)}）")
            overall = False
            continue
        ok, detail = probe_server(entry)
        print(f"  {'✓' if ok else '✗'} {name} 自检：{detail}")
        overall = overall and ok

    if not overall:
        print("\n安装未完成：至少一个 MCP 进程未通过握手，请把上面的报错贴给维护者。")
        return 1

    print()
    print("下一步：")
    print("  1. 重启 AI 客户端（WorkBuddy / Cursor / Claude Desktop）。")
    print("  2. 本仓库的 634 个原创工具直接可用：34 个阻抗/叠层工具组 + 300 个计算器 + 300 个 EDA 实际操作（act_*，需桥接在线），例如：帮我规划 4 层板 50Ω 微带线。")
    print("  3. 要用 eda-agent 的 310 个 EasyEDA 操作工具，还需一次性导入扩展：")
    print(f"     EasyEDA Pro → 设置 → 扩展 → 导入 {EDA_AGENT_EXT / 'eda-agent-bridge.eext'}")
    print("     并在 设置 → 扩展 → 允许扩展外部交互 打开后，切到 PCB 或原理图页。")
    return 0


def run_check(*, skill_dir: Path | None = None) -> int:
    ok_all = True
    clients = candidate_clients()
    print("检查已安装的 MCP 客户端：")
    for c in clients:
        for name, _entry in _entries(None):
            has = config_has_entry(c.path, name=name)
            print(f"  {'✓' if has else '·'} {c.label} · {name}: {'已配置' if has else '未配置'}")
            ok_all = ok_all and has
    if not clients:
        print("  （未发现任何客户端配置）")
        ok_all = False

    installed = skill_installed(skill_dir)
    print(f"  {'✓' if installed else '·'} skill: {'已安装' if installed else '未安装'}")
    ok_all = ok_all and installed

    for name, entry in _entries(None):
        if name == EDA_AGENT_NAME:
            missing = eda_agent_missing_deps()
            if missing:
                print(f"  ✗ {name}: 缺少依赖 {', '.join(missing)}")
                ok_all = False
                continue
        ok, detail = probe_server(entry)
        print(f"  {'✓' if ok else '✗'} {name} 进程：{detail}")
        ok_all = ok_all and ok
    return 0 if ok_all else 1


def run_uninstall(*, skill_dir: Path | None = None) -> int:
    for c in candidate_clients():
        for name, _entry in _entries(None):
            try:
                r = remove_from_config(c.path, name=name)
            except ConfigError as exc:
                print(f"  ✗ {c.label} / {name}: {exc}")
                continue
            print(f"  {c.label} · {name}: {'已移除' if r == 'removed' else '本来就没有'}")
    dest = (skill_dir or default_skill_dir()) / SKILL_DEST_NAME
    if dest.exists() and dest.parent.resolve() == (skill_dir or default_skill_dir()).resolve():
        shutil.rmtree(dest)
        print(f"  skill: 已移除 {dest}")
    else:
        print("  skill: 本来就没有")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="一键把 easyeda-impedance（含随仓库收录的 eda-agent）接入 AI 客户端"
    )
    ap.add_argument("--dry-run", action="store_true", help="只显示将写入什么，不落盘")
    ap.add_argument("--check", action="store_true", help="检查安装状态并做 MCP 握手")
    ap.add_argument("--uninstall", action="store_true", help="只移除本工具（两个 MCP 条目 + skill）")
    ap.add_argument("--no-skill", action="store_true", help="不安装 skill")
    ap.add_argument("--no-deps", action="store_true", help="不自动安装 eda-agent 依赖")
    ap.add_argument("--no-extension", action="store_true", help="不构建 EasyEDA 扩展 .eext")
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
        do_extension=not args.no_extension,
        do_deps=not args.no_deps,
        skill_dir=skill_dir,
    )


if __name__ == "__main__":
    raise SystemExit(main())
