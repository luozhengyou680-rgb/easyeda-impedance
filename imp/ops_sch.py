"""嘉立创EDA 原理图实际操作（act_sch_*）：创建/修改/异步改属性/查询/删除/选择。"""

from __future__ import annotations

import re

from .opslib import OPS, js_create, lit, op, pas, pb, pn, ps


def _camel(p: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in p.split("_"))


def _snake(p: str) -> str:
    return "".join("_" + c.lower() if c.isupper() else c for c in p).lstrip("_")


# ===========================================================================
# 1) 原理图创建
# ===========================================================================

@op("act_sch_add_wire", "画一段导线（sch_PrimitiveWire.create）。坐标单位 0.01inch（10mil）。",
    {"x1": pn("起点 X", 0.0), "y1": pn("起点 Y", 0.0), "x2": pn("终点 X", 100.0), "y2": pn("终点 Y", 0.0),
     "net": ps("网络名", "NET1")})
def _(a):
    return js_create(f"eda.sch_PrimitiveWire.create([{a['x1']}, {a['y1']}, {a['x2']}, {a['y2']}], {lit(a['net'])})")


@op("act_sch_add_polyline_wire", "画折线导线（sch_PrimitiveWire.create，多段坐标）。",
    {"points": ps("逗号分隔坐标，如 '0,0,100,0,100,100'", "0,0,100,0,100,100"), "net": ps("网络名", "NET1")})
def _(a):
    try:
        nums = [float(x) for x in str(a["points"]).replace(" ", "").split(",") if x != ""]
    except ValueError as exc:
        raise ValueError("points 必须是数字逗号分隔") from exc
    if len(nums) < 4 or len(nums) % 2:
        raise ValueError("points 至少 2 个点（4 个数）且为偶数个")
    return js_create(f"eda.sch_PrimitiveWire.create({lit(nums)}, {lit(a['net'])})")


@op("act_sch_add_bus", "画总线（sch_PrimitiveBus.create）。",
    {"bus": ps("总线名", "DATA"), "points": ps("逗号分隔坐标", "0,0,300,0")})
def _(a):
    nums = [float(x) for x in str(a["points"]).replace(" ", "").split(",") if x != ""]
    if len(nums) < 4 or len(nums) % 2:
        raise ValueError("points 至少 2 个点（4 个数）")
    return js_create(f"eda.sch_PrimitiveBus.create({lit(a['bus'])}, {lit(nums)})")


@op("act_sch_add_text", "放置原理图文本（sch_PrimitiveText.create）。",
    {"x": pn("X", 0.0), "y": pn("Y", 0.0), "content": ps("文本", "NOTE"), "rotation": pn("旋转角", 0.0),
     "font_size": pn("字号", 8.0)})
def _(a):
    return js_create(f"eda.sch_PrimitiveText.create({a['x']}, {a['y']}, {lit(a['content'])}, {a['rotation']}, undefined, undefined, {a['font_size']})")


@op("act_sch_add_rectangle", "画原理图矩形（sch_PrimitiveRectangle.create）。",
    {"x": pn("左上 X", 0.0), "y": pn("左上 Y", 0.0), "width": pn("宽", 100.0), "height": pn("高", 80.0),
     "radius": pn("圆角半径", 0.0), "rotation": pn("旋转角", 0.0)})
def _(a):
    return js_create(f"eda.sch_PrimitiveRectangle.create({a['x']}, {a['y']}, {a['width']}, {a['height']}, {a['radius']}, {a['rotation']})")


@op("act_sch_add_circle", "画原理图圆（sch_PrimitiveCircle.create）。",
    {"cx": pn("圆心 X", 0.0), "cy": pn("圆心 Y", 0.0), "radius": pn("半径", 50.0)})
def _(a):
    return js_create(f"eda.sch_PrimitiveCircle.create({a['cx']}, {a['cy']}, {a['radius']})")


@op("act_sch_add_arc", "画原理图圆弧（sch_PrimitiveArc.create）。",
    {"x1": pn("起点 X", 0.0), "y1": pn("起点 Y", 0.0), "rx": pn("参考点 X", 50.0), "ry": pn("参考点 Y", 0.0),
     "x2": pn("终点 X", 100.0), "y2": pn("终点 Y", 50.0)})
