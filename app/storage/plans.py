from dataclasses import asdict

from .files import atomic_write_json, read, safe_name
from .schemas import SceneApp, TestScene

KNOWN_APP_NAMES = {"com.ss.android.ugc.aweme": "抖音", "com.smile.gifmaker": "快手"}


def scene_data(entry):
    if "apps" in entry:
        apps = [SceneApp(**item) for item in entry["apps"]]
    else:
        apps = [SceneApp(KNOWN_APP_NAMES.get(package, package), package) for package in entry["packages"]]
    return asdict(TestScene(entry["id"], entry["name"], apps, entry["goals"]))


class SceneStore:
    def __init__(self, directory):
        self.directory = directory / "test-scenes"
        self.legacy = directory / "catalog.json"

    def load(self):
        if not self.directory.is_dir():
            entries = read(self.legacy).get("scenes", []) if self.legacy.is_file() else [default_scene()]
            self.directory.mkdir(parents=True, exist_ok=True)
            for entry in entries:
                self.save(entry)
        return [scene_data(read(path)) for path in self._paths()]

    def _paths(self):
        return sorted(self.directory.glob("*.json"))

    def save(self, entry):
        data = scene_data(entry)
        existing = next((path for path in self._paths() if read(path)["id"] == data["id"]), None)
        name = f'{safe_name(data["name"], 48)}_{safe_name(data["id"][:8], 12)}.json'
        path = existing or (self.directory / name)
        if existing is None and path.exists():
            path = self.directory / f'{safe_name(data["name"], 48)}_{safe_name(data["id"], 48)}.json'
        atomic_write_json(path, data)


def default_scene():
    return {
        "id": "short-video",
        "name": "短视频",
        "apps": [{"name": name, "package": package} for package, name in KNOWN_APP_NAMES.items()],
        "goals": ["浏览推荐信息流。", "打开评论区并查看键盘，停在发送前。", "查看分享面板。"],
    }
