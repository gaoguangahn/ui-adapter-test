from pathlib import Path

from PySide6.QtCore import QUrl

from ..execution.results import AppResult, TestResult, app_label, issue, scan_results
from ..review.records import definitions, image_path, reference, reports
from ..review.service import source_images

SCOPE_LABELS = {"run": "整批审核", "scene": "场景审核", "app": "单 App 审核", "auto": "自动审核", "folder": "本地图片"}


def readable_time(timestamp):
    return timestamp[:16].replace("T", " ")


class ResultsState:
    def __init__(self):
        self.runs = []
        self.run = None
        self.scope = ""
        self.audit_id = ""
        self.image_key = ""
        self.only_issues = True

    def refresh(self, root):
        identifier = self.run.id if self.run else ""
        self.runs = scan_results(root)
        if identifier and identifier != "external":
            self.run = self.lookup(identifier)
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
        self.scope, self.audit_id, self.image_key = "", "", ""
        self.only_issues = True

    def external(self, folder):
        directory, images = source_images(folder)
        app = AppResult(directory, "external", "本地图片", folder.name, "", images, reports(directory), folder)
        self.run = TestResult("external", "", "", [app])
        self.scope, self.audit_id, self.image_key = app.key, "", ""
        self.only_issues = False

    def apps(self):
        if not self.run:
            return []
        if self.scope.startswith("scene:"):
            return [app for app in self.run.apps if app.scene_id == self.scope[6:]]
        if self.scope:
            return [app for app in self.run.apps if app.key == self.scope]
        return self.run.apps

    def scope_rows(self):
        if not self.run or self.run.id == "external":
            return []
        rows = [{"id": "", "label": "全部 App", "depth": 0, "status": ""}]
        grouped = {}
        for app in self.run.apps:
            grouped.setdefault(app.scene_id, []).append(app)
        for identifier, apps in grouped.items():
            rows.append({"id": f"scene:{identifier}", "label": apps[0].scene, "depth": 0, "status": ""})
            rows.extend({"id": app.key, "label": app.name, "depth": 1, "status": app_label(app, self.audit_id)}
                        for app in apps)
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
        rows = []
        for app in self.apps():
            audit = app.report(self.audit_id)
            entries = {item["path"]: item for item in audit["images"]} if audit else {}
            snapshot = definitions(audit) if audit else []
            issue_names = {item["id"]: item["name"] for item in snapshot}
            originals = {item["path"]: item for item in app.images}
            paths = dict.fromkeys([*originals, *entries])
            group_start = True
            for original_path in paths:
                item = entries.get(original_path) or originals[original_path]
                if self.only_issues and not issue(item):
                    continue
                path = image_path(app.directory, item)
                rows.append(item | {
                    "key": app.key + "|" + item["path"], "appKey": app.key, "app": app.name,
                    "group": f"{app.scene} · {app.name}", "groupStart": group_start,
                    "original": Path(item["path"]).name,
                    "url": QUrl.fromLocalFile(str(path)).toString() if path and path.is_file() else "",
                    "issueSnapshot": snapshot,
                    "issues": [finding | {"name": issue_names.get(finding.get("issue_id"), finding.get("rule", ""))}
                               for finding in item["issues"]],
                    "audited": bool(audit and item["path"] in entries),
                    "status": item["status"] if original_path in entries else "unreviewed",
                })
                group_start = False
        return rows

    def select_image(self, rows):
        return next((item for item in rows if item["key"] == self.image_key), rows[0] if rows else {})

    def refresh_app(self, directory):
        for app in self.run.apps if self.run else ():
            if app.directory == directory:
                app.refresh()
                break

    def image_reference(self):
        row = self.select_image(self.image_rows())
        if not row:
            return None
        app = next(app for app in self.apps() if app.key == row["appKey"])
        report = app.report(self.audit_id)
        if not report:
            return None
        return reference(app.directory, report), row["path"]

    def view(self):
        summaries = []
        for run in self.runs:
            unchecked = 0
            problems = 0
            partial = 0
            for app in run.apps:
                record = app.report()
                if record:
                    problems += sum(issue(image) for image in record["images"])
                    partial += record["status"] != "completed"
                else:
                    unchecked += 1
            parts = []
            if problems:
                parts.append(f"{problems} 张问题图")
            elif run.apps and not unchecked and not partial:
                parts.append("未发现问题")
            if unchecked:
                parts.append(f"{unchecked} 个 App 未审核")
            if partial:
                parts.append(f"{partial} 个 App 部分失败")
            summaries.append({"id": run.id, "name": run.name, "scenes": "、".join(run.scenes),
                              "device": run.serial, "appCount": len(run.apps),
                              "result": " · ".join(parts) if run.apps else "暂无应用结果"})
        rows = self.image_rows()
        image = self.select_image(rows)
        scopes = self.scope_rows()
        scope_name = next((item["label"] for item in scopes if item["id"] == self.scope), "本地图片")
        active = self.run
        return {
            "runs": summaries, "runId": active.id if active else "",
            "runName": active.name if active else "",
            "device": active.serial if active else "", "scenes": len(active.scenes) if active else 0,
            "appCount": len(active.apps) if active else 0, "scopes": scopes, "scopeId": self.scope,
            "scopeName": scope_name, "reviewable": sum(bool(app.images) and app.status != "running" for app in self.apps()),
            "auditId": self.audit_id, "audits": self.audit_rows(), "images": rows, "image": image,
            "imageKey": image.get("key", ""), "onlyIssues": self.only_issues,
        }
