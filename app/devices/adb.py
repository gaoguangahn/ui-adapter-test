from contextlib import contextmanager
from logging import WARNING
from time import monotonic

import adbutils
import uiautomator2 as u2
from uiautomator2.exceptions import HTTPTimeoutError, UiObjectNotFoundError

from ..diagnostics import event


DEVICE_IO_TIMEOUT = 10
NODE_LOOKUP_TIMEOUT = 20


class DeviceRequestTimeout(TimeoutError):
    """A device request did not return before its timeout."""


@contextmanager
def device_phase(phase):
    started = monotonic()
    event("设备阶段开始", phase=phase)
    try:
        yield
    except Exception as exc:
        event("设备阶段失败", level=WARNING, phase=phase, error_type=type(exc).__name__,
              elapsed_ms=round((monotonic() - started) * 1000))
        raise
    else:
        event("设备阶段结束", phase=phase, elapsed_ms=round((monotonic() - started) * 1000))


class BoundedAdbDevice(adbutils.AdbDevice):
    def open_transport(self, command=None, timeout=None):
        return super().open_transport(command, min(timeout or DEVICE_IO_TIMEOUT, DEVICE_IO_TIMEOUT))

    def shell(self, cmdargs, stream=False, timeout=None, encoding="utf-8", rstrip=True):
        return super().shell(cmdargs, stream=stream, timeout=min(timeout or DEVICE_IO_TIMEOUT, DEVICE_IO_TIMEOUT),
                             encoding=encoding, rstrip=rstrip)

    def shell2(self, cmdargs, timeout=None, *args, **kwargs):
        return super().shell2(cmdargs, min(timeout or DEVICE_IO_TIMEOUT, DEVICE_IO_TIMEOUT), *args, **kwargs)


class BoundedAutomationDevice(u2.Device):
    def jsonrpc_call(self, method, params=None, timeout=DEVICE_IO_TIMEOUT):
        with device_phase(method):
            try:
                return super().jsonrpc_call(method, params, min(timeout, DEVICE_IO_TIMEOUT))
            except (HTTPTimeoutError, adbutils.AdbTimeout, TimeoutError) as exc:
                raise DeviceRequestTimeout(f"Android 请求 {method} 超时") from exc



def discover():
    return [(d.serial, d.state, (d.tags or {}).get("model", ""))
            for d in adbutils.adb.list(extended=True)]


class AdbDriver:
    def __init__(self, serial):
        self.serial = serial
        client = adbutils.AdbClient(socket_timeout=DEVICE_IO_TIMEOUT)
        self.device = BoundedAutomationDevice(BoundedAdbDevice(client, serial=serial))

    def top_activity(self):
        with device_phase("读取前台页面"):
            current = self.device.app_current()
        return current.get("package"), current.get("activity")

    def get_screen_size(self):
        with device_phase("读取屏幕尺寸"):
            return self.device.window_size()

    def dump_ui_hierarchy(self, *, compressed):
        with device_phase("读取控件树"):
            return self.device.dump_hierarchy(compressed=compressed)

    def screenshot(self):
        with device_phase("采集截图"):
            return self.device.screenshot(format="opencv")

    def start_pkg(self, package):
        if package not in self.device.app_list():
            raise ValueError(f"设备上未安装 {package}")
        self.device.app_start(package, use_monkey=True, wait=True, stop=True)

    def back(self):
        self.device.press("back")

    def home(self):
        self.device.press("home")

    def click(self, *, point):
        self.device.click(*point)

    def long_click(self, *, point, duration):
        self.device.long_click(*point, duration=duration)

    def act_on_node(self, selector, bounds, action, text=None):
        """Return False only when the node disappeared before dispatch."""
        deadline = monotonic() + NODE_LOOKUP_TIMEOUT
        group = self.device(**selector)
        try:
            count = group.count
            if count == 1:
                obj = group
            else:
                matches = []
                for index in range(count):
                    if monotonic() >= deadline:
                        raise DeviceRequestTimeout("匹配 Android 控件超时")
                    item = group[index]
                    rect = item.info["bounds"]
                    if tuple(rect[k] for k in ("left", "top", "right", "bottom")) == bounds:
                        matches.append(item)
                if len(matches) != 1:
                    return False
                obj = matches[0]
            if monotonic() >= deadline:
                raise DeviceRequestTimeout("匹配 Android 控件超时")
            with device_phase("发送控件操作"):
                if action == "click":
                    obj.click(timeout=0)
                elif action == "long_click":
                    obj.long_click(duration=2.0, timeout=0)
                else:
                    obj.set_text(text, timeout=0)
        except UiObjectNotFoundError:
            return False
        return True

    def find_element(self, **selector):
        return self.device(**selector)

    def set_text(self, text, *, obj):
        obj.set_text(text)

    def swipe(self, *, start, end):
        self.device.swipe(*start, *end, duration=0.3)
