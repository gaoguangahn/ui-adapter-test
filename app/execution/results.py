from dataclasses import dataclass, field
from pathlib import Path

from ..review.records import load, read_manual_issues, reference, reports, save, save_manual_issues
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

    manual_issues: set[str] = field(init=False)

    def __post_init__(self):
        self.manual_issues = read_manual_issues(self.directory)

    @property
    def key(self):
        return str(self.directory)

    def report(self, batch_id=""):
        if batch_id:
            return next((item for item in self.reviews if item["id"] == batch_id), None)
        return self.reviews[0] if self.reviews else None

    def refresh(self):
        self.reviews = reports(self.directory)
        self.manual_issues = read_manual_issues(self.directory)

    def mark_image(self, path, batch_id, is_issue):
        audit = self.report(batch_id)
        if audit and any(image["path"] == path for image in audit["images"]):
            ref = reference(self.directory, audit)
            record = load(ref)
            item = next(image for image in record["images"] if image["path"] == path)
            if item["status"] == "issue":
                item["decision"] = "pending" if is_issue else "false_positive"
            else:
                item["decision"] = "manual_issue" if is_issue else "pending"
            save(ref, record)
        else:
            paths = self.manual_issues | {path} if is_issue else self.manual_issues - {path}
            save_manual_issues(self.directory, paths)
        self.refresh()

    def problem_count(self, audit):
        findings = audit["images"] if audit else ()
        audited = {image["path"] for image in findings}
        manual_paths = self.manual_issues - audited
        manual = sum(image["path"] in manual_paths for image in self.images) if manual_paths else 0
        return sum(issue(image) for image in findings) + manual


@dataclass
class TestResult:
    id: str
    started: str
    serial: str
    apps: list[AppResult] = field(default_factory=list)
    name: str = ""
    directory: Path | None = None
    status: str = ""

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
                               name=directory.name, directory=directory, status=data.get("status", ""))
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
    decision = item.get("decision")
    return decision == "manual_issue" or (item["status"] == "issue" and decision != "false_positive")
