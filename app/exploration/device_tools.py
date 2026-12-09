"""把当前观察里的目标解析成 AdbDriver 动作。"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from ..devices.adb import AdbDriver

from .runtime import AgentError, Tool, ToolResult
from .observation import (
    MAX_CONTROLS,
    Control,
    Screen,
    capture_screen,
    encode_screen_jpeg,
    read_screen,
)

_PACKAGE = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+")
_DIRECTIONS = ["up", "down", "left", "right"]
_OBSERVATION = {"type": "string", "description": "最新 observation_id"}
_TARGET = {"type": "string", "description": "最新观察中控件的编号，如 e4"}
_NODE_ARGS = {"observation_id": _OBSERVATION, "target": _TARGET}
TARGET_CAPABILITIES = {"click": "可点击", "long_click": "可长按", "input_text": "可编辑", "swipe": "可滚动"}


class TargetUnavailable(ValueError):
    """目标校验失败，设备尚未执行动作。"""


@dataclass(frozen=True)
class Shot:
    id: str
    size: tuple[int, int]


@dataclass(frozen=True)
class DeviceAction:
    name: str
    arguments: dict
    screen: Screen | None
    target: Control | None
    executed: bool | str


ObservationCallback = Callable[[Screen, bytes | None, str | None], None]


class DeviceTools:
    def __init__(self, device: AdbDriver, *, vision: bool = False,
                 on_action: Callable[[DeviceAction], None] | None = None,
                 on_observation: ObservationCallback | None = None, stop=None):
        self.device = device
        self.vision = vision
        self.on_action = on_action
        self.on_observation = on_observation
        self.stop = stop
        self.revision = 0
        self.images = 0
        self.current: Screen | None = None
        self.shot: Shot | None = None

    def definitions(self) -> list[Tool]:
        return [
            Tool("open_app", "按显示名或 Android 包名打开任务指定的应用。",
                 {"name": {"type": "string", "minLength": 1, "maxLength": 160}}, self.open_app),
            Tool("click", "点击当前观察中的可点击控件。", _NODE_ARGS, self.click),
            Tool("long_click", "长按当前观察中支持长按的控件。", _NODE_ARGS, self.long_click),
            Tool("input_text", "将当前观察中可编辑输入框的内容设为指定文本。",
                 {**_NODE_ARGS, "text": {"type": "string", "maxLength": 2000}}, self.input_text),
            Tool("swipe", "滑动一次。方向指手指移动方向，target 可指定当前滚动容器。",
                 {"observation_id": _OBSERVATION, "target": _TARGET,
                  "direction": {"type": "string", "enum": _DIRECTIONS}}, self.swipe, optional=("target",)),
            Tool("back", "返回上一页或关闭键盘。", {}, self.back),
            Tool("home", "返回设备桌面。", {}, self.home),
            Tool("observe", "立即刷新当前页面。", {}, self.observe),
            Tool("wait", "页面加载或转场时，先短暂等待，再返回一次最新观察。默认等待 1 秒。",
                 {"seconds": {"type": "integer", "enum": [1, 2, 3, 4, 5]}}, self.wait, optional=("seconds",)),
            *([
                Tool("screenshot", "控件信息不足时，获取当前页面的截图和对应的控件列表。",
                     {}, self.take_picture),
                Tool("click_at", "点击树中无可定位控件的目标，使用最新截图上的像素坐标。",
                     {"screenshot_id": {"type": "string"}, "x": {"type": "integer"},
                      "y": {"type": "integer"}}, self.click_at),
            ] if self.vision else []),
        ]

    def observe(self, *, picture: bool = False) -> ToolResult:
        self.shot = None
        self.revision += 1
        self.current = self.read_current()
        data = self.current.describe()
        clickable = any("不可用" not in control.states for control in self.current.controls[:MAX_CONTROLS])
        send_image = picture or (self.vision and self.current.available and not clickable and not data["truncated"])
        return self._observe_image(self.current, data, send_image=send_image)

    def wait(self, seconds: int = 1) -> ToolResult:
        (self.stop.delay if self.stop else time.sleep)(seconds)
        return self.observe()

    def take_picture(self) -> ToolResult:
        return self.observe(picture=True)

    def open_app(self, name: str) -> ToolResult:
        return self.perform("open_app", {"name": name.strip()})

    def click(self, observation_id: str, target: str) -> ToolResult:
        return self._targeted("click", observation_id, target)

    def long_click(self, observation_id: str, target: str) -> ToolResult:
        return self._targeted("long_click", observation_id, target)

    def input_text(self, observation_id: str, target: str, text: str) -> ToolResult:
        return self._targeted("input_text", observation_id, target, {"text": text})

    def swipe(self, observation_id: str, direction: str, target: str | None = None) -> ToolResult:
        return self._targeted("swipe", observation_id, target, {"direction": direction})

    def back(self) -> ToolResult:
        return self.perform("back", {})

    def home(self) -> ToolResult:
        return self.perform("home", {})

    def click_at(self, screenshot_id: str, x: int, y: int) -> ToolResult:
        return self.perform("click_at", {"screenshot_id": screenshot_id, "x": x, "y": y})

    def _targeted(self, name: str, observation_id: str, target: str | None,
                  arguments: dict | None = None) -> ToolResult:
        def resolve() -> tuple[Screen, Control | None]:
            if target is None:
                return self._check_observation(observation_id), None
            return self._control(observation_id, target, TARGET_CAPABILITIES[name])

        return self.perform(name, arguments or {}, resolve=resolve)

    def perform(self, name: str, arguments: dict, *,
                resolve: Callable[[], tuple[Screen, Control | None]] | None = None) -> ToolResult:
        """实时工具和缓存回放共享设备调用、状态采集和动作记录。"""
        previous = self.current
        control = None
        try:
            if resolve is not None:
                previous, control = resolve()
            self._dispatch(name, arguments, control, previous)
        except TargetUnavailable as exc:
            outcome = {"ok": False, "executed": False, "reason": str(exc)}
        except AgentError:
            raise
        except Exception as exc:
            outcome = {"ok": False, "executed": "unknown",
                       "reason": f"设备动作失败（{type(exc).__name__}），请先检查当前页面"}
        else:
            outcome = {"ok": True, "executed": True}
            time.sleep(0.2)
        if name == "swipe" and outcome["executed"] is not False:
            outcome["swipe_scope"] = "control" if control is not None else "viewport"
        if self.on_action is not None:
            self.on_action(DeviceAction(name, arguments, previous, control, outcome["executed"]))
        observation = self.observe()
        if previous is not None and previous.available and self.current is not None and self.current.available:
            outcome["semantic_changed"] = previous != self.current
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
            self._click_point(**arguments)
        elif name == "swipe":
            self._swipe(arguments["direction"], control, screen)
        elif name == "click" and control is not None:
            self.device.click(point=_center(control))
        elif name == "long_click" and control is not None:
            self.device.long_click(point=_center(control), duration=2.0)
        elif name == "input_text" and control is not None:
            obj = self.device.find_element(**control.selector)
            if obj is None or obj.count != 1:
                raise TargetUnavailable("输入框无法唯一定位，请重新观察后选择")
            self.device.set_text(arguments["text"], obj=obj)
        else:
            raise TargetUnavailable("设备动作缺少有效目标")

    def _swipe(self, direction: str, control: Control | None, screen: Screen | None) -> None:
        if control is None:
            if screen is None or self.read_current().location != screen.location:
                raise TargetUnavailable("滑动前页面已切换，请重新观察")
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

    def _click_point(self, screenshot_id: str, x: int, y: int) -> None:
        if self.shot is None or screenshot_id != self.shot.id or self.current is None:
            raise TargetUnavailable("截图已失效，请获取最新截图")
        width, height = self.shot.size
        if not (0 <= x < width and 0 <= y < height):
            raise TargetUnavailable("点击坐标超出截图范围")
        screen_width, screen_height = self.current.size
        px, py = x * screen_width // width, y * screen_height // height
        self.device.click(point=(px, py))

    def read_current(self) -> Screen:
        try:
            return read_screen(self.device, self.revision)
        except Exception as exc:
            raise AgentError(f"读取 Android 页面失败（{type(exc).__name__}）") from exc

    def _check_observation(self, observation_id: str) -> Screen:
        if self.current is None or observation_id != self.current.id:
            raise TargetUnavailable("控件来自过期观察，请按最新观察重新选择")
        return self.current

    def _control(self, observation_id: str, target: str, capability: str) -> tuple[Screen, Control]:
        screen = self._check_observation(observation_id)
        requested = next((item for item in screen.controls[:MAX_CONTROLS] if item.id == target), None)
        if requested is None or capability not in requested.states or "不可用" in requested.states:
            raise TargetUnavailable("控件不存在或不支持该操作")
        # Android 的资源 ID 可能被多个列表项共用。按当前前台及节点证据重新核对。
        live = self.read_current()
        matches = [item for item in live.controls if item.identity == requested.identity]
        if live.location != screen.location or len(matches) != 1:
            raise TargetUnavailable("控件已变化或无法唯一定位，请使用新观察")
        control = matches[0]
        if "不可用" in control.states or capability not in control.states:
            raise TargetUnavailable("控件当前状态不允许该操作")
        return live, control

    def _observe_image(self, screen: Screen, data: dict, *, send_image: bool) -> ToolResult:
        if send_image and not screen.available:
            data["image_unavailable"] = "当前控件树不可用"
            send_image = False
        if not send_image and self.on_observation is None:
            return ToolResult(data)

        # 归档图和模型预览共用同一次抓取，分别从设备原图缩放。
        frame = None
        archive_image = None
        error = None
        try:
            frame = capture_screen(self.device, screen)
            if self.on_observation is not None:
                archive_image, _ = encode_screen_jpeg(frame, max_edge=1440, quality=90)
        except Exception as exc:
            error = f"截图失败（{type(exc).__name__}）"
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
        self.images += 1
        self.shot = Shot(f"img_{self.images}", size)
        return ToolResult(data | {"screenshot_id": self.shot.id, "screenshot_size": size}, image)


def _center(control: Control) -> tuple[int, int]:
    left, top, right, bottom = control.bounds
    return (left + right) // 2, (top + bottom) // 2

