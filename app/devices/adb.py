import adbutils
import uiautomator2 as u2


def discover():
    return [(d.serial, d.state, (d.tags or {}).get("model", ""))
            for d in adbutils.adb.list(extended=True)]


class AdbDriver:
    def __init__(self, serial):
        self.serial = serial
        self.device = u2.connect(serial)

    def top_activity(self):
        current = self.device.app_current()
        return current.get("package"), current.get("activity")

    def get_screen_size(self):
        return self.device.window_size()

    def dump_ui_hierarchy(self, *, compressed):
        return self.device.dump_hierarchy(compressed=compressed)

    def screenshot(self):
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

    def find_element(self, **selector):
        return self.device(**selector)

    def set_text(self, text, *, obj):
        obj.set_text(text)

    def swipe(self, *, start, end):
        self.device.swipe(*start, *end, duration=0.3)
