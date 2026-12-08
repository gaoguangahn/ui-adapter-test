"""请求运行时使用的模型连接。"""
from dataclasses import dataclass, field

ENDPOINT = "https://api.deepseek.com/chat/completions"


@dataclass(frozen=True)
class ModelConfig:
    model: str
    key: str = field(default="", repr=False)
    endpoint: str = ENDPOINT
    profile_id: str = ""
    label: str = ""

    @property
    def headers(self):
        return {"Authorization": f"Bearer {self.key}"} if self.key else {}

    @property
    def name(self):
        return self.label or self.model

    @property
    def extra_body(self):
        return {"thinking": {"type": "disabled"}} if self.endpoint == ENDPOINT and self.model == "deepseek-flash" else {}
