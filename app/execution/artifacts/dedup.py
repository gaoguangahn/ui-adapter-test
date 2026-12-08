"""在同一目标的代表图中，先比较页面信息，再确认视觉差异。"""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .controls import ControlSnapshot


def similar_controls(left: ControlSnapshot, right: ControlSnapshot) -> bool:
    if left.location != right.location:
        return False
    common = (left.controls & right.controls).total()
    total = (left.controls | right.controls).total()
    return common > 0.94 * total


def read_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as frame:
        return np.asarray(frame.convert("RGB"))


def visually_duplicate(left: np.ndarray, right: np.ndarray) -> bool:
    if left.shape != right.shape:
        return False
    changed = (cv2.absdiff(left, right).max(axis=2) > 12).astype(np.uint8)
    if changed.mean() >= 0.001:
        return False
    height, width = (min(32, length) for length in changed.shape)
    fractions = cv2.boxFilter(changed, cv2.CV_32F, (width, height), anchor=(0, 0))
    valid = fractions[:changed.shape[0] - height + 1, :changed.shape[1] - width + 1]
    return valid.max() < 0.10


class ScreenshotDeduplicator:
    def __init__(self, directory: Path):
        self.directory = directory
        self._representatives: list[tuple[ControlSnapshot, str]] = []

    def find_duplicate(self, snapshot: ControlSnapshot | None, image: Path) -> str | None:
        if snapshot is None or not snapshot.controls:
            return None
        current = None
        for previous, candidate in reversed(self._representatives):
            if similar_controls(previous, snapshot):
                if current is None:
                    current = read_rgb(image)
                if visually_duplicate(current, read_rgb(self.directory / candidate)):
                    return candidate
        return None

    def add_representative(self, image: str, snapshot: ControlSnapshot | None) -> None:
        if snapshot is not None and snapshot.controls:
            self._representatives.append((snapshot, image))
