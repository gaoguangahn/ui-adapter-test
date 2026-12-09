"""在本轮采集截图，并在用例结束后归档有效图和无效图。"""

from hashlib import sha256
from logging import WARNING
from pathlib import Path
from uuid import uuid4

from ...diagnostics import event, log_context
from ...exploration.observation import Screen
from ...storage.files import atomic_write_json, now
from ...storage.schemas import AppTestResult

from .controls import control_snapshot
from .dedup import ScreenshotDeduplicator


class InspectionArtifacts:
    def __init__(self, case_dir: Path, application: dict, serial: str, model: str, scene: dict,
                 run_id: str, run_started: str):
        self.case_dir = case_dir
        self.goals = [{"goal": goal, "status": "pending", "observations": [], "turns": []} for goal in scene["goals"]]
        self.result = AppTestResult(run_id, run_started, application["name"], application["package"], serial, model,
                                    {"id": scene["id"], "name": scene["name"]}, now(), self.goals)
        self._staging = case_dir / f".screens-{uuid4().hex}"
        self._screenshots: list[list[tuple[dict, Path]]] = [[] for _ in self.goals]
        self._archive_dirs = {"valid": case_dir / "screens", "invalid": case_dir / "invalid_screens"}
        self._counts = dict.fromkeys(self._archive_dirs, 0)

    def record_observation(self, index: int, screen: Screen, image: bytes | None, error: str | None) -> None:
        observation = screen.describe() | {"screen_size": screen.size}
        if image is None:
            observation["screenshot_error"] = error
            event("截图采集失败", level=WARNING, observation=screen.id, reason=error)
        else:
            self._staging.mkdir(exist_ok=True)
            pending = self._staging / f"{index + 1}_{screen.id}.jpg"
            pending.write_bytes(image)
            observation["screenshot"] = pending.relative_to(self.case_dir).as_posix()
            self._screenshots[index].append((observation, pending))
        self.goals[index]["observations"].append(observation)

    def archive(self) -> None:
        for directory in self._archive_dirs.values():
            directory.mkdir(exist_ok=True)
        for index, (goal, screenshots) in enumerate(zip(self.goals, self._screenshots), 1):
            with log_context(goal=index):
                self._archive_goal(goal["turns"], screenshots)
        if self._staging.exists():
            self._staging.rmdir()
        event("截图归档完成", saved=self._counts["valid"], excluded=self._counts["invalid"])

    def _archive_goal(self, turns: list[dict], screenshots: list[tuple[dict, Path]]) -> None:
        labels = {}
        outcomes = {}
        for turn in turns:
            if label := turn.get("observation_label"):
                labels[label["observation_id"]] = label["label"]
            result = turn.get("result", {})
            if observed := result.get("observation"):
                outcomes[observed["observation_id"]] = result

        deduplicator = ScreenshotDeduplicator(self.case_dir)
        exact_matches = {}
        previous = None
        for observation, pending in screenshots:
            snapshot = control_snapshot(observation)
            observation["controls_changed"] = (
                snapshot.controls != previous.controls if snapshot is not None and previous is not None else None
            )
            previous = snapshot
            observation_id = observation["observation_id"]
            label = labels.get(observation_id)
            if label is not None:
                observation["model_label"] = label
            if label == "invalid":
                self._move_screenshot(observation, pending, "invalid", "model_rejected")
                continue

            fingerprint = (observation["package"], observation["activity"], sha256(pending.read_bytes()).digest())
            representative = exact_matches.get(fingerprint)
            reason = "same_image"
            if representative is None:
                representative = deduplicator.find_duplicate(snapshot, pending)
                outcome = outcomes.get(observation_id, {})
                if outcome.get("executed") is False:
                    reason = "rejected_action_duplicate"
                elif outcome.get("semantic_changed") is False:
                    reason = "unchanged_after_action"
                else:
                    reason = "visually_similar"
            if representative is not None:
                observation["duplicate_of"] = representative
                self._move_screenshot(observation, pending, "invalid", reason)
            else:
                reason = "model_kept" if label == "valid" else "new_observation"
                path = self._move_screenshot(observation, pending, "valid", reason)
                exact_matches[fingerprint] = path
                deduplicator.add_representative(path, snapshot)

    def _move_screenshot(self, observation: dict, pending: Path, status: str, reason: str) -> str:
        self._counts[status] += 1
        destination = self._archive_dirs[status] / f"{self._counts[status]:04d}.jpg"
        pending.replace(destination)
        path = destination.relative_to(self.case_dir).as_posix()
        observation.update(screenshot=path, screenshot_status=status, screenshot_reason=reason)
        event("截图归档", observation=observation["observation_id"], image=path, status=status,
              reason=reason, representative=observation.get("duplicate_of"))
        return path

    def save(self) -> None:
        data = vars(self.result) | {"goals": [self._saved_goal(goal) for goal in self.goals]}
        atomic_write_json(self.case_dir / "test.json", data)

    @staticmethod
    def _saved_goal(goal: dict) -> dict:
        fields = ("goal", "status", "summary", "error", "stop_reason", "duration_s")
        images = ("screenshot", "screenshot_status", "screenshot_reason", "duplicate_of", "screenshot_error")
        return {key: goal[key] for key in fields if goal.get(key) is not None} | {
            "screenshots": [{key: observation[key] for key in images if key in observation}
                            for observation in goal["observations"] if "screenshot_status" in observation or "screenshot_error" in observation],
        }

