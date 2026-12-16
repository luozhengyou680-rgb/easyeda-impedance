"""嘉立创EDA PCB 实际操作（act_pcb_*）：创建/修改/查询/删除/选择/图层/网络/DRC。

全部调用 easyeda-api references 中核实过的真实 API（pcb_Primitive*、
pcb_Document、pcb_Layer、pcb_Net、pcb_SelectControl、pcb_Drc）。
"""

from __future__ import annotations

from .opslib import (OPS, js_create, layer, lit, op, pa, pas, pn, pi, pl, pb, ps)

# ===========================================================================
# 1) 创建（10）
# ===========================================================================


@op("act_pcb_add_line", "在指定网络/图层上画一条走线（pcb_PrimitiveLine.create）。单位 mil。",
    {"net": ps("网络名，可空字符串", ""), "layer": pl(), "x1": pn("起点 X", 0.0),
     "y1": pn("起点 Y", 0.0), "x2": pn("终点 X", 1000.0), "y2": pn("终点 Y", 0.0),
     "width": pn("线宽（mil）", 10.0), "lock": pb("是否锁定", False)})
def _(a):
    return js_create(f"eda.pcb_PrimitiveLine.create({lit(a['net'])}, {layer(a['layer'])}, "
                     f"{a['x1']}, {a['y1']}, {a['x2']}, {a['y2']}, {a['width']}, {str(a['lock']).lower()})")


@op("act_pcb_add_arc", "在 PCB 上画圆弧（pcb_PrimitiveArc.create）。",
    {"net": ps("网络名", ""), "layer": pl(), "x1": pn("起点 X", 0.0), "y1": pn("起点 Y", 0.0),
     "x2": pn("终点 X", 500.0), "y2": pn("终点 Y", 0.0), "angle": pn("圆弧角度（度）", 90.0),
     "width": pn("线宽 mil", 10.0), "lock": pb("锁定", False)})
def _(a):
    return js_create(f"eda.pcb_PrimitiveArc.create({lit(a['net'])}, {layer(a['layer'])}, "
                     f"{a['x1']}, {a['y1']}, {a['x2']}, {a['y2']}, {a['angle']}, {a['width']}, {str(a['lock']).lower()})")


@op("act_pcb_add_via", "放置一个过孔（pcb_PrimitiveVia.create）。单位 mil。",
    {"net": ps("网络名", ""), "x": pn("X", 0.0), "y": pn("Y", 0.0),
     "hole": pn("钻孔直径 mil", 12.0), "diameter": pn("过孔直径 mil", 24.0)})
def _(a):
    return js_create(f"eda.pcb_PrimitiveVia.create({lit(a['net'])}, {a['x']}, {a['y']}, {a['hole']}, {a['diameter']})")


@op("act_pcb_add_text", "在丝印/指定层放置文本（pcb_PrimitiveString.create，自动选 LEFT_BOTTOM 对齐）。",
    {"layer": pl("图层", "TOP_SILKSCREEN"), "x": pn("X", 0.0), "y": pn("Y", 0.0),
     "text": ps("文本内容", "TEXT"), "size": pn("字号（mil）", 50.0), "width": pn("线宽 mil", 6.0),
     "rotation": pn("旋转角（度）", 0.0), "mirror": pb("是否镜像", False), "lock": pb("锁定", False)})
def _(a):
    return js_create(
        f"eda.pcb_PrimitiveString.create({layer(a['layer'])}, {a['x']}, {a['y']}, {lit(a['text'])}, "
        f"'Arial', {a['size']}, {a['width']}, EPCB_PrimitiveStringAlignMode.LEFT_BOTTOM, "
        f"{a['rotation']}, false, 0, {str(a['mirror']).lower()}, {str(a['lock']).lower()})")


def _poly_expr(points: list[float]) -> str:
    if len(points) < 4 or len(points) % 2 != 0:
        raise ValueError("points 需为 [x1,y1,x2,y2,...] 至少 4 个数")
    seq = []
    for i in range(0, len(points), 2):
        seq.append(str(points[i]))
        seq.append(str(points[i + 1]))
        if i + 2 < len(points):
            seq.append("'L'")
    return "eda.pcb_MathPolygon.createPolygon([" + ", ".join(seq) + "])"


