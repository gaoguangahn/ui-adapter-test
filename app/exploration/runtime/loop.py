"""一次任务一个循环。模型提出工具调用，框架执行并追加真实结果。"""

import json
import logging
import time
from dataclasses import replace
from typing import Protocol

from ...diagnostics import event, log_context
from ...tasks import Cancellation, Cancelled
from .contracts import AgentError, AgentResult, ModelTurn, Tool, ToolResult
from .conversation import Conversation, user_message
from .progress import recorded_progress


class Model(Protocol):
    def complete(self, messages: list[dict], tools: list[dict], *, timeout: float,
                 tool_choice: str | None = None) -> ModelTurn: ...


class AgentLoop:
    def __init__(self, model: Model, system_prompt: str, tools: list[Tool]):
        self.model = model
        self.system_prompt = system_prompt
        self.tools = {tool.name: tool for tool in tools}
        if len(self.tools) != len(tools) or "finish" in self.tools:
            raise ValueError("工具名称必须唯一，finish 由 Agent Loop 提供")

    def run(
        self,
        goal: str,
        initial: ToolResult,
        *,
        context: dict | None = None,
        finish_tool: Tool | None = None,
        summary_interval: int,
        summary_prompt: str,
        max_turns: int,
        deadline: float,
        final_summary_timeout: float | None = None,
        observation_labels: dict[str, str] | None = None,
        cancellation: Cancellation | None = None,
    ) -> AgentResult:
        started = time.monotonic()
        turns = []

        def result(status: str, summary: str, *, stop_reason: str | None = None) -> AgentResult:
            return AgentResult(status, summary, turns, time.monotonic() - started, stop_reason=stop_reason)

        def stop(reason: str) -> AgentResult:
            if final_summary_timeout is None:
                return result("blocked", reason)
            try:
                summary = self._summarize_stop(history, definitions, summary_prompt, final_summary_timeout, turns)
            except Cancelled:
                return stopped()
            return result("blocked", summary or recorded_progress(initial.data, turns), stop_reason=reason)

        def stopped() -> AgentResult:
            return result("stopped", recorded_progress(initial.data, turns), stop_reason="用户停止测试")

        def finish(status: str, summary: str) -> ToolResult:
            return ToolResult({"status": status, "reason": summary})

        tools = self.tools | {"finish": finish_tool or Tool(
            "finish", "当前目标已完成、应跳过或无法继续时结束。摘要记录本目标实际访问的界面、操作和确认结果，以及跳过或受阻原因。",
            {"status": {"type": "string", "enum": ["completed", "blocked"]},
             "summary": {"type": "string", "minLength": 1, "maxLength": 500}},
            finish,
        )}
        if observation_labels:
            label_property = {
                "type": "string",
                "enum": list(observation_labels),
                "description": "标记最新一次观察：" + "；".join(
                    f"{label} = {description}" for label, description in observation_labels.items()
                ),
            }
            tools = {
                name: replace(tool, properties=tool.properties | {"observation_label": label_property},
                              optional=tool.optional + ("observation_label",))
                for name, tool in tools.items()
            }
        definitions = [tool.definition() for tool in tools.values()]
        history = Conversation(self.system_prompt, goal, context, initial)
        segment_turns = 0
        repeat = 0
        previous = None
        for step in range(1, max_turns + 1):
            if cancellation and cancellation.requested:
                return stopped()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return stop("AI 任务超时")
            record = {}
            turns.append(record)
            requested = time.monotonic()
            # 最后一次调用留给执行模型判断目标是否已完成。
            summarize = summary_interval > 0 and segment_turns == summary_interval and step < max_turns
            try:
                with log_context(step=step, purpose="进度摘要" if summarize else "操作决策"):
                    if summarize:
                        record["kind"] = "summary"
                        turn = self.model.complete(
                            history.summary_request(summary_prompt), definitions, timeout=remaining, tool_choice="none",
                        )
                    else:
                        turn = self.model.complete(history.messages, definitions, timeout=remaining)
            except Cancelled:
                return stopped()
            except AgentError as exc:
                record.update(model_s=time.monotonic() - requested, error=str(exc))
                return stop("AI 任务超时" if time.monotonic() >= deadline else str(exc))
            record.update(usage=turn.usage, model_s=time.monotonic() - requested)
            if cancellation and cancellation.requested:
                return stopped()
            if time.monotonic() >= deadline:
                return stop("AI 任务超时")
            if summarize:
                summary = turn.text
                if summary:
                    record["summary"] = summary
                    history.start_segment(summary)
                else:
                    record["error"] = "模型未返回进度摘要"
                    event("进度摘要缺失", level=logging.WARNING, step=step)
                segment_turns = 0
                continue
            calls = turn.message.get("tool_calls") or []
            if not _can_answer(calls):
                # 没有可配对的调用 ID 时，追加纠正提示，设备不发生动作。
                record["error"] = "模型没有返回可配对的工具调用"
                event("模型工具调用无效", level=logging.WARNING, step=step, reason=record["error"])
                history.messages.append(user_message("请使用工具调用，每轮只返回一个工具。"))
                continue
            history.messages.append(turn.message)
            if len(calls) != 1:
                record["error"] = "模型一次请求了多个工具"
                for call in calls:
                    function = call.get("function")
                    name = function.get("name") if isinstance(function, dict) else None
                    event("模型工具调用无效", level=logging.WARNING, step=step, tool=name, reason=record["error"])
                    history.append_result(call["id"], ToolResult({"ok": False, "reason": "本轮未执行；请每轮只调用一个工具"}))
                continue

            call = calls[0]
            try:
                function = call["function"]
                name = function["name"]
                record["tool"] = name
                if not isinstance(name, str) or name not in tools:
                    raise ValueError("工具未注册")
                arguments = json.loads(function["arguments"])
                if not isinstance(arguments, dict):
                    raise ValueError("工具参数必须为 JSON 对象")
                tools[name].validate(arguments)
            except (KeyError, TypeError, ValueError) as exc:
                output = ToolResult({"ok": False, "reason": f"工具参数无效：{exc}"})
                event("模型工具调用无效", level=logging.WARNING, step=step,
                      tool=record.get("tool"), reason=output.data["reason"])
            else:
                latest = history.latest.data
                observation = latest.get("observation", latest)
                if observation_labels and (label := arguments.pop("observation_label", None)) is not None:
                    record["observation_label"] = {"observation_id": observation["observation_id"], "label": label}
                record["arguments"] = arguments
                log_args = {key: value for key, value in arguments.items() if key != "text"}
                if "text" in arguments:
                    log_args["text_length"] = len(arguments["text"])
                target = arguments.get("target")
                control = next((entry for entry in observation.get("controls", ())
                                if entry.split(" | ", 1)[0] == target), None) if target else None
                event("执行工具", step=step, tool=name, args=log_args, control=control,
                      label=record.get("observation_label"))
                try:
                    with log_context(step=step):
                        if cancellation:
                            cancellation.check()
                        output = tools[name].run(**arguments)
                except Cancelled:
                    return stopped()
                except AgentError as exc:
                    record["error"] = str(exc)
                    event("设备工具失败", level=logging.WARNING, step=step, tool=name, reason=str(exc))
                    history.append_result(call["id"], ToolResult({"executed": "unknown", "reason": str(exc)}))
                    return stop(str(exc))
                history.latest = output
                segment_turns += 1
                observation = output.data.get("observation", output.data)
                event("工具结果", level=logging.WARNING if output.data.get("ok") is False else logging.INFO,
                      step=step, tool=name, observation=observation.get("observation_id"),
                      activity=observation.get("activity"),
                      result={key: output.data[key] for key in ("executed", "ok", "semantic_changed", "status", "reason")
                              if key in output.data})

            record.update(result=output.data, image_bytes=len(output.image or b""))
            if record.get("tool") == "finish" and "status" in output.data:
                return result(output.data["status"], output.data["reason"])
            history.append_result(call["id"], output)
            if time.monotonic() >= deadline:
                return stop("AI 任务超时")

            # 同一工具不断得到同一失败结果时，提前退出，避免浪费调用。
            failure = (record.get("tool"), output.data.get("reason")) if output.data.get("ok") is False else None
            repeat = repeat + 1 if failure is not None and failure == previous else 0
            previous = failure
            if repeat >= 2:
                return stop(f"工具重复失败：{failure[1]}")
        return stop(f"AI 任务达到模型调用上限（{max_turns} 轮）")

    def _summarize_stop(
        self, history: Conversation, definitions: list[dict], prompt: str, timeout: float, turns: list[dict],
    ) -> str:
        record = {"kind": "final_summary"}
        turns.append(record)
        requested = time.monotonic()
        try:
            with log_context(step=len(turns), purpose="交接摘要"):
                turn = self.model.complete(
                    history.final_summary_request("当前任务已停止。请总结本次探索的实际进度。\n" + prompt),
                    definitions, timeout=timeout, tool_choice="none",
                )
        except AgentError as exc:
            record["error"] = str(exc)
            return ""
        else:
            summary = turn.text
            record["usage"] = turn.usage
            if summary:
                record["summary"] = summary
            else:
                record["error"] = "模型未返回交接摘要"
            return summary
        finally:
            record["model_s"] = time.monotonic() - requested


def _can_answer(calls: object) -> bool:
    if not isinstance(calls, list) or not calls:
        return False
    ids = [call.get("id") for call in calls if isinstance(call, dict)]
    return len(ids) == len(calls) and all(isinstance(key, str) and key for key in ids) and len(set(ids)) == len(ids)