def _(a):
    return js_create(f"eda.sch_PrimitiveArc.create({a['x1']}, {a['y1']}, {a['rx']}, {a['ry']}, {a['x2']}, {a['y2']})")


@op("act_sch_add_component", "在原理图放置器件（sch_PrimitiveComponent.create）。",
    {"lib": ps("libraryUuid", "demo-lib"), "uuid": ps("器件 uuid", "demo-device"),
     "x": pn("X", 100.0), "y": pn("Y", 100.0), "rotation": pn("旋转角", 0.0), "mirror": pb("镜像", False)})
def _(a):
    return ("const o = await eda.sch_PrimitiveComponent.create({libraryUuid:" + lit(a["lib"]) + ", uuid:" + lit(a["uuid"]) + "}, "
            f"{a['x']}, {a['y']}, '', {a['rotation']}, {str(a['mirror']).lower()});"
            " let id=null; try { id = o && o.getState_PrimitiveId ? o.getState_PrimitiveId() : null; } catch(e){}"
            " return { id: id, created: !!o };")


@op("act_sch_add_pin", "放置原理图引脚（sch_PrimitivePin.create）。",
    {"x": pn("X", 0.0), "y": pn("Y", 0.0), "pin_number": ps("引脚号", "1"), "pin_name": ps("引脚名", "IN"),
     "rotation": pn("旋转角", 0.0), "length": pn("引脚长度", 10.0)})
def _(a):
    return js_create(f"eda.sch_PrimitivePin.create({a['x']}, {a['y']}, {lit(a['pin_number'])}, {lit(a['pin_name'])}, {a['rotation']}, {a['length']})")


@op("act_sch_add_net_flag", "放置网络标志/电源地符号（createNetFlag）。",
    {"kind": ps("类型", "Power", enum=["Power", "Ground", "AnalogGround", "ProtectGround"]),
     "net": ps("网络名", "VCC"), "x": pn("X", 0.0), "y": pn("Y", 0.0), "rotation": pn("旋转角", 0.0)})
def _(a):
    return js_create(f"eda.sch_PrimitiveComponent.createNetFlag({lit(a['kind'])}, {lit(a['net'])}, {a['x']}, {a['y']}, {a['rotation']})")


@op("act_sch_add_net_port", "放置网络端口（createNetPort）。",
    {"direction": ps("方向", "BI", enum=["IN", "OUT", "BI"]), "net": ps("网络名", "SIG"),
     "x": pn("X", 0.0), "y": pn("Y", 0.0), "rotation": pn("旋转角", 0.0)})
def _(a):
    return js_create(f"eda.sch_PrimitiveComponent.createNetPort({lit(a['direction'])}, {lit(a['net'])}, {a['x']}, {a['y']}, {a['rotation']})")


@op("act_sch_add_short_flag", "放置短接标志（createShortCircuitFlag）。",
    {"x": pn("X", 0.0), "y": pn("Y", 0.0)})
def _(a):
    return js_create(f"eda.sch_PrimitiveComponent.createShortCircuitFlag({a['x']}, {a['y']})")


# ===========================================================================
# 2) 原理图图元属性修改（modify）：
#    wire3 + text10 + rect9 + circle6 + arc8 + bus3 + pin4 = 43
# ===========================================================================

