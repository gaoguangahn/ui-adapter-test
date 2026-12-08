"""从巡检观察提取控件快照，忽略临时编号和遍历顺序。"""

from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class ControlSnapshot:
    location: tuple[str | None, str | None, tuple[int, int]]
    controls: Counter[str]


def control_snapshot(observation: dict) -> ControlSnapshot | None:
    size = observation.get("screen_size")
    if not observation.get("tree_available") or not size:
        return None
    location = observation.get("package"), observation.get("activity"), tuple(size)
    controls = Counter(summary.split(" | ", 1)[-1] for summary in observation.get("controls", ()))
    return ControlSnapshot(location, controls)