@op("act_pcb_add_polyline", "画多点折线走线（pcb_PrimitivePolyline.create + pcb_MathPolygon.createPolygon）。",
    {"net": ps("网络名", ""), "layer": pl(), "points": pa("顶点坐标数组 [x1,y1,x2,y2,...]（mil）",
                                                           [0.0, 0.0, 500.0, 0.0, 500.0, 500.0]),
     "width": pn("线宽 mil", 10.0), "lock": pb("锁定", False)})
def _(a):
    return ("const poly = " + _poly_expr([float(x) for x in a["points"]]) + ";"
            " if (!poly) throw new Error('createPolygon 返回空');"
            + js_create(f"eda.pcb_PrimitivePolyline.create({lit(a['net'])}, {layer(a['layer'])}, poly, {a['width']}, {str(a['lock']).lower()})"))


@op("act_pcb_add_fill", "放置实心填充区（pcb_PrimitiveFill.create，多边形顶点）。",
    {"layer": pl(), "net": ps("网络名", ""), "points": pa("顶点 [x1,y1,x2,y2,...]", [0.0, 0.0, 500.0, 0.0, 500.0, 500.0, 0.0, 500.0]),
     "width": pn("线宽 mil", 10.0), "lock": pb("锁定", False)})
def _(a):
    return ("const poly = " + _poly_expr([float(x) for x in a["points"]]) + ";"
            " if (!poly) throw new Error('createPolygon 返回空');"
            + js_create(f"eda.pcb_PrimitiveFill.create({layer(a['layer'])}, poly, {lit(a['net'])}, undefined, {a['width']}, {str(a['lock']).lower()})"))


@op("act_pcb_add_pour", "按多边形铺铜（pcb_PrimitivePour.create）。网络必须给。",
    {"net": ps("网络名（必填，如 GND）", "GND"), "layer": pl(),
     "points": pa("顶点 [x1,y1,x2,y2,...]", [0.0, 0.0, 1000.0, 0.0, 1000.0, 1000.0, 0.0, 1000.0]),
     "pour_name": ps("铺铜名称", "PWR"), "priority": pi("优先级", 1), "width": pn("线宽 mil", 10.0),
     "lock": pb("锁定", False)})
def _(a):
    return ("const poly = " + _poly_expr([float(x) for x in a["points"]]) + ";"
            " if (!poly) throw new Error('createPolygon 返回空');"
            + js_create(f"eda.pcb_PrimitivePour.create({lit(a['net'])}, {layer(a['layer'])}, poly, undefined, false, "
                        f"{lit(a['pour_name'])}, {a['priority']}, {a['width']}, {str(a['lock']).lower()})"))


@op("act_pcb_add_region", "放置规则区域（pcb_PrimitiveRegion.create），用于区域规则/禁布。",
    {"layer": pl(), "region_name": ps("区域名", "REGION1"),
     "points": pa("顶点 [x1,y1,x2,y2,...]", [0.0, 0.0, 1000.0, 0.0, 1000.0, 1000.0, 0.0, 1000.0]),
     "width": pn("线宽 mil", 10.0), "lock": pb("锁定", False)})
def _(a):
    return ("const poly = " + _poly_expr([float(x) for x in a["points"]]) + ";"
            " if (!poly) throw new Error('createPolygon 返回空');"
            + js_create(f"eda.pcb_PrimitiveRegion.create({layer(a['layer'])}, poly, undefined, "
                        f"{lit(a['region_name'])}, {a['width']}, {str(a['lock']).lower()})"))


@op("act_pcb_add_component", "从器件库放置一个器件到 PCB（pcb_PrimitiveComponent.create）。",
    {"lib": ps("libraryUuid", "demo-lib"), "uuid": ps("器件 device uuid", "demo-device"),
     "layer": pl("顶层/底层", "TOP"), "x": pn("X（mil）", 1000.0), "y": pn("Y（mil）", 1000.0),
     "rotation": pn("旋转角（度）", 0.0), "lock": pb("锁定", False)})
def _(a):
    return js_create(f"eda.pcb_PrimitiveComponent.create({{libraryUuid:{lit(a['lib'])}, uuid:{lit(a['uuid'])}}}, "
                     f"{layer(a['layer'])}, {a['x']}, {a['y']}, {a['rotation']}, {str(a['lock']).lower()})")


