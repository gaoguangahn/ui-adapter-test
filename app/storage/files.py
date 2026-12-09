"""用同目录临时文件原子更新 JSON 产物。"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4


def uid() -> str:
    return uuid4().hex


def now(timespec="seconds") -> str:
    return datetime.now().astimezone().isoformat(timespec=timespec)


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def safe_name(value: str, limit: int = 70) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")[:limit].rstrip(" .") or "未命名"
    if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9¹²³]", name.split(".", 1)[0], re.IGNORECASE):
        return "_" + name
    return name


def new_result_directory(root: Path, label: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for index in range(1, 1000):
        directory = root / (label if index == 1 else f"{label}-{index:02}")
        try:
            directory.mkdir()
        except FileExistsError:
            continue
        return directory
    raise OSError("无法分配结果目录")


def atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    atomic_write_bytes(path, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"))


def atomic_write_bytes(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_bytes(value)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
