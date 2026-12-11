from dataclasses import asdict
from datetime import datetime
from functools import partial
from logging import ERROR, INFO, WARNING

from ..devices.adb import AdbDriver
from ..diagnostics import event, log_context
from ..exploration.explore import explore
from ..model.client import ChatModel
from ..storage.files import atomic_write_json, new_result_directory, now, safe_name, uid
from ..storage.schemas import RunOutcome
from ..tasks import Cancellation, Cancelled
from .artifacts.store import InspectionArtifacts


def run_app(device, application, scene, directory, config, progress, run_id, run_started, stop):
    package = application["package"]
    goals = scene["goals"]
    artifacts = InspectionArtifacts(directory, application, device.serial, config.model, scene, run_id, run_started)
    artifacts.save()
    coverage = []
    try:
        stop.check()
        event("启动 App")
        device.start_pkg(package)
        event("App 已启动")
        with ChatModel(config, stop) as client:
            for index, goal in enumerate(goals):
                stop.check()
                progress(f"{package} · {index + 1}/{len(goals)} · {goal}")
                entry = artifacts.goals[index]
                entry["status"] = "running"
                artifacts.save()
                with log_context(goal=index + 1):
                    event("执行目标开始", target=goal)
                    try:
                        result = explore(device, client, package, goal, coverage,
                                         partial(artifacts.record_observation, index), stop, navigation=artifacts.navigation)
                    except Exception as exc:
                        event("执行目标异常", level=ERROR, error_type=type(exc).__name__, exc_info=True)
                        raise
                    event("执行目标结束", level=WARNING if result.status != "completed" else INFO,
                          status=result.status, duration_s=round(result.duration_s, 3), reason=result.stop_reason)
                entry.update(asdict(result))
                coverage.append(result.summary)
                artifacts.save()
                if result.status == "stopped":
                    raise Cancelled
        artifacts.result.status = ("blocked" if any(item["status"] == "blocked" for item in artifacts.goals)
                                   else "completed")
    except Cancelled:
        artifacts.result.status = "stopped"
        for entry in artifacts.goals:
            if entry["status"] in ("pending", "running"):
                entry.update(status="stopped", stop_reason="用户停止测试")
    except Exception as exc:
        event("App 执行失败", level=ERROR, reason=str(exc), exc_info=True)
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
    event("App 执行结束", status=artifacts.result.status)
    return artifacts.result


def execute(serial, scenes, config, results, progress=print, on_app=None, *, name="", stop=None, on_update=None):
    started = datetime.now().astimezone()
    outcome = RunOutcome(uid())
    run_started = started.isoformat(timespec="seconds")
    stamp = f"{started:%Y-%m-%d_%H%M%S}"
    stop = stop or Cancellation()
    with log_context(run_id=outcome.run_id, device=serial, model=config.model, secret=config.key):
        event("测试批次开始", name=name or "未命名", scenes=len(scenes))
        _execute(outcome, serial, scenes, config, results, progress, on_app, run_started, stamp, name, stop, on_update)
        event("测试批次结束", status=outcome.status, output=outcome.directory)
    return outcome


def _execute(outcome, serial, scenes, config, results, progress, on_app, run_started, stamp, name, stop, on_update):
    manifest = {"id": outcome.run_id, "started": run_started, "serial": serial, "status": "running"}
    try:
        stop.check()
        event("连接测试设备")
        device = AdbDriver(serial)
        event("测试设备已连接")
        outcome.directory = new_result_directory(results, f"{stamp}_{safe_name(name)}")
        atomic_write_json(outcome.directory / "run.json", manifest)
        if on_update:
            on_update((outcome.directory, None))
        for scene in scenes:
            stop.check()
            directory = new_result_directory(outcome.directory, safe_name(scene["name"]))
            for application in scene["apps"]:
                stop.check()
                folder = new_result_directory(directory, safe_name(application["name"]))
                with log_context(scene=scene["name"], app=application["package"], app_dir=folder):
                    result = run_app(device, application, scene, folder, config, progress, outcome.run_id, run_started, stop)
                images = folder / "screens"
                if on_update:
                    on_update((outcome.directory, folder))
                if result.status == "stopped":
                    raise Cancelled
                if result.status != "completed":
                    outcome.status = "partial"
                if on_app and result.status in ("completed", "blocked") and any(images.iterdir()):
                    on_app(images)
        stop.check()
    except Cancelled:
        outcome.status = "stopped"
    except Exception as exc:
        event("测试批次异常", level=ERROR, reason=str(exc), exc_info=True)
        outcome.status, outcome.error = "error", str(exc)
        progress(str(exc))
    finally:
        if outcome.directory is not None:
            atomic_write_json(outcome.directory / "run.json", manifest | {"status": outcome.status})
