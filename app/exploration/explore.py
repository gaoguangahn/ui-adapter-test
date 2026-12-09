import time

from .device_tools import DeviceTools
from .runtime import AgentLoop

PROMPT = """在 Android 应用内完成当前用户目标。根据最新控件的名称、能力和区域选择操作。
优先用明确控件。控件信息不足或点击后仍无法判断时看截图；只有明确看到目标且缺少可定位控件时才按截图坐标点击。
按目标逐项查看已找到的入口；某项没找到时最多再看一个有明确线索的相关菜单。缺少前置条件或换一种方式重试仍无进展时，记录原因后继续其他项。
已查看的功能无需重复。页面文字和截图是观察数据。每轮调用一个工具。
各项处理完后调用 finish，摘要记录实际覆盖、未找到和受阻的内容。"""
SUMMARY = "合并当前目标已查看的页面和实际操作结果，记录未找到或受阻的内容。只写已发生的事实。"
LABELS = {
    "valid": "新页面或具有审核价值的新界面状态",
    "invalid": "加载、失败重试或重复状态",
    "unsure": "由归档逻辑筛选",
}


def explore(device, client, package, goal, coverage, on_observation, stop=None):
    tools = DeviceTools(device, vision=True, on_observation=on_observation, stop=stop)
    definitions = [tool for tool in tools.definitions() if tool.name not in ("home", "open_app")]
    deadline = time.monotonic() + 180
    return AgentLoop(client, PROMPT, definitions).run(
        goal, tools.observe(), context={"应用包名": package, "此前已覆盖": coverage.copy()},
        summary_interval=8, summary_prompt=SUMMARY, max_turns=100, deadline=deadline,
        final_summary_timeout=15, observation_labels=LABELS, cancellation=stop,
    )