@op("act_pcb_add_component_by_name", "按关键字搜器件库并把第一个结果放到 PCB（搜不到时报错）。",
    {"keyword": ps("器件型号/关键字", "STM32"), "x": pn("X（mil）", 1000.0), "y": pn("Y（mil）", 1000.0),
     "layer": pl("顶层/底层", "TOP"), "rotation": pn("旋转角（度）", 0.0)})
def _(a):
    return (f"const list = await eda.lib_Device.search({lit(a['keyword'])});"
            " if (!list || !list.length) return { error: '未搜到器件', keyword: " + lit(a["keyword"]) + " };"
            f" const o = await eda.pcb_PrimitiveComponent.create(list[0], {layer(a['layer'])}, {a['x']}, {a['y']}, {a['rotation']}, false);"
            " let id=null; try { id = o && o.getState_PrimitiveId ? o.getState_PrimitiveId() : (o && o.primitiveId) || null; } catch(e){}"
            " return { id: id, created: !!o, placed: { libraryUuid: list[0].libraryUuid, uuid: list[0].uuid } };")


# ===========================================================================
# 2) 修改属性（64 = 9 类 × modify）
# ===========================================================================

_PCB_SETTERS = {
    "pcb_line": ("pcb_PrimitiveLine", "走线", [
        ("net", "net", "网络名"), ("layer", "layer", "图层"),
        ("startX", "num", "起点X(mil)"), ("startY", "num", "起点Y(mil)"),
        ("endX", "num", "终点X(mil)"), ("endY", "num", "终点Y(mil)"),
        ("lineWidth", "num", "线宽(mil)"), ("primitiveLock", "bool", "锁定")]),
    "pcb_arc": ("pcb_PrimitiveArc", "圆弧", [
        ("net", "net", "网络名"), ("layer", "layer", "图层"),
        ("startX", "num", "起点X"), ("startY", "num", "起点Y"),
        ("endX", "num", "终点X"), ("endY", "num", "终点Y"),
        ("arcAngle", "num", "圆弧角度"), ("lineWidth", "num", "线宽"), ("primitiveLock", "bool", "锁定")]),
    "pcb_via": ("pcb_PrimitiveVia", "过孔", [
        ("net", "net", "网络名"), ("x", "num", "X(mil)"), ("y", "num", "Y(mil)"),
        ("holeDiameter", "num", "钻孔直径(mil)"), ("diameter", "num", "过孔直径(mil)"),
        ("primitiveLock", "bool", "锁定")]),
    "pcb_component": ("pcb_PrimitiveComponent", "器件", [
        ("x", "num", "X(mil)"), ("y", "num", "Y(mil)"), ("rotation", "num", "旋转角"),
        ("layer", "layer", "贴装层"), ("designator", "str", "位号"),
        ("name", "str", "名称"), ("uniqueId", "str", "UniqueId"),
        ("manufacturer", "str", "制造商"), ("manufacturerId", "str", "制造商料号"),
        ("supplier", "str", "供应商"), ("supplierId", "str", "供应商料号"),
        ("addIntoBom", "bool", "是否进 BOM"), ("primitiveLock", "bool", "锁定")]),
    "pcb_string": ("pcb_PrimitiveString", "文字", [
        ("layer", "layer", "图层"), ("x", "num", "X"), ("y", "num", "Y"),
        ("text", "str", "文字内容"), ("fontFamily", "str", "字体"),
        ("fontSize", "num", "字号"), ("lineWidth", "num", "线宽"),
        ("rotation", "num", "旋转角"), ("mirror", "bool", "镜像"),
        ("reverse", "bool", "反显"), ("primitiveLock", "bool", "锁定")]),
    "pcb_pour": ("pcb_PrimitivePour", "铺铜", [
        ("net", "net", "网络名"), ("layer", "layer", "图层"), ("pourName", "str", "铺铜名"),
        ("pourPriority", "num", "优先级"), ("lineWidth", "num", "线宽"),
        ("preserveSilos", "bool", "保留孤铜"), ("primitiveLock", "bool", "锁定")]),
    "pcb_fill": ("pcb_PrimitiveFill", "填充", [
        ("net", "net", "网络名"), ("lineWidth", "num", "线宽"), ("primitiveLock", "bool", "锁定")]),
    "pcb_region": ("pcb_PrimitiveRegion", "区域", [
        ("regionName", "str", "区域名"), ("lineWidth", "num", "线宽"), ("primitiveLock", "bool", "锁定")]),
    "pcb_polyline": ("pcb_PrimitivePolyline", "折线", [
        ("net", "net", "网络名"), ("layer", "layer", "图层"), ("lineWidth", "num", "线宽"),
        ("primitiveLock", "bool", "锁定")]),
}


