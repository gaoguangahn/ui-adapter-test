from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class AppSettings:
    results: str = ""
    model: str = ""
    automatic_review: bool = False
    review_concurrency: int = 3
    review_issue_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SceneApp:
    name: str
    package: str


@dataclass(frozen=True)
class TestScene:
    id: str
    name: str
    apps: list[SceneApp]
    goals: list[str]


@dataclass(frozen=True)
class IssueDefinition:
    id: str
    name: str
    description: str


@dataclass
class AppTestResult:
    run_id: str
    run_started: str
    app_name: str
    package: str
    serial: str
    model: str
    scene: dict
    created: str
    goals: list[dict]
    ended: str = ""
    status: str = "running"
    error: str = ""


@dataclass
class RunOutcome:
    run_id: str
    directory: Path | None = None
    status: str = "completed"
    error: str = ""


@dataclass
class ReviewBatch:
    id: str
    created: str
    model: str
    definitions: list[dict]
    images: list[dict]
    scope: str
    status: str = "pending"


@dataclass
class ImageReview:
    path: str
    status: str = "pending"
    issues: list[dict] = field(default_factory=list)
    decision: str = "pending"
    error: str = ""
