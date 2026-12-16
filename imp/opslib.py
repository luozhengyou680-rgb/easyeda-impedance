"""EDA 实际操作工具框架：把 AI 的工具调用变成嘉立创EDA 里真实执行的 JS。

和 calc_* 算式的区别
--------------------
300 个计算器是纯函数，不碰编辑器；这里 300 个 `act_*` 是**动作**：
通过 easyeda-api 桥接（HTTP 49620–49629）向运行中的嘉立创EDA 发送
`async function(eda){ ... }` 并在编辑器里真正创建/修改/删除/选择/导出。

安全与失败语义
--------------
- 桥没起/EDA 未连接/编辑器报错：返回 isError + 可操作的中文提示，不静默假成功。
- 破坏性动作（删除、清除布线、自动布线、导入变更）的说明里写明后果。
- 所有图层参数用枚举名（EPCB_LayerId.TOP 等），不传裸数字。
- 创建类返回新对象的 primitiveId；修改类返回 {ok, primitiveId}；查询类返回纯 JSON。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from .eda import EdaBridge, EdaCallError, EdaUnavailable

_SPECIAL_KEYS = {"type", "description", "default", "enum", "items"}

# EPCB_LayerId 成员白名单（来自 easyeda-api references/enums/EPCB_LayerId.md）
LAYER_NAMES = [
    "TOP", "BOTTOM", "INNER_1", "INNER_2", "INNER_3", "INNER_4", "INNER_5", "INNER_6",
    "TOP_SILKSCREEN", "BOTTOM_SILKSCREEN", "TOP_SOLDER_MASK", "BOTTOM_SOLDER_MASK",
    "TOP_PASTE_MASK", "BOTTOM_PASTE_MASK", "TOP_ASSEMBLY", "BOTTOM_ASSEMBLY",
    "BOARD_OUTLINE", "DOCUMENT", "MECHANICAL", "MULTI", "HOLE",
]
_COMMON_LAYERS = ["TOP", "BOTTOM", "INNER_1", "INNER_2", "INNER_3", "INNER_4",
                  "TOP_SILKSCREEN", "BOTTOM_SILKSCREEN", "TOP_SOLDER_MASK",
                  "BOTTOM_SOLDER_MASK", "BOARD_OUTLINE", "DOCUMENT", "MECHANICAL"]


def lit(v: Any) -> str:
    """Python 值 → JS 字面量。"""
    return json.dumps(v, ensure_ascii=False)


def layer(v: str) -> str:
    """图层名 → EPCB_LayerId.<NAME>。拦截不在白名单里的猜测。"""
    if v not in LAYER_NAMES:
        raise ValueError(f"未知图层 {v!r}，可选：{', '.join(_COMMON_LAYERS)}")
    return f"EPCB_LayerId.{v}"


# 参数构造（点 7 个星期的 schema 样式，与 calclib 一致）


def pn(desc, default="__none__"):
    d = {"type": "number", "description": desc}
    if default != "__none__":
        d["default"] = default
    return d


def pi(desc, default="__none__"):
    d = {"type": "integer", "description": desc}
    if default != "__none__":
        d["default"] = default
    return d


def ps(desc, default="__none__", enum=None):
    d: dict[str, Any] = {"type": "string", "description": desc}
    if enum:
        d["enum"] = enum
    if default != "__none__":
        d["default"] = default
    return d


def pb(desc, default="__none__"):
    d = {"type": "boolean", "description": desc}
    if default != "__none__":
        d["default"] = default
    return d


def pa(desc, default="__none__"):
    d = {"type": "array", "items": {"type": "number"}, "description": desc}
    if default != "__none__":
        d["default"] = default
    return d


def pas(desc, default="__none__"):
    d = {"type": "array", "items": {"type": "string"}, "description": desc}
    if default != "__none__":
        d["default"] = default
    return d


def pl(desc="图层", default="TOP"):
    return ps(desc, default, enum=_COMMON_LAYERS)


@dataclass
class Op:
    name: str
    desc: str
    fn: Callable[[dict], str]
    schema: dict
    mutating: bool = True


OPS: dict[str, Op] = {}


def op(name: str, desc: str, params: dict[str, dict] | None = None,
       mutating: bool = True) -> Callable[[Callable[[dict], str]], Callable[[dict], str]]:
    """注册一个操作。被装饰函数返回要发给 EDA 的 JS 函数体（含 return）。"""
    def deco(fn: Callable[[dict], str]) -> Callable[[dict], str]:
        if name in OPS:
            raise ValueError(f"操作重名: {name}")
        ps_ = params or {}
        required = [k for k, v in ps_.items() if "default" not in v]
        schema = {"type": "object", "properties": ps_, "required": required}
        OPS[name] = Op(name, desc, fn, schema, mutating)
        return fn
    return deco


def resolve_args(schema: dict, args: dict | None) -> dict:
    out = dict(args or {})
    for k, p in schema["properties"].items():
        if k not in out:
            if "default" in p:
                out[k] = p["default"]
            elif "enum" in p:
                out[k] = p["enum"][0]
            else:
                t = p["type"]
                out[k] = 0.0 if t == "number" else 0 if t == "integer" else (
                    False if t == "boolean" else ([] if t == "array" else "x"))
    return out


def mcp_tools() -> list[dict]:
    return [{"name": o.name, "description": o.desc, "inputSchema": o.schema}
            for o in OPS.values()]


def _text(payload: Any) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}]}


def call_op(name: str, args: dict | None, *, port: int | None = None,
            bridge: EdaBridge | None = None) -> dict | None:
    """执行一个操作。未注册返回 None。"""
    o = OPS.get(name)
    if o is None:
        return None
    a = resolve_args(o.schema, args)
    try:
        js = o.fn(a)
    except (ValueError, KeyError, TypeError) as exc:
        return {"content": [{"type": "text", "text": f"{name} 参数错误: {exc}"}], "isError": True}
    try:
        b = bridge if bridge is not None else (EdaBridge(port=port) if port is not None else EdaBridge())
        res = b.execute(js)
    except EdaUnavailable as exc:
        return {"content": [{"type": "text", "text": f"{name} 无法执行：{exc}"}], "isError": True}
    except EdaCallError as exc:
        return {"content": [{"type": "text", "text": f"{name} 在 EDA 内执行失败：{exc}"}], "isError": True}
    return _text({"ok": True, "action": name, "result": res})


# 常用 JS 片段
def js_create(expr: str) -> str:
    return (
        "const o = await " + expr + ";"
        "let pid = null;"
        "try { pid = o && o.getState_PrimitiveId ? o.getState_PrimitiveId() : (o && o.primitiveId) || null; } catch (e) {}"
        "return { id: pid, created: !!o };"
    )


def js_modify(api: str, prop: str, value_js: str) -> str:
    return (
        "const id = ARGS.id;"
        f"const r = await eda.{api}.modify(id, {{ {prop}: {value_js} }});"
        "return { ok: !!r, primitiveId: id };"
    )
