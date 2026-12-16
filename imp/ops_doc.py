"""工程/文档/库/系统 + 批量实操流程（act_doc_* / act_proj_* / act_sch_* / act_lib_* / act_sys_* / act_flow_*）。"""

from __future__ import annotations

from .opslib import js_create, layer, lit, op, pa, pas, pn, pl, pb, ps


# ===========================================================================
# 文档 / 工程 / 原理图页（17）
# ===========================================================================

@op("act_doc_open", "按文档 uuid 在编辑器标签中打开（dmt_EditorControl.openDocument）。",
    {"uuid": ps("文档 uuid", "demo-doc")})
def _(a):
    return f"return await eda.dmt_EditorControl.openDocument({lit(a['uuid'])});"


@op("act_doc_close", "关闭指定标签页（closeDocument）。", {"tab_id": ps("标签 id", "demo-tab")})
def _(a):
    return f"return await eda.dmt_EditorControl.closeDocument({lit(a['tab_id'])});"


@op("act_doc_activate", "激活/切换到指定标签页（activateDocument）。", {"tab_id": ps("标签 id", "demo-tab")})
def _(a):
    return f"return await eda.dmt_EditorControl.activateDocument({lit(a['tab_id'])});"


@op("act_doc_get_split_tree", "读取分屏/标签结构（getSplitScreenTree）。")
def _(a):
    return "return await eda.dmt_EditorControl.getSplitScreenTree();"


@op("act_proj_current", "读取当前工程信息（dmt_Project.getCurrentProjectInfo）。")
def _(a):
    return "return await eda.dmt_Project.getCurrentProjectInfo();"


@op("act_proj_open", "按工程 uuid 打开工程（openProject）。可能丢弃未保存改动，先保存。",
    {"uuid": ps("工程 uuid", "demo-project")})
def _(a):
    return f"return await eda.dmt_Project.openProject({lit(a['uuid'])});"


@op("act_proj_list", "列出所有团队/文件夹下的工程（按 team→project 遍历，返回名称与 uuid）。")
def _(a):
    return ("const t = await eda.dmt_Team.getAllTeamsInfo(); const out=[];"
            " for (const team of (t||[])) { const ps = await eda.dmt_Project.getAllProjectsUuid(team.uuid)||[];"
            " for (const u of ps) { const i = await eda.dmt_Project.getProjectInfo(u);"
            " out.push({ name: i?.friendlyName||i?.name||'', uuid: u, team: team.friendlyName||team.name||'' }); } }"
            " return out;")


@op("act_proj_create_board", "新建 Board（dmt_Board.createBoard，可关联已有原理图/PCB uuid）。",
    {"schematic_uuid": ps("关联原理图 uuid（可空字符串）", ""), "pcb_uuid": ps("关联 PCB uuid（可空字符串）", "")})
def _(a):
    su = f"{lit(a['schematic_uuid'])} || undefined"
    pu = f"{lit(a['pcb_uuid'])} || undefined"
    return f"return await eda.dmt_Board.createBoard({su}, {pu});"


@op("act_proj_rename_board", "重命名 Board（dmt_Board.modifyBoardName）。",
    {"original": ps("原 Board 名", "Board1"), "renamed": ps("新 Board 名", "Board2")})
def _(a):
    return f"return await eda.dmt_Board.modifyBoardName({lit(a['original'])}, {lit(a['renamed'])});"


@op("act_proj_delete_board", "删除 Board（dmt_Board.deleteBoard），破坏性。", {"name": ps("Board 名", "Board1")})
def _(a):
    return f"return await eda.dmt_Board.deleteBoard({lit(a['name'])});"


@op("act_proj_list_boards", "列出当前工程所有 Board（dmt_Board.getAllBoardsInfo）。")
def _(a):
    return "return await eda.dmt_Board.getAllBoardsInfo();"


@op("act_sch_create_schematic", "新建原理图文档（dmt_Schematic.createSchematic）。",
    {"board_name": ps("关联 Board 名（可空）", "")})
def _(a):
    return f"return await eda.dmt_Schematic.createSchematic({lit(a['board_name'])} || undefined);"


@op("act_sch_create_page", "给原理图新增一页（createSchematicPage）。", {"schematic_uuid": ps("原理图 uuid", "demo-sch")})
def _(a):
    return f"return await eda.dmt_Schematic.createSchematicPage({lit(a['schematic_uuid'])});"


