import json
from collections import deque
from dataclasses import asdict
from logging import ERROR
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Property, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from ..devices.adb import discover
from ..diagnostics import event, log_context
from ..execution.result_export import write_result_workbook
from ..execution.runner import execute
from ..model.client import ChatModel
from ..model.profiles import DEFAULT, ModelProfile, ModelProfiles
from ..review.jobs import ReviewJob, stop_queued
from ..review.records import save
from ..review.service import prepare_review
from ..storage.files import now, uid
from ..storage.issues import IssueStore
from ..storage.locations import Locations, prepare_results, program_directory
from ..storage.plans import SceneStore
from ..tasks import Cancellation, Cancelled, background_call
from .results_state import ResultsState


class Job(QThread):
    progress = Signal(str)
    update = Signal(object)
    result = Signal(object)
    failure = Signal(str)

    def __init__(self, parent, task):
        super().__init__(parent)
        self.task = task

    def run(self):
        try:
            result = self.task(self.progress.emit, self.update.emit)
        except Cancelled:
            pass
        except Exception as exc:
            event("后台任务异常", level=ERROR, error_type=type(exc).__name__, exc_info=True)
            self.failure.emit(str(exc))
        else:
            self.result.emit(result)


class Desktop(QObject):
    changed = Signal()
    thumbnailsChanged = Signal()
    selectedImageChanged = Signal()
    imageTextSaved = Signal(str, str)
    notification = Signal(str)
    readyToClose = Signal()

    def __init__(self):
        super().__init__()
        self.locations = Locations()
        self.scene_store = SceneStore(self.locations.config_directory)
        self.issue_store = IssueStore(self.locations.config_directory)
        self.scenes = self.scene_store.load()
        self.issue_definitions = self.issue_store.load()
        self.models = ModelProfiles(self.locations.config_directory)
        selected = self.models.find(self.locations.settings["model"]) or self.models.items[0]
        self.model = selected.id
        self.model_job = None
        self.selected = set()
        self.scene_id = self.scenes[0]["id"] if self.scenes else ""
        identifiers = self.locations.settings["review_issue_ids"] or self.issue_store.previous_selection(
            self.locations.previous_review_plan)
        self.issue_ids = [item["id"] for item in self.selected_issues(identifiers)]
        self.locations.settings["review_issue_ids"] = self.issue_ids
        self.device_list = []
        self.serial = ""
        self.automatic = self.locations.settings["automatic_review"]
        self.results = ResultsState()
        self._published_images = None
        self._thumbnail_rows = []
        self._selected_image = {}
        self.changed.connect(self.update_result_images)
        self._pending_image_text = None
        self._image_text_timer = QTimer(self)
        self._image_text_timer.setSingleShot(True)
        self._image_text_timer.setInterval(350)
        self._image_text_timer.timeout.connect(self.flush_image_text)
        self.execution_job = None
        self.export_job = None
        self.discovery_job = None
        self.review_job = None
        self.active_review = None
        self.execution_stop = None
        self.active_run = ""
        self.auto_stopped = False
        self.closing = False
        self.queue = deque()
        self.execution_message = ""
        self.review_message = ""
        self.pending_review_directories = set()
        self.review_refresh_timer = QTimer(self)
        self.review_refresh_timer.setSingleShot(True)
        self.review_refresh_timer.setInterval(60)
        self.review_refresh_timer.timeout.connect(self.flush_review_updates)

    @Property("QVariantList", notify=thumbnailsChanged)
    def thumbnails(self):
        return self._thumbnail_rows

    @Property("QVariantMap", notify=selectedImageChanged)
    def selectedImage(self):
        return self._selected_image

    @Slot()
    def update_result_images(self):
        rows = self.results.image_rows()
        if rows is not self._published_images:
            self._published_images = rows
            fields = ("key", "group", "groupStart", "original", "url")
            thumbnails = [{field: row[field] for field in fields} for row in rows]
            if thumbnails != self._thumbnail_rows:
                self._thumbnail_rows = thumbnails
                self.thumbnailsChanged.emit()
        self.update_selected_image()

    def update_selected_image(self):
        selected = self.results.select_image()
        if selected != self._selected_image:
            self._selected_image = selected
            self.selectedImageChanged.emit()

    @Property("QVariantMap", notify=changed)
    def state(self):
        scene = next((item for item in self.scenes if item["id"] == self.scene_id), {})
        key = self.results.run_key
        current_tasks = self.reviews_for(key)
        auto_pending = self.execution_job and self.active_run == key and bool(key) and self.auto_details[0] and not self.auto_stopped
        active_run = self.active_run if self.execution_job else ""
        return {
            "models": [asdict(profile) | {"has_key": self.models.has_key(profile.id),
                                         "removable": profile.id != DEFAULT.id} for profile in self.models.items],
            "model": self.model, "modelBusy": self.model_job is not None,
            "scenes": [s | {"checked": s["id"] in self.selected} for s in self.scenes],
            "scene": scene,
            "selectedCount": len(self.selected), "sceneId": self.scene_id,
            "issueDefinitions": self.issue_definitions, "issueIds": self.issue_ids,
            "devices": self.device_list, "serial": self.serial, "scanning": self.discovery_job is not None,
            "automatic": self.automatic, "defaultOutput": str(self.locations.default_results),
            "executionBusy": self.execution_job is not None, "executionMessage": self.execution_message,
            "results": self.results.view(self.review_work(), active_run),
            "exportBusy": self.export_job is not None,
            "reviewConcurrency": self.locations.settings["review_concurrency"],
            "executionStopping": bool(self.execution_job and self.execution_stop.requested),
            "reviewingRun": bool(current_tasks or auto_pending),
            "reviewStopping": any(task.stop.requested for task in current_tasks),
            "closing": self.closing,
            "reviewBusy": self.review_job is not None,
            "reviewMessage": self.review_message if self.active_review and self.active_review.run_key == key else "",
        }

    def selected_issues(self, identifiers):
        return [item for item in self.issue_definitions if item["id"] in identifiers]

    def config(self):
        return self.models.config(self.models.find(self.model))

    def checked_config(self):
        try:
            return self.config()
        except (OSError, ValueError) as error:
            self.notification.emit(str(error))
            return None

    def output_directory(self, path):
        try:
            return prepare_results(path)
        except (OSError, ValueError) as exc:
            self.notification.emit(str(exc))
            return None

    @Slot(str)
    def selectScene(self, identifier):
        self.scene_id = identifier
        self.changed.emit()

    @Slot(str, bool)
    def checkScene(self, identifier, selected):
        if selected:
            self.selected.add(identifier)
        else:
            self.selected.discard(identifier)
        self.changed.emit()

    @Slot("QVariantList", result=bool)
    def chooseIssues(self, identifiers):
        issue_ids = [item["id"] for item in self.selected_issues(identifiers)]
        if not issue_ids:
            return False
        try:
            self.locations.save(review_issue_ids=issue_ids)
        except OSError as exc:
            self.notification.emit(str(exc))
            return False
        self.issue_ids = issue_ids
        self.changed.emit()
        return True

    @Slot(str)
    def chooseModel(self, model):
        if self.models.find(model) is None:
            return
        try:
            self.locations.save(model=model)
        except OSError as exc:
            self.notification.emit(str(exc))
            return
        self.model = model
        self.changed.emit()

    @Slot(str, result=str)
    def savedModelKey(self, identifier):
        profile = self.models.find(identifier)
        if profile is None:
            return ""
        try:
            return self.models.credential(profile).load()
        except OSError:
            self.notification.emit(f"无法读取「{profile.label}」的 Key，请在设置中重新填写。")
            return ""

    @Slot(str, str, str, str, str, bool, bool, result=str)
    def saveModel(self, identifier, label, model, base_url, key, requires_key, clear_key):
        profile = ModelProfile(identifier or uid(), label, model, base_url, requires_key)
        try:
            saved = self.models.save(profile, key, clear_key)
        except (OSError, ValueError) as error:
            self.notification.emit(str(error))
            return ""
        self.changed.emit()
        return saved.id

    @Slot(str, result=bool)
    def deleteModel(self, identifier):
        try:
            warning = self.models.delete(identifier)
        except (OSError, ValueError) as error:
            self.notification.emit(str(error))
            return False
        warnings = [warning] if warning else []
        if self.model == identifier:
            self.model = DEFAULT.id
            self.locations.settings["model"] = self.model
            try:
                self.locations.save()
            except OSError as error:
                warnings.append(f"已切回内置模型，但未能写入设置：{error}")
        self.changed.emit()
        if warnings:
            self.notification.emit("\n".join(warnings))
        return True

    @Slot(str)
    def testModel(self, identifier):
        if self.closing or self.model_job or not (profile := self.models.find(identifier)):
            return
        try:
            config = self.models.config(profile)
        except (OSError, ValueError) as error:
            self.notification.emit(str(error))
            return

        self.probe_stop = Cancellation()

        def probe(*_):
            with log_context(purpose="测试连接"), ChatModel(config, self.probe_stop) as client:
                client.complete([{"role": "user", "content": "请只回复 OK。"}], [], timeout=(8, 20))
            return f"「{profile.label}」文本接口连接成功。"

        self.model_job = Job(self, probe)
        self.model_job.result.connect(self.show_probe_result)
        self.model_job.failure.connect(self.notification)
        self.model_job.finished.connect(self.finish_probe)
        self.model_job.start()
        self.changed.emit()

    @Slot(object)
    def show_probe_result(self, message):
        self.notification.emit(message)

    @Slot()
    def finish_probe(self):
        self.model_job.deleteLater()
        self.model_job = None
        self.changed.emit()
        self.maybe_close()

    @Slot(str, result=bool)
    @Slot(str, int, result=bool)
    def saveSettings(self, directory, concurrency=None):
        previous_output = self.locations.default_results
        output = Path(directory) if directory else program_directory() / "data"
        if output != self.locations.default_results:
            output = self.output_directory(output)
            if output is None:
                return False
        try:
            changes = {"results": "" if output == program_directory() / "data" else str(output)}
            if concurrency is not None:
                if not 1 <= concurrency <= 8:
                    self.notification.emit("审核并发数必须为 1–8。")
                    return False
                changes["review_concurrency"] = concurrency
            self.locations.save(**changes)
        except OSError as exc:
            self.notification.emit(str(exc))
            return False
        if self.locations.default_results != previous_output:
            self.results.open("")
            self.results.refresh(self.locations.default_results)
        self.changed.emit()
        return True

    @Slot(QUrl, result=str)
    def localPath(self, url):
        return url.toLocalFile()


    @Slot(str, str, str, str, result=bool)
    def saveScene(self, identifier, name, apps, goals):
        applications = [{"name": item["name"].strip(), "package": item["package"].strip()} for item in json.loads(apps)]
        targets = [goal.strip() for goal in json.loads(goals) if goal.strip()]
        if not name.strip() or not applications or not targets or any(not all(app.values()) for app in applications):
            self.notification.emit("请填写场景名称、应用名称和包名，以及至少一条执行目标。")
            return False
        if len({app["package"] for app in applications}) != len(applications):
            self.notification.emit("同一场景里的应用包名需要唯一。")
            return False
        entry = {"id": identifier or uid(), "name": name.strip(), "apps": applications, "goals": targets}
        try:
            self.scene_store.save(entry)
        except (OSError, ValueError) as exc:
            self.notification.emit(str(exc))
            return False
        self.scenes = self.updated_entries(self.scenes, entry)
        self.scene_id = entry["id"]
        self.changed.emit()
        return True

    @Slot(str, str, str, result=str)
    def saveIssue(self, identifier, name, description):
        name, description = name.strip(), description.strip()
        if not name or not description:
            self.notification.emit("请填写问题名称和描述。")
            return ""
        if any(item["id"] != identifier and item["name"].casefold() == name.casefold()
               for item in self.issue_definitions):
            self.notification.emit("已有同名的问题定义。")
            return ""
        entry = {"id": identifier or uid(), "name": name, "description": description}
        try:
            self.issue_store.save(entry)
        except (OSError, ValueError) as exc:
            self.notification.emit(str(exc))
            return ""
        self.issue_definitions = self.updated_entries(self.issue_definitions, entry)
        self.changed.emit()
        return entry["id"]

    @Slot(str, result=bool)
    def deleteIssue(self, identifier):
        if not self.selected_issues([identifier]):
            return False
        try:
            self.issue_store.delete(identifier)
        except OSError as exc:
            self.notification.emit(str(exc))
            return False
        self.issue_definitions = [item for item in self.issue_definitions if item["id"] != identifier]
        if identifier in self.issue_ids:
            self.issue_ids = [item for item in self.issue_ids if item != identifier]
            self.locations.settings["review_issue_ids"] = self.issue_ids
            try:
                self.locations.save()
            except OSError as exc:
                self.notification.emit(f"问题已删除，自动审核选择未能写入设置：{exc}")
        self.changed.emit()
        return True

    @staticmethod
    def updated_entries(items, entry):
        if any(item["id"] == entry["id"] for item in items):
            return [entry if item["id"] == entry["id"] else item for item in items]
        return [*items, entry]

    @Slot()
    def refreshDevices(self):
        if self.closing or self.discovery_job:
            return
        self.discovery_stop = Cancellation()
        self.discovery_job = Job(self, lambda *_: self.discovery_stop.result(background_call(discover)))
        self.discovery_job.result.connect(self.set_devices)
        self.discovery_job.failure.connect(self.notification)
        self.discovery_job.finished.connect(self.discovery_finished)
        self.discovery_job.start()
        self.changed.emit()

    @Slot(object)
    def set_devices(self, devices):
        states = {"unauthorized": "待授权", "offline": "离线"}
        self.device_list = [{"label": " · ".join(filter(None, (label, serial, states.get(state, "")))),
                             "serial": serial if state == "device" else ""} for serial, state, label in devices]
        ready = [item["serial"] for item in self.device_list if item["serial"]]
        if self.serial not in ready:
            self.serial = ready[0] if ready else ""

    @Slot()
    def discovery_finished(self):
        self.discovery_job.deleteLater()
        self.discovery_job = None
        self.changed.emit()
        self.maybe_close()

    @Slot(str)
    def chooseDevice(self, serial):
        self.serial = serial
        self.changed.emit()

    @Slot(bool)
    def autoReview(self, value):
        try:
            self.locations.save(automatic_review=value, review_issue_ids=self.issue_ids)
        except OSError as exc:
            self.notification.emit(str(exc))
            return
        self.automatic = value
        self.changed.emit()

    @Slot(str, result=bool)
    def startRun(self, name):
        scenes = [s for s in self.scenes if s["id"] in self.selected]
        if self.closing or self.execution_job or not self.serial or not scenes:
            return False
        selected = self.selected_issues(self.issue_ids) if self.automatic else []
        if self.automatic and not selected:
            self.notification.emit("请先选择自动审核要检查的问题。")
            return False
        config = self.checked_config()
        if config is None:
            return False
        results = self.output_directory(self.locations.default_results)
        if results is None:
            return False
        serial = self.serial
        self.active_run = ""
        self.auto_stopped = False
        self.execution_stop = Cancellation()
        self.auto_details = selected, config, uid(), now("microseconds"), self.locations.settings["review_concurrency"]
        self.execution_job = Job(self, lambda progress, updated: execute(
            serial, scenes, config, results, progress,
            (lambda folder: updated(("auto", folder))) if selected else None,
            name=name, stop=self.execution_stop, on_update=lambda update: updated(("results", update))))
        self.execution_job.progress.connect(self.set_execution_message)
        self.execution_job.update.connect(self.execution_update)
        self.execution_job.result.connect(self.run_done)
        self.execution_job.failure.connect(self.notification)
        self.execution_job.finished.connect(self.execution_finished)
        self.execution_message = "正在连接测试设备…"
        self.execution_job.start()
        self.changed.emit()
        return True

    @Slot(str)
    def set_execution_message(self, message):
        self.execution_message = message
        self.changed.emit()

    @Slot()
    def stopRun(self):
        if self.execution_job and not self.execution_stop.requested:
            self.execution_stop.stop()
            self.set_execution_message("正在停止测试…")

    @Slot(object)
    def run_done(self, outcome):
        self.results.refresh(self.locations.default_results)
        statuses = {"completed": "测试完成", "partial": "部分目标受阻或失败", "error": "运行失败", "stopped": "测试已停止"}
        self.set_execution_message(statuses[outcome.status] + (f" · {outcome.error}" if outcome.error else ""))

    @Slot()
    def execution_finished(self):
        self.execution_job.deleteLater()
        self.execution_job = None
        self.changed.emit()
        self.maybe_close()

    @Slot(object)
    def execution_update(self, update):
        kind, data = update
        if kind == "results":
            root, _ = data
            self.active_run = root.name
            self.refreshResults()
        elif not self.closing and not self.auto_stopped:
            selected, config, identifier, created, concurrency = self.auto_details
            self.enqueue_review(self.active_run, [data], selected, config, identifier, created, "auto", concurrency)

    @Slot()
    def refreshResults(self):
        self.flush_image_text()
        try:
            self.results.refresh(self.locations.default_results)
        except OSError as error:
            self.notification.emit(str(error))
        self.changed.emit()

    @Slot(str)
    def openRun(self, identifier):
        self.results.open(identifier)
        self.changed.emit()

    @Slot()
    def closeResult(self):
        self.results.open("")
        self.refreshResults()

    @Slot()
    def openResultsDirectory(self):
        run = self.results.run
        if run and run.directory and not self.results.scope:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(run.directory)))
            return
        apps = self.results.apps()
        if not apps:
            return
        if self.results.run.id == "external" or (self.results.scope and not self.results.scope.startswith("scene:")):
            directory = apps[0].directory
        else:
            folders = {app.directory.parent for app in apps}
            directory = next(iter(folders)) if len(folders) == 1 else self.locations.default_results
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    @Slot()
    def exportResults(self):
        if self.export_job or self.closing:
            return
        self.flush_image_text()
        directory, rows = self.results.export_results(self.active_run if self.execution_job else "")
        if not rows:
            self.notification.emit("所选场景或 App 的当前审核记录没有问题截图。")
            return
        self.export_job = Job(self, lambda *_: write_result_workbook(directory, rows))
        self.export_job.result.connect(self.export_succeeded)
        self.export_job.failure.connect(self.export_failed)
        self.export_job.finished.connect(self.export_finished)
        self.export_job.start()
        self.changed.emit()

    @Slot(object)
    def export_succeeded(self, path):
        self.notification.emit(f"Excel 已保存至\n{path}")

    @Slot(str)
    def export_failed(self, error):
        self.notification.emit(f"导出失败\n{error}")

    @Slot()
    def export_finished(self):
        self.export_job.deleteLater()
        self.export_job = None
        self.changed.emit()
        self.maybe_close()

    @Slot(QUrl)
    def openFolder(self, url):
        if not url.isLocalFile():
            return
        self.flush_image_text()
        try:
            self.results.external(Path(url.toLocalFile()))
        except (OSError, ValueError) as error:
            self.notification.emit(str(error))
            return
        self.changed.emit()

    @Slot(str)
    def selectScope(self, identifier):
        self.results.scope = identifier
        if self.results.audit_id not in {item["id"] for item in self.results.audit_rows()}:
            self.results.audit_id = ""
        self.results.image_key = ""
        self.changed.emit()

    @Slot(str, bool)
    def checkReviewScope(self, identifier, selected):
        keys = {app.key for app in self.results.apps_in_scope(identifier)
                if self.results.eligible(app, self.active_run if self.execution_job else "")}
        if selected:
            self.results.checked.update(keys)
        else:
            self.results.checked.difference_update(keys)
        self.changed.emit()

    @Slot(str)
    def selectAudit(self, identifier):
        self.results.audit_id, self.results.image_key = identifier, ""
        self.changed.emit()

    @Slot(str)
    def filterImages(self, value):
        self.results.image_filter = value
        self.changed.emit()

    @Slot(str)
    def selectImage(self, identifier):
        self.flush_image_text()
        self.results.image_key = identifier
        self.update_selected_image()

    @Slot(str, str, str)
    def queueImageText(self, key, field, text):
        identifier = (key, field)
        if self._pending_image_text and self._pending_image_text[0] != identifier:
            self.flush_image_text()
        if target := self.results.image_text_target(key):
            self._pending_image_text = (identifier, target, text)
            self._image_text_timer.start()

    def flush_image_text(self):
        if not self._pending_image_text:
            return
        self._image_text_timer.stop()
        (key, field), (app, path), text = self._pending_image_text
        self._pending_image_text = None
        try:
            self.results.save_image_text(app, field, path, text)
        except (OSError, ValueError, KeyError) as error:
            self.notification.emit(f"截图信息保存失败：{error}")
            return
        self.update_result_images()
        self.imageTextSaved.emit(key, field)

    @Slot("QVariantList", result=bool)
    def startScopeReview(self, identifiers):
        selected = self.selected_issues(identifiers)
        key = self.results.run_key
        if self.closing or self.reviews_for(key) or not selected:
            return False
        config = self.checked_config()
        if config is None:
            return False
        folders = [app.screenshots for app in self.results.review_apps(self.active_run if self.execution_job else "")]
        if not folders:
            self.notification.emit("所选范围没有可审核的截图。")
            return False
        scope = "folder" if self.results.run.id == "external" else "selected"
        return self.enqueue_review(key, folders, selected, config, uid(), now("microseconds"), scope,
                                   self.locations.settings["review_concurrency"])

    def enqueue_review(self, key, folders, selected, config, identifier, created, scope, concurrency):
        refs = []
        for folder in folders:
            try:
                ref, report = prepare_review(folder, selected, config, batch_id=identifier, created=created, scope=scope)
                save(ref, report)
                refs.append(ref)
                self.results.refresh_app(ref.manifest.parent)
            except (OSError, ValueError) as error:
                self.notification.emit(str(error))
        if not refs:
            return False
        self.queue.append(ReviewJob(key, refs, config, concurrency))
        self.next_review()
        self.changed.emit()
        return True

    def reviews_for(self, key):
        tasks = ([self.active_review] if self.active_review else []) + list(self.queue)
        return [task for task in tasks if task.run_key == key]

    def review_work(self):
        tasks = list(self.queue)
        if self.active_review:
            tasks.append(self.active_review)
        return {str(ref.manifest.parent): (ref.batch_id, task.stop.requested)
                for task in tasks for ref in task.refs}

    @Slot()
    def stopReview(self):
        key = self.results.run_key
        if key and key == self.active_run and self.execution_job:
            self.auto_stopped = True
        self.cancel_reviews(key)
        self.changed.emit()

    def cancel_reviews(self, key=None):
        if self.active_review and (key is None or self.active_review.run_key == key):
            self.active_review.stop.stop()
        for task in tuple(self.queue):
            if key is None or task.run_key == key:
                self.queue.remove(task)
                for ref in task.refs:
                    try:
                        stop_queued(ref)
                        self.results.refresh_app(ref.manifest.parent)
                    except OSError as error:
                        self.notification.emit(str(error))
        self.results.refresh(self.locations.default_results)

    def next_review(self):
        if self.closing or self.review_job or not self.queue:
            return
        self.active_review = self.queue.popleft()
        self.review_job = Job(self, self.active_review.run)
        self.review_job.progress.connect(self.queue_review_message)
        self.review_job.update.connect(self.show_review_update)
        self.review_job.result.connect(self.review_done)
        self.review_job.failure.connect(self.set_review_message)
        self.review_job.finished.connect(self.review_finished)
        self.review_message = "正在准备审核…"
        self.review_job.start()
        self.changed.emit()

    @Slot(str)
    def set_review_message(self, message):
        self.review_message = message
        self.changed.emit()

    @Slot(str)
    def queue_review_message(self, message):
        self.review_message = message
        self.schedule_review_refresh()

    def schedule_review_refresh(self):
        if not self.review_refresh_timer.isActive():
            self.review_refresh_timer.start()

    @Slot(object)
    def show_review_update(self, ref):
        self.pending_review_directories.add(ref.manifest.parent)
        self.schedule_review_refresh()

    @Slot()
    def flush_review_updates(self, notify=True):
        self.review_refresh_timer.stop()
        for directory in self.pending_review_directories:
            self.results.refresh_app(directory)
        self.pending_review_directories.clear()
        if notify:
            self.changed.emit()

    @Slot(object)
    def review_done(self, result):
        self.flush_review_updates(False)
        self.results.refresh(self.locations.default_results)
        if isinstance(result, list) and result:
            self.set_review_message("审核结束 · " + "；".join(result))
        elif self.active_review.stop.requested:
            self.set_review_message("审核已停止")
        else:
            self.set_review_message("审核结束")

    @Slot()
    def review_finished(self):
        self.flush_review_updates(False)
        self.review_job.deleteLater()
        self.review_job = None
        self.active_review = None
        self.next_review()
        self.changed.emit()
        self.maybe_close()

    @Slot()
    def retryImage(self):
        if self.closing or self.review_job or not (selection := self.results.image_reference()):
            return
        ref, path = selection
        config = self.checked_config()
        if config is None:
            return
        self.queue.append(ReviewJob(self.results.run_key, [ref], config, 1, retry_image=path))
        self.next_review()

    @Slot(bool)
    def markImageIssue(self, is_issue):
        if self.closing or self.review_job:
            return
        try:
            self.results.mark_selected_image(is_issue)
        except (OSError, ValueError) as error:
            self.notification.emit(str(error))
            return
        self.changed.emit()

    @Slot(result=bool)
    def canClose(self):
        self.flush_image_text()
        return not (self.execution_job or self.review_job or self.discovery_job or self.model_job or self.export_job or self.queue)

    @Slot()
    def stopAndClose(self):
        self.closing = True
        self.stopRun()
        self.cancel_reviews()
        if self.discovery_job:
            self.discovery_stop.stop()
        if self.model_job:
            self.probe_stop.stop()
        self.changed.emit()
        self.maybe_close()

    def maybe_close(self):
        if self.closing and self.canClose():
            self.readyToClose.emit()


def create_window(controller):
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("desktop", controller)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("qml") / "Main.qml")))
    return engine


def launch():
    app = QGuiApplication([])
    app.setApplicationName("适配测试")
    app.setApplicationDisplayName("适配测试")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("qml") / "assets" / "app.ico")))
    app.setFont(QFont("Microsoft YaHei UI", 10))
    QQuickStyle.setStyle("Basic")
    controller = Desktop()
    engine = create_window(controller)
    if not engine.rootObjects():
        return 1
    status = app.exec()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)
    return status
