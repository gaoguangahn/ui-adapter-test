"""调用模型的工具与多模态对话接口。"""

from __future__ import annotations

import requests

from .settings import ModelConfig
from .trace import model_call, token_usage
from ..exploration.runtime.contracts import AgentError, ModelTurn
from ..tasks import background_call


class ChatModel:
    def __init__(self, config: ModelConfig, stop=None):
        self.config = config
        self.stop = stop
        self._session = requests.Session()
        self._pending = None

    def __enter__(self) -> ChatModel:
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._pending is None:
            self._session.close()
        else:
            self._pending.add_done_callback(lambda _: self._session.close())

    def complete(self, messages: list[dict], tools: list[dict], *, timeout: float,
                 tool_choice: str | None = None) -> ModelTurn:
        def request():
            with model_call(self.config) as trace:
                return self._complete(messages, tools, timeout, tool_choice, trace)

        if self.stop is None:
            return request()
        self.stop.check()
        self._pending = background_call(request)
        return self.stop.result(self._pending)

    def _complete(self, messages, tools, timeout, tool_choice, trace):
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
                trace["http_status"] = response.status_code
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

        usage = token_usage(body)
        trace.update(usage=usage, has_tool_calls=bool(message.get("tool_calls")))
        if isinstance(message.get("content"), str) and message["content"]:
            trace["text"] = message["content"]
        return ModelTurn(message, usage)