@op("act_sch_list_pages", "列出当前原理图所有页（dmt_Schematic.getAllSchematicPagesInfo）。")
def _(a):
    return "return await eda.dmt_Schematic.getCurrentSchematicAllSchematicPagesInfo();"


@op("act_sch_current_page", "读取当前原理图页信息（dmt_Schematic.getCurrentSchematicPageInfo）。")
def _(a):
    return "return await eda.dmt_Schematic.getCurrentSchematicPageInfo();"


@op("act_sch_rename_page", "重命名原理图页（dmt_Schematic.modifySchematicPageName）。",
    {"page_uuid": ps("页 uuid", "demo-page"), "name": ps("新页名", "Page2")})
def _(a):
    return f"return await eda.dmt_Schematic.modifySchematicPageName({lit(a['page_uuid'])}, {lit(a['name'])});"


@op("act_editor_zoom", "把编辑器视图定位/缩放到 (x,y,scaleRatio)（dmt_EditorControl.zoomTo）。",
    {"x": pn("X", 0.0), "y": pn("Y", 0.0), "scale": pn("缩放比", 2.0)})
def _(a):
    return f"return await eda.dmt_EditorControl.zoomTo({a['x']}, {a['y']}, {a['scale']});"


# ===========================================================================
# 器件库（9）
# ===========================================================================

@op("act_lib_list", "列出当前空间所有库（lib_LibrariesList.getAllLibrariesList）。")
def _(a):
    return "return await eda.lib_LibrariesList.getAllLibrariesList();"


@op("act_lib_search", "按关键字搜索器件（lib_Device.search）。", {"keyword": ps("关键字", "STM32")})
def _(a):
    return f"return await eda.lib_Device.search({lit(a['keyword'])});"


@op("act_lib_search_page", "分页搜索器件（lib_Device.search，含每页数量与页码）。",
    {"keyword": ps("关键字", "STM32"), "items_per_page": pn("每页数量", 20.0), "page": pn("页码（从 1 起）", 1.0)})
def _(a):
    return f"return await eda.lib_Device.search({lit(a['keyword'])}, undefined, undefined, undefined, {a['items_per_page']}, {a['page']});"


@op("act_lib_get_device", "按 uuid 取器件信息（lib_Device.get）。",
    {"uuid": ps("器件 uuid", "demo-device"), "lib": ps("库 uuid（可空）", "")})
def _(a):
    return f"return await eda.lib_Device.get({lit(a['uuid'])}, {lit(a['lib'])} || undefined);"


@op("act_lib_get_by_lcsc", "按立创商城编号取器件（lib_Device.getByLcscIds）。",
    {"lcsc": ps("LCSC 编号，如 C8734", "C8734"), "lib": ps("库 uuid（可空）", "")})
def _(a):
    return f"return await eda.lib_Device.getByLcscIds({lit(a['lcsc'])}, {lit(a['lib'])} || undefined);"


@op("act_lib_get_symbol", "取符号信息（lib_Symbol.get）。",
    {"uuid": ps("符号 uuid", "demo-symbol"), "lib": ps("库 uuid（可空）", "")})
def _(a):
    return f"return await eda.lib_Symbol.get({lit(a['uuid'])}, {lit(a['lib'])} || undefined);"


@op("act_lib_get_footprint", "取封装信息（lib_Footprint.get）。",
    {"uuid": ps("封装 uuid", "demo-footprint"), "lib": ps("库 uuid（可空）", "")})
def _(a):
    return f"return await eda.lib_Footprint.get({lit(a['uuid'])}, {lit(a['lib'])} || undefined);"


@op("act_lib_open_symbol", "在编辑器中打开符号（lib_Symbol.openInEditor）。",
    {"lib": ps("库 uuid", "demo-lib"), "uuid": ps("符号 uuid", "demo-symbol")})
def _(a):
    return f"return await eda.lib_Symbol.openInEditor({lit(a['uuid'])}, {lit(a['lib'])});"


@op("act_lib_open_footprint", "在编辑器中打开封装（lib_Footprint.openInEditor）。",
    {"lib": ps("库 uuid", "demo-lib"), "uuid": ps("封装 uuid", "demo-footprint")})
def _(a):
    return f"return await eda.lib_Footprint.openInEditor({lit(a['uuid'])}, {lit(a['lib'])});"


# ===========================================================================
# 系统提示（4）
# ===========================================================================

