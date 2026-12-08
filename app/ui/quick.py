import json
from collections import deque
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Property, QThread, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from ..devices.adb import discover
from ..execution.runner import execute
from ..model.client import ChatModel
from ..model.profiles import DEFAULT, ModelProfile, ModelProfiles
from ..review.records import load, save
from ..review.service import review_many, retry
from ..storage.files import now, uid
from ..storage.issues import IssueStore
from ..storage.locations import Locations, prepare_results, program_directory
from ..storage.plans import SceneStore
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
        except Exception as exc:
            self.failure.emit(str(exc))
        else:
            self.result.emit(result)


class Desktop(QObject):
    changed = Signal()
    notification = Signal(str)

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
        self.execution_job = None
        self.discovery_job = None
        self.review_job = None
        self.queue = deque()
        self.execution_message = ""
        self.review_message = ""

    @Property("QVariantMap", notify=changed)
    def state(self):
        scene = next((item for item in self.scenes if item["id"] == self.scene_id), {})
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
            "results": self.results.view(),
            "reviewBusy": self.review_job is not None, "reviewMessage": self.review_message,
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
        if self.model_job or not (profile := self.models.find(identifier)):
            return
        try:
            config = self.models.config(profile)
        except (OSError, ValueError) as error:
            self.notification.emit(str(error))
            return

        def probe(*_):
            with ChatModel(config) as client:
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

    @Slot(str, result=bool)
    def saveSettings(self, directory):
        previous_output = self.locations.default_results
        output = Path(directory) if directory else program_directory() / "data"
        if output != self.locations.default_results:
            output = self.output_directory(output)
            if output is None:
                return False
        try:
            self.locations.save(results="" if output == program_directory() / "data" else str(output))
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
        if self.discovery_job:
            return
        self.discovery_job = Job(self, lambda *_: discover())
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
        if self.execution_job or not self.serial or not scenes:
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
        self.auto_details = selected, config, uid(), now()
        self.execution_job = Job(self, lambda progress, updated: execute(
            serial, scenes, config, results, progress, updated if selected else None, name=name))
        self.execution_job.progress.connect(self.set_execution_message)
        self.execution_job.update.connect(self.schedule_automatic)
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

    @Slot(object)
    def run_done(self, outcome):
        self.results.refresh(self.locations.default_results)
        statuses = {"completed": "测试完成", "partial": "部分目标受阻或失败", "error": "运行失败"}
        self.set_execution_message(statuses[outcome.status] + (f" · {outcome.error}" if outcome.error else ""))

    @Slot()
    def execution_finished(self):
        self.execution_job.deleteLater()
        self.execution_job = None
        self.changed.emit()

    @Slot(object)
    def schedule_automatic(self, folder):
        selected, config, identifier, created = self.auto_details
        self.queue.append(([folder], selected, config, identifier, created, "auto", None))
        self.next_review()

    @Slot()
    def refreshResults(self):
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

    @Slot(QUrl)
    def openFolder(self, url):
        if not url.isLocalFile():
            return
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

    @Slot(str)
    def selectAudit(self, identifier):
        self.results.audit_id, self.results.image_key = identifier, ""
        self.changed.emit()

    @Slot(bool)
    def filterIssues(self, value):
        self.results.only_issues = value
        self.changed.emit()

    @Slot(str)
    def selectImage(self, identifier):
        self.results.image_key = identifier
        self.changed.emit()

    @Slot("QVariantList", result=bool)
    def startScopeReview(self, identifiers):
        selected = self.selected_issues(identifiers)
        if self.review_job or not selected:
            return False
        config = self.checked_config()
        if config is None:
            return False
        folders = [app.screenshots for app in self.results.apps() if app.images and app.status != "running"]
        if not folders:
            self.notification.emit("所选范围没有可审核的截图。")
            return False
        run = self.results.run
        if run.id == "external":
            scope = "folder"
        elif not self.results.scope:
            scope = "run"
        elif self.results.scope.startswith("scene:"):
            scope = "scene"
        else:
            scope = "app"
        self.queue.append((folders, selected, config, uid(), now(), scope, run.id))
        self.next_review()
        return True

    def next_review(self):
        if self.review_job or not self.queue:
            return
        folders, selected, config, identifier, created, scope, follow = self.queue.popleft()
        self.start_review_job(lambda progress, changed: review_many(
            folders, selected, config, identifier, created, scope, progress, changed), follow, identifier)

    def start_review_job(self, task, follow, identifier):
        self.follow_run, self.active_audit = follow, identifier
        self.review_job = Job(self, task)
        self.review_job.progress.connect(self.set_review_message)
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

    @Slot(object)
    def show_review_update(self, ref):
        self.results.refresh_app(ref.manifest.parent)
        if self.results.run and self.results.run.id == self.follow_run:
            if self.active_audit in {item["id"] for item in self.results.audit_rows()}:
                self.results.audit_id = self.active_audit
        self.changed.emit()

    @Slot(object)
    def review_done(self, result):
        self.results.refresh(self.locations.default_results)
        if isinstance(result, list) and result:
            self.set_review_message("审核结束 · " + "；".join(result))
        else:
            self.set_review_message("审核结束")

    @Slot()
    def review_finished(self):
        self.review_job.deleteLater()
        self.review_job = None
        self.next_review()
        self.changed.emit()

    @Slot()
    def retryImage(self):
        if self.review_job or not (selection := self.results.image_reference()):
            return
        ref, path = selection
        config = self.checked_config()
        if config is None:
            return
        self.start_review_job(lambda progress, changed: retry(ref, path, config, progress, changed),
                              self.results.run.id, ref.batch_id)

    @Slot(str)
    def decision(self, status):
        if self.review_job or not (selection := self.results.image_reference()):
            return
        ref, path = selection
        try:
            report = load(ref)
            item = next(row for row in report["images"] if row["path"] == path)
            if item["status"] == "issue":
                item["decision"] = status
                save(ref, report)
        except (OSError, ValueError) as error:
            self.notification.emit(str(error))
            return
        self.results.refresh_app(ref.manifest.parent)
        self.changed.emit()

    @Slot(result=bool)
    def canClose(self):
        if self.execution_job or self.review_job or self.discovery_job or self.model_job:
            self.notification.emit("还有任务正在运行，请等待结束。")
            return False
        return True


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
