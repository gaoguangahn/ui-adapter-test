import os
import sys
from dataclasses import asdict
from pathlib import Path

from .files import atomic_write_json, read
from .schemas import AppSettings


def program_directory():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


class Locations:
    def __init__(self):
        self.config_directory = program_directory() / "config"
        self.settings_path = self.config_directory / "settings.json"
        defaults = asdict(AppSettings())
        saved = read(self.settings_path) if self.settings_path.exists() else {}
        self.settings = defaults | {key: value for key, value in saved.items() if key in defaults}
        self.previous_review_plan = saved.get("review_plan_id", "") if "review_issue_ids" not in saved else ""

    @property
    def default_results(self):
        return Path(self.settings.get("results") or program_directory() / "data")

    def save(self, **changes):
        settings = self.settings | changes
        atomic_write_json(self.settings_path, settings)
        self.settings = settings


def prepare_results(path):
    directory = Path(path).expanduser().resolve()
    if os.name == "nt" and directory.drive.casefold() == "c:":
        raise ValueError("请选择非 C 盘的结果保存位置。")
    directory.mkdir(parents=True, exist_ok=True)
    return directory
