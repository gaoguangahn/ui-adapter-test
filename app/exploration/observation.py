"""将 Android UI 树转换为有界的控件列表，同时保留执行端的定位信息。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import islice

import cv2
import numpy as np
from lxml import etree

from ..devices.adb import AdbDriver

_BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
Bounds = tuple[int, int, int, int]
MAX_CONTROLS = 40
MAX_PAGE_TEXT = 12


@dataclass(frozen=True)
class Control:
    id: str
    role: str
    label: str
    value: str
    states: tuple[str, ...]
    bounds: Bounds
    selector: dict[str, str]
    parent_label: str
    row_label: str = ""
    row_resource_id: str = ""
    secure: bool = False
    in_list: bool = False
    child_text: str = ""

    @property
    def identity(self) -> tuple:
        return (self.role, self.label, self.child_text, self.parent_label, self.row_label,
                self.row_resource_id, self.bounds, tuple(self.selector.items()))

    def describe(self) -> str:
        parts = [self.id, self.role, self.label or "未命名控件", *self.states]
        if self.row_label or self.parent_label:
            parts.append(f"所在区域={self.row_label or self.parent_label}")
        if self.value:
            parts.append(f"值={self.value}")
        if self.child_text:
            parts.append(f"内含文字={self.child_text}")
        return " | ".join(parts)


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
            "controls": [control.describe() for control in self.controls[:MAX_CONTROLS]],
            "text": [f"t{index} | {text}" for index, text in enumerate(self.text[:MAX_PAGE_TEXT], 1)],
            "truncated": len(self.controls) > MAX_CONTROLS or len(self.text) > MAX_PAGE_TEXT,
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
    labels = []
    secure_regions = []
    child_labels = {}
    for node in root.iter("node"):
        bounds = _visible_bounds(node, size)
        if bounds is None:
            continue
        secure = node.get("password") == "true"
        if secure:
            secure_regions.append(bounds)
        states = _states(node)
        if not states:
            label = _label(node)
            if label:
                parent = next((parent for parent in node.iterancestors("node")
                               if parent.get("clickable") == "true" or parent.get("long-clickable") == "true"), None)
                if parent is None:
                    labels.append(label)
                else:
                    child_labels.setdefault(parent, []).append(label)
            continue
        controls.append((node, bounds, states))
    nodes = tuple(
        _control(node, f"e{index}", bounds, states, child_labels, size)
        for index, (node, bounds, states) in enumerate(controls, start=1)
    )
    return Screen(
        f"obs_{revision}", package, activity, size, nodes,
        tuple(dict.fromkeys(labels)), tuple(secure_regions), True,
    )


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
    if not states:
        return ()
    if node.get("enabled") == "false":
        states.append("不可用")
    if node.get("focused") == "true":
        states.append("已聚焦")
    if node.get("checkable") == "true":
        states.append("已选中" if node.get("checked") == "true" else "未选中")
    return tuple(states)


def _control(node: etree._Element, control_id: str, bounds: Bounds, states: tuple[str, ...],
             child_labels: dict[etree._Element, list[str]], size: tuple[int, int]) -> Control:
    secure = node.get("password") == "true"
    editable = "可编辑" in states
    resource = node.get("resource-id", "")
    label = _label(node)
    child_text = ""
    if editable:
        label = node.get("content-desc") or node.get("hint") or resource.rsplit("/", 1)[-1] or label
    elif not label:
        child_text = " / ".join(dict.fromkeys(child_labels.get(node, [])[:3]))
        label = resource.rsplit("/", 1)[-1]

    parent_label = next((name for parent in node.iterancestors("node") if (name := _label(parent))), "")
    selector = {key: value for key, attr in (
        ("className", "class"), ("resourceId", "resource-id"), ("description", "content-desc"),
        ("text", "text"),
    ) if (value := node.get(attr)) and (key != "text" or not secure)}
    value = node.get("text", "")[:120] if editable and not secure else ""
    role = node.get("class", "控件").rsplit(".", 1)[-1]
    row_label, row_id = _row_context(node, size)
    in_list = any(_is_list(parent) for parent in node.iterancestors("node"))
    return Control(control_id, role, label[:120], value, states, bounds, selector, parent_label,
                   row_label, row_id, secure, in_list, child_text[:120])


def _is_list(node: etree._Element) -> bool:
    return node.get("scrollable") == "true" or node.get("class", "").endswith(("ListView", "GridView", "RecyclerView"))


def _row_context(node: etree._Element, size: tuple[int, int]) -> tuple[str, str]:
    # 从附近的兄弟节点找行标题，在滚动容器边界停止，避免借用其他行的文字。
    branch = node
    nearest = ("", "")
    for container in islice(node.iterancestors("node"), 3):
        parent = container.getparent()
        if _is_list(container) or parent.tag == "hierarchy":
            break
        labels = []
        for sibling in container.iterchildren("node"):
            if sibling is branch:
                continue
            for child in sibling.iter("node"):
                if _states(child) or child.get("password") == "true" or _visible_bounds(child, size) is None:
                    continue
                if label := _label(child):
                    labels.append((label, child.get("resource-id", "").rsplit("/", 1)[-1]))
                    break
        preferred = [label for label, resource in labels if resource.endswith(("title", "label", "name"))]
        names = set(preferred or [label for label, _ in labels])
        if len(names) == 1:
            context = (names.pop(), container.get("resource-id", ""))
            if _is_list(parent):
                return context
            if not nearest[0]:
                nearest = context
        branch = container
    return nearest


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

