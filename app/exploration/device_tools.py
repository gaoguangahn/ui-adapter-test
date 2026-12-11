"""把当前观察里的目标解析成 AdbDriver 动作。"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from ..devices.adb import AdbDriver, DeviceRequestTimeout, device_phase
from ..tasks import Cancelled

from .navigation import Navigation, entrance
from .screen_updates import ScreenUpdates
from .targets import TargetHistory, TargetUnavailable
from .runtime import AgentError, Tool, ToolResult
from .observation import (
    Control,
    Screen,
    capture_screen,
    encode_screen_jpeg,
    read_screen,
    swipe_region_changed,
)

_PACKAGE = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+")
_DIRECTIONS = ["up", "down", "left", "right"]
_TARGET = {"type": "string", "description": "模型观察中的节点 ID，例如 n4"}
_NODE_ARGS = {"target": _TARGET}
TARGET_CAPABILITIES = {"click": "可点击", "long_click": "可长按", "input_text": "可编辑", "swipe": "可滚动"}


@dataclass(frozen=True)
class Shot:
    id: str
    size: tuple[int, int]
    location: tuple


@dataclass(frozen=True)
class DeviceAction:
    name: str
    arguments: dict
    screen: Screen | None
    target: Control | None
    executed: bool | str


ObservationCallback = Callable[[Screen, bytes | None, str | None], None]


class DeviceTools:
    def __init__(self, device: AdbDriver, *, vision: bool = False, observation_overhead: int = 0,
                 on_action: Callable[[DeviceAction], None] | None = None,
                 on_observation: ObservationCallback | None = None, stop=None, navigation=None):
        self.navigation = navigation or Navigation()
        self.device = device
        self.vision = vision
        self.on_action = on_action
        self.on_observation = on_observation
        self.stop = stop
        self.revision = 0
        self.updates = ScreenUpdates(observation_overhead)
        self.targets = TargetHistory()
        self.result_picture = False
        self.images = 0
        self.current: Screen | None = None
        self.shot: Shot | None = None
        self.last_preview: bytes | None = None

    def definitions(self) -> list[Tool]:
        return [
            Tool("open_app", "按显示名或 Android 包名打开任务指定的应用。",
                 {"name": {"type": "string", "minLength": 1, "maxLength": 160}}, self.open_app),
            Tool("click", "点击当前观察中的可点击控件。", _NODE_ARGS, self.click),
            Tool("long_click", "长按当前观察中支持长按的控件。", _NODE_ARGS, self.long_click),
            Tool("input_text", "将当前观察中可编辑输入框的内容设为指定文本。",
                 {**_NODE_ARGS, "text": {"type": "string", "maxLength": 2000}}, self.input_text),
            Tool("swipe", "滑动一次。方向指手指移动方向，target 可指定当前滚动容器。",
                 {"target": _TARGET,
                  "direction": {"type": "string", "enum": _DIRECTIONS}}, self.swipe, optional=("target",)),
            Tool("back", "返回上一页或关闭键盘。", {}, self.back),
            Tool("home", "返回设备桌面。", {}, self.home),
            Tool("observe", "立即刷新当前页面。", {}, self.observe),
            Tool("wait", "页面加载或转场时，先短暂等待，再返回一次最新观察。默认等待 1 秒。",
                 {"seconds": {"type": "integer", "enum": [1, 2, 3, 4, 5]}}, self.wait, optional=("seconds",)),
            *([
                Tool("screenshot", "控件信息不足时，重新获取截图和同次控件更新。下一次执行动作后也返回结果图。",
                     {}, self.take_picture),
                Tool("click_at", "点击树中无可定位控件的目标，使用最新截图上的像素坐标。",
                     {"screenshot_id": {"type": "string"}, "x": {"type": "integer"},
                      "y": {"type": "integer"}}, self.click_at),
                Tool("swipe_at", "在最新截图指定的区域滑动。起点和终点均为截图像素坐标，方向是手指移动方向。返回滑动后的截图和控件更新。",
                     {"screenshot_id": {"type": "string"},
                      **{axis: {"type": "integer"} for axis in ("start_x", "start_y", "end_x", "end_y")}},
                     self.swipe_at),
            ] if self.vision else []),
        ]

    def observe(self, *, picture: bool = False, action_picture: bool = False, action: str = "") -> ToolResult:
        opening = self.current is None
        self.revision += 1
        self.current = self.updates.bind(self.read_current())
        if self.shot and self.shot.location != self.current.location:
            self.shot = None
        interactive = any("不可用" not in n.states and set(n.states).intersection(TARGET_CAPABILITIES.values())
                          for n in self.current.controls)
        requested = picture or (self.vision and opening and not interactive)
        data = self.updates.present(self.current, pixels=requested or action_picture)
        self.targets.remember(self.current, self.updates.listed)
        result = self._observe_image(self.current, data, action=action, send_image=requested or action_picture)
        if requested and result.image is not None:
            self.result_picture = True
        return result

    def wait(self, seconds: int = 1) -> ToolResult:
        (self.stop.delay if self.stop else time.sleep)(seconds)
        return self.observe()

    def take_picture(self) -> ToolResult:
        return self.observe(picture=True)

    def open_app(self, name: str) -> ToolResult:
        return self.perform("open_app", {"name": name.strip()})

    def click(self, target: str) -> ToolResult:
        return self._targeted("click", target)

    def long_click(self, target: str) -> ToolResult:
        return self._targeted("long_click", target)

    def input_text(self, target: str, text: str) -> ToolResult:
        return self._targeted("input_text", target, {"text": text})

    def swipe(self, direction: str, target: str | None = None) -> ToolResult:
        return self._targeted("swipe", target, {"direction": direction})

    def back(self) -> ToolResult:
        return self.perform("back", {})

    def home(self) -> ToolResult:
        return self.perform("home", {})

    def click_at(self, screenshot_id: str, x: int, y: int) -> ToolResult:
        return self.perform("click_at", {"screenshot_id": screenshot_id, "x": x, "y": y})

    def swipe_at(self, screenshot_id: str, start_x: int, start_y: int, end_x: int, end_y: int) -> ToolResult:
        return self.perform("swipe_at", {"screenshot_id": screenshot_id, "start_x": start_x,
                                        "start_y": start_y, "end_x": end_x, "end_y": end_y})

    def _targeted(self, name: str, target: str | None,
                  arguments: dict | None = None) -> ToolResult:
        def resolve() -> tuple[Screen, Control | None]:
            if target is None:
                return self.current, None
            return self.current, self.targets.current_target(target, TARGET_CAPABILITIES[name])

        params = dict(arguments or {})
        if target is not None:
            params["target"] = target
        return self.perform(name, params, resolve=resolve)

    def perform(self, name: str, arguments: dict, *,
                resolve: Callable[[], tuple[Screen, Control | None]] | None = None) -> ToolResult:
        """实时工具和缓存回放共享设备调用、状态采集和动作记录。"""
        before = self.current
        previous = before
        control = None
        try:
            if resolve is not None:
                previous, control = resolve()
            self._dispatch(name, arguments, control, previous)
        except TargetUnavailable as exc:
            outcome = {"ok": False, "executed": False, "reason": str(exc)}
        except DeviceRequestTimeout as exc:
            raise AgentError(str(exc)) from exc
        except (AgentError, Cancelled):
            raise
        except Exception as exc:
            outcome = {"ok": False, "executed": "unknown",
                       "reason": f"设备动作失败（{type(exc).__name__}），请先检查当前页面"}
        else:
            outcome = {"ok": True, "executed": True}
            (self.stop.delay if self.stop else time.sleep)(1)
        if name == "swipe" and outcome["executed"] is not False:
            outcome["swipe_scope"] = "control" if control is not None else "viewport"
        if self.on_action is not None:
            self.on_action(DeviceAction(name, arguments, previous, control, outcome["executed"]))
        preview_size = self.shot.size if self.shot else None
        if outcome["executed"] is not False:
            self.shot = None
        prior_preview = self.last_preview
        include_picture = (self.result_picture or name == "swipe_at") and outcome["executed"] is not False
        if include_picture:
            self.result_picture = False
        if outcome["executed"] is True and name in ("click", "click_at"):
            if name == "click_at" and before is not None:
                # Resolve the tapped control against the observation used for this action.
                width, height = preview_size
                x = arguments["x"] * before.size[0] / width
                y = arguments["y"] * before.size[1] / height
                hits = [c for c in before.controls if entrance(c) and c.bounds[0] <= x < c.bounds[2]
                        and c.bounds[1] <= y < c.bounds[3]]
                control = min(hits, key=lambda c: (c.bounds[2]-c.bounds[0]) * (c.bounds[3]-c.bounds[1]), default=None)
            self.navigation.trigger = entrance(control)
        observation = self.observe(action_picture=include_picture, action=name if outcome["executed"] is not False else "")
        if name == "swipe_at" and include_picture and prior_preview and observation.image:
            outcome["swipe_region_changed"] = swipe_region_changed(prior_preview, observation.image, arguments)
        if before is not None and before.available and self.current is not None and self.current.available:
            outcome["semantic_changed"] = before != self.current
        return ToolResult(outcome | {"observation": observation.data}, observation.image)

    def _dispatch(self, name: str, arguments: dict, control: Control | None, screen: Screen | None) -> None:
        if name == "open_app":
            app = arguments["name"]
            launch = self.device.start_pkg if _PACKAGE.fullmatch(app) else self.device.start_app
            launch(app)
        elif name == "back":
            self.device.back()
        elif name == "home":
            self.device.home()
        elif name == "click_at":
            self.device.click(point=self._device_point(**arguments))
        elif name == "swipe_at":
            shot = arguments["screenshot_id"]
            start = self._device_point(shot, arguments["start_x"], arguments["start_y"])
            end = self._device_point(shot, arguments["end_x"], arguments["end_y"])
            if start == end:
                raise TargetUnavailable("滑动起点和终点重合")
            self.device.swipe(start=start, end=end)
        elif name == "swipe":
            self._swipe(arguments["direction"], control, screen)
        elif name in ("click", "long_click", "input_text") and control is not None:
            if not self.device.act_on_node(control.selector, control.bounds, name, arguments.get("text")):
                if self.stop:
                    self.stop.check()
                with device_phase("重新定位控件"):
                    fresh = self.read_current()
                    target = self.targets.resolve(arguments["target"], fresh, TARGET_CAPABILITIES[name])
                if self.stop:
                    self.stop.check()
                if not self.device.act_on_node(target.selector, target.bounds, name, arguments.get("text")):
                    raise TargetUnavailable("执行前目标已离开，请按最新观察选择")
        else:
            raise TargetUnavailable("设备动作缺少有效目标")

    def _swipe(self, direction: str, control: Control | None, screen: Screen | None) -> None:
        if control is None:
            if screen is None:
                raise TargetUnavailable("滑动前需要一次界面观察")
            left, top, right, bottom = 0, 0, *screen.size
        else:
            left, top, right, bottom = control.bounds
        x, y = (left + right) // 2, (top + bottom) // 2
        dx, dy = (right - left) // 3, (bottom - top) // 3
        start, end = {
            "up": ((x, y + dy), (x, y - dy)), "down": ((x, y - dy), (x, y + dy)),
            "left": ((x + dx, y), (x - dx, y)), "right": ((x - dx, y), (x + dx, y)),
        }[direction]
        if start == end:
            raise TargetUnavailable("当前区域太小，无法滑动")
        self.device.swipe(start=start, end=end)

    def _device_point(self, screenshot_id: str, x: int, y: int) -> tuple[int, int]:
        if self.shot is None or screenshot_id != self.shot.id or self.current is None:
            raise TargetUnavailable("截图已失效，请获取最新截图")
        width, height = self.shot.size
        if not (0 <= x < width and 0 <= y < height):
            raise TargetUnavailable("坐标超出截图范围")
        screen_width, screen_height = self.current.size
        px, py = x * screen_width // width, y * screen_height // height
        return px, py

    def read_current(self) -> Screen:
        try:
            return read_screen(self.device, self.revision)
        except DeviceRequestTimeout as exc:
            raise AgentError(str(exc)) from exc
        except Exception as exc:
            raise AgentError(f"读取 Android 页面失败（{type(exc).__name__}）") from exc

    def _observe_image(self, screen: Screen, data: dict, *, action: str, send_image: bool) -> ToolResult:
        if send_image and not screen.available:
            data["image_unavailable"] = "控件树不可用，无法确认送模图中的密码区域"
            send_image = False

        # 归档图和模型预览共用同一次抓取，分别从设备原图缩放。
        frame = None
        archive_image = None
        error = None
        if send_image or self.on_observation is not None:
            try:
                frame = capture_screen(self.device, screen)
                if self.on_observation is not None:
                    archive_image, _ = encode_screen_jpeg(frame, max_edge=1440, quality=90)
            except Exception as exc:
                error = f"截图失败（{type(exc).__name__}）"
        route = self.navigation.observe(screen, action)
        data["navigation"] = dict(route)
        self.updates.full["navigation"] = dict(route)
        if self.on_observation is not None:
            self.on_observation(screen, archive_image, error)
        if not send_image:
            return ToolResult(data)
        if frame is None:
            return ToolResult(data | {"image_unavailable": error})
        try:
            image, size = encode_screen_jpeg(frame, max_edge=768, quality=82)
        except Exception as exc:
            return ToolResult(data | {"image_unavailable": f"截图失败（{type(exc).__name__}）"})
        if self.last_preview is not None:
            data["pixels_changed_since_last_image"] = image != self.last_preview
        self.last_preview = image
        self.images += 1
        self.shot = Shot(f"img_{self.images}", size, screen.location)
        return ToolResult(data | {"screenshot_id": self.shot.id, "screenshot_size": size}, image)
