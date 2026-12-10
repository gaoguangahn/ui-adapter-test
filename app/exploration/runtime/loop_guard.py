"""Detect lack of progress within a goal while allowing its other items to run."""

from collections import deque
from hashlib import blake2s


def action_key(name, arguments):
    if name == "swipe_at":
        return (name, None, None, None, *(arguments.get(k) for k in ("start_x", "start_y", "end_x", "end_y")))
    return (name, arguments.get("target"), arguments.get("direction"),
            arguments.get("text"), arguments.get("x"), arguments.get("y"))


def same_attempt(first, second):
    if first is None or first[:4] != second[:4]:
        return False
    if second[0] in ("click_at", "swipe_at") and all(isinstance(v, int) for v in (*first[4:], *second[4:])):
        # Preview coordinates, measured from the first tap to avoid accumulating drift.
        return all(abs(a - b) <= 12 for a, b in zip(first[4:], second[4:]))
    return first == second


class LoopGuard:
    def __init__(self):
        self.trail = deque(maxlen=9)
        self.failures = 0
        self.unchanged = 0
        self.last_action = None
        self.saw_visual_change = False
        self.require_decision = False

    def feedback(self, name, arguments, data, screen):
        observed = data.get("observation", data)
        failed = data.get("ok") is False
        tree = "\n".join(screen.get("controls", ())).encode()
        page = (screen.get("activity"), screen.get("package"), blake2s(tree).digest())
        if not failed and name in ("observe", "screenshot", "wait"):
            if self.trail and self.trail[-1][1] != page:
                self.trail.clear()
                self.unchanged = self.failures = 0
                self.last_action = None
            return ""

        self.failures = self.failures + 1 if failed else 0
        action = action_key(name, arguments)
        unchanged = data.get("semantic_changed") is False
        if name == "swipe_at" and data.get("swipe_region_changed"):
            unchanged = False
        if not same_attempt(self.last_action, action) or not unchanged:
            self.unchanged = 0
            self.saw_visual_change = False
            self.last_action = action
        if unchanged:
            self.unchanged += 1
            self.saw_visual_change |= bool(data.get("swipe_region_changed", observed.get("pixels_changed_since_last_image")))
        self.trail.append((action, page))
        trail = list(self.trail)
        repeats = 0
        for period in (2, 3):
            block = trail[-period:]
            if len(trail) < 2 * period or len({state for _, state in block}) < 2:
                continue
            if trail[-2 * period:-period] == block:
                repeats = max(repeats, 3 if trail[-3 * period:-2 * period] == block else 2)

        if self.failures >= 2:
            reason = f"连续 {self.failures} 次工具调用失败，更换参数也计入。"
        elif self.unchanged >= 2:
            reason = f"同一操作（{name}）已尝试 {self.unchanged} 次，控件观察没有变化。"
        elif repeats:
            reason = "相同操作在相同几组界面之间循环。"
        else:
            return ""
        self.require_decision = self.failures >= 4 or (self.unchanged >= 4 and not self.saw_visual_change) or repeats >= 3
        if self.require_decision:
            return reason + "请用 skip_item 记录当前受阻事项，再做剩余事项；整轮无法继续时用 finish。"
        return reason + "请核对本项预期效果；若已达到，继续下一项。若未达到，仅凭新线索换一种办法；仍无效就跳过本项。"
