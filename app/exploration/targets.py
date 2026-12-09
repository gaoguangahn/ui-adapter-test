"""Resolve model-visible node references against fresh Android observations."""

import re
from collections import defaultdict, deque
from dataclasses import dataclass

from .observation import Control, Screen


class TargetUnavailable(ValueError):
    """The requested action has not been dispatched."""


_UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", re.I)
_MINTED = re.compile(r"(?=.*\d)(?=.*[a-f])[a-f0-9]{8,}|(?=(?:\D*\d){2})(?=.*[A-Za-z])[A-Za-z0-9]{8,}|1[5-9]\d{8}(?:\d{3})?", re.I)


def resource_shape(resource):
    parts = re.split(r"([-_:./]+)", _UUID.sub("#", resource))
    return "".join("#" if _MINTED.fullmatch(part) else part for part in parts)


@dataclass(frozen=True)
class Descriptor:
    role: str
    name: str
    text: str
    child_labels: tuple
    resource: str

    def keys(self):
        semantic = self.role, self.name, self.text, self.child_labels
        yield ("strict", semantic, self.resource)
        if any(semantic[1:]):
            yield ("semantic", semantic)
        elif self.resource:
            shape = resource_shape(self.resource)
            if shape != self.resource:
                yield ("shape", self.role, shape)



class TargetIndex:
    def __init__(self, screen: Screen):
        self.location = screen.location
        self.nodes = {node.id: node for node in screen.controls}
        self.keys = {}
        self.groups = defaultdict(list)
        children = defaultdict(list)
        for node in reversed(screen.controls):
            label = node.selector.get("description") or node.selector.get("text")
            if node.parent:
                children[node.parent].extend([label] if label else children[node.id][:3])
        for node in screen.controls:
            fields = node.selector
            name = fields.get("description", "")
            text = "" if "可编辑" in node.states else fields.get("text", "")
            hints = () if name or text else tuple(children[node.id][:3])
            desc = Descriptor(node.role, name, text, hints, fields.get("resourceId", ""))
            keys = tuple(desc.keys())
            self.keys[node.id] = keys
            for key in keys:
                self.groups[key].append(node.id)

        self.positions = {(key, target): position for key, group in self.groups.items()
                          for position, target in enumerate(group)}

    def match(self, target, latest):
        for key in self.keys[target]:
            candidates = latest.groups.get(key, ())
            if not candidates:
                continue
            previous = self.groups[key]
            if len(candidates) != len(previous):
                return None, "同类目标数量已变化，无法唯一定位"
            position = self.positions[key, target]
            return latest.nodes[candidates[position]], ""
        return None, "目标已不在当前页面"


class TargetHistory:
    def __init__(self):
        self.recent = deque(maxlen=8)

    def remember(self, screen, shown):
        if not screen.available or (self.recent and self.recent[-1][0].location != screen.location):
            self.recent.clear()
        if screen.available:
            self.recent.append((TargetIndex(screen), frozenset(shown)))

    def current_target(self, target: str, capability: str) -> Control:
        target = target.removeprefix("#")
        if self.recent:
            latest, shown = self.recent[-1]
            if target in shown:
                return self._check(latest.nodes[target], capability)
            return self._relocate(target, latest, capability)
        raise TargetUnavailable("界面没有控件观察，请先观察当前页面")

    def resolve(self, target: str, live: Screen, capability: str) -> Control:
        if not live.available:
            raise TargetUnavailable("当前页面没有可用的控件树")
        return self._relocate(target.removeprefix("#"), TargetIndex(live), capability)

    def _relocate(self, target, latest, capability):
        origin = next((index for index, shown in reversed(self.recent) if target in shown), None)
        if origin is None or origin.location != latest.location:
            raise TargetUnavailable("当前页面无法定位该节点，请查看最新观察")
        node, reason = origin.match(target, latest)
        if node is None:
            raise TargetUnavailable(reason + "，请查看最新观察")
        return self._check(node, capability)

    @staticmethod
    def _check(node, capability):
        if capability not in node.states or "不可用" in node.states:
            raise TargetUnavailable("目标当前不支持该操作")
        return node
