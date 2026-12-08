"""组织一个目标的模型消息，在摘要边界重建下一段上下文。"""

import base64
import json

from .contracts import ToolResult


_SCREENSHOT_NOTE = "上一条工具结果对应的当前页面截图。"


def encode(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def user_message(text: str, image: bytes | None = None) -> dict:
    if image is None:
        return {"role": "user", "content": text}
    data_url = "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")
    return {"role": "user", "content": [
        {"type": "text", "text": text},
        {"type": "image_url", "image_url": {"url": data_url}},
    ]}


class Conversation:
    def __init__(self, prompt: str, goal: str, context: dict | None, initial: ToolResult):
        self.system = {"role": "system", "content": prompt}
        self.task = f"任务：{goal}"
        if context:
            self.task += f"\n任务上下文：{encode(context)}"
        self.latest = initial
        self.messages: list[dict] = []
        self.start_segment()

    def start_segment(self, summary: str = "") -> None:
        text = self.task
        if summary:
            text += f"\n已确认的进度：{summary}"
        text += f"\n当前观察：{encode(self.latest.data)}"
        self.messages = [self.system, user_message(text, self.latest.image)]

    def summary_request(self, prompt: str) -> list[dict]:
        return [*self.messages, user_message(prompt)]

    def final_summary_request(self, prompt: str) -> list[dict]:
        messages = []
        for message in self.messages:
            if message["role"] == "user" and isinstance(message["content"], list):
                text = message["content"][0]["text"]
                if text != _SCREENSHOT_NOTE:
                    messages.append(user_message(text))
            else:
                messages.append(message)
        return [*messages, user_message(prompt, self.latest.image)]

    def append_result(self, call_id: str, output: ToolResult) -> None:
        self.messages.append({"role": "tool", "tool_call_id": call_id, "content": encode(output.data)})
        if output.image is not None:
            self.messages.append(user_message(_SCREENSHOT_NOTE, output.image))