def _js_value(kind: str, argname: str) -> str:
    if kind == "layer":
        return layer(argname)
    if kind == "bool":
        return str(argname).lower()
    if kind == "num":
        return str(argname)
    return lit(argname)


for _target, (_api, _label, _props) in _PCB_SETTERS.items():
    for _prop, _kind, _desc in _props:
        _js_name = "".join(w[:1].upper() + w[1:] for w in __import__("re").split(r"_", _prop))
        if _kind == "layer":
            _param = pl(_desc + "（目标值）", "TOP")
        elif _kind == "num":
            _param = pn(_desc, 10.0)
        elif _kind == "bool":
            _param = pb(_desc, False)
        else:
            _param = ps(_desc, "X")

        def _make(target, api, label, prop, kind, param):
            @op(f"act_{target}_set_{''.join('_' + c.lower() if c.isupper() else c for c in prop).lstrip('_')}",
                f"修改{label}的 {prop}（{api}.modify）。", {"id": ps("图元 primitiveId", "demo-id"), "value": param})
            def _fn(a, api=api, prop=prop, kind=kind):
                if kind == "layer":
                    v = layer(a["value"])
                elif kind == "bool":
                    v = str(a["value"]).lower()
                elif kind == "num":
                    v = str(a["value"])
                else:
                    v = lit(a["value"])
                return (f"const id = {lit(a['id'])};"
                        f" const r = await eda.{api}.modify(id, {{ {prop}: {v} }});"
                        f" return {{ ok: !!r, primitiveId: id }};")
            return _fn
        _make(_target, _api, _label, _prop, _kind, _param)


# ===========================================================================
# 3) 查询 / 删除 / 选择（get_prop ×9、get_all/ids ×9、delete ×9、选择 6）
# ===========================================================================

for _target, (_api, _label, _props) in _PCB_SETTERS.items():
    _getter_map = {p: "getState_" + "".join(w[:1].upper() + w[1:] for w in p.split("_")) for p, _, _ in _props}

    @op(f"act_{_target}_get_prop", f"读取{_label}某个属性（{_api}.get + getState_*）。",
        {"id": ps("primitiveId", "demo-id"), "prop": ps("属性名", _props[0][0], enum=list(_getter_map))})
    def _get_prop(a, api=_api, gm=_getter_map):
        m = gm[a["prop"]]
        return (f"const o = await eda.{api}.get({lit(a['id'])});"
                " if (!o) return {found:false};"
                f" return {{found:true, prop:{lit(a['prop'])}, value: o['{m}']()}};")

    @op(f"act_{_target}_get_all_ids", f"列出所有{_label}的 primitiveId（{_api}.getAllPrimitiveId）。")
    def _get_ids(a, api=_api):
        return f"return await eda.{api}.getAllPrimitiveId();"

    @op(f"act_{_target}_get_all", f"列出所有{_label}：数量与 primitiveId 列表（{_api}.getAll）。")
    def _get_all(a, api=_api):
        return (f"const arr = await eda.{api}.getAll();"
                " const ids=[]; for (const o of (arr||[])) { try { ids.push(o.getState_PrimitiveId()); } catch(e){} }"
                " return { count: (arr||[]).length, ids: ids };")

    @op(f"act_{_target}_delete", f"删除一个或多个{_label}（{_api}.delete）。",
        {"ids": pas("primitiveId 列表", ["demo-id"])}, mutating=True)
    def _delete(a, api=_api):
        return f"return await eda.{api}.delete({lit(a['ids'])});"


