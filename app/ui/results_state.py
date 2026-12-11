from os.path import commonpath
from pathlib import Path

from PySide6.QtCore import QUrl

from ..execution.results import AppResult, TestResult, issue, read_app, scan_results
from ..execution.result_export import ExportRow
from ..review.jobs import review_progress
from ..review.records import definitions, image_path, reference, reports
from ..review.service import source_images
from ..storage.files import read

SCOPE_LABELS = {"run": "整批审核", "scene": "场景审核", "app": "单 App 审核", "auto": "自动审核",
                "folder": "本地图片", "selected": "手动审核"}


def readable_time(timestamp):
    return timestamp[:16].replace("T", " ")


class ResultsState:
    def __init__(self):
        self.runs = []
        self.run = None
        self.scope = ""
        self.audit_id = ""
        self.image_key = ""
        self.image_filter = "issue"
        self.checked = set()
        self._image_context = None
        self._image_rows = []
        self._image_counts = {}
        self._images_by_key = {}

    def refresh(self, root):
        identifier = self.run.id if self.run else ""
        self.runs = scan_results(root)
        if identifier and identifier != "external":
            self.run = self.lookup(identifier)
            self._image_context = None
            if self.run:
                scopes = {item["id"] for item in self.scope_rows()}
                if self.scope and self.scope not in scopes:
                    self.scope, self.audit_id, self.image_key = "", "", ""
                if self.audit_id and self.audit_id not in {row["id"] for row in self.audit_rows()}:
                    self.audit_id = ""

    def lookup(self, identifier):
        return next((run for run in self.runs if run.id == identifier), None)

    def open(self, identifier):
        self.run = self.lookup(identifier)
        self._image_context = None
        self.scope, self.audit_id, self.image_key = "", "", ""
        self.image_filter = "issue"
        self.checked.clear()

    def external(self, folder):
        directory, images = source_images(folder)
        manifest = directory / "test.json"
        if folder.name == "screens" and manifest.is_file():
            app = read_app(manifest, read(manifest))
        else:
            app = AppResult(directory, "external", "本地图片", folder.name, "", images, reports(directory), folder)
        self.run = TestResult("external", "", "", [app])
        self._image_context = None
        self.scope, self.audit_id, self.image_key = app.key, "", ""
        self.image_filter = "all"
        self.checked.clear()

    @property
    def run_key(self):
        if not self.run:
            return ""
        if self.run.id == "external":
            return "external:" + self.run.apps[0].key
        return self.run.id

    def eligible(self, app, active_run):
        return bool(app.images) and (app.status != "running" or self.run_key != active_run)

    def review_apps(self, active_run):
        return [app for app in self.run.apps
                if (self.run.id == "external" or app.key in self.checked) and self.eligible(app, active_run)] if self.run else []

    def apps_in_scope(self, scope):
        if not self.run:
            return []
        if scope.startswith("scene:"):
            return [app for app in self.run.apps if app.scene_id == scope[6:]]
        if scope:
            return [app for app in self.run.apps if app.key == scope]
        return self.run.apps

    def apps(self):
        return self.apps_in_scope(self.scope)

    def scope_rows(self, work=None, active_run=""):
        if not self.run or self.run.id == "external":
            return []
        work = work or {}

        def row(identifier, label, apps, depth=0):
            keys = {app.key for app in apps if self.eligible(app, active_run)}
            return {"id": identifier, "label": label, "depth": depth, "status": "", "state": "",
                    "selectable": bool(keys), "checked": bool(keys) and keys <= self.checked}

        rows = [row("", "全部 App", self.run.apps)]
        grouped = {}
        for app in self.run.apps:
            grouped.setdefault(app.scene_id, []).append(app)
        for identifier, apps in grouped.items():
            rows.append(row(f"scene:{identifier}", apps[0].scene, apps))
            for app in apps:
                active_id, stopping = work.get(app.key, ("", False))
                progress = review_progress(app.report(active_id), live=bool(active_id))
                if stopping and progress["state"] == "running":
                    progress.update(state="stopping", status=f"正在停止 · {progress['percent']}%")
                rows.append(row(app.key, app.name, [app], 1) | progress)
        return rows

    def audit_rows(self):
        records = {}
        for app in self.apps():
            for item in app.reviews:
                records.setdefault(item["id"], item)
        ordered = sorted(records.values(), key=lambda item: (item["created"], item["id"]), reverse=True)
        return [{"id": "", "label": "最新结果（按 App）"}] + [
            {"id": report["id"],
             "label": f"{readable_time(report['created'])} · {len(definitions(report))} 项 · {SCOPE_LABELS.get(report['scope'], '')}"}
            for report in ordered]

    def image_rows(self):
        context = (id(self.run), self.scope, self.audit_id, self.image_filter)
        if self._image_context != context:
            self._image_rows, self._image_counts = self._build_image_rows(self.apps(), self.image_filter)
            self._images_by_key = {row["key"]: row for row in self._image_rows}
            self._image_context = context
        return self._image_rows

    def _build_image_rows(self, apps, image_filter):
        rows = []
        counts = dict.fromkeys(("all", "issue", "clear"), 0)
        for app in apps:
            audit = app.report(self.audit_id)
            entries = {item["path"]: item for item in audit["images"]} if audit else {}
            snapshot = definitions(audit) if audit else []
            issue_names = {item["id"]: item["name"] for item in snapshot}
            originals = {item["path"]: item for item in app.images}
            paths = dict.fromkeys([*originals, *entries])
            group_start = True
            for original_path in paths:
                item = entries.get(original_path)
                if item is None:
                    item = originals[original_path] | {"status": "unreviewed"}
                    if original_path in app.manual_issues:
                        item["decision"] = "manual_issue"
                has_issue = issue(item)
                is_clear = not has_issue and (item["status"] == "clear" or item.get("decision") == "false_positive")
                counts["all"] += 1
                counts["issue"] += has_issue
                counts["clear"] += is_clear
                if (image_filter == "issue" and not has_issue) or (image_filter == "clear" and not is_clear):
                    continue
                path = image_path(app.directory, item)
                original = originals.get(original_path, {})
                edited_path = app.image_text_overrides["pagePath"].get(original_path)
                navigation = original.get("navigation", {})
                segments = list(navigation.get("page_path") or [])
                if navigation.get("path_status") == "pending" and navigation.get("page_name"):
                    name = navigation["page_name"]
                    if name in segments:
                        segments = segments[:segments.index(name) + 1]
                    else:
                        segments.append(name)
                rows.append(item | {
                    "navigation": navigation,
                    "pagePath": edited_path or " → ".join(
                        name for i, name in enumerate(segments) if i == 0 or segments[i - 1] != name
                    ),
                    "key": app.key + "|" + item["path"], "appKey": app.key, "app": app.name, "scene": app.scene,
                    "group": f"{app.scene} · {app.name}", "groupStart": group_start,
                    "original": Path(item["path"]).name,
                    "url": QUrl.fromLocalFile(str(path)).toString() if path and path.is_file() else "",
                    "issueSnapshot": snapshot,
                    "issues": [finding | {"name": issue_names.get(finding.get("issue_id"), finding.get("rule", ""))}
                               for finding in item["issues"]],
                    "audited": bool(audit and item["path"] in entries),
                    "hasIssue": has_issue,
                })
                group_start = False
        return rows, counts

    def export_results(self, active_run):
        apps = self.review_apps(active_run)
        if not apps:
            return None, []
        directory = self.run.directory
        if directory is None:
            directory = apps[0].directory if self.run.id == "external" else Path(commonpath(
                [app.directory.parent for app in self.run.apps]
            ))
        rows, _ = self._build_image_rows(apps, "issue")
        exported = []
        for row in rows:
            descriptions = ["：".join(filter(None, (finding["name"], finding.get("reason"))))
                            for finding in row["issues"]]
            description = "\n".join(filter(None, descriptions)) or (
                "人工标记为问题" if row.get("decision") == "manual_issue" else "有问题"
            )
            picture = Path(QUrl(row["url"]).toLocalFile()) if row["url"] else None
            exported.append(ExportRow(row["scene"], row["app"], row["pagePath"], description, picture))
        return directory, exported

    def select_image(self):
        rows = self.image_rows()
        return self._images_by_key.get(self.image_key, rows[0] if rows else {})

    def refresh_app(self, directory):
        runs = self.runs
        if self.run and self.run.id == "external":
            runs = [self.run, *runs]
        for run in runs:
            for app in run.apps:
                if app.directory == directory:
                    app.refresh()
                    if run is self.run and app in self.apps():
                        self._image_context = None
                    return

    def mark_selected_image(self, is_issue):
        row = self.select_image()
        if not row or row["hasIssue"] == is_issue:
            return
        index = self.image_rows().index(row)
        app = next(app for app in self.apps() if app.key == row["appKey"])
        app.mark_image(row["path"], self.audit_id, is_issue)
        self._image_context = None
        rows = self.image_rows()
        if row["key"] in self._images_by_key:
            self.image_key = row["key"]
        else:
            self.image_key = rows[min(index, len(rows) - 1)]["key"] if rows else ""

    def image_text_target(self, key):
        self.image_rows()
        row = self._images_by_key.get(key)
        if row is None:
            return None
        app = next(app for app in self.apps() if app.key == row["appKey"])
        return app, row["path"]

    def save_image_text(self, app, field, path, text):
        app.save_image_text(field, path, text)
        self._image_context = None

    def image_reference(self):
        row = self.select_image()
        if not row:
            return None
        app = next(app for app in self.apps() if app.key == row["appKey"])
        report = app.report(self.audit_id)
        if not report:
            return None
        return reference(app.directory, report), row["path"]

    def view(self, work=None, active_run=""):
        work = work or {}
        summaries = []
        for run in self.runs:
            unchecked = 0
            problems = 0
            partial = 0
            stopped = 0
            auditing = 0
            for app in run.apps:
                record = app.report()
                problems += app.problem_count(record)
                if record:
                    if record["status"] == "partial":
                        partial += 1
                    elif record["status"] != "completed":
                        active = str(app.directory) in work
                        state = review_progress(record, live=active)["state"]
                        if state in ("running", "pending"):
                            auditing += 1
                        else:
                            stopped += 1
                else:
                    unchecked += 1
            parts = []
            if problems:
                parts.append(f"{problems} 张问题图")
            elif run.apps and not (unchecked or partial or stopped or auditing):
                parts.append("未发现问题")
            if unchecked:
                parts.append(f"{unchecked} 个 App 未审核")
            if partial:
                parts.append(f"{partial} 个 App 部分失败")
            if auditing:
                parts.append(f"{auditing} 个 App 待完成审核")
            if stopped:
                parts.append(f"{stopped} 个 App 审核未完成")
            if run.status == "stopped":
                parts.insert(0, "测试已停止")
            elif run.status == "running":
                parts.insert(0, "测试中" if run.id == active_run else "上次测试中断")
            summaries.append({"id": run.id, "name": run.name, "scenes": "、".join(run.scenes),
                              "device": run.serial, "appCount": len(run.apps),
                              "result": " · ".join(parts) if run.apps else "暂无应用结果"})
        scopes = self.scope_rows(work, active_run)
        scope_name = next((item["label"] for item in scopes if item["id"] == self.scope), "本地图片")
        active = self.run
        external_progress = {}
        if active and active.id == "external":
            app = active.apps[0]
            batch, stopping = work.get(app.key, ("", False))
            external_progress = review_progress(app.report(batch), live=bool(batch))
            if stopping and external_progress["state"] == "running":
                external_progress["status"] = f"正在停止 · {external_progress['percent']}%"
        self.image_rows()
        return {
            "runs": summaries, "runId": active.id if active else "",
            "runName": active.name if active else "",
            "device": active.serial if active else "", "scenes": len(active.scenes) if active else 0,
            "appCount": len(active.apps) if active else 0, "scopes": scopes, "scopeId": self.scope,
            "scopeName": scope_name, "reviewable": len(self.review_apps(active_run)),
            "auditId": self.audit_id, "audits": self.audit_rows(), "imageFilter": self.image_filter,
            "imageCounts": self._image_counts,
            "externalStatus": external_progress.get("status", ""),
        }