@op("act_sys_toast", "在 EDA 右下角弹 toast 提示（sys_Message.showToastMessage）。", {"message": ps("提示文字", "完成")})
def _(a):
    return f"eda.sys_Message.showToastMessage({lit(a['message'])}); return true;"


@op("act_sys_confirm", "弹确认对话框（sys_Dialog.showConfirmationMessage，返回布尔）。", {"message": ps("询问内容", "继续吗？")})
def _(a):
    return f"return await eda.sys_Dialog.showConfirmationMessage({lit(a['message'])});"


@op("act_sys_info", "弹信息对话框（sys_Dialog.showInformationMessage）。", {"message": ps("信息", "完成")})
def _(a):
    return f"eda.sys_Dialog.showInformationMessage({lit(a['message'])}); return true;"


@op("act_sys_mouse_tip", "跟随鼠标提示（showFollowMouseTip）。", {"tip": ps("提示", "点击选择"), "ms": pn("毫秒", 2000.0)})
def _(a):
    return f"await eda.sys_Message.showFollowMouseTip({lit(a['tip'])}, {a['ms']}); return true;"


# ===========================================================================
# 批量/布局实操流程（21）
# ===========================================================================

_SEL_COMPS = (
    "const ids = (await eda.pcb_SelectControl.getAllSelectedPrimitives_PrimitiveId()) || [];"
    " const comps = [];"
    " for (const id of ids) { const o = await eda.pcb_PrimitiveComponent.get(id);"
    "   if (o) comps.push({ id: id, o: o }); }"
)


@op("act_flow_move_selected", "把选中的器件整体平移 (dx,dy) mil（逐个 modify x/y）。",
    {"dx": pn("ΔX mil", 100.0), "dy": pn("ΔY mil", 0.0)})
def _(a):
    return (_SEL_COMPS +
            " if (!comps.length) return { moved: 0, note: '未选中器件' };"
            " let n=0;"
            f" for (const c of comps) {{ const x=c.o.getState_X(), y=c.o.getState_Y();"
            f"  await eda.pcb_PrimitiveComponent.modify(c.id, {{ x: x + {a['dx']}, y: y + {a['dy']} }}); n++; }}"
            " return { moved: n };")


@op("act_flow_rotate_selected", "把选中的器件旋转指定角度（相对当前角，逐器件累加）。", {"angle": pn("角度（度）", 90.0)})
def _(a):
    return (_SEL_COMPS +
            " if (!comps.length) return { rotated: 0, note: '未选中器件' };"
            " let n=0;"
            f" for (const c of comps) {{ const r=c.o.getState_Rotation();"
            f"  await eda.pcb_PrimitiveComponent.modify(c.id, {{ rotation: (r + {a['angle']}) % 360 }}); n++; }}"
            " return { rotated: n };")


@op("act_flow_lock_selected", "锁定选中的器件（primitiveLock=true）。")
def _(a):
    return (_SEL_COMPS +
            " let n=0; for (const c of comps) { await eda.pcb_PrimitiveComponent.modify(c.id, { primitiveLock: true }); n++; }"
            " return { locked: n };")


@op("act_flow_unlock_selected", "解锁选中的器件（primitiveLock=false）。")
def _(a):
    return (_SEL_COMPS +
            " let n=0; for (const c of comps) { await eda.pcb_PrimitiveComponent.modify(c.id, { primitiveLock: false }); n++; }"
            " return { unlocked: n };")


@op("act_flow_delete_selected_components", "删除选中的器件（只删 Component，不动走线/过孔）。")
def _(a):
    return (_SEL_COMPS +
            " if (!comps.length) return { deleted: 0, note: '未选中器件' };"
            " const ids = comps.map(c => c.id);"
            " const r = await eda.pcb_PrimitiveComponent.delete(ids);"
            " return { deleted: ids.length, ok: !!r };")


def _align_js(mode: str) -> str:
    return (
        _SEL_COMPS +
        " if (!comps.length) return { moved: 0, note: '未选中器件' };"
        " const xs = comps.map(c => c.o.getState_X());"
        " const ys = comps.map(c => c.o.getState_Y());"
        " const minX = Math.min(...xs), maxX = Math.max(...xs);"
        " const minY = Math.min(...ys), maxY = Math.max(...ys);"
        " const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;"
        " let n = 0;"
        " for (const c of comps) {"
        "  const x = c.o.getState_X(), y = c.o.getState_Y();"
        "  let nx = x, ny = y;"
        + {
            "left": "nx = minX;",
            "right": "nx = maxX;",
            "top": "ny = minY;",
            "bottom": "ny = maxY;",
            "center_x": "nx = cx;",
            "center_y": "ny = cy;",
        }[mode] +
        "  if (nx !== x || ny !== y) { await eda.pcb_PrimitiveComponent.modify(c.id, { x: nx, y: ny }); n++; }"
        " } return { aligned: '" + mode + "', moved: n, bbox: {minX, maxX, minY, maxY} };"
    )


