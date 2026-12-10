"""通过 GitHub REST API 同步本地提交到远端（当 git push 走不通时的备用通道）。

背景
----
本机网络环境里 `github.com:443` 不通（curl 返回 000 / CONNECT tunnel 502），
但 `api.github.com` 可用，所以 `git push` 恒失败。

本脚本不依赖两边提交历史是否对齐：它比较**本地 HEAD 的文件树**与**远端文件树**，
只推送有差异的文件，然后在远端生成一个新提交。因此即使远端被 API 改写过、
sha 与本地不同，也能继续工作。

用法：
    python scripts/push_via_api.py --dry-run    # 只列出差异
    python scripts/push_via_api.py              # 实际推送

注意：本地与远端的 commit sha 会因此不一致（内容相同、sha 不同）。
真正联网后建议用 `git fetch` + `git reset --hard origin/main` 对齐一次。
"""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.github.com"


def token() -> str:
    cred = Path.home() / ".git-credentials"
    if not cred.exists():
        sys.exit("找不到 ~/.git-credentials，无法取 token")
    for line in cred.read_text(encoding="utf-8").splitlines():
        if "github.com" in line and "@" in line:
            return line.split("//", 1)[1].split("@", 1)[0].split(":", 1)[1]
    sys.exit("凭据里没有 github.com 条目")


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout


def git_bytes(path: str) -> bytes:
    """取 git 对象里的原始字节。

    不能直接读工作区文件：Windows 下 checkout 会把 LF 转成 CRLF，
    读上来的字节和 blob 内容不一致，推送后 blob sha 与 git 记录不符。
    """
    return subprocess.run(
        ["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True, check=True
    ).stdout


def api(method: str, path: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        API + path,
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {token()}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "easyeda-impedance-push",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read().decode("utf-8")
    return json.loads(raw) if raw else {}


def local_tree() -> dict[str, tuple[str, str]]:
    """返回 {path: (mode, blob_sha)}。"""
    out = git("-c", "core.quotepath=false", "ls-tree", "-r", "HEAD")
    result = {}
    for line in out.splitlines():
        meta, path = line.split("\t", 1)
        mode, _type, sha = meta.split()
        result[path] = (mode, sha)
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--message", default=None, help="提交信息，默认取本地 HEAD 的信息")
    args = ap.parse_args()

    remote_url = git("remote", "get-url", "origin").strip()
    slug = remote_url.rstrip("/").split("github.com", 1)[1].lstrip(":").lstrip("/")
    owner, repo = slug.replace(".git", "").split("/", 1)

    ref = api("GET", f"/repos/{owner}/{repo}/git/ref/heads/main")
    remote_sha = ref["object"]["sha"]
    remote_commit = api("GET", f"/repos/{owner}/{repo}/git/commits/{remote_sha}")
    remote_tree_sha = remote_commit["tree"]["sha"]
    remote_tree = api("GET", f"/repos/{owner}/{repo}/git/trees/{remote_tree_sha}?recursive=1")

    remote_files = {
        t["path"]: t["sha"] for t in remote_tree.get("tree", []) if t["type"] == "blob"
    }
    local = local_tree()

    added = [p for p in local if p not in remote_files]
    modified = [p for p in local if p in remote_files and local[p][1] != remote_files[p]]
    deleted = [p for p in remote_files if p not in local]

    print(f"远端 main {remote_sha[:12]} / 本地 HEAD {git('rev-parse', 'HEAD').strip()[:12]}")
    print(f"新增 {len(added)} / 修改 {len(modified)} / 删除 {len(deleted)}")
    for p in added:
        print(f"  A  {p}")
    for p in modified:
        print(f"  M  {p}")
    for p in deleted:
        print(f"  D  {p}")

    if not (added or modified or deleted):
        print("远端已与本地文件树一致，无需推送。")
        return 0

    if args.dry_run:
        print("--dry-run，未实际推送。")
        return 0

    entries: list[dict] = []
    for path in added + modified:
        content = git_bytes(path)
        blob = api(
            "POST",
            f"/repos/{owner}/{repo}/git/blobs",
            {"content": base64.b64encode(content).decode("ascii"), "encoding": "base64"},
        )
        entries.append(
            {"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]}
        )
    for path in deleted:
        entries.append({"path": path, "mode": "100644", "type": "blob", "sha": None})

    tree = api(
        "POST",
        f"/repos/{owner}/{repo}/git/trees",
        {"base_tree": remote_tree_sha, "tree": entries},
    )

    message = args.message or git("log", "-1", "--pretty=%B").strip()
    commit = api(
        "POST",
        f"/repos/{owner}/{repo}/git/commits",
        {"message": message, "tree": tree["sha"], "parents": [remote_sha]},
    )
    api(
        "PATCH",
        f"/repos/{owner}/{repo}/git/refs/heads/main",
        {"sha": commit["sha"], "force": False},
    )
    print(f"\n推送完成：{commit['sha'][:12]}")
    print(f"https://github.com/{owner}/{repo}/commit/{commit['sha']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