_SCH_SETTERS = {
    "sch_wire": ("sch_PrimitiveWire", "导线", [
        ("net", "str", "网络名"), ("lineWidth", "num", "线宽"), ("color", "str", "颜色（如 #ff0000，可空）")]),
    "sch_text": ("sch_PrimitiveText", "文本", [
        ("x", "num", "X"), ("y", "num", "Y"), ("content", "str", "内容"), ("rotation", "num", "旋转角"),
        ("textColor", "str", "文字颜色"), ("fontName", "str", "字体"), ("fontSize", "num", "字号"),
        ("bold", "bool", "加粗"), ("italic", "bool", "斜体"), ("underLine", "bool", "下划线")]),
    "sch_rectangle": ("sch_PrimitiveRectangle", "矩形", [
        ("topLeftX", "num", "左上 X"), ("topLeftY", "num", "左上 Y"), ("width", "num", "宽"), ("height", "num", "高"),
        ("cornerRadius", "num", "圆角"), ("rotation", "num", "旋转角"), ("color", "str", "线色"),
        ("fillColor", "str", "填充色"), ("lineWidth", "num", "线宽")]),
    "sch_circle": ("sch_PrimitiveCircle", "圆", [
        ("centerX", "num", "圆心 X"), ("centerY", "num", "圆心 Y"), ("radius", "num", "半径"),
        ("color", "str", "线色"), ("fillColor", "str", "填充色"), ("lineWidth", "num", "线宽")]),
    "sch_arc": ("sch_PrimitiveArc", "圆弧", [
        ("startX", "num", "起点 X"), ("startY", "num", "起点 Y"), ("referenceX", "num", "参考点 X"),
        ("referenceY", "num", "参考点 Y"), ("endX", "num", "终点 X"), ("endY", "num", "终点 Y"),
        ("color", "str", "线色"), ("lineWidth", "num", "线宽")]),
    "sch_bus": ("sch_PrimitiveBus", "总线", [
        ("busName", "str", "总线名"), ("lineWidth", "num", "线宽"), ("color", "str", "颜色")]),
    "sch_pin": ("sch_PrimitivePin", "引脚", [
        ("pinNumber", "str", "引脚号"), ("pinName", "str", "引脚名"), ("rotation", "num", "旋转角"),
        ("pinLength", "num", "引脚长度")]),
}


def _make_sch_setter(target, api, label, prop, kind, desc):
    name = f"act_{target}_set_{_snake(prop)}"
    if kind == "num":
        param = pn(desc, 1.0)
    elif kind == "bool":
        param = pb(desc, False)
    else:
        param = ps(desc, "X")

    @op(name, f"修改{label}的 {prop}（{api}.modify）。", {"id": ps("primitiveId", "demo-id"), "value": param})
    def _fn(a, api=api, prop=prop, kind=kind):
        v = str(a["value"]).lower() if kind == "bool" else (str(a["value"]) if kind == "num" else lit(a["value"]))
        return (f"const id = {lit(a['id'])};"
                f" const r = await eda.{api}.modify(id, {{ {prop}: {v} }});"
                f" return {{ ok: !!r, primitiveId: id }};")
    return _fn


for _t, (_api, _label, _props) in _SCH_SETTERS.items():
    for _p, _k, _d in _props:
        _make_sch_setter(_t, _api, _label, _p, _k, _d)


# ===========================================================================
# 3) 原理图器件（sch_PrimitiveComponent）异步修改：10 个
# ===========================================================================

_SCH_COMP_PROPS = [
    ("x", "X"), ("y", "Y"), ("rotation", "旋转角"), ("mirror", "镜像"),
    ("designator", "位号"), ("name", "名称"), ("manufacturer", "制造商"),
    ("manufacturerId", "制造商料号"), ("supplier", "供应商"), ("supplierId", "供应商料号"),
]

for _prop, _desc in _SCH_COMP_PROPS:
    _is_bool = _prop == "mirror"
    _param = pb(_desc, False) if _is_bool else (pn(_desc, 1.0) if _prop in ("x", "y", "rotation") else ps(_desc, "U1"))

    @op(f"act_sch_component_set_{_snake(_prop)}",
        f"修改原理图器件的 {_prop}（sch_PrimitiveComponent.get → toAsync → setState_{_camel(_prop)} → done）。",
        {"id": ps("器件 primitiveId", "demo-id"), "value": _param})
    def _set(a, prop=_prop, is_bool=_is_bool):
        meth = "setState_" + _camel(prop)
        v = str(a["value"]).lower() if is_bool else (str(a["value"]) if prop in ("x", "y", "rotation") else lit(a["value"]))
        return ("const id = " + lit(a["id"]) + ";"
                " const o = await eda.sch_PrimitiveComponent.get(id);"
                " if (!o) return { ok:false, reason:'未找到器件', primitiveId:id };"
                " const a = o.toAsync();"
                f" a.{meth}({v}); a.done();"
                " return { ok:true, primitiveId:id };")