@op("act_flow_align_selected_left", "选中的器件左对齐（按器件原点 X=最小值）。")
def _(a):
    return _align_js("left")


@op("act_flow_align_selected_right", "选中的器件右对齐。")
def _(a):
    return _align_js("right")


@op("act_flow_align_selected_top", "选中的器件顶对齐（Y 最小，注意 PCB 坐标 Y 向下/上以当前画布为准）。")
def _(a):
    return _align_js("top")


@op("act_flow_align_selected_bottom", "选中的器件底对齐。")
def _(a):
    return _align_js("bottom")


@op("act_flow_align_selected_center_x", "选中的器件水平居中对齐。")
def _(a):
    return _align_js("center_x")


@op("act_flow_align_selected_center_y", "选中的器件垂直居中对齐。")
def _(a):
    return _align_js("center_y")


def _distribute_js(axis: str) -> str:
    return (
        _SEL_COMPS +
        " if (comps.length < 3) return { moved: 0, note: '至少选 3 个器件' };"
        " comps.sort((a, b) => a.o.getState_" + ("X" if axis == "x" else "Y") + "() - b.o.getState_" + ("X" if axis == "x" else "Y") + "());"
        " const first = comps[0].o.getState_" + ("X" if axis == "x" else "Y") + "();"
        " const last = comps[comps.length - 1].o.getState_" + ("X" if axis == "x" else "Y") + "();"
        " const step = (last - first) / (comps.length - 1);"
        " let n = 0;"
        " for (let i = 0; i < comps.length; i++) {"
        "  const target = first + step * i;"
        "  const prop = '" + ("x" if axis == "x" else "y") + "';"
        "  await eda.pcb_PrimitiveComponent.modify(comps[i].id, { [prop]: target }); n++;"
        " } return { distributed_axis: '" + axis + "', moved: n };")


@op("act_flow_distribute_selected_h", "选中的器件水平均匀分布（首尾不动）。")
def _(a):
    return _distribute_js("x")


@op("act_flow_distribute_selected_v", "选中的器件垂直均匀分布（首尾不动）。")
def _(a):
    return _distribute_js("y")


@op("act_flow_via_row", "沿直线批量打过孔（起终点 + 数量，均匀分布）。",
    {"x1": pn("起点 X", 0.0), "y1": pn("起点 Y", 0.0), "x2": pn("终点 X", 1000.0), "y2": pn("终点 Y", 0.0),
     "count": pn("数量", 5.0), "net": ps("网络名（建议 GND）", "GND"), "hole": pn("钻孔 mil", 12.0), "dia": pn("外径 mil", 24.0)})
def _(a):
    return (f"let n=0; const N={int(a['count'])}; if (!(N>=1)) return {{ error: 'count 必须 ≥1' }};"
            " for (let i=0;i<N;i++) { const t = N===1 ? 0 : i/(N-1);"
            f"  const x = {a['x1']} + ({a['x2']} - {a['x1']}) * t;"
            f"  const y = {a['y1']} + ({a['y2']} - {a['y1']}) * t;"
            f"  await eda.pcb_PrimitiveVia.create({lit(a['net'])}, x, y, {a['hole']}, {a['dia']}); n++; }}"
            " return { created: n };")


@op("act_flow_via_ring", "沿圆周打缝合过孔阵列（圆心/半径/数量）。",
    {"cx": pn("圆心 X", 0.0), "cy": pn("圆心 Y", 0.0), "radius": pn("半径 mil", 1000.0),
     "count": pn("数量", 8.0), "net": ps("网络名", "GND"), "hole": pn("钻孔 mil", 12.0), "dia": pn("外径 mil", 24.0)})
