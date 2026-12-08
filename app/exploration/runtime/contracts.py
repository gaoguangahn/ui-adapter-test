"""Agent Loop 与模型、工具之间的契约。"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class AgentError(RuntimeError):
    """Agent 无法执行或完成任务。"""


@dataclass(frozen=True)
class ToolResult:
    data: dict[str, Any]
    image: bytes | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    properties: dict[str, dict[str, Any]]
    run: Callable[..., ToolResult]
    optional: tuple[str, ...] = ()

    def definition(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": self.properties,
                    "required": [key for key in self.properties if key not in self.optional],
                    "additionalProperties": False,
                },
            },
        }

    def validate(self, arguments: dict[str, Any]) -> None:
        for key in arguments.keys() - self.properties.keys():
            raise ValueError(f"未知工具参数 {key}")
        for key, spec in self.properties.items():
            if key not in arguments:
                if key in self.optional:
                    continue
                raise ValueError(f"缺少工具参数 {key}")
            value = arguments[key]
            expected = {"string": str, "integer": int, "array": list}[spec["type"]]
            if type(value) is not expected:
                raise ValueError(f"工具参数 {key} 类型或内容无效")
            if "enum" in spec and value not in spec["enum"]:
                raise ValueError(f"工具参数 {key} 超出可选范围")
            if "maxLength" in spec and len(value) > spec["maxLength"]:
                raise ValueError(f"工具参数 {key} 超出长度限制")
            if "minLength" in spec and len(value.strip()) < spec["minLength"]:
                raise ValueError(f"工具参数 {key} 不能为空")
            if expected is list:
                if len(value) > spec["maxItems"] or any(not isinstance(item, str) or not item for item in value):
                    raise ValueError(f"工具参数 {key} 必须是有限长度的非空字符串列表")


@dataclass(frozen=True)
class ModelTurn:
    message: dict[str, Any]
    usage: dict[str, int] = field(default_factory=dict)

    @property
    def text(self) -> str:
        content = self.message.get("content")
        if isinstance(content, list):
            return "\n".join(part["text"] for part in content if part.get("type") == "text").strip()
        return (content or "").strip()


@dataclass(frozen=True)
class AgentResult:
    status: str
    summary: str
    turns: list[dict[str, Any]]
    duration_s: float
    stop_reason: str | None = field(default=None, kw_only=True)