@op("act_pcb_select_by_ids", "按 primitiveId 列表选中图元（pcb_SelectControl.doSelectPrimitives）。",
    {"ids": pas("primitiveId 列表", ["demo-id"])}, mutating=True)
def _(a):
    return f"return await eda.pcb_SelectControl.doSelectPrimitives({lit(a['ids'])});"


@op("act_pcb_clear_selection", "清除 PCB 当前选择（pcb_SelectControl.clearSelected）。", {}, mutating=True)
def _(a):
    return "return await eda.pcb_SelectControl.clearSelected();"


@op("act_pcb_get_selected_ids", "读取当前选中图元的 primitiveId 列表。")
def _(a):
    return "return await eda.pcb_SelectControl.getAllSelectedPrimitives_PrimitiveId();"


@op("act_pcb_cross_probe_select", "PCB 与原理图交叉选择（docrossprobe/doCrossProbeSelect）。",
    {"id": ps("图元/器件 id", "demo-id")}, mutating=True)
def _(a):
    return f"return await eda.pcb_SelectControl.doCrossProbeSelect({lit(a['id'])});"


@op("act_pcb_get_primitives_bbox", "计算一批图元的外接框（pcb_Primitive.getPrimitivesBBox）。",
    {"ids": pas("primitiveId 列表", ["demo-id"])})
def _(a):
    return f"return await eda.pcb_Primitive.getPrimitivesBBox({lit(a['ids'])});"


@op("act_pcb_get_primitive_at", "查询屏幕坐标 (x,y) 处的图元 id（pcb_Document.getPrimitiveAtPoint）。",
    {"x": pn("X（mil）", 0.0), "y": pn("Y（mil）", 0.0)})
def _(a):
    return (f"const p = await eda.pcb_Document.getPrimitiveAtPoint({a['x']}, {a['y']});"
            " if (!p) return null;"
            " try { return { id: p.getState_PrimitiveId ? p.getState_PrimitiveId() : null }; } catch(e) { return { found: true }; }")


@op("act_pcb_get_primitives_in_region", "查询矩形区域内所有图元 id（pcb_Document.getPrimitivesInRegion）。",
    {"left": pn("左", 0.0), "right": pn("右", 1000.0), "top": pn("上", 0.0), "bottom": pn("下", 1000.0)})
def _(a):
    return (f"const arr = await eda.pcb_Document.getPrimitivesInRegion({a['left']}, {a['right']}, {a['top']}, {a['bottom']}, true);"
            " const ids=[]; for (const o of (arr||[])) { try { ids.push(o.getState_PrimitiveId()); } catch(e){} }"
            " return { count: (arr||[]).length, ids: ids };")


# ===========================================================================
# 4) 文档 / 图层 / 网络 / DRC
#     文档 10；图层 8；网络 8；DRC 13  → 39
# ===========================================================================

@op("act_pcb_save", "保存当前 PCB 文档（pcb_Document.save）。")
def _(a):
    return "return await eda.pcb_Document.save();"


@op("act_pcb_navigate_to", "把 PCB 视图导航到坐标 (x,y)（navigateToCoordinates）。",
    {"x": pn("X（mil）", 0.0), "y": pn("Y（mil）", 0.0)})
def _(a):
    return f"return await eda.pcb_Document.navigateToCoordinates({a['x']}, {a['y']});"


@op("act_pcb_zoom_to_board", "缩放到板框（zoomToBoardOutline）。")
def _(a):
    return "return await eda.pcb_Document.zoomToBoardOutline();"


@op("act_pcb_get_canvas_origin", "读取画布原点偏移（getCanvasOrigin）。")
def _(a):
    return "return await eda.pcb_Document.getCanvasOrigin();"


@op("act_pcb_clear_routing", "清除布线（clearRouting）：type=all/net/connection。破坏性操作。",
    {"type": ps("清除范围", "all", enum=["all", "net", "connection"])}, mutating=True)
def _(a):
    return f"return await eda.pcb_Document.clearRouting({lit(a['type'])});"


@op("act_pcb_auto_route", "调用 EDA 内置自动布线（pcb_Document.autoRouting）。会改写布线，先保存/检查。", {}, mutating=True)
def _(a):
    return "return await eda.pcb_Document.autoRouting();"


