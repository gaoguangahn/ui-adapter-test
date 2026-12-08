from dataclasses import dataclass, field
from pathlib import Path

from ..review.records import reports
from ..review.service import source_images
from ..storage.files import read


@dataclass
class AppResult:
    directory: Path
    scene_id: str
    scene: str
    name: str
    status: str
    images: list[dict]
    reviews: list[dict]
    screenshots: Path

    @property
    def key(self):
        return str(self.directory)

    def report(self, batch_id=""):
        if batch_id:
            return next((item for item in self.reviews if item["id"] == batch_id), None)
        return next((item for item in self.reviews if item["status"] in ("completed", "partial")), None)

    def refresh(self):
        self.reviews = reports(self.directory)


@dataclass
class TestResult:
    id: str
    started: str
    serial: str
    apps: list[AppResult] = field(default_factory=list)
    name: str = ""
    directory: Path | None = None

    @property
    def scenes(self):
        return list(dict.fromkeys(app.scene for app in self.apps))


def read_app(manifest, data):
    scene = data["scene"]
    directory = manifest.parent
    pictures = directory / "screens"
    images = source_images(pictures)[1] if pictures.is_dir() else []
    return AppResult(directory, scene["id"], scene["name"], data["app_name"],
                     data["status"], images, reports(directory), pictures)


def scan_results(root: Path) -> list[TestResult]:
    runs = []
    for marker in root.glob("*/run.json"):
        directory = marker.parent
        try:
            data = read(marker)
            batch = TestResult(directory.name, data["started"], data["serial"],
                               name=directory.name, directory=directory)
        except (OSError, ValueError, KeyError):
            continue
        for manifest in sorted(directory.glob("*/*/test.json")):
            try:
                batch.apps.append(read_app(manifest, read(manifest)))
            except (OSError, ValueError, KeyError):
                continue
        runs.append(batch)

    previous = {}
    for manifest in sorted(root.glob("*/*/test.json")):
        try:
            data = read(manifest)
            identifier = data["run_id"]
            app = read_app(manifest, data)
            batch = previous.setdefault(identifier, TestResult(
                identifier, data["run_started"], data["serial"], name=manifest.parent.parent.name))
            batch.apps.append(app)
        except (OSError, ValueError, KeyError):
            continue
    return sorted([*runs, *previous.values()], key=lambda batch: (batch.started, batch.id), reverse=True)


def issue(item):
    return item["status"] == "issue" and item.get("decision") != "false_positive"


def app_label(app, batch_id=""):
    record = app.report(batch_id)
    if not record:
        return "未审核"
    total = sum(issue(item) for item in record["images"])
    if record["status"] == "running":
        return "审核中"
    if record["status"] == "partial":
        return f"{total} 张问题图 · 部分失败" if total else "部分失败"
    return f"{total} 张问题图" if total else "未发现问题"
