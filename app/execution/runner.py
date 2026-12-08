from dataclasses import asdict
from datetime import datetime
from functools import partial

from ..devices.adb import AdbDriver
from ..exploration.explore import explore
from ..model.client import ChatModel
from ..storage.files import atomic_write_json, new_result_directory, now, safe_name, uid
from ..storage.schemas import RunOutcome
from .artifacts.store import InspectionArtifacts


def run_app(device, application, scene, directory, config, progress, run_id, run_started):
    package = application["package"]
    goals = scene["goals"]
    artifacts = InspectionArtifacts(directory, application, device.serial, config.model, scene, run_id, run_started)
    artifacts.save()
    coverage = []
    try:
        device.start_pkg(package)
        with ChatModel(config) as client:
            for index, goal in enumerate(goals):
                progress(f"{package} · {index + 1}/{len(goals)} · {goal}")
                entry = artifacts.goals[index]
                entry["status"] = "running"
                artifacts.save()
                result = explore(device, client, package, goal, coverage, partial(artifacts.record_observation, index))
                entry.update(asdict(result))
                coverage.append(result.summary)
                artifacts.save()
        artifacts.result.status = ("blocked" if any(item["status"] == "blocked" for item in artifacts.goals)
                                   else "completed")
    except Exception as exc:
        artifacts.result.status = "error"
        artifacts.result.error = str(exc)
        running = next((item for item in artifacts.goals if item["status"] == "running"), None)
        if running is not None:
            running.update(status="error", error=str(exc))
        progress(f"{package} · {exc}")
    finally:
        artifacts.result.ended = now()
        artifacts.archive()
        artifacts.save()
    return artifacts.result


def execute(serial, scenes, config, results, progress=print, on_app=None, *, name=""):
    started = datetime.now().astimezone()
    outcome = RunOutcome(uid())
    run_started = started.isoformat(timespec="seconds")
    stamp = f"{started:%Y-%m-%d_%H%M%S}"
    try:
        device = AdbDriver(serial)
        outcome.directory = new_result_directory(results, f"{stamp}_{safe_name(name)}")
        atomic_write_json(outcome.directory / "run.json",
                          {"id": outcome.run_id, "started": run_started, "serial": serial})
        for scene in scenes:
            directory = new_result_directory(outcome.directory, safe_name(scene["name"]))
            for application in scene["apps"]:
                folder = new_result_directory(directory, safe_name(application["name"]))
                result = run_app(device, application, scene, folder, config, progress, outcome.run_id, run_started)
                images = folder / "screens"
                if result.status != "completed":
                    outcome.status = "partial"
                if on_app and any(images.iterdir()):
                    on_app(images)
    except Exception as exc:
        outcome.status, outcome.error = "error", str(exc)
        progress(str(exc))
    return outcome
