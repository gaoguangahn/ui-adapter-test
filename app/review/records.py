from dataclasses import dataclass
from pathlib import Path

from ..storage.files import atomic_write_json, read
from ..storage.issues import imported_definitions


@dataclass(frozen=True)
class ReviewRef:
    manifest: Path
    batch_id: str


def reports(directory: Path) -> list[dict]:
    results = []
    for path in directory.glob("review_*.json"):
        try:
            record = read(path)
            if not (record["id"] and record["created"] and definitions(record) and isinstance(record["images"], list)):
                continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        results.append(record)
    return sorted(results, key=lambda result: (result["created"], result["id"]), reverse=True)


def definitions(record):
    if "definitions" in record:
        return record["definitions"]
    return imported_definitions(record["plan"])


def reference(directory: Path, report: dict) -> ReviewRef:
    stamp = report["created"][:19].replace("-", "").replace(":", "").replace("T", "_")
    return ReviewRef(directory / f"review_{stamp}_{report['id']}.json", report["id"])


def load(ref: ReviewRef) -> dict:
    return read(ref.manifest)


def save(ref: ReviewRef, batch: dict) -> None:
    atomic_write_json(ref.manifest, batch)


def image_path(directory: Path, item: dict) -> Path | None:
    relative = Path(item["path"])
    if relative.is_absolute() or relative.drive or ".." in relative.parts:
        return None
    return directory / relative


def read_manual_issues(directory: Path) -> set[str]:
    try:
        return set(read(directory / "manual_issues.json")["images"])
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return set()


def save_manual_issues(directory: Path, paths: set[str]) -> None:
    atomic_write_json(directory / "manual_issues.json", {"images": sorted(paths)})
