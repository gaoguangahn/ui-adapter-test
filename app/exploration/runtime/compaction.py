"""Compact only superseded evidence; preserve tool calls and action outcomes."""

import json


def text_of(message):
    content = message["content"]
    return content if isinstance(content, str) else content[0]["text"]


def replace_text(message, text):
    if isinstance(message["content"], list):
        message["content"][0]["text"] = text
    else:
        message["content"] = text


class HistoryBudget:
    def __init__(self):
        self.images = []
        self.trees = []
        self.text_bytes = 0

    def track_image(self, message):
        self.images.append(message)
        if len(self.images) >= 5:
            for old in self.images[:-2]:
                old["content"] = text_of(old) + "（旧截图已省略）"
            self.images = self.images[-2:]

    def observe(self, message, data, prefix=""):
        if isinstance(message["content"], list):
            self.track_image(message)
        self.text_bytes += len(text_of(message).encode())
        tree = data.get("observation", data)
        if tree.get("tree") != "full":
            return
        compact = dict(tree)
        controls = compact.pop("controls")
        compact["tree"] = "旧完整树已省略，请使用最新完整树和后续变化"
        payload = dict(data, observation=compact) if "observation" in data else compact
        replacement = prefix + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        self.trees.append((message, replacement, sum(len(line.encode()) + 1 for line in controls)))
        if sum(item[2] for item in self.trees[:-1]) > 32768:
            for old, content, _ in self.trees[:-1]:
                self.text_bytes -= len(text_of(old).encode()) - len(content.encode())
                replace_text(old, content)
            self.trees = self.trees[-1:]