@op("act_pcb_auto_layout", "调用 EDA 内置自动布局（pcb_Document.autoLayout）。会移动器件。", {}, mutating=True)
def _(a):
    return "return await eda.pcb_Document.autoLayout();"


@op("act_pcb_import_changes", "把原理图变更同步到 PCB（pcb_Document.importChanges），对应 EDA 的“更新 PCB”。", {}, mutating=True)
def _(a):
    return "return await eda.pcb_Document.importChanges();"


@op("act_pcb_start_canvas_update", "启动画布重算（startCanvasUpdateCalculation）。")
def _(a):
    return "return await eda.pcb_Document.startCanvasUpdateCalculation();"


@op("act_pcb_stop_canvas_update", "停止画布重算（stopCanvasUpdateCalculation）。")
def _(a):
    return "return await eda.pcb_Document.stopCanvasUpdateCalculation();"


# ---- 图层 (8) ----

@op("act_pcb_layer_get_current", "读当前图层（pcb_Layer.getCurrentLayer）。")
def _(a):
    return ("const l = await eda.pcb_Layer.getCurrentLayer();"
            " return l ? { id: l.id, name: l.name } : null;")


@op("act_pcb_layer_select", "切换当前图层（pcb_Layer.selectLayer）。", {"layer": pl()})
def _(a):
    return f"return await eda.pcb_Layer.selectLayer({layer(a['layer'])});"


@op("act_pcb_layer_get_all", "列出所有图层（getAllLayers）的 id/name/type/status。")
def _(a):
    return ("const arr = await eda.pcb_Layer.getAllLayers();"
            " return (arr||[]).map(l => ({ id: l.id, name: l.name, type: l.type, layerStatus: l.layerStatus }));")


@op("act_pcb_layer_show", "显示指定图层（setLayerVisible）。", {"layer": pl()})
def _(a):
    return f"return await eda.pcb_Layer.setLayerVisible({layer(a['layer'])});"


@op("act_pcb_layer_hide", "隐藏指定图层（setLayerInvisible）。", {"layer": pl()})
def _(a):
    return f"return await eda.pcb_Layer.setLayerInvisible({layer(a['layer'])});"


@op("act_pcb_layer_lock", "锁定图层（lockLayer）。", {"layer": pl()})
def _(a):
    return f"return await eda.pcb_Layer.lockLayer({layer(a['layer'])});"


@op("act_pcb_layer_unlock", "解锁图层（unlockLayer）。", {"layer": pl()})
def _(a):
    return f"return await eda.pcb_Layer.unlockLayer({layer(a['layer'])});"


@op("act_pcb_layer_set_inactive_transparency", "设置非活动层透明度（0–1，setInactiveLayerTransparency）。",
    {"value": pn("透明度（0–1）", 0.5)})
def _(a):
    return f"return await eda.pcb_Layer.setInactiveLayerTransparency({a['value']});"


# ---- 网络 (8) ----

@op("act_pcb_net_get_names", "列出所有网络名（pcb_Net.getAllNetName）。")
def _(a):
    return "return await eda.pcb_Net.getAllNetName();"


@op("act_pcb_net_get_all", "列出所有网络信息（getAllNets）。")
def _(a):
    return "return await eda.pcb_Net.getAllNets();"


@op("act_pcb_net_get", "查询单个网络信息（getNet）。", {"net": ps("网络名", "GND")})
def _(a):
    return f"return await eda.pcb_Net.getNet({lit(a['net'])});"


@op("act_pcb_net_get_length", "查询某网络已布线长度（getNetLength）。", {"net": ps("网络名", "GND")})
def _(a):
    return f"return await eda.pcb_Net.getNetLength({lit(a['net'])});"


@op("act_pcb_net_highlight", "高亮某网络（highlightNet）。", {"net": ps("网络名", "GND")})
def _(a):
    return f"return await eda.pcb_Net.highlightNet({lit(a['net'])});"


@op("act_pcb_net_unhighlight", "取消高亮某网络（unhighlightNet）。", {"net": ps("网络名", "GND")})
def _(a):
    return f"return await eda.pcb_Net.unhighlightNet({lit(a['net'])});"


@op("act_pcb_net_unhighlight_all", "取消全部网络高亮（unhighlightAllNets）。")
def _(a):
    return "return await eda.pcb_Net.unhighlightAllNets();"


