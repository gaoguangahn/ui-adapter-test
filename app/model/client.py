"""调用模型的工具与多模态对话接口。"""

from __future__ import annotations

import requests

from .settings import ModelConfig
from ..exploration.runtime.contracts import AgentError, ModelTurn


class ChatModel:
    def __init__(self, config: ModelConfig):
        self.config = config
        self._session = requests.Session()

    def __enter__(self) -> ChatModel:
        return self

    def __exit__(self, *_exc: object) -> None:
        self._session.close()

    def complete(self, messages: list[dict], tools: list[dict], *, timeout: float,
                 tool_choice: str | None = None) -> ModelTurn:
        payload = {
            **self.config.extra_body,
            "model": self.config.model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload.update(tools=tools, tool_choice=tool_choice or "auto")
        try:
            with self._session.post(
                self.config.endpoint, json=payload, headers=self.config.headers, timeout=timeout
            ) as response:
                response.raise_for_status()
                body = response.json()
            raw = body["choices"][0]["message"]
            message = {
                key: raw[key]
                for key in ("content", "tool_calls", "reasoning_content")
                if key in raw
            }
            message["role"] = "assistant"
        except requests.HTTPError as exc:
            raise AgentError(f"模型 {self.config.name} 请求失败（HTTP {exc.response.status_code}）") from None
        except requests.RequestException as exc:
            raise AgentError(f"模型 {self.config.name} 请求失败（{type(exc).__name__}）") from None
        except (KeyError, IndexError, TypeError, ValueError):
            raise AgentError(f"模型 {self.config.name} 响应格式无效") from None

        usage = body.get("usage") or {}
        details = usage.get("prompt_tokens_details") or {}
        return ModelTurn(message, {
            name: value
            for name, value in {
                "input_tokens": usage.get("prompt_tokens"),
                "output_tokens": usage.get("completion_tokens"),
                "cached_tokens": details.get("cached_tokens", usage.get("cached_tokens")),
                "cache_write_tokens": details.get("cache_creation_input_tokens"),
            }.items()
            if type(value) is int
        })
