from concurrent.futures import Future, TimeoutError
from contextvars import copy_context
from threading import Event, Thread


class Cancelled(Exception):
    """用户已要求停止当前任务。"""


class Cancellation:
    def __init__(self):
        self._event = Event()

    @property
    def requested(self):
        return self._event.is_set()

    def stop(self):
        self._event.set()

    def check(self):
        if self.requested:
            raise Cancelled

    def delay(self, seconds):
        if self._event.wait(seconds):
            raise Cancelled

    def result(self, future):
        while True:
            self.check()
            try:
                return future.result(timeout=0.05)
            except TimeoutError:
                if future.done():
                    return future.result()


def background_call(call):
    """请求线程仅返回计算结果，退出时无需等待远端服务。"""
    done = Future()
    context = copy_context()

    def run():
        try:
            result = context.run(call)
        except Exception as error:
            done.set_exception(error)
        else:
            done.set_result(result)

    Thread(target=run, daemon=True).start()
    return done