# ===========================================================================
# 4) 查询 / 删除 / 选择（8 类 ×(get_prop + get_all_ids)=16；delete 8；选择 4 = 28）
# ===========================================================================

_SCH_GETTERS = {
    "sch_wire": ("sch_PrimitiveWire", "导线", {"net": "getState_Net", "lineWidth": "getState_LineWidth", "color": "getState_Color"}),
    "sch_text": ("sch_PrimitiveText", "文本", {"x": "getState_X", "y": "getState_Y", "content": "getState_Content", "fontSize": "getState_FontSize"}),
    "sch_rectangle": ("sch_PrimitiveRectangle", "矩形", {"topLeftX": "getState_TopLeftX", "topLeftY": "getState_TopLeftY", "width": "getState_Width", "height": "getState_Height"}),
    "sch_circle": ("sch_PrimitiveCircle", "圆", {"centerX": "getState_CenterX", "centerY": "getState_CenterY", "radius": "getState_Radius"}),
    "sch_arc": ("sch_PrimitiveArc", "圆弧", {"startX": "getState_StartX", "startY": "getState_StartY", "endX": "getState_EndX", "endY": "getState_EndY"}),
    "sch_bus": ("sch_PrimitiveBus", "总线", {"busName": "getState_BusName", "lineWidth": "getState_LineWidth"}),
    "sch_component": ("sch_PrimitiveComponent", "器件", {"x": "getState_X", "y": "getState_Y", "rotation": "getState_Rotation", "designator": "getState_Designator", "name": "getState_Name"}),
    "sch_pin": ("sch_PrimitivePin", "引脚", {"pinNumber": "getState_PinNumber", "pinName": "getState_PinName", "rotation": "getState_Rotation"}),
}

for _t, (_api, _label, _gm) in _SCH_GETTERS.items():
    @op(f"act_{_t}_get_prop", f"读取原理图{_label}某属性（{_api}.get + getState_*）。",
        {"id": ps("primitiveId", "demo-id"), "prop": ps("属性", next(iter(_gm)), enum=list(_gm))})
    def _get(a, api=_api, gm=_gm):
        return (f"const o = await eda.{api}.get({lit(a['id'])});"
                " if (!o) return {found:false};"
                f" return {{found:true, prop:{lit(a['prop'])}, value: o['{gm[a['prop']]}']()}};")

    @op(f"act_{_t}_get_all_ids", f"列出所有原理图{_label}的 primitiveId（{_api}.getAllPrimitiveId）。")
    def _ids(a, api=_api):
        return f"return await eda.{api}.getAllPrimitiveId();"

    @op(f"act_{_t}_delete", f"删除原理图{_label}（{_api}.delete）。",
        {"ids": pas("primitiveId 列表", ["demo-id"])})
    def _del(a, api=_api):
        return f"return await eda.{api}.delete({lit(a['ids'])});"


@op("act_sch_select_by_ids", "按 id 选中原理图图元（sch_SelectControl.doSelectPrimitives）。",
    {"ids": pas("primitiveId 列表", ["demo-id"])})
def _(a):
    return f"return await eda.sch_SelectControl.doSelectPrimitives({lit(a['ids'])});"


@op("act_sch_clear_selection", "清除原理图选择（clearSelected）。")
def _(a):
    return "return await eda.sch_SelectControl.clearSelected();"


@op("act_sch_get_selected_ids", "读取原理图当前选中 id（getAllSelectedPrimitives_PrimitiveId）。")
def _(a):
    return "return await eda.sch_SelectControl.getAllSelectedPrimitives_PrimitiveId();"


@op("act_sch_cross_probe", "原理图与 PCB 交叉选择（doCrossProbeSelect）。",
    {"id": ps("器件/图元 id", "demo-id")})
def _(a):
    return f"return await eda.sch_SelectControl.doCrossProbeSelect({lit(a['id'])});"
