"""在模型无法生成交接摘要时，保留已有进度和随后的执行证据。"""

from .conversation import encode


def recorded_progress(initial: dict, turns: list[dict]) -> str:
    observation = initial
    progress = [f"初始观察：{encode(_screen_excerpt(observation))}"]
    for turn in turns:
        if turn.get("kind") == "summary" and turn.get("summary"):
            progress = [turn["summary"]]
        if "arguments" not in turn:
            continue
        arguments = turn["arguments"]
        result = turn.get("result", {})
        evidence = {"工具": turn["tool"], "参数": arguments}
        target = arguments.get("target")
        if target:
            for control in observation.get("controls", []):
                if control.split(" | ", 1)[0] == target:
                    evidence["目标控件"] = control
                    break
        for key in ("executed", "semantic_changed", "reason"):
            if key in result:
                evidence[key] = result[key]
        if "error" in turn:
            evidence["错误"] = turn["error"]
        observed = result.get("observation") or (result if "observation_id" in result else None)
        if observed is not None:
            observation = observed
            evidence["操作后观察"] = _screen_excerpt(observation)
        progress.append(encode(evidence))
    return "\n".join(progress)


def _screen_excerpt(observation: dict) -> dict:
    return {
        "应用": observation.get("package"),
        "界面": observation.get("activity"),
        "可见文字": observation.get("text", [])[:4],
        "控件": observation.get("controls", [])[:4],
    }
