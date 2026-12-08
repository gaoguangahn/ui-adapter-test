from dataclasses import asdict
from uuid import NAMESPACE_URL, uuid5

from .files import atomic_write_json, read
from .schemas import IssueDefinition


DEFAULT_DEFINITIONS = (
    IssueDefinition("content-obscured", "内容遮挡", "页面上的固定栏或浮层明显盖住文字或操作入口，使其部分内容不可见。正常弹窗对背景的遮罩不计。"),
    IssueDefinition("text-clipped", "文字裁切", "文字字形被容器边界切掉，无法完整看到字形。使用省略号正常截断的文字不计。"),
)


def imported_definitions(plan):
    return [asdict(IssueDefinition(
        uuid5(NAMESPACE_URL, f"ui-adaptation:{plan['id']}:{rule['name']}").hex,
        rule["name"], f"{rule['scope']}：{rule['criterion']}",
    )) for rule in plan["rules"]]


class IssueStore:
    def __init__(self, config_directory):
        self.directory = config_directory / "issue-definitions"
        self.legacy_directory = config_directory / "review-plans"
        self.legacy_catalog = config_directory / "catalog.json"

    def load(self):
        if not self.directory.is_dir():
            entries = [entry for plan in self._legacy_plans() for entry in imported_definitions(plan)]
            self.directory.mkdir(parents=True, exist_ok=True)
            for entry in entries or [asdict(definition) for definition in DEFAULT_DEFINITIONS]:
                self.save(entry)
        return [read(path) for path in sorted(self.directory.glob("*.json"))]

    def previous_selection(self, plan_id):
        if not plan_id:
            return []
        plan = next((plan for plan in self._legacy_plans() if plan["id"] == plan_id), None)
        return [item["id"] for item in imported_definitions(plan)] if plan else []

    def _legacy_plans(self):
        plans = [read(path) for path in sorted(self.legacy_directory.glob("*.json"))]
        if not plans and self.legacy_catalog.is_file():
            return read(self.legacy_catalog).get("plans", [])
        return plans

    def save(self, entry):
        definition = IssueDefinition(**entry)
        atomic_write_json(self.directory / f"{definition.id}.json", asdict(definition))

    def delete(self, identifier):
        (self.directory / f"{identifier}.json").unlink(missing_ok=True)
