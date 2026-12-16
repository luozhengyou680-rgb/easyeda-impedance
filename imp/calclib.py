"""紧凑的确定性计算工具注册框架。

为什么需要这个框架
------------------
300 个计算类工具如果每个单独写 schema + 分发 if 分支，仓库会被模板代码淹没，
而且每加一个工具都要改三处（TOOLS 列表、_call_tool 分发、测试）。
这里让每个工具只声明一行：名字、说明、lambda、参数说明；
schema 自动从签名和参数规格生成，分发统一走 REG。

安全约定
--------
- 所有参数经 JSON 传入，函数只做纯计算，不读写文件/网络。
- 出错（除零、定义域外）直接抛 ValueError，MCP 层统一包成 isError 文本，
  不静默返回一个编出来的数。
- 返回标量时自动包成 {"result": ...}；返回 dict 则原样输出。
"""

from __future__ import annotations

import inspect
import json
from dataclasses import dataclass
from typing import Any, Callable

_UNSET = object()


# ---------------------------------------------------------------------------
# 参数描述辅助
# ---------------------------------------------------------------------------


def n(desc: str, default: Any = _UNSET) -> dict:
    """number 参数。"""
    d: dict[str, Any] = {"type": "number", "description": desc}
    if default is not _UNSET:
        d["default"] = default
    return d


def i(desc: str, default: Any = _UNSET) -> dict:
    """integer 参数。"""
    d: dict[str, Any] = {"type": "integer", "description": desc}
    if default is not _UNSET:
        d["default"] = default
    return d


def s(desc: str, default: Any = _UNSET, enum: list[str] | None = None) -> dict:
    """string 参数（可带 enum）。"""
    d: dict[str, Any] = {"type": "string", "description": desc}
    if enum is not None:
        d["enum"] = enum
    if default is not _UNSET:
        d["default"] = default
    return d


def b(desc: str, default: Any = _UNSET) -> dict:
    """boolean 参数。"""
    d: dict[str, Any] = {"type": "boolean", "description": desc}
    if default is not _UNSET:
        d["default"] = default
    return d


def an(desc: str, default: Any = _UNSET) -> dict:
    """数组 number 参数。"""
    d: dict[str, Any] = {"type": "array", "items": {"type": "number"}, "description": desc}
    if default is not _UNSET:
        d["default"] = default
    return d


_SPECIAL_KEYS = {"type", "description", "default", "enum", "items", "minimum", "maximum"}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    fn: Callable[..., Any]
    schema: dict
    sample: dict | None = None


REG: dict[str, Tool] = {}


def reg(name: str, description: str, fn: Callable[..., Any], *params: dict,
        sample: dict | None = None) -> Tool:
    """注册一个计算工具。位置参数与 fn 的形参一一对应。"""
    if name in REG:
        raise ValueError(f"工具重名: {name}")
    sig = inspect.signature(fn)
    pnames = list(sig.parameters)
    if len(pnames) != len(params):
        raise ValueError(
            f"{name}: 函数有 {len(pnames)} 个参数 ({pnames}), 但给了 {len(params)} 个参数说明"
        )
    props: dict[str, dict] = {}
    required: list[str] = []
    for pname, spec in zip(pnames, params):
        clean = {k: v for k, v in spec.items() if k in _SPECIAL_KEYS}
        props[pname] = clean
        if "default" not in clean:
            pd = sig.parameters[pname].default
            if pd is not inspect.Parameter.empty:
                clean["default"] = pd
            else:
                required.append(pname)
    schema = {"type": "object", "properties": props, "required": required}
    tool = Tool(name, description, fn, schema, sample)
    REG[name] = tool
    return tool


def mcp_tools() -> list[dict]:
    """转成 MCP tools/list 需要的结构。"""
    return [
        {"name": t.name, "description": t.description, "inputSchema": t.schema}
        for t in REG.values()
    ]


def _text(payload: Any) -> dict:
    return {
        "content": [
            {"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}
        ]
    }


def call_calc(name: str, args: dict) -> dict | None:
    """分发计算工具。未注册返回 None，由上层继续处理。"""
    if name not in REG:
        return None
    t = REG[name]
    allowed = t.schema["properties"]
    kwargs = {}
    for k, v in (args or {}).items():
        if k in allowed:
            if allowed[k].get("type") == "integer" and isinstance(v, float) and v.is_integer():
                v = int(v)
            kwargs[k] = v
    try:
        result = t.fn(**kwargs)
    except (ValueError, ZeroDivisionError, OverflowError, KeyError, TypeError) as exc:
        return {
            "content": [{"type": "text", "text": f"{name} 计算失败: {exc}"}],
            "isError": True,
        }
    payload = result if isinstance(result, dict) else {"result": result}
    return _text(payload)