def _(a):
    return (f"const N={int(a['count'])}; if (!(N>=1)) return {{ error: 'count 必须 ≥1' }}; let n=0;"
            " for (let i=0;i<N;i++) { const th = 2*Math.PI*i/N;"
            f"  const x = {a['cx']} + {a['radius']} * Math.cos(th);"
            f"  const y = {a['cy']} + {a['radius']} * Math.sin(th);"
            f"  await eda.pcb_PrimitiveVia.create({lit(a['net'])}, x, y, {a['hole']}, {a['dia']}); n++; }}"
            " return { created: n };")


@op("act_flow_place_grid", "把同一个器件按网格批量放置（器件库 uuid + 行列 + 间距）。",
    {"lib": ps("libraryUuid", "demo-lib"), "uuid": ps("器件 uuid", "demo-device"),
     "x0": pn("起始 X", 1000.0), "y0": pn("起始 Y", 1000.0),
     "dx": pn("列间距 mil", 500.0), "dy": pn("行间距 mil", 500.0),
     "cols": pn("列数", 2.0), "rows": pn("行数", 2.0), "layer": pl("贴装层", "TOP"), "rotation": pn("旋转角", 0.0)})
def _(a):
    return (f"const cols={int(a['cols'])}, rows={int(a['rows'])}; if(cols<1||rows<1) return {{error:'行列需≥1'}};"
            " const ids=[];"
            " for (let r=0;r<rows;r++) for (let c=0;c<cols;c++) {"
            f"  const o = await eda.pcb_PrimitiveComponent.create({{libraryUuid:{lit(a['lib'])}, uuid:{lit(a['uuid'])}}}, {layer(a['layer'])}, {a['x0']} + c*{a['dx']}, {a['y0']} + r*{a['dy']}, {a['rotation']}, false);"
            "  try { ids.push(o.getState_PrimitiveId()); } catch(e) {}"
            " } return { created: ids.length, ids: ids };")


@op("act_flow_list_components", "列出 PCB 上所有器件（位号/坐标/角度/id），供 AI 定位与后续操作。")
def _(a):
    return ("const arr = await eda.pcb_PrimitiveComponent.getAll(); const out=[];"
            " for (const o of (arr||[])) { try {"
            "  out.push({ id: o.getState_PrimitiveId(), designator: o.getState_Designator(),"
            "    x: o.getState_X(), y: o.getState_Y(), rotation: o.getState_Rotation() });"
            " } catch(e) {} } return { count: out.length, components: out };")


def _find_comp_js(designator: str, rest: str) -> str:
    return ("const arr = await eda.pcb_PrimitiveComponent.getAll();"
            " let found=null;"
            " for (const o of (arr||[])) { try { if (o.getState_Designator() === " + lit(designator) + ") { found=o; break; } } catch(e){} }"
            " if (!found) return { error: '未找到位号 " + designator + "' };" + rest)


@op("act_flow_find_component", "按位号查器件（返回 id、坐标、角度）。", {"designator": ps("位号", "R1")})
def _(a):
    return _find_comp_js(a["designator"],
                         " return { id: found.getState_PrimitiveId(), designator: found.getState_Designator(),"
                         " x: found.getState_X(), y: found.getState_Y(), rotation: found.getState_Rotation() };")


@op("act_flow_move_component", "按位号平移器件 (dx,dy) mil。",
    {"designator": ps("位号", "R1"), "dx": pn("ΔX", 100.0), "dy": pn("ΔY", 0.0)})
def _(a):
    return _find_comp_js(a["designator"],
                         " const id=found.getState_PrimitiveId();"
                         f" await eda.pcb_PrimitiveComponent.modify(id, {{ x: found.getState_X() + {a['dx']}, y: found.getState_Y() + {a['dy']} }});"
                         " return { ok: true, primitiveId: id };")


@op("act_flow_rotate_component", "按位号旋转器件指定角度（相对当前角）。",
    {"designator": ps("位号", "R1"), "angle": pn("角度", 90.0)})
def _(a):
    return _find_comp_js(a["designator"],
                         " const id=found.getState_PrimitiveId();"
                         f" await eda.pcb_PrimitiveComponent.modify(id, {{ rotation: (found.getState_Rotation() + {a['angle']}) % 360 }});"
                         " return { ok: true, primitiveId: id };")


@op("act_flow_delete_component", "按位号删除器件（破坏性）。", {"designator": ps("位号", "R1")})
def _(a):
    return _find_comp_js(a["designator"],
                         " const id=found.getState_PrimitiveId();"
                         " const r = await eda.pcb_PrimitiveComponent.delete(id);"
                         " return { ok: !!r, primitiveId: id };")
