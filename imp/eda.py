"""通过 easyeda-api 桥接读取嘉立创EDA 工程信息。

为什么需要这一层
----------------
实测结论（2026-12-10，六层板演示-STM32最小系统）：
工程里的 `getAllPhysicalStackingConfigurations()` 返回 **count: 0**，
`getCurrentPhysicalStackingConfigurationName()` 为空。

也就是说，EDA 工程**只记录了"哪几层是信号层"这种拓扑，没有介质厚度、
没有介电常数、没有铜厚**。这印证了上游方案「受控阻抗所需参数读不到」的说法，
也说明本项目的叠层库不是重复造轮子，而是唯一的信息来源。

所以本模块的职责是：
1. 读出能读的（工程名、铜层数、层拓扑）
2. 明确报告读不到的（介质厚度 / Er / 铜厚 / 物理叠层）
3. 把层数交给叠层库去匹配，而不是伪造一个叠层

依赖：仅标准库（urllib）。桥接未启动时抛 EdaUnavailable，不静默失败。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field

DEFAULT_PORTS = tuple(range(49620, 49630))
HOST = "127.0.0.1"


class EdaUnavailable(RuntimeError):
    """桥接服务不可用，或 EDA 客户端未连接。"""


class EdaCallError(RuntimeError):
    """代码在 EDA 里执行失败。"""


@dataclass
class ProjectProfile:
    """一个工程能读到的全部信息。"""

    project_name: str | None
    project_uuid: str | None
    copper_layer_count: int
    copper_layers: list[dict] = field(default_factory=list)
    physical_stackup: dict | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def has_physical_stackup(self) -> bool:
        return self.physical_stackup is not None

    def as_dict(self) -> dict:
        return {
            "project_name": self.project_name,
            "project_uuid": self.project_uuid,
            "copper_layer_count": self.copper_layer_count,
            "copper_layers": self.copper_layers,
            "has_physical_stackup": self.has_physical_stackup,
            "physical_stackup": self.physical_stackup,
            "notes": self.notes,
        }


class EdaBridge:
    def __init__(self, port: int | None = None, timeout: float = 30.0):
        self.port = port or self._discover_port()
        self.timeout = timeout

    # -- 连接管理 ---------------------------------------------------------

    @staticmethod
    def _discover_port() -> int:
        for port in DEFAULT_PORTS:
            try:
                with urllib.request.urlopen(
                    f"http://{HOST}:{port}/health", timeout=1.0
                ) as r:
                    body = json.loads(r.read().decode("utf-8"))
                if body.get("service") == "easyeda-bridge":
                    return port
            except Exception:
                continue
        raise EdaUnavailable(
            "未找到 easyeda-bridge。请先启动：\n"
            "  cd ~/.workbuddy/skills/easyeda-api && node scripts/bridge-server.mjs\n"
            "然后在 EDA 菜单栏点 API Gateway → 重新连接。"
        )

    def health(self) -> dict:
        try:
            with urllib.request.urlopen(
                f"http://{HOST}:{self.port}/health", timeout=5.0
            ) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise EdaUnavailable(f"桥接无响应（端口 {self.port}）：{exc}") from exc

    def require_eda(self) -> None:
        h = self.health()
        if not h.get("edaConnected"):
            raise EdaUnavailable(
                "桥接已启动，但 EDA 客户端未连接。\n"
                "处理：①确认 EDA 窗口没有被最小化；②在 EDA 菜单栏点 "
                "API Gateway → 重新连接。"
            )

    # -- 执行 -------------------------------------------------------------

    def execute(self, code: str) -> object:
        payload = json.dumps({"code": code}).encode("utf-8")
        req = urllib.request.Request(
            f"http://{HOST}:{self.port}/execute",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                body = json.loads(r.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise EdaUnavailable(f"执行失败，桥接无响应：{exc}") from exc

        if not body.get("success"):
            raise EdaCallError(str(body.get("error") or body))
        return body.get("result")

    # -- 具体读取 ---------------------------------------------------------

    def list_projects(self) -> list[dict]:
        code = (
            "const t = await eda.dmt_Team.getAllTeamsInfo(); const out=[];"
            " for (const team of (t||[])) { const ps = await eda.dmt_Project.getAllProjectsUuid(team.uuid)||[];"
            " for (const u of ps) { const i = await eda.dmt_Project.getProjectInfo(u);"
            " out.push({name: i?.friendlyName||i?.name||'', uuid: u, team: team.friendlyName||team.name||''}); } }"
            " return out;"
        )
        return self.execute(code) or []

    def current_project(self) -> dict | None:
        return self.execute("return await eda.dmt_Project.getCurrentProjectInfo();")

    def open_project(self, uuid: str) -> bool:
        return bool(self.execute(f'return await eda.dmt_Project.openProject("{uuid}");'))

    def read_copper_layers(self) -> dict:
        """读出正在使用的铜层。

        layerStatus == 1 表示该层在工程里启用。未启用的 Inner 层不计入。
        """
        code = (
            "const ls = await eda.pcb_Layer.getAllLayers();"
            " const cu = (ls||[]).filter(l => l.type === 'SIGNAL' && l.layerStatus === 1)"
            "   .map(l => ({id: l.id, name: l.name}));"
            " return { count: cu.length, layers: cu };"
        )
        return self.execute(code) or {"count": 0, "layers": []}

    def read_physical_stackup(self) -> dict | None:
        """读物理叠层配置。多数工程返回空——这不是 bug，是 EDA 的现状。"""
        code = (
            "const name = await eda.pcb_Layer.getCurrentPhysicalStackingConfigurationName();"
            " if (!name) return null;"
            " const cfg = await eda.pcb_Layer.getCurrentPhysicalStackingConfiguration();"
            " return { name, layerCount: cfg?.layerCount ?? null, list: cfg?.list ?? [] };"
        )
        try:
            return self.execute(code)
        except EdaCallError:
            return None

    def profile(self) -> ProjectProfile:
        """读一份工程画像，含"读不到什么"的明确说明。"""
        self.require_eda()
        proj = self.current_project()
        layers = self.read_copper_layers()
        stackup = self.read_physical_stackup()

        notes: list[str] = []
        if not proj:
            notes.append("当前没有打开任何工程，只读到了编辑器状态。")
        if stackup is None:
            notes.append(
                "工程内没有物理叠层配置（介质厚度 / 介电常数 / 铜厚均不可得）。"
                "阻抗计算需改用内置的可下单叠层库，因此本工具的报告必须标注叠层来源。"
            )
        return ProjectProfile(
            project_name=(proj or {}).get("friendlyName"),
            project_uuid=(proj or {}).get("uuid"),
            copper_layer_count=int(layers.get("count", 0)),
            copper_layers=list(layers.get("layers", [])),
            physical_stackup=stackup,
            notes=notes,
        )