@op("act_pcb_net_select", "选中某网络的所有图元（selectNet）。", {"net": ps("网络名", "GND")}, mutating=True)
def _(a):
    return f"return await eda.pcb_Net.selectNet({lit(a['net'])});"


# ---- DRC / 规则 (13) ----

@op("act_pcb_drc_check", "运行 PCB DRC（pcb_Drc.check(strict, ui)），返回是否通过。",
    {"strict": pb("严格模式", False), "ui": pb("显示界面提示", False)})
def _(a):
    return f"return await eda.pcb_Drc.check({str(a['strict']).lower()}, {str(a['ui']).lower()});"


@op("act_pcb_drc_get_net_classes", "列出网络类（getAllNetClasses）。")
def _(a):
    return "return await eda.pcb_Drc.getAllNetClasses();"


@op("act_pcb_drc_delete_net_class", "删除网络类（deleteNetClass）。", {"name": ps("网络类名", "CLASS1")}, mutating=True)
def _(a):
    return f"return await eda.pcb_Drc.deleteNetClass({lit(a['name'])});"


@op("act_pcb_drc_get_diff_pairs", "列出所有差分对（getAllDifferentialPairs）。")
def _(a):
    return "return await eda.pcb_Drc.getAllDifferentialPairs();"


@op("act_pcb_drc_create_diff_pair", "创建差分对（createDifferentialPair：名称/正端网络/负端网络）。",
    {"name": ps("差分对名", "USB_D"), "pos": ps("正端网络", "USB_DP"), "neg": ps("负端网络", "USB_DN")}, mutating=True)
def _(a):
    return f"return await eda.pcb_Drc.createDifferentialPair({lit(a['name'])}, {lit(a['pos'])}, {lit(a['neg'])});"


@op("act_pcb_drc_delete_diff_pair", "删除差分对（deleteDifferentialPair）。", {"name": ps("差分对名", "USB_D")}, mutating=True)
def _(a):
    return f"return await eda.pcb_Drc.deleteDifferentialPair({lit(a['name'])});"


@op("act_pcb_drc_rename_diff_pair", "重命名差分对（modifyDifferentialPairName）。",
    {"original": ps("原名称", "USB_D"), "renamed": ps("新名称", "USB_D2")}, mutating=True)
def _(a):
    return f"return await eda.pcb_Drc.modifyDifferentialPairName({lit(a['original'])}, {lit(a['renamed'])});"


@op("act_pcb_drc_set_diff_pair_positive", "修改差分对正端网络（modifyDifferentialPairPositiveNet）。",
    {"name": ps("差分对名", "USB_D"), "net": ps("新正端网络", "USB_DP")}, mutating=True)
def _(a):
    return f"return await eda.pcb_Drc.modifyDifferentialPairPositiveNet({lit(a['name'])}, {lit(a['net'])});"


@op("act_pcb_drc_set_diff_pair_negative", "修改差分对负端网络（modifyDifferentialPairNegativeNet）。",
    {"name": ps("差分对名", "USB_D"), "net": ps("新负端网络", "USB_DN")}, mutating=True)
def _(a):
    return f"return await eda.pcb_Drc.modifyDifferentialPairNegativeNet({lit(a['name'])}, {lit(a['net'])});"


@op("act_pcb_drc_get_equal_length_groups", "列出等长网络组（getAllEqualLengthNetGroups）。")
def _(a):
    return "return await eda.pcb_Drc.getAllEqualLengthNetGroups();"


@op("act_pcb_drc_delete_equal_length_group", "删除等长网络组（deleteEqualLengthNetGroup）。",
    {"name": ps("组名", "DDR_DQ")}, mutating=True)
def _(a):
    return f"return await eda.pcb_Drc.deleteEqualLengthNetGroup({lit(a['name'])});"


@op("act_pcb_drc_get_rule_configs", "列出所有规则配置（getAllRuleConfigurations）。")
def _(a):
    return "return await eda.pcb_Drc.getAllRuleConfigurations(true);"


@op("act_pcb_drc_get_current_rule", "读取当前规则配置（getCurrentRuleConfiguration）。")
def _(a):
    return "return await eda.pcb_Drc.getCurrentRuleConfiguration();"
