from dataclasses import asdict, dataclass
from hashlib import sha256
from urllib.parse import urlsplit

from ..storage.credential import SavedCredential
from ..storage.files import atomic_write_json, read
from .settings import ModelConfig


@dataclass(frozen=True)
class ModelProfile:
    id: str
    label: str
    model: str
    base_url: str
    requires_key: bool = True

    @property
    def endpoint(self):
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"


DEFAULT = ModelProfile("deepseek-flash", "DeepSeek Flash", "deepseek-flash", "https://api.deepseek.com")


class ModelProfiles:
    def __init__(self, directory):
        self.directory = directory
        self.path = directory / "models.json"
        self.items = [ModelProfile(**entry) for entry in read(self.path)["models"]] if self.path.exists() else [DEFAULT]
        self.key_directory = directory / "model-credentials"
        legacy = directory / "credentials.dat"
        target = self.credential(DEFAULT).path
        if legacy.exists() and not target.exists():
            self.key_directory.mkdir(parents=True, exist_ok=True)
            legacy.replace(target)

    def find(self, identifier):
        return next((item for item in self.items if item.id == identifier), None)

    def match(self, selection):
        if not selection:
            return self.items[0]
        profile = self.find(selection) or next((item for item in self.items if item.label == selection), None)
        if profile:
            return profile
        matches = [item for item in self.items if item.model == selection]
        if len(matches) == 1:
            return matches[0]
        raise ValueError("请选择已保存的模型配置，可使用设置中显示的名称。")

    def credential(self, profile):
        identifier = f"{profile.id}\n{profile.endpoint}"
        return SavedCredential(self.key_directory / (sha256(identifier.encode()).hexdigest() + ".dat"))

    def has_key(self, identifier):
        profile = self.find(identifier)
        return bool(profile and self.credential(profile).path.exists())

    def config(self, profile, temporary_key=None):
        try:
            key = self.credential(profile).load() if temporary_key is None else temporary_key.strip()
        except OSError:
            raise ValueError(f"无法读取「{profile.label}」的 Key，请在设置中重新填写。") from None
        if profile.requires_key and not key:
            raise ValueError(f"「{profile.label}」需要 API Key，请在设置中填写。")
        return ModelConfig(profile.model, key, profile.endpoint, profile.id, profile.label)

    def save(self, profile, supplied_key, clear_key=False):
        profile = validate(profile)
        previous = self.find(profile.id)
        if any(item.id != profile.id and item.label.casefold() == profile.label.casefold() for item in self.items):
            raise ValueError("模型显示名称已存在。")
        items = [profile if item.id == profile.id else item for item in self.items]
        if previous is None:
            items.append(profile)
        key = "" if clear_key else supplied_key.strip()
        if not key and not clear_key and previous is not None and previous.endpoint == profile.endpoint:
            try:
                key = self.credential(previous).load()
            except OSError:
                raise ValueError("无法读取原 Key，请重新填写或清除它。") from None
        self.credential(profile).save(key)
        atomic_write_json(self.path, {"models": [asdict(item) for item in items]})
        self.items = items
        if previous is not None and previous.endpoint != profile.endpoint:
            self.credential(previous).path.unlink(missing_ok=True)
        return profile

    def delete(self, identifier):
        profile = self.find(identifier)
        if profile is None or profile.id == DEFAULT.id:
            raise ValueError("请选择要删除的自定义模型。")
        items = [item for item in self.items if item.id != identifier]
        atomic_write_json(self.path, {"models": [asdict(item) for item in items]})
        self.items = items
        try:
            self.credential(profile).save("")
        except OSError as error:
            return f"模型已删除，但本机保存的 Key 未能清除：{error}"
        return ""


def validate(profile):
    label, model, base_url = profile.label.strip(), profile.model.strip(), profile.base_url.strip().rstrip("/")
    url = urlsplit(base_url)
    if not label or not model:
        raise ValueError("请填写显示名称和模型 ID。")
    if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
            or url.query or url.fragment):
        raise ValueError("请输入有效的 HTTP 或 HTTPS Base URL。")
    return ModelProfile(profile.id, label, model, base_url, profile.requires_key)
