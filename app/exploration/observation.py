"""将 Android UI 树转换为有界的控件列表，同时保留执行端的定位信息。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import cv2
import numpy as np
from lxml import etree

from ..devices.adb import AdbDriver

ANDROID_ROLES = {
    "TextView": "text", "EditText": "textbox", "Button": "button",
    "ImageButton": "button", "ImageView": "image", "CheckBox": "checkbox",
    "RadioButton": "radio", "Switch": "switch", "SeekBar": "slider",
    "ListView": "list", "RecyclerView": "list", "ScrollView": "scroll",
}

_BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
Bounds = tuple[int, int, int, int]


@dataclass(frozen=True)
class Control:
    id: str
    parent: str
    role: str
    label: str
    value: str
    states: tuple[str, ...]
    bounds: Bounds
    selector: dict[str, str]

    def describe(self, *, hierarchy=True) -> str:
        parts = [self.id, self.role, self.label, *self.states]
        if self.value and self.value != self.label:
            parts.append(self.value)
        if self.parent and hierarchy:
            parts.append(f"parent={self.parent}")
        if hierarchy and self.selector.get("resourceId"):
            parts.append(f"resource={self.selector['resourceId']}")
        return " | ".join(filter(None, parts))


@dataclass(frozen=True)
class Screen:
    id: str = field(compare=False)
    package: str | None
    activity: str | None
    size: tuple[int, int]
    controls: tuple[Control, ...]
    text: tuple[str, ...]
    secure_regions: tuple[Bounds, ...]
    available: bool

    @property
    def location(self) -> tuple:
        return self.package, self.activity, self.size

    def describe(self) -> dict:
        return {
            "observation_id": self.id,
            "package": self.package,
            "activity": self.activity,
            "tree_available": self.available,
            "controls": [control.describe(hierarchy=False) for control in self.controls],
            "text": list(self.text),
            "truncated": False,
        }


def read_screen(device: AdbDriver, revision: int) -> Screen:
    package, activity = device.top_activity()
    size = device.get_screen_size()
    xml = device.dump_ui_hierarchy(compressed=False)
    if not xml or not xml.strip():
        return Screen(f"obs_{revision}", package, activity, size, (), (), (), False)
    root = etree.fromstring(xml.encode("utf-8"))
    if root.tag != "hierarchy":
        raise ValueError("Android UI 层级缺少 hierarchy 根节点")
    controls = []
    secure_regions = []
    node_ids = {}
    for node in root.iter("node"):
        bounds = _visible_bounds(node, size)
        if bounds is None:
            continue
        secure = node.get("password") == "true"
        if secure:
            secure_regions.append(bounds)
        states = _states(node)
        selector = {key: node.get(attr) for key, attr in (
            ("className", "class"), ("resourceId", "resource-id"),
            ("description", "content-desc"), ("text", "text"),
        ) if node.get(attr) and (key != "text" or not secure)}
        label = _label(node)
        resource = selector.get("resourceId", "")
        if not (states or label or resource):
            continue
        parent = next((node_ids[a] for a in node.iterancestors() if a in node_ids), "")
        local_id = str(len(controls) + 1)
        node_ids[node] = local_id
        role = node.get("class", "控件").rsplit(".", 1)[-1]
        controls.append(Control(local_id, parent, ANDROID_ROLES.get(role, role), label or resource.rsplit("/", 1)[-1],
                                selector.get("text", "")[:160], states, bounds, selector))
    return Screen(f"obs_{revision}", package, activity, size, tuple(controls), (), tuple(secure_regions), True)


def _visible_bounds(node: etree._Element, size: tuple[int, int]) -> Bounds | None:
    match = _BOUNDS.fullmatch(node.get("bounds", ""))
    if match is None or node.get("visible-to-user") == "false":
        return None
    left, top, right, bottom = map(int, match.groups())
    left, top = max(0, left), max(0, top)
    right, bottom = min(size[0], right), min(size[1], bottom)
    return (left, top, right, bottom) if left < right and top < bottom else None


def _label(node: etree._Element) -> str:
    text = "" if node.get("password") == "true" else node.get("text", "")
    return " ".join((node.get("content-desc") or text).split())[:120]


def _states(node: etree._Element) -> tuple[str, ...]:
    role = node.get("class", "").rsplit(".", 1)[-1]
    states = [name for attr, name in (
        ("clickable", "可点击"), ("long-clickable", "可长按"), ("scrollable", "可滚动"),
    ) if node.get(attr) == "true"]
    if role == "EditText" or node.get("editable") == "true":
        states.append("可编辑")
    if node.get("selected") == "true":
        states.append("已选择")
    if node.get("enabled") == "false":
        states.append("不可用")
    if node.get("focused") == "true":
        states.append("已聚焦")
    if node.get("checkable") == "true":
        states.append("已选中" if node.get("checked") == "true" else "未选中")
    return tuple(states)


def capture_screen(device: AdbDriver, screen: Screen) -> np.ndarray:
    image = device.screenshot()
    height, width = image.shape[:2]
    if (width, height) != screen.size:
        raise ValueError("截图尺寸与当前观察不一致，请刷新页面后再截图")
    for left, top, right, bottom in screen.secure_regions:
        image[top:bottom, left:right] = 0
    return image


def encode_screen_jpeg(image: np.ndarray, *, max_edge: int, quality: int) -> tuple[bytes, tuple[int, int]]:
    """等比缩小截图，返回 JPEG 和实际编码尺寸，供坐标映射使用。"""
    height, width = image.shape[:2]
    scale = min(1.0, max_edge / max(width, height))
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("截图编码失败")
    return encoded.tobytes(), (image.shape[1], image.shape[0])


def swipe_region_changed(before: bytes, after: bytes, gesture: dict) -> bool:
    """Compare the gesture area so video playback elsewhere does not mask a stationary toolbar."""
    def gray(image):
        return cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)

    old, new = gray(before), gray(after)
    if old.shape != new.shape:
        return True
    height, width = old.shape
    pad = max(4, round(min(width, height) * 0.035))
    xs = sorted((gesture["start_x"], gesture["end_x"]))
    ys = sorted((gesture["start_y"], gesture["end_y"]))
    region = np.s_[max(0, ys[0]-pad):min(height, ys[1]+pad+1),
                   max(0, xs[0]-pad):min(width, xs[1]+pad+1)]
    return float(cv2.absdiff(old[region], new[region]).mean()) > 2.0
